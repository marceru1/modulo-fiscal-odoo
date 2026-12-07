# -*- coding: utf-8 -*-
"""Serviço de administração de acessos (gestão de acessos por função).

Ponto único de autorização e de leitura dos painéis Pessoas/Perfis/Histórico.
Reutiliza as estruturas nativas do Odoo (``res.users``, ``res.groups``,
``ir.model.access``, ``ir.rule``) — DEC-002. NÃO existe motor de autorização
próprio: os perfis apenas agrupam grupos nativos.
"""

import ast
import hashlib

from odoo import Command, _, api, models
from odoo.exceptions import AccessError, UserError

# Logins das contas de administração técnica, separados por vírgula. Ausente
# ou vazio = ninguém além do superusuário (falha fechada) — decisão 5/9.
PARAM_CONTAS_TECNICAS = 'meu_modulo_fiscal.acessos_contas_tecnicas'


class AcessosServico(models.AbstractModel):
    _name = 'acessos.servico'
    _description = 'Serviço de administração de acessos'

    # ── Autorização ──────────────────────────────────────────────────────────
    @api.model
    def _logins_tecnicos(self):
        """Logins configurados como administração técnica (normalizados)."""
        valor = self.env['ir.config_parameter'].sudo().get_param(
            PARAM_CONTAS_TECNICAS, ''
        ) or ''
        return {login.strip() for login in valor.split(',') if login.strip()}

    @api.model
    def _eh_conta_tecnica(self, user=None):
        """Autorização da feature: superusuário OU grupo nativo E login técnico.

        A checagem é feita no servidor, porque esconder o menu não é controle
        suficiente. ``base.group_system`` sem o login técnico NÃO basta: um
        administrador funcional não administra os painéis de acessos.
        """
        user = user or self.env.user
        if self.env.su or user.id == self.env.ref('base.user_root').id:
            return True
        if not user.has_group('base.group_system'):
            return False
        return user.login in self._logins_tecnicos()

    @api.model
    def _exigir_administracao_acessos(self):
        """Levanta ``AccessError`` fora da conta de administração técnica."""
        if not self._eh_conta_tecnica():
            raise AccessError(_(
                'Apenas a conta de administração técnica pode gerenciar os '
                'acessos.'
            ))

    # ── Pessoas ──────────────────────────────────────────────────────────────
    @api.model
    def listar_pessoas(self):
        """Usuários internos com grupos e empresas permitidas (leitura)."""
        self._exigir_administracao_acessos()
        usuarios = self.env['res.users'].search(
            [('share', '=', False)], order='name, id'
        )
        return [{
            'id': usuario.id,
            'name': usuario.name,
            'login': usuario.login,
            'grupo_ids': usuario.groups_id.ids,
            'empresa_ids': usuario.company_ids.ids,
        } for usuario in usuarios]

    # ── Consulta de acessos por modelo (ACLs e fontes) ───────────────────────
    OPERACOES = ('read', 'write', 'create', 'unlink')

    @api.model
    def listar_catalogo(self, area=None):
        """Modelos do catálogo (opcionalmente filtrados por área)."""
        self._exigir_administracao_acessos()
        dominio = [('area', '=', area)] if area else []
        modelos = self.env['acessos.modelo'].search(dominio, order='area, name')
        return [{
            'id': modelo.id,
            'name': modelo.name,
            'descricao': modelo.descricao,
            'area': modelo.area,
            'instalado': modelo.instalado,
        } for modelo in modelos]

    @api.model
    def concessoes_do_modelo(self, modelo):
        """ACLs por operação para um modelo, com as fontes de cada concessão.

        Fonte é o grupo que tem a ACL (direto) e os grupos que o herdam por
        ``implied_ids`` (herdado). ACLs sem grupo são listadas como fonte
        própria — nunca omitidas, porque também concedem acesso (DEC-005).
        """
        self._exigir_administracao_acessos()
        return self._concessoes_modelo(modelo)

    @api.model
    def _mapa_implicados(self):
        """Herança atual entre grupos (``implied_ids`` transitivos)."""
        grupos = self.env['res.groups'].search([])
        return grupos, {
            grupo.id: set(grupo.trans_implied_ids.ids) for grupo in grupos
        }

    @api.model
    def _concessoes_modelo(self, modelo, grupos_implicados=None):
        acls = self.env['ir.model.access'].search([
            ('model_id.model', '=', modelo),
            ('active', '=', True),
        ])
        grupos, implicados = grupos_implicados or self._mapa_implicados()

        operacoes = {operacao: [] for operacao in self.OPERACOES}
        vistas = set()

        def registrar(operacao, fonte):
            chave = (
                operacao, fonte['tipo'], fonte['grupo_id'],
                fonte['via_grupo_id'], fonte['acl_id'],
            )
            if chave not in vistas:
                vistas.add(chave)
                operacoes[operacao].append(fonte)

        for acl in acls:
            if acl.group_id:
                grupo = acl.group_id
                grupo_nome = grupo.full_name or grupo.name
                fonte_direta = {
                    'tipo': 'grupo',
                    'acl_id': acl.id,
                    'acl_name': acl.name,
                    'grupo_id': grupo.id,
                    'grupo_nome': grupo_nome,
                    'via_grupo_id': False,
                    'via_grupo_nome': False,
                }
                herdagens = [
                    {
                        'tipo': 'herdado',
                        'acl_id': acl.id,
                        'acl_name': acl.name,
                        'grupo_id': grupo.id,
                        'grupo_nome': grupo_nome,
                        'via_grupo_id': herdeiro.id,
                        'via_grupo_nome': herdeiro.full_name or herdeiro.name,
                    }
                    for herdeiro in grupos
                    if grupo.id in implicados[herdeiro.id]
                ]
                fontes = [fonte_direta] + herdagens
            else:
                fontes = [{
                    'tipo': 'sem_grupo',
                    'acl_id': acl.id,
                    'acl_name': acl.name,
                    'grupo_id': False,
                    'grupo_nome': False,
                    'via_grupo_id': False,
                    'via_grupo_nome': False,
                }]

            for operacao in self.OPERACOES:
                if getattr(acl, f'perm_{operacao}'):
                    for fonte in fontes:
                        registrar(operacao, fonte)

        for operacao, fontes in operacoes.items():
            fontes.sort(key=lambda f: (
                f['tipo'], f['grupo_nome'] or '', f['via_grupo_nome'] or '',
                f['acl_name'],
            ))
        return {'modelo': modelo, 'operacoes': operacoes}

    # ── Regras de registro (separadas das ACLs) ──────────────────────────────
    @api.model
    def regras_do_modelo(self, modelo):
        """``ir.rule`` do modelo separadas em globais e de grupo.

        O domínio é devolvido como está (``domain_force``), sem tradução para
        linguagem natural: uma regra arbitrária simplificada induziria a erro
        (DEC-005). Regras inativas aparecem marcadas, mas não são equiparadas
        às ACLs — são estrutura distinta.
        """
        self._exigir_administracao_acessos()
        return self._regras_modelo(modelo)

    @api.model
    def _regras_modelo(self, modelo):
        regras = self.env['ir.rule'].with_context(active_test=False).search([
            ('model_id.model', '=', modelo),
        ], order='global desc, name, id')

        rotulos_perm = (
            ('read', _('Consultar')),
            ('write', _('Editar')),
            ('create', _('Criar')),
            ('unlink', _('Excluir')),
        )
        resultado = {'modelo': modelo, 'globais': [], 'de_grupo': []}
        for regra in regras:
            dados = {
                'id': regra.id,
                'name': regra.name,
                'ativo': regra.active,
                'domain_force': regra.domain_force or '',
                'operacoes': [
                    rotulo for campo, rotulo in rotulos_perm
                    if getattr(regra, f'perm_{campo}')
                ],
                'grupo_ids': regra.groups.ids,
                'grupos': [
                    grupo.full_name or grupo.name for grupo in regra.groups
                ],
            }
            # Chaves cruas das operações (o rótulo é para leitura humana;
            # o classificador de escopo precisa da chave).
            dados['permissoes'] = [
                campo for campo, _rotulo in rotulos_perm
                if getattr(regra, f'perm_{campo}')
            ]
            # 'global' é palavra reservada do Python: lida via item/getattr.
            chave = 'globais' if regra['global'] else 'de_grupo'
            resultado[chave].append(dados)
        return resultado

    # ── Consulta de acessos de uma pessoa ────────────────────────────────────
    @api.model
    def consulta_usuario(self, usuario_id):
        """Grupos efetivos da pessoa, suas origens e o que concedem por modelo.

        ``groups_id`` já traz os grupos efetivos (diretos + herdados) do Odoo.
        A origem exibida é a herança ATUAL (``implied_ids``): sozinha, ela não
        comprova o histórico de cada vínculo. A classificação por perfil usa os
        vínculos aplicados pela ferramenta (ticket 07): grupo com vínculo é
        atribuído a perfil; o resto é origem desconhecida.
        """
        self._exigir_administracao_acessos()
        usuario = self.env['res.users'].browse(int(usuario_id)).exists()
        if not usuario or usuario.share:
            raise UserError(_('Pessoa não encontrada ou não é usuário interno.'))

        grupos_usuario = usuario.groups_id
        ids_usuario = set(grupos_usuario.ids)
        vias = self._vias_de_heranca(grupos_usuario)
        grupos_implicados = self._mapa_implicados()

        vinculos = self.env['acessos.vinculo'].search([
            ('usuario_id', '=', usuario.id),
        ])
        perfis_por_grupo = {}
        for vinculo in vinculos:
            for grupo in vinculo.grupos_aplicados_ids:
                perfis_por_grupo.setdefault(grupo.id, {})[
                    vinculo.perfil_id.id
                ] = vinculo.perfil_id

        grupos = []
        for grupo in grupos_usuario:
            perfis = perfis_por_grupo.get(grupo.id, {})
            grupos.append({
                'id': grupo.id,
                'nome': grupo.full_name or grupo.name,
                'origem': 'herdado' if vias[grupo.id] else 'direto',
                'via_ids': [via.id for via in vias[grupo.id]],
                'via_nomes': [via.full_name or via.name for via in vias[grupo.id]],
                'perfil_ids': sorted(perfis),
                'perfil_nomes': [perfis[pid].name for pid in sorted(perfis)],
                'classificacao': 'perfil' if perfis else 'desconhecida',
            })

        modelos = []
        for modelo in self.env['acessos.modelo'].search([], order='area, name'):
            concessoes = self._concessoes_modelo(modelo.name, grupos_implicados)
            operacoes = {
                operacao: self._fontes_do_usuario(
                    concessoes['operacoes'][operacao], ids_usuario, vias,
                )
                for operacao in self.OPERACOES
            }
            regras = self._regras_modelo(modelo.name)
            regras_grupo = [
                regra for regra in regras['de_grupo']
                if ids_usuario.intersection(regra['grupo_ids'])
            ]
            tem_concessao = any(operacoes[operacao] for operacao in self.OPERACOES)
            if not tem_concessao and not regras['globais'] and not regras_grupo:
                continue
            modelos.append({
                'id': modelo.id,
                'name': modelo.name,
                'descricao': modelo.descricao,
                'area': modelo.area,
                'operacoes': operacoes,
                'regras_globais': regras['globais'],
                'regras_grupo': regras_grupo,
            })

        return {
            'usuario': {
                'id': usuario.id,
                'name': usuario.name,
                'login': usuario.login,
                'empresa_ids': usuario.company_ids.ids,
                'empresas': [
                    {'id': empresa.id, 'name': empresa.name}
                    for empresa in usuario.company_ids
                ],
            },
            'grupos': grupos,
            'modelos': modelos,
        }

    @api.model
    def _vias_de_heranca(self, grupos_usuario):
        """Para cada grupo presente, os grupos presentes que o implicam."""
        vias = {grupo.id: [] for grupo in grupos_usuario}
        for grupo in grupos_usuario:
            for outro in grupos_usuario:
                if (
                    outro.id != grupo.id
                    and grupo.id in outro.trans_implied_ids.ids
                ):
                    vias[grupo.id].append(outro)
        return vias

    @api.model
    def _fontes_do_usuario(self, fontes, ids_usuario, vias):
        """Filtra as fontes de uma operação pelos grupos efetivos do usuário.

        ACL sem grupo concede a todos: entra sempre. Fonte de grupo entra
        quando o grupo (ou o grupo que o herda) está presente no usuário.
        A origem é marcada como direta ou herdada conforme a herança atual.
        """
        resultado = []
        vistas = set()
        for fonte in fontes:
            if fonte['tipo'] == 'sem_grupo':
                chave = ('sem_grupo', fonte['acl_id'])
                item = dict(fonte)
            elif fonte['grupo_id'] in ids_usuario:
                chave = (fonte['acl_id'], fonte['grupo_id'])
                via = vias.get(fonte['grupo_id'], [])
                item = dict(fonte)
                item['origem'] = 'herdado' if via else 'direto'
                item['via_grupo_ids'] = [grupo.id for grupo in via]
                item['via_grupo_nomes'] = [
                    grupo.full_name or grupo.name for grupo in via
                ]
            elif fonte['tipo'] == 'herdado' and fonte['via_grupo_id'] in ids_usuario:
                # Defensivo: grupo implicado ainda não materializado no usuário.
                chave = (fonte['acl_id'], fonte['grupo_id'])
                item = dict(fonte)
                item['origem'] = 'herdado'
                item['via_grupo_ids'] = [fonte['via_grupo_id']]
                item['via_grupo_nomes'] = [fonte['via_grupo_nome']]
            else:
                continue

            if chave not in vistas:
                vistas.add(chave)
                resultado.append(item)
        return resultado

    @api.model
    def _formatar_grupos(self, grupos):
        linhas = []
        for grupo in grupos:
            if grupo['origem'] == 'herdado':
                linha = _(
                    '%(grupo)s (herdado de %(vias)s)',
                    grupo=grupo['nome'],
                    vias=', '.join(grupo['via_nomes']),
                )
            else:
                linha = _('%s (direto)', grupo['nome'])
            if grupo.get('perfil_nomes'):
                linha += _(' — perfil: %s', ', '.join(grupo['perfil_nomes']))
            else:
                linha += _(' — origem desconhecida')
            linhas.append(linha)
        return '\n'.join(linhas) or _('Nenhum grupo.')

    @api.model
    def _formatar_consulta_usuario(self, dados):
        """Texto por modelo: operações, fontes e regras relacionadas."""
        rotulos = {
            'read': _('Consultar'),
            'write': _('Editar'),
            'create': _('Criar'),
            'unlink': _('Excluir'),
        }
        blocos = []
        for modelo in dados['modelos']:
            linhas = [f"[{modelo['name']}] {modelo['descricao'] or ''}"]
            for operacao in self.OPERACOES:
                fontes = modelo['operacoes'][operacao]
                if not fontes:
                    continue
                linhas.append(f"  {rotulos[operacao]}:")
                for fonte in fontes:
                    if fonte['tipo'] == 'sem_grupo':
                        linhas.append(
                            f"    - {_('ACL sem grupo')}: {fonte['acl_name']}"
                        )
                    elif fonte.get('origem') == 'herdado':
                        linhas.append(
                            f"    - {_('Grupo')}: {fonte['grupo_nome']} "
                            f"({_('herdado de')} "
                            f"{', '.join(fonte.get('via_grupo_nomes') or [])})"
                        )
                    else:
                        linhas.append(
                            f"    - {_('Grupo')}: {fonte['grupo_nome']} "
                            f"({_('direto')})"
                        )
            for regra in modelo['regras_globais']:
                linhas.append(
                    f"  {_('Regra global')}: {regra['name']} "
                    f"({', '.join(regra['operacoes'])}) — "
                    f"{regra['domain_force']}"
                )
            for regra in modelo['regras_grupo']:
                linhas.append(
                    f"  {_('Regra de grupo')}: {regra['name']} "
                    f"({', '.join(regra['operacoes'])}) — "
                    f"{regra['domain_force']}"
                )
            blocos.append('\n'.join(linhas))
        return '\n\n'.join(blocos) or _('Nenhuma concessão encontrada no catálogo.')

    @api.model
    def _formatar_regras(self, regras):
        """Texto de uma seção de regras (global ou de grupo)."""
        if not regras:
            return _('Nenhuma regra de registro neste modelo.')
        blocos = []
        for regra in regras:
            linhas = [
                _(
                    'Regra: %(nome)s (%(estado)s)',
                    nome=regra['name'],
                    estado=_('ativa') if regra['ativo'] else _('inativa'),
                ),
            ]
            if regra['grupos']:
                linhas.append(_('Grupos: %s', ', '.join(regra['grupos'])))
            linhas.append(_('Operações: %s', ', '.join(regra['operacoes'])))
            linhas.append(_('Domínio: %s', regra['domain_force']))
            blocos.append('\n'.join(linhas))
        return '\n\n'.join(blocos)

    @api.model
    def _formatar_fontes(self, fontes):
        """Texto de uma operação: uma fonte por linha (grupo/herdado/sem grupo)."""
        if not fontes:
            return _('Nenhuma ACL ativa concede esta operação.')
        linhas = []
        for fonte in fontes:
            if fonte['tipo'] == 'grupo':
                linhas.append(_('Grupo: %s', fonte['grupo_nome']))
            elif fonte['tipo'] == 'herdado':
                linhas.append(_(
                    'Herdado: %(via)s (por herdar %(grupo)s)',
                    via=fonte['via_grupo_nome'],
                    grupo=fonte['grupo_nome'],
                ))
            else:
                linhas.append(_('ACL sem grupo: %s', fonte['acl_name']))
        return '\n'.join(linhas)

    # ── Matriz de consulta por área (acessos-consulta-matriz) ────────────────
    # A matriz é LEITURA do estado nativo (DEC-002): ela transforma a saída de
    # ``consulta_usuario`` em linhas prontas para o widget. Nenhuma ACL ou
    # regra é criada; a guarda é a mesma.

    @api.model
    def _areas_da_matriz(self):
        """Áreas do catálogo na ordem declarada no campo ``area``."""
        return list(self.env['acessos.modelo']._fields['area'].selection)

    @api.model
    def _caveat_matriz(self):
        """Limite de toda linha da matriz (DEC-005): nunca é omitido."""
        return _('Outros filtros nativos podem se aplicar.')

    @api.model
    def _direitos_da_linha(self, operacoes):
        """CRUD booleano: a operação existe se alguma fonte a concede."""
        return {
            'read': bool(operacoes['read']),
            'create': bool(operacoes['create']),
            'write': bool(operacoes['write']),
            'unlink': bool(operacoes['unlink']),
        }

    # ── Escopo do registro por classe (DEC-015) ─────────────────────────────
    # Classificador CONSERVADOR por AST: nada é executado (`ast` só lê a
    # estrutura). Domínio fora dos padrões fechados vira `especifico` e o
    # domínio bruto continua no detalhe técnico (DEC-005).
    ORDEM_CRUD = ('read', 'create', 'write', 'unlink')

    @api.model
    def _no_dominio(self, no):
        """Converte a AST de um domínio em estrutura de dados, sem executar."""
        if isinstance(no, ast.Expression):
            return self._no_dominio(no.body)
        if isinstance(no, ast.Constant):
            return no.value
        if isinstance(no, ast.Name):
            return ('nome', no.id)
        if isinstance(no, ast.Attribute):
            return ('atributo', self._no_dominio(no.value), no.attr)
        if isinstance(no, ast.List):
            return ('lista', [self._no_dominio(item) for item in no.elts])
        if isinstance(no, ast.Tuple):
            return ('tupla', [self._no_dominio(item) for item in no.elts])
        if isinstance(no, ast.BinOp) and isinstance(no.op, ast.Add):
            # Variação real das regras de empresa: ``company_ids + [False]``.
            return ('soma', self._no_dominio(no.left), self._no_dominio(no.right))
        if (
            isinstance(no, ast.UnaryOp)
            and isinstance(no.op, ast.USub)
            and isinstance(no.operand, ast.Constant)
            and isinstance(no.operand.value, (int, float))
        ):
            return -no.operand.value
        return ('desconhecido',)

    @api.model
    def _eh_user_id(self, valor):
        """``user.id`` — a única prova aceita de "registros próprios"."""
        return valor == ('atributo', ('nome', 'user'), 'id')

    @api.model
    def _eh_company_ids(self, valor):
        """``company_ids``, ``company_id`` (sessão) ou ``company_ids + [False]``."""
        if valor in (('nome', 'company_ids'), ('nome', 'company_id')):
            return True
        if valor and valor[0] == 'soma':
            return (
                self._eh_company_ids(valor[1])
                and valor[2] == ('lista', [False])
            )
        return False

    @api.model
    def _classe_folha(self, item):
        """Classe de UMA folha do domínio (classe interna; ``sem_dono`` só
        existe para combinar o padrão "próprios ou sem responsável")."""
        if not (isinstance(item, tuple) and item and item[0] == 'tupla'):
            return 'especifico'
        valores = item[1]
        if len(valores) != 3:
            return 'especifico'
        campo, operador, valor = valores
        # [(1, '=', 1)] — domínio sem restrição (padrão do core).
        if campo == 1 and operador == '=' and valor == 1:
            return 'todos'
        if not isinstance(campo, str):
            return 'especifico'
        if operador == '=' and self._eh_user_id(valor):
            if campo in ('user_id', 'create_uid'):
                return 'proprios'
            return 'especifico'
        caminho_empresa = (
            campo == 'company_id' or campo.endswith('.company_id')
        )
        if caminho_empresa and operador in ('in', '=', 'child_of', 'parent_of'):
            if valor is False:
                return 'sem_dono'
            if self._eh_company_ids(valor):
                return 'empresa'
        if (
            operador == '='
            and valor is False
            and campo in ('user_id', 'create_uid')
        ):
            # "(responsável, '=', False)" só tem sentido combinado com
            # "próprios". Qualquer outro campo vazio é fora da tabela.
            return 'sem_dono'
        return 'especifico'

    @api.model
    def _combinar_ou(self, esquerda, direita):
        """OR de regras de grupo (semântica de ``ir.rule``)."""
        if esquerda == 'todos' or direita == 'todos':
            return 'todos'
        if esquerda == direita:
            return esquerda
        par = {esquerda, direita}
        if par == {'proprios', 'sem_dono'}:
            return 'proprios_ou_sem_dono'
        if par == {'empresa', 'sem_dono'}:
            return 'empresa'
        return 'especifico'

    @api.model
    def _combinar_e(self, esquerda, direita):
        """AND entre restrições (regras globais e termos implícitos)."""
        if esquerda == 'todos':
            return direita
        if direita == 'todos':
            return esquerda
        if esquerda == direita:
            return esquerda
        par = {esquerda, direita}
        if par == {'proprios', 'proprios_ou_sem_dono'}:
            return 'proprios'
        return 'especifico'

    @api.model
    def _avaliar_item(self, itens, indice):
        """Avalia um termo do domínio prefixo e devolve (classe, próximo)."""
        item = itens[indice]
        if isinstance(item, str) and item in ('&', '|'):
            esquerda, proximo = self._avaliar_item(itens, indice + 1)
            direita, depois = self._avaliar_item(itens, proximo)
            if item == '&':
                return self._combinar_e(esquerda, direita), depois
            return self._combinar_ou(esquerda, direita), depois
        if isinstance(item, str):
            # '!' (negação) e qualquer operador desconhecido: conservador.
            _classe, proximo = self._avaliar_item(itens, indice + 1)
            return 'especifico', proximo
        return self._classe_folha(item), indice + 1

    @api.model
    def _avaliar_dominio(self, itens):
        """Domínio prefixo (operadores AND implícitos entre os termos)."""
        if not itens:
            return 'todos'
        classe, indice = self._avaliar_item(itens, 0)
        while indice < len(itens):
            outra, indice = self._avaliar_item(itens, indice)
            classe = self._combinar_e(classe, outra)
        return classe

    @api.model
    def _classe_dominio(self, dominio):
        """Classe do ``domain_force`` bruto — somente os padrões da spec."""
        texto = (dominio or '').strip()
        if not texto:
            return 'todos'
        try:
            arvore = ast.parse(texto, mode='eval')
        except (SyntaxError, ValueError):
            return 'especifico'
        try:
            expressao = self._no_dominio(arvore)
            if not (isinstance(expressao, tuple) and expressao[0] == 'lista'):
                return 'especifico'
            classe = self._avaliar_dominio(expressao[1])
        except (IndexError, TypeError, AttributeError):
            return 'especifico'
        if classe == 'sem_dono':
            # "Sem responsável" sozinho não é um escopo nomeado.
            return 'especifico'
        return classe

    @api.model
    def _rotulo_escopo(self, classe, empresas, modo='pessoa'):
        """Rótulo em linguagem clara; nunca traduz um domínio não reconhecido."""
        if classe == 'todos':
            return _('Todos os registros')
        if classe == 'proprios':
            return _('Só os próprios')
        if classe == 'proprios_ou_sem_dono':
            return _('Os próprios e os sem responsável')
        if classe == 'empresa':
            if modo == 'modelo' or not empresas:
                return _('Das empresas permitidas de cada pessoa')
            if len(empresas) == 1:
                return _('Só da empresa %s', empresas[0])
            return _('Só das empresas %s', ', '.join(empresas))
        return _('Filtro específico — ver detalhe')

    @api.model
    def _classe_operacao(self, operacao, regras_globais, regras_grupo):
        """Classe final da operação: grupo OR entre si, globais em AND."""
        classes_grupo = [
            self._classe_dominio(regra['domain_force'])
            for regra in regras_grupo
            if regra['ativo'] and operacao in regra.get('permissoes', [])
        ]
        # Sem regra de grupo aplicável, só as globais limitam.
        classe = None
        for outra in classes_grupo:
            classe = outra if classe is None else self._combinar_ou(classe, outra)
        if classe is None:
            classe = 'todos'

        classes_globais = [
            self._classe_dominio(regra['domain_force'])
            for regra in regras_globais
            if regra['ativo'] and operacao in regra.get('permissoes', [])
        ]
        # Regra global por empresa não troca a classe do grupo: ela ACRESCENTA
        # o quadro "só da empresa X" quando nada mais restringe. Qualquer
        # outra global não reconhecida força "Filtro específico" (DEC-005).
        if any(item not in ('todos', 'empresa') for item in classes_globais):
            return 'especifico'
        if classe == 'todos' and 'empresa' in classes_globais:
            return 'empresa'
        return classe

    @api.model
    def _escopos_da_linha(self, direitos, regras_globais, regras_grupo,
                          empresas, modo='pessoa'):
        """Escopo por operação concedida, agrupado por escopo idêntico."""
        escopos = []
        for operacao in self.ORDEM_CRUD:
            if not direitos.get(operacao):
                continue
            classe = self._classe_operacao(
                operacao, regras_globais, regras_grupo,
            )
            rotulo = self._rotulo_escopo(classe, empresas, modo)
            for item in escopos:
                if item['classe'] == classe and item['rotulo'] == rotulo:
                    item['operacoes'].append(operacao)
                    break
            else:
                escopos.append({
                    'operacoes': [operacao],
                    'classe': classe,
                    'rotulo': rotulo,
                })
        return escopos

    @api.model
    def _perfis_por_grupo(self, grupos):
        """Grupo efetivo → {perfil_id: nome} a partir da consulta da pessoa."""
        mapa = {}
        for grupo in grupos:
            if grupo['perfil_ids']:
                mapa[grupo['id']] = dict(zip(
                    grupo['perfil_ids'], grupo['perfil_nomes'],
                ))
        return mapa

    @api.model
    def _origem_da_fonte(self, fonte, perfis_por_grupo):
        """Classifica UMA fonte do direito (DEC-014).

        ACL sem grupo tem chip próprio. Grupo da ACL controlado por um
        vínculo da ferramenta é "perfil". Qualquer outro grupo é "grupo"
        nativo — inclusive um grupo HERDADO de grupo de perfil, porque o
        retrato do vínculo só prova o que a ferramenta aplicou.
        """
        if fonte['tipo'] == 'sem_grupo':
            return {
                'tipo': 'sem_grupo',
                'rotulo': fonte['acl_name'],
                'acl': fonte['acl_name'],
                'via': [],
            }
        perfis = perfis_por_grupo.get(fonte['grupo_id'])
        if perfis:
            return {
                'tipo': 'perfil',
                'rotulo': ', '.join(perfis[pid] for pid in sorted(perfis)),
                'acl': fonte['acl_name'],
                'via': [],
            }
        via = (
            list(fonte.get('via_grupo_nomes') or [])
            if fonte.get('origem') == 'herdado' else []
        )
        return {
            'tipo': 'grupo',
            'rotulo': fonte['grupo_nome'],
            'acl': fonte['acl_name'],
            'via': via,
        }

    @api.model
    def _origens_da_linha(self, operacoes, perfis_por_grupo):
        """Chips de origem, deduplicados por (tipo, rótulo).

        Cada chip acumula as operações que aquela fonte concede; a "via" de
        herança é somada quando o mesmo grupo chega por caminhos diferentes.
        """
        origens = {}
        for operacao in self.OPERACOES:
            for fonte in operacoes[operacao]:
                item = self._origem_da_fonte(fonte, perfis_por_grupo)
                chave = (item['tipo'], item['rotulo'])
                if chave not in origens:
                    item['operacoes'] = []
                    origens[chave] = item
                atual = origens[chave]
                if operacao not in atual['operacoes']:
                    atual['operacoes'].append(operacao)
                for via in item['via']:
                    if via not in atual['via']:
                        atual['via'].append(via)

        peso = {'perfil': 0, 'grupo': 1, 'sem_grupo': 2}
        return sorted(
            origens.values(),
            key=lambda item: (peso[item['tipo']], item['rotulo']),
        )

    @api.model
    def matriz_usuario(self, usuario_id):
        """Matriz da pessoa agrupada por área do catálogo.

        Cada linha é um modelo com pelo menos um direito. Modelo não
        instalado não aparece. O payload é dados puros (DEC-013): o widget
        só renderiza.
        """
        self._exigir_administracao_acessos()
        dados = self.consulta_usuario(usuario_id)
        perfis_por_grupo = self._perfis_por_grupo(dados['grupos'])
        empresas = [
            empresa['name'] for empresa in dados['usuario']['empresas']
        ]

        linhas_por_area = {}
        for modelo in dados['modelos']:
            if not self.env['ir.model']._get(modelo['name']):
                continue
            direitos = self._direitos_da_linha(modelo['operacoes'])
            if not any(direitos.values()):
                continue
            linhas_por_area.setdefault(modelo['area'], []).append({
                'modelo': modelo['name'],
                'descricao': modelo['descricao'] or '',
                'direitos': direitos,
                'escopos': self._escopos_da_linha(
                    direitos, modelo['regras_globais'], modelo['regras_grupo'],
                    empresas,
                ),
                'origens': self._origens_da_linha(
                    modelo['operacoes'], perfis_por_grupo,
                ),
            })

        return {
            'modo': 'pessoa',
            'caveat': self._caveat_matriz(),
            'pessoa': dados['usuario'],
            'apps': [
                {
                    'area': chave,
                    'rotulo': rotulo,
                    'linhas': linhas_por_area[chave],
                }
                for chave, rotulo in self._areas_da_matriz()
                if linhas_por_area.get(chave)
            ],
        }

    # ── Perfis: concessões previstas por conjunto de grupos ─────────────────
    @api.model
    def concessoes_de_grupos(self, grupo_ids):
        """Concessões previstas por um conjunto de grupos nativos (perfil)."""
        self._exigir_administracao_acessos()
        return self._concessoes_de_grupos(grupo_ids)

    @api.model
    def _concessoes_de_grupos(self, grupos):
        """Operações que um conjunto de grupos concede, por modelo do catálogo.

        Inclui a herança (``trans_implied_ids``): o Odoo coloca o usuário
        também nos grupos implicados, então as ACLs detidas por eles valem
        para quem recebe o perfil. ACLs SEM grupo ficam de fora: valem para
        todos e não são concedidas PELO perfil. O motor de segurança não é
        reexecutado — a leitura reusa a mesma fonte da consulta (ticket 02).
        """
        if not isinstance(grupos, models.BaseModel):
            # Método público: chamada direta pode trazer None, int ou lista
            # com lixo. Normaliza para recordset em vez de estourar 500.
            if isinstance(grupos, (int, str)):
                grupos = [grupos]
            ids = []
            for grupo in grupos or []:
                try:
                    ids.append(int(grupo))
                except (TypeError, ValueError):
                    continue
            grupos = self.env['res.groups'].browse(ids)

        efetivos = set(grupos.ids)
        for grupo in grupos:
            efetivos |= set(grupo.trans_implied_ids.ids)

        rotulos = (
            ('read', _('Consultar')),
            ('write', _('Editar')),
            ('create', _('Criar')),
            ('unlink', _('Excluir')),
        )
        concessoes = []
        for modelo in self.env['acessos.modelo'].search([], order='area, name'):
            if not self.env['ir.model']._get(modelo.name):
                continue
            dados = self._concessoes_modelo(modelo.name)
            operacoes = [
                rotulo
                for operacao, rotulo in rotulos
                if any(
                    fonte['grupo_id']
                    and fonte['grupo_id'] in efetivos
                    for fonte in dados['operacoes'][operacao]
                )
            ]
            if operacoes:
                concessoes.append({
                    'modelo': modelo.name,
                    'descricao': modelo.descricao or '',
                    'operacoes': operacoes,
                })
        return concessoes

    @api.model
    def _formatar_concessoes_de_grupos(self, concessoes):
        """Texto de uma concessão por modelo ("modelo — descrição: operações")."""
        if not concessoes:
            return _(
                'O perfil não concede operações em modelos do catálogo.'
            )
        blocos = []
        for item in concessoes:
            blocos.append(_(
                '%(modelo)s — %(descricao)s: %(operacoes)s',
                modelo=item['modelo'],
                descricao=item['descricao'] or _('sem descrição'),
                operacoes=', '.join(item['operacoes']),
            ))
        return '\n'.join(str(bloco) for bloco in blocos)

    # ── Prévia, aplicação e reaplicação de perfis (tickets 07–10) ────────────
    @api.model
    def _normalizar_ids(self, valores):
        """Normaliza ids vindos de RPC (int, lista, recordset, lixo)."""
        if not valores:
            return []
        if isinstance(valores, models.BaseModel):
            return sorted(set(valores.ids))
        if isinstance(valores, (int, str)):
            valores = [valores]
        ids = set()
        for valor in valores:
            try:
                ids.add(int(valor))
            except (TypeError, ValueError):
                continue
        return sorted(ids)

    @api.model
    def _perfis_por_ids(self, ids, apenas_ativos=False):
        """Perfis por id; ``apenas_ativos`` exclui os arquivados."""
        if not ids:
            return self.env['acessos.perfil']
        # active_test=True (padrão) filtra ativos; False inclui arquivados.
        return self.env['acessos.perfil'].with_context(
            active_test=apenas_ativos
        ).search([('id', 'in', list(ids))])

    @api.model
    def _validar_usuario_alvo(self, usuario_id):
        """Pessoa interna e não protegida. Contas de admin/serviço são recusadas."""
        usuario = self.env['res.users'].browse(int(usuario_id)).exists()
        if not usuario or usuario.share:
            raise UserError(_('Pessoa não encontrada ou não é usuário interno.'))

        protegidos = {
            self.env.ref('base.user_root').id,
            self.env.ref('base.public_user').id,
        }
        if (
            usuario.id in protegidos
            or usuario.has_group('base.group_system')
            or usuario.login in self._logins_tecnicos()
        ):
            raise UserError(_(
                'Conta de administração ou de serviço protegida: não recebe '
                'perfis pelo painel.'
            ))
        return usuario

    @api.model
    def _closure_grupos(self, grupos):
        """Grupos + herança transitiva materializada em ``groups_id``."""
        ids = set(grupos.ids)
        for grupo in grupos:
            ids |= set(grupo.trans_implied_ids.ids)
        return self.env['res.groups'].browse(sorted(ids))

    @api.model
    def _grupos_controlados(self, vinculos):
        """Grupos que a ferramenta conhece: definições + retratos aplicados.

        O retrato do vínculo entra na conta porque um grupo já aplicado pela
        ferramenta continua sob seu controle mesmo que o perfil tenha mudado a
        definição depois. Grupos sem nenhuma referência nunca são tocados
        (decisão 3).
        """
        controlados = set()
        perfis = self.env['acessos.perfil'].with_context(
            active_test=False
        ).search([])
        for perfil in perfis:
            controlados |= set(perfil.groups_ids.ids)
        for vinculo in vinculos:
            controlados |= set(vinculo.grupos_aplicados_ids.ids)
        return controlados

    @api.model
    def _assinatura_previa(self, usuario, vinculos, perfis):
        """Impressão do estado que a prévia viu (pessoa + perfis envolvidos)."""
        conteudo = (
            tuple(sorted(usuario.groups_id.ids)),
            tuple(sorted(
                (vinculo.perfil_id.id,
                 tuple(sorted(vinculo.grupos_aplicados_ids.ids)))
                for vinculo in vinculos
            )),
            tuple(sorted(
                (perfil.id, perfil.name, perfil.active,
                 tuple(sorted(perfil.groups_ids.ids)))
                for perfil in perfis
            )),
        )
        return hashlib.sha1(repr(conteudo).encode('utf-8')).hexdigest()

    @api.model
    def _nome_grupo(self, grupo):
        return grupo.full_name or grupo.name

    @api.model
    def _montar_plano(self, usuario, atribuir_ids, retirar_ids):
        """Calcula a prévia: adicionados, retirados, mantidos e efetivo.

        Política (decisão 3): só grupos controlados são retirados; origem
        desconhecida nunca é removida; o retrato do vínculo define o que a
        ferramenta aplicou. A prévia não escreve nada.
        """
        atribuir_ids = self._normalizar_ids(atribuir_ids)
        retirar_ids = self._normalizar_ids(retirar_ids)

        vinculos = self.env['acessos.vinculo'].search([
            ('usuario_id', '=', usuario.id),
        ])
        vinculos_por_perfil = {
            vinculo.perfil_id.id: vinculo for vinculo in vinculos
        }

        perfis_atribuir = self._perfis_por_ids(atribuir_ids)
        if set(perfis_atribuir.ids) != set(atribuir_ids):
            raise UserError(_('Perfil inexistente.'))
        for perfil in perfis_atribuir:
            if perfil.active:
                continue
            # Arquivar não revoga: só se pode "reatribuir" um perfil arquivado
            # quando ele já está aplicado e a operação é de troca/reaplicação.
            if perfil.id in vinculos_por_perfil and perfil.id in retirar_ids:
                continue
            raise UserError(_(
                'O perfil "%s" está arquivado e não pode ser atribuído. Para '
                'retirar, use a retirada.', perfil.name,
            ))

        perfis_atuais = set(vinculos_por_perfil)
        perfis_finais = (perfis_atuais - set(retirar_ids)) | set(atribuir_ids)
        perfis_finais_records = self._perfis_por_ids(perfis_finais)
        perfis_envolvidos = self._perfis_por_ids(
            perfis_atuais | set(atribuir_ids) | set(retirar_ids)
        )

        ids_usuario = set(usuario.groups_id.ids)
        controlados = self._grupos_controlados(vinculos)
        atribuidos = set()
        for vinculo in vinculos:
            atribuidos |= set(vinculo.grupos_aplicados_ids.ids)

        requeridos = set()
        for perfil in perfis_finais_records:
            requeridos |= set(perfil.groups_ids.ids)

        # Retratos de perfis finais que NÃO estão sendo (re)aplicados.
        # Reaplicar = mesmo perfil em atribuir e retirar: o retrato atualiza.
        mantidos_por_snapshot = set()
        for perfil_id, vinculo in vinculos_por_perfil.items():
            if perfil_id in perfis_finais and perfil_id not in atribuir_ids:
                mantidos_por_snapshot |= set(vinculo.grupos_aplicados_ids.ids)
        mantidos = requeridos | mantidos_por_snapshot

        # Candidatos: retratos dos vínculos retirados/reaplicados que existem.
        candidatos = set()
        for perfil_id in set(retirar_ids):
            vinculo = vinculos_por_perfil.get(perfil_id)
            if vinculo:
                candidatos |= set(vinculo.grupos_aplicados_ids.ids)
        candidatos &= ids_usuario

        adicionados_ids = requeridos - ids_usuario
        retirados_ids = candidatos - mantidos

        # Herança: candidato que continua implicado por um grupo que fica
        # permanece efetivo e não é removido (não se assume que retirar o
        # grupo principal elimina os herdados).
        explicitos_pos = (ids_usuario - retirados_ids) | adicionados_ids
        implicados_pos = set()
        for grupo in self.env['res.groups'].browse(sorted(explicitos_pos)):
            implicados_pos |= set(grupo.trans_implied_ids.ids)
        implicados_pos -= explicitos_pos
        mantidos_por_heranca = retirados_ids & implicados_pos
        retirados_ids -= mantidos_por_heranca

        desconhecidos_ids = ids_usuario - controlados
        ambiguos_ids = (ids_usuario & controlados) - atribuidos - requeridos

        grupos = self.env['res.groups'].with_context(active_test=False)

        def lista_grupos(ids):
            return [{
                'id': grupo.id,
                'nome': self._nome_grupo(grupo),
            } for grupo in grupos.browse(sorted(ids))]

        def lista_perfis(ids):
            return [{
                'id': perfil.id,
                'nome': perfil.name,
            } for perfil in self._perfis_por_ids(ids)]

        mantidos_lista = []
        for grupo in grupos.browse(sorted(candidatos - retirados_ids)):
            motivos = []
            nomes_perfil = [
                perfil.name for perfil in perfis_finais_records
                if grupo.id in perfil.groups_ids.ids
            ]
            if nomes_perfil:
                motivos.append(_(
                    'exigido pelo perfil %s', ', '.join(nomes_perfil)
                ))
            nomes_snapshot = [
                vinculo.perfil_id.name
                for perfil_id, vinculo in vinculos_por_perfil.items()
                if perfil_id in perfis_finais
                and perfil_id not in atribuir_ids
                and grupo.id in vinculo.grupos_aplicados_ids.ids
            ]
            if nomes_snapshot:
                motivos.append(_(
                    'já aplicado pelo perfil %s', ', '.join(nomes_snapshot)
                ))
            vias = [
                self._nome_grupo(outro)
                for outro in grupos.browse(sorted(explicitos_pos))
                if outro.id != grupo.id
                and grupo.id in outro.trans_implied_ids.ids
            ]
            if vias:
                motivos.append(_('herdado de %s', ', '.join(vias)))
            mantidos_lista.append({
                'id': grupo.id,
                'nome': self._nome_grupo(grupo),
                'motivos': motivos,
            })

        efetivo = []
        for grupo in grupos.browse(sorted(explicitos_pos | implicados_pos)):
            if grupo.id in adicionados_ids:
                tipo = 'adicionado'
            elif grupo.id in implicados_pos:
                tipo = 'herdado'
            else:
                tipo = 'atual'
            efetivo.append({
                'id': grupo.id,
                'nome': self._nome_grupo(grupo),
                'tipo': tipo,
            })

        assinatura = self._assinatura_previa(
            usuario, vinculos, perfis_envolvidos
        )
        return {
            'assinatura': assinatura,
            'usuario': {
                'id': usuario.id,
                'name': usuario.name,
                'login': usuario.login,
            },
            'atribuir_ids': sorted(set(atribuir_ids)),
            'retirar_ids': sorted(set(retirar_ids)),
            'perfis_finais_ids': sorted(perfis_finais),
            'perfis_atuais': lista_perfis(perfis_atuais),
            'perfis_finais': lista_perfis(perfis_finais),
            'adicionados': lista_grupos(adicionados_ids),
            'retirados': lista_grupos(retirados_ids),
            'mantidos': mantidos_lista,
            'desconhecidos': lista_grupos(desconhecidos_ids),
            'ambiguos': lista_grupos(ambiguos_ids),
            'efetivo_pos': efetivo,
            'empresas': [
                {'id': empresa.id, 'name': empresa.name}
                for empresa in usuario.company_ids
            ],
            'tem_alteracao': bool(
                adicionados_ids or retirados_ids
                or atribuir_ids or retirar_ids
            ),
        }

    @api.model
    def previsualizar(self, usuario_id, atribuir_ids=None, retirar_ids=None):
        """Prévia somente leitura de atribuição/retirada/troca de perfis."""
        self._exigir_administracao_acessos()
        usuario = self._validar_usuario_alvo(usuario_id)
        return self._montar_plano(usuario, atribuir_ids, retirar_ids)

    @api.model
    def _validar_assinatura_previa(self, plano, assinatura):
        if not assinatura or assinatura != plano['assinatura']:
            raise UserError(_(
                'A prévia está desatualizada: os acessos da pessoa ou a '
                'definição dos perfis mudaram. Gere a prévia novamente antes '
                'de aplicar.'
            ))

    @api.model
    def _tipo_operacao(self, atribuir_ids, retirar_ids):
        if atribuir_ids and retirar_ids:
            return 'reaplicar' if set(atribuir_ids) == set(retirar_ids) else 'trocar'
        if retirar_ids:
            return 'retirar'
        return 'aplicar'

    @api.model
    def _resumo_operacao(self, tipo, atribuir_ids, retirar_ids):
        rotulos = {
            'aplicar': _('Aplicar perfil'),
            'retirar': _('Retirar perfil'),
            'trocar': _('Trocar perfis'),
            'reaplicar': _('Reaplicar perfil'),
        }
        perfis = self._perfis_por_ids(set(atribuir_ids) | set(retirar_ids))
        return '%s: %s' % (
            rotulos[tipo], ', '.join(perfil.name for perfil in perfis) or '-',
        )

    @api.model
    def _registrar_historico(self, usuario, plano, tipo, antes_ids,
                             depois_ids):
        """Grava a entrada do histórico (mesma transação da aplicação)."""
        grupos = self.env['res.groups'].with_context(active_test=False)

        def nomes(ids):
            return '\n'.join(
                self._nome_grupo(grupo) for grupo in grupos.browse(sorted(ids))
            )

        return self.env['acessos.historico'].create({
            'usuario_id': usuario.id,
            'perfil_ids': [Command.set(
                sorted(set(plano['atribuir_ids']) | set(plano['retirar_ids']))
            )],
            'tipo': tipo,
            'resumo': self._resumo_operacao(
                tipo, plano['atribuir_ids'], plano['retirar_ids'],
            ),
            'grupos_adicionados': nomes(depois_ids - antes_ids),
            'grupos_removidos': nomes(antes_ids - depois_ids),
            'permanece_por_fonte': '\n'.join(
                '%s (%s)' % (item['nome'], '; '.join(item['motivos']))
                for item in plano['mantidos']
            ),
            'antes': nomes(antes_ids),
            'depois': nomes(depois_ids),
            'assinatura_previa': plano['assinatura'],
        })

    @api.model
    def _executar_plano(self, usuario, plano):
        """Aplica o plano e grava o histórico na MESMA transação.

        Grupos: link/unlink por comando (nunca ``set`` da lista inteira). Os
        grupos herdados são materializados no ``groups_id``; a retirada toca
        apenas os grupos controlados do retrato.
        """
        atribuir_ids = set(plano['atribuir_ids'])
        retirar_ids = set(plano['retirar_ids'])
        tipo = plano.get('tipo_forcado') or self._tipo_operacao(
            atribuir_ids, retirar_ids
        )

        antes_ids = set(usuario.groups_id.ids)

        perfis_finais = self._perfis_por_ids(plano['perfis_finais_ids'])
        grupos_finais = self.env['res.groups']
        for perfil in perfis_finais:
            grupos_finais |= perfil.groups_ids
        closure = self._closure_grupos(grupos_finais)
        vincular = sorted(set(closure.ids) - antes_ids)
        desvincular = sorted(item['id'] for item in plano['retirados'])

        comandos = (
            [Command.link(grupo_id) for grupo_id in vincular]
            + [Command.unlink(grupo_id) for grupo_id in desvincular]
        )
        if comandos:
            usuario.write({'groups_id': comandos})

        vinculos = self.env['acessos.vinculo'].search([
            ('usuario_id', '=', usuario.id),
        ])
        vinculos_por_perfil = {
            vinculo.perfil_id.id: vinculo for vinculo in vinculos
        }
        for perfil_id in sorted(retirar_ids - atribuir_ids):
            vinculo = vinculos_por_perfil.get(perfil_id)
            if vinculo:
                vinculo.unlink()
        for perfil_id in sorted(atribuir_ids):
            perfil = self._perfis_por_ids([perfil_id])
            if not perfil:
                continue
            retrato = [Command.set(perfil.groups_ids.ids)]
            vinculo = vinculos_por_perfil.get(perfil_id)
            if vinculo:
                vinculo.write({'grupos_aplicados_ids': retrato})
            else:
                self.env['acessos.vinculo'].create({
                    'usuario_id': usuario.id,
                    'perfil_id': perfil_id,
                    'grupos_aplicados_ids': retrato,
                })

        depois_ids = set(usuario.groups_id.ids)
        historico = self._registrar_historico(
            usuario, plano, tipo, antes_ids, depois_ids,
        )

        return {
            'historico_id': historico.id,
            'tipo': tipo,
            'adicionados': sorted(depois_ids - antes_ids),
            'removidos': sorted(antes_ids - depois_ids),
            'empresas': {
                'ids': usuario.company_ids.ids,
            },
        }

    @api.model
    def aplicar(self, usuario_id, atribuir_ids=None, retirar_ids=None,
                assinatura=None):
        """Aplica a mudança de perfis revalidando a prévia e auditando.

        Atribuição, retirada e troca usam o mesmo caminho: os grupos se somam,
        e um grupo só é retirado quando nenhum perfil restante o exige.
        """
        self._exigir_administracao_acessos()
        usuario = self._validar_usuario_alvo(usuario_id)
        plano = self._montar_plano(usuario, atribuir_ids, retirar_ids)
        self._validar_assinatura_previa(plano, assinatura)
        return self._executar_plano(usuario, plano)

    @api.model
    def reaplicar(self, usuario_id, perfil_ids, assinatura=None):
        """Reaplica perfis já aplicados à definição atual (pessoa a pessoa).

        Não há propagação automática quando o perfil muda: a reaplicação é
        explícita, com prévia individual e histórico. Grupo removido da
        definição é tratado pela política de retirada do ticket 09.
        """
        self._exigir_administracao_acessos()
        usuario = self._validar_usuario_alvo(usuario_id)
        ids = self._normalizar_ids(perfil_ids)
        if not ids:
            raise UserError(_(
                'Selecione ao menos um perfil aplicado para reaplicar.'
            ))

        vinculos = self.env['acessos.vinculo'].search([
            ('usuario_id', '=', usuario.id),
            ('perfil_id', 'in', ids),
        ])
        if set(vinculos.perfil_id.ids) != set(ids):
            raise UserError(_(
                'Só é possível reaplicar perfis que estão aplicados à pessoa.'
            ))

        plano = self._montar_plano(usuario, ids, ids)
        self._validar_assinatura_previa(plano, assinatura)
        plano['tipo_forcado'] = 'reaplicar'
        return self._executar_plano(usuario, plano)

    @api.model
    def _formatar_previa(self, dados):
        """Texto da prévia exibido no wizard (leitura, nenhum efeito)."""
        linhas = [
            _('Pessoa: %(nome)s (%(login)s)',
              nome=dados['usuario']['name'], login=dados['usuario']['login']),
            _('Empresas permitidas (não alteradas): %s',
              ', '.join(empresa['name'] for empresa in dados['empresas'])
              or _('nenhuma')),
            '',
            _('Perfis atuais: %s',
              ', '.join(p['nome'] for p in dados['perfis_atuais'])
              or _('nenhum')),
            _('Perfis após a operação: %s',
              ', '.join(p['nome'] for p in dados['perfis_finais'])
              or _('nenhum')),
        ]

        def secao(titulo, itens):
            linhas.append('')
            linhas.append(titulo)
            if not itens:
                linhas.append(_('- nenhum'))
                return
            for item in itens:
                linhas.append('- %s' % item)

        secao(_('Grupos adicionados:'),
              [item['nome'] for item in dados['adicionados']])
        secao(_('Grupos retirados:'),
              [item['nome'] for item in dados['retirados']])
        secao(
            _('Permanecem por outra fonte:'),
            ['%s (%s)' % (item['nome'], '; '.join(item['motivos']))
             for item in dados['mantidos']],
        )
        secao(
            _('Sem perfil / origem desconhecida (não tocados):'),
            [item['nome'] for item in dados['desconhecidos']],
        )
        secao(
            _('Grupos controlados sem vínculo (revisão, não tocados):'),
            [item['nome'] for item in dados['ambiguos']],
        )
        rotulos = {
            'atual': _('atual'),
            'adicionado': _('adicionado'),
            'herdado': _('herdado'),
        }
        secao(
            _('Efetivo após a operação:'),
            ['%s (%s)' % (item['nome'], rotulos[item['tipo']])
             for item in dados['efetivo_pos']],
        )
        return '\n'.join(linhas)

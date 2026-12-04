# -*- coding: utf-8 -*-
"""Serviço de administração de acessos (gestão de acessos por função).

Ponto único de autorização e de leitura dos painéis Pessoas/Perfis/Histórico.
Reutiliza as estruturas nativas do Odoo (``res.users``, ``res.groups``,
``ir.model.access``, ``ir.rule``) — DEC-002. NÃO existe motor de autorização
próprio: os perfis apenas agrupam grupos nativos.
"""

from odoo import _, api, models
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
        comprova o histórico de cada vínculo. Nesta fase nenhum grupo é
        atribuído a perfil — todos aparecem como origem desconhecida, e a
        classificação por perfil entra no ticket 07.
        """
        self._exigir_administracao_acessos()
        usuario = self.env['res.users'].browse(int(usuario_id)).exists()
        if not usuario or usuario.share:
            raise UserError(_('Pessoa não encontrada ou não é usuário interno.'))

        grupos_usuario = usuario.groups_id
        ids_usuario = set(grupos_usuario.ids)
        vias = self._vias_de_heranca(grupos_usuario)
        grupos_implicados = self._mapa_implicados()

        grupos = [{
            'id': grupo.id,
            'nome': grupo.full_name or grupo.name,
            'origem': 'herdado' if vias[grupo.id] else 'direto',
            'via_ids': [via.id for via in vias[grupo.id]],
            'via_nomes': [via.full_name or via.name for via in vias[grupo.id]],
            # Sem vínculo de perfil nesta fase (ticket 07 classifica).
            'perfil_ids': [],
            'classificacao': 'desconhecida',
        } for grupo in grupos_usuario]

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
                linhas.append(_(
                    '%(grupo)s (herdado de %(vias)s)',
                    grupo=grupo['nome'],
                    vias=', '.join(grupo['via_nomes']),
                ))
            else:
                linhas.append(_('%s (direto)', grupo['nome']))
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

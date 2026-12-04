# -*- coding: utf-8 -*-
"""Serviço de administração de acessos (gestão de acessos por função).

Ponto único de autorização e de leitura dos painéis Pessoas/Perfis/Histórico.
Reutiliza as estruturas nativas do Odoo (``res.users``, ``res.groups``,
``ir.model.access``, ``ir.rule``) — DEC-002. NÃO existe motor de autorização
próprio: os perfis apenas agrupam grupos nativos.
"""

from odoo import _, api, models
from odoo.exceptions import AccessError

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
    def _concessoes_modelo(self, modelo):
        acls = self.env['ir.model.access'].search([
            ('model_id.model', '=', modelo),
            ('active', '=', True),
        ])
        grupos = self.env['res.groups'].search([])
        implicados = {
            grupo.id: set(grupo.trans_implied_ids.ids) for grupo in grupos
        }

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

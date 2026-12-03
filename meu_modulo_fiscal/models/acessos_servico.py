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

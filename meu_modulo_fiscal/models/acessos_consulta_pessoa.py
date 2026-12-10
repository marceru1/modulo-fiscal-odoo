# -*- coding: utf-8 -*-
"""Consulta de acessos de uma pessoa (ticket 04).

Wizard aberto a partir da lista Pessoas. Só exibe o que a pessoa tem hoje:
grupos efetivos (diretos e herdados), as concessões por modelo do catálogo
com o grupo de origem de cada uma, e as regras relacionadas. Nada é
removível nesta tela.
"""

from odoo import _, api, fields, models


class AcessosConsultaPessoa(models.TransientModel):
    _name = 'acessos.consulta.pessoa'
    _inherit = ['acessos.painel.mixin']
    _description = 'Consulta de acessos de uma pessoa'

    usuario_id = fields.Many2one(
        'res.users', string='Pessoa', required=True, ondelete='cascade',
    )
    empresas_texto = fields.Text(
        string='Empresas permitidas', compute='_compute_dados',
    )
    grupos_texto = fields.Text(
        string='Grupos (diretos e herdados)', compute='_compute_dados',
    )
    acessos_texto = fields.Text(
        string='Concessões por modelo', compute='_compute_dados',
    )
    matriz = fields.Json(
        string='Matriz de acessos', compute='_compute_matriz',
    )

    @api.depends('usuario_id')
    def _compute_matriz(self):
        """Matriz por área (acessos-consulta-matriz): dados puros, sem HTML."""
        servico = self.env['acessos.servico']
        for wizard in self:
            if not wizard.usuario_id:
                wizard.matriz = False
                continue
            wizard.matriz = servico.matriz_usuario(wizard.usuario_id.id)

    @api.depends('usuario_id')
    def _compute_dados(self):
        servico = self.env['acessos.servico']
        for wizard in self:
            if not wizard.usuario_id:
                wizard.empresas_texto = False
                wizard.grupos_texto = False
                wizard.acessos_texto = False
                continue
            dados = servico.consulta_usuario(wizard.usuario_id.id)
            wizard.empresas_texto = ', '.join(
                empresa['name'] for empresa in dados['usuario']['empresas']
            ) or _('Nenhuma empresa')
            wizard.grupos_texto = servico._formatar_grupos(dados['grupos'])
            wizard.acessos_texto = servico._formatar_consulta_usuario(dados)


class ResUsers(models.Model):
    _inherit = 'res.users'

    def action_acessos_consulta_pessoa(self):
        """Abre a consulta de acessos da pessoa (leitura; nada é alterado)."""
        self.ensure_one()
        self.env['acessos.servico']._exigir_administracao_acessos()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Acessos de %s', self.name),
            'res_model': 'acessos.consulta.pessoa',
            'views': [[False, 'form']],
            'view_mode': 'form',
            'target': 'new',
            # A matriz precisa de largura: o core dimensiona o diálogo de
            # `target: new` por `context.dialog_size` (action_service.js).
            'context': {
                'default_usuario_id': self.id,
                'dialog_size': 'extra-large',
            },
        }

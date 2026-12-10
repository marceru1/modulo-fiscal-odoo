# -*- coding: utf-8 -*-
"""Vínculo pessoa ↔ perfil (tickets 07–10).

É o que permite saber o que a ferramenta aplicou (e, portanto, o que ela
pode retirar), distinguir grupos com perfil de grupos de origem desconhecida
e sinalizar integrantes desatualizados quando a definição do perfil muda ou
quando a pessoa deixa de possuir os grupos aplicados (por exemplo, após o
zerar do baseline).

``grupos_aplicados_ids`` é o retrato dos grupos CONTROLADOS (a definição do
perfil) no momento da aplicação. Os grupos herdados que o Odoo materializa
em ``res.users.groups_id`` não entram no retrato: não são referenciados por
perfis e a ferramenta não os toca (decisão 3).
"""

from odoo import _, api, fields, models


class AcessosVinculo(models.Model):
    _name = 'acessos.vinculo'
    _inherit = ['acessos.painel.mixin']
    _description = 'Vínculo de perfil aplicado a uma pessoa'
    _order = 'perfil_id, usuario_id'

    usuario_id = fields.Many2one(
        'res.users', string='Pessoa', required=True, ondelete='cascade',
        index=True,
    )
    perfil_id = fields.Many2one(
        'acessos.perfil', string='Perfil', required=True, ondelete='cascade',
        index=True,
    )
    grupos_aplicados_ids = fields.Many2many(
        'res.groups',
        string='Grupos aplicados',
        help='Grupos controlados que este perfil aplicou à pessoa. Usado para '
             'revalidar e para retirar somente o que a ferramenta concedeu.',
    )
    desatualizado = fields.Boolean(
        string='Desatualizado',
        compute='_compute_desatualizado',
        help='Os grupos aplicados diferem da definição atual do perfil, ou a '
             'pessoa não possui mais os grupos que o perfil aplicou (por '
             'exemplo, após o zerar). Nada muda sozinho: o administrador '
             'decide reaplicar, pessoa a pessoa.',
    )

    _sql_constraints = [
        ('usuario_perfil_uniq', 'unique(usuario_id, perfil_id)',
         'A pessoa já possui este perfil aplicado.'),
    ]

    @api.depends(
        'grupos_aplicados_ids', 'perfil_id.groups_ids', 'perfil_id.active',
        'usuario_id.groups_id',
    )
    def _compute_desatualizado(self):
        for vinculo in self:
            aplicados = set(vinculo.grupos_aplicados_ids.ids)
            definicao = set(vinculo.perfil_id.groups_ids.ids)
            presentes = set(vinculo.usuario_id.groups_id.ids)
            vinculo.desatualizado = (
                aplicados != definicao or not aplicados.issubset(presentes)
            )

    def action_reaplicar(self):
        """Abre a prévia individual de reaplicação deste vínculo (ticket 10)."""
        self.ensure_one()
        self.env['acessos.servico']._exigir_administracao_acessos()
        perfil = self.perfil_id
        return {
            'type': 'ir.actions.act_window',
            'name': _('Reaplicar perfil: %s', perfil.name),
            'res_model': 'acessos.atribuir.perfil',
            'views': [[False, 'form']],
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_usuario_id': self.usuario_id.id,
                'default_atribuir_perfil_ids': [(6, 0, [perfil.id])],
                'default_retirar_perfil_ids': [(6, 0, [perfil.id])],
            },
        }

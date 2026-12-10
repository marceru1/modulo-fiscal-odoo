# -*- coding: utf-8 -*-
"""Wizard de prévia/aplicação de perfis (tickets 07 e 08).

A prévia é sempre calculada no servidor. O texto mostrado e a assinatura do
estado ficam gravados no wizard: aplicar usa exatamente aquela assinatura, e
qualquer mudança concorrente nos acessos ou na definição dos perfis faz o
servidor recusar a aplicação.
"""

from odoo import _, fields, models
from odoo.exceptions import UserError


class AcessosAtribuirPerfil(models.TransientModel):
    _name = 'acessos.atribuir.perfil'
    _inherit = ['acessos.painel.mixin']
    _description = 'Prévia e aplicação de perfis'

    usuario_id = fields.Many2one(
        'res.users', string='Pessoa', required=True,
        ondelete='cascade',
        domain="[('share', '=', False)]",
    )
    atribuir_perfil_ids = fields.Many2many(
        'acessos.perfil', 'acessos_atribuir_perfil_rel', 'wizard_id',
        'perfil_id', string='Atribuir perfis',
        domain="[('active', '=', True)]",
    )
    retirar_perfil_ids = fields.Many2many(
        'acessos.perfil', 'acessos_retirar_perfil_rel', 'wizard_id',
        'perfil_id', string='Retirar perfis',
    )
    assinatura = fields.Char(string='Assinatura da prévia', readonly=True)
    previa_texto = fields.Text(string='Prévia', readonly=True)

    def action_previsualizar(self):
        """Calcula a prévia no estado atual e grava assinatura + texto."""
        self.ensure_one()
        servico = self.env['acessos.servico']
        dados = servico.previsualizar(
            self.usuario_id.id,
            self.atribuir_perfil_ids.ids,
            self.retirar_perfil_ids.ids,
        )
        self.write({
            'assinatura': dados['assinatura'],
            'previa_texto': servico._formatar_previa(dados),
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Prévia de perfis'),
            'res_model': self._name,
            'res_id': self.id,
            'views': [[False, 'form']],
            'view_mode': 'form',
            'target': 'new',
        }

    def action_aplicar(self):
        """Aplica a prévia mostrada, revalidando a assinatura no servidor."""
        self.ensure_one()
        if not self.assinatura:
            raise UserError(_('Gere a prévia antes de aplicar.'))
        self.env['acessos.servico'].aplicar(
            self.usuario_id.id,
            self.atribuir_perfil_ids.ids,
            self.retirar_perfil_ids.ids,
            self.assinatura,
        )
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Perfis aplicados'),
                'message': _(
                    'A mudança já vale no servidor. A pessoa precisa '
                    'recarregar/reentrar para a sessão aberta enxergar.'
                ),
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }


class ResUsers(models.Model):
    _inherit = 'res.users'

    acessos_perfis_resumo = fields.Char(
        string='Perfis', compute='_compute_acessos_perfis_resumo',
        help='Perfis aplicados pela ferramenta. "(desatualizado)" indica que '
             'a definição do perfil mudou ou que a pessoa não possui mais os '
             'grupos aplicados.',
    )

    def _compute_acessos_perfis_resumo(self):
        """Resumo dos perfis aplicados; vazio para quem não administra.

        Sem ``@api.depends``: o valor é lido na hora (os vínculos são um
        modelo à parte) e nunca expõe dados de acesso a quem não é a conta
        técnica — nesse caso devolve string vazia, sem tocar nos vínculos.
        """
        autorizado = self.env['acessos.servico']._eh_conta_tecnica()
        for usuario in self:
            if not autorizado:
                usuario.acessos_perfis_resumo = ''
                continue
            vinculos = self.env['acessos.vinculo'].search([
                ('usuario_id', '=', usuario.id),
            ])
            itens = []
            for vinculo in vinculos:
                nome = vinculo.perfil_id.name
                if vinculo.desatualizado:
                    nome = '%s %s' % (nome, _('(desatualizado)'))
                itens.append(nome)
            usuario.acessos_perfis_resumo = ', '.join(itens)

    def action_acessos_atribuir_perfis(self):
        """Abre a prévia de atribuição/retirada/troca de perfis desta pessoa."""
        self.ensure_one()
        self.env['acessos.servico']._exigir_administracao_acessos()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Perfis de %s', self.name),
            'res_model': 'acessos.atribuir.perfil',
            'views': [[False, 'form']],
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_usuario_id': self.id},
        }

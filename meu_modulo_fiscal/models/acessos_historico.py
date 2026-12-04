# -*- coding: utf-8 -*-
"""Histórico auditado das operações do gerenciador de acessos (ticket 08).

Registra somente o que a própria ferramenta fez: autor, momento, pessoa/perfil
afetados e os grupos adicionados/retirados (antes e depois). Não é um
auditoria geral do Odoo nem cobre alterações feitas fora do painel.

Edição e exclusão são bloqueadas no modelo. Isso não é uma garantia de
imutabilidade perante administradores do banco.
"""

from odoo import _, fields, models
from odoo.exceptions import UserError

TIPOS_OPERACAO = [
    ('aplicar', 'Aplicar perfil'),
    ('retirar', 'Retirar perfil'),
    ('trocar', 'Trocar perfis'),
    ('reaplicar', 'Reaplicar perfil'),
    # Operação de baseline (ticket 11): um resumo sem pessoa + uma entrada
    # por usuário cujos grupos foram removidos.
    ('zerar', 'Zerar acessos (baseline)'),
]


class AcessosHistorico(models.Model):
    _name = 'acessos.historico'
    _inherit = ['acessos.painel.mixin']
    _description = 'Histórico de operações de acessos'
    _order = 'data desc, id desc'

    data = fields.Datetime(
        string='Momento', required=True, default=fields.Datetime.now,
    )
    autor_id = fields.Many2one(
        'res.users', string='Autor', required=True,
        default=lambda self: self.env.user,
    )
    usuario_id = fields.Many2one(
        'res.users', string='Pessoa afetada', index=True,
        help='Vazio apenas na entrada de resumo do zerar (operação sobre '
             'todos os usuários internos de uma vez).',
    )
    perfil_ids = fields.Many2many(
        'acessos.perfil', string='Perfis envolvidos',
    )
    tipo = fields.Selection(TIPOS_OPERACAO, string='Operação', required=True)
    resumo = fields.Text(string='Resumo')
    grupos_adicionados = fields.Text(string='Grupos adicionados')
    grupos_removidos = fields.Text(string='Grupos removidos')
    permanece_por_fonte = fields.Text(
        string='Permanecem por outra fonte',
        help='Grupos que a operação não retirou porque outro perfil, a '
             'herança de um grupo restante ou uma concessão externa ainda '
             'os concede.',
    )
    antes = fields.Text(string='Grupos antes')
    depois = fields.Text(string='Grupos depois')
    assinatura_previa = fields.Char(string='Assinatura da prévia')

    def write(self, values):
        raise UserError(_(
            'O histórico de acessos não pode ser editado pela ferramenta.'
        ))

    def unlink(self):
        raise UserError(_(
            'O histórico de acessos não pode ser excluído pela ferramenta.'
        ))

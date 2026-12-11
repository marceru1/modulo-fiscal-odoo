# -*- coding: utf-8 -*-
"""Fusão de contatos não pode furar o sigilo (spec sigilo-fornecedores).

O wizard nativo `base.partner.merge.automatic.wizard._merge` atualiza as FKs
das origens para o destino e chama `src_partners.unlink()`; a marca PRÓPRIA
(`x_fornecedor_restrito`) já é copiada por `_update_values` (ele percorre
todos os campos não computados e o valor verdadeiro vence). O buraco é a
marca HERDADA: um representante restrito só pela cadeia tem marca própria
False e a fusão com um contato comum o "lavaria".

Aqui só completamos o caso efetivo. A escrita passa pela guarda de
`res.partner.write`: usuário sem a permissão recebe AccessError e a fusão não
conclui — o que também é o desejado.
"""

from odoo import api, models


class BasePartnerMergeAutomatic(models.TransientModel):
    _inherit = 'base.partner.merge.automatic.wizard'

    @api.model
    def _update_values(self, src_partners, dst_partner):
        restrito_efetivo = any(
            src_partners.sudo().mapped('x_restrito_efetivo')
        )
        res = super()._update_values(src_partners, dst_partner)
        if restrito_efetivo and not dst_partner.sudo().x_restrito_efetivo:
            dst_partner.x_fornecedor_restrito = True
        return res

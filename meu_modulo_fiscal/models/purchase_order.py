# -*- coding: utf-8 -*-
"""Pedido de compra não pode expor fornecedor não classificado (ticket 05).

A record rule de `purchase.order`/`purchase.order.line` esconde o pedido do
fornecedor RESTRITO. Esta guarda cobre o caso anterior: usar um contato comum
(não marcado) como fornecedor. A decisão do pre-grill é "bloqueia e instrui" —
ninguém (nem a CEO) é classificado automaticamente ao escolher o parceiro;
classifica-se na ficha e depois se vincula.

Exceção: parceiro de empresa própria (`res.company.partner_id`) continua
utilizável nos fluxos autorizados (critério de aceitação da spec). A leitura do
flag e da empresa é feita com sudo porque a guarda só precisa do booleano; não
expõe nenhum dado do contato.
"""

from odoo import _, api, models
from odoo.exceptions import UserError


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    def _sigilo_parceiro(self, valor):
        """Normaliza o valor de ``partner_id`` (int ou recordset) com sudo.

        A guarda só lê o booleano de sigilo e a empresa própria; não expõe
        nenhum dado do contato ao usuário.
        """
        if isinstance(valor, models.BaseModel):
            return valor.sudo()
        return self.env['res.partner'].sudo().browse(valor)

    def _sigilo_e_empresa_propria(self, partner):
        if not partner:
            return False
        return bool(self.env['res.company'].sudo().search_count([
            ('partner_id', '=', partner.id),
        ]))

    def _sigilo_exigir_fornecedor_classificado(self, partner):
        """Recusa (UserError) fornecedor que não é restrito efetivo.

        Restrito efetivo = marca própria ou herdada de um ancestral
        (`x_restrito_efetivo`, ticket 01). Empresa própria é a única exceção.
        """
        if not partner or partner.sudo().x_restrito_efetivo:
            return
        if self._sigilo_e_empresa_propria(partner):
            return
        raise UserError(_(
            'Este contato ainda não está classificado como fornecedor '
            'sigiloso. Marque-o como "Fornecedor Restrito" na ficha '
            '(permissão "Fornecedores sigilosos") antes de usá-lo em um '
            'pedido de compra.'
        ))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('partner_id'):
                partner = self._sigilo_parceiro(vals['partner_id'])
                self._sigilo_exigir_fornecedor_classificado(partner)
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('partner_id'):
            partner = self._sigilo_parceiro(vals['partner_id'])
            self._sigilo_exigir_fornecedor_classificado(partner)
        return super().write(vals)

# -*- coding: utf-8 -*-
"""Sigilo de fornecedores no vínculo produto × fornecedor (ticket 04).

Duas coisas aqui:

1. O vínculo (`product.supplierinfo`) só pode apontar para um contato já
   classificado como fornecedor restrito. O fluxo é "classificar antes,
   vincular depois" — vale inclusive para a CEO; não auto-classificamos um
   contato existente. (DEC-003: a CEO é informada do impacto antes.)
2. A criação do vínculo deixa rastro no chatter do contato (DEC-002:
   mudança de vinculação é auditável). `product.supplierinfo` não tem
   `mail.thread`; a mensagem vai no parceiro.

A visibilidade (esconder as linhas do funcionário) é feita pelas record
rules em security/sigilo_supplierinfo.xml — não é papel deste arquivo.
"""

from odoo import _, api, models
from odoo.exceptions import UserError


class ProductSupplierInfo(models.Model):
    _inherit = 'product.supplierinfo'

    def _sigilo_exige_fornecedor_classificado(self, partner_id):
        """Recusa vincular um contato que ainda não é fornecedor restrito.

        Lê o flag com ``sudo()`` de propósito: a checagem é sobre o sigilo do
        contato, não sobre o direito de lê-lo. A mensagem não revela dado
        nenhum do contato.
        """
        if not partner_id:
            return
        partner = self.env['res.partner'].sudo().browse(partner_id)
        if not partner.exists() or not partner.x_restrito_efetivo:
            raise UserError(_(
                'Este contato não está marcado como fornecedor restrito. '
                'Marque-o na ficha do contato (permissão "Fornecedores '
                'sigilosos") antes de vinculá-lo a um produto.'
            ))

    def _sigilo_auditar_vinculo(self, supplierinfo):
        """Rastro auditável do vínculo no chatter do fornecedor."""
        partner = supplierinfo.partner_id
        produto = (
            supplierinfo.product_id.display_name
            or supplierinfo.product_tmpl_id.display_name
            or _('(sem produto)')
        )
        partner.message_post(
            body=_('Vínculo de fornecedor criado para o produto %s.', produto),
            subtype_xmlid='mail.mt_note',
        )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._sigilo_exige_fornecedor_classificado(vals.get('partner_id'))
        registros = super().create(vals_list)
        for registro in registros:
            self._sigilo_auditar_vinculo(registro)
        return registros

    def write(self, vals):
        if 'partner_id' in vals:
            self._sigilo_exige_fornecedor_classificado(vals.get('partner_id'))
        return super().write(vals)

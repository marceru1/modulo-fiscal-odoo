# -*- coding: utf-8 -*-
"""Item da NF-e modelo 55 (``nfe.documento.linha``).

Fronteira da spec §2: o DOCUMENTO (``nfe.documento``) guarda cabeçalho,
estado, snapshot e transições; o ITEM guarda a captura da origem, o snapshot
fiscal por produto e as pendências que bloqueiam a emissão.

Nada aqui é renomeado: o modelo, os campos, a tabela e os XML IDs continuam
os mesmos do arquivo único anterior — só o arquivo mudou.
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .campos_fiscais import CST_PIS_COFINS, ICMS_CST_CSOSN_SELECTION, ORIGEM_SELECTION

# Whitelist de tributos da emissão v1: o webhook aceita qualquer CST (store
# cru), mas a EMISSÃO v1 do middleware só emite alíquota zero (CSOSN
# 102/103/400 + PIS/COFINS 07). Nota fora da whitelist que entrar no
# middleware é nota presa: o Odoo bloqueia na própria validação (contrato,
# item 5 de "esperado do lado do Odoo").
CSOSN_EMISSAO_V1 = ('102', '103', '400')
CST_PISCOFINS_EMISSAO_V1 = '07'

# IDs oficiais do Odoo 18: addons/uom/data/uom_data.xml.
# O nome da unidade é traduzível; não deve determinar o código enviado.
UNIDADES_FISCAIS = {
    'uom.product_uom_unit': 'UND',
    'uom.product_uom_dozen': 'DZ',
    'uom.product_uom_kgm': 'KG',
    'uom.product_uom_gram': 'G',
    'uom.product_uom_ton': 'T',
    'uom.product_uom_meter': 'M',
    'uom.product_uom_cm': 'CM',
    'uom.product_uom_millimeter': 'MM',
    'uom.product_uom_km': 'KM',
    'uom.uom_square_meter': 'M2',
    'uom.product_uom_litre': 'L',
    'uom.product_uom_cubic_meter': 'M3',
}


class NfeDocumentoLinha(models.Model):
    _name = 'nfe.documento.linha'
    _description = 'Item da NF-e modelo 55'
    _order = 'documento_id, id'

    documento_id = fields.Many2one(
        'nfe.documento',
        string="NF-e",
        required=True,
        ondelete='cascade',
        index=True,
    )
    move_id = fields.Many2one(
        'stock.move',
        string="Movimento de origem",
        ondelete='restrict',
        readonly=True,
    )
    product_id = fields.Many2one('product.product', string="Produto", required=True, readonly=True)
    uom_id = fields.Many2one('uom.uom', string="Unidade", required=True, readonly=True)
    quantidade = fields.Float(
        string="Quantidade realizada",
        digits='Product Unit of Measure',
        readonly=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string="Moeda",
        related='documento_id.currency_id',
    )
    custo_unitario = fields.Float(
        string="Custo unitário",
        digits='Product Price',
        readonly=True,
        help="Custo do produto na empresa remetente, na unidade da linha, "
             "capturado na primeira preparação.",
    )
    total_linha = fields.Monetary(
        string="Total",
        compute='_compute_total_linha',
        store=True,
        currency_field='currency_id',
    )

    # Snapshot fiscal do item (ticket 07)
    # Editáveis em Rascunho (view + write); qualquer usuário interno corrige.
    descricao = fields.Char(string="Descrição")
    ncm = fields.Char(string="NCM")
    origem = fields.Selection(ORIGEM_SELECTION, string="Origem")
    cfop = fields.Char(string="CFOP")
    icms_cst_csosn = fields.Selection(ICMS_CST_CSOSN_SELECTION, string="ICMS (CST/CSOSN)")
    pis_cst = fields.Selection(CST_PIS_COFINS, string="CST PIS")
    cofins_cst = fields.Selection(CST_PIS_COFINS, string="CST COFINS")

    CAMPOS_FISCAIS = (
        'descricao', 'ncm', 'origem', 'cfop', 'icms_cst_csosn', 'pis_cst', 'cofins_cst',
    )

    # Capturados da origem; a única forma autorizada de mudança é o botão
    # Atualizar da transferência (que escreve com sudo). Readonly na tela não
    # é proteção no servidor (review 17/11, Important 2).
    CAMPOS_CAPTURA = ('product_id', 'uom_id', 'quantidade', 'custo_unitario', 'move_id')

    def write(self, vals):
        captura = [campo for campo in self.CAMPOS_CAPTURA if campo in vals]
        if captura and not self.env.su:
            raise UserError(
                _("Produto, unidade, quantidade e custo do item vêm da transferência "
                  "e só mudam por Atualizar da transferência: %s.") % ", ".join(captura)
            )
        fiscal = any(campo in vals for campo in self.CAMPOS_FISCAIS)
        resultado = super().write(vals)
        if fiscal:
            # Ajuste tributário por item em nota Validada exige nova validação.
            # ``sudo``: a transição de estado é controlada no write do documento.
            self.documento_id.filtered(
                lambda doc: doc.state in ('validada', 'enviada')
            ).sudo().write({'state': 'rascunho', 'pendencias': False})
        return resultado

    def _nfe_unidade_fiscal(self):
        self.ensure_one()
        # Environment.ref: https://www.odoo.com/documentation/18.0/developer/reference/backend/orm.html#odoo.api.Environment.ref
        for xmlid, codigo in UNIDADES_FISCAIS.items():
            if self.uom_id == self.env.ref(xmlid, raise_if_not_found=False):
                return codigo
        return False

    def _nfe_pendencias(self):
        """Pendências deste item, prefixadas pelo produto."""
        self.ensure_one()
        rotulo = self.descricao or (
            self.product_id.display_name if self.product_id else "item sem produto"
        )
        faltando = []
        if not self.product_id:
            faltando.append("produto")
        if not self.uom_id:
            faltando.append("unidade")
        elif not self._nfe_unidade_fiscal():
            faltando.append("mapeamento da unidade fiscal (%s)" % self.uom_id.name)
        if not self.quantidade:
            faltando.append("quantidade realizada")
        if self.custo_unitario <= 0:
            faltando.append("custo unitário")
        if not self.ncm:
            faltando.append("NCM")
        if not self.cfop:
            faltando.append("CFOP")
        if not self.origem:
            faltando.append("origem")
        if not self.icms_cst_csosn:
            faltando.append("ICMS (CST/CSOSN)")
        if not self.pis_cst:
            faltando.append("CST PIS")
        if not self.cofins_cst:
            faltando.append("CST COFINS")
        pendencias = [
            "Produto %s: %s ausente." % (rotulo, nome) for nome in faltando
        ]
        # Emissão v1 do middleware só emite alíquota zero (contrato 09/12):
        # CST fora da whitelist entra no webhook e FALHA na emissão
        # (erro_fiscal) — bloqueia aqui pra não criar nota presa.
        if self.icms_cst_csosn and self.icms_cst_csosn not in CSOSN_EMISSAO_V1:
            pendencias.append(
                "Produto %s: ICMS (CST/CSOSN) '%s' fora da emissão v1 "
                "(somente %s)." % (
                    rotulo, self.icms_cst_csosn, ", ".join(CSOSN_EMISSAO_V1),
                )
            )
        if self.pis_cst and self.pis_cst != CST_PISCOFINS_EMISSAO_V1:
            pendencias.append(
                "Produto %s: CST PIS '%s' fora da emissão v1 (somente '%s')."
                % (rotulo, self.pis_cst, CST_PISCOFINS_EMISSAO_V1)
            )
        if self.cofins_cst and self.cofins_cst != CST_PISCOFINS_EMISSAO_V1:
            pendencias.append(
                "Produto %s: CST COFINS '%s' fora da emissão v1 (somente '%s')."
                % (rotulo, self.cofins_cst, CST_PISCOFINS_EMISSAO_V1)
            )
        return pendencias

    @api.depends('quantidade', 'custo_unitario', 'currency_id')
    def _compute_total_linha(self):
        """Quantidade × custo arredondado pela moeda da empresa emitente.

        O custo unitário NÃO é arredondado: arredondar antes de multiplicar
        desvia o total em centavos (ex.: 3,333 × 3 = 9,999 → 10,00).
        """
        for linha in self:
            linha.total_linha = linha.currency_id.round(
                linha.quantidade * linha.custo_unitario
            )

# -*- coding: utf-8 -*-
"""Aba **NF-e** da página da empresa (ticket 02, revisão 18/11 — DEC-010).

A aba é só uma JANELA para o registro ``nfe.config`` da empresa: mesmo dado,
fonte única. Nada é gravado em ``res.company`` — os valores são roteados para
o ``nfe.config`` no ``write()``, então o Responsável fiscal preenche a aba sem
ganhar administração geral de empresas, e a aba Fiscal NFC-e
(``x_ambiente_fiscal``, ``x_csc_*``, ``x_endereco_linha*``) fica intocada.

Por que campos próprios em vez de ``related``: os campos da aba precisam ser
gravados num ÚNICO ``write`` do ``nfe.config`` — a marca de "Conferida" só
"vence" o desmarque quando está no mesmo write dos campos tributários
(``nfe_config.write``). Campos ``related`` escreveriam um a um.
"""

from odoo import api, fields, models

from .nfe_config import (
    AMBIENTE_SELECTION,
    CRT_SELECTION,
    FINALIDADE_SELECTION,
    IND_IE_DEST_SELECTION,
    UF_IBGE_SELECTION,
)
from .campos_fiscais import CST_PIS_COFINS, ICMS_CST_CSOSN_SELECTION, ORIGEM_SELECTION

GRUPO_RESPONSAVEL_FISCAL = 'meu_modulo_fiscal.group_nfe_responsavel_fiscal'
GRUPO_SISTEMA = 'base.group_system'

# Campo da aba (res.company) → campo da configuração (nfe.config).
CAMPOS_ABA_NFE = {
    'x_nfe_razao_social': 'razao_social',
    'x_nfe_nome_fantasia': 'nome_fantasia',
    'x_nfe_cnpj': 'cnpj',
    'x_nfe_ie': 'ie',
    'x_nfe_ind_ie_dest': 'ind_ie_dest',
    'x_nfe_crt': 'crt',
    'x_nfe_telefone': 'telefone',
    'x_nfe_email_fiscal': 'email_fiscal',
    'x_nfe_inscricao_municipal': 'inscricao_municipal',
    'x_nfe_cnae': 'cnae',
    'x_nfe_iest': 'iest',
    'x_nfe_isuf': 'isuf',
    'x_nfe_logradouro': 'logradouro',
    'x_nfe_numero': 'numero',
    'x_nfe_complemento': 'complemento',
    'x_nfe_bairro': 'bairro',
    'x_nfe_municipio': 'municipio',
    'x_nfe_ibge_municipio': 'ibge_municipio',
    'x_nfe_uf': 'uf',
    'x_nfe_cep': 'cep',
    'x_nfe_ambiente': 'ambiente',
    'x_nfe_serie': 'serie',
    'x_nfe_natureza_operacao': 'natureza_operacao',
    'x_nfe_finalidade': 'finalidade',
    'x_nfe_cfop': 'cfop',
    'x_nfe_icms_cst_csosn': 'icms_cst_csosn',
    'x_nfe_origem': 'origem',
    'x_nfe_pis_cst': 'pis_cst',
    'x_nfe_cofins_cst': 'cofins_cst',
    'x_nfe_conferida': 'conferida',
}


class ResCompany(models.Model):
    _inherit = 'res.company'

    # ── Identificação fiscal ─────────────────────────────────────────────────
    x_nfe_razao_social = fields.Char(
        string="Razão social fiscal", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_nome_fantasia = fields.Char(
        string="Nome fantasia", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_cnpj = fields.Char(string="CNPJ (NF-e)", compute='_compute_aba_nfe', readonly=False)
    x_nfe_ie = fields.Char(
        string="Inscrição Estadual (NF-e)", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_ind_ie_dest = fields.Selection(
        IND_IE_DEST_SELECTION, string="Situação perante o ICMS (indIEDest)",
        compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_crt = fields.Selection(
        CRT_SELECTION, string="CRT", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_telefone = fields.Char(
        string="Telefone", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_email_fiscal = fields.Char(
        string="E-mail fiscal", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_inscricao_municipal = fields.Char(
        string="Inscrição municipal (IM)", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_cnae = fields.Char(string="CNAE fiscal", compute='_compute_aba_nfe', readonly=False)
    x_nfe_iest = fields.Char(
        string="IE do substituto tributário (IEST)", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_isuf = fields.Char(
        string="Inscrição SUFRAMA (ISUF)", compute='_compute_aba_nfe', readonly=False,
    )

    # ── Endereço fiscal estruturado ──────────────────────────────────────────
    x_nfe_logradouro = fields.Char(
        string="Logradouro", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_numero = fields.Char(string="Número", compute='_compute_aba_nfe', readonly=False)
    x_nfe_complemento = fields.Char(
        string="Complemento", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_bairro = fields.Char(string="Bairro", compute='_compute_aba_nfe', readonly=False)
    x_nfe_municipio = fields.Char(
        string="Município", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_ibge_municipio = fields.Char(
        string="Código IBGE do município", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_uf = fields.Selection(
        UF_IBGE_SELECTION, string="UF", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_cep = fields.Char(string="CEP", compute='_compute_aba_nfe', readonly=False)

    # ── Parâmetros da NF-e ───────────────────────────────────────────────────
    x_nfe_ambiente = fields.Selection(
        AMBIENTE_SELECTION, string="Ambiente NF-e",
        compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_serie = fields.Integer(
        string="Série pretendida", compute='_compute_aba_nfe', readonly=False,
    )

    # ── Operação de transferência ────────────────────────────────────────────
    x_nfe_natureza_operacao = fields.Char(
        string="Natureza da operação", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_finalidade = fields.Selection(
        FINALIDADE_SELECTION, string="Finalidade",
        compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_cfop = fields.Char(string="CFOP", compute='_compute_aba_nfe', readonly=False)
    x_nfe_icms_cst_csosn = fields.Selection(
        ICMS_CST_CSOSN_SELECTION, string="ICMS (CST/CSOSN)",
        compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_origem = fields.Selection(
        ORIGEM_SELECTION, string="Origem da mercadoria",
        compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_pis_cst = fields.Selection(
        CST_PIS_COFINS, string="CST PIS", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_cofins_cst = fields.Selection(
        CST_PIS_COFINS, string="CST COFINS", compute='_compute_aba_nfe', readonly=False,
    )
    x_nfe_conferida = fields.Boolean(
        string="Conferida", compute='_compute_aba_nfe', readonly=False,
    )

    # ── Leitura: a fonte é a configuração NF-e da empresa ────────────────────
    def _compute_aba_nfe(self):
        """Expõe o ``nfe.config`` da própria empresa na aba.

        Usuário sem acesso à configuração (ou empresa fora das permitidas)
        vê os campos vazios; a record rule do ``nfe.config`` continua sendo o
        filtro, sem ``sudo`` que a furaria.
        """
        pode_ler = (
            self.env.su
            or self.env.user.has_group(GRUPO_RESPONSAVEL_FISCAL)
            or self.env.user.has_group(GRUPO_SISTEMA)
        )
        for company in self:
            config = (
                self.env['nfe.config'].search(
                    [('company_id', '=', company.id)], limit=1
                ) if pode_ler else self.env['nfe.config']
            )
            for campo_empresa, campo_config in CAMPOS_ABA_NFE.items():
                company[campo_empresa] = config[campo_config] if config else False

    # ── Escrita: roteia a aba para a configuração (fonte única) ──────────────
    def write(self, vals):
        vals_config = {
            CAMPOS_ABA_NFE[campo]: valor
            for campo, valor in vals.items()
            if campo in CAMPOS_ABA_NFE
        }
        if vals_config:
            # A configuração é gravada num write único (a marca "Conferida"
            # depende disso) e ANTES do write da empresa, que pode nem
            # acontecer (o Responsável fiscal não tem administração geral).
            vals = {
                campo: valor for campo, valor in vals.items()
                if campo not in CAMPOS_ABA_NFE
            }
            Config = self.env['nfe.config']
            for company in self:
                Config._nfe_obter_ou_criar(company).write(vals_config)
        if not vals:
            return True
        return super().write(vals)

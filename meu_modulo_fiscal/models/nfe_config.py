# -*- coding: utf-8 -*-
"""Configuração fiscal da NF-e modelo 55, por empresa (tickets 02 e 03).

Modelo próprio (não ``res.company``) por dois motivos:
  - a escrita em ``res.company`` é permissão administrativa ampla; o
    Responsável fiscal não deve ganhar isso para preencher dados fiscais;
  - a configuração é um registro por empresa, com record rule por
    ``company_ids`` do usuário.

FONTE ÚNICA (DEC-010, revisão 18/11): a mesma configuração é editada na aba
**NF-e** da página da empresa (``res_company_nfe.py``) e no atalho
Faturamento → NF-e → Configurações fiscais. Não existe segundo cadastro.

Identificação e endereço são dados PRÓPRIOS da NF-e: a nota é emitida pelo
middleware (Laravel + NFePHP), sem a Focus completar o endereço como faz na
NFC-e. Valores nativos da empresa (``x_cnpj``, ``x_ie``, telefone, UF) podem
sugerir um campo VAZIO na criação; depois disso não há sincronização — em
particular nada é escrito nos campos da aba Fiscal NFC-e
(``x_ambiente_fiscal``, ``x_csc_*``, ``x_endereco_linha*``).
"""

import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .campos_fiscais import CST_PIS_COFINS, ICMS_CST_CSOSN_SELECTION, ORIGEM_SELECTION

_logger = logging.getLogger(__name__)

# Códigos IBGE das UFs. Lista intencionalmente separada da usada em
# res.company.x_uf_codigo: aquele campo alimenta a chave da NFC-e no PDV e não
# pode ser tocado por esta feature (spec, decisão 7).
CRT_SELECTION = [
    ('1', '1 - Simples Nacional'),
    ('2', '2 - Simples Nacional (excesso de sublimite de receita bruta)'),
    ('3', '3 - Regime Normal'),
]

AMBIENTE_SELECTION = [
    ('homologacao', 'Homologação (Testes)'),
    ('producao', 'Produção'),
]

# indIEDest da NF-e (grupo dest). Não usa o padrão de consumidor final da
# NFC-e: aqui a empresa pode ser contribuinte, isenta ou não contribuinte.
IND_IE_DEST_SELECTION = [
    ('1', '1 - Contribuinte ICMS'),
    ('2', '2 - Isento de Inscrição Estadual'),
    ('9', '9 - Não contribuinte'),
]

# finNFe. Constante compartilhada entre a configuração e o snapshot da nota
# (o documento não repete a lista — review 17/11, sugestão).
FINALIDADE_SELECTION = [
    ('1', '1 - Normal'),
    ('2', '2 - Complementar'),
    ('3', '3 - Ajuste'),
    ('4', '4 - Devolução de mercadoria'),
]

UF_IBGE_SELECTION = [
    ('11', 'RO - Rondônia'), ('12', 'AC - Acre'), ('13', 'AM - Amazonas'),
    ('14', 'RR - Roraima'), ('15', 'PA - Pará'), ('16', 'AP - Amapá'),
    ('17', 'TO - Tocantins'), ('21', 'MA - Maranhão'), ('22', 'PI - Piauí'),
    ('23', 'CE - Ceará'), ('24', 'RN - Rio Grande do Norte'), ('25', 'PB - Paraíba'),
    ('26', 'PE - Pernambuco'), ('27', 'AL - Alagoas'), ('28', 'SE - Sergipe'),
    ('29', 'BA - Bahia'), ('31', 'MG - Minas Gerais'), ('32', 'ES - Espírito Santo'),
    ('33', 'RJ - Rio de Janeiro'), ('35', 'SP - São Paulo'), ('41', 'PR - Paraná'),
    ('42', 'SC - Santa Catarina'), ('43', 'RS - Rio Grande do Sul'),
    ('50', 'MS - Mato Grosso do Sul'), ('51', 'MT - Mato Grosso'),
    ('52', 'GO - Goiás'), ('53', 'DF - Distrito Federal'),
]


class NfeConfig(models.Model):
    _name = 'nfe.config'
    _description = 'Configuração fiscal da NF-e modelo 55'
    _rec_name = 'company_id'
    _order = 'company_id'

    company_id = fields.Many2one(
        'res.company',
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        ondelete='cascade',
        index=True,
    )

    # ── Identificação fiscal (dado PRÓPRIO da NF-e — DEC-010) ────────────────
    razao_social = fields.Char(
        string="Razão social fiscal",
        help="Razão social da empresa para a NF-e (xNome). Distinta do nome de "
             "exibição do Odoo: um sufixo interno como 'RIO PRETO' não faz parte "
             "da razão social.",
    )
    nome_fantasia = fields.Char(
        string="Nome fantasia",
        help="xFant do emitente, quando informado.",
    )
    cnpj = fields.Char(
        string="CNPJ",
        help="CNPJ da empresa para a NF-e. Independente do CNPJ da aba Fiscal "
             "NFC-e a partir desta configuração.",
    )
    ie = fields.Char(
        string="Inscrição Estadual (IE)",
        help="Inscrição Estadual desta empresa. Na destinatária, compatível com a "
             "situação perante o ICMS.",
    )
    ind_ie_dest = fields.Selection(
        IND_IE_DEST_SELECTION,
        string="Situação perante o ICMS (indIEDest)",
        help="Indicador do destinatário na NF-e. Usado quando esta empresa é a "
             "destinatária da transferência.",
    )
    crt = fields.Selection(
        selection=CRT_SELECTION,
        string="CRT",
        help="Código de Regime Tributário da empresa. Confirme o regime com o contador.",
    )
    telefone = fields.Char(string="Telefone")
    email_fiscal = fields.Char(
        string="E-mail fiscal",
        help="Contato fiscal da empresa. Na destinatária alimenta o e-mail da nota.",
    )
    inscricao_municipal = fields.Char(string="Inscrição municipal (IM)")
    cnae = fields.Char(string="CNAE fiscal")
    iest = fields.Char(string="IE do substituto tributário (IEST)")
    isuf = fields.Char(
        string="Inscrição SUFRAMA (ISUF)",
        help="Usada quando o destinatário é beneficiado pelo regime de SUFRAMA.",
    )

    # ── Endereço fiscal estruturado ──────────────────────────────────────────
    logradouro = fields.Char(string="Logradouro")
    numero = fields.Char(
        string="Número",
        help="Texto: aceita indicação explícita de 'S/N' quando for a realidade do endereço.",
    )
    complemento = fields.Char(string="Complemento")
    bairro = fields.Char(string="Bairro")
    municipio = fields.Char(string="Município")
    ibge_municipio = fields.Char(
        string="Código IBGE do município",
        help="Código IBGE (cMun) do município do estabelecimento, 7 dígitos.",
    )
    uf = fields.Selection(UF_IBGE_SELECTION, string="UF")
    cep = fields.Char(string="CEP", help="CEP do estabelecimento, 8 dígitos.")

    # ── Parâmetros da NF-e ───────────────────────────────────────────────────
    ambiente = fields.Selection(
        selection=AMBIENTE_SELECTION,
        string="Ambiente NF-e",
        default='homologacao',
        required=True,
        help="Ambiente da NF-e modelo 55. Independente do ambiente da NFC-e do PDV.",
    )
    serie = fields.Integer(
        string="Série pretendida",
        default=5,
        help="Série da NF-e. Referência: 5 para operações na mesma UF e 6 para "
             "UF diferente. A numeração definitiva é controlada pelo middleware.",
    )

    # ── Operação de transferência (ticket 03) ────────────────────────────────
    # Valores iniciais são a referência vista no vídeo (CFOP 5152, CSOSN 102,
    # PIS/COFINS 07) e valem como SUGESTÃO: a configuração nasce com
    # ``conferida = False`` e depende do responsável fiscal + contador.
    natureza_operacao = fields.Char(
        string="Natureza da operação",
        default="Transferência de mercadoria",
    )
    finalidade = fields.Selection(
        FINALIDADE_SELECTION,
        string="Finalidade",
        default='1',
    )
    cfop = fields.Char(
        string="CFOP",
        default='5152',
        help="Operação estadual (mesma UF), série 5. Referência: 5152. "
             "Confirme com o contador.",
    )
    icms_cst_csosn = fields.Selection(
        ICMS_CST_CSOSN_SELECTION,
        string="ICMS (CST/CSOSN)",
        default='102',
    )
    origem = fields.Selection(
        ORIGEM_SELECTION,
        string="Origem da mercadoria",
        default='0',
    )
    pis_cst = fields.Selection(CST_PIS_COFINS, string="CST PIS", default='07')
    cofins_cst = fields.Selection(CST_PIS_COFINS, string="CST COFINS", default='07')
    conferida = fields.Boolean(
        string="Conferida",
        default=False,
        copy=False,
        help="Marcada pelo Responsável fiscal depois de conferir a operação "
             "com o contador. Qualquer alteração tributária desmarca.",
    )

    # Campos cuja alteração desmarca a conferência (spec, decisão 4).
    CAMPOS_TRIBUTARIOS = (
        'natureza_operacao', 'finalidade', 'cfop',
        'icms_cst_csosn', 'origem', 'pis_cst', 'cofins_cst',
    )

    _sql_constraints = [
        ('company_uniq', 'unique(company_id)',
         'Já existe uma configuração de NF-e para esta empresa.'),
    ]

    # ── Validações de formato ────────────────────────────────────────────────
    # Sem ``size`` nos campos: Char com ``size`` TRUNCA silenciosamente antes
    # da constraint (o CFOP 51520 virava 5152 válido no ciclo 1).
    @api.constrains('cnpj')
    def _check_cnpj(self):
        for config in self:
            if config.cnpj and (
                len(config.cnpj) != 14 or not config.cnpj.isalnum()
            ):
                raise ValidationError(
                    _("O CNPJ da NF-e deve ter 14 caracteres (dígitos; letras quando "
                      "admitidas pelo leiaute), sem pontuação.")
                )

    @api.constrains('ibge_municipio')
    def _check_ibge_municipio(self):
        for config in self:
            if config.ibge_municipio and (
                len(config.ibge_municipio) != 7 or not config.ibge_municipio.isdigit()
            ):
                raise ValidationError(
                    _("O código IBGE do município deve ter 7 dígitos.")
                )

    @api.constrains('cep')
    def _check_cep(self):
        for config in self:
            if config.cep and (len(config.cep) != 8 or not config.cep.isdigit()):
                raise ValidationError(
                    _("O CEP deve ter 8 dígitos (zeros iniciais preservados, sem pontuação).")
                )

    @api.constrains('cfop')
    def _check_cfop(self):
        for config in self:
            if config.cfop and (len(config.cfop) != 4 or not config.cfop.isdigit()):
                raise ValidationError(_("O CFOP deve ter 4 dígitos numéricos."))

    # ── Criar / obter ────────────────────────────────────────────────────────
    @api.model
    def _nfe_sugestoes_da_empresa(self, empresa, existentes):
        """Sugestões iniciais a partir do cadastro nativo — só campo VAZIO.

        Sem parse de texto livre: ``x_endereco_linha1`` mistura logradouro e
        número. Razão social NÃO é sugerida do nome de exibição (que pode
        carregar sufixo interno da filial).
        """
        if not empresa:
            return {}
        # Só sugere CNPJ normalizado e com 14 caracteres: um valor nativo
        # inválido não pode impedir a criação/upgrade da configuração.
        cnpj = ''.join(
            caractere for caractere in (empresa.x_cnpj or '') if caractere.isalnum()
        )
        sugestoes = {
            'cnpj': cnpj if len(cnpj) == 14 else False,
            'ie': empresa.x_ie,
            'telefone': empresa.phone,
            'uf': empresa.x_uf_codigo,
        }
        return {
            campo: valor
            for campo, valor in sugestoes.items()
            if valor and not existentes.get(campo)
        }

    @api.model_create_multi
    def create(self, vals_list):
        novos = []
        for vals in vals_list:
            vals = dict(vals)
            empresa = (
                self.env['res.company'].browse(vals['company_id'])
                if vals.get('company_id') else self.env.company
            )
            vals.update(self._nfe_sugestoes_da_empresa(empresa, vals))
            novos.append(vals)
        return super().create(novos)

    @api.model
    def _nfe_obter_ou_criar(self, empresa):
        """Configuração da empresa, criada na primeira vez (aba NF-e)."""
        config = self.search([('company_id', '=', empresa.id)], limit=1)
        if not config:
            config = self.create({'company_id': empresa.id})
        return config

    @api.model
    def _nfe_preencher_sugestoes(self):
        """Preenche campos VAZIOS a partir do cadastro nativo.

        Roda no install/upgrade (``data/nfe_config_sugestoes.xml``), nunca
        sobrescreve valor já preenchido e não toca nos campos da NFC-e — é o
        que preserva as configurações existentes no ``-u`` (critério 12).
        """
        for config in self.sudo().search([]):
            vals = self._nfe_sugestoes_da_empresa(config.company_id, {
                'cnpj': config.cnpj,
                'ie': config.ie,
                'telefone': config.telefone,
                'uf': config.uf,
            })
            if not vals:
                continue
            try:
                config.write(vals)
            except ValidationError:
                # Configuração existente com valor fora do formato novo: não
                # impede o upgrade — a pendência aparece na validação da nota.
                _logger.warning(
                    "NF-e: sugestões não aplicadas à configuração da empresa %s",
                    config.company_id.name,
                )

    # ── Conferência ──────────────────────────────────────────────────────────
    def write(self, vals):
        """Alterar dado tributário desmarca a conferência anterior.

        A cópia de ``vals`` evita mutar o dict do chamador. Marcar
        ``conferida`` EXPLICITAMENTE no mesmo write vence: o responsável
        fiscal está confirmando justamente os valores novos (é o caso do
        form: ajusta o campo e marca "Conferida" antes de salvar). A aba
        NF-e da empresa agrupa os campos num único write para preservar isso.
        """
        if 'conferida' not in vals and any(campo in vals for campo in self.CAMPOS_TRIBUTARIOS):
            vals = dict(vals, conferida=False)
        return super().write(vals)

    # ── Sugestões iniciais (nunca parse) ─────────────────────────────────────
    @api.onchange('company_id')
    def _onchange_company_id_uf(self):
        """Sugere UF, CNPJ, IE e telefone quando ainda estiverem vazios.

        Não sugere logradouro a partir de ``x_endereco_linha1``: o texto livre
        da NFC-e mistura logradouro e número ("Av. 7 DE SETEMBRO, 767") e
        gravar isso como logradouro colocaria o número no campo errado. Sem
        parse de texto: o responsável fiscal preenche os campos estruturados.
        """
        for config in self:
            sugestoes = self._nfe_sugestoes_da_empresa(config.company_id, {
                'cnpj': config.cnpj,
                'ie': config.ie,
                'telefone': config.telefone,
                'uf': config.uf,
            })
            for campo, valor in sugestoes.items():
                setattr(config, campo, valor)

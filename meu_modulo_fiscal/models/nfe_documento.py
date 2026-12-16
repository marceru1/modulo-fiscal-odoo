# -*- coding: utf-8 -*-
"""NF-e modelo 55: documento fiscal próprio, originado na transferência.

NUNCA ``account.move``: o crediário usa a fatura nativa e este fluxo é outro
documento (spec, decisão 3). O vínculo com a transferência é obrigatório e
único — um picking gera no máximo uma nota (DEC-004).

Idempotência: o clique repetido é resolvido por um ``unique(picking_id)`` no
banco, com ``savepoint`` + ``IntegrityError`` para o caso de dois usuários
criarem ao mesmo tempo (o segundo cai no registro do primeiro). Não há
``with_for_update`` porque o registro ainda não existe quando a corrida
começa — o lock não teria o que travar.

Dados do documento são SNAPSHOT: preenchidos na primeira preparação e não
recalculados ao reabrir (tickets 05 e 07 completam os valores).
"""

import logging
import re

import requests
from psycopg2 import IntegrityError

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare

from .campos_fiscais import CST_PIS_COFINS, ICMS_CST_CSOSN_SELECTION, ORIGEM_SELECTION
from .nfe_config import (
    AMBIENTE_SELECTION,
    CRT_SELECTION,
    FINALIDADE_SELECTION,
    IND_IE_DEST_SELECTION,
    UF_IBGE_SELECTION,
)
from .nfe_danfe import classificar_resposta_danfe

_logger = logging.getLogger(__name__)

NFE_STATE_SELECTION = [
    ('rascunho', 'Rascunho'),
    ('validada', 'Validada'),
    ('enviada', 'Enviada ao middleware'),
]

# Path do webhook NF-e do middleware (contrato nfe-webhook-api-contrato,
# 09/12/2026). A base URL é a MESMA do webhook do PDV (meu_modulo_fiscal.
# middleware_url); só trocam o path e o token.
NFE_WEBHOOK_PATH = '/api/odoo/nfe'

# Path do GET do DANFE (contrato nfe-danfe-impressao, 16/12/2026): mesma
# base URL e token próprio do webhook NF-e; o documento_id vem do recibo.
# A matriz de respostas é classificada em models/nfe_danfe.py (função pura,
# provável fora do Odoo).
NFE_DANFE_PATH = '/api/odoo/nfe/%s/danfe'

# Whitelist de tributos da emissão v1: o webhook aceita qualquer CST (store
# cru), mas a EMISSÃO v1 do middleware só emite alíquota zero (CSOSN
# 102/103/400 + PIS/COFINS 07). Nota fora da whitelist que entrar no
# middleware é nota presa: o Odoo bloqueia na própria validação (contrato,
# item 5 de "esperado do lado do Odoo").
CSOSN_EMISSAO_V1 = ('102', '103', '400')
CST_PISCOFINS_EMISSAO_V1 = '07'

# Sigla da UF → código IBGE usado no nfe.config/snapshot.
UF_POR_SIGLA = {
    rotulo.split(' - ')[0].strip().upper(): codigo
    for codigo, rotulo in UF_IBGE_SELECTION
}
SIGLA_POR_UF = {codigo: sigla for sigla, codigo in UF_POR_SIGLA.items()}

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


class NfeDocumento(models.Model):
    _name = 'nfe.documento'
    _description = 'NF-e modelo 55 originada em transferência'
    _order = 'id desc'

    name = fields.Char(
        string="Referência",
        default=lambda self: self._nfe_proxima_referencia(),
        copy=False,
        readonly=True,
        index=True,
    )
    picking_id = fields.Many2one(
        'stock.picking',
        string="Transferência",
        required=True,
        ondelete='restrict',
        index=True,
        readonly=True,
    )
    # Emitente = empresa responsável pela movimentação (picking_type.company_id);
    # NUNCA a empresa ativa na interface nem o campo Empresa do picking.
    company_id = fields.Many2one(
        'res.company',
        string="Emitente",
        related='picking_id.company_id',
        store=True,
        readonly=True,
        index=True,
    )
    filial_id = fields.Many2one('res.company', string="Filial destinatária", readonly=True)
    state = fields.Selection(
        NFE_STATE_SELECTION,
        string="Situação",
        default='rascunho',
        required=True,
        readonly=True,
    )

    # ── Snapshot fiscal do emitente (config da empresa, ticket 07) ───────────
    emitente_razao_social = fields.Char(string="Razão social (emitente)")
    emitente_nome_fantasia = fields.Char(string="Nome fantasia (emitente)")
    emitente_cnpj = fields.Char(string="CNPJ do emitente")
    emitente_ie = fields.Char(string="IE do emitente")
    emitente_ind_ie_dest = fields.Selection(
        IND_IE_DEST_SELECTION, string="Situação perante o ICMS (emitente)",
    )
    emitente_crt = fields.Selection(CRT_SELECTION, string="CRT do emitente")
    emitente_telefone = fields.Char(string="Telefone (emitente)")
    emitente_email_fiscal = fields.Char(string="E-mail fiscal (emitente)")
    emitente_inscricao_municipal = fields.Char(string="Inscrição municipal (emitente)")
    emitente_cnae = fields.Char(string="CNAE fiscal (emitente)")
    emitente_iest = fields.Char(string="IEST (emitente)")
    emitente_isuf = fields.Char(string="ISUF (emitente)")
    emitente_ibge_municipio = fields.Char(string="IBGE do município (emitente)")
    emitente_logradouro = fields.Char(string="Logradouro (emitente)")
    emitente_numero = fields.Char(string="Número (emitente)")
    emitente_bairro = fields.Char(string="Bairro (emitente)")
    emitente_complemento = fields.Char(string="Complemento (emitente)")
    emitente_municipio = fields.Char(string="Município (emitente)")
    emitente_uf = fields.Selection(UF_IBGE_SELECTION, string="UF (emitente)")
    emitente_cep = fields.Char(string="CEP (emitente)")
    ambiente = fields.Selection(AMBIENTE_SELECTION, string="Ambiente")
    serie = fields.Integer(string="Série")
    natureza_operacao = fields.Char(string="Natureza da operação")
    tipo_operacao = fields.Selection(
        [('0', '0 - Entrada'), ('1', '1 - Saída')],
        string="Tipo de operação", default='1',
    )
    finalidade = fields.Selection(FINALIDADE_SELECTION, string="Finalidade")

    # ── Snapshot fiscal da destinatária (config da filial, ticket 07) ────────
    destinataria_razao_social = fields.Char(string="Razão social (destinatária)")
    destinataria_nome_fantasia = fields.Char(string="Nome fantasia (destinatária)")
    destinataria_cnpj = fields.Char(string="CNPJ da destinatária")
    destinataria_ie = fields.Char(string="IE da destinatária")
    destinataria_ind_ie_dest = fields.Selection(
        IND_IE_DEST_SELECTION, string="Situação perante o ICMS (destinatária)",
    )
    destinataria_crt = fields.Selection(CRT_SELECTION, string="CRT da destinatária")
    destinataria_telefone = fields.Char(string="Telefone (destinatária)")
    destinataria_email_fiscal = fields.Char(string="E-mail fiscal (destinatária)")
    destinataria_inscricao_municipal = fields.Char(string="Inscrição municipal (destinatária)")
    destinataria_cnae = fields.Char(string="CNAE fiscal (destinatária)")
    destinataria_iest = fields.Char(string="IEST (destinatária)")
    destinataria_isuf = fields.Char(string="ISUF (destinatária)")
    destinataria_ibge_municipio = fields.Char(string="IBGE do município (destinatária)")
    destinataria_logradouro = fields.Char(string="Logradouro (destinatária)")
    destinataria_numero = fields.Char(string="Número (destinatária)")
    destinataria_bairro = fields.Char(string="Bairro (destinatária)")
    destinataria_complemento = fields.Char(string="Complemento (destinatária)")
    destinataria_municipio = fields.Char(string="Município (destinatária)")
    destinataria_uf = fields.Selection(UF_IBGE_SELECTION, string="UF (destinatária)")
    destinataria_cep = fields.Char(string="CEP (destinatária)")

    # ── Dados complementares ─────────────────────────────────────────────────
    modalidade_frete = fields.Selection(
        selection=[
            ('0', '0 - Emitente'),
            ('1', '1 - Destinatária'),
            ('2', '2 - Terceiros'),
            ('3', '3 - Próprio, por conta do remetente'),
            ('4', '4 - Próprio, por conta da destinatária'),
            ('9', '9 - Sem ocorrência de transporte'),
        ],
        string="Modalidade do frete",
        default='9',
    )
    transportadora = fields.Char(string="Transportadora")
    forma_pagamento = fields.Selection(
        selection=[
            ('sem_pagamento', 'Sem pagamento'),
            ('0', '0 - À vista'),
            ('1', '1 - A prazo'),
            ('2', '2 - Outros'),
        ],
        string="Forma de pagamento",
        default='2',
        required=True,
    )
    valor_pagamento = fields.Monetary(
        string="Valor do pagamento",
        default=0.0,
        currency_field='currency_id',
    )
    informacoes_adicionais = fields.Text(string="Informações adicionais")
    pendencias = fields.Text(
        string="Pendências",
        readonly=True,
        help="Resultado da última conferência local (Validar NF-e). "
             "Pendência mantém a nota em Rascunho.",
    )
    divergente = fields.Boolean(
        string="Divergente da transferência",
        compute='_compute_divergencia',
        help="A origem mudou depois da preparação: a nota precisa ser "
             "atualizada explicitamente antes de nova validação.",
    )
    divergencia_detalhe = fields.Text(
        string="Divergências com a transferência",
        compute='_compute_divergencia',
        readonly=True,
    )

    data_movimentacao = fields.Datetime(string="Data da movimentação", readonly=True)
    data_preparacao = fields.Datetime(
        string="Data de preparação",
        default=fields.Datetime.now,
        readonly=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string="Moeda",
        related='company_id.currency_id',
    )
    total_produtos = fields.Monetary(
        string="Total dos produtos",
        compute='_compute_total_produtos',
        store=True,
        currency_field='currency_id',
    )
    linha_ids = fields.One2many(
        'nfe.documento.linha',
        'documento_id',
        string="Produtos",
        readonly=True,
    )

    # Recibo do webhook NF-e: a resposta do POST é recibo de fila — NUNCA
    # autorização. Chave, número, protocolo e XML chegam DEPOIS pelo callback
    # de retorno (contrato a fechar na fase do emissor).
    nfe_middleware_documento_id = fields.Integer(
        string="Documento no middleware",
        readonly=True,
        help="ID do documento registrado no middleware no momento do POST. "
             "Não é número fiscal: a numeração é controlada pelo middleware.",
    )
    nfe_enviada_em = fields.Datetime(
        string="Enviada ao middleware em",
        readonly=True,
    )

    _sql_constraints = [
        ('picking_uniq', 'unique(picking_id)',
         'Já existe uma NF-e para esta transferência.'),
    ]

    # Dados fiscais e de endereço: qualquer usuário interno corrige.
    # O snapshot vem da configuração na preparação.
    CAMPOS_FISCAIS = (
        'emitente_razao_social', 'emitente_nome_fantasia',
        'emitente_cnpj', 'emitente_ie', 'emitente_ind_ie_dest',
        'emitente_crt', 'emitente_telefone', 'emitente_email_fiscal',
        'emitente_inscricao_municipal', 'emitente_cnae', 'emitente_iest',
        'emitente_isuf', 'emitente_ibge_municipio',
        'emitente_logradouro', 'emitente_numero', 'emitente_bairro',
        'emitente_complemento', 'emitente_municipio', 'emitente_uf', 'emitente_cep',
        'destinataria_razao_social', 'destinataria_nome_fantasia',
        'destinataria_cnpj', 'destinataria_ie', 'destinataria_ind_ie_dest',
        'destinataria_crt', 'destinataria_telefone', 'destinataria_email_fiscal',
        'destinataria_inscricao_municipal', 'destinataria_cnae',
        'destinataria_iest', 'destinataria_isuf',
        'destinataria_ibge_municipio', 'destinataria_logradouro',
        'destinataria_numero', 'destinataria_bairro', 'destinataria_complemento',
        'destinataria_municipio', 'destinataria_uf', 'destinataria_cep',
        'ambiente', 'serie', 'natureza_operacao', 'finalidade',
    )

    # Campos de ORIGEM e de CONTROLE: definidos pela transferência e pelos
    # métodos do próprio fluxo (Validar/Emitir/Atualizar). Escrita direta por
    # RPC fora de ``env.su`` é um bypass do ciclo de estados e da captura da
    # origem — rejeitada no servidor (review 17/11, Important 1).
    CAMPOS_ORIGEM = (
        'name', 'picking_id', 'company_id', 'filial_id', 'state',
        'pendencias', 'data_movimentacao', 'data_preparacao',
        'nfe_middleware_documento_id', 'nfe_enviada_em',
    )

    def write(self, vals):
        # Origem/estado só mudam pelos métodos aprovados (com sudo). Fora de
        # ``env.su``, escrever ``state``/``pendencias`` permitiria marcar uma
        # nota como Validada sem passar por nfe_validar().
        origem = [campo for campo in self.CAMPOS_ORIGEM if campo in vals]
        if origem and not self.env.su:
            raise UserError(
                _("Os campos de origem e situação da NF-e não podem ser alterados "
                  "diretamente: %s.") % ", ".join(origem)
            )
        fiscal = any(campo in vals for campo in self.CAMPOS_FISCAIS)
        if fiscal:
            # Correção fiscal em nota Validada exige nova validação
            # (spec, decisão 6): volta para Rascunho.
            if any(documento.state in ('validada', 'enviada') for documento in self):
                # Correção fiscal em nota Validada ou já Enviada exige nova
                # validação (spec, decisão 6): volta para Rascunho. Na nota
                # Enviada, a referência não muda — o reenvio posterior fica
                # seguro pela idempotência do middleware.
                vals = dict(vals, state='rascunho', pendencias=False)
        return super().write(vals)

    # ── Validação local (ticket 08) ──────────────────────────────────────────
    def nfe_validar(self):
        """Botão **Validar NF-e**: confere a nota e move Rascunho → Validada.

        Com qualquer pendência a nota CONTINUA em Rascunho e a lista fica
        gravada no campo Pendências (visível na nota). A validação é local:
        não é autorização fiscal.
        """
        self.ensure_one()
        pendencias = self._nfe_pendencias()
        if pendencias:
            # Pendência mantém (ou devolve) a nota em Rascunho: nota com
            # pendência não pode estar Validada. ``sudo``: ``state`` e
            # ``pendencias`` são transições controladas (guarda do write).
            self.sudo().write({
                'state': 'rascunho',
                'pendencias': "\n".join(pendencias),
            })
            # Recarrega o form para o operador ver as pendências gravadas.
            return self._nfe_acao_reabrir()
        self.sudo().write({'state': 'validada', 'pendencias': False})
        return True

    def _nfe_acao_reabrir(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _("NF-e"),
            'res_model': 'nfe.documento',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def nfe_atualizar_cadastro(self):
        """Botão **Atualizar cadastro**: recaptura a identificação e os
        endereços do emitente e da destinatária a partir das abas NF-e.

        A ação é EXPLÍCITA (spec, seção 4 "Transição"): mudanças de cadastro
        nunca atualizam a nota sozinhas. Preserva itens, quantidades e
        custos — a origem continua sendo responsabilidade de **Atualizar da
        transferência** (DEC-009). Devolve a nota a Rascunho.
        """
        self.ensure_one()
        config = self._nfe_config_da_empresa(self.company_id)
        vals = self._nfe_vals_emitente(self.picking_id, config)
        vals.update(self._nfe_vals_destinataria(self.picking_id))
        vals['filial_id'] = self.picking_id.x_nfe_filial_id.id
        vals.update({'state': 'rascunho', 'pendencias': False})
        self.sudo().write(vals)
        return self._nfe_acao_reabrir()

    # ── Emissão: transmissão server-side (contrato v1 do webhook NF-e) ───────
    def nfe_emitir(self):
        """Botão **Emitir** de uma nota Validada: transmite ao middleware.

        Repete a conferência no servidor (elegibilidade, acesso e
        consistência) e faz o POST no webhook NF-e (contrato
        ``.agents/specs/nfe-webhook-api-contrato.md`` do middleware). A
        resposta é RECIBO de fila — não é autorização: chave, número,
        protocolo e XML chegam depois pelo callback do middleware.
        """
        self.ensure_one()
        if self.state != 'validada':
            raise UserError(_("Somente uma NF-e Validada pode ser emitida."))
        pendencias = self._nfe_pendencias()
        if pendencias:
            raise UserError(
                _("A NF-e deixou de estar consistente:\n%s") % "\n".join(pendencias)
            )
        return self._nfe_enviar_middleware()

    def _nfe_config_base(self):
        """(base URL, token) da integração NF-e, lidos em runtime.

        Base URL MESMA do PDV (``meu_modulo_fiscal.middleware_url``); token
        PRÓPRIO (``meu_modulo_fiscal.nfe_webhook_secret``), nunca o secret do
        PDV. Sem fallback de os.environ — NF-e nova, fail-closed.
        """
        parametro = self.env['ir.config_parameter'].sudo()
        url = (parametro.get_param('meu_modulo_fiscal.middleware_url') or '').strip()
        if not url:
            raise UserError(_(
                "URL do middleware não configurada "
                "(meu_modulo_fiscal.middleware_url) — a NF-e não tem por onde ser enviada."
            ))
        token = (parametro.get_param('meu_modulo_fiscal.nfe_webhook_secret') or '').strip()
        if not token:
            raise UserError(_(
                "Token do webhook NF-e não configurado "
                "(meu_modulo_fiscal.nfe_webhook_secret). Ele é SEPARADO do "
                "secret do PDV; em dev/TEST o middleware usa '0000'."
            ))
        return url, token

    def _nfe_config_webhook(self):
        """(url completa, token) do webhook NF-e."""
        url, token = self._nfe_config_base()
        return url.rstrip('/') + NFE_WEBHOOK_PATH, token

    def _nfe_webhook_timeout(self):
        """Timeout do POST NF-e em segundos (default 10, configurável).

        A resposta é apenas o recibo: o middleware registra e enfileira — a
        autorização SEFAZ acontece na fila própria, depois.
        """
        param = self.env['ir.config_parameter'].sudo().get_param(
            'meu_modulo_fiscal.nfe_webhook_timeout'
        )
        try:
            valor = float(param) if param is not None and param != '' else 10.0
            return max(valor, 1)  # mínimo 1s (requests rejeita timeout <= 0)
        except (ValueError, TypeError):
            return 10.0

    def _nfe_corpo_resposta(self, resposta):
        """JSON do corpo, ou {} quando o corpo não é JSON (ex.: HTML do 429)."""
        try:
            return resposta.json() or {}
        except ValueError:
            return {}

    def _nfe_enviar_middleware(self):
        """POST do payload no webhook NF-e — a simulação do navegador
        (ticket 09) foi aposentada por transmissão server-side, com o MESMO
        JSON e o mesmo shape (contrato: não alterar o snapshot).

        Contrato das respostas:
        - 200 sucesso/ja_recebido → marca 'Enviada ao middleware' com o
          documento_id do recibo (reenvio é seguro: idempotência por
          nota.referencia);
        - 422 erro_fiscal → mensagem do erro direto ao operador;
        - 422 erro_validacao → bug no payload (triagem técnica);
        - 401/429/500 e falha de rede → a nota continua Validada: o botão
          pode ser clicado de novo.

        Nunca loga o token. A resposta NÃO traz chave/protocolo/XML — isso
        vem pelo callback de retorno (contrato a fechar na fase do emissor).
        """
        self.ensure_one()
        url, token = self._nfe_config_webhook()
        carga = self._nfe_preparar_envio()
        _logger.debug("[NF-e] %s: payload do POST: %r", self.name, carga)
        try:
            resposta = requests.post(
                url,
                json=carga,
                headers={'X-Webhook-Token': token},
                timeout=self._nfe_webhook_timeout(),
            )
        except requests.exceptions.RequestException as erro:
            _logger.warning(
                "[NF-e] %s: middleware inacessível (%s).",
                self.name, type(erro).__name__,
            )
            raise UserError(_(
                "Não foi possível falar com o middleware (%s). A nota continua "
                "Validada: resolvida a rede/config, clique Emitir de novo."
            ) % type(erro).__name__) from erro

        corpo = self._nfe_corpo_resposta(resposta)
        if resposta.status_code == 200:
            return self._nfe_recibo_enviada(corpo)
        if resposta.status_code == 422 and corpo.get('status') == 'erro_fiscal':
            # Recusa de NEGÓCIO (ex.: 'Emissor NF-e não configurado
            # (NFE_EMITENTE_CNPJ ausente).') — mensagem é pro operador.
            raise UserError(
                corpo.get('erro') or _("Recusa fiscal do middleware sem mensagem.")
            )
        if resposta.status_code == 422:
            # erro_validacao: payload fora do schema — bug do caller.
            _logger.warning(
                "[NF-e] %s: 422 erro_validacao: %s",
                self.name, corpo.get('errors'),
            )
            raise UserError(_(
                "O middleware recusou a ESTRUTURA do payload (erro_validacao) — "
                "não é problema fiscal do operador: triagem técnica necessária "
                "(detalhes no log do servidor)."
            ))
        if resposta.status_code == 401:
            _logger.warning("[NF-e] %s: 401 token recusado.", self.name)
            raise UserError(_(
                "Token do webhook NF-e recusado (401): confira o 'Token Webhook "
                "NF-e' nas configurações do Odoo e o env ODOO_NFE_WEBHOOK_SECRET "
                "do middleware. A nota continua Validada."
            ))
        if resposta.status_code == 429:
            _logger.warning("[NF-e] %s: 429 rate limit.", self.name)
            raise UserError(_(
                "Rate limit do middleware atingido (~60/min). Espere um minuto "
                "e clique Emitir de novo."
            ))
        _logger.warning(
            "[NF-e] %s: HTTP %s, corpo %s.",
            self.name, resposta.status_code, str(corpo)[:200],
        )
        raise UserError(_(
            "Falha interna no middleware (HTTP %s). Pode clicar Emitir de novo: "
            "o reenvio é seguro (idempotência por referência)."
        ) % resposta.status_code)

    def _nfe_recibo_enviada(self, corpo):
        """200 sucesso/ja_recebido: grava o recibo e informa o operador."""
        status = (corpo.get('status') or '').lower()
        if status not in ('sucesso', 'ja_recebido'):
            _logger.warning(
                "[NF-e] %s: 200 com corpo inesperado: %s",
                self.name, str(corpo)[:200],
            )
            raise UserError(_(
                "Middleware respondeu 200 com corpo inesperado: a nota NÃO foi "
                "marcada como enviada (detalhe no log do servidor)."
            ))
        documento_id = corpo.get('documento_id') or False
        self.sudo().write({
            'state': 'enviada',
            'nfe_middleware_documento_id': documento_id,
            'nfe_enviada_em': fields.Datetime.now(),
        })
        if status == 'ja_recebido':
            mensagem = _(
                "%(nota)s: reenvio OK — o middleware já tinha esta referência "
                "(idempotência), documento #%(documento)s."
            )
        else:
            mensagem = _(
                "%(nota)s: registrada no middleware e na fila de emissão "
                "(documento #%(documento)s)."
            )
        _logger.info(
            "[NF-e] %s: %s no middleware (documento_id=%s) — recibo, não autorização.",
            self.name, status, documento_id or '?',
        )
        mensagem = mensagem % {'nota': self.name, 'documento': documento_id or '?'}
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _("NF-e"),
                'message': mensagem + " " + _(
                    "Chave, número, protocolo e XML chegam depois, pelo "
                    "callback de retorno."
                ),
                'type': 'success',
                'sticky': False,
            },
        }

    # ── DANFE: consulta, anexo e abertura ────────────────────────────────────
    def nfe_imprimir_danfe(self):
        """Botão **Imprimir NF-e** da nota enviada: abre o DANFE.

        O DANFE é gerado NO MIDDLEWARE depois da autorização SEFAZ — o POST
        do Emitir devolve apenas o recibo de fila. O primeiro clique consulta
        ``GET /api/odoo/nfe/{documento_id}/danfe`` e grava o PDF como anexo
        da nota; os cliques seguintes reusam o anexo, sem novo HTTP.
        """
        self.ensure_one()
        if not self.nfe_middleware_documento_id:
            raise UserError(_(
                "Esta NF-e não tem documento no middleware: o DANFE só "
                "existe depois do Emitir, com o recibo (documento_id)."
            ))
        anexo = self._nfe_anexo_danfe()
        if anexo:
            return self._nfe_abrir_pdf(anexo)
        return self._nfe_baixar_danfe()

    def _nfe_nome_anexo_danfe(self):
        """Nome estável do anexo (a referência da nota é imutável)."""
        self.ensure_one()
        return "DANFE %s.pdf" % self.name

    def _nfe_anexo_danfe(self):
        """Anexo do DANFE desta nota (vazio enquanto não foi baixado)."""
        self.ensure_one()
        return self.env['ir.attachment'].sudo().search([
            ('res_model', '=', 'nfe.documento'),
            ('res_id', '=', self.id),
            ('name', '=', self._nfe_nome_anexo_danfe()),
        ], limit=1)

    def _nfe_abrir_pdf(self, anexo):
        """Abre o PDF em nova aba.

        O content controller do Odoo 18 (``/web/content/<int:id>``,
        addons/web/controllers/binary.py:66) reusa o acesso ao registro
        vinculado: o operador que lê a nota lê o anexo dela.
        """
        return {
            'type': 'ir.actions.act_url',
            'target': 'new',
            'url': '/web/content/%s' % anexo.id,
        }

    def _nfe_consultar_danfe(self):
        """GET do DANFE no middleware + classificação do desfecho.

        SEM ``UserError``: o chamador decide o desfecho (``_nfe_baixar_danfe``
        converte em mensagens pro operador; ``nfe_observar_danfe``, o polling
        pós-Emitir, devolve dict pro JavaScript). ``requests.RequestException``
        PROPAGA. Devolve {'classificacao', 'corpo', 'conteudo', 'status_code'}.
        """
        self.ensure_one()
        url_base, token = self._nfe_config_base()
        url = url_base.rstrip('/') + NFE_DANFE_PATH % self.nfe_middleware_documento_id
        _logger.debug("[NF-e] %s: GET do DANFE: %s", self.name, url)
        resposta = requests.get(
            url,
            headers={'X-Webhook-Token': token},
            timeout=self._nfe_webhook_timeout(),
        )
        corpo = self._nfe_corpo_resposta(resposta)
        return {
            'classificacao': classificar_resposta_danfe(
                resposta.status_code,
                resposta.headers.get('Content-Type'),
                corpo,
                bool(resposta.content),
            ),
            'corpo': corpo,
            'conteudo': resposta.content,
            'status_code': resposta.status_code,
        }

    def _nfe_baixar_danfe(self):
        """Consulta o DANFE no middleware e grava o anexo (primeiro clique).

        Contrato da rota (em implementação no middleware em 16/12/2026;
        a classificação pura está em ``models/nfe_danfe.py``):
        - 200 ``application/pdf`` com corpo → anexo ``ir.attachment`` + abre;
          cliques repetidos REUSAM o anexo (:meth:`nfe_imprimir_danfe`);
        - JSON ``status: 'rejeitada'`` + ``motivo`` → o motivo vai pro
          operador (o alias ``erro`` é aceito);
        - 200/202 sem PDF (JSON em preparação) → mensagem de nova tentativa;
        - 404 documento ausente, 401/403 token recusado e demais → triagem
          ou nova tentativa.

        Nunca loga o token. ``requests.get`` com o MESMO timeout do webhook.
        """
        self.ensure_one()
        try:
            consulta = self._nfe_consultar_danfe()
        except requests.exceptions.RequestException as erro:
            _logger.warning(
                "[NF-e] %s: middleware inacessível ao buscar DANFE (%s).",
                self.name, type(erro).__name__,
            )
            raise UserError(_(
                "Não foi possível falar com o middleware (%s). Resolvida a "
                "rede/config, clique Imprimir NF-e de novo."
            ) % type(erro).__name__) from erro

        classificacao = consulta['classificacao']
        corpo = consulta['corpo']

        if classificacao == 'pdf':
            return self._nfe_anexar_danfe(consulta['conteudo'])
        if classificacao == 'rejeitada':
            motivo = (
                corpo.get('motivo') or corpo.get('erro')
                or _("sem motivo informado pelo middleware.")
            )
            _logger.warning(
                "[NF-e] %s: DANFE indisponível — nota rejeitada (%s).",
                self.name, motivo,
            )
            raise UserError(
                _("NF-e rejeitada pelo middleware: %s") % motivo
            )
        if classificacao == 'pdf_vazio':
            _logger.warning(
                "[NF-e] %s: 200 application/pdf com corpo vazio.", self.name,
            )
            raise UserError(_(
                "O middleware respondeu com o DANFE vazio. Tente novamente; "
                "persistindo, é triagem técnica."
            ))
        if classificacao == 'nao_encontrado':
            raise UserError(_(
                "Documento %s não encontrado no middleware (HTTP 404). "
                "Tente de novo; persistindo, é triagem técnica do documento_id."
            ) % self.nfe_middleware_documento_id)
        if classificacao == 'token_recusado':
            _logger.warning("[NF-e] %s: token recusado no GET do DANFE.", self.name)
            raise UserError(_(
                "Token do webhook NF-e recusado: confira o 'Token Webhook "
                "NF-e' nas configurações do Odoo e o env do middleware."
            ))
        # 'preparando' e 'indisponivel': a emissão é em fila no middleware —
        # quase sempre é só o DANFE ainda não pronto.
        status_json = (corpo.get('status') or '')
        detalhe = (", status '%s'" % status_json) if status_json else ''
        _logger.warning(
            "[NF-e] %s: DANFE indisponível (HTTP %s%s).",
            self.name, consulta['status_code'], detalhe,
        )
        raise UserError(_(
            "O DANFE ainda não está disponível para impressão (HTTP %s%s). "
            "Aguarde alguns instantes e clique Imprimir NF-e de novo."
        ) % (consulta['status_code'], detalhe))

    def _nfe_anexar_danfe(self, conteudo_pdf):
        """Grava o PDF como anexo da nota e devolve a ação de abertura.

        ``sudo``: o anexo é gravado por máquina do fluxo (mesma razão dos
        snapshots); a abertura depois volta pelo content controller, que
        exige leitura da NOTE (não do anexo em si).
        """
        self.ensure_one()
        anexo = self.env['ir.attachment'].sudo().create({
            # 'raw' em vez de 'datas' base64 (convenção Odoo 18:
            # addons/web/controllers/binary.py, upload_attachment).
            'name': self._nfe_nome_anexo_danfe(),
            'res_model': 'nfe.documento',
            'res_id': self.id,
            'mimetype': 'application/pdf',
            'raw': conteudo_pdf,
        })
        _logger.info(
            "[NF-e] %s: DANFE anexado (ir.attachment #%s).", self.name, anexo.id,
        )
        return self._nfe_abrir_pdf(anexo)

    # Status devolvidos pro polling do Emitir (nfe_emitir_feedback.js):
    # 'ignorar' (recibo não caiu — o clique falhou por outro motivo), 'pronto'
    # (autorizada; PDF anexado), 'rejeitada' (+motivo), 'processando',
    # 'indisponivel' (token/404/5xx/rede/config).
    def nfe_observar_danfe(self):
        """Polling pós-Emitir chamado do JavaScript: desfecho SEM UserError.

        O front consulta enquanto a autorização não chega; o desfecho vira
        feedback na hora do clique (toast autorizada / pop-up de rejeita).
        Este método NUNCA levanta — decidir o feedback é do frontend.
        """
        self.ensure_one()
        if self.state != 'enviada' or not self.nfe_middleware_documento_id:
            return {'status': 'ignorar', 'motivo': False}
        anexo = self._nfe_anexo_danfe()
        if anexo:
            return {'status': 'pronto', 'motivo': False}
        try:
            consulta = self._nfe_consultar_danfe()
        except (requests.exceptions.RequestException, UserError) as erro:
            _logger.warning(
                "[NF-e] %s: consulta pós-emissão sem desfecho (%s%s%s).",
                self.name,
                type(erro).__name__,
                ": %s" % erro.args[0] if isinstance(erro, UserError) else "",
            )
            return {'status': 'indisponivel', 'motivo': False}
        classificacao = consulta['classificacao']
        if classificacao == 'pdf':
            self._nfe_anexar_danfe(consulta['conteudo'])
            return {'status': 'pronto', 'motivo': False}
        if classificacao == 'rejeitada':
            motivo = (
                consulta['corpo'].get('motivo') or consulta['corpo'].get('erro')
                or _("sem motivo informado pelo middleware.")
            )
            return {'status': 'rejeitada', 'motivo': motivo}
        if classificacao == 'preparando':
            return {'status': 'processando', 'motivo': False}
        return {'status': 'indisponivel', 'motivo': False}

    def _nfe_preparar_envio(self):
        """Monta o JSON enviado ao webhook NF-e (o middleware armazena o
        payload CRU; campos extras são tolerados e forward-compatible).

        Mesma forma desde a simulação de 03/12, com os ajustes de 09/12 (UF
        como sigla, ``codigo_produto``, unidade fiscal curta e pagamento 90).
        Não faz HTTP — a transmissão é ``_nfe_enviar_middleware``.

        Os blocos Emitente/Destinatária são lidos do SNAPSHOT da nota
        (spec 6.1): nada de reler cadastros a cada Emitir, e nenhum dado
        técnico do emissor (certificado, senha, CSC, CSRT, tokens) entra
        aqui.
        """
        self.ensure_one()
        return {
            'nota': {
                'id': self.id,
                'referencia': self.name,
                'modelo': '55',
                'situacao': self.state,
            },
            'origem': {
                'transferencia': self.picking_id.name,
                'picking_id': self.picking_id.id,
                'data_movimentacao': fields.Datetime.to_string(self.data_movimentacao),
                'data_preparacao': fields.Datetime.to_string(self.data_preparacao),
            },
            'emitente': self._nfe_json_empresa('emitente', self.company_id.name, self.company_id.id),
            'destinataria': self._nfe_json_empresa('destinataria', self.filial_id.name, self.filial_id.id),
            'ambiente': self.ambiente,
            'serie': self.serie,
            'operacao': {
                'natureza': self.natureza_operacao,
                'tipo_operacao': self.tipo_operacao,
                'finalidade': self.finalidade,
            },
            'itens': [
                {
                    'produto_id': linha.product_id.id,
                    'codigo_produto': str(linha.product_id.id),
                    'descricao': linha.descricao,
                    'ncm': linha.ncm,
                    'cfop': linha.cfop,
                    'origem': linha.origem,
                    'icms_cst_csosn': linha.icms_cst_csosn,
                    'pis_cst': linha.pis_cst,
                    'cofins_cst': linha.cofins_cst,
                    'unidade': linha._nfe_unidade_fiscal(),
                    'quantidade': linha.quantidade,
                    'custo_unitario': linha.custo_unitario,
                    'total': linha.total_linha,
                }
                for linha in self.linha_ids
            ],
            'totais': {
                'moeda': self.currency_id.name,
                'total_produtos': self.total_produtos,
            },
            'transporte': {
                'modalidade_frete': self.modalidade_frete,
                'transportadora': self.transportadora,
            },
            'pagamento': {
                'forma': '90' if self.forma_pagamento == 'sem_pagamento' else self.forma_pagamento,
                'valor': self.valor_pagamento,
            },
            'observacoes': self.informacoes_adicionais,
        }

    # Campos de identificação levados ao JSON, por prefixo do snapshot.
    CAMPOS_JSON_IDENTIFICACAO = (
        'razao_social', 'nome_fantasia', 'cnpj', 'ie', 'ind_ie_dest', 'crt',
        'telefone', 'email_fiscal', 'inscricao_municipal', 'cnae', 'iest', 'isuf',
    )
    CAMPOS_JSON_ENDERECO = (
        'ibge_municipio', 'logradouro', 'numero', 'complemento', 'bairro',
        'municipio', 'uf', 'cep',
    )

    def _nfe_json_empresa(self, prefixo, nome, empresa_id):
        """Bloco Emitente/Destinatária montado a partir do snapshot.

        Campo não preenchido sai como ``None`` (nunca valor fictício).
        """
        def do_snapshot(campo):
            return self['%s_%s' % (prefixo, campo)] or None

        dados = {
            'empresa_id': empresa_id,
            'nome': nome or None,
            'endereco': {
                campo: do_snapshot(campo) for campo in self.CAMPOS_JSON_ENDERECO
            },
        }
        dados['endereco']['pais'] = 'Brasil'
        dados['endereco']['uf'] = SIGLA_POR_UF.get(do_snapshot('uf'))
        dados['endereco']['pais_codigo'] = '1058'
        for campo in self.CAMPOS_JSON_IDENTIFICACAO:
            dados[campo] = do_snapshot(campo)
        return dados

    def _nfe_pendencias(self):
        """Lista de pendências por campo e por item (texto, uma por linha)."""
        self.ensure_one()
        pendencias = []

        # Origem: mesma checagem do servidor usada pelo botão de preparo.
        try:
            self.picking_id.nfe_verificar_elegibilidade()
        except UserError as erro:
            pendencias.extend(
                "Transferência: %s" % linha for linha in str(erro).splitlines()
            )

        # Validação por PAPEL (spec 6.1, critérios 14 e 19): a emitente tem
        # que poder emitir; a destinatária só precisa RECEBER a nota — dela
        # não se exige CRT, série nem ambiente de emissão.
        pendencias.extend(self._nfe_pendencias_emitente())
        pendencias.extend(self._nfe_pendencias_destinataria())

        config = self._nfe_config_da_empresa(self.company_id)
        if not config:
            pendencias.append(
                "Configuração fiscal da empresa ausente (Faturamento → NF-e → Configurações fiscais)."
            )
        elif not config.conferida:
            pendencias.append(
                "Configuração fiscal da operação não conferida."
            )

        if not self.ambiente:
            pendencias.append("Ambiente da NF-e ausente.")
        if not self.serie:
            pendencias.append("Série da NF-e ausente.")
        if self.forma_pagamento == 'sem_pagamento' and self.valor_pagamento != 0:
            pendencias.append("Sem pagamento exige valor do pagamento igual a zero.")

        # Origem corrigida depois da preparação: bloqueia validar/emitir até
        # a atualização explícita.
        pendencias.extend(self._nfe_divergencias())

        if not self.linha_ids:
            pendencias.append("Nota sem itens.")
        for linha in self.linha_ids:
            pendencias.extend(linha._nfe_pendencias())

        return pendencias

    # Endereço fiscal: exigido dos dois lados (enderEmit e enderDest).
    CAMPOS_ENDERECO = (
        ('ibge_municipio', "código IBGE do município"),
        ('logradouro', "logradouro"),
        ('numero', "número"),
        ('bairro', "bairro"),
        ('municipio', "município"),
        ('uf', "UF"),
        ('cep', "CEP"),
    )

    def _nfe_pendencias_empresa(self, prefixo, rotulo, campos):
        empresa = self.company_id if prefixo == 'emitente' else self.filial_id
        sufixo_empresa = " (%s)" % empresa.name if empresa else ""
        return [
            "%s: %s ausente%s." % (rotulo, nome, sufixo_empresa)
            for sufixo, nome in campos
            if not self['%s_%s' % (prefixo, sufixo)]
        ]

    def _nfe_pendencias_emitente(self):
        """Emitente: identificação fiscal completa + endereço + CRT."""
        campos = (
            ('razao_social', "razão social"),
            ('cnpj', "CNPJ"),
            ('ie', "Inscrição Estadual"),
            ('crt', "CRT"),
        ) + self.CAMPOS_ENDERECO
        return self._nfe_pendencias_empresa('emitente', "Emitente", campos)

    def _nfe_pendencias_destinataria(self):
        """Destinatária: identificação + situação perante o ICMS + endereço.

        Sem CRT, série ou ambiente: ela só recebe a transferência (critério 19).
        A IE é exigida quando o indicador diz que ela é contribuinte.
        """
        campos = (
            ('razao_social', "razão social"),
            ('cnpj', "CNPJ"),
            ('ind_ie_dest', "situação perante o ICMS (indIEDest)"),
        )
        if self.destinataria_ind_ie_dest == '1':
            campos += (('ie', "Inscrição Estadual"),)
        campos += self.CAMPOS_ENDERECO
        return self._nfe_pendencias_empresa('destinataria', "Destinatária", campos)

    @api.depends('linha_ids.total_linha')
    def _compute_total_produtos(self):
        for documento in self:
            documento.total_produtos = sum(documento.linha_ids.mapped('total_linha'))

    # ── Divergência com a origem (ticket 10) ─────────────────────────────────
    def _compute_divergencia(self):
        for documento in self:
            divergencias = documento._nfe_divergencias()
            documento.divergente = bool(divergencias)
            documento.divergencia_detalhe = "\n".join(divergencias) or False

    def _nfe_divergencias(self):
        """Compara os movimentos realizados da origem com as linhas guardadas.

        Casa por ``move_id`` (o item é o movimento). Quantidade é comparada
        com o arredondamento da unidade do movimento.
        """
        self.ensure_one()
        if not self.picking_id:
            return []
        divergencias = []
        # Filial destinatária alterada na origem (ticket 11 do converge): a
        # comparação por linha não a pega, e a nota manteria a destinatária
        # antiga sem aviso.
        if self.filial_id != self.picking_id.x_nfe_filial_id:
            divergencias.append(
                "%s: filial destinatária alterada na transferência (%s → %s)."
                % (
                    self.picking_id.name,
                    self.filial_id.name or "sem filial",
                    self.picking_id.x_nfe_filial_id.name or "sem filial",
                )
            )
        moves = self.picking_id._nfe_moves_realizados()
        por_move = {
            linha.move_id.id: linha for linha in self.linha_ids if linha.move_id
        }
        for move in moves:
            linha = por_move.pop(move.id, None)
            if not linha:
                divergencias.append(
                    "%s: item novo na transferência (quantidade %s)."
                    % (move.product_id.display_name, move.quantity)
                )
                continue
            if move.product_id != linha.product_id or move.product_uom != linha.uom_id:
                divergencias.append(
                    "%s: produto/unidade alterados na transferência." % linha.descricao
                )
            elif float_compare(
                move.quantity, linha.quantidade,
                precision_rounding=move.product_uom.rounding,
            ):
                divergencias.append(
                    "%s: quantidade %s → %s na transferência."
                    % (linha.descricao, linha.quantidade, move.quantity)
                )
        for linha in por_move.values():
            divergencias.append("%s: item removido da transferência." % linha.descricao)
        return divergencias

    def nfe_atualizar_da_transferencia(self):
        """Botão **Atualizar da transferência**: sincroniza produtos e
        quantidades com a origem; devolve a nota a Rascunho.

        Preserva o custo capturado das linhas existentes (o custo só é
        recapturado quando o produto/unidade do movimento mudou). Itens novos
        capturam o custo vigente da remetente; itens removidos saem. Quando a
        **Filial destinatária** mudou, o snapshot dela é recapturado da nova
        filial (ticket 11 do converge).

        Os valores vêm SEMPRE da origem (nunca do usuário) — por isso a
        escrita roda com ``sudo``: não é ajuste fiscal do Responsável.
        """
        self.ensure_one()
        moves = self.picking_id._nfe_moves_realizados()
        config = self._nfe_config_da_empresa(self.company_id)
        por_move = {
            linha.move_id.id: linha for linha in self.linha_ids if linha.move_id
        }
        for move in moves:
            linha = por_move.pop(move.id, None)
            if not linha:
                self.sudo().write({
                    'linha_ids': [(0, 0, self._nfe_linha_vals(move, config))],
                })
                continue
            vals = {'quantidade': move.quantity}
            if move.product_id != linha.product_id or move.product_uom != linha.uom_id:
                # Produto/unidade mudaram: recaptura FISCAL COMPLETA do item
                # (não só NCM/custo), com o mesmo helper da criação — senão a
                # linha antiga fica com tributação de outro produto (review
                # 17/11, Important 3).
                vals.update(self._nfe_linha_vals_fiscais(move, config))
                vals.update({
                    'product_id': move.product_id.id,
                    'uom_id': move.product_uom.id,
                    'custo_unitario': self._nfe_custo_unitario(move),
                })
            # Sempre regrava: os valores vêm da origem (idempotente).
            linha.sudo().write(vals)
        if por_move:
            # Batch (idempotente): os valores vêm da origem, nunca do usuário.
            self.env['nfe.documento.linha'].browse(
                [linha.id for linha in por_move.values()]
            ).sudo().unlink()
        vals_finais = {'state': 'rascunho', 'pendencias': False}
        # A destinatária também é origem (Filial destinatária do picking):
        # quando ela muda, o snapshot dela é recapturado aqui.
        if self.filial_id != self.picking_id.x_nfe_filial_id:
            vals_finais.update(self._nfe_vals_destinataria(self.picking_id))
            vals_finais['filial_id'] = self.picking_id.x_nfe_filial_id.id
        self.sudo().write(vals_finais)
        return self._nfe_acao_reabrir()

    # ── Referência ───────────────────────────────────────────────────────────
    @api.model
    def _nfe_proxima_referencia(self):
        """Identidade estável do documento (futuro uso no middleware).

        Sequência de referência do Odoo; a numeração fiscal real será do
        middleware. Sem número fictício de NF-e aqui.
        """
        return self.env['ir.sequence'].next_by_code('nfe.documento') or _("NFE/Nova")

    # ── Criação idempotente ──────────────────────────────────────────────────
    @api.model
    def _nfe_obter_ou_criar(self, picking):
        """Retorna a nota da transferência, criando na primeira chamada."""
        documento = self.search([('picking_id', '=', picking.id)], limit=1)
        if documento:
            return documento
        try:
            with self.env.cr.savepoint():
                documento = self.create(self._nfe_vals_do_picking(picking))
        except IntegrityError:
            # Outro clique criou a nota entre o search e o insert: o
            # savepoint desfez o insert (nada duplicado) e o registro do
            # vencedor é reaproveitado.
            self.env.invalidate_all()
            documento = self.search([('picking_id', '=', picking.id)], limit=1)
            if not documento:
                raise
        # O picking pode ter o vínculo em cache (computed não armazenado).
        picking.invalidate_recordset(['x_nfe_documento_id', 'x_nfe_documento_state'])
        return documento

    @api.model
    def _nfe_vals_do_picking(self, picking):
        config = self._nfe_config_da_empresa(picking.company_id)
        vals = {
            'picking_id': picking.id,
            'filial_id': picking.x_nfe_filial_id.id,
            'data_movimentacao': picking.date_done,
            'linha_ids': [
                (0, 0, self._nfe_linha_vals(move, config))
                for move in picking._nfe_moves_realizados()
            ],
        }
        vals.update(self._nfe_vals_emitente(picking, config))
        vals.update(self._nfe_vals_destinataria(picking))
        return vals

    @api.model
    def _nfe_config_da_empresa(self, empresa):
        """Configuração NF-e da empresa, lida com ``sudo``.

        A configuração é por empresa e a empresa DESTINATÁRIA pode não estar
        entre as empresas permitidas do usuário que prepara a nota. O ``sudo``
        serve apenas para copiar os dados fiscais necessários para o snapshot
        — nada além disso é exposto.
        """
        if not empresa:
            return self.env['nfe.config']
        return self.env['nfe.config'].sudo().search(
            [('company_id', '=', empresa.id)], limit=1
        )

    # Campos do snapshot por empresa. Identificação e endereço vêm do cadastro
    # nativo (Informações gerais); razão social/fantasia/CRT/indIEDest/CNAE/
    # IEST/IBGE continuam no nfe.config porque não têm equivalente nativo (ou
    # o nome de exibição pode carregar sufixo interno da filial).
    CAMPOS_SNAPSHOT_EMPRESA = (
        'razao_social', 'nome_fantasia', 'cnpj', 'ie', 'ind_ie_dest', 'crt',
        'telefone', 'email_fiscal', 'inscricao_municipal', 'cnae', 'iest', 'isuf',
        'ibge_municipio', 'logradouro', 'numero', 'complemento', 'bairro',
        'municipio', 'uf', 'cep',
    )

    @api.model
    def _nfe_cadastro_nativo(self, config, empresa=None):
        """Dados de identificação/endereço: nativo primeiro, config de fallback.

        O fallback mantém notas/configurações antigas funcionando enquanto o
        cadastro nativo não estiver completo. Campos sem equivalente nativo
        (razão social, fantasia, CRT, indIEDest, CNAE, IEST, IBGE) continuam
        vindo exclusivamente do ``nfe.config``.
        """
        empresa = empresa or (
            config.company_id if config else self.env['res.company']
        )
        # O snapshot é copiado para a nota; o usuário que prepara pode não ter
        # leitura direta de res.company/res.partner (ex.: só Estoque). O sudo
        # copia apenas os dados fiscais — a nota é o que fica legível.
        empresa = empresa.sudo()
        partner = empresa.partner_id if empresa else self.env['res.partner'].sudo()
        dados = {
            campo: (config[campo] if config else False)
            for campo in self.CAMPOS_SNAPSHOT_EMPRESA
        }

        def escolher(nativo, legado, normalizar=None):
            nativo = nativo or ''
            if nativo:
                return normalizar(nativo) if normalizar else nativo
            legado = config[legado] if config else False
            if legado and normalizar:
                return normalizar(legado)
            return legado

        dados.update({
            'cnpj': escolher(
                partner.vat, 'cnpj',
                lambda valor: re.sub(r'\D', '', valor),
            ),
            'ie': escolher(empresa.l10n_br_ie_code, 'ie'),
            'telefone': escolher(partner.phone, 'telefone'),
            'email_fiscal': escolher(partner.email, 'email_fiscal'),
            'inscricao_municipal': escolher(
                empresa.l10n_br_im_code, 'inscricao_municipal',
            ),
            'isuf': escolher(partner.l10n_br_isuf_code, 'isuf'),
            'logradouro': escolher(partner.street_name, 'logradouro'),
            'numero': escolher(partner.street_number, 'numero'),
            'complemento': escolher(partner.street_number2, 'complemento'),
            'bairro': escolher(partner.street2, 'bairro'),
            'municipio': escolher(partner.city, 'municipio'),
            'uf': escolher(
                UF_POR_SIGLA.get((partner.state_id.code or '').upper()), 'uf',
            ),
            'cep': escolher(
                partner.zip, 'cep',
                lambda valor: re.sub(r'\D', '', valor),
            ),
        })
        return dados

    @api.model
    def _nfe_vals_snapshot_empresa(self, prefixo, config, empresa=None):
        """Snapshot de identificação/endereço de uma empresa.

        Fonte: cadastro nativo, com fallback para o ``nfe.config`` legado.
        Campo ausente fica ausente — nunca um valor fictício (spec 6.1).
        """
        dados = self._nfe_cadastro_nativo(config, empresa)
        return {
            '%s_%s' % (prefixo, campo): dados[campo]
            for campo in self.CAMPOS_SNAPSHOT_EMPRESA
        }

    @api.model
    def _nfe_vals_emitente(self, picking, config):
        """Snapshot do emitente + parâmetros de emissão.

        Ambiente e série vêm SEMPRE da remetente: a filial não determina
        ambiente/série da nota (spec 6.1).
        """
        vals = self._nfe_vals_snapshot_empresa(
            'emitente', config, picking.company_id,
        )
        vals.update({
            'ambiente': config.ambiente,
            'serie': config.serie,
            'natureza_operacao': (
                picking.x_nfe_natureza_operacao or config.natureza_operacao
            ),
            'tipo_operacao': picking.x_nfe_tipo_operacao or '1',
            'forma_pagamento': picking.x_nfe_forma_pagamento or '2',
            'finalidade': config.finalidade,
        })
        return vals

    @api.model
    def _nfe_vals_destinataria(self, picking):
        empresa = picking.x_nfe_filial_id
        config = self._nfe_config_da_empresa(empresa)
        return self._nfe_vals_snapshot_empresa('destinataria', config, empresa)

    @api.model
    def _nfe_linha_vals(self, move, config=None):
        """Item de origem: produto, unidade, quantidade REALIZADA, custo e
        dados fiscais capturados da configuração de transferência.

        ``stock.move.quantity`` é a quantidade feita (soma das move lines),
        então uma transferência parcial de 8 entre 10 vale 8.

        Tudo é capturado AQUI, uma única vez, na primeira preparação: a nota
        não recalcula ao reabrir nem quando cadastro/config mudam. O CFOP
        comercial do produto NUNCA é sobrescrito — o CFOP da nota vem da
        configuração da operação.
        """
        if config is None:
            config = self._nfe_config_da_empresa(move.picking_id.company_id)
        vals = {
            'move_id': move.id,
            'product_id': move.product_id.id,
            'uom_id': move.product_uom.id,
            'quantidade': move.quantity,
            'custo_unitario': self._nfe_custo_unitario(move),
        }
        vals.update(self._nfe_linha_vals_fiscais(move, config))
        return vals

    @api.model
    def _nfe_linha_vals_fiscais(self, move, config):
        """Snapshot fiscal do item: descrição, NCM e tributação da operação.

        Helper ÚNICO usado na criação da linha e na recaptura do Atualizar da
        transferência — os dois caminhos não podem divergir (review 17/11,
        Important 3). O CFOP comercial do produto NUNCA é usado aqui.
        """
        return {
            'descricao': move.product_id.display_name,
            'ncm': move.product_id.x_ncm_id.code,
            'origem': config.origem,
            'cfop': move.picking_id.x_nfe_cfop or config.cfop,
            'icms_cst_csosn': config.icms_cst_csosn,
            'pis_cst': config.pis_cst,
            'cofins_cst': config.cofins_cst,
        }

    @api.model
    def _nfe_custo_unitario(self, move):
        """Custo do produto na empresa REMETENTE, na unidade da linha.

        ``standard_price`` é ``company_dependent`` e resolve pelo
        ``env.company`` (``odoo/models.py:2999-3003``): ``with_company`` põe a
        empresa da movimentação nesse lugar, então a empresa ativa na
        interface nunca influencia o valor.

        ``uom._compute_price`` (``addons/uom/models/uom_uom.py:243``) converte
        o preço da unidade de cadastro para a unidade do movimento; mesma
        unidade (ou categoria diferente) devolve o preço inalterado.

        Não é custo histórico por camada/lote: é o custo vigente da remetente
        no momento da preparação (spec, decisão 2).
        """
        produto = move.product_id.with_company(move.picking_id.company_id)
        return produto.uom_id._compute_price(produto.standard_price, move.product_uom)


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

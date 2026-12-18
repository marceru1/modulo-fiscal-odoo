"""Pedido do PDV (``pos.order``): dados da venda, totais, faturamento e envio.

Fronteira da spec §2: continuam aqui os dados capturados do consumidor, o
cálculo dos totais, a consulta de pedidos pagos, o crediário/faturamento
nativo e a integração com o middleware (payload NFC-e e despacho no
pagamento). Contingência, retorno fiscal e elegibilidade vivem em
``pos_order_contingencia.py``; caixa e recebimento em ``pos_session.py`` e o
contador de série em ``pos_config.py``.

Nenhum nome de campo, método ou RPC muda: a divisão é só de arquivo.
"""

import json
import requests
from collections import defaultdict
from datetime import datetime
from odoo import models, api, fields
from odoo.osv.expression import AND
import logging
import os

_logger = logging.getLogger(__name__)

# Ordenações aceitas por search_paid_order_ids. O valor vai para o ORDER BY do
# search, então é whitelist fechada — nunca interpolar string vinda do cliente.
# O default é o mesmo do core (addons/point_of_sale/models/pos_order.py:1335).
ORDEM_PEDIDOS_PAGOS_PADRAO = 'create_date desc'
# Chave aceita -> ORDER BY efetivo. O `id` entra como desempate determinístico:
# date_order/create_date têm precisão de segundo e, sem desempate, dois pedidos
# no mesmo segundo podem pular ou repetir entre páginas (offset/limit).
ORDENS_PEDIDOS_PAGOS = {
    'create_date asc': 'create_date asc, id asc',
    'create_date desc': 'create_date desc, id desc',
    'date_order asc': 'date_order asc, id asc',
    'date_order desc': 'date_order desc, id desc',
}


def normalizar_ordem_pedidos_pagos(order):
    """Normaliza/restringe o ``order`` vindo do POS.

    Devolve sempre uma entrada da whitelist; qualquer valor fora dela cai no
    default do core (chamada sem parâmetro continua idêntica ao core).
    """
    if not order:
        return ORDEM_PEDIDOS_PAGOS_PADRAO
    chave = ' '.join(str(order).split()).lower()
    if chave not in ORDENS_PEDIDOS_PAGOS:
        _logger.warning(
            '[PAGO-VENDAS-DO-DIA] order inválido ignorado: %r — usando %r',
            order, ORDEM_PEDIDOS_PAGOS_PADRAO,
        )
        return ORDEM_PEDIDOS_PAGOS_PADRAO
    return chave

BASE_URL = os.environ.get('MIDDLEWARE_URL', 'http://127.0.0.1:8000')
API_LARAVEL_URL = f"{BASE_URL}/api/odoo/webhook"
# Shared secret sent in X-Webhook-Token for the middleware security layer.
# Must match ODOO_WEBHOOK_SECRET set in the middleware .env.
# Leave empty if the middleware is on an internal-only network (no public domain).
WEBHOOK_SECRET = os.environ.get('MIDDLEWARE_WEBHOOK_SECRET', '')

class PosOrder(models.Model):
    """
    Extensão do modelo central de Vendas do PDV (pos.order).
    Responsável por armazenar meta-dados da NFC-e e despachar
    via Webhook para o Middleware Laravel.
    """
    _inherit = 'pos.order'

    # ==========================================================
    # HELPERS DE CONFIGURAÇÃO (I7)
    # Lê parâmetros em runtime via ir.config_parameter em vez das
    # constantes globais cacheadas na importação do módulo.
    # ==========================================================
    @api.model
    def _get_middleware_url(self):
        """Devolve a URL base do middleware lida em runtime.

        Prefere ir.config_parameter; faz fallback para a constante
        global BASE_URL (lida de os.environ) para não quebrar installs
        existentes que ainda não migraram.
        """
        param = self.env['ir.config_parameter'].sudo().get_param(
            'meu_modulo_fiscal.middleware_url'
        )
        return param or BASE_URL

    @api.model
    def _get_webhook_secret(self):
        """Devolve o shared secret do webhook lido em runtime.

        Prefere ir.config_parameter; faz fallback para a constante
        global WEBHOOK_SECRET (lida de os.environ) para não quebrar
        installs existentes.
        """
        param = self.env['ir.config_parameter'].sudo().get_param(
            'meu_modulo_fiscal.webhook_secret'
        )
        if param is not None and param != '':
            return param
        return WEBHOOK_SECRET

    @api.model
    def _get_webhook_timeout(self):
        """Devolve o timeout (em segundos) do webhook lido em runtime.

        Prefere ir.config_parameter; faz fallback para 5 (valor histórico
        hardcoded) para não quebrar installs existentes que ainda não migraram.
        """
        param = self.env['ir.config_parameter'].sudo().get_param(
            'meu_modulo_fiscal.webhook_timeout'
        )
        try:
            valor = float(param) if param is not None and param != '' else 5
            return max(valor, 1)  # mínimo 1s, nunca 0 (requests rejeita timeout <= 0)
        except (ValueError, TypeError):
            return 5

    # ==========================================================
    # DADOS CAPTURADOS DO CONSUMIDOR NA TELA DO CAIXA
    # ==========================================================
    x_cpf_nota = fields.Char(string="CPF na nota", help="CPF informado pelo cliente para a via do consumidor.")
    x_cnpj_nota = fields.Char(string="CNPJ na nota", help="CNPJ informado pelo cliente (destinatário não contribuinte, indIEDest=9).")
    x_confirmacao_venda = fields.Boolean(string="Venda enviada?", help="Flag que dita se o PDV já sincronizou a criação offline dessa venda.")
    x_amount_other_value = fields.Float(
        string="Outras Despesas (vOutro)",
        digits=(16, 2),
        help="Outras despesas acessórias cobradas na venda — mapeia para vOutro do XML SEFAZ.",
    )
    x_discount_value = fields.Float(
        string="Desconto (R$)",
        digits=(16, 2),
        help="Desconto em valor fixo aplicado na venda — mapeia para vDesc do XML SEFAZ.",
    )
    @api.model
    def _order_fields(self, ui_order):
        """
        Interpreta e intercepta os dados disparados do Browser pelo Odoo JS (Owl) 
        antes que o Odoo os salve no Python/Postgres.

        IMPORTANTE: Todos os campos fiscais da contingência offline precisam ser
        sincronizados aqui. Sem isso, x_fiscal_numero fica NULL no banco e o seed
        de numeração retorna 0 ao abrir novo browser (causa raiz do ERROR-010).
        """
        vals = super(PosOrder, self)._order_fields(ui_order)
        
        campos_para_sincronizar = [
            'x_cpf_nota', 'x_cnpj_nota', 'x_contingencia_payload',
            'x_fiscal_numero', 'x_fiscal_serie', 'x_fiscal_status',
            'x_fiscal_chave', 'x_fiscal_mensagem',
            'x_fiscal_qrcode_url', 'x_fiscal_qrcode_b64',
            'x_amount_other_value', 'x_discount_value',
        ]
        for campo in campos_para_sincronizar:
            if campo in ui_order:
                vals[campo] = ui_order.get(campo)
                
        if 'x_confirmacao_venda' in ui_order:
            vals['x_confirmacao_venda'] = bool(ui_order.get('x_confirmacao_venda'))

        if 'x_fiscal_offline' in ui_order:
            vals['x_fiscal_offline'] = bool(ui_order.get('x_fiscal_offline'))

        return vals

    def _compute_prices(self):
        """
        Sobrescreve o cálculo de preços para embutir o acréscimo
        no amount_total e atualizar a diferença de pagamento.
        Também subtrai o desconto fixo (x_discount_value) do amount_total.
        """
        super()._compute_prices()
        for order in self:
            if order.x_amount_other_value:
                order.amount_total += order.x_amount_other_value
            if order.x_discount_value:
                order.amount_total -= order.x_discount_value

    # ==========================================================
    # LISTA DE PEDIDOS PAGOS DO PDV (tab "Pago")
    # ==========================================================
    @api.model
    def search_paid_order_ids(self, config_id, domain, limit, offset, order=None):
        """Busca de pedidos pagos com ordenação opcional (spec pago-vendas-do-dia, DEC-002).

        O core (``addons/point_of_sale/models/pos_order.py:1327-1355``) fixa
        ``create_date desc`` — ordem decrescente de criação, que é o que a tela
        mostra hoje. O tab "Pago" ganhou o toggle "Mais antigas", e paginar do
        início do dia exige que o SERVIDOR devolva os registros em ordem
        ascendente (offset/limit incidem sobre a ordem do banco).

        A chamada sem ``order`` delega ao ``super`` — retrocompatibilidade
        literal: mesma ordem, mesmo retorno. As demais ordens da whitelist
        repetem o corpo do core trocando apenas o ``order`` do ``search``
        (com ``id`` como desempate determinístico — ver
        ``ORDENS_PEDIDOS_PAGOS``).
        """
        ordem = normalizar_ordem_pedidos_pagos(order)
        if ordem == ORDEM_PEDIDOS_PAGOS_PADRAO:
            return super().search_paid_order_ids(config_id, domain, limit, offset)

        default_domain = [('state', '!=', 'draft'), ('state', '!=', 'cancel')]
        if domain == []:
            real_domain = AND([[['config_id', '=', config_id]], default_domain])
        else:
            real_domain = AND([domain, default_domain])
        orders = self.search(
            real_domain, limit=limit, offset=offset,
            order=ORDENS_PEDIDOS_PAGOS[ordem],
        )

        # Mesmo pós-filtro do core: currency_id não é armazenado, então não dá
        # para filtrar no domain. Aplicado DEPOIS do limit/offset, como no core.
        pos_config = self.env['pos.config'].browse(config_id)
        orders = orders.filtered(lambda o: o.currency_id == pos_config.currency_id)
        orderlines = self.env['pos.order.line'].search([
            '|',
            ('refunded_orderline_id.order_id', 'in', orders.ids),
            ('order_id', 'in', orders.ids),
        ])

        # ordersInfo: id → data da última modificação de uma linha (ou da linha
        # estornada), igual ao core — o front usa para decidir o que reler.
        orders_info = defaultdict(lambda: datetime.min)
        for orderline in orderlines:
            key_order = (
                orderline.order_id.id
                if orderline.order_id in orders
                else orderline.refunded_orderline_id.order_id.id
            )
            if orders_info[key_order] < orderline.write_date:
                orders_info[key_order] = orderline.write_date

        totalCount = self.search_count(real_domain)
        return {'ordersInfo': list(orders_info.items())[::-1], 'totalCount': totalCount}

    def _register_prazo_movimentacoes(self):
        """
        Para cada pedido do recordset, verifica se há pagamentos pay_later e
        registra a movimentação correspondente em x.prazo.movimentacao.

        - Valor positivo → tipo='compra'  (contato comprou a prazo)
        - Valor negativo → tipo='pagamento' (recebimento: contato pagou no PDV)

        DEC-E da spec prazo-por-contato: a conta a prazo é do CONTATO — qualquer
        parceiro do pedido entra, sem vínculo de funcionário. Duplicatas são
        evitadas verificando pos_reference + parceiro antes de inserir.
        """
        for order in self:
            partner = order.partner_id
            if not partner:
                continue

            for payment in order.payment_ids:
                if payment.payment_method_id.type != 'pay_later':
                    continue

                amount = payment.amount
                if amount == 0:
                    continue

                # Evita duplicatas: verifica se já existe movimentação para este
                # pedido. DEC-006: a chave é cupom + parceiro — o cupom sozinho
                # não é único entre parceiros (e o modelo não tem company_id).
                ref = order.pos_reference or order.name
                existing = self.env['x.prazo.movimentacao'].search([
                    ('pos_reference', '=', ref),
                    ('partner_id', '=', partner.id),
                ], limit=1)
                if existing:
                    continue

                tipo = 'compra' if amount > 0 else 'pagamento'
                self.env['x.prazo.movimentacao'].create({
                    'partner_id': partner.id,
                    'data': order.date_order or fields.Datetime.now(),
                    'valor': abs(amount),
                    'tipo': tipo,
                    'pos_reference': ref,
                    'session_id': order.session_id.id if order.session_id else False,
                })
                _logger.info(
                    '[PRAZO] Movimentação %s registrada | Parceiro: %s | Valor: %.2f | Pedido: %s',
                    tipo, partner.name, abs(amount), ref
                )

    # ==========================================================
    # FATURA NO HISTÓRICO A PRAZO (DEC-002/DEC-003)
    # ==========================================================
    def _generate_pos_order_invoice(self):
        """Gera a fatura do pedido (core) e grava o número nas movimentações
        A Prazo.

        O core cria o account.move inline (``_create_invoice``) e o posta na
        mesma chamada — ``order.account_move.name`` já existe ao retornar
        (addons/point_of_sale/models/pos_order.py:1006-1010). Este ponto único
        cobre o auto-invoice do PDV (``to_invoice`` → ``_process_saved_order``)
        e o faturamento manual (``action_pos_order_invoice``).
        """
        action = super()._generate_pos_order_invoice()
        try:
            self._set_prazo_fatura_name()
        except Exception:
            # O número da fatura é informativo e a fatura do core já foi criada
            # e postada neste ponto: uma falha aqui NUNCA pode derrubar o
            # faturamento/sync do PDV (o caller em _process_saved_order não
            # tem try/except). Fica como pendência visível no log.
            _logger.exception(
                '[PRAZO] Falha ao gravar a fatura nas movimentações | Pedidos: %s',
                self.ids
            )
        return action

    def _set_prazo_fatura_name(self):
        """Preenche ``fatura_name`` nas movs de compra a prazo do pedido.

        Idempotente: só toca movs ainda sem fatura e usa o mesmo par do dedupe
        de ``_register_prazo_movimentacoes`` — cupom + parceiro (DEC-006: o
        cupom sozinho não é único entre parceiros). Pedido sem movimentação
        de compra → no-op.
        """
        for order in self:
            # DEC-007: fatura cancelada mantém o número no histórico (rastreio
            # contábil) — não filtrar por state.
            fatura = order.account_move.name
            if not fatura or fatura == '/':
                continue
            ref = order.pos_reference or order.name
            if not ref or not order.partner_id:
                continue
            movs = self.env['x.prazo.movimentacao'].search([
                ('pos_reference', '=', ref),
                ('partner_id', '=', order.partner_id.id),
                ('tipo', '=', 'compra'),
                ('fatura_name', '=', False),
            ])
            if movs:
                movs.write({'fatura_name': fatura})
                _logger.info(
                    '[PRAZO] Fatura %s gravada na movimentação de compra | Pedido: %s',
                    fatura, ref
                )

    @api.model_create_multi
    def create(self, vals_list):
        """
        Após criar o(s) pedido(s), atualiza o high-water mark de contingência
        no pos.config correspondente (``_atualizar_hwm_contingencia``, em
        ``pos_order_contingencia.py``). Garante que o seed nunca fique atrás
        do último número realmente emitido, mesmo se o localStorage for limpo.

        Também registra movimentações A Prazo para pagamentos pay_later do
        parceiro do pedido (Task 9).

        DEC-011 | ERROR-010
        """
        orders = super().create(vals_list)

        orders._atualizar_hwm_contingencia()
        orders._register_prazo_movimentacoes()

        return orders

    def _prepare_nfce_payload(self):
        """
        Monta o dicionário de dados da venda para enviar ao Middleware.
        """
        pagamentos = [{
            'tipo': p.payment_method_id.name,
            'valor': p.amount,
        } for p in self.payment_ids]

        # Identifica o produto de desconto global (pos_discount) para filtrar do payload.
        # No padrão SEFAZ, desconto é vDesc (campo de total), não item fiscal.
        # Duplicação intencional: mesma lógica de filtro existe em export_data.js
        # export_for_printing (frontend) e aqui (backend) — ver skill brazilian-fiscal-nfe.
        # A duplicação é aceitável porque o backend alimenta o webhook (Focus NFe) e o
        # frontend monta o DANFE impresso — contextos distintos, sem shared runtime.
        discount_product_id = self.config_id.discount_product_id.id if self.config_id.discount_product_id else None
        dados_dos_produtos = []
        desconto_global = 0.0
        item_num = 0
        for line in self.lines:
            product = line.product_id

            # Filtra linha de desconto global — não é item fiscal (vDesc, não item)
            if discount_product_id and product.id == discount_product_id:
                desconto_global += abs(line.price_subtotal_incl)
                continue

            item_num += 1
            valor_bruto = line.price_unit * line.qty
            valor_liq = line.price_subtotal_incl
            desconto = max(0.0, valor_bruto - valor_liq)

            item = {
                'numero_item': item_num,
                'codigo_produto': product.default_code or str(product.id),
                'descricao': product.name,
                'codigo_barras': product.barcode or 'SEM GTIN',
                'codigo_ncm': product.x_ncm_id.code if product.x_ncm_id else '',
                'cfop': product.x_cfop,
                'quantidade_comercial': line.qty,
                'quantidade_tributavel': line.qty,
                'unidade_comercial': line.product_uom_id.name,
                'unidade_tributavel': line.product_uom_id.name,
                'valor_unitario_comercial': line.price_unit,
                'valor_unitario_tributavel': line.price_unit,
                'valor_bruto': valor_bruto,
                'icms_origem': product.x_origem,
                'icms_situacao_tributaria': product.x_icms,
                'pis_situacao_tributaria': product.x_pis,
                'cofins_situacao_tributaria': product.x_cofins,
            }
            if desconto > 0:
                item['valor_desconto'] = desconto

            dados_dos_produtos.append(item)

        return {
            'venda': {
                'id_odoo': self.name,
                'data': self.date_order,
                'total': self.amount_total,
                'numero_caixa': self.session_id.config_id.id,
                'numero_ordem': self.pos_reference,
                'x_amount_other_value': self.x_amount_other_value,
                'desconto_global': self.x_discount_value,
            },
            'cliente': {
                'nome': 'CONSUMIDOR FINAL',
                'cpf': self.x_cpf_nota or None,
                'cnpj': self.x_cnpj_nota or None,
            },
            'produtos': dados_dos_produtos,
            'pagamentos': pagamentos,
            'fiscal': {
                'estado': self.company_id.state_id.code or 'AM',
                'cnpj_emitente': self.company_id.vat or '',
                # TODO: tornar configurável se suportar NF-e (55) no futuro
                'modelo': '65',
            },
            # Booleano top-level que indica se a venda exige NFC-e.
            # Diferente da chave 'fiscal' acima (dados SEFAZ aninhados).
            # Backward-compat: middleware trata ausência como True.
            'is_fiscal': bool(self.x_confirmacao_venda),
            'confirmacao_venda': bool(self.x_confirmacao_venda),
            'contingencia': {
                'ativa': bool(self.x_fiscal_offline),
                'payload': self.x_contingencia_payload or None,
            },
        }

    def action_pos_order_paid(self):
        """
        Sobrescreve a ação de pagamento finalizado disparando o webhook.
        """
        res = super(PosOrder, self).action_pos_order_paid()

        for order in self:
            # Todas as vendas disparam o webhook (fiscais e não-fiscais).
            # O middleware decide o fluxo via is_fiscal (backward-compat).
            if not order.x_confirmacao_venda:
                _logger.info(f'[ODOO -> MIDDLEWARE] Venda não-fiscal {order.pos_reference} — is_fiscal=False. Webhook será enviado sem emissão de NFC-e.')

            try:
                payload = order._prepare_nfce_payload()
                json_payload = json.dumps(payload, default=str)

                # I7: lê URL e secret em runtime via ir.config_parameter,
                # com fallback para as constantes globais (compat retrógrada).
                middleware_url = order._get_middleware_url()
                api_url = f"{middleware_url}/api/odoo/webhook"
                webhook_secret = order._get_webhook_secret()

                headers = {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json',
                }

                if webhook_secret:
                    headers['X-Webhook-Token'] = webhook_secret

                # N10: timeout configurável via ir.config_parameter (default 5s)
                webhook_timeout = order._get_webhook_timeout()
                response = requests.post(api_url, data=json_payload, headers=headers, timeout=webhook_timeout)

                if 200 <= response.status_code < 300:
                    _logger.info(f"[MIDDLEWARE-WEBHOOK] Sucesso. Pedido despachado: {order.name}.")
                else:
                    _logger.warning(
                        f"[MIDDLEWARE-WEBHOOK] Erro ({response.status_code}) ao despachar pedido {order.name}. "
                        f"Resposta: {response.text[:2000]}"
                    )
                    
            except requests.exceptions.Timeout:
                _logger.error(f"[MIDDLEWARE-WEBHOOK] Timeout excedido para {order.name}.")
            except requests.exceptions.RequestException as e:
                _logger.error(f"[MIDDLEWARE-WEBHOOK] Falha crítica de conexão para {order.name}: {e}.")
            except Exception as e:
                _logger.error(f"[MIDDLEWARE-WEBHOOK] Erro interno ao empacotar {order.name}: {e}.")
        
        return res

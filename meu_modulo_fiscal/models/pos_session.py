"""Sessão do PDV (``pos.session``): carregamento, fechamento e recebimento.

Fronteira da spec §2: carregamento da sessão (inclusive o seed de numeração
de contingência), snapshot e relatório de fechamento, sangria/suprimento e os
pontos de entrada de recebimento no caixa. A conciliação continua no núcleo de
``account.move``.

Contrato preservado: mesmo modelo, mesmos RPCs, mesmo comportamento — só
mudaram de arquivo.
"""

import logging

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)


class PosSession(models.Model):
    _inherit = 'pos.session'

    # Fuso do caixa: os recibos (fechamento e comprovante de recebimento)
    # sempre saem no horario de Manaus, independente do tz do perfil do
    # operador e do fuso do servidor (Docker roda em UTC).
    FUSO_CAIXA = 'America/Manaus'

    def _fmt_manaus(self, dt, formato='%d/%m/%Y %H:%M:%S'):
        """Formata um Datetime UTC no fuso fixo do caixa (America/Manaus).

        O Odoo armazena Datetime em UTC naive; ``strftime`` direto imprime
        UTC (4h adiantado em Manaus). Aceita datetime naive (tratado como
        UTC), aware (convertido) ou vazio (devolve '').

        Args:
            dt (datetime|False): valor a formatar.
            formato (str): formato ``strftime``.

        Returns:
            str: data/hora no fuso do caixa, ou '' quando ``dt`` e vazio.
        """
        if not dt:
            return ''
        if dt.tzinfo is None:
            dt = pytz.UTC.localize(dt)
        return dt.astimezone(pytz.timezone(self.FUSO_CAIXA)).strftime(formato)

    # ==========================================================
    # HELPERS DO RECEBIMENTO
    # ==========================================================
    def _loader_params_pos_order(self):
        params = super()._loader_params_pos_order()
        params['search_params']['fields'].extend([
            'x_fiscal_status',
            'x_fiscal_mensagem',
            'x_fiscal_chave',
            'x_fiscal_qrcode_url',
            'x_fiscal_url_consulta',
            'x_fiscal_url_xml',
            'x_fiscal_url_pdf',
            'x_fiscal_offline',
            'x_fiscal_numero',
            'x_fiscal_serie',
            'x_fiscal_protocolo',
            'x_fiscal_qrcode_b64',
            'x_cpf_nota',
            'x_cnpj_nota',
            'x_contingencia_payload',
            'x_amount_other_value',
            'x_discount_value',
        ])
        return params

    def _load_pos_data(self, data):
        """
        Injeta o 'seed' de numeração de contingência no payload de abertura da sessão.

        Usa o high-water mark persistido no pos.config (DEC-011) como fonte primária,
        com scan de segurança no pos.order como fallback. Isso garante que mesmo
        orders cujo x_fiscal_numero foi escrito pelo callback do middleware (e não
        pelo _order_fields) sejam contabilizadas.

        DEC-010 | DEC-011 | ERROR-008 | ERROR-010
        """
        result = super()._load_pos_data(data)

        config = self.config_id
        # Série de contingência OFFLINE: 700 + ID do caixa (separada da série online 600+ID)
        # DEC-012: séries online (6xx) e offline (7xx) são namespaces distintos
        serie_contingencia = str(700 + config.id)

        # I6: scan delegado ao helper compartilhado _get_max_numero_contingencia.
        # Antes o scan era duplicado aqui e em get_ultimo_numero_contingencia.
        ultimo_numero, hwm, ultimo_do_scan = config._get_max_numero_contingencia(serie_contingencia)

        result['data'][0]['_ultimo_numero_contingencia'] = ultimo_numero
        result['data'][0]['_serie_contingencia'] = serie_contingencia

        _logger.info(
            '[CONTINGENCIA-SEED] Caixa ID=%d | Série=%s | HWM=%d | Scan=%d | Seed final=%d',
            config.id, serie_contingencia, hwm, ultimo_do_scan, ultimo_numero
        )

        return result

    def get_fechamento_offline_snapshot(self):
        """Snapshot único do fechamento, usado pelo PDV para fechar offline.

        Devolve, numa só chamada de leitura, os dados que o popup nativo
        (``get_closing_control_data``) e o relatório (``get_fechamento_data``)
        usariam, mais a lista de ids dos pedidos que já estão contados neles.
        O cliente soma a partir daí o delta local (pedidos pagos e
        sangrias/suprimentos posteriores ao snapshot) — DEC-003 da spec.

        O ``get_closing_control_data`` é chamado UMA vez e repassado ao
        ``get_fechamento_data``: sem recálculo e sem consulta duplicada.
        As regras de acesso são as mesmas do método do core (grupo POS).

        Returns:
            dict: ``{closing, fechamento, order_ids}`` — ``closing`` no shape
            do popup, ``fechamento`` no shape do relatório e ``order_ids`` os
            ids de ``_get_closed_orders`` (os mesmos que os dois cálculos
            contam, para a dedupe do delta ser exata).
        """
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(
                _("You don't have the access rights to get the point of sale closing control data.")
            )
        self.ensure_one()
        orders = self._get_closed_orders()
        closing = self.get_closing_control_data()
        fechamento = self.get_fechamento_data(closing_data=closing)
        return {
            'closing': closing,
            'fechamento': fechamento,
            'order_ids': orders.ids,
        }

    def get_fechamento_data(self, closing_data=None):
        """
        Coleta todos os dados necessários para o relatório de fechamento
        de caixa impresso na impressora térmica do PDV.

        Reaproveita a lógica do get_closing_control_data do core e adiciona:
        - Dados da empresa (razão social, CNPJ, IE, endereço)
        - Usuário e datas de abertura/fechamento
        - Fundo de caixa
        - Vendas agrupadas por método de pagamento
        - Sangrias (cash in/out) com motivo e valor
        - Saldo de movimentação (entradas - saídas)
        - Saldo detalhado por método (calculado, informado=0, diferença)

        Args:
            closing_data (dict|None): saída de ``get_closing_control_data``
                já calculada (usado pelo snapshot offline para não recalcular).
                Quando omitido, o método calcula.

        Returns:
            dict: Estrutura completa para renderizar o template FechamentoReceipt.
        """
        self.ensure_one()
        company = self.config_id.company_id

        # Reaproveita os dados que o core já calcula (ou usa o já calculado)
        if closing_data is None:
            closing_data = self.get_closing_control_data()

        # === EMPRESA ===
        empresa = {
            'nome': company.name or '',
            'cnpj': (company.x_cnpj or '').strip(),
            'ie': (company.x_ie or '').strip(),
            'endereco_linha1': (company.x_endereco_linha1 or '').strip(),
            'endereco_linha2': (company.x_endereco_linha2 or '').strip(),
            'telefone': company.phone or '',
        }

        # === USUÁRIO E DATAS ===
        # stop_at só é gravado quando o backend conclui o fechamento. Na
        # impressão feita pelo popup (antes do close_session_from_ui) ele
        # ainda está vazio: o fallback usa "agora" (UTC) e o recibo mostra o
        # instante da impressão, não uma data de fechamento persistida.
        identificacao = {
            'usuario': self.user_id.name or '',
            'data_abertura': self._fmt_manaus(self.start_at),
            'data_fechamento': self._fmt_manaus(self.stop_at or fields.Datetime.now()),
            'fundo_caixa': self.cash_register_balance_start or 0.0,
        }

        # === VENDAS POR MÉTODO ===
        metodos_pagamento = []

        # Cash (do default_cash_details)
        cash_details = closing_data.get('default_cash_details', {})
        if cash_details:
            metodos_pagamento.append({
                'nome': cash_details.get('name', 'Dinheiro'),
                'valor': cash_details.get('payment_amount', 0.0),
            })

        # Non-cash (cartões, pix, etc)
        for pm in closing_data.get('non_cash_payment_methods', []):
            metodos_pagamento.append({
                'nome': pm.get('name', ''),
                'valor': pm.get('amount', 0.0),
            })

        total_vendas = sum(m['valor'] for m in metodos_pagamento)

        # === VENDAS A PRAZO, SANGRIAS/SUPRIMENTOS, RECEBIMENTOS (helpers) ===
        orders = self._get_closed_orders()
        qtd_vendas = len(orders)
        identificacao['qtd_vendas'] = qtd_vendas
        identificacao['qtd_cupons'] = qtd_vendas
        vendas_prazo, total_vendas_prazo = self._get_vendas_prazo(orders)
        sangrias, suprimentos, total_sangrias, total_suprimentos = self._get_sangrias_suprimentos(cash_details)
        recebimentos, total_recebimentos, recebimentos_por_metodo = self._get_recebimentos()
        saldo_detalhado = self._calc_saldo_detalhado(
            metodos_pagamento, recebimentos_por_metodo,
            cash_details, total_sangrias,
        )

        # === MOVIMENTAÇÃO TOTAL (todos os métodos — auditoria) ===
        # Soma tudo que entrou/saiu na sessão, independente do meio de pagamento
        # (cartão, PIX, a prazo incluídos). Exibido na seção "MOVIMENTAÇÃO TOTAL"
        # do recibo, SEM a palavra "CAIXA" — não é o dinheiro físico da gaveta.
        mov_total_entradas = total_vendas + (identificacao['fundo_caixa'] or 0.0) + total_suprimentos + total_recebimentos
        mov_total_saidas = total_sangrias
        mov_total_saldo = mov_total_entradas - mov_total_saidas

        # === DINHEIRO EM CAIXA / SALDO DO CAIXA (RF-01) ===
        # Gaveta física = fundo + vendas em dinheiro + suprimentos +
        # recebimentos em dinheiro − sangrias. Exclui cartão/PIX/a prazo (esses
        # não ficam na gaveta). É o "SALDO DO CAIXA" que o operador confere.
        # `dinheiro_liquido` (vendas em dinheiro − sangrias) é o subtotal líquido
        # de vendas, exibido na seção "DINHEIRO EM CAIXA" (RF-01/RF-03).
        fundo_caixa = identificacao['fundo_caixa'] or 0.0
        saldo_caixa_dinheiro = self._calc_saldo_caixa_dinheiro(
            cash_details, total_sangrias, total_suprimentos,
            recebimentos_por_metodo, fundo_caixa,
        )
        dinheiro_liquido = self._calc_dinheiro_liquido(
            cash_details, total_sangrias,
        )

        return {
            'empresa': empresa,
            'identificacao': identificacao,
            'metodos_pagamento': metodos_pagamento,
            'total_vendas': total_vendas,
            'vendas_prazo': vendas_prazo,
            'total_vendas_prazo': total_vendas_prazo,
            'sangrias': sangrias,
            'total_sangrias': total_sangrias,
            'suprimentos': suprimentos,
            'total_suprimentos': total_suprimentos,
            'recebimentos': recebimentos,
            'total_recebimentos': total_recebimentos,
            'dinheiro_liquido': dinheiro_liquido,
            'saldo_movimentacao': {
                'entradas': saldo_caixa_dinheiro['entradas'],
                'saidas': saldo_caixa_dinheiro['saidas'],
                'saldo': saldo_caixa_dinheiro['saldo'],
            },
            'movimentacao_total': {
                'entradas': mov_total_entradas,
                'saidas': mov_total_saidas,
                'saldo': mov_total_saldo,
            },
            'saldo_detalhado': saldo_detalhado,
        }

    def _get_vendas_prazo(self, orders):
        """Coleta as vendas a prazo (pay_later) da sessão.

        No Odoo 18.0 o core NÃO filtra pay_later de non_cash_payment_methods
        no get_closing_control_data — pay_later aparece no saldo detalhado e no
        popup de fechamento. Buscamos direto nos pedidos para detalhar por
        cliente (o closing_control_data só agrega o total por método).

        Args:
            orders: recordset de pos.order já fechadas da sessão.

        Returns:
            tuple(list[dict], float): lista de vendas a prazo e total.
        """
        vendas_prazo = []
        prazo_payments = orders.payment_ids.filtered(
            lambda p: p.payment_method_id.type == 'pay_later'
        )
        for payment in prazo_payments:
            order = payment.pos_order_id
            partner = order.partner_id
            vendas_prazo.append({
                'cliente': partner.name if partner and partner.name != 'Public' else 'CONSUMIDOR',
                'data': self._fmt_manaus(order.date_order, '%d/%m/%Y %H:%M') if order.date_order else '',
                'valor': payment.amount,
            })
        total_vendas_prazo = sum(v['valor'] for v in vendas_prazo)
        return vendas_prazo, total_vendas_prazo

    def _get_sangrias_suprimentos(self, cash_details):
        """Extrai sangrias e suprimentos (cash in/out) dos detalhes de caixa.

        payment_ref vem como "POS/00012-out-motivo" — extraímos só o motivo.

        Args:
            cash_details: dict com os detalhes de dinheiro (default_cash_details).

        Returns:
            tuple(list, list, float, float): sangrias, suprimentos,
            total_sangrias, total_suprimentos.
        """
        sangrias = []
        suprimentos = []
        for move in cash_details.get('moves', []):
            ref = move.get('name', '')
            amount = move.get('amount', 0.0)
            # Remove o prefixo da sessão (ex: "POS/00012-")
            prefix = (self.name or '') + '-'
            if ref.startswith(prefix):
                resto = ref[len(prefix):]  # "out-motivo" ou "in-motivo"
                partes = resto.split('-', 1)
                motivo = partes[1] if len(partes) > 1 else resto
            else:
                motivo = ref
            if amount < 0:
                sangrias.append({'motivo': motivo, 'valor': abs(amount)})
            else:
                suprimentos.append({'motivo': motivo, 'valor': abs(amount)})
        total_sangrias = sum(s['valor'] for s in sangrias)
        total_suprimentos = sum(s['valor'] for s in suprimentos)
        return sangrias, suprimentos, total_sangrias, total_suprimentos

    def _calc_dinheiro_liquido(self, cash_details, total_sangrias):
        """Dinheiro líquido esperado na gaveta = vendas em dinheiro − sangrias.

        Diferente do ``saldo_caixa`` (que inclui fundo de caixa, suprimentos,
        recebimentos e vendas de outros métodos), este é especificamente o
        dinheiro físico: o que entrou em vendas à vista menos o que foi
        retirado em sangrias (RF-01/RF-05).

        Returns:
            float: dinheiro líquido esperado na gaveta.
        """
        dinheiro_bruto = cash_details.get('payment_amount', 0.0) if cash_details else 0.0
        return dinheiro_bruto - total_sangrias

    def _calc_saldo_caixa_dinheiro(self, cash_details, total_sangrias,
                                    total_suprimentos, recebimentos_por_metodo,
                                    fundo_caixa):
        """Saldo do caixa físico (gaveta) = fundo + vendas em dinheiro +
        suprimentos + recebimentos em dinheiro − sangrias.

        Exclui cartão/PIX/a prazo — esses meios não ficam na gaveta. É o
        "SALDO DO CAIXA" que o operador confere no fechamento (RF-01/RF-05).

        Diferente do ``saldo_movimentacao`` antigo (que somava TODOS os métodos
        e por isso inflava o caixa com vendas de cartão), este é só dinheiro
        físico. O total todos-os-métodos continua disponível no payload como
        ``movimentacao_total`` (auditoria).

        Recebimentos em dinheiro são casados pela chave ``cash_details.name``
        em ``recebimentos_por_metodo``. FRÁGIL: ``recebimentos_por_metodo`` é
        keyado por ``x_payment_method_id.name`` (namespace diferente do método
        de dinheiro do POS). Se o nome não bater (ex.: método POS renomeado),
        cai em ``0.0`` — conservativo: prefere subestimar a gaveta a inflá-la.
        O recebimento continua visível na seção RECEBIMENTOS e em
        ``movimentacao_total``; só a atribuição à gaveta é conservativa.

        Args:
            cash_details: dict default_cash_details (payment_amount = vendas $).
            total_sangrias: float retirado em sangrias.
            total_suprimentos: float entrado em suprimentos (sempre dinheiro).
            recebimentos_por_metodo: dict nome do método → soma de recebimentos.
            fundo_caixa: float do fundo de caixa de abertura.

        Returns:
            dict: ``{entradas, saidas, saldo, vendas_dinheiro, receb_dinheiro}``.
            Offline-safe (RF-04): função pura, sem RPC.
        """
        vendas_dinheiro = cash_details.get('payment_amount', 0.0) if cash_details else 0.0
        nome_dinheiro = cash_details.get('name', 'Dinheiro') if cash_details else 'Dinheiro'
        receb_dinheiro = recebimentos_por_metodo.get(nome_dinheiro, 0.0)
        entradas = (fundo_caixa or 0.0) + vendas_dinheiro + total_suprimentos + receb_dinheiro
        saidas = total_sangrias
        return {
            'entradas': entradas,
            'saidas': saidas,
            'saldo': entradas - saidas,
            'vendas_dinheiro': vendas_dinheiro,
            'receb_dinheiro': receb_dinheiro,
        }

    def _get_recebimentos(self):
        """Coleta os recebimentos (account.payment inbound) criados pelo
        botão Recebimento no PDV.

        Returns:
            tuple(list[dict], float, dict[str, float]): lista de recebimentos,
            total e breakdown por método de pagamento (nome → soma). O dict
            ``recebimentos_por_metodo`` alimenta o SALDO DETALHADO (DEC-005).
        """
        recebimentos = []
        recebimentos_por_metodo = {}
        for payment in self.bank_payment_ids.filtered(
            lambda p: p.payment_type == 'inbound' and p.partner_type == 'customer'
                      and p.memo and 'Recebimento PDV' in p.memo
        ):
            # Lazy-safe: pagamentos antigos sem x_payment_method_id caem em '—'
            forma_pagamento = payment.x_payment_method_id.name or '—'
            recebimentos.append({
                'cliente': payment.partner_id.name or '',
                # account.payment.date é Date (sem hora): usamos create_date
                # para sair a hora real do recebimento, no fuso do caixa.
                'data': self._fmt_manaus(payment.create_date, '%d/%m/%Y %H:%M'),
                'valor': payment.amount,
                'memo': payment.memo or '',
                'forma_pagamento': forma_pagamento,
            })
            recebimentos_por_metodo[forma_pagamento] = (
                recebimentos_por_metodo.get(forma_pagamento, 0.0) + payment.amount
            )
        total_recebimentos = sum(r['valor'] for r in recebimentos)
        return recebimentos, total_recebimentos, recebimentos_por_metodo

    def _calc_saldo_detalhado(self, metodos_pagamento, recebimentos_por_metodo=None,
                              cash_details=None, total_sangrias=0.0):
        """Calcula o saldo detalhado por método de pagamento.

        Calculado/Sistema = vendas + recebimentos por método.
        No método Dinheiro, o calculado é reduzido pelas sangrias
        (vendas em dinheiro − sangrias = dinheiro_liquido), para que a
        diferença exibida no SALDO DETALHADO DO CAIXA não mostre a sangria
        como se fosse falta de dinheiro.
        Informado = 0 (operador preenche na hora — por enquanto 0).
        Diferença = informado - calculado = -calculado (por enquanto).

        Args:
            metodos_pagamento: lista de dicts com 'nome' e 'valor'.
            recebimentos_por_metodo: dict nome do método → soma dos
                recebimentos (default {}).
            cash_details: dict com 'name' do método de dinheiro (default None).
            total_sangrias: float com total retirado em sangrias (default 0.0).

        Returns:
            list[dict]: saldo detalhado por método.
        """
        recebimentos_por_metodo = recebimentos_por_metodo or {}
        vendas_por_metodo = {}
        for metodo in metodos_pagamento:
            nome = metodo['nome']
            vendas_por_metodo[nome] = vendas_por_metodo.get(nome, 0.0) + metodo['valor']

        # DEC-006: união dos métodos de vendas e de recebimentos. Preserva a
        # ordem de metodos_pagamento (cash primeiro) e anexa métodos que só
        # aparecem em recebimentos (ex: só PIX em recebimentos, sem venda PIX).
        nomes = list(vendas_por_metodo) + [
            n for n in recebimentos_por_metodo if n not in vendas_por_metodo
        ]

        nome_dinheiro = cash_details.get('name', 'Dinheiro') if cash_details else 'Dinheiro'
        total_sangrias = total_sangrias or 0.0

        saldo_detalhado = []
        for nome in nomes:
            calculado = vendas_por_metodo.get(nome, 0.0) + recebimentos_por_metodo.get(nome, 0.0)
            # No método Dinheiro, desconta as sangrias do valor calculado.
            if nome == nome_dinheiro and total_sangrias:
                calculado -= total_sangrias
            saldo_detalhado.append({
                'nome': nome,
                'calculado': calculado,
                'informado': 0.0,
                'diferenca': 0.0 - calculado,
            })
        return saldo_detalhado

    def action_print_fechamento(self):
        """Retorna uma action do tipo ``ir.actions.client`` que abre a URL
        do controller de reimpressão do fechamento numa nova janela.
        Usado pelo botão "Imprimir Fechamento" na form view de pos.session.
        """
        self.ensure_one()
        url = '/pos/fechamento/%d' % self.id
        return {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }

    @api.model
    def faturas_aberto_data(self, partner_id, limit=50):
        """Faturas em aberto de um parceiro + o TOTAL residual, tudo no backend.

        Fonte unica da verdade do popup de Recebimento: o JS exibe o que
        o backend devolve e nao soma nada client-side — a conta do total
        vive no helper do parceiro (e é a MESMA lista que o wizard do cadastro
        lê, DEC-003).

        Args:
            partner_id (int): ID do res.partner.
            limit (int): teto de faturas (o popup nao pagina; 50 cobre o
                caso real de uso).

        Returns:
            dict: {'faturas': [{id, name, invoice_date_due, amount_residual,
            payment_state}...], 'total_residual': float, 'truncado': bool} —
            faturas ordenadas por vencimento; 'total_residual' soma TODAS as
            faturas abertas e 'truncado' avisa quando a lista foi cortada.
        """
        return self.env['res.partner'].browse(
            partner_id
        )._prazo_faturas_abertas(limit=limit)

    def create_recebimento(self, invoice_id, amount=None, payment_method_name='', payment_method_id=None):
        """Cria um recebimento (account.payment inbound) para uma fatura
        especifica, reconciliando automaticamente o pagamento com a fatura.
        Usado pelo botao Recebimento no PDV.

        O trabalho de pagar/reconciliar/movimentar é o núcleo compartilhado
        (``account.move._prazo_registrar_recebimento``, DEC-002); aqui ficam só
        os enfeites de caixa: a sessão que recebe e o comprovante térmico.

        Args:
            invoice_id: int - ID da fatura (account.move) a ser quitada
            amount: float - valor a receber (opcional). Se None, usa o
                valor residual da fatura (comportamento legado).
            payment_method_name: str - nome do metodo de pagamento exibido
                no comprovante (DEC-001). Fallback legado quando
                ``payment_method_id`` nao e informado.
            payment_method_id: int - ID do pos.payment.method escolhido no
                PDV (DEC-001). Tem prioridade sobre ``payment_method_name``:
                o backend resolve o nome via ORM e persiste o Many2one no
                account.payment. Se invalido/inexistente, cai no fallback
                (nao quebra o recebimento).

        Returns:
            dict with success/message. Em caso de sucesso, inclui a chave
            ``comprovante`` (DEC-004) com os dados para impressao termica:
            fatura, pedido, cliente, valor_pago, forma_pagamento, data_hora,
            numero_pdv e operador.
        """
        invoice = self.env['account.move'].browse(invoice_id)
        resultado = invoice._prazo_registrar_recebimento(
            amount=amount,
            payment_method_name=payment_method_name,
            payment_method_id=payment_method_id,
            pos_session=self,
            memo_prefix='Recebimento PDV',
        )
        if not resultado['success']:
            return resultado

        payment = resultado['payment']
        # DEC-004 (pedido-na-notinha): o comprovante identifica o pedido que
        # originou a fatura. A relacao e nativa do core: o pos.order aponta a
        # fatura em account_move, e account.move.pos_order_ids e a One2many
        # inversa gravada em _prepare_invoice_vals (pos_order_ids = self.ids).
        # Fallback: invoice_origin (o core grava o nome do pedido na fatura).
        # Sem vinculo nem origem: '—'. Leitura em empresa unica (rule do core
        # e so multi-company), sem sudo e sem N+1: os dois acessos sao feitos
        # uma unica vez por recebimento.
        pedido = invoice.pos_order_ids[:1]
        numero_pedido = (
            (pedido.pos_reference or pedido.name) if pedido else False
        ) or invoice.invoice_origin or '—'
        # DEC-004: dados do comprovante de pagamento p/ impressao termica.
        # Nao inclui saldo restante (fora do escopo da feature).
        return {
            'success': True,
            'message': resultado['message'],
            'comprovante': {
                'fatura': invoice.name,
                'pedido': numero_pedido,
                'cliente': invoice.partner_id.name or '',
                'valor_pago': payment.amount,
                'forma_pagamento': (
                    payment.x_payment_method_id.name
                    if payment.x_payment_method_id else payment_method_name
                ),
                'data_hora': self._fmt_manaus(fields.Datetime.now()),
                'numero_pdv': self.config_id.id,
                'operador': self.user_id.name,
            },
        }

    def create_recebimentos(self, lines, payment_method_id=None):
        """Registra o recebimento de VÁRIAS faturas numa única transação.

        O lote é tudo-ou-nada (DEC-004): todas as linhas são pré-validadas
        antes de qualquer pagamento ser criado (DEC-015); se uma única linha
        estiver inválida, levanta erro nomeando a fatura e nada é gravado.
        Cada fatura é recebida pelo núcleo compartilhado
        ``account.move._prazo_registrar_recebimento`` — este método só agrupa,
        valida o lote e monta o comprovante único (DEC-002).

        Args:
            lines (list[dict]): ``[{'invoice_id': int, 'amount': float}, ...]``
                na ordem em que o operador confirmou.
            payment_method_id (int): método de pagamento escolhido no PDV —
                o MESMO para o lote inteiro (DEC-008).

        Returns:
            dict: ``{'success': True, 'message': str, 'comprovante': {...}}``.
            O comprovante carrega cliente, data_hora, numero_pdv, operador,
            forma_pagamento, ``valor_total`` e ``faturas`` (lista com fatura,
            pedido e valor_pago, na ordem recebida).
        """
        self.ensure_one()
        if not lines:
            raise UserError('Nenhuma fatura informada para recebimento.')

        # ── Pré-validação do lote INTEIRO antes de criar qualquer pagamento ──
        faturas = []
        vistas = set()
        for linha in lines:
            linha = linha or {}
            invoice_id = linha.get('invoice_id')
            amount = linha.get('amount')
            fatura = (
                self.env['account.move'].browse(invoice_id)
                if invoice_id else self.env['account.move']
            )
            if not fatura.exists():
                raise UserError('Fatura %s nao encontrada.' % invoice_id)
            if fatura.id in vistas:
                raise UserError(
                    'A fatura %s aparece mais de uma vez no recebimento.'
                    % fatura.name
                )
            vistas.add(fatura.id)
            if fatura.state != 'posted':
                raise UserError(
                    'A fatura %s nao esta confirmada (state=%s).'
                    % (fatura.name, fatura.state)
                )
            if fatura.payment_state not in ('not_paid', 'partial'):
                raise UserError('A fatura %s ja foi quitada.' % fatura.name)
            try:
                amount = float(amount)
            except (TypeError, ValueError):
                raise UserError(
                    'Valor invalido para a fatura %s.' % fatura.name
                )
            if amount <= 0:
                raise UserError(
                    'Valor invalido (%.2f) para a fatura %s: o valor deve '
                    'ser maior que zero.' % (amount, fatura.name)
                )
            if amount < 1.0:
                raise UserError(
                    'Valor minimo de R$ 1,00 (fatura %s).' % fatura.name
                )
            if amount > fatura.amount_residual + 0.001:
                raise UserError(
                    'Valor superior ao saldo da fatura %s (R$ %.2f).'
                    % (fatura.name, fatura.amount_residual)
                )
            faturas.append((fatura, amount))

        # O comprovante é UM e tem um único "cliente": faturas de clientes
        # diferentes no mesmo lote seriam um comprovante incoerente.
        parceiro = faturas[0][0].partner_id
        if any(fatura.partner_id != parceiro for fatura, _amount in faturas):
            raise UserError(
                'As faturas do recebimento pertencem a clientes diferentes.'
            )

        # ── Execução: núcleo compartilhado, uma fatura por vez ─────────────
        pagamentos = []
        for fatura, amount in faturas:
            resultado = fatura._prazo_registrar_recebimento(
                amount=amount,
                payment_method_id=payment_method_id,
                pos_session=self,
                memo_prefix='Recebimento PDV',
            )
            if not resultado.get('success'):
                # Corrida (fatura paga em outro caixa entre a validação e a
                # criação): levanta para a transação da RPC desfazer o lote.
                raise UserError(
                    'Falha ao receber a fatura %s: %s'
                    % (fatura.name, resultado.get('message', ''))
                )
            pagamentos.append((fatura, resultado))

        # ── Comprovante único: lista por fatura + total recebido ───────────
        primeiro_pagamento = pagamentos[0][1]['payment']
        forma_pagamento = (
            primeiro_pagamento.x_payment_method_id.name
            if primeiro_pagamento.x_payment_method_id else ''
        )
        itens = []
        valor_total = 0.0
        for fatura, resultado in pagamentos:
            pedido = fatura.pos_order_ids[:1]
            numero_pedido = (
                (pedido.pos_reference or pedido.name) if pedido else False
            ) or fatura.invoice_origin or '—'
            pago = resultado['payment'].amount
            valor_total += pago
            itens.append({
                'fatura': fatura.name,
                'pedido': numero_pedido,
                'valor_pago': pago,
            })
        valor_total = round(valor_total, 2)

        return {
            'success': True,
            'message': 'Recebidos R$ %.2f em %d faturas.'
                       % (valor_total, len(itens)),
            'comprovante': {
                'cliente': parceiro.name or '',
                'data_hora': self._fmt_manaus(fields.Datetime.now()),
                'numero_pdv': self.config_id.id,
                'operador': self.user_id.name,
                'forma_pagamento': forma_pagamento,
                'valor_total': valor_total,
                'faturas': itens,
            },
        }

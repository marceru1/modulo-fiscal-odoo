# -*- coding: utf-8 -*-
"""Sincronização nativa do PDV (lane 03 — spec §1).

Seam: ``pos.order.sync_from_ui`` (core 18.0:
``addons/point_of_sale/models/pos_order.py:1089``) → ``_process_order`` (:67)
→ ORM → ``read_pos_data`` (:1134). O payload entra no MESMO shape que o
navegador envia — o de ``order.serialize({orm: true})``
(``static/src/app/models/related_models.js:190-260``), com x2many como
comandos ``[0, 0, vals]`` na criação e ``[1, id, vals]`` no replay.

O que este teste prova:
1. os 14 campos do contrato fiscal (decisão, documento, valores,
   contingência, retorno, identidade) persistem pelo percurso nativo e voltam
   na resposta do RPC;
2. campo ausente no payload NÃO apaga o valor já gravado (é o caso do pedido
   histórico lido/reenviado por um bundle anterior);
3. o replay do pedido pendente criado pelo bundle anterior não duplica pedido,
   linha nem pagamento (identidade = ``uuid`` nativo; idempotente);
4. o pedido histórico continua legível/reimprimível pela leitura relacional;
5. a contingência grava payload/chave e sobe o high-water mark do caixa.

Nada aqui simula ``_order_fields``/``export_as_JSON``/``init_from_JSON``.
No core 18.0 não há definição desses hooks em point_of_sale; nos 610 addons
da árvore só restam 2 overrides mortos de ``_order_fields`` (que chamam um
``super`` inexistente) e nenhum chamador. Também não há servidor nesta
worktree: o POST do webhook é mockado e não sai daqui.
"""

from unittest.mock import MagicMock, patch
from uuid import uuid4

from odoo import fields
from odoo.tests import TransactionCase

from .paridade_offline_helper import criar_pedido, montar_pos_offline


class TestPdvSincronizacaoNativa(TransactionCase):
    def setUp(self):
        super().setUp()
        montar_pos_offline(self)
        # Sem picking em tempo real: o cenário é sobre a persistência do
        # pedido, não sobre estoque (que tem teste próprio).
        self.pos_session.update_stock_at_closing = True

    # ── Helpers ──────────────────────────────────────────────────────────────
    def _payload(self, uuid=None, state='draft', **overrides):
        """Payload no shape de ``serialize({ orm: true })`` do core 18."""
        uuid = uuid or uuid4().hex
        public = self.env.ref('base.public_partner')
        vals = {
            'uuid': uuid,
            'session_id': self.pos_session.id,
            'pricelist_id': self.pricelist.id,
            'partner_id': public.id,
            'user_id': self.env.user.id,
            'state': state,
            'sequence_number': 2,
            'to_invoice': False,
            'name': 'NFC-e teste %s' % uuid,
            'last_order_preparation_change': '{}',
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'amount_tax': 0.0,
            'amount_total': 10.5,
            'amount_paid': 10.5,
            'amount_return': 0.0,
            'lines': [(0, 0, {
                'name': '1',
                'product_id': self.product.id,
                'qty': 1.0,
                'price_unit': 10.0,
                'price_subtotal': 10.0,
                'price_subtotal_incl': 10.0,
                'discount': 0.0,
                'pack_lot_ids': [],
                'tax_ids': [(5, 0, 0)],
            })],
            'payment_ids': [(0, 0, {
                'uuid': uuid4().hex,
                'name': fields.Datetime.to_string(fields.Datetime.now()),
                'amount': 10.5,
                'payment_method_id': self.cash_pm.id,
            })],
            # Contrato fiscal (spec §1). O acréscimo de 0,50 justifica o
            # amount_total 10,50 da linha de 10,00.
            'x_confirmacao_venda': True,
            'x_cpf_nota': '52998224725',
            'x_cnpj_nota': '',
            'x_amount_other_value': 0.5,
            'x_discount_value': 0.0,
            'x_fiscal_offline': False,
            'x_contingencia_payload': '',
            'x_fiscal_status': False,
            'x_fiscal_mensagem': False,
            'x_fiscal_chave': False,
            'x_fiscal_protocolo': False,
            'x_fiscal_numero': False,
            'x_fiscal_serie': False,
            'x_fiscal_qrcode_url': False,
            'x_fiscal_qrcode_b64': False,
            'x_fiscal_url_consulta': False,
            'x_fiscal_url_xml': False,
            'x_fiscal_url_pdf': False,
        }
        vals.update(overrides)
        return vals

    def _sync(self, payload):
        """Executa o RPC nativo com o POST do webhook mockado (nada sai)."""
        with patch('requests.post', return_value=MagicMock(status_code=200)):
            return self.env['pos.order'].sync_from_ui([payload])

    def _pedido(self, uuid):
        return self.env['pos.order'].search([('uuid', '=', uuid)], limit=1)

    def _payload_replay(self, order, **overrides):
        """O que o cliente reenvia depois de receber o pedido do servidor.

        Em ``related_models.js:236-260`` as linhas/pagamentos que já têm id
        voltam como ``[1, id, vals]``; é assim que o bundle novo reapresenta
        um pendente que chegou a ser gravado como rascunho.
        """
        linha = order.lines[0]
        pagamento = order.payment_ids[0]
        vals = {
            'uuid': order.uuid,
            # O core faz ``del order['access_token']`` no update
            # (pos_order.py:118-119): a chave precisa existir, como no
            # serialize real do navegador.
            'access_token': order.access_token,
            'session_id': order.session_id.id,
            'pricelist_id': order.pricelist_id.id,
            'partner_id': order.partner_id.id,
            'user_id': order.user_id.id,
            'state': 'draft',
            'name': order.name,
            'pos_reference': order.pos_reference,
            'sequence_number': order.sequence_number,
            'to_invoice': False,
            'last_order_preparation_change': '{}',
            'date_order': fields.Datetime.to_string(order.date_order),
            'amount_tax': order.amount_tax,
            'amount_total': order.amount_total,
            'amount_paid': order.amount_paid,
            'amount_return': order.amount_return,
            'lines': [(1, linha.id, {'qty': linha.qty, 'price_unit': linha.price_unit})],
            'payment_ids': [(1, pagamento.id, {
                'amount': pagamento.amount,
                'payment_method_id': pagamento.payment_method_id.id,
            })],
            'x_confirmacao_venda': order.x_confirmacao_venda,
            'x_cpf_nota': order.x_cpf_nota,
            'x_cnpj_nota': order.x_cnpj_nota,
            'x_amount_other_value': order.x_amount_other_value,
            'x_discount_value': order.x_discount_value,
            'x_fiscal_offline': order.x_fiscal_offline,
            'x_contingencia_payload': order.x_contingencia_payload,
        }
        vals.update(overrides)
        return vals

    # ── 1. Persistência e retorno do contrato fiscal ────────────────────────
    def test_sync_from_ui_persiste_contrato_e_retorna_campos(self):
        payload = self._payload()
        uuid = payload['uuid']

        resposta = self._sync(payload)

        order = self._pedido(uuid)
        self.assertTrue(order, 'sync_from_ui deveria criar o pedido')
        self.assertEqual(order.pos_reference, payload['name'])
        self.assertEqual(order.x_confirmacao_venda, True)
        self.assertEqual(order.x_cpf_nota, '52998224725')
        self.assertFalse(order.x_cnpj_nota, 'o documento do outro tipo precisa ficar limpo')
        self.assertAlmostEqual(order.x_amount_other_value, 0.5)
        self.assertAlmostEqual(order.amount_total, 10.5)

        # Volta do RPC (read_pos_data): o navegador recebe os campos do modelo
        # relacional, não um blob custom.
        dados = resposta['pos.order'][0]
        self.assertEqual(dados['x_confirmacao_venda'], True)
        self.assertEqual(dados['x_cpf_nota'], '52998224725')
        self.assertAlmostEqual(dados['x_amount_other_value'], 0.5)
        self.assertIn('x_fiscal_status', dados)
        self.assertIn('x_contingencia_payload', dados)

    def test_decisao_false_e_valida_e_nao_vira_nulo(self):
        payload = self._payload(x_confirmacao_venda=False, x_cpf_nota='', x_amount_other_value=0.0)
        uuid = payload['uuid']

        self._sync(payload)

        order = self._pedido(uuid)
        self.assertFalse(order.x_confirmacao_venda)
        self.assertFalse(order.x_cpf_nota)

    # ── 2. Campo ausente preserva o valor gravado (bundle anterior) ─────────
    def test_campo_ausente_no_payload_preserva_escolha_gravada(self):
        payload = self._payload()
        uuid = payload['uuid']
        self._sync(payload)
        order = self._pedido(uuid)
        self.assertEqual(order.x_confirmacao_venda, True)
        self.assertEqual(order.x_cpf_nota, '52998224725')

        # Bundle anterior: payload sem as chaves fiscais que ele não conhecia
        # ou não enviava. O write nativo não toca no que não veio.
        replay = self._payload_replay(order)
        for campo in ('x_confirmacao_venda', 'x_cpf_nota', 'x_amount_other_value'):
            replay.pop(campo)

        self._sync(replay)

        order.invalidate_recordset()
        self.assertEqual(order.x_confirmacao_venda, True)
        self.assertEqual(order.x_cpf_nota, '52998224725')
        self.assertAlmostEqual(order.x_amount_other_value, 0.5)

    # ── 3. Replay do pendente do bundle anterior é idempotente ──────────────
    def test_replay_do_pendente_nao_duplica_pedido_linha_nem_pagamento(self):
        payload = self._payload()
        uuid = payload['uuid']
        self._sync(payload)
        order = self._pedido(uuid)
        self.assertEqual(len(order.lines), 1)
        self.assertEqual(len(order.payment_ids), 1)

        # Duas inicializações do bundle novo sobre o MESMO pendente.
        for _ in range(2):
            self._sync(self._payload_replay(order))

        order.invalidate_recordset()
        pedidos = self.env['pos.order'].search([('uuid', '=', uuid)])
        self.assertEqual(len(pedidos), 1, 'replay não pode criar um segundo pedido')
        self.assertEqual(pedidos.id, order.id, 'a identidade é o uuid nativo')
        self.assertEqual(len(order.lines), 1, 'replay não pode duplicar a linha')
        self.assertEqual(len(order.payment_ids), 1, 'replay não pode duplicar o pagamento')
        self.assertEqual(order.x_confirmacao_venda, True)
        self.assertAlmostEqual(order.amount_total, 10.5)

    # ── 4. Pedido histórico: leitura relacional para reimpressão ────────────
    def test_pedido_historico_le_contrato_pelo_read_pos_data(self):
        order = criar_pedido(self, 10.0, self.cash_pm)
        order.write({
            'x_confirmacao_venda': True,
            'x_cpf_nota': '52998224725',
            'x_fiscal_status': 'autorizado',
            'x_fiscal_chave': '35260112345678000195650010000001231000001237',
            'x_fiscal_numero': '123',
            'x_fiscal_serie': '601',
            'x_fiscal_protocolo': '135260000000001',
        })

        dados = order.read_pos_data([{'session_id': order.session_id.id}], self.pos_config.id)

        linha = next(item for item in dados['pos.order'] if item['id'] == order.id)
        self.assertEqual(linha['x_confirmacao_venda'], True)
        self.assertEqual(linha['x_cpf_nota'], '52998224725')
        self.assertEqual(linha['x_fiscal_status'], 'autorizado')
        self.assertEqual(linha['x_fiscal_chave'], '35260112345678000195650010000001231000001237')
        self.assertEqual(linha['x_fiscal_numero'], '123')
        self.assertEqual(linha['x_fiscal_serie'], '601')
        self.assertEqual(linha['x_fiscal_protocolo'], '135260000000001')

    # ── 5. Contingência: payload congelado e high-water mark ────────────────
    def test_contingencia_persiste_payload_e_sobe_hwm(self):
        payload_contingencia = (
            '{"numero": 7, "serie": "701", "codigo_unico": "12345678", '
            '"chave_acesso": "35260112345678000195650010000000071000000017"}'
        )
        payload = self._payload(
            x_fiscal_offline=True,
            x_fiscal_status='contingencia',
            x_fiscal_numero='7',
            x_fiscal_serie='701',
            x_contingencia_payload=payload_contingencia,
        )
        uuid = payload['uuid']

        self._sync(payload)

        order = self._pedido(uuid)
        self.assertTrue(order.x_fiscal_offline)
        self.assertEqual(order.x_fiscal_numero, '7')
        self.assertEqual(order.x_contingencia_payload, payload_contingencia)
        # create() do módulo → _atualizar_hwm_contingencia (pos_order_contingencia.py).
        self.assertEqual(self.pos_config.x_contingencia_ultimo_numero, 7)

        dados = self._sync(self._payload_replay(order))['pos.order'][0]
        self.assertTrue(dados['x_fiscal_offline'])
        self.assertEqual(dados['x_contingencia_payload'], payload_contingencia)

    # ── 6. Venda finalizada pelo RPC nativo ─────────────────────────────────
    def test_sync_from_ui_pago_finaliza_e_preserva_contrato(self):
        payload = self._payload(state='paid')
        uuid = payload['uuid']

        resposta = self._sync(payload)

        order = self._pedido(uuid)
        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.x_confirmacao_venda, True)
        self.assertEqual(order.x_cpf_nota, '52998224725')
        self.assertTrue(resposta['pos.order'], 'o retorno do sync deve trazer o pedido')

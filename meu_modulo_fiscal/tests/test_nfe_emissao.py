# -*- coding: utf-8 -*-
"""Emissão: POST no webhook NF-e (contrato 09/12/2026) em vez de simulação.

O botão **Emitir** transmite via ``requests.post`` ao middleware
(``POST /api/odoo/nfe``, ``X-Webhook-Token`` próprio) e trata as respostas
do contrato: 200 recibo marca a nota Enviada; 422 erro_fiscal vira mensagem
ao operador; 401/429/500/timeout mantêm a nota Validada para reenvio.

O conteúdo do payload segue testado direto em ``_nfe_preparar_envio`` — é o
MESMO dict que a transmissão envia; a aposentadoria da simulação mudou o
transporte, não o shape. Sem servidor rodando nesta worktree: todo HTTP é
mockado (nada sai daqui).
"""

import json
from unittest.mock import MagicMock, patch

import requests

from odoo.exceptions import UserError
from odoo.tests import TransactionCase

from .nfe_helper import NfeTransferMixin


class TestNfeEmissao(NfeTransferMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._nfe_preparar_cenario()

    def setUp(self):
        super().setUp()
        # Config do webhook NF-e (contrato): a URL base é a MESMA do webhook
        # do PDV e o token é SEPARADO. TransactionCase reverte ao fim do teste.
        param = self.env['ir.config_parameter'].sudo()
        param.set_param(
            'meu_modulo_fiscal.middleware_url', 'https://middleware-teste.local')
        param.set_param('meu_modulo_fiscal.nfe_webhook_secret', '0000')

    def _nota_validada(self, **kw):
        nota = self._nfe_preparar_nota_valida(**kw)
        nota.nfe_validar()
        self.assertEqual(nota.state, 'validada')
        return nota

    @staticmethod
    def _resposta(status_code, corpo):
        resposta = MagicMock()
        resposta.status_code = status_code
        resposta.json.return_value = corpo
        return resposta

    # ── Caminho feliz: recibo 200 → 'Enviada ao middleware' ──────────────────
    def test_emitir_posta_e_grava_recibo(self):
        nota = self._nota_validada()
        corpo = {'status': 'sucesso', 'referencia': nota.name, 'documento_id': 42}

        with patch('requests.post', return_value=self._resposta(200, corpo)) as post:
            acao = nota.nfe_emitir()

        self.assertEqual(nota.state, 'enviada')
        self.assertEqual(nota.nfe_middleware_documento_id, 42)
        self.assertTrue(nota.nfe_enviada_em)
        # Notificação de recibo (o recibo NÃO é autorização).
        self.assertEqual(acao['type'], 'ir.actions.client')
        self.assertEqual(acao['tag'], 'display_notification')
        # Mesmo JSON da simulação, byte a byte (contrato §2).
        argumentos = post.call_args
        self.assertEqual(
            argumentos.args[0],
            'https://middleware-teste.local/api/odoo/nfe',
        )
        self.assertEqual(argumentos.kwargs['timeout'], 10.0)
        self.assertEqual(
            argumentos.kwargs['headers'],
            {'X-Webhook-Token': '0000'},
            "token SEPARADO do secret do PDV",
        )
        carga = argumentos.kwargs['json']
        self.assertEqual(carga['nota'], {
            'id': nota.id,
            'referencia': nota.name,
            'modelo': '55',
            'situacao': 'validada',
        })
        self.assertEqual(carga['pagamento'], {'forma': '2', 'valor': 0.0})
        self.assertIn('codigo_produto', carga['itens'][0])
        self.assertEqual(carga['itens'][0]['unidade'], 'UND')

    def test_emitir_ja_recebido_tambem_marca_enviada(self):
        nota = self._nota_validada()

        with patch('requests.post', return_value=self._resposta(200, {
            'status': 'ja_recebido', 'referencia': nota.name, 'documento_id': 42,
        })):
            nota.nfe_emitir()

        self.assertEqual(nota.state, 'enviada')
        self.assertEqual(nota.nfe_middleware_documento_id, 42)

    # ── 422: recusa fiscal × recusa de estrutura ─────────────────────────────
    def test_erro_fiscal_vira_mensagem_do_operador(self):
        nota = self._nota_validada()

        with patch('requests.post', return_value=self._resposta(422, {
            'status': 'erro_fiscal', 'referencia': nota.name,
            'erro': 'Emissor NF-e não configurado (NFE_EMITENTE_CNPJ ausente).',
        })):
            with self.assertRaises(UserError) as erro:
                nota.nfe_emitir()

        self.assertIn('NFE_EMITENTE_CNPJ', str(erro.exception))
        self.assertEqual(nota.state, 'validada', "recusa fiscal não muda o estado")

    def test_erro_validacao_recusa_estrutura_para_triagem_tecnica(self):
        nota = self._nota_validada()

        with patch('requests.post', return_value=self._resposta(422, {
            'status': 'erro_validacao', 'errors': {'itens': ['quantidade required']},
        })):
            with self.assertRaises(UserError):
                nota.nfe_emitir()

        self.assertEqual(nota.state, 'validada')

    # ── 401/429/500/timeout: reenvio liberado, estado intacto ────────────────
    def test_recusas_tecnicas_mantem_validada_para_reenvio(self):
        nota = self._nota_validada()
        corpo = {'status': 'erro', 'referencia': nota.name}

        for status_code in (401, 429, 500):
            with patch(
                    'requests.post',
                    return_value=self._resposta(status_code, corpo),
            ):
                with self.assertRaises(UserError):
                    nota.nfe_emitir()
            self.assertEqual(
                nota.state, 'validada', "HTTP %s é reenviável" % status_code,
            )

    def test_timeout_nao_muda_estado_e_permite_reenvio(self):
        nota = self._nota_validada()

        with patch('requests.post', side_effect=requests.exceptions.Timeout()):
            with self.assertRaises(UserError):
                nota.nfe_emitir()

        self.assertEqual(nota.state, 'validada')

    # ── Config ausente: fail-closed, sem HTTP ─────────────────────────────────
    def test_sem_token_nao_envia_nada(self):
        nota = self._nota_validada()
        self.env['ir.config_parameter'].sudo().set_param(
            'meu_modulo_fiscal.nfe_webhook_secret', False)

        with patch('requests.post') as post:
            with self.assertRaises(UserError):
                nota.nfe_emitir()

        self.assertFalse(post.called)
        self.assertEqual(nota.state, 'validada')

    # ── Guardas inalteradas: checadas ANTES de qualquer HTTP ─────────────────
    def test_emitir_em_rascunho_falha(self):
        picking = self._criar_transferencia()
        nota = self.env['nfe.documento']._nfe_obter_ou_criar(picking)

        with patch('requests.post') as post, self.assertRaises(UserError):
            nota.nfe_emitir()

        self.assertFalse(post.called)

    def test_emitir_origem_inelegivel_falha_no_servidor(self):
        nota = self._nota_validada()
        nota.picking_id.x_nfe_filial_id = False

        with patch('requests.post') as post, self.assertRaises(UserError):
            nota.nfe_emitir()

        self.assertFalse(post.called)

    def test_reemitir_nota_ja_enviada_falha(self):
        nota = self._nota_validada()
        with patch('requests.post', return_value=self._resposta(
                200, {'status': 'sucesso', 'documento_id': 42})):
            nota.nfe_emitir()

        with patch('requests.post') as post, self.assertRaises(UserError):
            nota.nfe_emitir()

        self.assertFalse(post.called)

    def test_sem_pagamento_com_valor_bloqueia_emissao(self):
        nota = self._nota_validada()
        nota.write({'forma_pagamento': 'sem_pagamento', 'valor_pagamento': 10})

        with patch('requests.post') as post, self.assertRaises(UserError):
            nota.nfe_emitir()

        self.assertFalse(post.called)

    # ── Whitelist de tributos da emissão v1 (contrato, item 5) ───────────────
    def test_cst_fora_da_whitelist_bloqueia_validacao(self):
        nota = self._nfe_preparar_nota_valida()
        nota.nfe_validar()
        self.assertEqual(nota.state, 'validada')
        nota.linha_ids.sudo().write({
            'icms_cst_csosn': '00', 'pis_cst': '01', 'cofins_cst': '01',
        })

        nota.nfe_validar()

        self.assertEqual(nota.state, 'rascunho')
        self.assertIn("'00' fora da emissão v1", nota.pendencias)
        self.assertIn("'01' fora da emissão v1", nota.pendencias)

    # ── Payload: janela direta em _nfe_preparar_envio (mesmo dict do POST) ───
    def test_json_tem_todos_os_blocos_da_spec(self):
        nota = self._nota_validada()
        nota.write({'informacoes_adicionais': 'Carga conferida'})

        carga = nota._nfe_preparar_envio()

        for bloco in ('nota', 'origem', 'emitente', 'destinataria', 'ambiente',
                      'serie', 'operacao', 'itens', 'totais', 'transporte',
                      'pagamento', 'observacoes'):
            self.assertIn(bloco, carga, "bloco %s" % bloco)

        self.assertEqual(carga['origem']['transferencia'], nota.picking_id.name)
        self.assertEqual(carga['emitente']['cnpj'], nota.emitente_cnpj)
        self.assertEqual(carga['destinataria']['cnpj'], nota.destinataria_cnpj)
        self.assertEqual(carga['ambiente'], 'homologacao')
        self.assertEqual(carga['operacao']['natureza'], 'Transferência de mercadoria')
        self.assertEqual(carga['operacao']['tipo_operacao'], '1')
        self.assertEqual(carga['pagamento']['forma'], '2')
        self.assertEqual(carga['pagamento']['valor'], 0.0)
        self.assertEqual(carga['observacoes'], 'Carga conferida')

        item = carga['itens'][0]
        linha = nota.linha_ids
        self.assertEqual(item['produto_id'], linha.product_id.id)
        self.assertEqual(item['ncm'], linha.ncm)
        self.assertEqual(item['cfop'], '5152')
        self.assertEqual(item['quantidade'], linha.quantidade)
        self.assertEqual(item['custo_unitario'], linha.custo_unitario)
        self.assertEqual(item['total'], linha.total_linha)
        self.assertEqual(carga['totais']['total_produtos'], nota.total_produtos)

    def test_json_traz_identificacao_e_endereco_das_duas_empresas(self):
        nota = self._nota_validada()

        carga = nota._nfe_preparar_envio()
        emitente = carga['emitente']
        destinataria = carga['destinataria']

        # Emitente: identificação + endereço estruturado (conteúdo, não só chave).
        self.assertEqual(emitente['razao_social'], nota.emitente_razao_social)
        self.assertEqual(emitente['cnpj'], '26343314000180')
        self.assertEqual(emitente['ie'], '053917464')
        self.assertEqual(emitente['crt'], '1')
        self.assertEqual(emitente['endereco']['logradouro'], 'Av. 7 de Setembro')
        self.assertEqual(emitente['endereco']['numero'], '767')
        self.assertEqual(emitente['endereco']['bairro'], 'Centro')
        self.assertEqual(emitente['endereco']['municipio'], 'Itacoatiara')
        self.assertEqual(emitente['endereco']['ibge_municipio'], '1302702')
        self.assertEqual(emitente['endereco']['uf'], 'AM')
        self.assertEqual(emitente['endereco']['cep'], '69100000')
        self.assertEqual(emitente['endereco']['pais'], 'Brasil')
        self.assertEqual(emitente['endereco']['pais_codigo'], '1058')

        # Identidade do documento: modelo 55 explícito (spec 6.1).
        self.assertEqual(carga['nota']['modelo'], '55')

        # Destinatária: identificação + situação perante o ICMS.
        self.assertEqual(destinataria['razao_social'], nota.destinataria_razao_social)
        self.assertEqual(destinataria['cnpj'], '11222333000144')
        self.assertEqual(destinataria['ind_ie_dest'], '1')
        self.assertEqual(destinataria['ie'], '999888777')
        self.assertEqual(destinataria['endereco']['bairro'], 'Centro')
        self.assertEqual(destinataria['endereco']['ibge_municipio'], '1302702')
        self.assertEqual(destinataria['endereco']['uf'], 'AM')

    def test_json_codigo_produto_estavel_e_unidade_abreviada(self):
        nota = self._nota_validada()
        self.produto.default_code = 'REFERENCIA-NOVA'
        item = nota._nfe_preparar_envio()['itens'][0]
        self.assertEqual(item['codigo_produto'], str(self.produto.id))
        self.assertEqual(item['produto_id'], self.produto.id)
        self.assertEqual(item['unidade'], 'UND')

    def test_json_respeita_duzia_sem_converter_quantidade_ou_custo(self):
        nota = self._nota_validada(
            uom=self.env.ref('uom.product_uom_dozen'), quantidade=2)
        item = nota._nfe_preparar_envio()['itens'][0]
        self.assertEqual(item['unidade'], 'DZ')
        self.assertEqual(item['quantidade'], 2)
        self.assertEqual(item['custo_unitario'], 120)
        self.assertEqual(item['total'], 240)

    def test_unidade_personalizada_sem_mapeamento_bloqueia_validacao(self):
        unidade = self.env.ref('uom.product_uom_unit').copy({
            'name': 'Caixa especial', 'uom_type': 'bigger', 'factor_inv': 6,
        })
        nota = self._nfe_preparar_nota_valida(uom=unidade)
        nota.nfe_validar()
        self.assertEqual(nota.state, 'rascunho')
        self.assertIn('unidade fiscal', nota.pendencias)

    def test_sem_pagamento_da_transferencia_sai_com_codigo_90(self):
        nota = self._nfe_preparar_nota_valida()
        nota.picking_id.x_nfe_forma_pagamento = 'sem_pagamento'
        nota.nfe_atualizar_cadastro()
        nota.nfe_validar()
        self.assertEqual(nota.state, 'validada')
        self.assertEqual(nota._nfe_preparar_envio()['pagamento'], {
            'forma': '90', 'valor': 0.0,
        })

    def test_outros_nao_vira_sem_pagamento(self):
        nota = self._nota_validada()
        self.assertEqual(nota._nfe_preparar_envio()['pagamento']['forma'], '2')

    def test_unidade_nao_depende_do_nome_traduzido_ou_renomeado(self):
        kg = self.env.ref('uom.product_uom_kgm')
        self.produto.write({'uom_id': kg.id, 'uom_po_id': kg.id})
        nota = self._nota_validada(uom=kg)
        nota.linha_ids.uom_id.with_context(lang='en_US').name = 'Quilogramas renomeados'
        carga = nota._nfe_preparar_envio()
        self.assertEqual(carga['itens'][0]['unidade'], 'KG')

    def test_frete_selecionado_preservado_nas_atualizacoes_e_no_json(self):
        nota = self._nota_validada()
        for codigo in ('0', '1', '2', '3', '4', '9'):
            nota.modalidade_frete = codigo
            nota.nfe_atualizar_cadastro()
            nota.nfe_atualizar_da_transferencia()
            nota.nfe_validar()
            self.assertEqual(
                nota._nfe_preparar_envio()['transporte']['modalidade_frete'],
                codigo,
            )

    def test_totais_com_custo_fracionario(self):
        nota = self._nfe_preparar_nota_valida(quantidade=3)
        nota.linha_ids.sudo().write({'custo_unitario': 3.33})
        nota.nfe_validar()
        carga = nota._nfe_preparar_envio()
        self.assertEqual(carga['itens'][0]['total'], 9.99)
        self.assertEqual(
            carga['totais']['total_produtos'],
            sum(i['total'] for i in carga['itens']),
        )

    def test_json_nao_tem_dados_tecnicos_do_emissor(self):
        nota = self._nota_validada()

        texto = json.dumps(
            nota._nfe_preparar_envio(), ensure_ascii=False).lower()

        for proibido in ('senha', 'certificado', 'csc', 'csrt', 'token',
                         'chave_privada', 'pfx'):
            self.assertNotIn(proibido, texto, "JSON não pode conter %r" % proibido)

    def test_json_usa_o_snapshot_e_nao_rele_o_cadastro(self):
        nota = self._nota_validada()
        razao_social = nota.emitente_razao_social
        config = self.env['nfe.config'].search(
            [('company_id', '=', self.env.company.id)]
        )
        config.write({'razao_social': 'OUTRA RAZÃO', 'logradouro': 'Outra rua'})

        carga = nota._nfe_preparar_envio()

        self.assertEqual(carga['emitente']['razao_social'], razao_social)
        self.assertEqual(
            carga['emitente']['endereco']['logradouro'], 'Av. 7 de Setembro')

    def test_ambiente_e_serie_vem_da_remetente(self):
        nota = self._nota_validada()
        config_filial = self.env['nfe.config'].search(
            [('company_id', '=', self.filial.id)]
        )
        config_filial.write({'ambiente': 'producao', 'serie': 9})

        carga = nota._nfe_preparar_envio()

        self.assertEqual(carga['ambiente'], 'homologacao')
        self.assertEqual(carga['serie'], 5)

    def test_emitir_nao_altera_estoque_nem_financeiro(self):
        nota = self._nota_validada()
        picking = nota.picking_id
        quantidades = picking.move_ids.mapped('quantity')
        moves = self.env['stock.move'].search_count([])
        faturas = self.env['account.move'].search_count([])

        with patch('requests.post', return_value=self._resposta(
                200, {'status': 'sucesso', 'documento_id': 42})):
            nota.nfe_emitir()

        self.assertEqual(picking.move_ids.mapped('quantity'), quantidades)
        self.assertEqual(self.env['stock.move'].search_count([]), moves)
        self.assertEqual(self.env['account.move'].search_count([]), faturas)
        self.assertEqual(nota.state, 'enviada')

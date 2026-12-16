# -*- coding: utf-8 -*-
"""DANFE: botão **Imprimir NF-e** no form da nota enviada.

O primeiro clique faz ``GET /api/odoo/nfe/{documento_id}/danfe`` (mesma base
URL e token próprio do webhook NF-e), grava o PDF como ``ir.attachment`` da
nota e abre em nova aba; cliques repetidos reusam o anexo, sem novo HTTP.
JSON ``status: 'rejeitada'`` + ``motivo`` vira mensagem pro operador; toda
outra resposta sem PDF pede nova tentativa. Sem servidor rodando nesta
worktree: todo HTTP é mockado — e a matriz do contrato (função pura em
``models/nfe_danfe.py``) tem prova standalone em ``.agents/tests/``.
"""

from unittest.mock import MagicMock, patch

import requests

from odoo.exceptions import UserError
from odoo.tests import TransactionCase

from .nfe_helper import NfeTransferMixin

PDF_BYTES = b'%PDF-1.4 DANFE simulado do middleware'


class NfeDanfeComum(NfeTransferMixin, TransactionCase):
    """Cenário comum dos testes DANFE: config da integração + helpers."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._nfe_preparar_cenario()

    def setUp(self):
        super().setUp()
        # Config da integração (mesma base do webhook do PDV, token próprio).
        # TransactionCase reverte ao fim do teste.
        param = self.env['ir.config_parameter'].sudo()
        param.set_param(
            'meu_modulo_fiscal.middleware_url', 'https://middleware-teste.local')
        param.set_param('meu_modulo_fiscal.nfe_webhook_secret', '0000')


def nota_enviada(case, documento_id=42):
    """Recibo simulado: nota em 'enviada' com documento_id do middleware."""
    nota = case.env['nfe.documento']._nfe_obter_ou_criar(
        case._criar_transferencia())
    # sudo: state e documento_id são campos de ORIGEM (guarda do write) —
    # o recibo do middleware é quem os define; aqui simulamos o recibo.
    nota.sudo().write({
        'state': 'enviada',
        'nfe_middleware_documento_id': documento_id,
    })
    return nota


def resposta_pdf(conteudo=PDF_BYTES):
    resposta = MagicMock()
    resposta.status_code = 200
    resposta.headers = {'Content-Type': 'application/pdf'}
    resposta.content = conteudo
    resposta.json.side_effect = ValueError('corpo não é JSON')
    return resposta


def resposta_json(status_code, corpo):
    resposta = MagicMock()
    resposta.status_code = status_code
    resposta.headers = {'Content-Type': 'application/json'}
    resposta.content = str(corpo).encode()
    resposta.json.return_value = corpo
    return resposta


def anexos_danfe(case, nota):
    return case.env['ir.attachment'].sudo().search([
        ('res_model', '=', 'nfe.documento'),
        ('res_id', '=', nota.id),
    ])


class TestNfeDanfe(NfeDanfeComum):

    # ── Guarda: sem documento no middleware não há DANFE ─────────────────────
    def test_sem_documento_id_bloqueia_sem_http(self):
        nota = self.env['nfe.documento']._nfe_obter_ou_criar(
            self._criar_transferencia())
        self.assertFalse(nota.nfe_middleware_documento_id)

        with patch('requests.get') as get, self.assertRaises(UserError):
            nota.nfe_imprimir_danfe()

        self.assertFalse(get.called)

    # ── Caminho feliz: 200 pdf → anexo + abertura ────────────────────────────
    def test_primeiro_clique_baixa_anexa_e_abre(self):
        nota = nota_enviada(self)
        with patch('requests.get', return_value=resposta_pdf()) as get:
            acao = nota.nfe_imprimir_danfe()

        anexos = anexos_danfe(self, nota)
        self.assertEqual(len(anexos), 1)
        anexo = anexos
        self.assertEqual(anexo.name, "DANFE %s.pdf" % nota.name)
        self.assertEqual(anexo.mimetype, 'application/pdf')
        self.assertEqual(anexo.raw, PDF_BYTES)
        self.assertEqual(acao['type'], 'ir.actions.act_url')
        self.assertEqual(acao['target'], 'new')
        self.assertEqual(acao['url'], '/web/content/%s' % anexo.id)
        # MESMA base URL e token SEPARADO do webhook do PDV.
        argumentos = get.call_args
        self.assertEqual(
            argumentos.args[0],
            'https://middleware-teste.local/api/odoo/nfe/42/danfe',
        )
        self.assertEqual(argumentos.kwargs['headers'], {'X-Webhook-Token': '0000'})
        self.assertEqual(argumentos.kwargs['timeout'], 10.0)

    def test_pdf_com_charset_no_content_type_tambem_e_baixado(self):
        nota = nota_enviada(self)
        resposta = resposta_pdf()
        resposta.headers = {'Content-Type': 'application/pdf; charset=utf-8'}

        with patch('requests.get', return_value=resposta):
            nota.nfe_imprimir_danfe()

        self.assertEqual(len(anexos_danfe(self, nota)), 1)

    def test_200_pdf_com_corpo_vazio_nao_grava_anexo(self):
        nota = nota_enviada(self)

        with patch('requests.get', return_value=resposta_pdf(conteudo=b'')):
            with self.assertRaises(UserError):
                nota.nfe_imprimir_danfe()

        self.assertFalse(anexos_danfe(self, nota))

    # ── Reuso: cliques repetidos não mexem em rede nem criam anexo novo ──────
    def test_cliques_repetidos_reusam_o_mesmo_anexo(self):
        nota = nota_enviada(self)
        with patch('requests.get', return_value=resposta_pdf()):
            primeiro = nota.nfe_imprimir_danfe()

        with patch('requests.get') as get:
            repetido = nota.nfe_imprimir_danfe()

        self.assertFalse(get.called, "reuso NÃO consulta o middleware")
        self.assertEqual(
            repetido['url'], primeiro['url'], "mesmo anexo aberto de novo")
        self.assertEqual(len(anexos_danfe(self, nota)), 1)

    # ── Recusa: motivo do middleware pro operador ────────────────────────────
    def test_rejeitada_mostra_o_motivo_do_middleware(self):
        nota = nota_enviada(self)
        resposta = resposta_json(200, {
            'status': 'rejeitada',
            'motivo': 'Duplicidade de NF-e com mesma série e número.',
        })

        with patch('requests.get', return_value=resposta):
            with self.assertRaises(UserError) as erro:
                nota.nfe_imprimir_danfe()

        self.assertIn('Duplicidade de NF-e', str(erro.exception))
        self.assertFalse(anexos_danfe(self, nota), "recusa não grava anexo")

    def test_rejeitada_usa_o_erro_como_alias_do_motivo(self):
        nota = nota_enviada(self)
        resposta = resposta_json(200, {
            'status': 'rejeitada', 'erro': 'NFe não autorizada.',
        })

        with patch('requests.get', return_value=resposta):
            with self.assertRaises(UserError) as erro:
                nota.nfe_imprimir_danfe()

        self.assertIn('NFe não autorizada', str(erro.exception))

    def test_rejeitada_sem_motivo_mostra_mensagem_generica(self):
        nota = nota_enviada(self)

        with patch('requests.get', return_value=resposta_json(
                200, {'status': 'rejeitada'})):
            with self.assertRaises(UserError) as erro:
                nota.nfe_imprimir_danfe()

        self.assertIn('rejeitada', str(erro.exception))

    # ── Em preparação / indisponível: sempre mensagem de nova tentativa ──────
    def test_respostas_sem_pdf_pedem_nova_tentativa(self):
        nota = nota_enviada(self)
        casos = [
            (200, {'status': 'processando'}, "status do middleware"),
            (202, {}, "202 sem PDF"),
            (429, {}, "rate limit"),
            (500, {}, "falha interna"),
        ]
        for status_code, corpo, nome in casos:
            with patch('requests.get', return_value=resposta_json(
                    status_code, corpo)):
                with self.assertRaises(UserError) as erro:
                    nota.nfe_imprimir_danfe()
            self.assertIn('Imprimir NF-e', str(erro.exception), nome)
            self.assertFalse(anexos_danfe(self, nota), nome)

    def test_status_processando_aparece_na_mensagem(self):
        nota = nota_enviada(self)

        with patch('requests.get', return_value=resposta_json(
                200, {'status': 'processando'})):
            with self.assertRaises(UserError) as erro:
                nota.nfe_imprimir_danfe()

        self.assertIn("processando", str(erro.exception))

    def test_404_documento_ausente_e_triagem(self):
        nota = nota_enviada(self)

        with patch('requests.get', return_value=resposta_json(404, {})):
            with self.assertRaises(UserError) as erro:
                nota.nfe_imprimir_danfe()

        self.assertIn('não encontrado', str(erro.exception))
        self.assertIn('42', str(erro.exception))
        self.assertFalse(anexos_danfe(self, nota))

    def test_401_token_recusado_e_triagem(self):
        nota = nota_enviada(self)

        with patch('requests.get', return_value=resposta_json(401, {})):
            with self.assertRaises(UserError) as erro:
                nota.nfe_imprimir_danfe()

        self.assertIn('Token', str(erro.exception))
        self.assertFalse(anexos_danfe(self, nota))

    def test_timeout_nao_grava_anexo_e_permite_tentar_de_novo(self):
        nota = nota_enviada(self)

        with patch('requests.get', side_effect=requests.exceptions.Timeout()):
            with self.assertRaises(UserError):
                nota.nfe_imprimir_danfe()

        self.assertFalse(anexos_danfe(self, nota))

    # ── Config ausente: fail-closed, sem HTTP ────────────────────────────────
    def test_sem_url_nem_token_nao_fala_com_middleware(self):
        nota = nota_enviada(self)
        param = self.env['ir.config_parameter'].sudo()
        for chave in ('meu_modulo_fiscal.middleware_url',
                      'meu_modulo_fiscal.nfe_webhook_secret'):
            param.set_param(chave, False)

        with patch('requests.get') as get, self.assertRaises(UserError):
            nota.nfe_imprimir_danfe()

        self.assertFalse(get.called)


class TestNfeObservarDanfe(NfeDanfeComum):
    """Polling pós-Emitir (nfe_emitir_feedback.js): NUNCA levanta — o desfecho
    vem como dict e o JavaScript decide o feedback (toast/pop-up)."""

    def test_sem_recibo_devolve_ignorar_sem_http(self):
        nota = self.env['nfe.documento']._nfe_obter_ou_criar(
            self._criar_transferencia())
        self.assertEqual(nota.state, 'rascunho')

        with patch('requests.get') as get:
            self.assertEqual(
                nota.nfe_observar_danfe(),
                {'status': 'ignorar', 'motivo': False},
            )

        self.assertFalse(get.called)

    def test_pronto_baixa_pdf_e_anexa_na_primeira_consulta(self):
        nota = nota_enviada(self)
        with patch('requests.get', return_value=resposta_pdf()) as get:
            self.assertEqual(
                nota.nfe_observar_danfe(),
                {'status': 'pronto', 'motivo': False},
            )

        argumentos = get.call_args
        self.assertEqual(
            argumentos.args[0],
            'https://middleware-teste.local/api/odoo/nfe/42/danfe',
        )
        self.assertEqual(argumentos.kwargs['headers'], {'X-Webhook-Token': '0000'})
        anexos = anexos_danfe(self, nota)
        self.assertEqual(len(anexos), 1)
        self.assertEqual(anexos.raw, PDF_BYTES)

    def test_pronto_reusa_o_anexo_sem_novo_http(self):
        nota = nota_enviada(self)
        with patch('requests.get', return_value=resposta_pdf()):
            nota.nfe_observar_danfe()

        with patch('requests.get') as get:
            self.assertEqual(
                nota.nfe_observar_danfe(),
                {'status': 'pronto', 'motivo': False},
            )

        self.assertFalse(get.called)

    def test_rejeitada_devolve_o_motivo_sem_anexo(self):
        nota = nota_enviada(self)

        with patch('requests.get', return_value=resposta_json(200, {
            'status': 'rejeitada', 'motivo': 'Duplicidade de NF-e.',
        })):
            resultado = nota.nfe_observar_danfe()

        self.assertEqual(resultado['status'], 'rejeitada')
        self.assertEqual(resultado['motivo'], 'Duplicidade de NF-e.')
        self.assertFalse(anexos_danfe(self, nota))

    def test_rejeitada_sem_motivo_tem_mensagem_generica(self):
        nota = nota_enviada(self)

        with patch('requests.get', return_value=resposta_json(
                200, {'status': 'rejeitada'})):
            resultado = nota.nfe_observar_danfe()

        self.assertEqual(resultado['status'], 'rejeitada')
        self.assertTrue(resultado['motivo'])

    def test_processando_mantem_o_poll_ativo(self):
        nota = nota_enviada(self)

        with patch('requests.get', return_value=resposta_json(
                200, {'status': 'processando'})):
            self.assertEqual(
                nota.nfe_observar_danfe(),
                {'status': 'processando', 'motivo': False},
            )

        self.assertFalse(anexos_danfe(self, nota))

    def test_indisponivel_em_500_timeout_e_config_ausente(self):
        nota = nota_enviada(self)

        with patch('requests.get', return_value=resposta_json(500, {})):
            self.assertEqual(
                nota.nfe_observar_danfe(),
                {'status': 'indisponivel', 'motivo': False},
            )

        with patch('requests.get', side_effect=requests.exceptions.Timeout()):
            self.assertEqual(
                nota.nfe_observar_danfe(),
                {'status': 'indisponivel', 'motivo': False},
            )

        param = self.env['ir.config_parameter'].sudo()
        param.set_param('meu_modulo_fiscal.nfe_webhook_secret', False)
        with patch('requests.get') as get:
            self.assertEqual(
                nota.nfe_observar_danfe(),
                {'status': 'indisponivel', 'motivo': False},
            )
        self.assertFalse(get.called)

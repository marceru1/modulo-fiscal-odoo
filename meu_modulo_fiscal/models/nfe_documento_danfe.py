# -*- coding: utf-8 -*-
"""DANFE da NF-e modelo 55: consulta no middleware, anexo e reuso.

Componente próprio da fronteira "NF-e modelo 55" (spec §2): a lógica de
consulta e reaproveitamento do DANFE sai do documento principal e vira um
mixin abstrato, herdado por ``nfe.documento``.

Contrato preservado: os nomes dos métodos são os mesmos (botão Imprimir NF-e,
polling pós-Emitir e helpers privados), então as views, o JavaScript e os
testes continuam chamando o mesmo ponto. O HTTP e a classificação da resposta
vivem em ``nfe_middleware``; aqui ficam só os desfechos de negócio (mensagem
ao operador, anexo do PDF, ação de abrir).
"""

import logging

import requests

from odoo import _, models
from odoo.exceptions import UserError

from .nfe_middleware import NFE_DANFE_PATH, consultar_danfe

_logger = logging.getLogger(__name__)


class NfeDocumentoDanfeMixin(models.AbstractModel):
    """Mixin sem tabela: consulta, anexo e reuso do DANFE."""

    _name = 'nfe.documento.danfe.mixin'
    _description = 'Consulta e reuso do DANFE (NF-e modelo 55)'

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
        return consultar_danfe(url, token, self._nfe_webhook_timeout())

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

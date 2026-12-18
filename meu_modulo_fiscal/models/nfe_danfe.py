# -*- coding: utf-8 -*-
"""Contrato da rota GET do DANFE do middleware — função PURA, sem importar
o Odoo (arquivo stdlib-only: provável fora de um servidor).

``GET /api/odoo/nfe/{documento_id}/danfe`` usa a MESMA base URL e o MESMO
token próprio do webhook NF-e (``nfe_middleware.NFE_DANFE_PATH``). A rota
estava em implementação no middleware quando o botão Imprimir NF-e foi
feito (16/12/2026), então a matriz de classificação abaixo É o contrato que
as duas pontas implementam:

- 200 com corpo ``application/pdf`` → DANFE pronto (anexar e abrir);
  corpo vazio dentro desse tipo é PDF quebrado.
- JSON com ``status: 'rejeitada'`` → recusa fiscal: ``motivo`` (ou o alias
  ``erro``) volta pro operador, em QUALQUER status HTTP.
- 1xx/2xx sem PDF (JSON 'processando', HTML de proxy...) → emissão em fila:
  tentar de novo.
- 404 documento ausente, 401/403 token recusado, demais (429/5xx) →
  tentar de novo ou triagem.
"""

PDF = 'pdf'
PDF_VAZIO = 'pdf_vazio'
REJEITADA = 'rejeitada'
PREPARANDO = 'preparando'
NAO_ENCONTRADO = 'nao_encontrado'
TOKEN_RECUSADO = 'token_recusado'
INDISPONIVEL = 'indisponivel'


def classificar_resposta_danfe(status_code, content_type, corpo, tem_conteudo):
    """Classifica a resposta do GET do DANFE.

    ``content_type`` é o header Content-Type cru (pode vir com charset);
    ``corpo`` é o dicionário JSON ({} quando o corpo não é JSON);
    ``tem_conteudo`` diz se o corpo tem bytes (o PDF em si).
    """
    tipo = (content_type or '').lower()
    status = ((corpo or {}).get('status') or '').strip().lower()

    # PDF vence: se o middleware mandou application/pdf, é o DANFE — o
    # middleware não devolve rejeição com corpo PDF.
    if status_code == 200 and 'application/pdf' in tipo:
        return PDF if tem_conteudo else PDF_VAZIO

    # Recusa fiscal: o middleware sabe o resultado SEFAZ do documento.
    if status.startswith('rejeita'):
        return REJEITADA

    if status_code in (401, 403):
        return TOKEN_RECUSADO
    if status_code == 404:
        return NAO_ENCONTRADO
    if 100 <= status_code < 300:
        # 200/202 com JSON 'processando' ou corpo HTML: geração em fila.
        return PREPARANDO
    return INDISPONIVEL

# -*- coding: utf-8 -*-
"""Comunicação HTTP do fluxo NF-e (webhook de emissão e GET do DANFE).

Componente próprio do fluxo de modelo 55 (spec §2): prepara a URL de destino,
executa a chamada e INTERPRETA a resposta. A decisão de negócio — qual
mensagem o operador vê e se a nota muda de estado — fica no modelo
(``nfe.documento`` e o mixin ``nfe.documento.danfe.mixin``).

Sem ORM e sem estado: as funções recebem URL, token, timeout e o corpo já
montado. ``requests.exceptions.RequestException`` PROPAGA — o chamador decide
o que dizer ao operador. O token nunca é logado aqui.
"""

import requests

from .nfe_danfe import classificar_resposta_danfe

# Path do webhook NF-e do middleware (contrato nfe-webhook-api-contrato,
# 09/12/2026). A base URL é a MESMA do webhook do PDV (meu_modulo_fiscal.
# middleware_url); só trocam o path e o token.
NFE_WEBHOOK_PATH = '/api/odoo/nfe'

# Path do GET do DANFE (contrato nfe-danfe-impressao, 16/12/2026): mesma
# base URL e token próprio do webhook NF-e; o documento_id vem do recibo.
# A matriz de respostas é classificada em models/nfe_danfe.py (função pura,
# provável fora do Odoo).
NFE_DANFE_PATH = '/api/odoo/nfe/%s/danfe'


def corpo_json(resposta):
    """JSON do corpo, ou {} quando o corpo não é JSON (ex.: HTML do 429)."""
    try:
        return resposta.json() or {}
    except ValueError:
        return {}


def enviar_webhook(url, token, payload, timeout):
    """POST do payload no webhook NF-e.

    Devolve ``(status_code, corpo)`` — a interpretação do desfecho (recibo,
    recusa fiscal, recusa técnica, token, rate limit, 5xx) é do chamador.
    """
    resposta = requests.post(
        url,
        json=payload,
        headers={'X-Webhook-Token': token},
        timeout=timeout,
    )
    return resposta.status_code, corpo_json(resposta)


def consultar_danfe(url, token, timeout):
    """GET do DANFE + classificação do desfecho.

    Devolve ``{'classificacao', 'corpo', 'conteudo', 'status_code'}``:
    ``classificacao`` vem do helper puro ``classificar_resposta_danfe`` e
    ``conteudo`` é o PDF cru (bytes). Não grava nada nem levanta ``UserError``
    — quem decide o desfecho é o chamador.
    """
    resposta = requests.get(
        url,
        headers={'X-Webhook-Token': token},
        timeout=timeout,
    )
    corpo = corpo_json(resposta)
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

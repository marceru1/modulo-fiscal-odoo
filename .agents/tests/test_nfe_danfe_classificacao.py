"""
Prova standalone do contrato do GET do DANFE (sem Odoo, sem rede).

A lógica de classificação vive em ``meu_modulo_fiscal/models/nfe_danfe.py``
(arquivo stdlib-only, importável sem o Odoo). A rota ainda não existe no
middleware enquanto o botão Imprimir NF-e foi feito (16/12/2026), então a
matriz abaixo É o contrato que as duas pontas implementam.

Rodar: python3 .agents/tests/test_nfe_danfe_classificacao.py
"""
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, 'meu_modulo_fiscal', 'models'))

from nfe_danfe import classificar_resposta_danfe  # noqa: E402

PDF = 'application/pdf'
JSON = 'application/json'

CASOS = [
    # (nome, status, content_type, corpo, tem_conteudo, esperado)
    ('200 pdf pronto', 200, PDF, {}, True, 'pdf'),
    ('200 pdf vazio', 200, PDF, {}, False, 'pdf_vazio'),
    ('200 pdf com charset', 200, 'application/pdf; charset=utf-8', {}, True, 'pdf'),
    ('rejeitada com motivo', 200, JSON, {'status': 'rejeitada', 'motivo': 'x'}, False, 'rejeitada'),
    ('rejeitada em 500', 500, JSON, {'status': 'rejeitada', 'erro': 'y'}, False, 'rejeitada'),
    ('rejeitada maiuscula', 202, JSON, {'Status': None, 'status': ' Rejeitada '}, False, 'rejeitada'),
    ('rejeitada sem status', 200, JSON, {}, False, 'preparando'),
    ('processando 200', 200, JSON, {'status': 'processando'}, False, 'preparando'),
    ('202 sem corpo', 202, JSON, {}, False, 'preparando'),
    ('html de proxy 200', 200, 'text/html', {}, False, 'preparando'),
    ('404 documento ausente', 404, JSON, {'status': 'erro'}, False, 'nao_encontrado'),
    ('401 token', 401, JSON, {}, False, 'token_recusado'),
    ('403 token', 403, JSON, {}, False, 'token_recusado'),
    ('429 rate limit', 429, JSON, {}, False, 'indisponivel'),
    ('500 falha interna', 500, JSON, {}, False, 'indisponivel'),
]

falhas = []
for nome, status, tipo, corpo, tem_conteudo, esperado in CASOS:
    obtido = classificar_resposta_danfe(status, tipo, corpo, tem_conteudo)
    marca = 'PASS' if obtido == esperado else 'FAIL'
    print("%s  %-28s → %s" % (marca, nome, obtido))
    if obtido != esperado:
        falhas.append((nome, esperado, obtido))

# 'rejeitada' ganha de 404/401/429/500: se o JSON diz rejeitada, o motivo
# da SEFAZ importa mais que o código HTTP.
if classificar_resposta_danfe(404, JSON, {'status': 'rejeitada', 'motivo': 'z'}, False) != 'rejeitada':
    falhas.append(('rejeitada vence 404', 'rejeitada', '—'))

if falhas:
    for nome, esperado, obtido in falhas:
        print("DIVERGÊNCIA: %s esperado=%s obtido=%s" % (nome, esperado, obtido))
    raise SystemExit(1)
print("\nContrato do GET do DANFE OK (%d casos)." % len(CASOS))

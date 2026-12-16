# Code Report — DIFERENÇA zero para não-dinheiro no SALDO DETALHADO

**Data:** 15/12/2026 · **Etapa:** fiscal-coder · **Modelo:** DeepSeek V4.1 Flash
**Branch:** `feat/fechamento-diferenca-recebimento` (base `9bc210e`)
**Ticket:** fix rápido acordado como DEC-FIX-1 (grill do Hermes, dado real da sessão POS/00017)

## Sintoma

Com recebimento a prazo num método não-dinheiro (cartão/PIX), a linha do
método no `SALDO DETALHADO DO CAIXA` do relatório de fechamento imprimia
`DIFERENCA` negativa igual ao valor do recebimento.

Prova real (sessão POS/00017): `CARTAO DEBITO` com `pm.amount = 320`
(só vendas `pos.payment`) e `calculado = 360` (vendas 320 + recebimento 40)
→ o recibo mostrava `DIFERENCA = -40`.

## Causa raiz

`_getCountedValues()` alimentava o INFORMADO do relatório. Para não-dinheiro
usava `pm.amount`, que vem do `get_closing_control_data` do core e soma
**apenas** `pos.payment`. Os recebimentos a prazo são `account.payment`
(criados por `create_recebimento(s)` com `pos_session_id` e memo
`Recebimento PDV`) — entram no `calculado` do backend
(`_calc_saldo_detalhado`, `models/pos_order.py:1024`: vendas + recebimentos
por método) mas **não** no `pm.amount`. INFORMADO ≠ CALCULADO → diferença.

O comentário do próprio método já declarava a intenção correta
("INFORMADO = CALCULADO, DIFERENÇA = 0"); a implementação não a cumpria.

## Fix

`meu_modulo_fiscal/static/src/js/fechamento_button.js`

- `_getCountedValues(dados)` passa a receber os dados do fechamento e, para
  cada método não-dinheiro, usa o `calculado` da linha homônima em
  `dados.saldo_detalhado`. Fallback: `pm.amount ?? 0` quando o método não
  aparece no saldo detalhado (comportamento anterior preservado).
- Dinheiro **não muda**: continua lendo
  `state.payments[cashDetails.id].counted` (valor contado da gaveta).
- `_aplicarContagem(dados)` repassa `dados` para `_getCountedValues(dados)`.
- Aritmética de `DIFERENCA` (`informado − calculado`) intocada → para
  não-dinheiro vira 0.

Caminhos que chamam `_aplicarContagem` seguem funcionando sem mudança
adicional, porque o shape é o mesmo (`saldo_detalhado` com `nome/calculado`):

- `_imprimirFechamento(dados, offline, jaContado)` online
  (`get_fechamento_data`);
- `_confirmarFechamentoOffline` / reimpressão offline
  (`estado.dadosOffline.fechamento`, mesmo shape).

Reimpressão de pendência usa `jaContado=true` e continua sem re-aplicar a
contagem.

`meu_modulo_fiscal/tests/test_fechamento_counted_values.js`

- Extração do método passou a aceitar a assinatura `(dados)` (e a antiga, para
  que o RED falhasse no **valor**, não no regex). O wrapper chama
  `function(dados)`.
- Caso 7 (regressão real): `pm.amount=320`, `saldo_detalhado.calculado=360`
  → esperado `360`. Sem o fix o teste falhava com `320` (RED confirmado).
- Caso 8: método ausente do `saldo_detalhado` → fallback `pm.amount`.
- Caso 6 reescrito para cobrir o cenário sem recebimento
  (`calculado == pm.amount` → mesmo valor), preservando a cobertura original.
- Casos 1–5 mantidos (dinheiro via `state.counted`, inválido pulado,
  `pay_later` sem entry/amount).

## Testes rodados (resultado real)

RED (antes do fix):

```
$ node meu_modulo_fiscal/tests/test_fechamento_counted_values.js
✓ Casos 1–6
AssertionError: Com recebimento no método, INFORMADO deve ser o calculado (360), não pm.amount (320)
+ actual: 'CARTAO DEBITO': 320
- expected: 'CARTAO DEBITO': 360
EXIT=1
```

GREEN (depois do fix):

```
$ node meu_modulo_fiscal/tests/test_fechamento_counted_values.js
✓ Caso 1 … ✓ Caso 8
Todos os testes passaram ✓
EXIT=0
```

Família completa de fechamento (um arquivo por vez):

```
$ for f in meu_modulo_fiscal/tests/test_fechamento_*.js; do node "$f" || echo "FAIL $f"; done
test_fechamento_counted_values.js  → Todos os testes passaram ✓   (8 casos)
test_fechamento_lock.js            → Todos os testes passaram ✓
test_fechamento_offline_core.js    → Todos os testes passaram ✓
test_fechamento_offline_popup.js   → Todos os testes passaram ✓
test_fechamento_outbox.js          → Todos os testes passaram ✓
test_fechamento_pendente_ui.js     → Todos os testes passaram ✓
test_fechamento_redirect.js        → Todos os casos passaram.
test_fechamento_replay_integracao.js → Todos os testes passaram ✓
test_fechamento_replay.js          → Todos os testes passaram ✓
```

Nenhum `FAIL`. Suíte Python não foi rodada: não houve mudança Python e a
aritmética do backend (`_calc_saldo_detalhado`) ficou intocada — o
`test_fechamento_offline_parity.py` compara JS↔Python sobre o mesmo shape e
não depende deste método.

## Ponto de atenção (teste manual do Marcelo)

Imprimir o Fechamento de uma sessão com recebimento em CARTAO DEBITO/PIX e
conferir:

- `DIFERENCA` da linha do cartão/PIX = `0,00` (INFORMADO = CALCULADO);
- `DINHEIRO` segue com o valor contado da gaveta (não espelha o calculado);
- reimpressão da pendência (`jaContado=true`) mantém os valores sem acumular
  diferença.

## Estado

- [x] Fix implementado e testado
- [x] Commit local (sem push, sem PR — aguardando teste manual)
- [ ] Teste manual no PDV com recebimento (Marcelo)

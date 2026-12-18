# Code Report — Lane PDV-08 · conta a prazo no e2e

**Branch:** `marceru1/pdv-e2e-conta-prazo`
**Base:** `1f7533b` (`dev`, e2e infra + 13 testes já integrados)
**Commit da feature:** `37c752f` (o HEAD final inclui este relatório)
**Ticket:** `.agents/tickets/pdv-odoo18-sync-nfce-assincrona/06-e2e-conta-prazo.md`
**Data:** 2026-12-18

## Resumo

O gap "conta a prazo fora do e2e" foi fechado no fluxo real do PDV com dois
cenários (2 testes novos, 15 no total em 7 arquivos):

- **PDV-08a** — venda NÃO FISCAL com o parceiro `E2E Prazo` e pagamento
  `pay_later` dentro do limite. O backend é assertado antes do cupom: pedido
  `invoiced`, linha a prazo, fatura nativa postada/não paga, movimentação em
  `x.prazo.movimentacao` com `fatura_name`, e o saldo do contato crescendo pelo
  valor a prazo (limite disponível decrementado).
- **PDV-08b** — venda acima do limite (`E2E Prazo Excedido`, limite R$ 5,00 <
  produto R$ 10,00) e venda de parceiro com limite zero: o diálogo informativo
  "Entendi" aparece, a venda continua na PaymentScreen e nenhum pedido dos
  parceiros chega ao backend.

O provisionamento idempotente ganhou o meio `E2E A Prazo` (`pay_later`, sem
diário — é assim que o core deriva o tipo) e os três parceiros com
`credit_limit`. O preflight passou a exigir essas fixtures e a folga de limite
antes de qualquer venda.

## Arquivos alterados

| Arquivo | Mudança |
|---|---|
| `e2e/specs/pdv-08-conta-prazo.spec.js` | **novo** — PDV-08a/08b |
| `e2e/support/pos.js` | `selectPartner` (PartnerList do core) |
| `e2e/support/orders.js` | `waitForOrderByPartner`, `readOrderInvoice`, `readPrazoMovimentos`, `readPartnerCredit`; campos `partner_id`/`session_id`/`to_invoice`/`account_move` |
| `e2e/support/preflight.js` | meio `pay_later` no caixa + três parceiros com limite/saldo coerentes |
| `e2e/provisioning/provision_e2e.py` | meio a prazo, parceiros, `credit_limit`, idempotência real (compare-and-write) e bypass de `payment_method_ids` com sessão aberta |
| `e2e/config/environment.js` | `ODOO_E2E_PAYMENT_METHOD_PRAZO` (default `E2E A Prazo`) |
| `e2e/.env.example` | documenta o novo meio |
| `e2e/README.md` | provisão/preflight/matriz/pendências |
| `.agents/tickets/.../06-e2e-conta-prazo.md` | ticket da lane |

## Decisões técnicas

1. **`pay_later` não tem diário.** O campo `type` do `pos.payment.method` é
   computado de `journal_id`: cash → cash, bank → bank, vazio → pay_later
   (`addons/point_of_sale/models/pos_payment_method.py:103-110`). O brief falava
   em "journal crediário", mas não existe diário desse tipo no core; criar o
   meio com diário cash/bank mudaria o tipo e o fluxo a prazo do módulo nunca
   seria exercido. O provisionamento usa o mesmo shape do "Customer Account"
   nativo (`pos_config.py:998-1007`): sem journal e `split_transactions=True`.

2. **O limite é do CONTATO e é lido pelo seam público.** `credit_limit` e
   `credit` são restritos aos grupos de contabilidade; o caixa usa
   `res.partner.prazo_limite_credito` (sudo, devolve só os dois números —
   `meu_modulo_fiscal/models/res_partner.py:232-262`). O preflight usa o mesmo
   método; nenhum campo extra do contato é exposto.

3. **PDV-08a asserta o que cada método grava, citando o source.**
   - `_register_prazo_movimentacoes` (`pos_order.py:238-286`): uma mov por
     pagamento `pay_later` não zero, com `partner_id`, `valor=abs(amount)`,
     `tipo='compra'`, `pos_reference` e `session_id`.
   - `_set_prazo_fatura_name` (`pos_order.py:315-340`): preenche `fatura_name`
     só nas movs de compra ainda sem fatura, pelo par cupom + parceiro.
   - O core posta a fatura e marca o pedido `invoiced`
     (`addons/point_of_sale/models/pos_order.py:994-1010`); a linha `pay_later`
     não gera payment move (`addons/point_of_sale/models/pos_payment.py:71-80`),
     por isso a fatura fica `not_paid` e o `credit` do contato sobe.

4. **Ordem real dos patches (observada no run).** O popup fiscal
   `"Deseja confirmar a venda?"` (`confirm_popup.js`) pergunta ANTES da
   checagem de limite, embora `auto_invoice_pay_later.js` venha depois no
   manifesto. O PDV-08b responde "Não" (não fiscal) e só então espera o aviso
   "Entendi". O bloqueio aborta antes do `super.validateOrder` do core; a
   PaymentScreen permanece e não há sync.

5. **Fixture de bloqueio determinística.** Além do parceiro zerado, o
   provisionamento cria `E2E Prazo Excedido` com limite R$ 5,00 (abaixo do
   preço R$ 10,00). Assim o caso "excedido" não depende do saldo acumulado em
   execuções anteriores (que o provisionamento não apaga — é dívida real).

6. **Idempotência do provisionamento.** `apply_write` agora compara campo a
   campo e só escreve o que difere. Isso evita reescrever o meio de pagamento
   com uma sessão de PDV aberta (o core recusa
   `pos.payment.method.write` nessa condição — `pos_payment_method.py:136-145`)
   e permite rodar o script repetidamente. A lista de meios do caixa é
   reconciliada com o contexto `bypass_payment_method_ids_forbidden_change`
   (`pos_config.py:503-512`), existente justamente para ajuste programático.

7. **PDV-08c (corte em centavos) não entrou.** Reproduzir limite 23,00 com
   dívida 22,99 exigiria montar saldo exato no contato, e o provisionamento não
   apaga débito real de forma idempotente. A fronteira já está coberta pelo
   helper puro nos testes Node do módulo
   (`meu_modulo_fiscal/tests/test_auto_invoice_pay_later.js`); o caso e2e fica
   como pendência de runtime.

## Testes executados

### Estáticos

- `npm --prefix e2e run test:list` → **15 testes em 7 arquivos**.
- `node --check` em todo `e2e/**/*.js` → sem erros.
- `python3 -m py_compile e2e/provisioning/provision_e2e.py` → OK.
- `grep -r waitForTimeout e2e/` → nenhum resultado.

### Módulo

- `for f in meu_modulo_fiscal/tests/test_*.js; do node "$f"; done` →
  **24/24 verdes**.

### Provisionamento (DEV já em execução, sem subir Odoo/Postgres)

1. Primeira execução (APLICAR): criou o meio `E2E A Prazo` e os parceiros
   `E2E-PRAZO` / `E2E-PRAZO-ZERADO` / `E2E-PRAZO-EXCEDIDO`, e reconciliou o
   caixa com os dois meios.
2. Segunda execução (DRY-RUN de conferência): **"já está conforme"** em todos
   os registros — nenhuma escrita pendente, incluindo o caixa com sessão
   aberta.
3. Rodadas seguintes (APLICAR): nenhuma criação/duplicação; a única escrita foi
   `customer_rank` do `E2E-PRAZO` de volta para 1 (o Odoo incrementa o contador
   a cada venda; é reconciliação de campo gerenciado, não estrutura).

> A primeira tentativa falhou porque o script antigo reescrevia o meio de
> pagamento em toda execução e o core recusa `write` com sessão aberta. A
> correção foi o compare-and-write acima; depois disso as execuções passaram.

### E2E

- `PDV-08a` e `PDV-08b` sozinhos: **2/2 verdes**.
- Bateria completa (15 testes, 7 arquivos, 1 worker): **15/15 verdes** em
  **2,7 min** — 13 testes existentes + os 2 novos. Evidência do run final:
  - PDV-08a: pedido `630` (`E2E Playwright Caixa/0101`, `Pedido
    00268-125-0001`), `state=invoiced`, total/pago 10,00, fatura
    `NFe 00000004` postada/`not_paid`, movimentação `compra` 10,00 com
    `fatura_name=NFe 00000004`; `credit` do contato 30,00 → 40,00, limite
    100,00.
  - PDV-08b: watermark 630; os parceiros `E2E-PRAZO-EXCEDIDO` (limite 5,00) e
    `E2E-PRAZO-ZERADO` (limite 0) não ganharam nenhum pedido.

## Incidente de concorrência (ambiente compartilhado)

Durante a bateria completa, outro processo Playwright do checkout principal
(`~/Desktop/odoo-18.0/my_addons/e2e`, PID 21030) estava rodando a mesma suíte
contra o **mesmo banco e caixa**. Isso criou pedidos em paralelo e:

- fez o PDV-03 (acréscimo) falhar uma vez ao esperar o pedido no backend
  (venda concorrente/sequência compartilhada);
- expôs uma fragilidade do PDV-08b: comparar o watermark **global** de
  `pos.order` acusou um pedido criado por outro roteiro entre a captura e o
  fim. A asserção foi corrigida para filtrar os **parceiros do cenário**
  (`partner_id in [E2E-PRAZO-EXCEDIDO, E2E-PRAZO-ZERADO]`), que são dedicados e
  nunca recebem pedido se o bloqueio funciona — imune a vendas concorrentes.

A bateria final foi repetida sem concorrência (processo externo encerrado) e o
provisionamento foi reaplicado para garantir os dois meios no caixa.

## Evidência

- `e2e/.artifacts/preflight.json` — commit/branch, versões e ambiente
  sanitizado (inclui os limites/saldos dos parceiros a prazo).
- `e2e/.artifacts/e2e-evidence.{json,md}` — cenário, resultado, IDs de pedido,
  fatura, movimentação e variação de saldo; nenhum documento, senha, cookie ou
  URL de middleware é gravado (`sanitizeErrorText`, 1 linha/300 chars).
- IDs observados no run: pedido do PDV-08a, fatura correspondente e a
  movimentação de compra com `fatura_name` igual ao número da fatura.

## Pendências

- **PDV-08c / corte em centavos:** depende de controlar saldo exato (22,99) e
  limite (23,00) no ambiente; coberto no teste puro do módulo, não no e2e.
- **Acúmulo de saldo do `E2E Prazo`:** cada 08a bem-sucedido posta R$ 10,00 e o
  provisionamento não apaga a fatura. O preflight para com
  `PRAZO_LIMIT_EXHAUSTED` quando a folga do limite acabar; a saída é aumentar
  `ODOO_E2E_PRAZO_LIMIT` e reprovisionar.
- **Aceite manual no PDV** (conta a prazo com recebimento parcial/múltiplas
  faturas) continua fora destes dois cenários; é da matriz PDV-04.
- **Serializar execuções e2e na base compartilhada.** Rodar duas suítes
  Playwright ao mesmo tempo no mesmo caixa quebra sequência/referências e
  produz flakes nos cenários existentes (PDV-03 foi a vítima no incidente).

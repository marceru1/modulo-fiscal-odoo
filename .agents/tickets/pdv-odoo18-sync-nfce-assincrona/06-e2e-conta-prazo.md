# 06 — E2E conta a prazo: limite, fatura e movimentações

**What to build:** cenário PDV-08 da suíte Playwright de aceite, pelo fluxo real do PDV: (a) venda NÃO FISCAL com parceiro de teste e pagamento `pay_later` dentro do limite, provando no backend o pedido, a fatura nativa, a movimentação em `x.prazo.movimentacao` e a variação do saldo do contato (`prazo_limite_credito`); (b) venda que excede o limite e venda de parceiro com limite zero, provando que o modal "Entendi" aparece e a venda NÃO valida (continua na PaymentScreen, sem pedido no backend). Provisionamento idempotente ganha o meio "E2E A Prazo" (sem diário: `pos.payment.method.type` é `pay_later` quando `journal_id` é vazio — `addons/point_of_sale/models/pos_payment_method.py:103-110`) e os parceiros E2E-PRAZO / E2E-PRAZO-ZERADO / E2E-PRAZO-EXCEDIDO.

**Blocked by:** None — e2e infra da lane 01 já integrada em `dev` @ `1f7533b`

**Status:** review

- [x] Provisionamento: meio "E2E A Prazo" (pay_later, sem journal, `split_transactions`) somado ao caixa sem remover "E2E Dinheiro"; parceiros com `credit_limit` e refs estáveis; rodar 2× e conferir idempotência
- [x] Preflight: exige o meio `pay_later` no caixa, os três parceiros com limite coerente com o preço do produto e saldo dentro do limite do parceiro "E2E Prazo" (falha cedo e com mensagem acionável)
- [x] PDV-08a: venda a prazo dentro do limite → backend: `state=invoiced`, `amount_paid`, linha `pay_later`, `account_move` postada e não paga, `x.prazo.movimentacao` (`tipo=compra`, `valor`, `pos_reference`, `fatura_name`, `session_id`) e `credit` do contato +valor a prazo; cupom referencia o pedido
- [x] PDV-08b: limite excedido (limite R$ 5,00 < venda R$ 10,00) e limite zero → modal informativo com confirmação "Entendi", venda não valida, nenhum pedido novo no backend
- [x] Evidência sanitizada (sem documento/segredo), zero `waitForTimeout`, asserção de backend antes do cupom
- [x] README/relatório: matriz PDV-08, pendência de runtime do corte em centavos (08c) e do acúmulo de saldo entre execuções no parceiro de limite

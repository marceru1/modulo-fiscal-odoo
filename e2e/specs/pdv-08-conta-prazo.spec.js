'use strict';

/**
 * PDV-08 — conta a prazo: limite, fatura nativa e movimentações.
 *
 * Cobre o gap honesto apontado em 18/12 (conta a prazo fora do e2e):
 *
 * - PDV-08a: venda NÃO FISCAL com parceiro de teste e pagamento `pay_later`
 *   DENTRO do limite. O backend é assertado ANTES do cupom: pedido invoiced,
 *   linha a prazo, fatura nativa postada e não paga, movimentação em
 *   `x.prazo.movimentacao` (pos_order.py:238-286) com o número da fatura
 *   preenchido (pos_order.py:315-340) e o saldo do contato
 *   (`prazo_limite_credito`, res_partner.py:232-262) crescendo pelo valor a
 *   prazo. A venda é não fiscal de propósito: o fluxo a prazo não depende do
 *   middleware e a suíte precisa rodar com ele parado.
 *
 * - PDV-08b: venda que EXCEDE o limite (fixture com limite abaixo do preço do
 *   produto) e venda de parceiro com limite ZERO. O patch
 *   auto_invoice_pay_later.js:48-58,122-132 aborta a validação e mostra um
 *   diálogo informativo ("Entendi"); a venda continua na PaymentScreen e
 *   nenhum pedido chega ao backend. No bundle real a decisão fiscal
 *   (confirm_popup.js) pergunta ANTES da checagem de limite — o teste responde
 *   "Não" (não fiscal) e só então espera o bloqueio.
 *
 * O corte em centavos (limite 23,00/dívida 22,99) fica como pendência de
 * runtime: exige controlar o saldo exato do contato no ambiente, o que o
 * provisionamento não faz (não apaga débito real). O helper puro
 * `_checkLimitePrazo` já cobre a fronteira nos testes Node do módulo
 * (meu_modulo_fiscal/tests/test_auto_invoice_pay_later.js).
 */

const { expect, test } = require('../support/fixtures');
const {
    addProduct,
    confirmNonFiscalSale,
    extractOrderReference,
    goToPayment,
    gotoPos,
    selectPartner,
    selectPaymentMethod,
    validatePayment,
    waitForReceipt,
} = require('../support/pos');
const {
    maxOrderId,
    readOrderInvoice,
    readOrderPayments,
    readPartnerCredit,
    readPrazoMovimentos,
    waitForOrderByPartner,
} = require('../support/orders');

test.describe.configure({ mode: 'serial' });

/**
 * Aguarda o diálogo informativo do bloqueio de limite e confirma "Entendi".
 *
 * O `ask` do módulo (auto_invoice_pay_later.js:122-132) usa o
 * ConfirmationDialog do web: título no `.modal-title`, mensagem no
 * `.modal-body` e o botão de confirmação (confirmLabel "Entendi") com
 * `btn-primary` no footer. A venda NÃO pode seguir: a PaymentScreen continua
 * na tela e nenhuma decisão fiscal/recibo aparece.
 *
 * @param {import('@playwright/test').Page} page
 * @param {RegExp} title
 * @param {RegExp} body
 */
async function expectLimitBlock(page, title, body) {
    const dialog = page.locator('.modal').filter({ hasText: title }).first();
    await dialog.waitFor({ state: 'visible', timeout: 30_000 });
    await expect(dialog.locator('.modal-title')).toContainText(title);
    await expect(dialog.locator('.modal-body')).toContainText(body);

    const confirm = dialog.locator('.modal-footer .btn-primary').first();
    await expect(confirm).toHaveText(/Entendi/i);
    await confirm.click();
    await dialog.waitFor({ state: 'hidden', timeout: 15_000 });

    await expect(page.locator('.payment-screen')).toBeVisible();
    await expect(page.locator('.receipt-screen')).toHaveCount(0);
}

test('PDV-08a venda a prazo dentro do limite grava pedido, fatura e movimentação', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    const partner = inspection.partners.prazo;
    const scope = { companyId: inspection.company.id, configId: inspection.config.id };
    const expectedAmount = Number(inspection.product.listPrice);

    const creditBefore = await readPartnerCredit(backend, partner.id);
    expect(
        creditBefore.credit + expectedAmount <= creditBefore.creditLimit + 0.005,
        'preflight deveria garantir folga de limite para a venda de teste'
    ).toBe(true);
    const watermark = await maxOrderId(backend, scope);

    await gotoPos(page, env, inspection.config.id);
    await addProduct(page, inspection.product.name);
    await goToPayment(page);
    await selectPartner(page, partner.name);
    await selectPaymentMethod(page, env.prazoPaymentMethodName);
    await validatePayment(page);
    // O patch do limite roda antes do popup fiscal (ordem do bundle: o
    // auto_invoice_pay_later é carregado depois de confirm_popup). Com o
    // limite OK, a decisão fiscal é a próxima pergunta; "Não" mantém a venda
    // não fiscal e o faturamento comercial (to_invoice) segue.
    await confirmNonFiscalSale(page);

    // Backend ANTES do cupom: a venda a prazo tem identidade no parceiro +
    // watermark, não no recibo.
    const order = await waitForOrderByPartner(backend, {
        ...scope,
        partnerId: partner.id,
        minId: watermark,
    });

    expect(order.partner_id[0]).toBe(partner.id);
    expect(order.x_confirmacao_venda).toBe(false);
    expect(order.to_invoice, 'a venda a prazo deve pedir fatura (to_invoice)').toBe(true);
    expect(order.state).toBe('invoiced');
    expect(order.amount_total).toBeCloseTo(expectedAmount, 2);
    expect(order.amount_paid).toBeCloseTo(expectedAmount, 2);
    expect(order.amount_return).toBeCloseTo(0, 2);
    expect(order.account_move, 'pedido a prazo deve ter fatura nativa').toBeTruthy();

    const payments = await readOrderPayments(backend, order.id);
    expect(payments).toHaveLength(1);
    expect(Number(payments[0].amount)).toBeCloseTo(expectedAmount, 2);
    expect(payments[0].payment_method_id[1]).toBe(env.prazoPaymentMethodName);

    // Fatura nativa postada pelo core (pos_order.py:1006-1010) e não paga: a
    // linha pay_later não gera payment move (pos_payment.py:79), por isso o
    // receivable do contato permanece em aberto.
    const invoice = await readOrderInvoice(backend, order);
    expect(invoice).toBeTruthy();
    expect(invoice.name).not.toBe('/');
    expect(invoice.state).toBe('posted');
    expect(invoice.payment_state).toBe('not_paid');
    expect(invoice.amount_total).toBeCloseTo(expectedAmount, 2);
    expect(invoice.partner_id[0]).toBe(partner.id);

    // Movimentação a prazo: _register_prazo_movimentacoes grava
    // partner_id/data/valor=abs(amount)/tipo='compra'/pos_reference/session_id
    // (pos_order.py:275-286) e _set_prazo_fatura_name preenche fatura_name
    // (pos_order.py:332-339).
    const movimentos = await readPrazoMovimentos(backend, {
        posReference: order.pos_reference,
        partnerId: partner.id,
    });
    expect(movimentos).toHaveLength(1);
    const movimento = movimentos[0];
    expect(movimento.tipo).toBe('compra');
    expect(Number(movimento.valor)).toBeCloseTo(expectedAmount, 2);
    expect(movimento.pos_reference).toBe(order.pos_reference);
    expect(movimento.fatura_name).toBe(invoice.name);
    expect(movimento.session_id[0]).toBe(order.session_id[0]);

    // Saldo do contato: a conta vive no CONTATO (DEC-E) e o limite não muda.
    // O valor a prazo consome o limite disponível exatamente uma vez.
    const creditAfter = await readPartnerCredit(backend, partner.id);
    expect(creditAfter.creditLimit).toBeCloseTo(creditBefore.creditLimit, 2);
    expect(creditAfter.credit).toBeCloseTo(creditBefore.credit + expectedAmount, 2);
    expect(creditAfter.creditLimit - creditAfter.credit).toBeCloseTo(
        creditBefore.creditLimit - creditBefore.credit - expectedAmount,
        2
    );

    const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
    expect(extractOrderReference(receiptText)).toBe(order.pos_reference);
    expect(
        receiptText.includes(inspection.product.name),
        'cupom deve conter o produto vendido'
    ).toBe(true);

    test.info().annotations.push({
        type: 'order',
        description: JSON.stringify({
            scenario: 'PDV-08a',
            orderId: order.id,
            orderName: order.name,
            posReference: order.pos_reference,
            state: order.state,
            amountTotal: order.amount_total,
            amountPaid: order.amount_paid,
            toInvoice: Boolean(order.to_invoice),
            fiscalDecision: Boolean(order.x_confirmacao_venda),
            invoiceName: invoice.name,
            invoiceState: invoice.state,
            invoicePaymentState: invoice.payment_state,
            movimento: {
                tipo: movimento.tipo,
                valor: movimento.valor,
                faturaName: movimento.fatura_name,
            },
            partnerRef: partner.ref,
            partnerName: partner.name,
            creditBefore: creditBefore.credit,
            creditAfter: creditAfter.credit,
            creditLimit: creditAfter.creditLimit,
            company: inspection.company.name,
            posConfig: inspection.config.name,
        }),
    });
});

test('PDV-08b venda acima do limite e cliente sem limite são bloqueados', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    const excedido = inspection.partners.prazoExcedido;
    const zerado = inspection.partners.prazoZerado;
    const watermark = await maxOrderId(backend, {
        companyId: inspection.company.id,
        configId: inspection.config.id,
    });

    await gotoPos(page, env, inspection.config.id);
    await addProduct(page, inspection.product.name);
    await goToPayment(page);

    await test.step('limite excedido: aviso "Entendi" e a venda não valida', async () => {
        await selectPartner(page, excedido.name);
        await selectPaymentMethod(page, env.prazoPaymentMethodName);
        await validatePayment(page);
        // O popup fiscal do módulo (confirm_popup.js) é a camada externa do
        // validateOrder no bundle real: a decisão "Não" (não fiscal) acontece
        // antes da checagem de limite, que então abre o aviso e aborta.
        await confirmNonFiscalSale(page);
        await expectLimitBlock(page, /Limite a Prazo Excedido/i, /excede o limite/i);
    });

    await test.step('limite zero: a mesma barreira sem consumir a venda', async () => {
        // Troca só o cliente: a linha pay_later de 10,00 continua na tela e o
        // patch recalcula o consumo com o limite do novo contato (0 → bloqueio).
        await selectPartner(page, zerado.name);
        await validatePayment(page);
        await confirmNonFiscalSale(page);
        await expectLimitBlock(page, /Cliente Sem Limite a Prazo/i, /não tem limite a prazo/i);
    });

    // A validação abortou antes do core (sem sync): NENHUM pedido dos dois
    // parceiros bloqueados pode existir. O filtro por parceiro (fixtures
    // dedicadas ao cenário) é imune a vendas concorrentes de outros roteiros
    // na mesma base, ao contrário de comparar o watermark global de pos.order.
    const leaked = await backend.searchRead(
        'pos.order',
        [
            ['partner_id', 'in', [excedido.id, zerado.id]],
            ['id', '>', watermark],
        ],
        ['id', 'partner_id', 'state'],
        { limit: 5 }
    );
    expect(leaked, 'venda bloqueada não pode gerar pedido no backend').toHaveLength(0);

    test.info().annotations.push({
        type: 'order',
        description: JSON.stringify({
            scenario: 'PDV-08b',
            blocked: true,
            partners: [
                {
                    ref: excedido.ref,
                    name: excedido.name,
                    credit: excedido.credit,
                    creditLimit: excedido.creditLimit,
                    expectedBlock: 'excedido',
                },
                {
                    ref: zerado.ref,
                    name: zerado.name,
                    credit: zerado.credit,
                    creditLimit: zerado.creditLimit,
                    expectedBlock: 'sem_limite',
                },
            ],
            productPrice: inspection.product.listPrice,
            watermark,
            company: inspection.company.name,
            posConfig: inspection.config.name,
        }),
    });
});

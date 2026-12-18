'use strict';

/**
 * PDV-03 (baseline) — subset de valores: acréscimo com centavos, desconto fixo
 * pequeno com troco e ajuste zero explícito.
 *
 * Regra de evidência (spec PDV-03): Total, troco e saldo são conferidos de
 * forma INDEPENDENTE entre PDV, backend e cupom — valor a valor, não só um
 * agregado. As vendas são NÃO FISCAIS de propósito: o comportamento de valores
 * não depende do retorno do middleware, e a suíte precisa rodar com ele parado.
 *
 * Cobertura não incluída aqui (fica para lane 03/04): item de preço zero (não
 * há produto zero no provisionamento), desconto global do pos_discount e
 * reembolso elegível.
 */

const { expect, test } = require('../support/fixtures');
const {
    addProduct,
    applyAdjustment,
    confirmNonFiscalSale,
    extractOrderReference,
    goToPayment,
    gotoPos,
    parseCurrencyText,
    readPaymentStatus,
    readReceiptTotals,
    selectPaymentMethod,
    setSelectedPaymentAmount,
    validatePayment,
    waitForReceipt,
} = require('../support/pos');
const {
    readOrderPayments,
    waitForOrder,
} = require('../support/orders');

test.describe.configure({ mode: 'serial' });

function annotateOrder(order, inspection, payments, extra = {}) {
    test.info().annotations.push({
        type: 'order',
        description: JSON.stringify({
            scenario: 'PDV-03',
            orderId: order.id,
            orderName: order.name,
            posReference: order.pos_reference,
            state: order.state,
            amountTotal: order.amount_total,
            amountPaid: order.amount_paid,
            amountReturn: order.amount_return,
            surcharge: order.x_amount_other_value,
            discount: order.x_discount_value,
            fiscalDecision: Boolean(order.x_confirmacao_venda),
            payments: payments.map((payment) => ({
                amount: payment.amount,
                method: payment.payment_method_id ? payment.payment_method_id[1] : null,
            })),
            company: inspection.company.name,
            posConfig: inspection.config.name,
            ...extra,
        }),
    });
}

/**
 * @param {import('@playwright/test').Page} page
 * @param {object} env
 * @param {object} inspection
 */
async function openPaymentScreen(page, env, inspection) {
    await gotoPos(page, env, inspection.config.id);
    await addProduct(page, inspection.product.name);
    await goToPayment(page);
}

/**
 * @param {object} backend
 * @param {string} posReference
 * @param {object} inspection
 */
async function readBackendSale(backend, posReference, inspection) {
    const order = await waitForOrder(backend, posReference, {
        timeoutMs: 60_000,
        companyId: inspection.company.id,
        configId: inspection.config.id,
    });
    const payments = await readOrderPayments(backend, order.id);
    return { order, payments };
}

test('PDV-03 acréscimo de centavos: total confere no PDV, backend e cupom', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    await openPaymentScreen(page, env, inspection);

    await test.step('acréscimo R$ 0,07 entra uma vez e aparece no PDV', async () => {
        const before = await readPaymentStatus(page);
        expect(parseCurrencyText(before.totalText)).toBeCloseTo(10.0, 2);
        await applyAdjustment(page, 'Acréscimo', '0.07');
        const after = await readPaymentStatus(page);
        expect(parseCurrencyText(after.totalText)).toBeCloseTo(10.07, 2);
    });

    await test.step('saldo do PDV e cobrança exata', async () => {
        await selectPaymentMethod(page, env.paymentMethodName);
        const status = await readPaymentStatus(page);
        // selectPaymentMethod cria a linha de pagamento já pelo valor devido
        // (10,07), então o saldo "Restantes" é 0,00: é a prova de cobrança
        // exata. O valor cobrado segue assertado no total do topo (10,07), na
        // linha do backend e no cupom.
        expect(parseCurrencyText(status.remainingText)).toBeCloseTo(0, 2);
        await validatePayment(page);
        await confirmNonFiscalSale(page);
    });

    const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
    const posReference = extractOrderReference(receiptText);
    const totals = readReceiptTotals(receiptText);
    expect(totals.total).toBeCloseTo(10.0, 2);
    expect(totals.surcharge).toBeCloseTo(0.07, 2);
    expect(totals.amountToPay).toBeCloseTo(10.07, 2);
    expect(totals.discount).toBeNull();
    expect(totals.change).toBeNull();

    const { order, payments } = await readBackendSale(backend, posReference, inspection);
    expect(order.x_confirmacao_venda).toBe(false);
    expect(order.x_amount_other_value).toBeCloseTo(0.07, 2);
    expect(order.x_discount_value).toBeCloseTo(0, 2);
    expect(order.amount_total).toBeCloseTo(10.07, 2);
    expect(order.amount_paid).toBeCloseTo(10.07, 2);
    expect(order.amount_return).toBeCloseTo(0, 2);
    expect(payments.length).toBe(1);
    expect(payments[0].amount).toBeCloseTo(10.07, 2);
    annotateOrder(order, inspection, payments);
});

test('PDV-03 desconto fixo pequeno e troco conferem no PDV, backend e cupom', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    await openPaymentScreen(page, env, inspection);

    await test.step('desconto R$ 0,35 reduz o total exibido', async () => {
        await applyAdjustment(page, 'Desconto', '0.35');
        const status = await readPaymentStatus(page);
        expect(parseCurrencyText(status.totalText)).toBeCloseTo(9.65, 2);
    });

    await test.step('pagamento de R$ 20,00 gera troco de R$ 10,35', async () => {
        await selectPaymentMethod(page, env.paymentMethodName);
        await setSelectedPaymentAmount(page, '20.00');
        // O painel de troco é o bloco `payment-status-change` do core
        // (payment_status.xml): label "Change", traduzido para "Troco" no
        // pt_BR.po, com o valor ao lado. Ele só existe quando a linha paga
        // passa do total.
        const changePanel = page.locator('.payment-screen .payment-status-change').first();
        await changePanel.waitFor({ state: 'visible', timeout: 15_000 });
        await expect(changePanel).toContainText(/Troco|Change/i);
        const status = await readPaymentStatus(page);
        expect(parseCurrencyText(status.changeText)).toBeCloseTo(10.35, 2);
        await validatePayment(page);
        await confirmNonFiscalSale(page);
    });

    const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
    const posReference = extractOrderReference(receiptText);
    const totals = readReceiptTotals(receiptText);
    expect(totals.total).toBeCloseTo(10.0, 2);
    expect(totals.discount).toBeCloseTo(0.35, 2);
    expect(totals.amountToPay).toBeCloseTo(9.65, 2);
    expect(totals.change).toBeCloseTo(10.35, 2);
    expect(totals.surcharge).toBeNull();

    const { order, payments } = await readBackendSale(backend, posReference, inspection);
    expect(order.x_confirmacao_venda).toBe(false);
    expect(order.x_discount_value).toBeCloseTo(0.35, 2);
    expect(order.amount_total).toBeCloseTo(9.65, 2);
    // REPRESENTAÇÃO DO BASELINE (pré-migração): o core grava o troco como uma
    // linha de pagamento NEGATIVA. A venda do run 6 gravou +20,00 e -10,35 em
    // "E2E Dinheiro", com amount_paid líquido de 9,65 e amount_return de
    // 10,35 — a soma das linhas é o valor devido (20,00 - 10,35 = 9,65). A
    // migração para o core (lane 03) pode mudar a FORMA; o que precisa ser
    // preservado é a concordância total/troco/saldo que a spec do PDV-03
    // exige (por isso o assert da soma também).
    expect(order.amount_paid).toBeCloseTo(9.65, 2);
    expect(order.amount_return).toBeCloseTo(10.35, 2);
    expect(payments).toHaveLength(2);
    const linesByAmount = payments
        .map((payment) => ({
            amount: Number(payment.amount),
            method: payment.payment_method_id ? payment.payment_method_id[1] : null,
        }))
        .sort((a, b) => a.amount - b.amount);
    expect(linesByAmount[0].amount).toBeCloseTo(-10.35, 2);
    expect(linesByAmount[1].amount).toBeCloseTo(20.0, 2);
    for (const line of linesByAmount) {
        expect(line.method).toBe(env.paymentMethodName);
    }
    expect(linesByAmount[0].amount + linesByAmount[1].amount).toBeCloseTo(
        order.amount_total,
        2
    );
    annotateOrder(order, inspection, payments);
});

test('PDV-03 ajuste zero explícito não altera o total e persiste zero', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    await openPaymentScreen(page, env, inspection);

    await test.step('acréscimo R$ 0,00 é aceito e mantém o total', async () => {
        await applyAdjustment(page, 'Acréscimo', '0');
        const status = await readPaymentStatus(page);
        expect(parseCurrencyText(status.totalText)).toBeCloseTo(10.0, 2);
    });

    await test.step('cobrança exata sem ajuste efetivo', async () => {
        await selectPaymentMethod(page, env.paymentMethodName);
        const status = await readPaymentStatus(page);
        // Mesma semântica do primeiro teste: a linha cobre o total de 10,00 e
        // o saldo "Restantes" fica 0,00.
        expect(parseCurrencyText(status.remainingText)).toBeCloseTo(0, 2);
        await validatePayment(page);
        await confirmNonFiscalSale(page);
    });

    const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
    const posReference = extractOrderReference(receiptText);
    const totals = readReceiptTotals(receiptText);
    expect(totals.total).toBeCloseTo(10.0, 2);
    expect(totals.amountToPay).toBeCloseTo(10.0, 2);
    expect(totals.surcharge).toBeNull();

    const { order, payments } = await readBackendSale(backend, posReference, inspection);
    expect(order.x_amount_other_value).toBeCloseTo(0, 2);
    expect(order.x_discount_value).toBeCloseTo(0, 2);
    expect(order.amount_total).toBeCloseTo(10.0, 2);
    expect(order.amount_paid).toBeCloseTo(10.0, 2);
    expect(order.amount_return).toBeCloseTo(0, 2);
    expect(payments.length).toBe(1);
    expect(payments[0].amount).toBeCloseTo(10.0, 2);
    annotateOrder(order, inspection, payments);
});

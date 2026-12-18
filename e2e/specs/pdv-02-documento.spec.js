'use strict';

/**
 * PDV-02 (baseline) — documento do consumidor e decisão fiscal.
 *
 * Cobre, no comportamento ATUAL:
 * - troca CPF → CNPJ na MESMA sessão de caixa, com o campo anterior limpo no
 *   pedido do backend (x_cpf_nota/x_cnpj_nota são exclusivos);
 * - zeros à esquerda preservados no caminho popup → sync → ORM (documentos
 *   sintéticos próprios, sem depender dos clientes provisionados);
 * - venda fiscal com documento limpo (consumidor não identificado);
 * - venda NÃO FISCAL (x_confirmacao_venda=false), sem espera de retorno do
 *   middleware.
 *
 * O pedido é conferido no backend ANTES de esperar o cupom nos cenários
 * fiscais: se o middleware estiver parado e a tela de recibo bloquear, a
 * evidência da venda + pedido pago + documento já foi registrada/assertada.
 */

const { expect, test } = require('../support/fixtures');
const { maskDocument } = require('../config/environment');
const {
    addProduct,
    confirmConsumerDocumentEmpty,
    confirmFiscalSale,
    confirmNonFiscalSale,
    enterConsumerDocument,
    extractOrderReference,
    goToPayment,
    gotoPos,
    payAndValidate,
    startNewOrder,
    waitForReceipt,
} = require('../support/pos');
const {
    assertOrderMatchesSale,
    maxOrderId,
    waitForExpectedFiscalStatus,
    waitForOrder,
    waitForOrderByDocument,
} = require('../support/orders');

test.describe.configure({ mode: 'serial' });

function digits(value) {
    return String(value || '').replace(/\D/g, '');
}

/**
 * @param {object} order
 * @param {object} inspection
 * @param {{documentType: string, document: string}} sale
 */
function annotateOrder(order, inspection, sale) {
    test.info().annotations.push({
        type: 'order',
        description: JSON.stringify({
            scenario: 'PDV-02',
            documentType: sale.documentType,
            document: maskDocument(sale.document),
            orderId: order.id,
            orderName: order.name,
            posReference: order.pos_reference,
            state: order.state,
            amountTotal: order.amount_total,
            fiscalDecision: Boolean(order.x_confirmacao_venda),
            fiscalStatus: order.x_fiscal_status || null,
            company: inspection.company.name,
            posConfig: inspection.config.name,
        }),
    });
}

/**
 * Executa uma venda fiscal até o popup de documento (não espera o cupom).
 * @param {import('@playwright/test').Page} page
 * @param {object} env
 * @param {object} inspection
 * @param {string|null} document null = documento limpo
 */
async function startFiscalSale(page, env, inspection, document) {
    await addProduct(page, inspection.product.name);
    await goToPayment(page);
    await payAndValidate(page, env.paymentMethodName);
    await confirmFiscalSale(page);
    if (document) {
        await enterConsumerDocument(page, document);
    } else {
        await confirmConsumerDocumentEmpty(page);
    }
}

test('PDV-02 troca CPF por CNPJ na mesma sessão e preserva zeros à esquerda', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    const scope = { companyId: inspection.company.id, configId: inspection.config.id };

    await test.step('venda 1: CPF iniciado por zero grava o campo do CPF', async () => {
        const watermark = await maxOrderId(backend, scope);
        await gotoPos(page, env, inspection.config.id);
        await startFiscalSale(page, env, inspection, env.cpfLeadingZero);

        const order = await waitForOrderByDocument(backend, {
            ...scope,
            documentField: 'x_cpf_nota',
            document: env.cpfLeadingZero,
            fiscal: true,
            minId: watermark,
        });
        annotateOrder(order, inspection, { documentType: 'cpf', document: env.cpfLeadingZero });
        assertOrderMatchesSale(order, {
            documentType: 'cpf',
            document: env.cpfLeadingZero,
            expectedProductTotal: inspection.product.listPrice,
        });
        expect(digits(order.x_cpf_nota)).toBe(env.cpfLeadingZero);

        const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
        expect(extractOrderReference(receiptText)).toBe(order.pos_reference);
        expect(receiptText.includes(env.cpfLeadingZero), 'cupom deve manter o zero à esquerda').toBe(
            true
        );
        if (env.expectFiscalStatus) {
            await waitForExpectedFiscalStatus(
                backend,
                order.pos_reference,
                env.expectFiscalStatus
            );
        }
        await startNewOrder(page);
    });

    await test.step('venda 2: CNPJ na mesma sessão limpa o CPF anterior', async () => {
        const watermark = await maxOrderId(backend, scope);
        await addProduct(page, inspection.product.name);
        await goToPayment(page);
        await payAndValidate(page, env.paymentMethodName);
        await confirmFiscalSale(page);
        await enterConsumerDocument(page, env.cnpjLeadingZero);

        const order = await waitForOrderByDocument(backend, {
            ...scope,
            documentField: 'x_cnpj_nota',
            document: env.cnpjLeadingZero,
            fiscal: true,
            minId: watermark,
        });
        annotateOrder(order, inspection, { documentType: 'cnpj', document: env.cnpjLeadingZero });
        assertOrderMatchesSale(order, {
            documentType: 'cnpj',
            document: env.cnpjLeadingZero,
            expectedProductTotal: inspection.product.listPrice,
        });
        // O assertOrderMatchesSale já exige x_cpf_nota vazio; reforçamos o
        // zero à esquerda do CNPJ no valor persistido.
        expect(digits(order.x_cnpj_nota)).toBe(env.cnpjLeadingZero);

        const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
        expect(extractOrderReference(receiptText)).toBe(order.pos_reference);
        expect(
            receiptText.includes(env.cnpjLeadingZero),
            'cupom deve manter o zero à esquerda do CNPJ'
        ).toBe(true);
        if (env.expectFiscalStatus) {
            await waitForExpectedFiscalStatus(
                backend,
                order.pos_reference,
                env.expectFiscalStatus
            );
        }
    });
});

test('PDV-02 venda fiscal com documento limpo persiste pedido sem CPF/CNPJ', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    const watermark = await maxOrderId(backend, {
        companyId: inspection.company.id,
        configId: inspection.config.id,
    });

    await gotoPos(page, env, inspection.config.id);
    await startFiscalSale(page, env, inspection, null);

    const order = await waitForOrderByDocument(backend, {
        companyId: inspection.company.id,
        configId: inspection.config.id,
        documentField: null,
        fiscal: true,
        minId: watermark,
    });
    annotateOrder(order, inspection, { documentType: 'none', document: '' });
    expect(order.x_confirmacao_venda).toBe(true);
    expect(digits(order.x_cpf_nota)).toBe('');
    expect(digits(order.x_cnpj_nota)).toBe('');
    expect(['paid', 'done', 'invoiced']).toContain(order.state);

    const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
    expect(extractOrderReference(receiptText)).toBe(order.pos_reference);
    expect(receiptText.includes(env.cpf), 'cupom não deve conter CPF de fixture').toBe(false);
    expect(receiptText.includes(env.cnpj), 'cupom não deve conter CNPJ de fixture').toBe(false);
});

test('PDV-02 venda não fiscal não agenda NFC-e e não pede documento', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;

    await gotoPos(page, env, inspection.config.id);
    await addProduct(page, inspection.product.name);
    await goToPayment(page);
    await payAndValidate(page, env.paymentMethodName);
    // "Não" no popup de decisão: nenhum popup de CPF/CNPJ deve abrir.
    await confirmNonFiscalSale(page);

    const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
    const posReference = extractOrderReference(receiptText);

    const order = await waitForOrder(backend, posReference, {
        timeoutMs: 60_000,
        companyId: inspection.company.id,
        configId: inspection.config.id,
    });
    annotateOrder(order, inspection, { documentType: 'none', document: '' });
    expect(order.x_confirmacao_venda).toBe(false);
    expect(digits(order.x_cpf_nota)).toBe('');
    expect(digits(order.x_cnpj_nota)).toBe('');
    expect(Boolean(order.x_fiscal_offline)).toBe(false);
    expect(Boolean(order.x_fiscal_status), 'venda não fiscal não recebe status fiscal').toBe(false);
    expect(['paid', 'done', 'invoiced']).toContain(order.state);
    expect(Number(order.amount_total)).toBeCloseTo(inspection.product.listPrice, 2);
});

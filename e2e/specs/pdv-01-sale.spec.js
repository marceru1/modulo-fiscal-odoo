'use strict';

/**
 * PDV-01 (baseline) — venda fiscal ONLINE com CPF e com CNPJ, em vendas
 * distintas, pelo fluxo real do PDV.
 *
 * Prova, no comportamento ATUAL (pré-migração):
 * - decisão fiscal e documento do consumidor percorrem o sync nativo;
 * - o pedido aparece no backend para o perfil de teste;
 * - o cupom renderizado corresponde ao pedido e o passo de impressão executa;
 * - a reimpressão do pedido sincronizado (TicketScreen) reencontra o mesmo cupom.
 *
 * A venda final NUNCA é semeada no banco.
 */

const { expect, test } = require('../support/fixtures');
const { maskDocument } = require('../config/environment');
const {
    addProduct,
    confirmFiscalSale,
    enterConsumerDocument,
    extractOrderReference,
    goToPayment,
    gotoPos,
    payAndValidate,
    printReceiptFromScreen,
    reprintFromTicketScreen,
    waitForReceipt,
} = require('../support/pos');
const {
    assertOrderMatchesSale,
    findOrderByReference,
    openOrderInBackend,
    readOrderNameFromForm,
    waitForOrder,
} = require('../support/orders');

test.describe.configure({ mode: 'serial' });

/**
 * @param {import('@playwright/test').Page} page
 * @param {object} env
 * @param {object} inspection
 * @param {{documentType: 'cpf'|'cnpj', document: string}} sale
 */
async function runFiscalSale(page, env, inspection, sale) {
    await gotoPos(page, env, inspection.config.id);
    await addProduct(page, inspection.product.name);
    await goToPayment(page);
    await payAndValidate(page, env.paymentMethodName);
    await confirmFiscalSale(page);
    await enterConsumerDocument(page, sale.document);

    const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
    const posReference = extractOrderReference(receiptText);
    // Asserções booleanas evitam despejar o cupom (com documento) na mensagem
    // de falha/evidência.
    expect(receiptText.includes(inspection.product.name), 'cupom deve conter o produto').toBe(true);
    expect(receiptText.includes(sale.document), 'cupom deve conter o documento do consumidor').toBe(
        true
    );
    expect(receiptText.includes('PEDIDO:'), 'cupom deve conter a referência do pedido').toBe(true);
    return { posReference, receiptText };
}

/**
 * @param {object} order
 * @param {object} env
 * @param {object} inspection
 * @param {{documentType: 'cpf'|'cnpj', document: string}} sale
 * @param {{printed?: boolean, reprinted?: boolean}} [steps]
 */
function annotateSale(order, env, inspection, sale, steps = {}) {
    const evidence = {
        scenario: 'PDV-01',
        documentType: sale.documentType,
        document: maskDocument(sale.document),
        orderId: order.id,
        orderName: order.name,
        posReference: order.pos_reference,
        state: order.state,
        amountTotal: order.amount_total,
        fiscalStatus: order.x_fiscal_status || null,
        fiscalOffline: Boolean(order.x_fiscal_offline),
        printed: Boolean(steps.printed),
        reprinted: Boolean(steps.reprinted),
        company: inspection.company.name,
        posConfig: inspection.config.name,
    };
    test.info().annotations.push({ type: 'order', description: JSON.stringify(evidence) });
    void env;
}

/**
 * @param {object} order
 * @param {string} expectedStatus
 */
async function waitForExpectedFiscalStatus(backend, order, expectedStatus) {
    await expect
        .poll(
            async () => {
                const current = await findOrderByReference(backend, order.pos_reference);
                return current ? current.x_fiscal_status : null;
            },
            { timeout: 90_000, intervals: [2_000, 5_000] }
        )
        .toBe(expectedStatus);
}

test('PDV-01 venda fiscal online com CPF, backend e reimpressão', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    const sale = { documentType: 'cpf', document: env.cpf };

    const { posReference, receiptText } = await runFiscalSale(page, env, inspection, sale);
    expect(receiptText.length).toBeGreaterThan(0);

    const order = await waitForOrder(backend, posReference, {
        timeoutMs: 60_000,
        companyId: inspection.company.id,
        configId: inspection.config.id,
    });
    assertOrderMatchesSale(order, {
        documentType: sale.documentType,
        document: sale.document,
        expectedProductTotal: inspection.product.listPrice,
    });
    if (env.expectFiscalStatus) {
        await waitForExpectedFiscalStatus(backend, order, env.expectFiscalStatus);
    }

    const printed = await printReceiptFromScreen(page);
    expect(printed.renderedText.includes(posReference), 'impressão deve conter o pedido').toBe(true);
    expect(printed.renderedText.includes(sale.document), 'impressão deve conter o documento').toBe(
        true
    );

    const form = await openOrderInBackend(page, env, order.id);
    expect(await readOrderNameFromForm(page, form)).toContain(order.name);
    expect(page.url()).not.toMatch(/\/web\/login/);

    await gotoPos(page, env, inspection.config.id);
    const reprint = await reprintFromTicketScreen(page, posReference);
    expect(reprint.renderedText.includes(posReference), 'reimpressão deve conter o pedido').toBe(
        true
    );
    expect(reprint.renderedText.includes(sale.document), 'reimpressão deve conter o documento').toBe(
        true
    );

    annotateSale(order, env, inspection, sale, { printed: true, reprinted: true });
});

test('PDV-01 venda fiscal online com CNPJ e consulta no backend', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    const sale = { documentType: 'cnpj', document: env.cnpj };

    const { posReference } = await runFiscalSale(page, env, inspection, sale);

    const order = await waitForOrder(backend, posReference, {
        timeoutMs: 60_000,
        companyId: inspection.company.id,
        configId: inspection.config.id,
    });
    assertOrderMatchesSale(order, {
        documentType: sale.documentType,
        document: sale.document,
        expectedProductTotal: inspection.product.listPrice,
    });
    if (env.expectFiscalStatus) {
        await waitForExpectedFiscalStatus(backend, order, env.expectFiscalStatus);
    }

    const printed = await printReceiptFromScreen(page);
    expect(printed.renderedText.includes(posReference), 'impressão deve conter o pedido').toBe(true);
    expect(printed.renderedText.includes(sale.document), 'impressão deve conter o documento').toBe(
        true
    );

    const form = await openOrderInBackend(page, env, order.id);
    expect(await readOrderNameFromForm(page, form)).toContain(order.name);
    expect(page.url()).not.toMatch(/\/web\/login/);

    annotateSale(order, env, inspection, sale, { printed: true, reprinted: false });
});

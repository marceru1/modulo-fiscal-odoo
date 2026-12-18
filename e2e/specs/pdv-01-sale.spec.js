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
 * O pedido pago + documento é assertado no backend ANTES de aguardar o cupom
 * (mesmo padrão do PDV-02): se o middleware estiver parado e a tela de recibo
 * bloquear, a evidência da venda já foi registrada/assertada.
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
    maxOrderId,
    openOrderInBackend,
    readOrderNameFromForm,
    waitForExpectedFiscalStatus,
    waitForOrderByDocument,
} = require('../support/orders');

test.describe.configure({ mode: 'serial' });

/**
 * Executa a venda fiscal até o cupom, com a evidência do backend ANTES da
 * dependência do recibo:
 * 1. captura o watermark de `pos.order` antes da venda;
 * 2. vende e informa o documento;
 * 3. espera/asserta pedido pago + documento no backend;
 * 4. só então aguarda o cupom.
 * Se o cupom bloquear (middleware parado) ou divergir, o pedido já provado é
 * anotado antes de propagar a falha — mesmo efeito do PDV-02.
 *
 * @param {import('@playwright/test').Page} page
 * @param {import('../support/odoo-rpc').OdooRpc} backend
 * @param {object} env
 * @param {object} inspection
 * @param {{documentType: 'cpf'|'cnpj', document: string}} sale
 */
async function runFiscalSale(page, backend, env, inspection, sale) {
    const scope = { companyId: inspection.company.id, configId: inspection.config.id };
    const watermark = await maxOrderId(backend, scope);

    await gotoPos(page, env, inspection.config.id);
    await addProduct(page, inspection.product.name);
    await goToPayment(page);
    await payAndValidate(page, env.paymentMethodName);
    await confirmFiscalSale(page);
    await enterConsumerDocument(page, sale.document);

    const order = await waitForOrderByDocument(backend, {
        ...scope,
        documentField: sale.documentType === 'cpf' ? 'x_cpf_nota' : 'x_cnpj_nota',
        document: sale.document,
        fiscal: true,
        minId: watermark,
    });
    assertOrderMatchesSale(order, {
        documentType: sale.documentType,
        document: sale.document,
        expectedProductTotal: inspection.product.listPrice,
    });

    try {
        const receiptText = await waitForReceipt(page, env.fiscalWaitMs);
        const posReference = extractOrderReference(receiptText);
        // Asserções booleanas evitam despejar o cupom (com documento) na mensagem
        // de falha/evidência.
        expect(posReference, 'cupom deve referenciar o pedido do backend').toBe(
            order.pos_reference
        );
        expect(receiptText.includes(inspection.product.name), 'cupom deve conter o produto').toBe(
            true
        );
        expect(
            receiptText.includes(sale.document),
            'cupom deve conter o documento do consumidor'
        ).toBe(true);
        expect(receiptText.includes('PEDIDO:'), 'cupom deve conter a referência do pedido').toBe(
            true
        );
        return { order, posReference, receiptText };
    } catch (error) {
        // Evidência antes da falha do cupom: o pedido pago/documento já está
        // assertado acima e fica anotado mesmo que a tela não abra.
        annotateSale(order, env, inspection, sale);
        throw error;
    }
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

test('PDV-01 venda fiscal online com CPF, backend e reimpressão', async ({
    page,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    const sale = { documentType: 'cpf', document: env.cpf };

    const { order, receiptText } = await runFiscalSale(page, backend, env, inspection, sale);
    expect(receiptText.length).toBeGreaterThan(0);

    const posReference = order.pos_reference;
    if (env.expectFiscalStatus) {
        await waitForExpectedFiscalStatus(backend, order.pos_reference, env.expectFiscalStatus);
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

    const { order } = await runFiscalSale(page, backend, env, inspection, sale);

    const posReference = order.pos_reference;
    if (env.expectFiscalStatus) {
        await waitForExpectedFiscalStatus(backend, order.pos_reference, env.expectFiscalStatus);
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

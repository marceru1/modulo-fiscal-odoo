'use strict';

/**
 * PDV-07 (baseline, subset) — recarga/reimpressão em contexto novo.
 *
 * A venda é criada em um contexto de navegador; esse contexto é FECHADO e um
 * NOVO contexto (só o storageState da conta e2e, sem IndexedDB/sessionStorage
 * da aba original) abre a lista de pedidos do caixa e reimprime a mesma venda.
 * Assim a evidência vem do estado persistido no backend, não da memória da aba.
 *
 * Venda NÃO FISCAL de propósito: o cenário é sobre persistência/reimpressão e
 * não pode depender do middleware. A decisão fiscal está explícita no nome.
 */

const { expect, test } = require('../support/fixtures');
const { newAuthenticatedContext } = require('../support/auth');
const {
    addProduct,
    confirmNonFiscalSale,
    extractOrderReference,
    goToPayment,
    gotoPos,
    installPrintSpy,
    payAndValidate,
    readReceiptTotals,
    reprintFromTicketScreen,
    waitForReceipt,
} = require('../support/pos');
const { waitForOrder } = require('../support/orders');

test.describe.configure({ mode: 'serial' });

test('PDV-07 novo contexto reimprime a venda não fiscal a partir do backend', async ({
    browser,
    backend,
    environment,
}) => {
    const { env, inspection } = environment;
    let contextA = null;
    let contextB = null;
    let posReference = null;

    try {
        await test.step('contexto 1 cria a venda', async () => {
            contextA = await newAuthenticatedContext(browser, env);
            const pageA = await contextA.newPage();
            await installPrintSpy(pageA);
            await gotoPos(pageA, env, inspection.config.id);
            await addProduct(pageA, inspection.product.name);
            await goToPayment(pageA);
            await payAndValidate(pageA, env.paymentMethodName);
            await confirmNonFiscalSale(pageA);
            const receiptText = await waitForReceipt(pageA, env.fiscalWaitMs);
            posReference = extractOrderReference(receiptText);
            expect(receiptText.includes(inspection.product.name)).toBe(true);
        });

        const order = await waitForOrder(backend, posReference, {
            timeoutMs: 60_000,
            companyId: inspection.company.id,
            configId: inspection.config.id,
        });
        expect(order.x_confirmacao_venda).toBe(false);
        expect(['paid', 'done', 'invoiced']).toContain(order.state);

        // Fecha o contexto original: o novo não herda estado local do PDV.
        await contextA.close();
        contextA = null;

        let reprint = null;
        await test.step('contexto 2 abre Orders/Paid e reimprime o mesmo pedido', async () => {
            contextB = await newAuthenticatedContext(browser, env);
            const pageB = await contextB.newPage();
            await installPrintSpy(pageB);
            await gotoPos(pageB, env, inspection.config.id);
            reprint = await reprintFromTicketScreen(pageB, posReference);
        });

        expect(reprint.renderedText.includes(posReference), 'reimpressão deve conter o pedido').toBe(
            true
        );
        expect(
            reprint.renderedText.includes(inspection.product.name),
            'reimpressão deve conter o produto vendido'
        ).toBe(true);
        const totals = readReceiptTotals(reprint.renderedText);
        expect(totals.amountToPay).not.toBeNull();
        expect(totals.amountToPay).toBeCloseTo(Number(order.amount_total), 2);

        test.info().annotations.push({
            type: 'order',
            description: JSON.stringify({
                scenario: 'PDV-07',
                orderId: order.id,
                orderName: order.name,
                posReference: order.pos_reference,
                state: order.state,
                amountTotal: order.amount_total,
                fiscalDecision: Boolean(order.x_confirmacao_venda),
                reprintedInNewContext: Boolean(reprint),
                printCalls: reprint ? reprint.printCalls : 0,
                company: inspection.company.name,
                posConfig: inspection.config.name,
            }),
        });
    } finally {
        if (contextA) {
            await contextA.close().catch(() => {});
        }
        if (contextB) {
            await contextB.close().catch(() => {});
        }
    }
});

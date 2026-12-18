'use strict';

/**
 * Helpers do fluxo real do PDV (Owl 2, Odoo 18).
 *
 * Selectors ancorados no source do core:
 * - LoginScreen/OpeningControlPopup: addons/point_of_sale/static/src/app/screens/login_screen,
 *   static/src/app/store/opening_control_popup
 * - ProductScreen/PaymentScreen: static/src/app/screens/product_screen,
 *   static/src/app/screens/payment_screen
 * - TicketScreen (reimpressão): static/src/app/screens/ticket_screen
 * - Popup de decisão fiscal e de CPF/CNPJ: static/src de meu_modulo_fiscal
 *   (confirm_popup.js / cpf_input_popup.js)
 */

const { expect } = require('@playwright/test');

const DEFAULT_NAV_TIMEOUT = 120_000;
const UI_TIMEOUT = 60_000;

/**
 * Intercepta window.print na página principal (caminho webPrintFallback do
 * printer service) e conta chamadas. Não abre a caixa de impressão do SO.
 * @param {import('@playwright/test').Page} page
 */
async function installPrintSpy(page) {
    await page.addInitScript(() => {
        window.__e2ePrintCalls = 0;
        window.__e2ePrintedAt = [];
        const originalPrint = window.print ? window.print.bind(window) : null;
        window.__e2eOriginalPrint = originalPrint;
        window.print = () => {
            window.__e2ePrintCalls += 1;
            window.__e2ePrintedAt.push(new Date().toISOString());
        };
    });
}

/** @param {import('@playwright/test').Page} page */
async function printCallCount(page) {
    return page.evaluate(() => window.__e2ePrintCalls || 0);
}

/**
 * @param {import('@playwright/test').Page} page
 * @param {{baseUrl: string}} env
 * @param {number} configId
 */
async function gotoPos(page, env, configId) {
    await page.goto(`${env.baseUrl}/pos/ui?config_id=${configId}`, {
        waitUntil: 'domcontentloaded',
        timeout: DEFAULT_NAV_TIMEOUT,
    });
    await waitForPosShell(page);
}

/**
 * Lida com a tela de login do PDV e com o controle de abertura de caixa.
 * Idempotente: se a sessão já está aberta, apenas espera a tela de produtos.
 * @param {import('@playwright/test').Page} page
 */
async function waitForPosShell(page) {
    const openRegister = page.locator('.open-register-btn');
    const productScreen = page.locator('.product-screen');
    await Promise.race([
        openRegister.waitFor({ state: 'visible', timeout: UI_TIMEOUT }).catch(() => {}),
        productScreen.waitFor({ state: 'visible', timeout: UI_TIMEOUT }).catch(() => {}),
    ]);

    if (await openRegister.isVisible().catch(() => false)) {
        await openRegister.click();
    }
    await productScreen.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    await handleOpeningControl(page);
    await page.locator('.product-list, .product-screen').first().waitFor({
        state: 'visible',
        timeout: UI_TIMEOUT,
    });
}

/**
 * O core abre o OpeningControlPopup quando a sessão está em opening_control.
 * O provisionamento deixa o caixa com cash control; aqui informe 0,00.
 * @param {import('@playwright/test').Page} page
 */
async function handleOpeningControl(page) {
    const openingInput = page.locator('.modal .opening-cash-section input');
    const appeared = await openingInput
        .waitFor({ state: 'visible', timeout: 5_000 })
        .then(() => true)
        .catch(() => false);
    if (!appeared) {
        return false;
    }
    await openingInput.fill('0');
    const openButton = page.locator('.modal .modal-footer button.btn-primary');
    await openButton.waitFor({ state: 'visible', timeout: 10_000 });
    await openButton.click();
    await openingInput.waitFor({ state: 'hidden', timeout: 30_000 }).catch(() => {});
    return true;
}

/**
 * Adiciona 1 unidade do produto pelo card do catálogo.
 * A busca do core tem debounce (~500ms). Em vez de espera fixa, aguarda a
 * grade refletir o filtro: pelo menos um card do fixture E nenhum outro card
 * visível (o nome do fixture é único no catálogo). O timeout é apenas teto.
 * Se o catálogo tiver só o produto do fixture, a condição vale antes do
 * debounce; nesse caso o clique é protegido pela actionability do Playwright
 * (re-tenta se o card for substituído) e pela espera da orderline abaixo.
 * Se o catálogo passar a ter outro produto cujo nome contenha o do fixture,
 * ajuste o filtro/locator aqui.
 * @param {import('@playwright/test').Page} page
 * @param {string} productName
 */
async function addProduct(page, productName) {
    const search = page.locator('.pos-topheader input').first();
    if (await search.isVisible().catch(() => false)) {
        await search.fill(productName);
        await expect
            .poll(
                async () => {
                    const cards = page.locator('.product-list article.product');
                    const total = await cards.count();
                    if (total === 0) {
                        return false;
                    }
                    const matching = await cards.filter({ hasText: productName }).count();
                    return matching >= 1 && matching === total;
                },
                { timeout: UI_TIMEOUT, intervals: [100, 250, 500] }
            )
            .toBe(true);
    }
    const card = page.locator('article.product').filter({ hasText: productName }).first();
    await card.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    await card.click();
    await page
        .locator('.orderline .product-name')
        .filter({ hasText: productName })
        .first()
        .waitFor({ state: 'visible', timeout: 15_000 });
}

/**
 * @param {import('@playwright/test').Page} page
 */
async function goToPayment(page) {
    await page.locator('.pay-order-button').click();
    await page.locator('.payment-screen').waitFor({ state: 'visible', timeout: UI_TIMEOUT });
}

/**
 * Seleciona o meio de pagamento e valida. O core preenche o valor restante ao
 * clicar no método.
 * @param {import('@playwright/test').Page} page
 * @param {string} paymentMethodName
 */
async function payAndValidate(page, paymentMethodName) {
    const method = page
        .locator('.payment-screen .paymentmethod')
        .filter({ hasText: paymentMethodName })
        .first();
    await method.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    await method.click();
    const validate = page.locator('.payment-screen .validation-button.next');
    await validate.waitFor({ state: 'visible', timeout: 15_000 });
    await validate.click();
}

/**
 * Responde "Sim" ao popup "Deseja confirmar a venda?" (ConfirmSalePopup,
 * subclasse do SelectionPopup do core).
 * @param {import('@playwright/test').Page} page
 */
async function confirmFiscalSale(page) {
    const items = page.locator('.modal .selection-item');
    await items.first().waitFor({ state: 'visible', timeout: 30_000 });
    const yes = items.filter({ hasText: /^\s*(Sim|Yes)\s*$/i }).first();
    if (await yes.count()) {
        await yes.click();
    } else {
        // Ordem do core: item 0 = Sim, item 1 = Não (confirm_popup.js).
        await items.first().click();
    }
    await items.first().waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => {});
}

/**
 * Preenche o popup de CPF/CNPJ e confirma. O botão "Confirmar" é o primário do
 * footer do Dialog; fica desabilitado enquanto o documento é inválido.
 *
 * ATENÇÃO (refino dependente de runtime): o input abaixo é genérico para
 * qualquer Dialog do Odoo (`.modal input.form-control`). O popup fiscal
 * (`cpf_input_popup.js`) pode evoluir para mais de um campo (ex.: seletor de
 * tipo CPF/CNPJ) e este helper passaria a preencher o input errado. O seletor
 * definitivo (classe/placeholder do popup fiscal) só pode ser confirmado na
 * primeira execução em DEV — ver "O que fica pendente de runtime" no README.
 * @param {import('@playwright/test').Page} page
 * @param {string} documentDigits
 */
async function enterConsumerDocument(page, documentDigits) {
    // Seletor genérico por decisão consciente: refinar só após ver a modal real.
    const input = page.locator('.modal input.form-control').first();
    await input.waitFor({ state: 'visible', timeout: 30_000 });
    await input.fill(documentDigits);
    const confirm = page.locator('.modal .modal-footer button.btn-primary').first();
    await confirm.waitFor({ state: 'visible', timeout: 10_000 });
    await confirm.waitFor({ state: 'attached', timeout: 10_000 });
    await confirm.click();
    await input.waitFor({ state: 'hidden', timeout: 30_000 }).catch(() => {});
}

/**
 * Espera a tela de recibo e devolve o texto renderizado do cupom.
 * O afterOrderValidation do addon bloqueia até 15s aguardando o retorno fiscal;
 * o timeout do runner cobre esse intervalo.
 * @param {import('@playwright/test').Page} page
 * @param {number} fiscalWaitMs
 */
async function waitForReceipt(page, fiscalWaitMs) {
    const receipt = page.locator('.receipt-screen .pos-receipt').first();
    await receipt.waitFor({ state: 'visible', timeout: fiscalWaitMs + 30_000 });
    return receipt.innerText();
}

/**
 * Dispara a impressão do recibo na tela de recibo e devolve o cupom renderizado
 * no container de impressão (mesma árvore usada por window.print).
 * @param {import('@playwright/test').Page} page
 */
async function printReceiptFromScreen(page) {
    const before = await printCallCount(page);
    await page.locator('.receipt-screen button.print').first().click();
    const rendered = page.locator('.render-container .pos-receipt').first();
    await rendered.waitFor({ state: 'attached', timeout: 30_000 });
    await page
        .waitForFunction((previous) => (window.__e2ePrintCalls || 0) > previous, before, {
            timeout: 15_000,
        })
        .catch(() => {});
    return {
        printCalls: await printCallCount(page),
        renderedText: await rendered.innerText(),
    };
}

/**
 * Reimpressão pelo menu "Orders" do PDV (TicketScreen), para um pedido já
 * sincronizado. Verifica o renderer e a chamada de impressão.
 * @param {import('@playwright/test').Page} page
 * @param {string} posReference
 */
async function reprintFromTicketScreen(page, posReference) {
    const burger = page.locator('.pos-rightheader button:has(.fa-bars)').first();
    await burger.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    await burger.click();
    const ordersItem = page
        .locator('.pos-burger-menu-items .dropdown-item')
        .filter({ hasText: /Orders|Pedidos/i })
        .first();
    await ordersItem.waitFor({ state: 'visible', timeout: 15_000 });
    await ordersItem.click();

    await page.locator('.ticket-screen').waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    const search = page.locator('.ticket-screen .pos-search-bar input').first();
    if (await search.isVisible().catch(() => false)) {
        await search.fill(posReference);
        await page.waitForTimeout(500);
    }
    const row = page.locator('.ticket-screen .order-row').filter({ hasText: posReference }).first();
    await row.waitFor({ state: 'visible', timeout: 30_000 });
    await row.click();

    const printButton = page
        .locator('.ticket-screen button.control-button')
        .filter({ has: page.locator('.fa-print') })
        .first();
    await printButton.waitFor({ state: 'visible', timeout: 30_000 });
    const before = await printCallCount(page);
    await printButton.click();
    const rendered = page.locator('.render-container .pos-receipt').first();
    await rendered.waitFor({ state: 'attached', timeout: 30_000 });
    await page
        .waitForFunction((previous) => (window.__e2ePrintCalls || 0) > previous, before, {
            timeout: 15_000,
        })
        .catch(() => {});
    return {
        printCalls: await printCallCount(page),
        renderedText: await rendered.innerText(),
    };
}

/**
 * @param {string} receiptText
 * @returns {string}
 */
function extractOrderReference(receiptText) {
    const match = receiptText.match(/PEDIDO:\s*(.+)\s*$/im);
    if (!match) {
        throw new Error('Referência do pedido (PEDIDO:) não encontrada no cupom renderizado.');
    }
    return match[1].trim();
}

module.exports = {
    addProduct,
    confirmFiscalSale,
    enterConsumerDocument,
    extractOrderReference,
    goToPayment,
    gotoPos,
    handleOpeningControl,
    installPrintSpy,
    payAndValidate,
    printCallCount,
    printReceiptFromScreen,
    reprintFromTicketScreen,
    waitForPosShell,
    waitForReceipt,
};

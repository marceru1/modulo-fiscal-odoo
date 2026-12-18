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
 * Seleciona o meio de pagamento (o core preenche o valor restante ao clicar).
 * O card do meio é um div do core (`.paymentmethod`), sem role de botão — por
 * isso o CSS ancorado no source de payment_screen.xml.
 * @param {import('@playwright/test').Page} page
 * @param {string} paymentMethodName
 */
async function selectPaymentMethod(page, paymentMethodName) {
    const method = page
        .locator('.payment-screen .paymentmethod')
        .filter({ hasText: paymentMethodName })
        .first();
    await method.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    await method.click();
    // O core cria a linha de pagamento (`add_paymentline`) e só então o Owl
    // re-renderiza o bloco de status (saldo/troco). Esperar a linha evita ler
    // o estado intermediário "Please select a payment method", em que o bloco
    // de status ainda não existe e o saldo sairia null.
    await page
        .locator('.payment-screen .paymentline')
        .first()
        .waitFor({ state: 'visible', timeout: 15_000 });
}

/**
 * Seleciona o cliente do pedido pela lista de parceiros do core.
 *
 * O botão `.partner-button` da PaymentScreen abre o PartnerList
 * (payment_screen.xml:100-107 → pos_store.selectPartner). O diálogo filtra os
 * parceiros já carregados pelo pos.config (`get_limited_partners_loading`,
 * pos_config.py:864-882, default 100); para um cliente fora dessa janela, o
 * Enter na busca dispara `getNewPartners` (partner_list.js:125-151) e o
 * data service mescla o resultado no modelo local.
 *
 * @param {import('@playwright/test').Page} page
 * @param {string} partnerName
 */
async function selectPartner(page, partnerName) {
    const button = page.locator('.payment-screen .partner-button').first();
    await button.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    await button.click();

    // `bodyClass` do Dialog (partner_list.xml) vira a classe do CORPO; o input
    // de busca fica no header do diálogo, fora do `.partner-list`. Por isso o
    // escopo é o modal inteiro, não o corpo.
    const dialog = page
        .locator('.modal')
        .filter({ has: page.locator('.partner-list') })
        .first();
    await dialog.waitFor({ state: 'visible', timeout: 15_000 });
    const search = dialog
        .getByPlaceholder(/Search Customers|Buscar clientes/i)
        .first();
    await search.waitFor({ state: 'visible', timeout: 15_000 });
    await search.fill(partnerName);

    // O Input do web aplica o texto ao state após debounce (100ms); a seção
    // "Search more" só existe com state.query preenchido, então ela é o sinal
    // observável de que a busca local já foi aplicada. O Enter seguinte
    // consulta o servidor mesmo quando o cliente já está na janela carregada
    // (idempotente para a lista).
    await expect(dialog.locator('.search-more-button')).toBeVisible({ timeout: 15_000 });
    await search.press('Enter');

    const row = dialog
        .locator('tr.partner-line')
        .filter({ hasText: partnerName })
        .first();
    await row.waitFor({ state: 'visible', timeout: 30_000 });
    await row.click();
    await dialog.waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => {});

    // Prova observável de que o pedido recebeu o parceiro: a checagem de
    // limite do módulo lê `order.get_partner()` antes de validar.
    await expect
        .poll(
            async () => (await button.innerText().catch(() => '')).trim(),
            { timeout: 15_000, intervals: [100, 250, 500] }
        )
        .toContain(partnerName);
}

/**
 * Aciona o botão nativo "Validate" da PaymentScreen.
 * @param {import('@playwright/test').Page} page
 */
async function validatePayment(page) {
    const validate = page.locator('.payment-screen .validation-button.next');
    await validate.waitFor({ state: 'visible', timeout: 15_000 });
    await validate.click();
}

/**
 * @param {import('@playwright/test').Page} page
 * @param {string} paymentMethodName
 */
async function payAndValidate(page, paymentMethodName) {
    await selectPaymentMethod(page, paymentMethodName);
    await validatePayment(page);
}

/**
 * Responde ao popup "Deseja confirmar a venda?" (ConfirmSalePopup, subclasse do
 * SelectionPopup do core). Os itens são `button` (selection_popup.xml), então o
 * locator é por papel + nome acessível — o rótulo é traduzido (Sim/Yes,
 * Não/No) conforme o idioma da sessão.
 *
 * ATENÇÃO: o nome acessível do botão carrega o GLIFO do ícone (fonte de ícone
 * via CSS ::before, char da Private Use Area) antes do texto — o snapshot de
 * runtime mostra `button "Sim "`/`" Acréscimo"`. Um regex ancorado em `\s*`
 * não casa com o glifo; por isso as bordas usam `[\s\W]*` (espaço OU qualquer
 * non-word char, o que inclui o PUA). Mesmo padrão em toda a suíte.
 * @param {import('@playwright/test').Page} page
 * @param {boolean} emitFiscal true = Sim (emite NFC-e); false = Não
 */
async function confirmSale(page, emitFiscal) {
    const dialog = page.locator('.modal').first();
    await dialog.waitFor({ state: 'visible', timeout: 30_000 });
    const label = emitFiscal ? /^[\s\W]*(Sim|Yes)[\s\W]*$/i : /^[\s\W]*(Não|No)[\s\W]*$/i;
    const option = dialog.getByRole('button', { name: label }).first();
    await option.waitFor({ state: 'visible', timeout: 30_000 });
    await option.click();
    await option.waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => {});
}

/** Venda fiscal: "Sim" no popup de decisão. */
async function confirmFiscalSale(page) {
    await confirmSale(page, true);
}

/** Venda não fiscal: "Não" no popup de decisão (sem NFC-e). */
async function confirmNonFiscalSale(page) {
    await confirmSale(page, false);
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
 * Confirma o popup de documento SEM preencher nada (consumidor final sem
 * identificação). O botão "Confirmar" fica habilitado com o campo vazio —
 * `docValido` é true para vazio em cpf_input_popup.js. Usa o mesmo escopo do
 * helper acima (Dialog do Owl não expõe role/aria).
 * @param {import('@playwright/test').Page} page
 */
async function confirmConsumerDocumentEmpty(page) {
    const input = page.locator('.modal input.form-control').first();
    await input.waitFor({ state: 'visible', timeout: 30_000 });
    const confirm = page.locator('.modal .modal-footer button.btn-primary').first();
    await confirm.waitFor({ state: 'visible', timeout: 10_000 });
    await confirm.click();
    await input.waitFor({ state: 'hidden', timeout: 30_000 }).catch(() => {});
}

/**
 * Sai da tela de recibo para uma nova venda na MESMA sessão do caixa (botão
 * nativo `button[name="done"]` do receipt_screen.xml). O core rotula o botão
 * "New Order"; como o rótulo é traduzido, a sessão em pt-BR mostra
 * "Novo pedido" (snapshot PDV-02), então o nome acessível é casado nos dois
 * idiomas.
 * @param {import('@playwright/test').Page} page
 */
async function startNewOrder(page) {
    const newOrder = page
        .locator('.receipt-screen')
        .getByRole('button', { name: /^[\s\W]*(Novo pedido|New Order)[\s\W]*$/i })
        .first();
    await newOrder.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    await newOrder.click();
    await page.locator('.product-screen').waitFor({ state: 'visible', timeout: UI_TIMEOUT });
}

/**
 * Janela do number buffer do core: `barcode.max_time_between_keys_in_ms`
 * (default 150 ms — barcodes/models/ir_http.py:13-14 e barcode_service.js:25).
 * Fora do modo de teste, o handler descarta o lote inteiro quando mais de 2
 * teclas chegam dentro dessa janela (number_buffer_service.js:201-228).
 * Clicar no Numpad com esta pausa entre as teclas garante que cada uma seja
 * aplicada individualmente (a pausa é o `delay` do próprio clique, não uma
 * espera cega).
 */
const NUMPAD_KEY_GAP_MS = 200;

/**
 * Digita um valor no Numpad do Odoo (componente do core). O NumberPopup e a
 * PaymentScreen não têm input: o buffer numérico é alimentado pelos botões do
 * Numpad (numpad.js → number_buffer.sendKey). Por isso clicar nos dígitos é o
 * caminho do usuário — e mais estável que teclado, que depende do elemento
 * focado. O separador decimal varia com o locale, daí o regex.
 * @param {import('@playwright/test').Locator} scope
 * @param {string} value
 * @param {{keyGapMs?: number}} [options] pausa entre cliques para editores que
 *   usam o number buffer da tela (ver NUMPAD_KEY_GAP_MS)
 */
async function pressNumpad(scope, value, { keyGapMs = 0 } = {}) {
    const numpad = scope.locator('.numpad').first();
    await numpad.waitFor({ state: 'visible', timeout: 15_000 });
    for (const char of String(value)) {
        const name = /[0-9]/.test(char) ? char : /^[.,]$/;
        const key = numpad
            .getByRole('button', { name, exact: typeof name === 'string' })
            .first();
        await key.click(keyGapMs ? { delay: keyGapMs } : {});
    }
}

/**
 * Abre "Acréscimo"/"Desconto" na PaymentScreen e digita o valor no NumberPopup
 * do core. O valor entra uma única vez e zera as linhas de pagamento já
 * existentes (valor_popup_helper.js).
 * @param {import('@playwright/test').Page} page
 * @param {'Acréscimo'|'Desconto'} label
 * @param {string} amountText valor exibido no popup (ex.: "0.35")
 */
async function applyAdjustment(page, label, amountText) {
    // Glifo do ícone no nome acessível antes do texto (ver confirmSale). A
    // âncora final impede casar outro botão que apenas comece pelo rótulo
    // (ex.: "Acréscimo de serviço"); o label vem do teste no idioma da tela
    // (pt-BR: Acréscimo/Desconto).
    const button = page
        .getByRole('button', { name: new RegExp(`^[\\s\\W]*${label}[\\s\\W]*$`, 'i') })
        .first();
    await button.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    await button.click();
    const dialog = page.locator('.modal').first();
    await dialog.waitFor({ state: 'visible', timeout: 15_000 });
    await pressNumpad(dialog, amountText);
    await dialog.getByRole('button', { name: /^[\s\W]*(Ok|Confirmar)[\s\W]*$/i }).first().click();
    await dialog.waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => {});
}

/**
 * Seleciona a linha de pagamento e substitui o valor pelo texto informado
 * (usado para pagar em dinheiro acima do total e gerar troco).
 *
 * Fluxo do core (Odoo 18.0): clicar na linha dispara `selectLine` →
 * `selectPaymentLine` (`payment_screen.js:258-262`), que seleciona a linha e
 * reseta o number buffer; as teclas do Numpad da PaymentScreen entram por
 * `numberBuffer.sendKey` → `triggerAtInput` → `updateSelectedPaymentline`
 * (`payment_screen.js:93-102, 157-197`), que aplica o buffer à linha
 * selecionada. Como o buffer descarta lotes com mais de 2 teclas fora do modo
 * de teste, as teclas são espaçadas por `NUMPAD_KEY_GAP_MS`. A edição só é dada
 * como concluída quando o valor exibido na própria linha (`.payment-amount`,
 * payment_lines.xml:13) reflete o valor pedido — condição observável, sem
 * espera fixa.
 * @param {import('@playwright/test').Page} page
 * @param {string} amountText
 */
async function setSelectedPaymentAmount(page, amountText) {
    const line = page.locator('.payment-screen .paymentline .payment-infos').first();
    await line.waitFor({ state: 'visible', timeout: 15_000 });
    await line.click();
    await pressNumpad(page.locator('.payment-screen'), amountText, {
        keyGapMs: NUMPAD_KEY_GAP_MS,
    });

    const amount = page.locator('.payment-screen .paymentline .payment-amount').first();
    await expect
        .poll(
            async () => {
                const shown = await amount.innerText().catch(() => '');
                return parseCurrencyText(shown);
            },
            { timeout: 15_000, intervals: [100, 250, 500] }
        )
        .toBeCloseTo(Number.parseFloat(String(amountText).replace(',', '.')), 2);
}

/**
 * Blocos do status de pagamento (payment_status.xml): o saldo restante
 * ("Remaining") e o troco ("Change"), cada um com um label traduzido e o valor
 * ao lado. A sessão de runtime é pt-BR, então o par (pt-BR|EN) cobre as duas
 * traduções dos rótulos.
 */
const PAYMENT_STATUS_BLOCKS = {
    remaining: { containerClass: '.payment-status-remaining', label: /(Restantes|Remaining)/i },
    change: { containerClass: '.payment-status-change', label: /(Troco|Change)/i },
};

/**
 * Lê o valor de um bloco de status. O bloco só é renderizado quando existe
 * linha de pagamento; nesse momento o par label/valor fica dentro de
 * `.payment-status-remaining` (saldo) ou `.payment-status-change` (troco).
 * O valor sai do `.amount` do source; se o template não expuser a classe, cai
 * para o primeiro valor monetário do bloco — o label continua sendo a âncora,
 * então não há risco de ler a linha paga (`.paymentline`, valor próprio).
 * @param {import('@playwright/test').Locator} block
 * @param {RegExp} label
 * @returns {Promise<string|null>} null quando o bloco não está na tela
 */
async function readStatusAmount(block, label) {
    if (!(await block.count())) {
        return null;
    }
    const text = (await block.innerText()).trim();
    if (!label.test(text)) {
        return null;
    }
    const amount = block.locator('.amount').first();
    if (await amount.count()) {
        return (await amount.innerText()).trim();
    }
    const currency = text.match(/-?R\$\s*\d[\d.,]*/);
    return currency ? currency[0] : null;
}

/**
 * Lê os valores que a PaymentScreen do core exibe. O total do topo vem de
 * `PaymentScreenDue` (`.total`, getTotalDue) e não muda com o pagamento; o
 * saldo ("Restantes") é o que sobra DEPOIS das linhas de pagamento — com a
 * linha criada por `selectPaymentMethod` coberta pelo valor devido, o saldo é
 * 0,00. As classes vêm de payment_screen.xml / payment_status.xml; o
 * Dialog/Numpad do Owl não publica labels ARIA, então o CSS ancorado no source
 * é o seletor possível.
 * @param {import('@playwright/test').Page} page
 */
async function readPaymentStatus(page) {
    const total = page.locator('.payment-screen .total').first();
    await total.waitFor({ state: 'visible', timeout: UI_TIMEOUT });
    const remaining = page
        .locator(`.payment-screen ${PAYMENT_STATUS_BLOCKS.remaining.containerClass}`)
        .first();
    const change = page
        .locator(`.payment-screen ${PAYMENT_STATUS_BLOCKS.change.containerClass}`)
        .first();
    return {
        totalText: (await total.innerText()).trim(),
        remainingText: await readStatusAmount(
            remaining,
            PAYMENT_STATUS_BLOCKS.remaining.label
        ),
        changeText: await readStatusAmount(change, PAYMENT_STATUS_BLOCKS.change.label),
    };
}

/**
 * Converte um texto monetário do Odoo (R$ 10.07, R$ 10,07, -R$ 1,00) em número.
 * Aceita separador decimal "." ou "," (a suíte roda em locale en-US, mas o
 * ambiente pode variar). Valores da suíte são < 1000, então não há ambiguidade
 * de milhar.
 * @param {string|null|undefined} text
 * @returns {number|null}
 */
function parseCurrencyText(text) {
    if (text == null) {
        return null;
    }
    const cleaned = String(text).replace(/[^\d.,-]/g, '');
    if (!cleaned) {
        return null;
    }
    const lastComma = cleaned.lastIndexOf(',');
    const lastDot = cleaned.lastIndexOf('.');
    let normalized = cleaned;
    if (lastComma > -1 && lastDot > -1) {
        normalized =
            lastComma > lastDot
                ? cleaned.replace(/\./g, '').replace(',', '.')
                : cleaned.replace(/,/g, '');
    } else if (lastComma > -1) {
        normalized = cleaned.replace(',', '.');
    }
    const value = Number.parseFloat(normalized);
    return Number.isFinite(value) ? value : null;
}

const RECEIPT_TOTAL_PATTERNS = {
    total: /VALOR TOTAL R\$[\s:]*(-?\d[\d.,]*)/i,
    amountToPay: /VALOR A PAGAR R\$[\s:]*(-?\d[\d.,]*)/i,
    discount: /DESCONTO\s+(-?\d[\d.,]*)/i,
    surcharge: /ACRÉSCIMO\s+(-?\d[\d.,]*)/i,
    change: /TROCO\s+(-?\d[\d.,]*)/i,
};

/**
 * Extrai os totais do cupom renderizado (order_receipt.xml). Cada valor é
 * comparado de forma independente pelo teste — nada de olhar só o agregado.
 * @param {string} receiptText
 */
function readReceiptTotals(receiptText) {
    const text = String(receiptText || '');
    const pick = (pattern) => {
        const match = text.match(pattern);
        return match ? parseCurrencyText(match[1]) : null;
    };
    return {
        total: pick(RECEIPT_TOTAL_PATTERNS.total),
        amountToPay: pick(RECEIPT_TOTAL_PATTERNS.amountToPay),
        discount: pick(RECEIPT_TOTAL_PATTERNS.discount),
        surcharge: pick(RECEIPT_TOTAL_PATTERNS.surcharge),
        change: pick(RECEIPT_TOTAL_PATTERNS.change),
    };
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
 * Abre a lista de pedidos do PDV pelo menu burger → Orders.
 * O botão do menu é um ícone sem nome acessível (navbar do core) e o item é um
 * dropdown do core; CSS ancorado no source (pos_navbar/navbar.xml).
 * @param {import('@playwright/test').Page} page
 */
async function openTicketScreen(page) {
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
}

/**
 * Seleciona o filtro "Paid" do TicketScreen. O filtro padrão mostra só ordens
 * ativas; pedidos finalizados vêm de `search_paid_order_ids` quando o filtro
 * SYNCED é escolhido (ticket_screen.js: `_getFilterOptions` + `_fetchSyncedOrders`).
 * O controle é um div com classe btn no SearchBar do core (sem role), por isso
 * o CSS ancorado no source.
 * @param {import('@playwright/test').Page} page
 */
async function selectPaidOrdersFilter(page) {
    const filter = page.locator('.ticket-screen .pos-search-bar .filter').first();
    await filter.waitFor({ state: 'visible', timeout: 15_000 });
    await filter.click();
    const option = page
        .locator('.ticket-screen .search .options .dropdown-item')
        .filter({ hasText: /^\s*(Paid|Pago)\s*$/i })
        .first();
    await option.waitFor({ state: 'visible', timeout: 15_000 });
    await option.click();
}

/**
 * Reimpressão pelo menu "Orders" do PDV (TicketScreen), para um pedido já
 * sincronizado. Escolhe o filtro Paid, busca pela referência e aciona o botão
 * "Print Receipt" (ticket_screen.xml). Sem espera fixa: a busca emite o evento
 * no Enter e a linha é aguardada por estado visível.
 *
 * Os rótulos visíveis são traduzidos pelo core (`placeholder.translate` e o
 * texto do botão de impressão): o snapshot em pt-BR mostra "Buscar pedidos..."
 * e "Imprimir recibo", então os dois são casados nos dois idiomas.
 * @param {import('@playwright/test').Page} page
 * @param {string} posReference
 */
async function reprintFromTicketScreen(page, posReference) {
    await openTicketScreen(page);
    await selectPaidOrdersFilter(page);

    const search = page.getByPlaceholder(/Buscar pedidos|Search Orders/i).first();
    if (await search.count()) {
        await search.fill(posReference);
        await search.press('Enter');
    }
    const row = page.locator('.ticket-screen .order-row').filter({ hasText: posReference }).first();
    await row.waitFor({ state: 'visible', timeout: 30_000 });
    await row.click();

    const printButton = page
        .locator('.ticket-screen')
        .getByRole('button', { name: /^[\s\W]*(Imprimir recibo|Print Receipt)[\s\W]*$/i })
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
    applyAdjustment,
    confirmConsumerDocumentEmpty,
    confirmFiscalSale,
    confirmNonFiscalSale,
    confirmSale,
    enterConsumerDocument,
    extractOrderReference,
    goToPayment,
    gotoPos,
    handleOpeningControl,
    installPrintSpy,
    openTicketScreen,
    parseCurrencyText,
    payAndValidate,
    pressNumpad,
    printCallCount,
    printReceiptFromScreen,
    readPaymentStatus,
    readReceiptTotals,
    reprintFromTicketScreen,
    selectPaidOrdersFilter,
    selectPartner,
    selectPaymentMethod,
    setSelectedPaymentAmount,
    startNewOrder,
    validatePayment,
    waitForPosShell,
    waitForReceipt,
};

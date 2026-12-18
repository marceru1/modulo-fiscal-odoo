'use strict';

/**
 * Leitura/limpeza de pedidos pelo perfil de teste (JSON-RPC) e consulta do
 * pedido no backend pela UI.
 *
 * A venda final NUNCA é semeada no banco: o cenário cria a venda pelo PDV e
 * confere o pedido resultante aqui.
 */

const { expect } = require('@playwright/test');

const { OdooRpcError } = require('./odoo-rpc');
const { maskDocument } = require('../config/environment');

const ORDER_FIELDS = [
    'name',
    'pos_reference',
    'state',
    'partner_id',
    'session_id',
    'amount_total',
    'amount_paid',
    'amount_return',
    // Fatura nativa do crediário (PDV-08): o core gera e posta a account.move
    // quando to_invoice=true e o módulo grava o número nas movimentações a
    // prazo (_set_prazo_fatura_name, pos_order.py:315-340).
    'to_invoice',
    'account_move',
    // Ajustes de valor que compõem o amount_total (pos_order.py: acréscimo =
    // vOutro, desconto = vDesc); o PDV-03 os confere no backend.
    'x_amount_other_value',
    'x_discount_value',
    'date_order',
    'company_id',
    'config_id',
    'x_cpf_nota',
    'x_cnpj_nota',
    'x_confirmacao_venda',
    'x_fiscal_offline',
    'x_fiscal_status',
    'x_fiscal_mensagem',
    'x_fiscal_chave',
    'x_fiscal_numero',
    'x_fiscal_serie',
];

function digits(value) {
    return String(value || '').replace(/\D/g, '');
}

/**
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {string} posReference
 * @param {{companyId?: number, configId?: number}} [scope]
 */
async function findOrderByReference(rpc, posReference, scope = {}) {
    const domain = [['pos_reference', '=', posReference]];
    if (scope.companyId) {
        domain.push(['company_id', '=', scope.companyId]);
    }
    if (scope.configId) {
        domain.push(['config_id', '=', scope.configId]);
    }
    const rows = await rpc.searchRead('pos.order', domain, ORDER_FIELDS, {
        limit: 2,
        order: 'id desc',
    });
    if (rows.length === 0) {
        return null;
    }
    if (rows.length > 1) {
        throw new Error(
            `Mais de um pedido com pos_reference=${posReference} no caixa/empresa; ` +
                'rode a limpeza opt-in (ODOO_E2E_CLEANUP=1) na base de teste.'
        );
    }
    return rows[0];
}

/**
 * Espera o pedido aparecer no banco (condição observável, sem presumir por
 * espera fixa). O sync do PDV já terminou quando a tela de recibo monta; este
 * poll cobre apenas latência do commit. Mesmo padrão de
 * `waitForExpectedFiscalStatus` (expect.poll), timeout como teto.
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {string} posReference
 * @param {{timeoutMs?: number, companyId?: number, configId?: number}} [options]
 */
async function waitForOrder(rpc, posReference, options = {}) {
    const timeoutMs = options.timeoutMs || 30_000;
    const scope = { companyId: options.companyId, configId: options.configId };
    let order = null;
    let lastError = null;
    try {
        await expect
            .poll(
                async () => {
                    try {
                        order = await findOrderByReference(rpc, posReference, scope);
                        lastError = null;
                    } catch (error) {
                        // Mesma semântica do polling anterior: erro transitório
                        // (commit/latência/rede) é registrado e re-tentado até o
                        // teto; o detalhe aparece na mensagem final.
                        lastError = error;
                        return false;
                    }
                    return order !== null;
                },
                { timeout: timeoutMs, intervals: [500, 1_000] }
            )
            .toBe(true);
    } catch {
        throw new Error(
            `Pedido ${posReference} não apareceu no backend em ${timeoutMs}ms.` +
                (lastError ? ` Último erro: ${lastError.message}` : '')
        );
    }
    return order;
}

/**
 * Maior id de pedido no escopo ANTES da venda. Serve de watermark para achar o
 * pedido criado pelo cenário sem depender de fuso: domínio de `create_date`
 * seria convertido pelo fuso do usuário e poderia incluir pedidos antigos.
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {{companyId?: number, configId?: number}} [scope]
 */
async function maxOrderId(rpc, scope = {}) {
    const domain = [];
    if (scope.companyId) {
        domain.push(['company_id', '=', scope.companyId]);
    }
    if (scope.configId) {
        domain.push(['config_id', '=', scope.configId]);
    }
    const rows = await rpc.searchRead('pos.order', domain, ['id'], {
        limit: 1,
        order: 'id desc',
    });
    return rows.length ? rows[0].id : 0;
}

/**
 * Espera o pedido pago/finalizado a partir dos dados que o PDV grava antes da
 * tela de recibo (documento e decisão fiscal). É a evidência de "venda + pedido
 * pago + backend" mesmo quando o recibo depende do middleware: o teste anota o
 * pedido ANTES de esperar o cupom, então uma execução em DEV com middleware
 * parado deixa registrado se o bloqueio é só da tela.
 *
 * Filtra por empresa/caixa, watermark de id (`minId`, capturado antes da
 * venda) e documento do consumidor. `documentField` nulo significa venda sem
 * documento (os dois campos vazios).
 *
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {{
 *   documentField?: 'x_cpf_nota'|'x_cnpj_nota'|null,
 *   document?: string,
 *   fiscal?: boolean,
 *   minId?: number,
 *   companyId?: number,
 *   configId?: number,
 *   timeoutMs?: number
 * }} options
 */
async function waitForOrderByDocument(rpc, options) {
    const timeoutMs = options.timeoutMs || 60_000;
    const domain = [['state', 'in', ['paid', 'done', 'invoiced']]];
    if (options.companyId) {
        domain.push(['company_id', '=', options.companyId]);
    }
    if (options.configId) {
        domain.push(['config_id', '=', options.configId]);
    }
    if (options.minId) {
        domain.push(['id', '>', options.minId]);
    }
    if (typeof options.fiscal === 'boolean') {
        domain.push(['x_confirmacao_venda', '=', options.fiscal]);
    }
    if (options.documentField && options.document) {
        domain.push([options.documentField, '=', options.document]);
        // O campo anterior precisa estar limpo na MESMA venda (PDV-02).
        const otherField =
            options.documentField === 'x_cpf_nota' ? 'x_cnpj_nota' : 'x_cpf_nota';
        domain.push([otherField, 'in', [false, '']]);
    } else {
        domain.push(['x_cpf_nota', 'in', [false, '']], ['x_cnpj_nota', 'in', [false, '']]);
    }

    let order = null;
    let lastError = null;
    try {
        await expect
            .poll(
                async () => {
                    try {
                        const rows = await rpc.searchRead('pos.order', domain, ORDER_FIELDS, {
                            limit: 2,
                            order: 'id desc',
                        });
                        if (rows.length > 1) {
                            throw new Error(
                                'Mais de um pedido bate com a janela/documento do cenário; ' +
                                    'rode a limpeza opt-in (ODOO_E2E_CLEANUP=1) na base de teste.'
                            );
                        }
                        order = rows[0] || null;
                        lastError = null;
                    } catch (error) {
                        lastError = error;
                        return false;
                    }
                    return order !== null;
                },
                { timeout: timeoutMs, intervals: [500, 1_000] }
            )
            .toBe(true);
    } catch {
        throw new Error(
            `Pedido da venda (documento/janela) não apareceu no backend em ${timeoutMs}ms.` +
                (lastError ? ` Último erro: ${lastError.message}` : '')
        );
    }
    return order;
}

/**
 * Espera o pedido pago do PARCEIRO a partir do watermark de id (PDV-08).
 *
 * A venda a prazo é non-fiscal, então o cupom não é a fonte da identidade: o
 * pedido é procurado no backend ANTES de aguardar a tela de recibo, com o
 * parceiro da fixture e a janela de ids capturada antes da venda. O mesmo
 * watermark evita casar uma venda anterior do mesmo parceiro em execuções
 * repetidas.
 *
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {{
 *   partnerId: number,
 *   minId?: number,
 *   companyId?: number,
 *   configId?: number,
 *   timeoutMs?: number
 * }} options
 */
async function waitForOrderByPartner(rpc, options) {
    const timeoutMs = options.timeoutMs || 60_000;
    const domain = [
        ['state', 'in', ['paid', 'done', 'invoiced']],
        ['partner_id', '=', options.partnerId],
    ];
    if (options.companyId) {
        domain.push(['company_id', '=', options.companyId]);
    }
    if (options.configId) {
        domain.push(['config_id', '=', options.configId]);
    }
    if (options.minId) {
        domain.push(['id', '>', options.minId]);
    }

    let order = null;
    let lastError = null;
    try {
        await expect
            .poll(
                async () => {
                    try {
                        const rows = await rpc.searchRead(
                            'pos.order',
                            domain,
                            ORDER_FIELDS,
                            { limit: 2, order: 'id desc' }
                        );
                        if (rows.length > 1) {
                            throw new Error(
                                'Mais de um pedido do parceiro na janela do cenário; ' +
                                    'rode a limpeza opt-in (ODOO_E2E_CLEANUP=1) na base de teste.'
                            );
                        }
                        order = rows[0] || null;
                        lastError = null;
                    } catch (error) {
                        lastError = error;
                        return false;
                    }
                    return order !== null;
                },
                { timeout: timeoutMs, intervals: [500, 1_000] }
            )
            .toBe(true);
    } catch {
        throw new Error(
            `Pedido do parceiro ${options.partnerId} não apareceu no backend em ${timeoutMs}ms.` +
                (lastError ? ` Último erro: ${lastError.message}` : '')
        );
    }
    return order;
}

/**
 * Lê a fatura nativa ligada ao pedido. O core só a cria quando to_invoice=true
 * (`_generate_pos_order_invoice`, pos_order.py:994-1010); o pedido a prazo do
 * módulo força to_invoice no frontend.
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {object} order pedido com account_move
 */
async function readOrderInvoice(rpc, order) {
    if (!order.account_move) {
        return null;
    }
    const [invoice] = await rpc.read('account.move', [order.account_move[0]], [
        'name',
        'state',
        'payment_state',
        'amount_total',
        'partner_id',
        'invoice_date',
    ]);
    return invoice || null;
}

/**
 * Lê as movimentações a prazo do pedido (`x.prazo.movimentacao`).
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {{posReference: string, partnerId: number}} options
 */
async function readPrazoMovimentos(rpc, options) {
    return rpc.searchRead(
        'x.prazo.movimentacao',
        [
            ['pos_reference', '=', options.posReference],
            ['partner_id', '=', options.partnerId],
        ],
        ['partner_id', 'valor', 'tipo', 'pos_reference', 'session_id', 'fatura_name'],
        { limit: 10, order: 'id asc' }
    );
}

/**
 * Saldo e limite do contato pelo seam público do PDV
 * (res_partner.py:232-262). O usuário e2e não lê credit/credit_limit direto
 * (grupos de contabilidade), por isso a leitura passa pelo mesmo método que o
 * caixa usa.
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {number} partnerId
 */
async function readPartnerCredit(rpc, partnerId) {
    const data = await rpc.callKw('res.partner', 'prazo_limite_credito', [partnerId]);
    return {
        credit: Number(data.credit || 0),
        creditLimit: Number(data.credit_limit || 0),
    };
}

/**
 * Espera o status fiscal persistido (usado por PDV-01/PDV-02 quando
 * ODOO_E2E_EXPECT_FISCAL_STATUS está definido). Mesmo padrão de polling do
 * restante da suíte; o timeout é teto.
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {string} posReference
 * @param {string} expectedStatus
 */
async function waitForExpectedFiscalStatus(rpc, posReference, expectedStatus) {
    await expect
        .poll(
            async () => {
                const current = await findOrderByReference(rpc, posReference);
                return current ? current.x_fiscal_status : null;
            },
            { timeout: 90_000, intervals: [2_000, 5_000] }
        )
        .toBe(expectedStatus);
}

/**
 * Lê as linhas de pagamento do pedido (valor e meio), para asserções
 * independentes de total/troco entre PDV, backend e cupom.
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {number} orderId
 */
async function readOrderPayments(rpc, orderId) {
    return rpc.searchRead(
        'pos.payment',
        [['pos_order_id', '=', orderId]],
        ['amount', 'payment_method_id', 'name'],
        { limit: 10, order: 'id asc' }
    );
}

/**
 * Confere os campos fiscais e comerciais do pedido contra o documento usado.
 * @param {object} order
 * @param {{documentType: 'cpf'|'cnpj', document: string, expectedProductTotal: number}} expectation
 */
function assertOrderMatchesSale(order, expectation) {
    const failures = [];
    if (!order.x_confirmacao_venda) {
        failures.push('x_confirmacao_venda deveria ser true (venda fiscal)');
    }
    if (!['paid', 'done', 'invoiced'].includes(order.state)) {
        failures.push(`state=${order.state}; esperado paid/done/invoiced`);
    }
    if (expectation.documentType === 'cpf') {
        if (digits(order.x_cpf_nota) !== expectation.document) {
            failures.push(`x_cpf_nota=${maskDocument(order.x_cpf_nota)}; esperado o CPF da fixture`);
        }
        if (digits(order.x_cnpj_nota)) {
            failures.push(`x_cnpj_nota=${maskDocument(order.x_cnpj_nota)}; deveria estar vazio na venda com CPF`);
        }
    } else {
        if (digits(order.x_cnpj_nota) !== expectation.document) {
            failures.push(`x_cnpj_nota=${maskDocument(order.x_cnpj_nota)}; esperado o CNPJ da fixture`);
        }
        if (digits(order.x_cpf_nota)) {
            failures.push(`x_cpf_nota=${maskDocument(order.x_cpf_nota)}; deveria estar vazio na venda com CNPJ`);
        }
    }
    const total = Number(order.amount_total);
    if (Math.abs(total - expectation.expectedProductTotal) > 0.009) {
        failures.push(`amount_total=${order.amount_total}; esperado ${expectation.expectedProductTotal}`);
    }
    if (!order.x_fiscal_offline && !order.x_fiscal_status) {
        // Baseline online: o retorno pode não chegar (middleware parado). Isso é
        // evidência de runtime, não falha da suíte; o cenário anota o valor.
    }
    if (failures.length) {
        throw new Error(`Pedido ${order.pos_reference} divergente:\n- ${failures.join('\n- ')}`);
    }
}

/**
 * Remove apenas pedidos das fixtures criados por execuções ANTERIORES no mesmo
 * caixa/empresa. Opt-in (ODOO_E2E_CLEANUP=1) e restrito por documento.
 * @param {import('./odoo-rpc').OdooRpc} rpc
 * @param {object} env
 * @param {object} inspection
 * @param {string} beforeIso
 */
async function cleanupPreviousOrders(rpc, env, inspection, beforeIso) {
    // Todos os documentos sintéticos usados pela suíte (fixtures + os do PDV-02
    // com zero à esquerda). A limpeza continua fechada: só pedidos do MESMO
    // caixa/empresa, criados antes desta execução.
    const documents = [
        ...new Set(
            [env.cpf, env.cnpj, env.cpfLeadingZero, env.cnpjLeadingZero].filter(Boolean)
        ),
    ];
    const documentLeaves = documents.flatMap((document) => [
        ['x_cpf_nota', '=', document],
        ['x_cnpj_nota', '=', document],
    ]);
    if (!documentLeaves.length) {
        return { deleted: 0, ids: [] };
    }
    const domain = [
        ['company_id', '=', inspection.company.id],
        ['config_id', '=', inspection.config.id],
        ['create_date', '<', beforeIso],
        ...Array(documentLeaves.length - 1).fill('|'),
        ...documentLeaves,
    ];
    const ids = await rpc.callKw('pos.order', 'search', [domain]);
    if (!ids.length) {
        return { deleted: 0, ids: [] };
    }
    try {
        await rpc.callKw('pos.order', 'unlink', [ids]);
    } catch (error) {
        const detail = error instanceof OdooRpcError ? error.message : error.message;
        throw new Error(
            `Limpeza opt-in falhou ao apagar ${ids.length} pedido(s) de execuções anteriores: ${detail}. ` +
                'Se o caixa/sessão anterior foi fechado, remova pelo shell do Odoo (somente na base de teste).'
        );
    }
    return { deleted: ids.length, ids };
}

/**
 * Abre o pedido no backend pela URL do action "pos-orders" (Odoo 18 usa path
 * de action: /odoo/pos-orders/<id>).
 * @param {import('@playwright/test').Page} page
 * @param {{baseUrl: string}} env
 * @param {number} orderId
 */
async function openOrderInBackend(page, env, orderId) {
    await page.goto(`${env.baseUrl}/odoo/pos-orders/${orderId}`, {
        waitUntil: 'domcontentloaded',
        timeout: 120_000,
    });
    if (/\/web\/login/.test(page.url())) {
        throw new Error('A sessão do perfil de teste expirou ao abrir o backend.');
    }
    let form = page.locator('.o_form_view').first();
    await form.waitFor({ state: 'visible', timeout: 60_000 }).catch(() => {});
    if (!(await form.isVisible().catch(() => false))) {
        // Fallback para a rota de action por xmlid (webclient 18).
        await page.goto(
            `${env.baseUrl}/odoo/action-point_of_sale.action_pos_pos_form/${orderId}`,
            { waitUntil: 'domcontentloaded', timeout: 120_000 }
        );
        form = page.locator('.o_form_view').first();
    }
    await form.waitFor({ state: 'visible', timeout: 60_000 });
    return form;
}

/**
 * Lê o campo `name` do formulário do pedido (input ou texto) para provar que o
 * registro aberto é o pedido criado pelo PDV.
 * @param {import('@playwright/test').Page} page
 * @param {import('@playwright/test').Locator} form
 */
async function readOrderNameFromForm(page, form) {
    const nameField = form.locator('[name="name"]').first();
    if (await nameField.count()) {
        const input = nameField.locator('input').first();
        if (await input.count()) {
            return (await input.inputValue().catch(() => '')) || '';
        }
        return (await nameField.innerText().catch(() => '')) || '';
    }
    return (await page.locator('body').innerText().catch(() => '')) || '';
}

module.exports = {
    ORDER_FIELDS,
    assertOrderMatchesSale,
    cleanupPreviousOrders,
    findOrderByReference,
    maxOrderId,
    openOrderInBackend,
    readOrderInvoice,
    readOrderNameFromForm,
    readOrderPayments,
    readPartnerCredit,
    readPrazoMovimentos,
    waitForExpectedFiscalStatus,
    waitForOrder,
    waitForOrderByDocument,
    waitForOrderByPartner,
};

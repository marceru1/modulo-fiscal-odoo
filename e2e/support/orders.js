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
    'amount_total',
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
    const domain = [
        ['company_id', '=', inspection.company.id],
        ['config_id', '=', inspection.config.id],
        ['create_date', '<', beforeIso],
        '|',
        ['x_cpf_nota', '=', env.cpf],
        ['x_cnpj_nota', '=', env.cnpj],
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
    openOrderInBackend,
    readOrderNameFromForm,
    waitForOrder,
};

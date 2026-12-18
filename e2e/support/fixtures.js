'use strict';

/**
 * Fixtures compartilhadas.
 *
 * `environment` é worker-scoped e executa o preflight UMA vez antes das vendas;
 * se qualquer checagem falhar, nenhum teste chega a escrever no Odoo.
 */

const base = require('@playwright/test');
const { loadEnvironment } = require('../config/environment');
const { inspectEnvironment } = require('./preflight');
const { cleanupPreviousOrders } = require('./orders');
const { installPrintSpy } = require('./pos');

const test = base.test.extend({
    /**
     * @type {[(
     *   args: object,
     *   use: (value: {
     *     env: ReturnType<typeof loadEnvironment>,
     *     inspection: Awaited<ReturnType<typeof inspectEnvironment>>,
     *     cleanup: {deleted: number, ids: number[]} | null
     *   }) => Promise<void>,
     *   workerInfo: import('@playwright/test').WorkerInfo
     * ) => Promise<void>, {scope: 'worker'}]}
     */
    environment: [
        async ({}, use) => {
            const env = loadEnvironment();
            const inspection = await inspectEnvironment(env);
            let cleanup = null;
            if (env.cleanup) {
                const { OdooRpc } = require('./odoo-rpc');
                const rpc = new OdooRpc(env);
                await rpc.authenticate();
                cleanup = await cleanupPreviousOrders(rpc, env, inspection, new Date().toISOString().slice(0, 19).replace('T', ' '));
                // eslint-disable-next-line no-console
                console.log(
                    `[e2e] limpeza opt-in: ${cleanup.deleted} pedido(s) de execuções anteriores removido(s).`
                );
            }
            await use({ env, inspection, cleanup });
        },
        { scope: 'worker' },
    ],

    /**
     * Sessão RPC autenticada do usuário e2e (leitura de backend). Worker-scoped
     * para não repetir login a cada teste; a conta é dedicada e serial.
     */
    backend: [
        async ({ environment }, use) => {
            const { OdooRpc } = require('./odoo-rpc');
            const rpc = new OdooRpc(environment.env);
            await rpc.authenticate();
            await use(rpc);
        },
        { scope: 'worker' },
    ],

    /**
     * Instala o espião de window.print antes de qualquer navegação do teste.
     * Também garante que o preflight do worker já rodou (a fixture é dependência).
     */
    page: async ({ page, environment }, use) => {
        void environment;
        await installPrintSpy(page);
        await use(page);
    },
});

module.exports = { expect: base.expect, test };

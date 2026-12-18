'use strict';

/**
 * Playwright — projeto PDV serial.
 *
 * Serial por decisão (spec §4): a conta e o caixa são compartilhados, e o PDV
 * guarda estado no navegador (IndexedDB/sessionStorage). Execução paralela
 * exigiria contas, sessões e caixas independentes por worker.
 *
 * A config NÃO valida ambiente no load: `playwright test --list` precisa
 * carregar sem .env e sem servidor. A validação real está no globalSetup.
 */

const path = require('node:path');
const { defineConfig } = require('@playwright/test');

const E2E_ROOT = __dirname;
const AUTH_STATE =
    process.env.ODOO_E2E_STORAGE_STATE || path.join(E2E_ROOT, '.auth', 'pdv.json');
const EVIDENCE_DIR = process.env.ODOO_E2E_EVIDENCE_DIR
    ? path.resolve(E2E_ROOT, process.env.ODOO_E2E_EVIDENCE_DIR)
    : path.join(E2E_ROOT, '.artifacts');

module.exports = defineConfig({
    testDir: path.join(E2E_ROOT, 'specs'),
    outputDir: path.join(EVIDENCE_DIR, 'test-results'),
    globalSetup: require.resolve('./support/global-setup.js'),
    // O fluxo online pode esperar 5s do webhook + 15s do poll fiscal do addon.
    timeout: 240_000,
    expect: { timeout: 20_000 },
    fullyParallel: false,
    workers: 1,
    retries: 0,
    forbidOnly: Boolean(process.env.CI),
    reporter: [
        ['list'],
        ['html', { outputFolder: path.join(EVIDENCE_DIR, 'playwright-report'), open: 'never' }],
        [require.resolve('./reporters/evidence-reporter.js')],
    ],
    use: {
        baseURL: process.env.ODOO_E2E_BASE_URL || undefined,
        // chromium do bundle @playwright/test (versão fixa no package.json).
        // 'playwright install' só roda no ambiente de runtime.
        browserName: 'chromium',
        headless: process.env.ODOO_E2E_HEADED !== '1',
        locale: 'en-US',
        timezoneId: 'America/Manaus',
        trace: 'retain-on-failure',
        screenshot: 'only-on-failure',
        video: 'retain-on-failure',
        acceptDownloads: false,
    },
    projects: [
        {
            name: 'auth',
            testMatch: /auth\.setup\.js$/,
            use: { storageState: undefined },
        },
        {
            name: 'pdv',
            testMatch: /\.spec\.js$/,
            dependencies: ['auth'],
            use: { storageState: AUTH_STATE },
        },
    ],
});

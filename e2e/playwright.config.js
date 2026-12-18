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

const fs = require('node:fs');
const path = require('node:path');
const { defineConfig } = require('@playwright/test');

// Carrega .env apenas para opções de config (baseURL, storageState, trace,
// headed). A validação obrigatória continua no globalSetup; `--list` segue
// funcionando sem .env e sem Odoo.
const CONFIG_ENV_FILE = process.env.ODOO_E2E_ENV_FILE || path.join(__dirname, '.env');
try {
    if (fs.existsSync(CONFIG_ENV_FILE) && typeof process.loadEnvFile === 'function') {
        process.loadEnvFile(CONFIG_ENV_FILE);
    }
} catch {
    // O globalSetup reporta configuração inválida com mensagem acionável.
}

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
        // Trace/vídeo podem conter cookie de sessão e dados do cupom. Ficam
        // desligados por padrão; habilite conscientemente e sanitize antes de
        // compartilhar.
        trace: process.env.ODOO_E2E_TRACE === '1' ? 'retain-on-failure' : 'off',
        screenshot: 'only-on-failure',
        video: process.env.ODOO_E2E_VIDEO === '1' ? 'retain-on-failure' : 'off',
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

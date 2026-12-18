'use strict';

/**
 * Autenticação do usuário e2e pela TELA NORMAL de login do Odoo e manutenção
 * do storageState (credencial em disco, 0600, fora do Git).
 *
 * AUT-01 exige: login pela tela normal, storageState reutilizado, expiração
 * detectada e re-login automático sem credencial pessoal do Marcelo.
 */

const fs = require('node:fs');
const path = require('node:path');

class AuthError extends Error {
    constructor(message, details = {}) {
        super(message);
        this.name = 'AuthError';
        this.details = details;
    }
}

function loginUrl(env) {
    const params = new URLSearchParams({
        db: env.db,
        redirect: '/odoo',
    });
    return `${env.baseUrl}/web/login?${params.toString()}`;
}

/**
 * Faz login pela tela normal (não por RPC).
 * @param {import('@playwright/test').Page} page
 * @param {{baseUrl: string, db: string, email: string, password: string}} env
 */
async function loginThroughUi(page, env) {
    await page.goto(loginUrl(env), { waitUntil: 'domcontentloaded' });
    const loginInput = page.locator('#login');
    if (!(await loginInput.count())) {
        // Já autenticado: /web/login redirecionou para o webclient.
        if (/\/odoo(\/|$|\?)/.test(page.url())) {
            return;
        }
        throw new AuthError(`Tela de login não encontrada em ${page.url()}.`);
    }
    const dbInput = page.locator('input[name="db"]');
    if ((await dbInput.count()) && (await dbInput.isEditable().catch(() => false))) {
        await dbInput.fill(env.db);
    }
    await page.locator('#login').fill(env.email);
    await page.locator('#password').fill(env.password);
    await page.locator('button[type="submit"]').first().click();
    try {
        await page.waitForURL(/\/odoo(\/|$|\?)/, { timeout: 60_000 });
    } catch (error) {
        const alertText = (await page.locator('.alert-danger').allInnerTexts().catch(() => []))
            .join(' ')
            .trim();
        throw new AuthError(
            `Login pela tela normal não concluiu.${alertText ? ` Mensagem do Odoo: ${alertText}` : ''}`,
            { cause: error.message }
        );
    }
}

/**
 * Confere a sessão do contexto do navegador via cookie (mesmo mecanismo do
 * webclient). Não envia senha.
 * @param {import('@playwright/test').Page} page
 * @param {{baseUrl: string}} env
 * @returns {Promise<boolean>}
 */
async function isSessionValid(page, env) {
    try {
        const response = await page.request.post(`${env.baseUrl}/web/session/get_session_info`, {
            headers: { 'Content-Type': 'application/json' },
            data: { jsonrpc: '2.0', method: 'call', params: {}, id: 1 },
            failOnStatusCode: false,
            timeout: 30_000,
        });
        const payload = await response.json();
        return Boolean(payload && payload.result && payload.result.uid);
    } catch {
        return false;
    }
}

/**
 * Salva o storageState como credencial (diretório 0700, arquivo 0600).
 * @param {import('@playwright/test').BrowserContext} context
 * @param {string} statePath
 */
async function saveStorageState(context, statePath) {
    const dir = path.dirname(statePath);
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
    try {
        fs.chmodSync(dir, 0o700);
    } catch {
        // Windows/sistemas sem POSIX: modo de arquivo não se aplica.
    }
    await context.storageState({ path: statePath });
    try {
        fs.chmodSync(statePath, 0o600);
    } catch {
        // idem
    }
}

/**
 * Garante sessão válida: reutiliza o storageState; se expirou, refaz o login
 * pela tela normal e regrava o storageState.
 * @param {import('@playwright/test').Page} page
 * @param {{baseUrl: string, db: string, email: string, password: string}} env
 * @param {string} statePath
 */
async function ensureAuthenticated(page, env, statePath) {
    if (await isSessionValid(page, env)) {
        return { relogged: false };
    }
    await loginThroughUi(page, env);
    await saveStorageState(page.context(), statePath);
    if (!(await isSessionValid(page, env))) {
        throw new AuthError('Re-login concluído pela UI, mas a sessão continua inválida.');
    }
    return { relogged: true };
}

/**
 * Apaga os cookies do contexto para simular expiração de sessão.
 * @param {import('@playwright/test').BrowserContext} context
 */
async function expireSession(context) {
    await context.clearCookies();
}

/**
 * Verifica no disco que o storageState é tratado como credencial.
 * @param {string} statePath
 * @returns {{exists: boolean, mode: number|null}}
 */
function storageStateAudit(statePath) {
    if (!fs.existsSync(statePath)) {
        return { exists: false, mode: null };
    }
    const mode = fs.statSync(statePath).mode & 0o777;
    return { exists: true, mode };
}

/** @param {string} statePath */
function assertStorageStateIsPrivate(statePath) {
    const audit = storageStateAudit(statePath);
    if (!audit.exists) {
        throw new AuthError(`storageState não existe em ${statePath}.`);
    }
    if (process.platform !== 'win32' && audit.mode !== 0o600) {
        throw new AuthError(
            `storageState ${statePath} com permissão ${audit.mode.toString(8)}; esperado 600 (credencial).`
        );
    }
}

/**
 * Cria um contexto de navegador NOVO reutilizando a sessão (storageState) da
 * conta e2e. O PDV-07 usa isto para provar que a reimpressão vem do estado
 * persistido no backend: o contexto novo não tem IndexedDB/sessionStorage da
 * aba original, só o cookie de sessão.
 * @param {import('@playwright/test').Browser} browser
 * @param {{storageState: string}} env
 * @param {import('@playwright/test').BrowserContextOptions} [options]
 */
async function newAuthenticatedContext(browser, env, options = {}) {
    return browser.newContext({
        storageState: env.storageState,
        locale: 'en-US',
        timezoneId: 'America/Manaus',
        ...options,
    });
}

module.exports = {
    AuthError,
    assertStorageStateIsPrivate,
    ensureAuthenticated,
    expireSession,
    isSessionValid,
    loginThroughUi,
    loginUrl,
    newAuthenticatedContext,
    saveStorageState,
    storageStateAudit,
};

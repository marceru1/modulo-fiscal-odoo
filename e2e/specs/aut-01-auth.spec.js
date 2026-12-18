'use strict';

/**
 * AUT-01 — identidade própria, storageState, expiração/re-login e bloqueio
 * antes de escrever quando o destino está fora da allowlist.
 *
 * A execução "duas vezes" é operacional; o que a suíte prova automaticamente é
 * que a segunda sessão reutiliza a conta provisionada e que uma sessão
 * expirada se renova pela tela normal, sem credencial pessoal.
 */

const { expect, test } = require('../support/fixtures');
const { assertMiddlewareDestination } = require('../config/environment');
const {
    assertStorageStateIsPrivate,
    ensureAuthenticated,
    expireSession,
    isSessionValid,
    storageStateAudit,
} = require('../support/auth');

test.describe.configure({ mode: 'serial' });

test('AUT-01 storageState existente acessa o backend sem tela de login', async ({
    page,
    environment,
}) => {
    const { env } = environment;
    await page.goto(`${env.baseUrl}/odoo/pos-orders`, { waitUntil: 'domcontentloaded' });
    expect(page.url()).not.toMatch(/\/web\/login/);
    await page.locator('.o_list_view, .o_action_manager').first().waitFor({
        state: 'visible',
        timeout: 60_000,
    });
});

test('AUT-01 sessão expirada dispara re-login automático e regrava a credencial', async ({
    page,
    context,
    environment,
}) => {
    const { env } = environment;
    await expireSession(context);
    expect(await isSessionValid(page, env)).toBe(false);

    const result = await ensureAuthenticated(page, env, env.storageState);
    expect(result.relogged).toBe(true);
    assertStorageStateIsPrivate(env.storageState);
    if (process.platform !== 'win32') {
        expect(storageStateAudit(env.storageState).mode).toBe(0o600);
    }

    await page.goto(`${env.baseUrl}/odoo/pos-orders`, { waitUntil: 'domcontentloaded' });
    expect(page.url()).not.toMatch(/\/web\/login/);
});

test('AUT-01 destino de middleware fora da allowlist interrompe sem escrever', () => {
    const base = {
        middlewareUrl: 'https://middleware-dev.example.test',
        allowedMiddlewareHosts: ['middleware-dev.example.test'],
    };
    expect(() =>
        assertMiddlewareDestination(base, 'https://middleware-dev.example.test/api/odoo/webhook')
    ).not.toThrow();
    expect(() => assertMiddlewareDestination(base, 'https://evil.example.test')).toThrow(
        /fora da allowlist/
    );
    expect(() =>
        assertMiddlewareDestination(base, 'https://user:pass@middleware-dev.example.test')
    ).toThrow(/usuário\/senha/);
    expect(() => assertMiddlewareDestination(base, '')).toThrow(/Destino do middleware vazio/);
});

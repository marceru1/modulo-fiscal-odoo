'use strict';

/**
 * Projeto `auth` (AUT-01): login pela TELA NORMAL e gravação do storageState.
 *
 * O storageState é a única credencial derivada do login. Ele fica em
 * e2e/.auth/ (ignorado pelo Git) com permissão 0600.
 */

const { expect, test } = require('@playwright/test');
const { loadEnvironment } = require('../config/environment');
const {
    assertStorageStateIsPrivate,
    isSessionValid,
    loginThroughUi,
    saveStorageState,
    storageStateAudit,
} = require('../support/auth');

test('AUT-01 login pela tela normal grava storageState privado', async ({ page, context }) => {
    const env = loadEnvironment();
    await loginThroughUi(page, env);
    expect(await isSessionValid(page, env)).toBe(true);
    await saveStorageState(context, env.storageState);
    assertStorageStateIsPrivate(env.storageState);
    const audit = storageStateAudit(env.storageState);
    expect(audit.exists).toBe(true);
    if (process.platform !== 'win32') {
        expect(audit.mode).toBe(0o600);
    }
});

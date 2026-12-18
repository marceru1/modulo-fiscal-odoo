'use strict';

/**
 * Global setup: barreira de segurança antes de qualquer teste.
 *
 * 1. Valida allowlists de base/db/middleware e o snapshot do provisionamento.
 * 2. Autentica por RPC e confere usuário/empresa/caixa/fixtures (somente leitura).
 * 3. Grava `.artifacts/preflight.json` com ambiente sanitizado e versões.
 *
 * Nada aqui cria venda, altera cadastro ou inicia servidor.
 */

const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const { E2E_ROOT, describeEnvironment, loadEnvironment } = require('../config/environment');
const { describeInspection, inspectEnvironment } = require('../support/preflight');
const { playwrightVersions } = require('../support/versions');

function gitValue(args) {
    try {
        return execFileSync('git', args, { cwd: E2E_ROOT, encoding: 'utf8' }).trim();
    } catch {
        return null;
    }
}

function assertStorageStateLocation(statePath) {
    const relative = path.relative(E2E_ROOT, statePath);
    const insideRepo = relative && !relative.startsWith('..') && !path.isAbsolute(relative);
    if (!insideRepo) {
        return;
    }
    const parts = relative.split(path.sep);
    if (!parts.includes('.auth')) {
        throw new Error(
            `storageState ${statePath} está dentro do repo fora de e2e/.auth (ignorado pelo Git). ` +
                'Trate-o como credencial: use o caminho padrão ou um diretório gitignored.'
        );
    }
}

module.exports = async function globalSetup() {
    const env = loadEnvironment();
    assertStorageStateLocation(env.storageState);

    let inspection;
    try {
        inspection = await inspectEnvironment(env);
    } catch (error) {
        error.message =
            `Preflight bloqueou a execução antes de qualquer venda:\n${error.message}\n` +
            `Ambiente: ${env.baseUrl} db=${env.db} empresa=${env.company}`;
        throw error;
    }

    fs.mkdirSync(env.evidenceDir, { recursive: true });
    const evidence = {
        kind: 'e2e-preflight',
        generatedAt: new Date().toISOString(),
        git: {
            commit: gitValue(['rev-parse', 'HEAD']),
            branch: gitValue(['rev-parse', '--abbrev-ref', 'HEAD']),
            dirty: Boolean(gitValue(['status', '--porcelain'])),
        },
        versions: playwrightVersions(),
        environment: describeEnvironment(env),
        inspection: describeInspection(inspection),
        checks: [
            'allowlist de origem/base',
            'allowlist de banco',
            'política de senha longa',
            'snapshot do middleware dentro da allowlist e da janela de validade',
            'usuário interno, empresa e grupos mínimos',
            'empresa BR/BRL, homologação e dados fiscais mínimos',
            'caixa serial com cash control, meio em dinheiro e meio a prazo (pay_later)',
            'produto fiscal e clientes sintéticos',
            'parceiros da conta a prazo com limite coerente com o cenário (dentro, zero e excedido)',
        ],
    };
    const file = path.join(env.evidenceDir, 'preflight.json');
    fs.writeFileSync(file, `${JSON.stringify(evidence, null, 2)}\n`, 'utf8');

    // eslint-disable-next-line no-console
    console.log(
        `[e2e] preflight OK: ${env.baseUrl} db=${env.db} empresa=${inspection.company.name} ` +
            `caixa=${inspection.config.name} middleware=${inspection.middleware.host} ` +
            `playwright=${evidence.versions.playwright || '?'} chromium=${evidence.versions.chromiumRevision || '?'}`
    );
    // eslint-disable-next-line no-console
    console.log(`[e2e] evidência de preflight: ${file}`);
};

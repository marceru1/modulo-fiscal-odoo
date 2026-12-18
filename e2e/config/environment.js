'use strict';

/**
 * Configuração de ambiente do runner Playwright.
 *
 * Regra central: nada é lido/validado no import deste módulo. A suíte roda
 * `playwright test --list` sem .env e sem servidor; por isso `loadEnvironment()`
 * só é chamado dentro de fixtures/global setup.
 *
 * Sem dependências externas: usa `process.loadEnvFile` (Node >= 20.12) com
 * fallback de parser mínimo para .env.
 */

const fs = require('node:fs');
const path = require('node:path');

const E2E_ROOT = path.resolve(__dirname, '..');
const DEFAULT_ENV_FILE = path.join(E2E_ROOT, '.env');
const DEFAULT_AUTH_STATE = path.join(E2E_ROOT, '.auth', 'pdv.json');
const DEFAULT_EVIDENCE_DIR = path.join(E2E_ROOT, '.artifacts');

const REQUIRED = [
    'ODOO_E2E_BASE_URL',
    'ODOO_E2E_DB',
    'ODOO_E2E_EMAIL',
    'ODOO_E2E_PASSWORD',
    'ODOO_E2E_COMPANY',
    'ODOO_E2E_ALLOWED_BASE_URLS',
    'ODOO_E2E_ALLOWED_DBS',
    'ODOO_E2E_ALLOWED_MIDDLEWARE_HOSTS',
    'ODOO_E2E_MIDDLEWARE_URL',
    'ODOO_E2E_PROVISIONED_AT',
];

const DEFAULTS = {
    ODOO_E2E_POS_CONFIG: 'E2E Playwright Caixa',
    ODOO_E2E_PRODUCT_REF: 'E2E-NFCE-01',
    ODOO_E2E_PAYMENT_METHOD: 'E2E Dinheiro',
    // Meio `pay_later` do caixa (PDV-08). O tipo não é gravado: o core o
    // deriva de journal_id vazio.
    ODOO_E2E_PAYMENT_METHOD_PRAZO: 'E2E A Prazo',
    ODOO_E2E_CPF: '52998224725',
    ODOO_E2E_CNPJ: '11222333000181',
    // Documentos com zero à esquerda (PDV-02). Não pertencem aos clientes
    // provisionados: o popup fiscal não exige parceiro, apenas um documento
    // válido. O cenário usa estes valores para provar que o PDV não descarta o
    // zero inicial ao gravar x_cpf_nota/x_cnpj_nota.
    ODOO_E2E_CPF_LEADING_ZERO: '01234567890',
    ODOO_E2E_CNPJ_LEADING_ZERO: '01234567000195',
    ODOO_E2E_FISCAL_WAIT_MS: '60000',
    ODOO_E2E_MAX_PROVISION_AGE_MINUTES: '1440',
};

class EnvironmentError extends Error {
    constructor(code, message, details = {}) {
        super(message);
        this.name = 'EnvironmentError';
        this.code = code;
        this.details = details;
    }
}

let dotenvLoaded = false;

function loadDotEnv(file) {
    if (dotenvLoaded) {
        return;
    }
    dotenvLoaded = true;
    if (!file || !fs.existsSync(file)) {
        return;
    }
    if (typeof process.loadEnvFile === 'function') {
        try {
            process.loadEnvFile(file);
            return;
        } catch (error) {
            throw new EnvironmentError(
                'ENV_FILE_INVALID',
                `Falha ao carregar ${file}: ${error.message}`
            );
        }
    }
    parseDotEnvFallback(file);
}

function parseDotEnvFallback(file) {
    const content = fs.readFileSync(file, 'utf8');
    for (const rawLine of content.split(/\r?\n/)) {
        const line = rawLine.trim();
        if (!line || line.startsWith('#')) {
            continue;
        }
        const eq = line.indexOf('=');
        if (eq <= 0) {
            continue;
        }
        const key = line.slice(0, eq).trim();
        let value = line.slice(eq + 1).trim();
        if (
            (value.startsWith('"') && value.endsWith('"')) ||
            (value.startsWith("'") && value.endsWith("'"))
        ) {
            value = value.slice(1, -1);
        }
        if (process.env[key] === undefined) {
            process.env[key] = value;
        }
    }
}

function splitList(value) {
    return String(value || '')
        .split(',')
        .map((item) => item.trim())
        .filter(Boolean);
}

function parseHttpUrl(value, label) {
    let url;
    try {
        url = new URL(value);
    } catch {
        throw new EnvironmentError('URL_INVALID', `${label} não é uma URL absoluta válida: ${value}`);
    }
    if (!['http:', 'https:'].includes(url.protocol)) {
        throw new EnvironmentError('URL_INVALID', `${label} precisa usar http/https: ${value}`);
    }
    if (url.username || url.password) {
        throw new EnvironmentError(
            'URL_HAS_CREDENTIALS',
            `${label} não pode embutir usuário/senha: ${url.origin}`
        );
    }
    return url;
}

function parseOrigin(value, label) {
    const url = parseHttpUrl(value, label);
    return url.origin.toLowerCase();
}

function parseBoolean(value, label) {
    const normalized = String(value || '').trim().toLowerCase();
    if (['', '0', 'false', 'no', 'off'].includes(normalized)) {
        return false;
    }
    if (['1', 'true', 'yes', 'on'].includes(normalized)) {
        return true;
    }
    throw new EnvironmentError('BOOLEAN_INVALID', `${label} precisa ser 0/1: ${value}`);
}

function parseInteger(value, label, { min, max }) {
    const parsed = Number.parseInt(String(value), 10);
    if (!Number.isFinite(parsed)) {
        throw new EnvironmentError('NUMBER_INVALID', `${label} precisa ser numérico: ${value}`);
    }
    if (parsed < min || parsed > max) {
        throw new EnvironmentError(
            'NUMBER_OUT_OF_RANGE',
            `${label} precisa estar entre ${min} e ${max}: ${value}`
        );
    }
    return parsed;
}

/**
 * Valida CPF (módulo 11, 2 DVs) — mesma regra do popup do PDV.
 * @param {string} value
 * @returns {boolean}
 */
function isValidCpf(value) {
    const digits = String(value || '').replace(/\D/g, '');
    if (digits.length !== 11 || /^(\d)\1{10}$/.test(digits)) {
        return false;
    }
    const calc = (length) => {
        let sum = 0;
        for (let i = 0; i < length; i += 1) {
            sum += Number(digits[i]) * (length + 1 - i);
        }
        const rest = (sum * 10) % 11;
        return rest === 10 ? 0 : rest;
    };
    return calc(9) === Number(digits[9]) && calc(10) === Number(digits[10]);
}

/**
 * Valida CNPJ (módulo 11, 2 DVs) — mesma regra do popup do PDV.
 * @param {string} value
 * @returns {boolean}
 */
function isValidCnpj(value) {
    const digits = String(value || '').replace(/\D/g, '');
    if (digits.length !== 14 || /^(\d)\1{13}$/.test(digits)) {
        return false;
    }
    const calc = (length, weights) => {
        let sum = 0;
        for (let i = 0; i < length; i += 1) {
            sum += Number(digits[i]) * weights[i];
        }
        const rest = sum % 11;
        return rest < 2 ? 0 : 11 - rest;
    };
    const first = calc(12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]);
    if (first !== Number(digits[12])) {
        return false;
    }
    return calc(13, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]) === Number(digits[13]);
}

/**
 * Compara o destino do middleware com a allowlist. Aceita entradas de
 * allowlist como origem completa (`https://host:port`) ou host[:port].
 * @param {{middlewareUrl: string, allowedMiddlewareHosts: string[]}} env
 * @param {string} [candidateUrl]
 */
function assertMiddlewareDestination(env, candidateUrl = env.middlewareUrl) {
    if (!candidateUrl) {
        throw new EnvironmentError(
            'MIDDLEWARE_DESTINATION_MISSING',
            'Destino do middleware vazio: rode o provisionamento para gravar ODOO_E2E_MIDDLEWARE_URL.'
        );
    }
    const url = parseHttpUrl(candidateUrl, 'ODOO_E2E_MIDDLEWARE_URL');
    const origin = url.origin.toLowerCase();
    const host = url.host.toLowerCase();
    const allowed = (env.allowedMiddlewareHosts || []).some((entry) => {
        if (entry.includes('://')) {
            return parseOrigin(entry, 'ODOO_E2E_ALLOWED_MIDDLEWARE_HOSTS').replace(/\/$/, '') === origin;
        }
        return entry.toLowerCase() === host;
    });
    if (!allowed) {
        throw new EnvironmentError(
            'MIDDLEWARE_DESTINATION_NOT_ALLOWED',
            `Destino do middleware fora da allowlist (${host}). ` +
                'A suíte interrompe ANTES de qualquer venda. Atualize ODOO_E2E_ALLOWED_MIDDLEWARE_HOSTS ' +
                'somente após autorização do ambiente.'
        );
    }
}

/**
 * Carrega (.env + process.env) e valida a configuração do runner.
 * @param {{envFile?: string, reload?: boolean}} [options]
 */
function loadEnvironment(options = {}) {
    if (options.reload) {
        dotenvLoaded = false;
    }
    const envFile = options.envFile || process.env.ODOO_E2E_ENV_FILE || DEFAULT_ENV_FILE;
    loadDotEnv(envFile);

    const raw = {};
    for (const name of REQUIRED) {
        raw[name] = process.env[name];
    }
    for (const [name, fallback] of Object.entries(DEFAULTS)) {
        raw[name] = process.env[name] !== undefined ? process.env[name] : fallback;
    }
    for (const name of [
        'ODOO_E2E_ALLOW_PRODUCTION',
        'ODOO_E2E_CLEANUP',
        'ODOO_E2E_HEADED',
        'ODOO_E2E_STORAGE_STATE',
        'ODOO_E2E_EVIDENCE_DIR',
        'ODOO_E2E_EXPECT_FISCAL_STATUS',
    ]) {
        raw[name] = process.env[name];
    }

    const missing = REQUIRED.filter((name) => !String(raw[name] || '').trim());
    if (missing.length) {
        throw new EnvironmentError(
            'ENV_MISSING',
            `Variáveis obrigatórias ausentes: ${missing.join(', ')}. ` +
                'Copie e2e/.env.example para e2e/.env (ou exporte no runner).',
            { missing }
        );
    }

    const baseUrl = parseHttpUrl(raw.ODOO_E2E_BASE_URL, 'ODOO_E2E_BASE_URL');
    if (baseUrl.search || baseUrl.hash) {
        throw new EnvironmentError(
            'BASE_URL_HAS_QUERY',
            'ODOO_E2E_BASE_URL não pode ter query string nem hash.'
        );
    }
    const allowedBaseUrls = splitList(raw.ODOO_E2E_ALLOWED_BASE_URLS).map((entry, index) =>
        parseOrigin(entry, `ODOO_E2E_ALLOWED_BASE_URLS[${index}]`)
    );
    if (!allowedBaseUrls.includes(baseUrl.origin.toLowerCase())) {
        throw new EnvironmentError(
            'BASE_URL_NOT_ALLOWED',
            `Base URL fora da allowlist (${baseUrl.origin}). ` +
                'Autorize a origem em ODOO_E2E_ALLOWED_BASE_URLS antes de rodar.'
        );
    }

    const db = String(raw.ODOO_E2E_DB).trim();
    const allowedDbs = splitList(raw.ODOO_E2E_ALLOWED_DBS);
    if (!allowedDbs.includes(db)) {
        throw new EnvironmentError(
            'DB_NOT_ALLOWED',
            `Banco fora da allowlist (${db}). Autorize em ODOO_E2E_ALLOWED_DBS.`
        );
    }

    const email = String(raw.ODOO_E2E_EMAIL).trim();
    if (!email.includes('@')) {
        throw new EnvironmentError('EMAIL_INVALID', 'ODOO_E2E_EMAIL precisa ser um login/e-mail.');
    }

    const password = String(raw.ODOO_E2E_PASSWORD);
    if (password.length < 16) {
        throw new EnvironmentError(
            'PASSWORD_TOO_SHORT',
            'ODOO_E2E_PASSWORD precisa ter ao menos 16 caracteres. ' +
                'Use a senha longa gerada pelo provisionamento.'
        );
    }

    const allowedMiddlewareHosts = splitList(raw.ODOO_E2E_ALLOWED_MIDDLEWARE_HOSTS);
    if (!allowedMiddlewareHosts.length) {
        throw new EnvironmentError(
            'MIDDLEWARE_ALLOWLIST_EMPTY',
            'ODOO_E2E_ALLOWED_MIDDLEWARE_HOSTS está vazio; a suíte não pode validar o destino fiscal.'
        );
    }

    const middlewareUrl = String(raw.ODOO_E2E_MIDDLEWARE_URL).trim();
    const provisionedAtRaw = String(raw.ODOO_E2E_PROVISIONED_AT).trim();
    const provisionedAt = new Date(provisionedAtRaw);
    if (Number.isNaN(provisionedAt.getTime())) {
        throw new EnvironmentError(
            'PROVISIONED_AT_INVALID',
            `ODOO_E2E_PROVISIONED_AT não é uma data ISO válida: ${provisionedAtRaw}`
        );
    }
    const maxProvisionAgeMinutes = parseInteger(
        raw.ODOO_E2E_MAX_PROVISION_AGE_MINUTES,
        'ODOO_E2E_MAX_PROVISION_AGE_MINUTES',
        { min: 1, max: 60 * 24 * 30 }
    );
    const ageMinutes = (Date.now() - provisionedAt.getTime()) / 60000;
    if (ageMinutes < -5) {
        throw new EnvironmentError(
            'PROVISIONED_AT_IN_FUTURE',
            `ODOO_E2E_PROVISIONED_AT está no futuro (${provisionedAtRaw}); confira o relógio do host.`
        );
    }
    if (ageMinutes > maxProvisionAgeMinutes) {
        throw new EnvironmentError(
            'PROVISIONED_AT_STALE',
            `Snapshot de provisionamento vencido (${Math.round(ageMinutes)} min > ${maxProvisionAgeMinutes} min). ` +
                'Rode o provisionamento novamente para atualizar o destino do middleware e o timestamp.'
        );
    }

    const cpf = String(raw.ODOO_E2E_CPF).replace(/\D/g, '');
    if (!isValidCpf(cpf)) {
        throw new EnvironmentError(
            'CPF_FIXTURE_INVALID',
            'ODOO_E2E_CPF não passa na validação módulo 11 usada pelo popup do PDV.'
        );
    }
    const cnpj = String(raw.ODOO_E2E_CNPJ).replace(/\D/g, '');
    if (!isValidCnpj(cnpj)) {
        throw new EnvironmentError(
            'CNPJ_FIXTURE_INVALID',
            'ODOO_E2E_CNPJ não passa na validação módulo 11 usada pelo popup do PDV.'
        );
    }

    const cpfLeadingZero = String(raw.ODOO_E2E_CPF_LEADING_ZERO).replace(/\D/g, '');
    if (!isValidCpf(cpfLeadingZero) || !cpfLeadingZero.startsWith('0')) {
        throw new EnvironmentError(
            'CPF_LEADING_ZERO_INVALID',
            'ODOO_E2E_CPF_LEADING_ZERO precisa ser um CPF válido que comece com 0 ' +
                '(o cenário PDV-02 prova que o zero inicial sobrevive ao fluxo).'
        );
    }
    const cnpjLeadingZero = String(raw.ODOO_E2E_CNPJ_LEADING_ZERO).replace(/\D/g, '');
    if (!isValidCnpj(cnpjLeadingZero) || !cnpjLeadingZero.startsWith('0')) {
        throw new EnvironmentError(
            'CNPJ_LEADING_ZERO_INVALID',
            'ODOO_E2E_CNPJ_LEADING_ZERO precisa ser um CNPJ válido que comece com 0 ' +
                '(o cenário PDV-02 prova que o zero inicial sobrevive ao fluxo).'
        );
    }

    const expectFiscalStatus = String(raw.ODOO_E2E_EXPECT_FISCAL_STATUS || '').trim();
    if (
        expectFiscalStatus &&
        !['autorizado', 'rejeitado', 'processando', 'contingencia', 'erro'].includes(expectFiscalStatus)
    ) {
        throw new EnvironmentError(
            'FISCAL_STATUS_INVALID',
            'ODOO_E2E_EXPECT_FISCAL_STATUS deve ser autorizado|rejeitado|processando|contingencia|erro.'
        );
    }

    const storageState = raw.ODOO_E2E_STORAGE_STATE
        ? path.resolve(E2E_ROOT, raw.ODOO_E2E_STORAGE_STATE)
        : DEFAULT_AUTH_STATE;
    const evidenceDir = raw.ODOO_E2E_EVIDENCE_DIR
        ? path.resolve(E2E_ROOT, raw.ODOO_E2E_EVIDENCE_DIR)
        : DEFAULT_EVIDENCE_DIR;

    const env = Object.freeze({
        baseUrl: baseUrl.origin,
        db,
        email,
        password,
        company: String(raw.ODOO_E2E_COMPANY).trim(),
        allowedBaseUrls,
        allowedDbs,
        allowedMiddlewareHosts,
        middlewareUrl,
        provisionedAt: provisionedAt.toISOString(),
        maxProvisionAgeMinutes,
        posConfigName: String(raw.ODOO_E2E_POS_CONFIG).trim(),
        productRef: String(raw.ODOO_E2E_PRODUCT_REF).trim(),
        paymentMethodName: String(raw.ODOO_E2E_PAYMENT_METHOD).trim(),
        prazoPaymentMethodName: String(raw.ODOO_E2E_PAYMENT_METHOD_PRAZO).trim(),
        cpf,
        cnpj,
        cpfLeadingZero,
        cnpjLeadingZero,
        cleanup: parseBoolean(raw.ODOO_E2E_CLEANUP, 'ODOO_E2E_CLEANUP'),
        headed: parseBoolean(raw.ODOO_E2E_HEADED, 'ODOO_E2E_HEADED'),
        allowProduction: parseBoolean(
            raw.ODOO_E2E_ALLOW_PRODUCTION,
            'ODOO_E2E_ALLOW_PRODUCTION'
        ),
        expectFiscalStatus,
        fiscalWaitMs: parseInteger(raw.ODOO_E2E_FISCAL_WAIT_MS, 'ODOO_E2E_FISCAL_WAIT_MS', {
            min: 20000,
            max: 300000,
        }),
        storageState,
        evidenceDir,
        envFile,
    });

    // Segunda barreira: o snapshot do provisionamento também passa pela allowlist.
    assertMiddlewareDestination(env);
    return env;
}

/**
 * Resumo sanitizado (sem senha, cookie, path/query de middleware).
 * @param {ReturnType<typeof loadEnvironment>} env
 */
function describeEnvironment(env) {
    return {
        baseOrigin: env.baseUrl,
        db: env.db,
        login: env.email,
        company: env.company,
        posConfig: env.posConfigName,
        productRef: env.productRef,
        paymentMethod: env.paymentMethodName,
        prazoPaymentMethod: env.prazoPaymentMethodName,
        middlewareHost: new URL(env.middlewareUrl).host,
        provisionedAt: env.provisionedAt,
        maxProvisionAgeMinutes: env.maxProvisionAgeMinutes,
    };
}

/**
 * Mascara documento para evidência: mantém início/fim, remove o miolo.
 * @param {string} value
 */
function maskDocument(value) {
    const digits = String(value || '').replace(/\D/g, '');
    if (digits.length === 11) {
        return `${digits.slice(0, 3)}.***.***-${digits.slice(9)}`;
    }
    if (digits.length === 14) {
        return `${digits.slice(0, 2)}.***.***/****-${digits.slice(12)}`;
    }
    return '***';
}

module.exports = {
    E2E_ROOT,
    DEFAULT_AUTH_STATE,
    DEFAULT_EVIDENCE_DIR,
    EnvironmentError,
    assertMiddlewareDestination,
    describeEnvironment,
    isValidCnpj,
    isValidCpf,
    loadEnvironment,
    maskDocument,
    parseHttpUrl,
};

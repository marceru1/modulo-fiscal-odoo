'use strict';

/**
 * Reporter de evidência do aceite.
 *
 * Gera `.artifacts/e2e-evidence.{json,md}` com: commit/ambiente, cenário,
 * resultado, duração e IDs de pedidos anotados pelos testes. Documentos são
 * mascarados pelos próprios testes; traces/vídeos/cookies nunca entram aqui.
 */

const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const { E2E_ROOT, loadEnvironment, maskDocument } = require('../config/environment');

const ERROR_MAX_LENGTH = 300;

// Documento formatado ou só dígitos, CPF (11) ou CNPJ (14). O CNPJ vem antes
// para o alternador não casar os 11 primeiros dígitos de um CNPJ.
const DOCUMENT_IN_TEXT = /(?<!\d)(?:\d{2}\.?\d{3}\.?\d{3}\/?\d{4}-?\d{2}|\d{3}\.?\d{3}\.?\d{3}-?\d{2})(?!\d)/g;
const URL_IN_TEXT = /\b(?:https?|ftp):\/\/\S+/gi;
const SECRET_HEADER_IN_TEXT =
    /\b(cookie|set-cookie|authorization|proxy-authorization|x-webhook-token|x-csrf-token|session_id|access_token|refresh_token|token|password|passwd|secret|api[_-]?key)\b\s*[:=]\s*(?:(?:bearer|basic|digest|token)\s+)?[^\s,;]+/gi;

/**
 * Reduz o erro do Playwright a uma linha sanitizada: sem URL (pode carregar
 * query/credencial), sem header de sessão e com CPF/CNPJ mascarados pelo mesmo
 * helper da evidência. A mensagem bruta do runner pode imprimir o locator (com
 * documento) e o corpo do cupom; nada disso deve chegar a e2e-evidence.*.
 * @param {unknown} error
 * @returns {string|null}
 */
function sanitizeErrorText(error) {
    const firstLine = String((error && error.message) || error || '')
        .split('\n')[0]
        .trim();
    if (!firstLine) {
        return null;
    }
    const sanitized = firstLine
        .replace(URL_IN_TEXT, '<url>')
        .replace(SECRET_HEADER_IN_TEXT, '$1=<removido>')
        .replace(DOCUMENT_IN_TEXT, (match) => maskDocument(match));
    return sanitized.length > ERROR_MAX_LENGTH
        ? `${sanitized.slice(0, ERROR_MAX_LENGTH)}…`
        : sanitized;
}

function gitValue(args) {
    try {
        return execFileSync('git', args, { cwd: E2E_ROOT, encoding: 'utf8' }).trim();
    } catch {
        return null;
    }
}

function safeEnvironment() {
    try {
        const env = loadEnvironment();
        return {
            baseOrigin: env.baseUrl,
            db: env.db,
            company: env.company,
            posConfig: env.posConfigName,
            middlewareHost: new URL(env.middlewareUrl).host,
            provisionedAt: env.provisionedAt,
        };
    } catch (error) {
        return { unavailable: error.message };
    }
}

function parseOrderAnnotations(test) {
    const orders = [];
    for (const annotation of test.annotations || []) {
        if (annotation.type !== 'order' || !annotation.description) {
            continue;
        }
        try {
            const data = JSON.parse(annotation.description);
            if (data.document && /^\d{11}$|^\d{14}$/.test(String(data.document))) {
                data.document = maskDocument(data.document);
            }
            orders.push(data);
        } catch {
            orders.push({ raw: String(annotation.description) });
        }
    }
    return orders;
}

function relativeFile(file) {
    const relative = path.relative(E2E_ROOT, file);
    return relative && !relative.startsWith('..') ? relative : file;
}

class EvidenceReporter {
    constructor(options = {}) {
        this.outputDir = options.outputDir || path.join(E2E_ROOT, '.artifacts');
        this.startedAt = null;
        this.tests = [];
    }

    onBegin(config, suite) {
        this.startedAt = new Date().toISOString();
        this.suiteTitle = suite.title || '';
        void config;
    }

    onTestEnd(test, result) {
        this.tests.push({
            title: test.title,
            scenario: (test.title.match(/^([A-Z]+-\d+)/) || [])[1] || null,
            file: relativeFile(test.location.file),
            line: test.location.line,
            project: test.parent && test.parent.project ? test.parent.project().name : null,
            status: result.status,
            durationMs: result.duration,
            retry: result.retry,
            orders: parseOrderAnnotations(test),
            error: sanitizeErrorText(result.error),
        });
    }

    onEnd(result) {
        // `playwright test --list` instancia o reporter sem executar testes;
        // não gere evidência vazia nesse caso.
        if (!this.tests.length) {
            return;
        }
        try {
            this.outputDir = loadEnvironment().evidenceDir;
        } catch {
            // Sem .env (ex.: --list): mantém o diretório padrão.
        }
        fs.mkdirSync(this.outputDir, { recursive: true });
        const evidence = {
            kind: 'e2e-acceptance-evidence',
            startedAt: this.startedAt,
            finishedAt: new Date().toISOString(),
            status: result.status,
            git: {
                commit: gitValue(['rev-parse', 'HEAD']),
                branch: gitValue(['rev-parse', '--abbrev-ref', 'HEAD']),
            },
            environment: safeEnvironment(),
            summary: {
                total: this.tests.length,
                passed: this.tests.filter((test) => test.status === 'passed').length,
                failed: this.tests.filter((test) => ['failed', 'timedOut', 'interrupted'].includes(test.status)).length,
                skipped: this.tests.filter((test) => test.status === 'skipped').length,
            },
            tests: this.tests,
        };
        const jsonFile = path.join(this.outputDir, 'e2e-evidence.json');
        const mdFile = path.join(this.outputDir, 'e2e-evidence.md');
        fs.writeFileSync(jsonFile, `${JSON.stringify(evidence, null, 2)}\n`, 'utf8');
        fs.writeFileSync(mdFile, renderMarkdown(evidence), 'utf8');
        // eslint-disable-next-line no-console
        console.log(`[e2e] evidência: ${jsonFile} · ${mdFile}`);
    }
}

function renderMarkdown(evidence) {
    const lines = [
        '# Evidência de aceite — Playwright PDV/NFC-e',
        '',
        `- **Resultado:** ${evidence.status}`,
        `- **Commit:** ${evidence.git.commit || 'desconhecido'} (${evidence.git.branch || '?'})`,
        `- **Início/fim:** ${evidence.startedAt} → ${evidence.finishedAt}`,
        `- **Ambiente:** ${JSON.stringify(evidence.environment)}`,
        `- **Resumo:** ${evidence.summary.passed} passaram, ${evidence.summary.failed} falharam, ${evidence.summary.skipped} pulados (${evidence.summary.total} total)`,
        '',
        '| Cenário | Teste | Resultado | Duração | Pedidos (sanitizados) |',
        '|---|---|---|---|---|',
    ];
    for (const test of evidence.tests) {
        const orders = test.orders.length
            ? test.orders
                  .map((order) => {
                      const id = order.orderId != null ? `#${order.orderId}` : 'sem id';
                      const reference = order.posReference ? ` ${order.posReference}` : '';
                      const doc = order.document ? ` doc=${order.document}` : '';
                      const fiscal = order.fiscalStatus ? ` fiscal=${order.fiscalStatus}` : '';
                      return `${id}${reference}${doc}${fiscal}`;
                  })
                  .join('; ')
            : '—';
        lines.push(
            `| ${test.scenario || '—'} | ${test.title.replace(/\|/g, '\\|')} | ${test.status} | ${test.durationMs}ms | ${orders.replace(/\|/g, '\\|')} |`
        );
        if (test.error) {
            lines.push(`| | ↳ erro: ${test.error.replace(/\|/g, '\\|')} | | | |`);
        }
    }
    lines.push(
        '',
        '> Documentos são mascarados. Senhas, cookies, tokens, corpos HTTP e traces brutos não entram neste relatório.',
        ''
    );
    return `${lines.join('\n')}\n`;
}

module.exports = EvidenceReporter;

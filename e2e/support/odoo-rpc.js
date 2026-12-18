'use strict';

/**
 * Cliente JSON-RPC mínimo do Odoo 18, sem dependências.
 *
 * Usado pelo preflight (leitura de usuário/empresa/caixa) e pela verificação
 * de backend dos cenários. Não escreve dados de negócio; só lê.
 *
 * Referências (Odoo 18):
 * - /web/session/authenticate e /web/session/get_session_info:
 *   addons/web/controllers/session.py
 * - /web/dataset/call_kw: addons/web/controllers/dataset.py
 */

const DEFAULT_TIMEOUT_MS = 30_000;

class OdooRpcError extends Error {
    /**
     * @param {string} message
     * @param {{code?: number|string, name?: string, status?: number}} [details]
     */
    constructor(message, details = {}) {
        super(message);
        this.name = 'OdooRpcError';
        this.code = details.code;
        this.odooErrorName = details.name;
        this.status = details.status;
    }
}

class OdooAuthError extends OdooRpcError {
    constructor(message, details = {}) {
        super(message, details);
        this.name = 'OdooAuthError';
    }
}

class OdooRpc {
    /**
     * @param {{baseUrl: string, db: string, email: string, password: string}} env
     */
    constructor(env) {
        this.baseUrl = env.baseUrl.replace(/\/+$/, '');
        this.db = env.db;
        this.email = env.email;
        this.password = env.password;
        /** @type {Map<string, string>} */
        this.cookies = new Map();
        this._id = 0;
    }

    /** @returns {string} */
    cookieHeader() {
        return [...this.cookies.entries()].map(([name, value]) => `${name}=${value}`).join('; ');
    }

    /** @param {Response} response */
    absorbCookies(response) {
        const setCookies =
            typeof response.headers.getSetCookie === 'function'
                ? response.headers.getSetCookie()
                : [];
        for (const setCookie of setCookies) {
            const [pair] = setCookie.split(';');
            const eq = pair.indexOf('=');
            if (eq <= 0) {
                continue;
            }
            const name = pair.slice(0, eq).trim();
            const value = pair.slice(eq + 1).trim();
            if (!name) {
                continue;
            }
            if (/max-age=0/i.test(setCookie)) {
                this.cookies.delete(name);
            } else {
                this.cookies.set(name, value);
            }
        }
    }

    /**
     * @param {string} route
     * @param {object} params
     * @param {{timeoutMs?: number}} [options]
     */
    async jsonRpc(route, params, options = {}) {
        this._id += 1;
        const body = {
            jsonrpc: '2.0',
            method: 'call',
            params,
            id: this._id,
        };
        const headers = {
            'Content-Type': 'application/json',
            Accept: 'application/json',
        };
        const cookie = this.cookieHeader();
        if (cookie) {
            headers.Cookie = cookie;
        }
        let response;
        try {
            response = await fetch(`${this.baseUrl}${route}`, {
                method: 'POST',
                headers,
                body: JSON.stringify(body),
                redirect: 'manual',
                signal: AbortSignal.timeout(options.timeoutMs || DEFAULT_TIMEOUT_MS),
            });
        } catch (error) {
            throw new OdooRpcError(`Falha de rede em ${route}: ${error.message}`, {
                name: error.name,
            });
        }
        this.absorbCookies(response);
        if (response.status >= 300 && response.status < 400) {
            throw new OdooAuthError(`Sessão inválida/expirada em ${route} (redirect ${response.status}).`, {
                status: response.status,
            });
        }
        if (!response.ok) {
            throw new OdooRpcError(`HTTP ${response.status} em ${route}.`, { status: response.status });
        }
        let payload;
        try {
            payload = await response.json();
        } catch (error) {
            throw new OdooRpcError(`Resposta não-JSON em ${route}: ${error.message}`);
        }
        if (payload.error) {
            const error = payload.error.data || payload.error;
            const message = error.message || payload.error.message || 'Erro JSON-RPC';
            throw new OdooRpcError(String(message).split('\n')[0], {
                code: payload.error.code,
                name: error.name,
            });
        }
        return payload.result;
    }

    /**
     * Autentica e guarda o cookie de sessão.
     * @returns {Promise<{uid: number, name?: string, company_id?: number}>}
     */
    async authenticate() {
        const result = await this.jsonRpc('/web/session/authenticate', {
            db: this.db,
            login: this.email,
            password: this.password,
        });
        if (!result || !result.uid) {
            throw new OdooAuthError(
                `Login recusado para ${this.email} no banco ${this.db}. ` +
                    'Confira ODOO_E2E_EMAIL/ODOO_E2E_PASSWORD e rode o provisionamento.'
            );
        }
        return result;
    }

    /**
     * Sessão atual a partir do cookie guardado.
     * @returns {Promise<number|null>} uid ou null quando expirada
     */
    async currentUid() {
        if (!this.cookies.size) {
            return null;
        }
        try {
            const info = await this.jsonRpc('/web/session/get_session_info', {});
            return info && info.uid ? info.uid : null;
        } catch (error) {
            if (error instanceof OdooAuthError) {
                return null;
            }
            throw error;
        }
    }

    /**
     * @param {string} model
     * @param {string} method
     * @param {any[]} [args]
     * @param {object} [kwargs]
     */
    async callKw(model, method, args = [], kwargs = {}) {
        return this.jsonRpc('/web/dataset/call_kw', { model, method, args, kwargs });
    }

    /**
     * @param {string} model
     * @param {Array} domain
     * @param {string[]} fields
     * @param {{limit?: number, order?: string}} [options]
     */
    async searchRead(model, domain, fields, options = {}) {
        return this.callKw(model, 'search_read', [domain], {
            fields,
            limit: options.limit,
            order: options.order,
        });
    }

    /**
     * @param {string} model
     * @param {number[]} ids
     * @param {string[]} fields
     */
    async read(model, ids, fields) {
        return this.callKw(model, 'read', [ids], { fields });
    }
}

module.exports = { OdooAuthError, OdooRpc, OdooRpcError };

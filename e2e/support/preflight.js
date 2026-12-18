'use strict';

/**
 * Preflight somente-leitura executado ANTES de qualquer venda.
 *
 * Confere, contra dados vivos do Odoo:
 * - identidade e grupos do usuário e2e;
 * - empresa de teste, regime fiscal de homologação e dados fiscais mínimos;
 * - caixa (pos.config) e meio de pagamento;
 * - produto e clientes sintéticos (fixtures);
 * e, contra o snapshot do provisionamento:
 * - destino do middleware (allowlist), com janela máxima de idade.
 *
 * Nenhuma chamada aqui cria, altera ou apaga registro de negócio.
 */

const { assertMiddlewareDestination, EnvironmentError, isValidCnpj } = require('../config/environment');
const { OdooRpc } = require('./odoo-rpc');

const REQUIRED_GROUPS = [
    'base.group_user',
    'point_of_sale.group_pos_user',
    'stock.group_stock_user',
];

const CPF_PARTNER_REF = 'E2E-CPF';
const CNPJ_PARTNER_REF = 'E2E-CNPJ';

function requireSingle(records, description) {
    if (records.length !== 1) {
        throw new EnvironmentError(
            'FIXTURE_NOT_UNIQUE',
            `${description}: esperado exatamente 1 registro, encontrado ${records.length}. ` +
                'Rode o provisionamento (e2e/provisioning/provision_e2e.py) e confira os nomes.'
        );
    }
    return records[0];
}

function digits(value) {
    return String(value || '').replace(/\D/g, '');
}

/**
 * @param {ReturnType<typeof import('../config/environment').loadEnvironment>} env
 */
async function inspectEnvironment(env) {
    assertMiddlewareDestination(env);

    const rpc = new OdooRpc(env);
    const auth = await rpc.authenticate();
    const uid = auth.uid;

    const [user] = await rpc.read('res.users', [uid], [
        'login',
        'name',
        'share',
        'company_id',
        'company_ids',
        'lang',
    ]);
    if (!user) {
        throw new EnvironmentError('USER_NOT_FOUND', `Usuário uid=${uid} não encontrado após login.`);
    }
    if (String(user.login).toLowerCase() !== env.email.toLowerCase()) {
        throw new EnvironmentError(
            'USER_LOGIN_MISMATCH',
            `Login autenticado (${user.login}) difere de ODOO_E2E_EMAIL (${env.email}).`
        );
    }
    if (user.share) {
        throw new EnvironmentError(
            'USER_IS_PORTAL',
            'A conta e2e é portal/externa. Provisione um usuário interno.'
        );
    }
    if (!user.company_id) {
        throw new EnvironmentError('USER_WITHOUT_COMPANY', 'Usuário e2e sem empresa definida.');
    }
    if (String(user.company_id[1]).trim() !== env.company) {
        throw new EnvironmentError(
            'USER_COMPANY_MISMATCH',
            `Empresa do usuário e2e (${user.company_id[1]}) difere de ODOO_E2E_COMPANY (${env.company}).`
        );
    }

    for (const groupXmlId of REQUIRED_GROUPS) {
        const hasGroup = await rpc.callKw('res.users', 'has_group', [[uid], groupXmlId]);
        if (!hasGroup) {
            throw new EnvironmentError(
                'USER_GROUP_MISSING',
                `Usuário e2e sem o grupo ${groupXmlId}. Rode o provisionamento para corrigir os grupos mínimos.`
            );
        }
    }

    const [company] = await rpc.read('res.company', [user.company_id[0]], [
        'name',
        'vat',
        'x_cnpj',
        'x_ie',
        'x_ambiente_fiscal',
        'x_uf_codigo',
        'country_id',
        'state_id',
        'currency_id',
        'phone',
        'x_endereco_linha1',
        'x_endereco_linha2',
    ]);
    if (String(company.name).trim() !== env.company) {
        throw new EnvironmentError(
            'COMPANY_NAME_MISMATCH',
            `Empresa ${company.id} (${company.name}) difere de ODOO_E2E_COMPANY (${env.company}).`
        );
    }
    if (!company.x_ambiente_fiscal) {
        throw new EnvironmentError(
            'COMPANY_FISCAL_ENV_MISSING',
            'Empresa sem x_ambiente_fiscal. Rode o provisionamento para completar os dados fiscais.'
        );
    }
    if (company.x_ambiente_fiscal === 'producao' && !env.allowProduction) {
        throw new EnvironmentError(
            'COMPANY_PRODUCTION_NOT_ALLOWED',
            'Empresa está em produção fiscal. O aceite interrompe antes de qualquer venda; ' +
                'use homologação ou defina ODOO_E2E_ALLOW_PRODUCTION=1 com autorização explícita.'
        );
    }
    const companyCnpj = digits(company.x_cnpj || company.vat);
    if (!isValidCnpj(companyCnpj)) {
        throw new EnvironmentError(
            'COMPANY_CNPJ_INVALID',
            'Empresa de teste sem CNPJ válido em x_cnpj/vat. Rode o provisionamento (fill) ou corrija o cadastro.'
        );
    }
    if (!company.state_id) {
        throw new EnvironmentError(
            'COMPANY_STATE_MISSING',
            'Empresa de teste sem estado (state_id). O payload fiscal usa company.state_id.code.'
        );
    }
    if (!company.country_id) {
        throw new EnvironmentError('COMPANY_COUNTRY_MISSING', 'Empresa de teste sem país definido.');
    }
    const [country] = await rpc.read('res.country', [company.country_id[0]], ['code']);
    if (country.code !== 'BR') {
        throw new EnvironmentError(
            'COMPANY_COUNTRY_NOT_BR',
            `Empresa de teste com país ${country.code}; o fluxo NFC-e exige BR.`
        );
    }
    const [currency] = await rpc.read('res.currency', [company.currency_id[0]], ['name']);
    if (currency.name !== 'BRL') {
        throw new EnvironmentError(
            'COMPANY_CURRENCY_NOT_BRL',
            `Empresa de teste com moeda ${currency.name}; o aceite fiscal exige BRL.`
        );
    }
    if (!company.x_ie || !company.x_endereco_linha1) {
        throw new EnvironmentError(
            'COMPANY_RECEIPT_DATA_MISSING',
            'Empresa sem IE/endereço fiscal para o cupom. Rode o provisionamento para completar os campos vazios.'
        );
    }

    const configs = await rpc.searchRead(
        'pos.config',
        [
            ['name', '=', env.posConfigName],
            ['company_id', '=', company.id],
            ['active', '=', true],
        ],
        ['name', 'company_id', 'payment_method_ids', 'cash_control', 'module_pos_restaurant', 'iface_print_auto'],
        { limit: 2 }
    );
    const config = requireSingle(configs, `caixa "${env.posConfigName}" na empresa ${env.company}`);
    if (config.module_pos_restaurant) {
        throw new EnvironmentError(
            'POS_CONFIG_RESTAURANT',
            'Caixa e2e está com module_pos_restaurant ativo; o roteiro usa o fluxo de varejo. ' +
                'Desative no provisionamento.'
        );
    }
    if (!config.cash_control) {
        throw new EnvironmentError(
            'POS_CONFIG_WITHOUT_CASH_CONTROL',
            'Caixa e2e sem cash control. O roteiro abre o caixa pelo controle de abertura.'
        );
    }

    const paymentMethods = await rpc.searchRead(
        'pos.payment.method',
        [
            ['name', '=', env.paymentMethodName],
            ['company_id', '=', company.id],
            ['active', '=', true],
        ],
        ['name', 'company_id', 'journal_id', 'is_cash_count', 'active'],
        { limit: 2 }
    );
    const paymentMethod = requireSingle(
        paymentMethods,
        `meio de pagamento "${env.paymentMethodName}" na empresa ${env.company}`
    );
    if (!paymentMethod.is_cash_count) {
        throw new EnvironmentError(
            'PAYMENT_METHOD_NOT_CASH',
            `Meio de pagamento "${paymentMethod.name}" não é dinheiro (journal cash).`
        );
    }
    if (!config.payment_method_ids.includes(paymentMethod.id)) {
        throw new EnvironmentError(
            'PAYMENT_METHOD_NOT_IN_CONFIG',
            `Meio de pagamento ${paymentMethod.id} não está no caixa ${config.id}. Rode o provisionamento.`
        );
    }

    const products = await rpc.searchRead(
        'product.product',
        [
            ['default_code', '=', env.productRef],
            ['active', '=', true],
        ],
        [
            'name',
            'default_code',
            'available_in_pos',
            'sale_ok',
            'x_ncm_id',
            'x_cfop',
            'x_origem',
            'x_icms',
            'x_pis',
            'x_cofins',
            'list_price',
        ],
        { limit: 2 }
    );
    const product = requireSingle(products, `produto com referência ${env.productRef}`);
    if (!product.available_in_pos || !product.sale_ok) {
        throw new EnvironmentError(
            'PRODUCT_NOT_SELLABLE',
            `Produto ${env.productRef} precisa de available_in_pos e sale_ok.`
        );
    }
    if (!product.x_ncm_id || !product.x_cfop || !product.x_origem) {
        throw new EnvironmentError(
            'PRODUCT_FISCAL_FIELDS_MISSING',
            `Produto ${env.productRef} sem NCM/CFOP/origem; o payload fiscal ficaria incompleto.`
        );
    }

    const partners = await rpc.searchRead(
        'res.partner',
        [['ref', 'in', [CPF_PARTNER_REF, CNPJ_PARTNER_REF]]],
        ['name', 'ref', 'vat'],
        { limit: 5 }
    );
    if (partners.length !== 2) {
        throw new EnvironmentError(
            'PARTNER_FIXTURES_INCOMPLETE',
            `Esperados 2 clientes sintéticos (${CPF_PARTNER_REF}, ${CNPJ_PARTNER_REF}); encontrados ${partners.length}. ` +
                'Rode o provisionamento.'
        );
    }
    const partnerByRef = Object.fromEntries(partners.map((partner) => [partner.ref, partner]));
    for (const [ref, expectedDocument, label] of [
        [CPF_PARTNER_REF, env.cpf, 'CPF'],
        [CNPJ_PARTNER_REF, env.cnpj, 'CNPJ'],
    ]) {
        const partner = partnerByRef[ref];
        if (!partner) {
            throw new EnvironmentError(
                'PARTNER_FIXTURE_MISSING',
                `Cliente sintético ${ref} não encontrado. Rode o provisionamento.`
            );
        }
        if (digits(partner.vat) !== expectedDocument) {
            throw new EnvironmentError(
                'PARTNER_DOCUMENT_MISMATCH',
                `Cliente ${ref} com ${label} diferente do configurado no runner.`
            );
        }
    }

    return {
        uid,
        user: {
            id: uid,
            login: user.login,
            name: user.name,
            lang: user.lang,
        },
        company: {
            id: company.id,
            name: company.name,
            fiscalEnvironment: company.x_ambiente_fiscal,
            state: company.state_id[1],
            countryCode: country.code,
            currency: currency.name,
            cnpjDigits: companyCnpj.length,
        },
        config: {
            id: config.id,
            name: config.name,
            cashControl: config.cash_control,
            printAuto: config.iface_print_auto,
            paymentMethodIds: config.payment_method_ids,
        },
        paymentMethod: {
            id: paymentMethod.id,
            name: paymentMethod.name,
            journal: paymentMethod.journal_id ? paymentMethod.journal_id[1] : null,
        },
        product: {
            id: product.id,
            name: product.name,
            reference: product.default_code,
            listPrice: product.list_price,
            ncm: product.x_ncm_id[1],
            cfop: product.x_cfop,
            icms: product.x_icms,
        },
        partners: {
            cpf: { id: partnerByRef[CPF_PARTNER_REF].id, ref: CPF_PARTNER_REF },
            cnpj: { id: partnerByRef[CNPJ_PARTNER_REF].id, ref: CNPJ_PARTNER_REF },
        },
        middleware: {
            origin: new URL(env.middlewareUrl).origin,
            host: new URL(env.middlewareUrl).host,
            provisionedAt: env.provisionedAt,
        },
    };
}

/** @param {Awaited<ReturnType<typeof inspectEnvironment>>} inspection */
function describeInspection(inspection) {
    return {
        user: { id: inspection.user.id, login: inspection.user.login, lang: inspection.user.lang },
        company: inspection.company,
        config: inspection.config,
        paymentMethod: inspection.paymentMethod,
        product: inspection.product,
        middleware: inspection.middleware,
    };
}

module.exports = {
    CPF_PARTNER_REF,
    CNPJ_PARTNER_REF,
    REQUIRED_GROUPS,
    describeInspection,
    inspectEnvironment,
};

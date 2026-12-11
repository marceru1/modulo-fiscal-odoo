/**
 * Teste unitário (Node puro, sem Odoo) das features da TicketScreen do POS:
 *
 *   - filtro-pedidos-pagos-pos: chips de tipo de pagamento, search field
 *     "Valor" e label "Data / Hora".
 *   - pago-vendas-do-dia: janela do dia no domain/busca (DEC-001/DEC-003).
 *   - pago-vendas-semana-produto: search field "Produto" e a antiga janela da
 *     semana corrente (DEC-002).
 *   - pedido-na-notinha (DEC-001/DEC-002): janela fixa dos últimos 10 dias
 *     (`[hoje−9 00:00, amanhã 00:00)` local, half-open) no domain/lista/
 *     seleção e search field "Pedido" (match server-side + cache offline).
 *
 * O Odoo não roda localmente, então este teste:
 *   1. Lê static/src/js/filtro_pedidos.js e extrai o objeto literal passado a
 *      patch(TicketScreen.prototype, {...}).
 *   2. Monta esse objeto com um protótipo mockado que faz o papel de `super`
 *      (Object.setPrototypeOf) — assim `super._getSearchFields()` e
 *      `super.getFilteredOrderList()` resolvem para os mocks da base.
 *   3. Executa os métodos com um `this` mockado e valida o contrato da spec.
 *
 * As dependências importadas pelo patch (_t, DateTime, parseUTCString,
 * fuzzyLookup, ConnectionLostError) são injetadas na extração: o luxon vem do
 * build vendorizado do próprio Odoo (addons/web/static/lib/luxon/luxon.js),
 * então a conversão de fuso é a real.
 *
 * Rodar: node meu_modulo_fiscal/tests/test_filtro_pedidos.js
 */
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const MODULE_ROOT = path.join(__dirname, "..");
const JS_PATH = path.join(MODULE_ROOT, "static", "src", "js", "filtro_pedidos.js");
// O addons do Odoo pode não estar ao lado do módulo (worktrees do Orca ficam
// em ~/orca/workspaces/my_addons/<slug>). Ordem: ODOO_ADDONS explícito →
// layout da árvore principal (../../addons) → instalação padrão do Mac.
const LUXON_REL = path.join("web", "static", "lib", "luxon", "luxon.js");
const LUXON_CANDIDATOS = [
    process.env.ODOO_ADDONS && path.join(process.env.ODOO_ADDONS, LUXON_REL),
    path.join(MODULE_ROOT, "..", "..", "addons", LUXON_REL),
    path.join(process.env.HOME || "", "Desktop", "odoo-18.0", "addons", LUXON_REL),
].filter(Boolean);
const LUXON_PATH = LUXON_CANDIDATOS.find((p) => fs.existsSync(p));
assert(LUXON_PATH, `luxon.js não encontrado; tentei: ${LUXON_CANDIDATOS.join(", ")}`);

const source = fs.readFileSync(JS_PATH, "utf8");

// Constantes de módulo usadas dentro do patch: lidas do próprio arquivo para
// o teste não repetir (e não divergir de) o valor real.
function lerConstante(nome) {
    const m = source.match(new RegExp(`const ${nome} = (\\d+);`));
    assert(m, `constante ${nome} não encontrada em filtro_pedidos.js`);
    return Number(m[1]);
}
const PAGINA = lerConstante("PAGINA");
const LIMIAR_SCROLL = lerConstante("LIMIAR_SCROLL");
const ESPERA_OFFLINE = lerConstante("ESPERA_OFFLINE");

// ── Luxon vendorizado do Odoo (mesmo build que o browser carrega) ─────────
const luxonSrc = fs.readFileSync(LUXON_PATH, "utf8");
const { DateTime } = new Function(`${luxonSrc}\nreturn luxon;`)();

// ── Extração do objeto literal passado a patch() ──────────────────────────
// Balanceia chaves/parênteses/colchetes ignorando o conteúdo de strings,
// para não capturar cedo caso apareça um `}` literal dentro de uma string.
function extractBalanced(src, openIdx) {
    const openers = "{([";
    const closers = "})]";
    let depth = 0;
    let quote = null;
    for (let i = openIdx; i < src.length; i++) {
        const ch = src[i];
        if (quote) {
            if (ch === "\\") {
                i++;
            } else if (ch === quote) {
                quote = null;
            }
            continue;
        }
        if (ch === '"' || ch === "'" || ch === "`") {
            quote = ch;
            continue;
        }
        if (openers.includes(ch)) {
            depth++;
        } else if (closers.includes(ch)) {
            depth--;
            if (depth === 0) {
                return src.slice(openIdx, i + 1);
            }
        }
    }
    throw new Error("Objeto do patch não balanceado em filtro_pedidos.js");
}

const PATCH_MARKER = "patch(TicketScreen.prototype,";
const markerIdx = source.indexOf(PATCH_MARKER);
assert(markerIdx !== -1, `Não encontrou "${PATCH_MARKER}" em filtro_pedidos.js`);
const objLiteral = extractBalanced(source, source.indexOf("{", markerIdx));

// ── Dependências injetadas (free variables do arquivo) ────────────────────
// `_t` identidade: o contrato importa, não a tradução.
const _t = (s) => s;

// Relógio controlável: "hoje" é sempre o dia em que `agora` aponta. Os testes
// de rollover trocam a data e reconstroem o objeto do patch.
function carregarPatch(agora) {
    const DateTimeFake = { now: () => agora };
    // Hooks do Owl usados no setup do patch: registram o callback, que o
    // teste dispara manualmente (onMounted/onPatched).
    const hooks = { mounted: [], patched: [] };
    const onMounted = (fn) => hooks.mounted.push(fn);
    const onPatched = (fn) => hooks.patched.push(fn);
    // useRef do Owl: o teste injeta o "nó" manualmente (não há DOM).
    const useRef = () => ({ el: null });
    const parseUTCString = (s) => DateTime.fromFormat(s, "yyyy-MM-dd HH:mm:ss", { zone: "utc" });
    // fuzzyLookup do core (@web/core/utils/search): substring case-insensitive
    // sobre o repr de cada pedido, preservando a ordem recebida.
    const fuzzyLookup = (term, orders, repr) => {
        const needle = String(term).toLowerCase();
        return orders.filter((o) => String(repr(o)).toLowerCase().includes(needle));
    };
    class ConnectionLostError extends Error {}
    const obj = new Function(
        "_t",
        "DateTime",
        "parseUTCString",
        "fuzzyLookup",
        "ConnectionLostError",
        "PAGINA",
        "LIMIAR_SCROLL",
        "ESPERA_OFFLINE",
        "onMounted",
        "onPatched",
        "useRef",
        `return (${objLiteral});`
    )(
        _t,
        DateTimeFake,
        parseUTCString,
        fuzzyLookup,
        ConnectionLostError,
        PAGINA,
        LIMIAR_SCROLL,
        ESPERA_OFFLINE,
        onMounted,
        onPatched,
        useRef
    );
    obj.__ConnectionLostError = ConnectionLostError;
    obj.__hooks = hooks;
    return obj;
}

// ── Mock da base (o que `super` enxerga) ──────────────────────────────────
const DATE_BASE = {
    repr: (order) => order.date_order,
    displayName: "Date",
    modelField: "date_order",
    formatSearch: (searchTerm) => searchTerm,
};

const baseMock = {
    setup() {
        this.__superSetupCalled = true;
        // Mesmo shape do estado do core (ticket_screen.js:73-81).
        this.state = {
            page: 1,
            nbrPage: 1,
            filter: null,
            search: { searchTerm: "", fieldName: "RECEIPT_NUMBER" },
        };
        this.pos.ticketScreenState = { offsetByDomain: {}, totalCount: 0 };
    },
    _getSearchFields() {
        return {
            TRACKING_NUMBER: { repr: (o) => o.tracking_number, displayName: "Order Number", modelField: "tracking_number" },
            RECEIPT_NUMBER: { repr: (o) => o.pos_reference, displayName: "Receipt Number", modelField: "pos_reference" },
            DATE: { ...DATE_BASE },
        };
    },
    _computeSyncedOrdersDomain() {
        const { fieldName, searchTerm } = this.state.search;
        if (!searchTerm) {
            return [];
        }
        const field = this._getSearchFields()[fieldName];
        if (field && field.modelField) {
            const term = field.formatSearch ? field.formatSearch(searchTerm) : searchTerm;
            return [[field.modelField, "ilike", `%${term}%`]];
        }
        return [];
    },
    getFilteredOrderList() {
        this.__superOrderListCalled = true;
        return this.__baseOrders;
    },
    async _fetchSyncedOrders() {
        this.__superFetchCalled = true;
    },
    async onSearch(search) {
        this.__superSearchCalled = true;
        this.state.search = search;
        this.state.page = 1;
    },
    onClickOrder(order) {
        this.__superClickCalled = true;
        this.__clickedOrder = order;
    },
    getSelectedOrder() {
        return this.__selectedOrder || null;
    },
};

// ── Helpers ───────────────────────────────────────────────────────────────
const formatCurrency = (v) => "R$ " + v.toFixed(2).replace(".", ",");

// 13/11/2026, 10:00 em Manaus (UTC-4) — o "agora" default dos testes.
const AGORA = DateTime.fromISO("2026-11-13T10:00:00", { zone: "America/Manaus" });

function makeOrder(
    id,
    methodIds,
    {
        total = 10,
        dateOrder = "2026-11-13 14:30:00",
        name = "POS/0001",
        // Uma linha com produto é o shape real de pos.order no POS; testes
        // específicos do campo Produto passam `lines` próprio.
        lines = [{ product_id: { display_name: "Produto Padrão", name: "Produto Padrão" } }],
    } = {}
) {
    return {
        id,
        name,
        // O branch SYNCED do core filtra por finalized && uiState.displayed.
        finalized: true,
        uiState: { displayed: true },
        // repr do campo RECEIPT_NUMBER no core.
        pos_reference: name,
        payment_ids: methodIds.map((mid) => ({ payment_method_id: { id: mid, name: "PM" + mid } })),
        get_total_with_tax: () => total,
        date_order: dateOrder,
        lines,
    };
}

function makeThis({ activeIds = [], filter = "SYNCED", searchTerm = "", fieldName = "RECEIPT_NUMBER", patchObj } = {}) {
    const obj = patchObj || carregarPatch(AGORA);
    Object.setPrototypeOf(obj, baseMock);
    // `this` precisa enxergar os helpers do próprio patch (janela do dia etc.)
    // e, via patch → baseMock, o `super`. Object.create mantém essa cadeia.
    const ctx = Object.create(obj);
    Object.assign(ctx, {
        state: {
            filter,
            page: 1,
            search: { searchTerm, fieldName },
            activePaymentMethodIds: new Set(activeIds),
            pagoOrdenacaoAsc: false,
        },
        env: { utils: { formatCurrency } },
        pos: {
            models: {
                "pos.payment.method": {
                    getAll: () => [
                        { id: 1, name: "Dinheiro" },
                        { id: 2, name: "Pix" },
                        { id: 3, name: "Cartão" },
                    ],
                },
                "pos.order": {
                    getAll: () => ctx.__baseOrders,
                    // O patch no SYNCED lê a coleção direto (o core fatiaria
                    // por página) — a coleção de teste é a mesma lista.
                    filter: (fn) => ctx.__baseOrders.filter(fn),
                    get: (id) => ctx.__baseOrders.find((o) => o.id === id),
                },
            },
            ticketScreenState: { offsetByDomain: {}, totalCount: 0 },
            config: { id: 1 },
            data: {
                call: async () => ({ ordersInfo: [], totalCount: 0 }),
                read: async () => [],
                network: { offline: false },
            },
        },
        __baseOrders: [],
        __modelOrders: [],
        __patch: obj,
        // Estado que o setup do patch criaria (métodos são chamados direto
        // nos testes de unidade, sem passar pelo ciclo de vida do Owl).
        _pagoCarregando: false,
        _pagoDominioEsgotado: null,
        _pagoOfflineAte: null,
        _pagoGeracao: 0,
        _pagoOffsets: new Map(),
        _pagoOrdersRef: { el: null },
    });
    return ctx;
}

// Janela dos últimos 10 dias de 13/11/2026 em Manaus (UTC-4):
// início = 04/11 00:00 local → 04/11 04:00 UTC; fim = 14/11 00:00 local
// (amanhã) → 14/11 04:00 UTC. Half-open: o início entra, o fim não.
const INICIO_UTC = "2026-11-04 04:00:00";
const FIM_UTC = "2026-11-14 04:00:00";

// ── Grupo A: _getSearchFields() ───────────────────────────────────────────

// A1: campo AMOUNT adicionado, client-side only (modelField null)
{
    const ctx = makeThis();
    const fields = ctx.__patch._getSearchFields.call(ctx);
    assert(fields.AMOUNT, "AMOUNT deve existir em _getSearchFields()");
    assert.strictEqual(fields.AMOUNT.modelField, null, "AMOUNT.modelField deve ser null (sem query backend)");
    assert.strictEqual(fields.AMOUNT.displayName, "Valor", "AMOUNT.displayName deve ser 'Valor'");
    console.log("✓ A1: AMOUNT adicionado com modelField: null");
}

// A2: repr de AMOUNT usa formatCurrency(get_total_with_tax())
{
    const ctx = makeThis();
    const fields = ctx.__patch._getSearchFields.call(ctx);
    assert.strictEqual(
        fields.AMOUNT.repr(makeOrder(1, [2], { total: 85.5 })),
        "R$ 85,50",
        "AMOUNT.repr deve formatar o total com formatCurrency"
    );
    console.log("✓ A2: AMOUNT.repr formata o total");
}

// A3: DATE mantém modelField/formatSearch (é o que faz a busca por hora
//     chegar ao backend) e ganha o label "Data / Hora"
{
    const ctx = makeThis();
    const fields = ctx.__patch._getSearchFields.call(ctx);
    assert.strictEqual(fields.DATE.displayName, "Data / Hora", "DATE.displayName deve ser 'Data / Hora'");
    assert.strictEqual(fields.DATE.modelField, "date_order", "DATE.modelField deve continuar 'date_order'");
    assert.strictEqual(typeof fields.DATE.formatSearch, "function", "DATE.formatSearch deve ser preservado");
    console.log("✓ A3: DATE vira 'Data / Hora' sem perder modelField/formatSearch");
}

// A4: campos da base são preservados (super é chamado, não substituído)
{
    const ctx = makeThis();
    const fields = ctx.__patch._getSearchFields.call(ctx);
    assert.strictEqual(fields.TRACKING_NUMBER.modelField, "tracking_number", "TRACKING_NUMBER intacto");
    assert.strictEqual(fields.RECEIPT_NUMBER.modelField, "pos_reference", "RECEIPT_NUMBER intacto");
    console.log("✓ A4: campos da base preservados");
}

// A5: AMOUNT/PRODUTO/PEDIDO entram depois dos campos do core — o SearchBar
//     usa a ordem de inserção
{
    const ctx = makeThis();
    const fields = ctx.__patch._getSearchFields.call(ctx);
    const keys = Object.keys(fields);
    assert.deepStrictEqual(
        keys.slice(-3),
        ["AMOUNT", "PRODUTO", "PEDIDO"],
        "AMOUNT, PRODUTO e PEDIDO devem fechar o dropdown"
    );
    console.log("✓ A5: AMOUNT/PRODUTO/PEDIDO são as últimas chaves do dropdown");
}

// ── Grupo B: getAvailablePaymentMethods() ─────────────────────────────────
{
    const ctx = makeThis();
    const methods = ctx.__patch.getAvailablePaymentMethods.call(ctx);
    assert.deepStrictEqual(
        methods.map((m) => m.name),
        ["Dinheiro", "Pix", "Cartão"],
        "getAvailablePaymentMethods deve refletir pos.models['pos.payment.method'].getAll()"
    );
    console.log("✓ B1: getAvailablePaymentMethods retorna os métodos da sessão");
}

// ── Grupo C: onTogglePaymentChip() ────────────────────────────────────────
{
    const ctx = makeThis();
    ctx.__patch.onTogglePaymentChip.call(ctx, 2);
    assert(ctx.state.activePaymentMethodIds.has(2), "chip ausente deve ser adicionado");
    console.log("✓ C1: toggle adiciona chip");
}
{
    const ctx = makeThis({ activeIds: [2] });
    ctx.__patch.onTogglePaymentChip.call(ctx, 2);
    assert(!ctx.state.activePaymentMethodIds.has(2), "chip presente deve ser removido");
    console.log("✓ C2: toggle remove chip ativo");
}

// ── Grupo D: getFilteredOrderList() — chips + janela do dia ───────────────
{
    const ctx = makeThis();
    ctx.__baseOrders = [makeOrder(1, [1]), makeOrder(2, [2])];
    const result = ctx.__patch.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(result.map((o) => o.id), [1, 2], "mesmo date_order/nome → ordem estável do cache");
    assert(!ctx.__superOrderListCalled, "no SYNCED o slice de página do core é substituído");
    console.log("✓ D1: SYNCED compõe a lista sem o slice do core");
}
{
    const ctx = makeThis({ activeIds: [2] });
    ctx.__baseOrders = [makeOrder(1, [1]), makeOrder(2, [2]), makeOrder(3, [3])];
    const result = ctx.__patch.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(result.map((o) => o.id), [2], "só o pedido com Pix deve sobrar");
    console.log("✓ D2: chip Pix filtra a lista");
}
{
    const mixed = makeOrder(9, [1, 2]);
    for (const chip of [1, 2]) {
        const ctx = makeThis({ activeIds: [chip] });
        ctx.__baseOrders = [mixed, makeOrder(3, [3])];
        const result = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.deepStrictEqual(result.map((o) => o.id), [9], `pedido misto deve aparecer no chip ${chip}`);
    }
    console.log("✓ D3: pedido misto aparece em ambos os chips");
}
{
    const ctx = makeThis({ activeIds: [1, 3] });
    ctx.__baseOrders = [makeOrder(1, [1]), makeOrder(2, [2]), makeOrder(3, [3])];
    const result = ctx.__patch.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(result.map((o) => o.id), [1, 3], "dois chips = união");
    console.log("✓ D4: dois chips → união (OR)");
}
{
    const ctx = makeThis({ activeIds: [2] });
    ctx.__baseOrders = [makeOrder(1, []), makeOrder(2, [2])];
    const result = ctx.__patch.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(result.map((o) => o.id), [2], "pedido sem pagamento não deve passar");
    console.log("✓ D5: pedido sem payment_ids é excluído");
}
{
    const ctx = makeThis({ activeIds: [2], filter: "ACTIVE_ORDERS" });
    ctx.__baseOrders = [makeOrder(1, [1]), makeOrder(2, [2])];
    const result = ctx.__patch.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(result.map((o) => o.id), [1, 2], "fora de SYNCED não deve filtrar");
    console.log("✓ D6: filtro de chips só vale no tab Pago (SYNCED)");
}
{
    const ctx = makeThis({ activeIds: [2] });
    ctx.__baseOrders = [makeOrder(2, [2]), makeOrder(5, [1])];
    const result = ctx.__patch.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(result.map((o) => o.id), [2], "AND entre super e chips");
    console.log("✓ D7: chip é AND com os demais filtros");
}

// D8: pedido fora dos 10 dias que veio do cache (super devolveu) não aparece.
//     date_order é UTC e a janela é local (Manaus, UTC-4):
//     03:59:59 UTC de 04/11 ainda é 03/11 23:59 local → fora;
//     04:00 UTC de 04/11 é 04/11 00:00 local (primeiro dia) → dentro;
//     03:59:59 UTC de 14/11 é 13/11 23:59 local (hoje) → dentro;
//     04:00 UTC de 14/11 é 14/11 00:00 local (amanhã) → fora (half-open).
{
    const ctx = makeThis();
    ctx.__baseOrders = [
        makeOrder(1, [1], { dateOrder: "2026-11-04 03:59:59" }), // 03/11 23:59 local (dia 11 atrás)
        makeOrder(2, [1], { dateOrder: "2026-11-04 04:00:00" }), // 04/11 00:00 local (primeiro dia)
        makeOrder(3, [1], { dateOrder: "2026-11-14 03:59:59" }), // 13/11 23:59 local (hoje)
        makeOrder(4, [1], { dateOrder: "2026-11-14 04:00:00" }), // 14/11 00:00 local (amanhã)
    ];
    const result = ctx.__patch.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(
        result.map((o) => o.id),
        [3, 2],
        "só os últimos 10 dias locais (hoje−9 00:00 até amanhã 00:00) aparecem"
    );
    console.log("✓ D8: lista exibe só os últimos 10 dias (half-open)");
}

// D8b: a compra de dez dias atrás (segunda passada incluída) continua
//      alcançável no sábado — a dor que a feature resolve (cliente volta dias
//      depois pedindo a notinha).
{
    const sabado = carregarPatch(DateTime.fromISO("2026-11-14T09:00:00", { zone: "America/Manaus" }));
    const ctx = makeThis({ patchObj: sabado });
    // Sábado 14/11: janela = 05/11 00:00 local → 15/11 00:00 local.
    ctx.__baseOrders = [
        makeOrder(1, [1], { dateOrder: "2026-11-03 14:00:00", name: "POS/0001" }), // 03/11 10:00 local (fora)
        makeOrder(2, [1], { dateOrder: "2026-11-09 14:00:00", name: "POS/0002" }), // 09/11 10:00 local (dentro)
        makeOrder(3, [1], { dateOrder: "2026-11-14 13:00:00", name: "POS/0003" }), // sábado 09:00 local
    ];
    const result = sabado.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(
        result.map((o) => o.id),
        [3, 2],
        "venda de 5 dias atrás aparece junto com a de hoje; a de 11 dias atrás não"
    );
    console.log("✓ D8b: venda de até 10 dias atrás continua alcançável");
}

// D9: fora do SYNCED a janela de 10 dias NÃO é aplicada (demais tabs intactos)
{
    const ctx = makeThis({ filter: "ACTIVE_ORDERS" });
    ctx.__baseOrders = [makeOrder(1, [1], { dateOrder: "2026-11-02 14:00:00" })];
    const result = ctx.__patch.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(result.map((o) => o.id), [1], "outros tabs mantêm a lista do core");
    console.log("✓ D9: janela de 10 dias só no tab Pago (SYNCED)");
}

// ── Grupo E: _computeSyncedOrdersDomain() — janela de 10 dias ─────────────
{
    const ctx = makeThis();
    const domain = ctx.__patch._computeSyncedOrdersDomain.call(ctx);
    assert.deepStrictEqual(
        domain,
        [
            ["config_id", "=", 1],
            ["date_order", ">=", INICIO_UTC],
            ["date_order", "<", FIM_UTC],
        ],
        "sem termo de busca: loja + janela dos últimos 10 dias em UTC"
    );
    console.log("✓ E1: domain sem busca = loja + janela de 10 dias local→UTC");
}

// E2: termo SÓ com data no campo DATE é match client-side — o ilike do core
// compara a data UTC e perde vendas do fim do dia local.
{
    const ctx = makeThis({ searchTerm: "2026-11-13", fieldName: "DATE" });
    const domain = ctx.__patch._computeSyncedOrdersDomain.call(ctx);
    assert.deepStrictEqual(
        domain,
        [
            ["config_id", "=", 1],
            ["date_order", ">=", INICIO_UTC],
            ["date_order", "<", FIM_UTC],
        ],
        "data pura não pode ir como ilike UTC ao backend"
    );
    console.log("✓ E2: busca por data pura fica no cliente (sem ilike UTC)");
}

// E2b: termo com hora mantém o ilike do core (conversão UTC do formatSearch)
{
    const ctx = makeThis({ searchTerm: "21:30", fieldName: "DATE" });
    const domain = ctx.__patch._computeSyncedOrdersDomain.call(ctx);
    // O valor do ilike vem do formatSearch do core (aqui o mock é identidade;
    // em produção ele converte a hora para um timestamp UTC). O contrato
    // testado é: termo com hora continua indo ao backend.
    assert.deepStrictEqual(domain.slice(0, 2), [
        ["config_id", "=", 1],
        ["date_order", "ilike", "%21:30%"],
    ]);
    assert.strictEqual(domain[2][0], "date_order");
    console.log("✓ E2b: busca por hora continua no backend");
}

// E3: busca por recibo (pos_reference) + janela
{
    const ctx = makeThis({ searchTerm: "POS/0007", fieldName: "RECEIPT_NUMBER" });
    const domain = ctx.__patch._computeSyncedOrdersDomain.call(ctx);
    assert.deepStrictEqual(domain, [
        ["config_id", "=", 1],
        ["pos_reference", "ilike", "%POS/0007%"],
        ["date_order", ">=", INICIO_UTC],
        ["date_order", "<", FIM_UTC],
    ]);
    console.log("✓ E3: busca por recibo continua restrita aos 10 dias");
}

// E4: busca por VALOR (AMOUNT, modelField null) não gera query — só a janela
{
    const ctx = makeThis({ searchTerm: "85,50", fieldName: "AMOUNT" });
    const domain = ctx.__patch._computeSyncedOrdersDomain.call(ctx);
    assert.deepStrictEqual(domain, [
        ["config_id", "=", 1],
        ["date_order", ">=", INICIO_UTC],
        ["date_order", "<", FIM_UTC],
    ]);
    console.log("✓ E4: busca por valor é client-side (só a janela vai ao backend)");
}

// E5: busca por portador do cartão (CARDHOLDER_NAME) + janela
{
    const ctx = makeThis({ searchTerm: "JOAO", fieldName: "CARDHOLDER_NAME" });
    // o mock da base não tem o campo; injeta o do core (payment_ids.cardholder_name)
    const original = ctx.__patch._getSearchFields;
    ctx.__patch._getSearchFields = function () {
        const fields = original.call(this);
        fields.CARDHOLDER_NAME = {
            repr: (o) => o.cardholder_name,
            displayName: "Cardholder Name",
            modelField: "payment_ids.cardholder_name",
        };
        return fields;
    };
    const domain = ctx.__patch._computeSyncedOrdersDomain.call(ctx);
    ctx.__patch._getSearchFields = original;
    assert.deepStrictEqual(domain, [
        ["config_id", "=", 1],
        ["payment_ids.cardholder_name", "ilike", "%JOAO%"],
        ["date_order", ">=", INICIO_UTC],
        ["date_order", "<", FIM_UTC],
    ]);
    console.log("✓ E5: busca por portador continua restrita aos 10 dias");
}

// E6: fora do SYNCED o domain não ganha janela (chamado só no SYNCED, mas a
//     guarda evita efeito colateral se algum outro fluxo chamar)
{
    const ctx = makeThis({ filter: "ACTIVE_ORDERS" });
    const domain = ctx.__patch._computeSyncedOrdersDomain.call(ctx);
    assert.deepStrictEqual(domain, []);
    console.log("✓ E6: janela só no tab Pago");
}

// ── Grupo F: rollover de dia (DEC-001) ────────────────────────────────────
// A janela desliza a cada virada de dia: hoje−9..amanhã. Um pedido que estava
// no 1º dia da janela sai dela quando o dia vira (sem timer — o próximo
// render/fetch recalcula).
{
    // Domingo 15/11 → segunda 16/11, 00:05 local.
    const segunda = DateTime.fromISO("2026-11-16T00:05:00", { zone: "America/Manaus" });
    const patchSegunda = carregarPatch(segunda);
    const ctx = makeThis({ patchObj: patchSegunda });
    ctx.__baseOrders = [
        // 06/11 10:00 local: era o 1º dia da janela no domingo, saiu na segunda.
        makeOrder(1, [1], { dateOrder: "2026-11-06 14:00:00" }),
        makeOrder(2, [1], { dateOrder: "2026-11-16 04:30:00" }), // segunda 00:30 local
    ];
    const result = patchSegunda.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(
        result.map((o) => o.id),
        [2],
        "virada do dia: o pedido do 1º dia da janela anterior sai"
    );

    const domain = patchSegunda._computeSyncedOrdersDomain.call(ctx);
    assert.strictEqual(domain[1][2], "2026-11-07 04:00:00", "início desliza para hoje−9 (07/11 local)");
    assert.strictEqual(domain[2][2], "2026-11-17 04:00:00", "fim desliza para amanhã (17/11 local)");
    console.log("✓ F1: rollover do dia recalcula a janela de 10 dias");
}

// F2: a chave do domain (offsetByDomain) muda a cada virada de dia — o offset
//     reinicia de graça. Dentro do MESMO dia (manhã→tarde) a janela não muda.
{
    const manha = carregarPatch(DateTime.fromISO("2026-11-13T08:00:00", { zone: "America/Manaus" }));
    const tarde = carregarPatch(DateTime.fromISO("2026-11-13T18:00:00", { zone: "America/Manaus" }));
    const amanha = carregarPatch(DateTime.fromISO("2026-11-14T00:05:00", { zone: "America/Manaus" }));
    const chaveManha = JSON.stringify(manha._computeSyncedOrdersDomain.call(makeThis({ patchObj: manha })));
    const chaveTarde = JSON.stringify(tarde._computeSyncedOrdersDomain.call(makeThis({ patchObj: tarde })));
    const chaveAmanha = JSON.stringify(amanha._computeSyncedOrdersDomain.call(makeThis({ patchObj: amanha })));
    assert.strictEqual(chaveTarde, chaveManha, "mesmo dia mantém a janela (offset não reinicia)");
    assert.notStrictEqual(chaveAmanha, chaveManha, "a virada do dia precisa mudar a chave do domínio");
    console.log("✓ F2: chave do domínio muda na virada do dia (offset reinicia)");
}

// F3: janela que atravessa o ano (dezembro → janeiro).
{
    const virada = carregarPatch(DateTime.fromISO("2027-01-01T10:00:00", { zone: "America/Manaus" }));
    const ctx = makeThis({ patchObj: virada });
    // 01/01/2027: janela = 23/12/2026 00:00 local → 02/01/2027 00:00 local.
    ctx.__baseOrders = [
        makeOrder(1, [1], { dateOrder: "2026-12-23 03:59:59" }), // 22/12 23:59 local (dia 11 atrás)
        makeOrder(2, [1], { dateOrder: "2026-12-23 04:00:00" }), // 23/12 00:00 local (1º dia)
        makeOrder(3, [1], { dateOrder: "2027-01-02 03:59:59" }), // 01/01 23:59 local (hoje)
        makeOrder(4, [1], { dateOrder: "2027-01-02 04:00:00" }), // 02/01 00:00 local (amanhã)
    ];
    const result = virada.getFilteredOrderList.call(ctx);
    assert.deepStrictEqual(
        result.map((o) => o.id),
        [3, 2],
        "a janela que cruza o ano inclui 23/12 até 01/01"
    );

    const domain = virada._computeSyncedOrdersDomain.call(ctx);
    assert.strictEqual(domain[1][2], "2026-12-23 04:00:00", "início da janela ainda em dezembro");
    assert.strictEqual(domain[2][2], "2027-01-02 04:00:00", "fim da janela já em janeiro");
    console.log("✓ F3: janela de dezembro→janeiro calculada corretamente");
}

// ── Grupo G: setup() ──────────────────────────────────────────────────────
{
    const ctx = makeThis();
    ctx.__patch.setup.call(ctx);
    assert(ctx.__superSetupCalled, "setup() deve chamar super.setup()");
    assert(ctx.state.activePaymentMethodIds instanceof Set, "activePaymentMethodIds deve ser um Set");
    assert.strictEqual(ctx.state.activePaymentMethodIds.size, 0, "Set deve começar vazio");
    assert.strictEqual(ctx._pagoCarregando, false, "flag de fetch começa limpa");
    assert.strictEqual(ctx._pagoDominioEsgotado, null, "nenhum domínio esgotado no início");
    console.log("✓ G1: setup() inicializa chips e controle do scroll");
}

// ── Helpers do scroll ─────────────────────────────────────────────────────
/** N pedidos do dia 13/11 (12:00..12:59), com name/date únicos. */
function pedidosDoDia(qtd) {
    return Array.from({ length: qtd }, (_, i) =>
        makeOrder(i + 1, [1], {
            dateOrder: `2026-11-13 12:${String(i).padStart(2, "0")}:00`,
            name: `POS/${String(i + 1).padStart(4, "0")}`,
        })
    );
}

/** "Perto do fim": scrollTop + clientHeight >= scrollHeight - 300. */
const PERTO_DO_FIM = { target: { scrollTop: 700, clientHeight: 300, scrollHeight: 1000 } };
const LONGE_DO_FIM = { target: { scrollTop: 0, clientHeight: 300, scrollHeight: 2000 } };

/** pos.data.call que devolve a página pedida da lista fake. */
function comFetch(ctx) {
    ctx.__chamadas = [];
    ctx.pos.data.call = async (modelo, metodo, args, kwargs) => {
        ctx.__chamadas.push({ modelo, metodo, kwargs });
        const inicio = kwargs.offset;
        const pagina = ctx.__baseOrders.slice(inicio, inicio + kwargs.limit);
        return {
            ordersInfo: pagina.map((o) => [o.id, o.date_order]),
            totalCount: ctx.__baseOrders.length,
        };
    };
    ctx.pos.data.read = async () => [];
    return ctx;
}

// ── Grupo H: corte incremental (DEC-005) ──────────────────────────────────
{
    const ctx = makeThis();
    ctx.__baseOrders = pedidosDoDia(45);
    assert.strictEqual(
        ctx.__patch.getFilteredOrderList.call(ctx).length,
        30,
        "primeiro bloco = 30 (não a lista inteira)"
    );
    ctx.state.page = 2;
    assert.strictEqual(
        ctx.__patch.getFilteredOrderList.call(ctx).length,
        45,
        "segundo bloco = +30 (45 no total)"
    );
    ctx.state.page = 3;
    assert.strictEqual(
        ctx.__patch.getFilteredOrderList.call(ctx).length,
        45,
        "não passa do total do domínio"
    );
    console.log("✓ H1: lista cresce em blocos de 30, sem passar do total");
}

// ── Grupo I: scroll e fetch (DEC-004/DEC-005) ─────────────────────────────
(async () => {
    // I1: primeiro fetch (offset 0, limit 30, domain com a janela do dia) e
    //     scroll perto do fim busca o próximo bloco
    {
        const ctx = comFetch(makeThis());
        ctx.__baseOrders = pedidosDoDia(45);

        await ctx.__patch._fetchSyncedOrders.call(ctx);
        assert.strictEqual(ctx.__chamadas.length, 1, "primeiro fetch");
        const primeira = ctx.__chamadas[0].kwargs;
        assert.strictEqual(primeira.limit, 30, "fetch do core: 30 por vez");
        assert.strictEqual(primeira.offset, 0, "primeiro offset é 0");
        assert.deepStrictEqual(
            primeira.domain,
            ctx.__patch._computeSyncedOrdersDomain.call(ctx),
            "o fetch usa o domain com a janela do dia"
        );
        assert.strictEqual(ctx.state.page, 1, "primeiro bloco visível");

        await ctx.__patch.onPagoScroll.call(ctx, PERTO_DO_FIM);
        assert.strictEqual(ctx.__chamadas.length, 2, "scroll perto do fim busca mais 30");
        assert.strictEqual(ctx.__chamadas[1].kwargs.offset, 30, "offset avança em 30");
        assert.strictEqual(ctx.state.page, 2, "a lista cresce um bloco");
        assert.strictEqual(ctx.__patch.getFilteredOrderList.call(ctx).length, 45);
        console.log("✓ I1: scroll infinito busca +30 e a lista cresce");
    }

    // I2: longe do fim não busca
    {
        const ctx = comFetch(makeThis());
        ctx.__baseOrders = pedidosDoDia(45);
        await ctx.__patch._fetchSyncedOrders.call(ctx);
        await ctx.__patch.onPagoScroll.call(ctx, LONGE_DO_FIM);
        assert.strictEqual(ctx.__chamadas.length, 1, "longe do fim não busca");
        console.log("✓ I2: fetch só perto do fim");
    }

    // I3: já há fetch em andamento → não dispara outro
    {
        const ctx = comFetch(makeThis());
        ctx.__baseOrders = pedidosDoDia(45);
        ctx._pagoCarregando = true;
        await ctx.__patch.onPagoScroll.call(ctx, PERTO_DO_FIM);
        assert.strictEqual(ctx.__chamadas.length, 0, "não duplica fetch concorrente");
        ctx._pagoCarregando = false;
        console.log("✓ I3: guarda de fetch concorrente");
    }

    // I4: domínio já esgotado → não busca de novo
    {
        const ctx = comFetch(makeThis());
        ctx.__baseOrders = pedidosDoDia(3);
        await ctx.__patch._fetchSyncedOrders.call(ctx);
        assert.strictEqual(
            ctx._pagoDominioEsgotado,
            ctx.__patch._pagoChaveDoDominio.call(ctx),
            "esgotado marcado com a chave (domínio + ordenação)"
        );
        await ctx.__patch.onPagoScroll.call(ctx, PERTO_DO_FIM);
        assert.strictEqual(ctx.__chamadas.length, 1, "total alcançado → para de buscar");
        console.log("✓ I4: para quando o total do domínio foi alcançado");
    }

    // I5: offline (ConnectionLostError) → para quieto no cache, sem erro
    {
        const ctx = comFetch(makeThis());
        ctx.__baseOrders = pedidosDoDia(45);
        await ctx.__patch._fetchSyncedOrders.call(ctx);
        const offsetAntes = JSON.stringify([...ctx._pagoOffsets.entries()]);
        const paginaAntes = ctx.state.page;

        ctx.pos.data.call = async () => {
            throw new ctx.__patch.__ConnectionLostError("sem rede");
        };
        await assert.doesNotReject(
            ctx.__patch.onPagoScroll.call(ctx, PERTO_DO_FIM),
            "perda de conexão não pode virar erro na tela"
        );
        assert.strictEqual(ctx._pagoCarregando, false, "flag de loading limpa");
        assert.strictEqual(JSON.stringify([...ctx._pagoOffsets.entries()]), offsetAntes, "offset não avança offline");
        assert(ctx._pagoOfflineAte > Date.now(), "janela de silêncio ativa (sem rajada de RPCs)");
        assert.strictEqual(ctx.state.page, paginaAntes, "lista fica estável");
        assert.strictEqual(ctx.__patch.getFilteredOrderList.call(ctx).length, 30, "mostra o que já estava carregado");
        console.log("✓ I5: offline para silenciosamente, lista estável");
    }

    // I6: erro que NÃO é de conexão continua visível (não engolimos bug)
    {
        const ctx = comFetch(makeThis());
        ctx.pos.data.call = async () => {
            throw new Error("boom");
        };
        await assert.rejects(
            ctx.__patch._fetchSyncedOrders.call(ctx),
            /boom/,
            "erro real não pode ser silenciado"
        );
        console.log("✓ I6: erro não-offline propaga");
    }

    // I7: fora do SYNCED o scroll não busca nada
    {
        const ctx = comFetch(makeThis({ filter: "ACTIVE_ORDERS" }));
        ctx.__baseOrders = pedidosDoDia(45);
        await ctx.__patch.onPagoScroll.call(ctx, PERTO_DO_FIM);
        assert.strictEqual(ctx.__chamadas.length, 0, "scroll só vale no tab Pago");
        console.log("✓ I7: scroll sem efeito nos demais tabs");
    }

    // I8: a leitura de pedidos fora do cache acontece ANTES do offset avançar
    {
        const ctx = comFetch(makeThis());
        ctx.__baseOrders = []; // nada em cache
        ctx.pos.data.call = async () => ({
            ordersInfo: [[777, "2026-11-13 12:00:00"]],
            totalCount: 1,
        });
        let lidos = null;
        ctx.pos.data.read = async (modelo, ids) => {
            lidos = ids;
            return [];
        };
        await ctx.__patch._fetchSyncedOrders.call(ctx);
        assert.deepStrictEqual(lidos, [777], "pedido novo é lido do servidor");
        console.log("✓ I8: pedidos fora do cache são lidos");
    }

    // ── Grupo J: toggle "Mais próximas" / "Mais antigas" (DEC-006) ────────
    // J1: default = mais próximas (desc) e o servidor pagina por date_order
    // desc — coerente com a ordenação local (create_date do core desalinha
    // pedidos offline sincronizados depois).
    {
        const ctx = comFetch(makeThis());
        ctx.__baseOrders = pedidosDoDia(45);
        ctx.__patch.setup.call(ctx); // estado inicial real
        ctx.state.filter = "SYNCED";

        await ctx.__patch._fetchSyncedOrders.call(ctx);
        assert.strictEqual(ctx.state.pagoOrdenacaoAsc, false, "default é desc");
        assert.strictEqual(ctx.__chamadas[0].kwargs.order, "date_order desc", "ordem explícita ao servidor");

        const lista = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.strictEqual(lista[0].id, 45, "a venda mais recente vem primeiro");
        console.log("✓ J1: default desc (date_order desc no servidor)");
    }

    // J2: asc ordena crescente no cliente (e desempata por name asc)
    {
        const ctx = makeThis();
        ctx.state.pagoOrdenacaoAsc = true;
        ctx.__baseOrders = [
            makeOrder(2, [1], { dateOrder: "2026-11-13 12:10:00", name: "POS/0002" }),
            makeOrder(1, [1], { dateOrder: "2026-11-13 12:10:00", name: "POS/0001" }),
            makeOrder(3, [1], { dateOrder: "2026-11-13 12:20:00", name: "POS/0003" }),
        ];
        const lista = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.deepStrictEqual(lista.map((o) => o.id), [1, 2, 3], "data asc e, no empate, nome asc");
        console.log("✓ J2: asc ordena crescente no cliente");
    }

    // J3: trocar a ordenação zera offset/página e refaz o fetch com order asc
    {
        const ctx = comFetch(makeThis());
        ctx.__patch.setup.call(ctx);
        ctx.state.filter = "SYNCED";
        ctx.__baseOrders = pedidosDoDia(45);

        await ctx.__patch._fetchSyncedOrders.call(ctx); // offset 0 → 30
        await ctx.__patch.onPagoScroll.call(ctx, PERTO_DO_FIM); // 30 → 45 (esgotado)
        const chave = ctx.__patch._pagoChaveDoDominio.call(ctx);
        assert.strictEqual(ctx._pagoOffsets.get(chave), 45);
        assert.strictEqual(ctx.state.page, 2);

        await ctx.__patch.setPagoOrdenacao.call(ctx, true);

        const ultimo = ctx.__chamadas[ctx.__chamadas.length - 1].kwargs;
        assert.strictEqual(ultimo.order, "date_order asc", "fetch passa a pedir asc ao servidor");
        assert.strictEqual(ultimo.offset, 0, "offset do domínio reiniciado");
        assert.strictEqual(ctx.state.page, 1, "lista recomeça no primeiro bloco");
        assert.strictEqual(ctx._pagoDominioEsgotado, null, "flag de esgotado limpa");
        assert.strictEqual(
            ctx._pagoOffsets.get(ctx.__patch._pagoChaveDoDominio.call(ctx)),
            30,
            "a nova ordem recomeça do primeiro bloco"
        );
        const lista = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.strictEqual(lista[0].id, 1, "a venda mais antiga vem primeiro");
        console.log("✓ J3: troca de ordenação reinicia o carregamento (DEC-006)");
    }

    // J4: clicar na ordenação já ativa não refaz fetch (nem reordena a janela)
    {
        const ctx = comFetch(makeThis());
        ctx.__patch.setup.call(ctx);
        ctx.state.filter = "SYNCED";
        ctx.__baseOrders = pedidosDoDia(10);
        await ctx.__patch.setPagoOrdenacao.call(ctx, false); // já é false
        assert.strictEqual(ctx.__chamadas.length, 0, "sem fetch redundante");
        console.log("✓ J4: toggle idempotente");
    }

    // J5: em asc o scroll continua paginando do início do dia, sem repetir
    {
        const ctx = comFetch(makeThis());
        ctx.__patch.setup.call(ctx);
        ctx.state.filter = "SYNCED";
        ctx.state.pagoOrdenacaoAsc = true;
        ctx.__baseOrders = pedidosDoDia(45);

        await ctx.__patch._fetchSyncedOrders.call(ctx);
        await ctx.__patch.onPagoScroll.call(ctx, PERTO_DO_FIM);

        assert.deepStrictEqual(
            ctx.__chamadas.map((c) => c.kwargs.offset),
            [0, 30],
            "asc pagina a partir do início do dia"
        );
        assert(
            ctx.__chamadas.every((c) => c.kwargs.order === "date_order asc"),
            "todas as páginas pedem asc"
        );
        const ids = ctx.__patch.getFilteredOrderList.call(ctx).map((o) => o.id);
        assert.strictEqual(ids.length, 45, "nada repetido nem pulado");
        assert.strictEqual(new Set(ids).size, 45, "ids únicos");
        console.log("✓ J5: scroll em asc continua correto");
    }

    // J6: chips e toggle combinam
    {
        const ctx = makeThis();
        ctx.state.pagoOrdenacaoAsc = true;
        ctx.state.activePaymentMethodIds = new Set([2]);
        ctx.__baseOrders = [
            makeOrder(1, [2], { dateOrder: "2026-11-13 12:10:00" }),
            makeOrder(2, [1], { dateOrder: "2026-11-13 12:05:00" }),
            makeOrder(3, [2], { dateOrder: "2026-11-13 12:20:00" }),
        ];
        const lista = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.deepStrictEqual(lista.map((o) => o.id), [1, 3], "chip Pix + ordem asc");
        console.log("✓ J6: chips + toggle combinam");
    }

    // J7: busca respeita a ordenação escolhida
    {
        const ctx = makeThis({ searchTerm: "POS/000", fieldName: "RECEIPT_NUMBER" });
        ctx.state.pagoOrdenacaoAsc = true;
        ctx.__baseOrders = pedidosDoDia(3);
        const lista = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.deepStrictEqual(lista.map((o) => o.id), [1, 2, 3], "busca mantém a ordem asc");
        console.log("✓ J7: busca respeita a ordenação");
    }

    // J8: trocar a ordenação offline mantém a lista e não levanta
    {
        const ctx = comFetch(makeThis());
        ctx.__patch.setup.call(ctx);
        ctx.state.filter = "SYNCED";
        ctx.__baseOrders = pedidosDoDia(45);
        await ctx.__patch._fetchSyncedOrders.call(ctx);
        await ctx.__patch.onPagoScroll.call(ctx, PERTO_DO_FIM); // 45 carregados
        assert.strictEqual(ctx.state.page, 2);

        ctx.pos.data.call = async () => {
            throw new ctx.__patch.__ConnectionLostError("sem rede");
        };
        await assert.doesNotReject(
            ctx.__patch.setPagoOrdenacao.call(ctx, true),
            "offline não pode virar erro ao trocar a ordem"
        );
        assert.strictEqual(ctx.state.pagoOrdenacaoAsc, true, "estado do toggle aplicado");
        assert.strictEqual(ctx.state.page, 2, "página visível preservada offline");
        assert.strictEqual(
            ctx.__patch.getFilteredOrderList.call(ctx).length,
            45,
            "a lista não encolhe offline (só reordena)"
        );
        console.log("✓ J8: toggle offline mantém a lista, sem erro");
    }

    // ── Grupo K: isolamento, concorrência, auto-preenchimento, seleção ────
    // K1: fora do SYNCED o fetch é o do core (paginação explícita dos outros
    //     tabs não pode ser sobrescrita nem ter erro silenciado)
    {
        const ctx = makeThis({ filter: "ACTIVE_ORDERS" });
        ctx.state.page = 2;
        await ctx.__patch._fetchSyncedOrders.call(ctx);
        assert(ctx.__superFetchCalled, "delega ao core fora do tab Pago");
        assert.strictEqual(ctx.state.page, 2, "página do core intacta");
        console.log("✓ K1: fetch dos outros tabs delega ao core");
    }

    // K2: resposta de um fetch que perdeu a corrida é descartada
    {
        const ctx = comFetch(makeThis());
        ctx.state.filter = "SYNCED";
        ctx.__baseOrders = pedidosDoDia(30);
        const pendentes = [];
        ctx.pos.data.call = () =>
            new Promise((resolve) => {
                pendentes.push(resolve);
            });

        const antigo = ctx.__patch._fetchSyncedOrders.call(ctx); // geração 1
        const novo = ctx.__patch._fetchSyncedOrders.call(ctx); // geração 2
        pendentes[1]({ ordersInfo: pedidosDoDia(30).map((o) => [o.id, o.date_order]), totalCount: 30 });
        await novo;
        pendentes[0]({ ordersInfo: [], totalCount: 999 }); // resposta obsoleta
        await antigo;

        assert.strictEqual(
            ctx.pos.ticketScreenState.totalCount,
            30,
            "a resposta antiga não sobrescreve o total do domínio novo"
        );
        assert.strictEqual(ctx.state.page, 1);
        console.log("✓ K2: resposta obsoleta descartada (sem buraco no offset)");
    }

    // K3: lista que não rola é completada automaticamente (não há evento de
    //     scroll para puxar o resto do dia)
    {
        const ctx = comFetch(makeThis());
        ctx.__patch.setup.call(ctx);
        ctx.state.filter = "SYNCED";
        ctx.__baseOrders = pedidosDoDia(45);
        ctx.pos.ticketScreenState.totalCount = 45;
        ctx._pagoOrdersRef.el = { scrollTop: 0, scrollHeight: 300, clientHeight: 300 };
        ctx.__patch._pagoPreencherLista.call(ctx);
        await new Promise((resolve) => setTimeout(resolve, 0));
        assert.strictEqual(ctx.__chamadas.length, 1, "sem rolagem → busca o próximo bloco");
        console.log("✓ K3: auto-preenchimento quando a lista não rola");
    }

    // K3b: com rolagem disponível (ou total já coberto) não busca sozinho
    {
        const ctx = comFetch(makeThis());
        ctx.__patch.setup.call(ctx);
        ctx.state.filter = "SYNCED";
        ctx.pos.ticketScreenState.totalCount = 45;

        ctx._pagoOrdersRef.el = { scrollTop: 0, scrollHeight: 5000, clientHeight: 300 };
        ctx.__patch._pagoPreencherLista.call(ctx);
        assert.strictEqual(ctx.__chamadas.length, 0, "há rolagem → o operador puxa pelo scroll");

        ctx._pagoOrdersRef.el = { scrollTop: 0, scrollHeight: 300, clientHeight: 300 };
        ctx.state.page = 2; // 60 >= 45: tudo já coberto
        ctx.__patch._pagoPreencherLista.call(ctx);
        assert.strictEqual(ctx.__chamadas.length, 0, "total coberto → não busca");
        console.log("✓ K3b: auto-preenchimento não dispara à toa");
    }

    // K4: pedido fora dos 10 dias não é reimprimível/estornável no tab Pago;
    //     pedido recente (outro dia, dentro da janela) é.
    {
        const foraDaJanela = makeOrder(1, [1], { dateOrder: "2026-11-03 14:00:00" }); // 03/11 10:00 local
        const recente = makeOrder(2, [1], { dateOrder: "2026-11-09 14:00:00" }); // 09/11 10:00 local
        const hoje = makeOrder(3, [1], { dateOrder: "2026-11-13 14:00:00" });

        const ctx = makeThis();
        ctx.__selectedOrder = foraDaJanela;
        assert.strictEqual(
            ctx.__patch.getSelectedOrder.call(ctx),
            null,
            "pedido fora dos 10 dias não fica selecionado no Pago"
        );

        ctx.__selectedOrder = recente;
        assert.strictEqual(
            ctx.__patch.getSelectedOrder.call(ctx),
            recente,
            "pedido de outro dia dentro da janela é selecionável"
        );

        ctx.__selectedOrder = hoje;
        assert.strictEqual(ctx.__patch.getSelectedOrder.call(ctx), hoje);

        ctx.state.filter = "ACTIVE_ORDERS";
        ctx.__selectedOrder = foraDaJanela;
        assert.strictEqual(
            ctx.__patch.getSelectedOrder.call(ctx),
            foraDaJanela,
            "outros tabs mantêm a seleção do core"
        );
        console.log("✓ K4: seleção fora dos 10 dias bloqueada só no Pago");
    }

    // K5: entrar de novo na tela recomeça do offset 0 (o mapa de offsets é da
    //     instância, não da sessão do POS)
    {
        const primeira = comFetch(makeThis());
        primeira.__patch.setup.call(primeira);
        primeira.state.filter = "SYNCED";
        primeira.__baseOrders = pedidosDoDia(45);
        await primeira.__patch._fetchSyncedOrders.call(primeira);
        await primeira.__patch.onPagoScroll.call(primeira, PERTO_DO_FIM);
        assert.strictEqual(primeira.state.page, 2);

        const segunda = comFetch(makeThis());
        segunda.__patch.setup.call(segunda);
        segunda.state.filter = "SYNCED";
        segunda.__baseOrders = pedidosDoDia(45);
        await segunda.__patch._fetchSyncedOrders.call(segunda);
        assert.strictEqual(segunda.__chamadas[0].kwargs.offset, 0, "nova instância começa do zero");
        assert.strictEqual(segunda.state.page, 1);
        console.log("✓ K5: reentrada na tela não herda offset antigo");
    }

    // K6: voltar para "Mais próximas" também recomeça (offset zerado)
    {
        const ctx = comFetch(makeThis());
        ctx.__patch.setup.call(ctx);
        ctx.state.filter = "SYNCED";
        ctx.__baseOrders = pedidosDoDia(45);
        await ctx.__patch.setPagoOrdenacao.call(ctx, true);
        await ctx.__patch.setPagoOrdenacao.call(ctx, false);
        const ultimo = ctx.__chamadas[ctx.__chamadas.length - 1].kwargs;
        assert.strictEqual(ultimo.offset, 0, "volta para desc recomeça do primeiro bloco");
        assert.strictEqual(ultimo.order, "date_order desc");
        console.log("✓ K6: toggle de volta recomeça a lista");
    }

    // K7: clique em linha fora dos 10 dias (sobra do cache) não seleciona — o
    //     core quebraria em getSelectedOrder().get_orderlines()
    {
        const foraDaJanela = makeOrder(1, [1], { dateOrder: "2026-11-03 14:00:00" }); // 03/11 10:00 local
        const recente = makeOrder(2, [1], { dateOrder: "2026-11-09 14:00:00" }); // 09/11 10:00 local

        const ctx = makeThis();
        ctx.__patch.onClickOrder.call(ctx, foraDaJanela);
        assert(!ctx.__superClickCalled, "pedido fora dos 10 dias não é selecionado no Pago");

        ctx.__patch.onClickOrder.call(ctx, recente);
        assert(ctx.__superClickCalled, "pedido dentro da janela segue o fluxo do core");
        assert.strictEqual(ctx.__clickedOrder, recente);

        ctx.state.filter = "ACTIVE_ORDERS";
        ctx.__superClickCalled = false;
        ctx.__patch.onClickOrder.call(ctx, foraDaJanela);
        assert(ctx.__superClickCalled, "outros tabs mantêm o clique do core");
        console.log("✓ K7: clique fora dos 10 dias ignorado só no Pago");
    }

    // K8: busca nova zera o offset do domínio (campo DATE só com data repete
    //     o domain da listagem sem busca)
    {
        const ctx = makeThis();
        ctx.state.filter = "SYNCED";
        ctx._pagoOffsets.set("qualquer", 60);
        ctx._pagoDominioEsgotado = "qualquer";
        await ctx.__patch.onSearch.call(ctx, { searchTerm: "2026-11-13", fieldName: "DATE" });
        assert(ctx.__superSearchCalled, "segue para o onSearch do core");
        assert.strictEqual(ctx._pagoOffsets.size, 0, "offsets zerados na busca");
        assert.strictEqual(ctx._pagoDominioEsgotado, null, "flag de esgotado limpa");
        console.log("✓ K8: busca reinicia o carregamento");
    }

    // K9: deploy fora de ordem (JS novo + Python antigo) — desc cai para a
    //     ordem do core; asc propaga o erro em vez de paginar errado
    {
        const ctx = comFetch(makeThis());
        ctx.state.filter = "SYNCED";
        ctx.__baseOrders = pedidosDoDia(45);
        let tentativas = [];
        ctx.pos.data.call = async (modelo, metodo, args, kwargs) => {
            tentativas.push(kwargs);
            if (kwargs.order) {
                throw new Error("TypeError: unexpected keyword argument 'order'");
            }
            return { ordersInfo: pedidosDoDia(30).map((o) => [o.id, o.date_order]), totalCount: 45 };
        };
        await ctx.__patch._fetchSyncedOrders.call(ctx);
        assert.strictEqual(tentativas.length, 2, "refaz a chamada sem order");
        assert(!("order" in tentativas[1]), "fallback sem o parâmetro novo");
        console.log("✓ K9: fallback para servidor antigo na ordem padrão");
    }

    // K9b: em "Mais antigas" o fallback não é aceito (paginar desc com lista
    //      asc criaria buracos) — o erro sobe
    {
        const ctx = comFetch(makeThis());
        ctx.state.filter = "SYNCED";
        ctx.state.pagoOrdenacaoAsc = true;
        ctx.pos.data.call = async () => {
            throw new Error("TypeError: unexpected keyword argument 'order'");
        };
        await assert.rejects(ctx.__patch._fetchSyncedOrders.call(ctx), /unexpected keyword/);
        console.log("✓ K9b: asc propaga o erro de deploy");
    }

    // ── Grupo L: busca por PRODUTO (DEC-002) ──────────────────────────────
    // L1: campo Produto declarado com o modelField relacional que o core
    //     injeta no domain (ticket_screen.js:688-692) e label em pt-BR
    {
        const ctx = makeThis();
        const fields = ctx.__patch._getSearchFields.call(ctx);
        assert(fields.PRODUTO, "PRODUTO deve existir em _getSearchFields()");
        assert.strictEqual(
            fields.PRODUTO.modelField,
            "lines.product_id.display_name",
            "PRODUTO.modelField precisa ser searchable (ilike server-side)"
        );
        assert.strictEqual(fields.PRODUTO.displayName, "Produto", "PRODUTO.displayName em pt-BR");
        console.log("✓ L1: PRODUTO usa modelField relacional das linhas");
    }

    // L2: repr junta o display_name dos produtos das linhas (é o que o
    //     fuzzyLookup compara contra o termo digitado)
    {
        const ctx = makeThis();
        const fields = ctx.__patch._getSearchFields.call(ctx);
        const order = makeOrder(1, [1], {
            lines: [
                { product_id: { display_name: "Coca-Cola 2L", name: "Coca-Cola" } },
                { product_id: { display_name: "Pão Francês", name: "Pão Francês" } },
            ],
        });
        assert.strictEqual(
            fields.PRODUTO.repr(order),
            "Coca-Cola 2L Pão Francês",
            "repr = display_name de cada linha, unido por espaço"
        );
        console.log("✓ L2: PRODUTO.repr junta os produtos das linhas");
    }

    // L3: linhas sem produto não quebram o repr (filtros internos podem
    //     deixar product_id null / lista vazia)
    {
        const ctx = makeThis();
        const fields = ctx.__patch._getSearchFields.call(ctx);
        assert.strictEqual(fields.PRODUTO.repr(makeOrder(1, [1], { lines: [] })), "");
        assert.strictEqual(
            fields.PRODUTO.repr(
                makeOrder(2, [1], {
                    lines: [
                        { product_id: null },
                        { product_id: { display_name: "Sabão em Pó", name: "Sabão" } },
                    ],
                })
            ),
            "Sabão em Pó",
            "linha sem produto é ignorada"
        );
        console.log("✓ L3: PRODUTO.repr tolera linha sem product_id");
    }

    // L4: sem display_name, cai no name do produto (shapes do dataset do POS)
    {
        const ctx = makeThis();
        const fields = ctx.__patch._getSearchFields.call(ctx);
        const order = makeOrder(1, [1], { lines: [{ product_id: { name: "Arroz 5kg" } }] });
        assert.strictEqual(fields.PRODUTO.repr(order), "Arroz 5kg");
        console.log("✓ L4: PRODUTO.repr usa name quando falta display_name");
    }

    // L5: termo no campo Produto gera ilike server-side + a janela da semana
    //     (config_id + ilike + janela = o domain completo do fetch)
    {
        const ctx = makeThis({ searchTerm: "Coca", fieldName: "PRODUTO" });
        const domain = ctx.__patch._computeSyncedOrdersDomain.call(ctx);
        assert.deepStrictEqual(domain, [
            ["config_id", "=", 1],
            ["lines.product_id.display_name", "ilike", "%Coca%"],
            ["date_order", ">=", INICIO_UTC],
            ["date_order", "<", FIM_UTC],
        ]);
        console.log("✓ L5: busca por produto = ilike nas linhas + janela de 10 dias");
    }

    // L6: com o termo Produto ativo, a lista exibida filtra pelo repr (mesma
    //     semântica do servidor) e mantém a janela
    {
        const ctx = makeThis({ searchTerm: "coca", fieldName: "PRODUTO" });
        ctx.__baseOrders = [
            makeOrder(1, [1], {
                dateOrder: "2026-11-09 14:00:00",
                lines: [{ product_id: { display_name: "Coca-Cola 2L" } }],
            }),
            makeOrder(2, [1], {
                dateOrder: "2026-11-13 14:00:00",
                lines: [{ product_id: { display_name: "Pão Francês" } }],
            }),
            // fora dos 10 dias: nem entra, mesmo tendo o produto
            makeOrder(3, [1], {
                dateOrder: "2026-11-02 14:00:00",
                lines: [{ product_id: { display_name: "Coca-Cola 2L" } }],
            }),
        ];
        const lista = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.deepStrictEqual(lista.map((o) => o.id), [1], "só a notinha da janela que contém o produto");
        console.log("✓ L6: lista filtrada por produto dentro dos 10 dias");
    }

    // L7: trocar o campo de busca mantém o offset isolado por domínio — a
    //     chave (domain, ordenação) muda, então o próximo fetch recomeça
    {
        const ctx = comFetch(makeThis());
        ctx.__patch.setup.call(ctx);
        ctx.state.filter = "SYNCED";
        ctx.__baseOrders = pedidosDoDia(45);
        await ctx.__patch._fetchSyncedOrders.call(ctx); // offset 0 → 30
        const chaveLista = ctx.__patch._pagoChaveDoDominio.call(ctx);

        ctx.state.search = { searchTerm: "Coca", fieldName: "PRODUTO" };
        await ctx.__patch._fetchSyncedOrders.call(ctx);

        const ultimo = ctx.__chamadas[ctx.__chamadas.length - 1].kwargs;
        assert.strictEqual(ultimo.offset, 0, "termo de produto recomeça do offset 0");
        assert(
            ctx._pagoOffsets.get(chaveLista) === 30,
            "o offset da listagem sem busca fica preservado na sua própria chave"
        );
        console.log("✓ L7: busca por produto reinicia o offset do seu domínio");
    }

    // L8: pedido SEM a propriedade `lines` não pode derrubar o fuzzyLookup
    //     (review fix-list): o repr é defensivo.
    {
        const ctx = makeThis({ searchTerm: "coca", fieldName: "PRODUTO" });
        const fields = ctx.__patch._getSearchFields.call(ctx);

        const semLines = makeOrder(1, [1]);
        delete semLines.lines;
        assert.strictEqual(fields.PRODUTO.repr(semLines), "", "repr sem lines = string vazia");

        ctx.__baseOrders = [semLines, makeOrder(2, [1], {
            lines: [{ product_id: { display_name: "Coca-Cola 2L" } }],
        })];
        let lista;
        assert.doesNotThrow(() => {
            lista = ctx.__patch.getFilteredOrderList.call(ctx);
        }, "busca por produto não pode quebrar em pedido sem lines");
        assert.deepStrictEqual(lista.map((o) => o.id), [2], "o pedido sem lines simplesmente não casa");
        console.log("✓ L8: repr do PRODUTO tolera pedido sem `lines`");
    }

    // ── Grupo M: busca por PEDIDO (DEC-002) ───────────────────────────────
    // O número impresso na notinha é o pos_reference — o campo `name` do
    // backend é o "Order Ref" da sequência do caixa (ex.: "teste/0294"), NÃO
    // o número. Fontes:
    //   - addons/point_of_sale/models/pos_order.py:95-99 — no create do sync
    //     o `name` do frontend é DESCARTADO e vira `pos_reference`;
    //   - pos_order.py:523 — `name` recebe `config.sequence_id._next()`;
    //   - addons/.../pos_order.js:274 — o recibo imprime `pos_reference`
    //     (export_for_printing → name);
    //   - ticket_screen.xml:53 — a coluna exibe `order.pos_reference`.
    // Como no frontend o campo é `pos_reference` (e não `name`), o modelField
    // server-side é `pos_reference` (searchable, indexado); o repr local usa o
    // MESMO texto da coluna (mesma regra do campo Produto).
    // M1: campo declarado com o modelField correto e label pt-BR
    {
        const ctx = makeThis();
        const fields = ctx.__patch._getSearchFields.call(ctx);
        assert(fields.PEDIDO, "PEDIDO deve existir em _getSearchFields()");
        assert.strictEqual(
            fields.PEDIDO.modelField,
            "pos_reference",
            "PEDIDO.modelField deve apontar para pos_reference (o número impresso)"
        );
        assert.strictEqual(fields.PEDIDO.displayName, "Pedido", "PEDIDO.displayName em pt-BR");
        console.log("✓ M1: PEDIDO usa modelField pos_reference");
    }

    // M2: repr = pos_reference (mesmo texto da coluna/notinha); defensivo
    //     para registros sem pos_reference (cai no name)
    {
        const ctx = makeThis();
        const fields = ctx.__patch._getSearchFields.call(ctx);
        const pedido = makeOrder(1, [1], { name: "Pedido 00087-067-0004" });
        pedido.pos_reference = "Pedido 00087-067-0004";
        assert.strictEqual(fields.PEDIDO.repr(pedido), "Pedido 00087-067-0004");

        const semRef = makeOrder(2, [1], { name: "teste/0294" });
        semRef.pos_reference = null;
        assert.strictEqual(fields.PEDIDO.repr(semRef), "teste/0294", "fallback no name");
        console.log("✓ M2: PEDIDO.repr = texto da coluna");
    }

    // M3: termo INTEGRAL casa a venda (match local pelo mesmo texto da coluna)
    {
        const ctx = makeThis({ searchTerm: "00087-067-0004", fieldName: "PEDIDO" });
        const alvo = makeOrder(1, [1], { name: "Pedido 00087-067-0004" });
        alvo.pos_reference = "Pedido 00087-067-0004";
        const outro = makeOrder(2, [1], { name: "Pedido 00087-067-0001" });
        outro.pos_reference = "Pedido 00087-067-0001";
        ctx.__baseOrders = [alvo, outro];
        const lista = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.deepStrictEqual(lista.map((o) => o.id), [1], "só a venda do número digitado");
        console.log("✓ M3: busca pelo número integral acha a venda");
    }

    // M4: SUFIXO casa (operador digita só os 4 dígitos finais)
    {
        const ctx = makeThis({ searchTerm: "0004", fieldName: "PEDIDO" });
        const alvo = makeOrder(1, [1], { name: "Pedido 00087-067-0004" });
        alvo.pos_reference = "Pedido 00087-067-0004";
        const outro = makeOrder(2, [1], { name: "Pedido 00087-067-0001" });
        outro.pos_reference = "Pedido 00087-067-0001";
        ctx.__baseOrders = [alvo, outro];
        const lista = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.deepStrictEqual(lista.map((o) => o.id), [1], "sufixo casa pelo fim do número");
        console.log("✓ M4: busca pelo sufixo acha a venda");
    }

    // M5: termo PEDIDO gera ilike server-side (pos_reference) + a janela de
    //     10 dias — o servidor alcança a janela inteira, não só o cache
    {
        const ctx = makeThis({ searchTerm: "0004", fieldName: "PEDIDO" });
        const domain = ctx.__patch._computeSyncedOrdersDomain.call(ctx);
        assert.deepStrictEqual(domain, [
            ["config_id", "=", 1],
            ["pos_reference", "ilike", "%0004%"],
            ["date_order", ">=", INICIO_UTC],
            ["date_order", "<", FIM_UTC],
        ]);
        console.log("✓ M5: busca por pedido = ilike em pos_reference + janela");
    }

    // M6: offline a busca usa o cache já carregado, sem erro (mesma semântica
    //     do campo Valor); o termo novo reordena/filtra o que está em memória
    {
        const ctx = comFetch(makeThis({ searchTerm: "0004", fieldName: "PEDIDO" }));
        ctx.state.filter = "SYNCED";
        const alvo = makeOrder(1, [1], { name: "Pedido 00087-067-0004" });
        alvo.pos_reference = "Pedido 00087-067-0004";
        const outro = makeOrder(2, [1], { name: "Pedido 00087-067-0001" });
        outro.pos_reference = "Pedido 00087-067-0001";
        ctx.__baseOrders = [alvo, outro];

        ctx.pos.data.call = async () => {
            throw new ctx.__patch.__ConnectionLostError("sem rede");
        };
        await assert.doesNotReject(
            ctx.__patch._fetchSyncedOrders.call(ctx),
            "offline não pode virar erro na busca por pedido"
        );
        const lista = ctx.__patch.getFilteredOrderList.call(ctx);
        assert.deepStrictEqual(lista.map((o) => o.id), [1], "offline filtra o cache pela mesma semântica");
        console.log("✓ M6: busca por pedido offline usa o cache, sem erro");
    }

    // M7: trocar o campo/termo de busca recomeça o offset do domínio novo
    {
        const ctx = comFetch(makeThis());
        ctx.__patch.setup.call(ctx);
        ctx.state.filter = "SYNCED";
        ctx.__baseOrders = pedidosDoDia(45).map((o) => {
            o.pos_reference = "Pedido 00087-067-" + String(o.id).padStart(4, "0");
            return o;
        });
        await ctx.__patch._fetchSyncedOrders.call(ctx); // offset 0 → 30
        const chaveLista = ctx.__patch._pagoChaveDoDominio.call(ctx);

        ctx.state.search = { searchTerm: "0004", fieldName: "PEDIDO" };
        await ctx.__patch._fetchSyncedOrders.call(ctx);

        const ultimo = ctx.__chamadas[ctx.__chamadas.length - 1].kwargs;
        assert.strictEqual(ultimo.offset, 0, "termo de pedido recomeça do offset 0");
        assert.strictEqual(
            ctx._pagoOffsets.get(chaveLista),
            30,
            "o offset da listagem sem busca fica preservado na sua própria chave"
        );
        console.log("✓ M7: busca por pedido reinicia o offset do seu domínio");
    }

    console.log("\nTodos os testes passaram ✓");
})().catch((error) => {
    console.error(error);
    process.exit(1);
});

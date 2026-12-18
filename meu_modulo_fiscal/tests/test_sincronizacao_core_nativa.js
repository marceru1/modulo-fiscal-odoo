/**
 * Teste unitário (Node puro, sem Odoo) do contrato da sincronização nativa
 * do PDV (lane 03 — spec §1).
 *
 * O Odoo não roda nesta worktree, então o teste trava por LEITURA de fonte o
 * que a migração provou:
 *
 *   1. Os hooks legados aposentados não voltam:
 *      `_order_fields` / `_loader_params*` (Python) e
 *      `export_as_JSON` / `init_from_JSON` (JS) não existem no core 18.0 e
 *      não têm chamador no módulo.
 *   2. Todo campo que o antigo `_order_fields` copiava à mão continua sendo
 *      campo ARMazenado de `pos.order` (é o que `serialize({orm:true})` envia).
 *   3. O contrato de leitura é o nativo: `pos.order` NÃO sobrescreve
 *      `_load_pos_data_fields` (lista vazia = todos os campos) e
 *      `res.company` só faz `.extend(...)` da lista do core.
 *   4. `export_for_printing` permanece — é o contrato do recibo, consumido
 *      pelo core (`pos_store.js:1584` em 18.0).
 *   5. O manifest continua carregando o arquivo de patch do pedido.
 *
 * Rodar: node meu_modulo_fiscal/tests/test_sincronizacao_core_nativa.js
 */
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const MODULE_ROOT = path.join(__dirname, "..");
const MODELS_DIR = path.join(MODULE_ROOT, "models");
const JS_DIR = path.join(MODULE_ROOT, "static", "src", "js");
const MANIFEST_PATH = path.join(MODULE_ROOT, "__manifest__.py");
const EXPORT_DATA_PATH = path.join(JS_DIR, "export_data.js");

// Campos que o legado `_order_fields` sincronizava à mão (retrato do hook
// removido em models/pos_order.py). Hoje a garantia é estrutural: se forem
// campos armazenados de pos.order, o serialize nativo os envia.
const CAMPOS_DO_CONTRATO_FISCAL = [
    "x_cpf_nota",
    "x_cnpj_nota",
    "x_contingencia_payload",
    "x_fiscal_numero",
    "x_fiscal_serie",
    "x_fiscal_status",
    "x_fiscal_chave",
    "x_fiscal_mensagem",
    "x_fiscal_qrcode_url",
    "x_fiscal_qrcode_b64",
    "x_amount_other_value",
    "x_discount_value",
    "x_confirmacao_venda",
    "x_fiscal_offline",
];

function readAll(dir, extension) {
    return fs
        .readdirSync(dir)
        .filter((name) => name.endsWith(extension))
        .map((name) => ({
            name,
            source: fs.readFileSync(path.join(dir, name), "utf8"),
        }));
}

const pythonModels = readAll(MODELS_DIR, ".py");
const jsSources = readAll(JS_DIR, ".js");
const exportData = fs.readFileSync(EXPORT_DATA_PATH, "utf8");
const manifest = fs.readFileSync(MANIFEST_PATH, "utf8");

// ── 1: hooks legados não voltam (módulo) ─────────────────────────────────
{
    const offenders = [];
    for (const { name, source } of pythonModels) {
        if (/^\s*def _order_fields\s*\(/m.test(source)) {
            offenders.push(`${name}: def _order_fields`);
        }
        if (/^\s*def _loader_params\w*\s*\(/m.test(source)) {
            offenders.push(`${name}: def _loader_params*`);
        }
    }
    for (const { name, source } of jsSources) {
        if (/\binit_from_JSON\s*\(/.test(source)) {
            offenders.push(`${name}: init_from_JSON`);
        }
        if (/\bexport_as_JSON\s*\(/.test(source)) {
            offenders.push(`${name}: export_as_JSON`);
        }
    }
    assert.deepStrictEqual(
        offenders,
        [],
        `hooks legados reintroduzidos (não existem no core 18.0): ${offenders.join(", ")}`
    );
    console.log("✓ 1: sem _order_fields/_loader_params/init_from_JSON/export_as_JSON");
}

// ── 2: o contrato fiscal continua coberto por campos armazenados ─────────
{
    // Formato das definições no repo: `x_campo = fields.Char(...)` (com
    // `fields.Float`, `fields.Text`, `fields.Boolean`, `fields.Selection`).
    const definicoes = new Map();
    for (const { name, source } of pythonModels) {
        const re = /^\s{4}(x_\w+)\s*=\s*fields\.(\w+)\(/gm;
        let m;
        while ((m = re.exec(source))) {
            definicoes.set(m[1], { tipo: m[2], arquivo: name });
        }
    }
    const faltando = CAMPOS_DO_CONTRATO_FISCAL.filter((campo) => !definicoes.has(campo));
    assert.deepStrictEqual(faltando, [], `campos do contrato sem definição: ${faltando.join(", ")}`);

    for (const campo of CAMPOS_DO_CONTRATO_FISCAL) {
        const { tipo, arquivo } = definicoes.get(campo);
        assert(
            ["Char", "Text", "Boolean", "Float", "Integer", "Selection"].includes(tipo),
            `${campo} (${arquivo}) precisa ser campo armazenado; achou fields.${tipo}`
        );
    }
    console.log("✓ 2: os 14 campos do contrato fiscal são campos armazenados");
}

// ── 3: leitura relacional nativa preservada ──────────────────────────────
{
    const posOrderSource = pythonModels.find(({ name }) => name === "pos_order.py");
    assert(posOrderSource, "models/pos_order.py não encontrado");
    assert(
        !/def _load_pos_data_fields\s*\(/.test(posOrderSource.source),
        "pos.order não deve declarar lista própria: [] (do mixin) = todos os campos, incluindo x_*"
    );

    const resCompany = pythonModels.find(({ name }) => name === "res_company.py");
    assert(resCompany, "models/res_company.py não encontrado");
    assert(
        /fields\s*=\s*super\(\)\._load_pos_data_fields\(config_id\)/.test(resCompany.source),
        "res.company deve partir da lista do core (preservar campos nativos)"
    );
    assert(
        /fields\.extend\(/.test(resCompany.source),
        "res.company deve ACRESCENTAR os x_* com extend, nunca substituir a lista nativa"
    );
    console.log("✓ 3: pos.order lê todos os campos; res.company só acrescenta");
}

// ── 4: export_for_printing permanece (consumidor real no core) ───────────
{
    assert(
        /\bexport_for_printing\s*\(/.test(exportData),
        "export_for_printing é o contrato do recibo (pos_store.js:1584); não remover"
    );
    assert(
        /export_for_printing\s*\(\)\s*\{\s*\n\s*const result = super\.export_for_printing/.test(
            exportData
        ),
        "o recibo deve continuar estendendo o core via super.export_for_printing"
    );
    assert(
        /get taxTotals\s*\(/.test(exportData),
        "o getter taxTotals aplica acréscimo/desconto no total e no saldo"
    );
    console.log("✓ 4: export_for_printing e taxTotals preservados");
}

// ── 5: o patch do pedido continua no bundle do PDV ───────────────────────
{
    const start = manifest.indexOf("'point_of_sale._assets_pos'");
    const end = manifest.indexOf("'web.assets_web'");
    assert(start !== -1 && end > start, "não achou o bloco point_of_sale._assets_pos");
    const block = manifest.slice(start, end);
    assert(
        block.includes("static/src/js/export_data.js"),
        "export_data.js deve continuar em point_of_sale._assets_pos"
    );
    console.log("✓ 5: export_data.js registrado no manifest");
}

// ── 6: a decisão do operador continua sendo escrita no pedido ───────────
// Se um refactor futuro trocar a escrita direta por `export_as_JSON` de novo,
// o teste 1 quebra; aqui garantimos que a escrita reativa no registro segue.
{
    const confirmPopup = fs.readFileSync(path.join(JS_DIR, "confirm_popup.js"), "utf8");
    assert(
        /order\.x_confirmacao_venda = emitirNfce;/.test(confirmPopup),
        "confirm_popup.js deve gravar x_confirmacao_venda no registro do pedido"
    );
    assert(
        /x_fiscal_offline:\s*true/.test(confirmPopup),
        "o fluxo de contingência deve gravar x_fiscal_offline no registro"
    );
    console.log("✓ 6: decisão fiscal e contingência escritas no registro do pedido");
}

console.log("\nTodos os testes passaram ✓");

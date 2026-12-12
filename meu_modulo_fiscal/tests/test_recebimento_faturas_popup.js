/**
 * Teste unitário (Node puro, sem Odoo) da seleção múltipla de faturas do
 * Recebimento (spec recebimento-multiplas-faturas, ticket 02).
 *
 * Cobre:
 *   - os helpers puros (formatação e resumo da seleção, com soma em centavos);
 *   - a fonte do popup: componente próprio (não herda o SelectionPopup do
 *     core), botão "Receber" desabilitado no estado inicial;
 *   - o template do comprovante: bloco de lote + formato unitário legado;
 *   - o fluxo do botão: UMA RPC de lote e UM refresh de snapshot;
 *   - a ordem dos assets no manifesto (helper → popup JS → popup XML →
 *     recebimento_button) e a remoção do popup single-select antigo.
 *
 * Rodar: node meu_modulo_fiscal/tests/test_recebimento_faturas_popup.js
 */
const fs = require("fs");
const path = require("path");
const assert = require("assert");
const vm = require("vm");

const MODULE_ROOT = path.join(__dirname, "..");
const HELPER_PATH = path.join(MODULE_ROOT, "static", "src", "js", "recebimento_faturas_helper.js");
const POPUP_JS = path.join(MODULE_ROOT, "static", "src", "js", "recebimento_faturas_popup.js");
const POPUP_XML = path.join(MODULE_ROOT, "static", "src", "xml", "recebimento_faturas_popup.xml");
const BUTTON_JS = path.join(MODULE_ROOT, "static", "src", "js", "recebimento_button.js");
const RECEIPT_XML = path.join(MODULE_ROOT, "static", "src", "xml", "comprovante_parcial_receipt.xml");
const MANIFEST = path.join(MODULE_ROOT, "__manifest__.py");

function loadModule(file, exportNames) {
    let src = fs.readFileSync(file, "utf8");
    src = src.replace(/^\/\*\* @odoo-module \*\/\s*/m, "");
    src = src.replace(/\bexport\s+(const|function|class)\s+/g, "$1 ");
    return vm.runInNewContext(`(() => { ${src}\n return { ${exportNames.join(", ")} }; })()`, {
        console,
    });
}

function ler(file) {
    return fs.readFileSync(file, "utf8");
}

const {
    formatarMoeda,
    formatarData,
    rotuloStatus,
    resumoSelecao,
} = loadModule(HELPER_PATH, [
    "formatarMoeda",
    "formatarData",
    "rotuloStatus",
    "resumoSelecao",
]);

// ── Helpers de formatação ────────────────────────────────────────────────
{
    assert.strictEqual(formatarMoeda(10.5), "R$ 10,50");
    assert.strictEqual(formatarMoeda(0), "R$ 0,00");
    assert.strictEqual(formatarMoeda(null), "R$ 0,00");
    assert.strictEqual(formatarMoeda("1234.567"), "R$ 1234,57");
    console.log("✓ formatarMoeda");
}
{
    assert.strictEqual(formatarData("2026-07-14"), "14/07/2026");
    assert.strictEqual(formatarData(""), "—");
    assert.strictEqual(formatarData(null), "—");
    console.log("✓ formatarData");
}
{
    assert.strictEqual(rotuloStatus("partial"), "Parcial");
    assert.strictEqual(rotuloStatus("not_paid"), "Em aberto");
    assert.strictEqual(rotuloStatus("paid"), "paid");
    assert.strictEqual(rotuloStatus(null), "—");
    console.log("✓ rotuloStatus");
}

// ── Resumo da seleção: quantidade + soma em centavos ─────────────────────
{
    const faturas = [
        { id: 1, amount_residual: 100.0 },
        { id: 2, amount_residual: 50.25 },
        { id: 3, amount_residual: 0.1 },
    ];
    const resumo = resumoSelecao(faturas, [1, 3]);
    assert.strictEqual(resumo.quantidade, 2);
    assert.strictEqual(resumo.totalResidual, 100.1);
    assert.deepStrictEqual(resumo.faturas.map((f) => f.id), [1, 3]);
    console.log("✓ resumoSelecao soma os residuais marcados");
}
{
    // Poeira de float: 0.1 + 0.2 tem que dar exatamente 0.3
    const resumo = resumoSelecao(
        [
            { id: 1, amount_residual: 0.1 },
            { id: 2, amount_residual: 0.2 },
        ],
        [1, 2]
    );
    assert.strictEqual(resumo.totalResidual, 0.3);
    console.log("✓ resumoSelecao não arrasta poeira de float");
}
{
    const resumo = resumoSelecao([{ id: 1, amount_residual: 100 }], []);
    assert.strictEqual(resumo.quantidade, 0);
    assert.strictEqual(resumo.totalResidual, 0);
    assert.deepStrictEqual(resumo.faturas, []);
    console.log("✓ resumoSelecao sem seleção");
}

// ── Popup: componente próprio, sem herdar o SelectionPopup do core ───────
{
    const source = ler(POPUP_JS);
    assert.ok(!/extends\s+SelectionPopup/.test(source), "não pode estender o SelectionPopup do core");
    assert.ok(
        !/from\s+["']@point_of_sale/.test(source),
        "não pode importar do point_of_sale (só Dialog do web)"
    );
    assert.ok(source.includes("static template"), "componente Owl precisa de template");
    assert.ok(source.includes("resumoSelecao("), "deve usar o helper puro do resumo");
    console.log("✓ popup é componente próprio e usa o helper");
}
{
    const xml = ler(POPUP_XML);
    assert.ok(xml.includes('t-att-disabled="!this.resumo.quantidade"'), "botão Receber nasce desabilitado sem seleção");
    assert.ok(xml.includes("Selecionado"), "rodapé precisa do total selecionado");
    assert.ok(xml.includes("props.totalLabel"), "rodapé precisa do total em aberto vindo do backend");
    assert.ok(xml.includes("this.alternar(fatura.id)"), "clicar na linha alterna a marcação");
    assert.ok(!/t-on-keydown|hotkey|shortcut/i.test(xml), "popup é mouse/touch only (DEC-003)");
    assert.ok(xml.includes('t-if="props.truncado"'), "aviso de truncamento quando o backend corta a lista");
    assert.ok(xml.includes("mais faturas em aberto"), "texto do aviso de truncamento");
    console.log("✓ template do popup: desabilitado, dois totais, sem atalhos, truncamento avisado");
}

// ── Comprovante: bloco de lote + formato unitário preservado ─────────────
{
    const xml = ler(RECEIPT_XML);
    assert.ok(xml.includes("FATURAS RECEBIDAS"), "comprovante do lote lista as faturas");
    assert.ok(xml.includes("TOTAL RECEBIDO"), "comprovante do lote mostra o total");
    assert.ok(xml.includes("data.comprovante.faturas"), "bloco condicional do lote");
    assert.ok(xml.includes("data.comprovante.valor_pago"), "formato unitário antigo preservado");
    assert.ok(xml.includes("fatura.pedido"), "cada fatura do lote traz o pedido");
    console.log("✓ comprovante único com lista e total; legado intacto");
}

// ── Fluxo do botão: UMA RPC de lote e UM refresh ──────────────────────────
{
    const source = ler(BUTTON_JS);
    assert.ok(source.includes('"create_recebimentos"'), "o lote usa a RPC única");
    assert.ok(!source.includes('"create_recebimento"'), "não usa mais a RPC unitária");
    const refreshes = source.match(/solicitarRefreshSnapshot\(\);/g) || [];
    assert.strictEqual(refreshes.length, 1, "refresh do snapshot exatamente uma vez por lote");
    assert.ok(source.includes("RecebimentoFaturasPopup"), "usa o popup de múltipla seleção");
    assert.ok(source.includes('confirmLabel: "Confirmar"'), "diálogo de confirmação usa o rótulo correto");
    // Falha do lote: a mensagem do backend (que nomeia a fatura) sobe na UI.
    assert.ok(source.includes("e.data && e.data.message"), "erro do lote usa a mensagem do backend");
    // Reimpressão sem RPC: definição + impressão do sucesso + reimpressão.
    const impressoes = source.match(/_printComprovante\(/g) || [];
    assert.strictEqual(impressoes.length, 3, "imprime no sucesso e reimprime sem nova RPC");
    console.log("✓ fluxo: RPC única, refresh 1x, popup novo, falha nomeada, reimpressão sem RPC");
}

// ── Manifesto: ordem dos assets + popup antigo fora ──────────────────────
{
    const manifest = ler(MANIFEST);
    // Procura os caminhos entre aspas: os comentários do manifesto também
    // citam os arquivos e não podem deslocar a checagem de ordem.
    const caminho = (rel) => `'meu_modulo_fiscal/${rel}'`;
    const helperIdx = manifest.indexOf(caminho("static/src/js/recebimento_faturas_helper.js"));
    const popupJsIdx = manifest.indexOf(caminho("static/src/js/recebimento_faturas_popup.js"));
    const popupXmlIdx = manifest.indexOf(caminho("static/src/xml/recebimento_faturas_popup.xml"));
    const buttonIdx = manifest.indexOf(caminho("static/src/js/recebimento_button.js"));
    assert.ok(helperIdx !== -1, "helper no manifesto");
    assert.ok(popupJsIdx !== -1, "popup JS no manifesto");
    assert.ok(popupXmlIdx !== -1, "popup XML no manifesto");
    assert.ok(helperIdx < popupJsIdx, "helper antes do componente");
    assert.ok(popupJsIdx < popupXmlIdx, "JS antes do XML do popup");
    assert.ok(popupXmlIdx < buttonIdx, "popup antes do recebimento_button que o importa");
    assert.ok(!manifest.includes("selection_popup_total"), "popup single-select antigo fora do bundle");
    console.log("✓ manifesto: ordem correta e popup antigo removido");
}

console.log("\nTodos os testes passaram ✓");

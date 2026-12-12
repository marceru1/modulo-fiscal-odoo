/**
 * Teste unitário (Node puro, sem Odoo) do contrato de assets da feature
 * pedido-na-notinha: a linha `PEDIDO:` do cupom térmico e do comprovante de
 * pagamento parcial.
 *
 * O Odoo não roda localmente, então este teste valida o CONTRATO do template:
 *   - XML bem-formado (scanner de balanceamento de tags, sem dependência)
 *   - herança de point_of_sale.OrderReceipt no padrão do repo
 *   - a linha `PEDIDO:` aparece EXATAMENTE UMA vez (a mesma âncora serve
 *     NFC-e autorizada, contingência e recibo não fiscal — o rodapé é
 *     compartilhado, fora dos branches `x_fiscal` / não fiscal)
 *   - o texto sai do payload de impressão do core (`props.data.name`, que o
 *     export_for_printing preenche com pos_reference) via t-esc
 *   - fonte pequena (~10px) e monoespaçada, no rodapé do lojista
 *   - t-esc (XSS-safe), nunca t-raw
 *   - manifest registra o template em point_of_sale._assets_pos
 *
 * Rodar: node meu_modulo_fiscal/tests/test_cupom_pedido_assets.js
 */
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const MODULE_ROOT = path.join(__dirname, "..");
const XML_PATH = path.join(MODULE_ROOT, "static", "src", "xml", "order_receipt.xml");
const COMPROVANTE_PATH = path.join(
    MODULE_ROOT,
    "static",
    "src",
    "xml",
    "comprovante_parcial_receipt.xml"
);
const MANIFEST_PATH = path.join(MODULE_ROOT, "__manifest__.py");

const xml = fs.readFileSync(XML_PATH, "utf8");
const comprovante = fs.readFileSync(COMPROVANTE_PATH, "utf8");
const manifest = fs.readFileSync(MANIFEST_PATH, "utf8");

// ── XML bem-formado: scanner de balanceamento de tags ─────────────────────
// Ignora comentários e trata tags auto-fechadas. Não é um parser completo,
// mas pega o erro real que importa aqui: tag aberta sem fechar.
function assertBalancedTags(source) {
    const noComments = source.replace(/<!--[\s\S]*?-->/g, "");
    // Atributos podem conter `>` (ex.: t-if="x > 0"): o scanner respeita
    // strings entre aspas antes de fechar a tag.
    const tagRe = /<(\/?)([A-Za-z_][\w.:-]*)((?:"[^"]*"|'[^']*'|[^>"'])*?)(\/?)>/g;
    const stack = [];
    let m;
    while ((m = tagRe.exec(noComments))) {
        const [, closing, name, , selfClosing] = m;
        if (name.startsWith("?") || name.startsWith("!")) {
            continue; // declaração <?xml ...?>
        }
        if (closing) {
            const expected = stack.pop();
            assert.strictEqual(expected, name, `tag </${name}> fecha <${expected}>`);
        } else if (!selfClosing) {
            stack.push(name);
        }
    }
    assert.deepStrictEqual(stack, [], `tags não fechadas: ${stack.join(", ")}`);
}

// ── 1: XML bem-formado ────────────────────────────────────────────────────
{
    assert(xml.startsWith("<?xml version="), "deve começar com declaração XML");
    assertBalancedTags(xml);
    console.log("✓ 1: XML bem-formado");
}

// ── 2: herança no padrão do repo ──────────────────────────────────────────
{
    assert(
        /<t\s+t-name="[^"]+"\s+t-inherit="point_of_sale\.OrderReceipt"\s+t-inherit-mode="extension"/.test(xml),
        "deve herdar point_of_sale.OrderReceipt com t-inherit-mode='extension'"
    );
    console.log("✓ 2: herda point_of_sale.OrderReceipt");
}

// ── 3: a linha PEDIDO existe exatamente UMA vez ───────────────────────────
{
    const ocorrencias = xml.match(/PEDIDO:/g) || [];
    assert.strictEqual(
        ocorrencias.length,
        1,
        `PEDIDO: deve aparecer uma única vez (o rodapé é compartilhado); achou ${ocorrencias.length}`
    );
    console.log("✓ 3: PEDIDO: aparece uma única vez");
}

// ── 4: o número vem do payload de impressão do core (props.data.name) ─────
// Fonte: addons/point_of_sale/static/src/app/models/pos_order.js:274 —
// export_for_printing devolve `name: this.pos_reference`.
{
    const bloco = xml.match(/PEDIDO:[\s\S]{0,160}/);
    assert(bloco, "bloco da linha PEDIDO não encontrado");
    assert(
        /<t t-esc="props\.data\.name"\s*\/>/.test(bloco[0]),
        "o número deve sair de props.data.name via t-esc (payload do core)"
    );
    assert(!/t-raw/.test(xml), "t-raw é XSS-unsafe, não usar");
    console.log("✓ 4: número vem de props.data.name via t-esc");
}

// ── 5: a linha fica no rodapé compartilhado, DEPOIS do bloco fiscal ───────
// A âncora única tem que servir as variantes: o branch fiscal fecha em
// "Tributos Totais" e o não fiscal em "Agradecemos a preferência". A linha
// do pedido vem depois dos dois — sem tocar em nenhum nó obrigatório SEFAZ.
{
    const idxPedido = xml.indexOf("PEDIDO:");
    const idxTributos = xml.indexOf("Tributos Totais");
    const idxAgradece = xml.indexOf("Agradecemos a preferência");
    assert(idxTributos !== -1 && idxAgradece !== -1, "âncoras do bloco fiscal/não fiscal não encontradas");
    assert(
        idxPedido > idxTributos,
        "PEDIDO: deve vir após o bloco fiscal (Tributos Totais)"
    );
    assert(
        idxPedido > idxAgradece,
        "PEDIDO: deve vir após o branch não fiscal (Agradecemos a preferência)"
    );
    // Estando depois dos dois branches, a linha está fora dos t-if de fiscal:
    // a janela é o rodapé compartilhado, não um branch condicional.
    const rodape = xml.slice(idxAgradece, idxPedido);
    assert(
        /<\/t>/.test(rodape),
        "entre o branch não fiscal e a linha PEDIDO deve haver o fechamento do t-else"
    );
    console.log("✓ 5: linha no rodapé compartilhado, depois do bloco fiscal");
}

// ── 6: estilo discreto — fonte pequena e monoespaçada ─────────────────────
{
    const linha = xml.slice(xml.indexOf("PEDIDO:") - 300, xml.indexOf("PEDIDO:") + 120);
    assert(/font-size:\s*10px/.test(linha), "a linha do pedido deve usar fonte de ~10px");
    assert(/Inconsolata/.test(linha) && /monospace/.test(linha), "mesma família monoespaçada do cupom");
    console.log("✓ 6: fonte pequena e monoespaçada");
}

// ── 7: manifest registra o template em point_of_sale._assets_pos ──────────
{
    const start = manifest.indexOf("'point_of_sale._assets_pos'");
    const end = manifest.indexOf("'web.assets_web'");
    assert(start !== -1 && end > start, "não achou o bloco point_of_sale._assets_pos");
    const block = manifest.slice(start, end);
    assert(
        block.includes("static/src/xml/order_receipt.xml"),
        "order_receipt.xml deve estar em point_of_sale._assets_pos"
    );
    console.log("✓ 7: template registrado no manifest");
}

// ══════════════════════════════════════════════════════════════════════════
// Comprovante de pagamento parcial (ticket 03): linha PEDIDO no bloco de
// identificação, junto de FATURA/CLIENTE/DATA/OPERADOR/Nº PDV.
// ══════════════════════════════════════════════════════════════════════════

// ── 8: XML do comprovante bem-formado ────────────────────────────────────
{
    assert(comprovante.startsWith("<?xml version="), "comprovante deve começar com declaração XML");
    assertBalancedTags(comprovante);
    console.log("✓ 8: comprovante XML bem-formado");
}

// ── 9: a linha PEDIDO existe uma vez POR FORMATO (lote × unitário) ───────
{
    // recebimento-multiplas-faturas (DEC-002/DEC-011): o comprovante ganhou um
    // bloco de LOTE (t-if="data.comprovante.faturas") com PEDIDO por fatura, e
    // o formato unitário antigo virou o ramo t-else. Os dois ramos são
    // mutuamente exclusivos: na impressão só um PEDIDO do bloco de
    // identificação aparece.
    const ocorrencias = comprovante.match(/PEDIDO/g) || [];
    assert.strictEqual(
        ocorrencias.length,
        2,
        `comprovante: PEDIDO deve aparecer uma vez por formato (lote + unitário); achou ${ocorrencias.length}`
    );
    assert(
        comprovante.includes('t-if="data.comprovante.faturas"') &&
            comprovante.includes('<t t-else="">'),
        "os dois PEDIDO devem estar em ramos condicionais exclusivos"
    );
    console.log("✓ 9: comprovante tem um PEDIDO por formato (ramos exclusivos)");
}

// ── 10: o número vem do dict do comprovante, com fallback '—' ────────────
{
    assert(
        /<t t-esc="data\.comprovante\.pedido \|\| '—'"\s*\/>/.test(comprovante),
        "o número deve sair de data.comprovante.pedido via t-esc, com fallback '—'"
    );
    assert(
        /<t t-esc="fatura\.pedido \|\| '—'"\s*\/>/.test(comprovante),
        "cada fatura do lote também imprime o pedido com fallback '—'"
    );
    assert(!/t-raw/.test(comprovante), "t-raw é XSS-unsafe, não usar");
    console.log("✓ 10: comprovante usa data.comprovante.pedido/fatura.pedido (fallback '—')");
}

// ── 11: mesmo estilo das demais linhas e no bloco de identificação ───────
{
    // No ramo unitário (t-else): FATURA → PEDIDO → CLIENTE.
    const idxFatura = comprovante.lastIndexOf("<span>FATURA</span>");
    const idxPedido = comprovante.lastIndexOf("<span>PEDIDO</span>");
    const idxCliente = comprovante.indexOf("<span>CLIENTE</span>");
    assert(idxFatura !== -1 && idxCliente !== -1, "âncoras FATURA/CLIENTE não encontradas");
    assert(
        idxFatura < idxPedido && idxPedido < idxCliente,
        "PEDIDO deve ficar no bloco de identificação, logo após FATURA"
    );
    // A linha usa a mesma classe das demais (fechamento-linha) — o estilo CSS
    // do comprovante não muda.
    const linha = comprovante.slice(idxPedido - 200, idxPedido + 200);
    assert(/class="fechamento-linha"/.test(linha), "a linha deve usar fechamento-linha");
    console.log("✓ 11: PEDIDO no bloco de identificação, mesmo estilo");
}

// ── 12: manifest registra o template do comprovante ──────────────────────
{
    const start = manifest.indexOf("'point_of_sale._assets_pos'");
    const end = manifest.indexOf("'web.assets_web'");
    assert(start !== -1 && end > start, "não achou o bloco point_of_sale._assets_pos");
    const block = manifest.slice(start, end);
    assert(
        block.includes("static/src/xml/comprovante_parcial_receipt.xml"),
        "comprovante_parcial_receipt.xml deve estar em point_of_sale._assets_pos"
    );
    console.log("✓ 12: comprovante registrado no manifest");
}

console.log("\nTodos os testes passaram ✓");

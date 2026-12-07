/**
 * Teste unitário (Node puro, sem Odoo) da feature acessos-consulta-matriz.
 *
 * Valida o CONTRATO dos arquivos da matriz (o componente não é montado fora
 * do backend):
 *   - widget de campo registrado (`acessos_matriz`, supportedTypes json);
 *   - template bem-formado, `t-esc` em todo texto vindo do payload e NUNCA
 *     `t-raw`;
 *   - assets só em `web.assets_backend`, nada em `point_of_sale._assets_pos`;
 *   - view do wizard usa o widget no lugar do bloco de texto;
 *   - helpers puros: ordem CRUD, chip ligado/apagado, tooltip semântico.
 *
 * Rodar: node meu_modulo_fiscal/tests/test_acessos_matriz_ui.js
 */
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const MODULE_ROOT = path.join(__dirname, "..");
const read = (p) => fs.readFileSync(p, "utf8");

const js = read(path.join(MODULE_ROOT, "static", "src", "js", "acessos_matriz.js"));
const xml = read(path.join(MODULE_ROOT, "static", "src", "xml", "acessos_matriz.xml"));
const scss = read(path.join(
    MODULE_ROOT, "static", "src", "css", "acessos_matriz.scss"
));
const viewsPessoa = read(path.join(
    MODULE_ROOT, "views", "acessos_consulta_pessoa_views.xml"
));
const manifest = read(path.join(MODULE_ROOT, "__manifest__.py"));

// ── XML bem-formado: scanner de balanceamento de tags ─────────────────────
function assertBalancedTags(source) {
    const noComments = source.replace(/<!--[\s\S]*?-->/g, "");
    const semAtributos = noComments
        .replace(/"[^"]*"/g, '""')
        .replace(/'[^']*'/g, "''");
    const tagRe = /<(\/?)([A-Za-z_][\w.:-]*)([\s\S]*?)(\/?)>/g;
    const stack = [];
    let m;
    while ((m = tagRe.exec(semAtributos))) {
        const [, closing, name, , selfClosing] = m;
        if (closing) {
            assert.strictEqual(stack.pop(), name, `tag </${name}> fora de ordem`);
        } else if (!selfClosing) {
            stack.push(name);
        }
    }
    assert.deepStrictEqual(stack, [], `tags não fechadas: ${stack.join(", ")}`);
}

/** Extrai o corpo de uma função/método do fonte (definição, não chamada). */
function extractBody(src, signature) {
    const escaped = signature.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const match = src.match(new RegExp(`${escaped}\\s*\\{`));
    assert(match, `Não encontrou a definição de ${signature}`);
    const braceIdx = match.index + match[0].length - 1;
    let depth = 0;
    for (let i = braceIdx; i < src.length; i++) {
        if (src[i] === "{") {
            depth++;
        } else if (src[i] === "}") {
            depth--;
            if (depth === 0) {
                return src.slice(braceIdx + 1, i);
            }
        }
    }
    throw new Error(`chaves desbalanceadas em ${signature}`);
}

// ── 1: template bem-formado, escapado e somente leitura ───────────────────
assertBalancedTags(xml);
assert(xml.includes('<t t-name="meu_modulo_fiscal.AcessosMatrizField">'),
    "template do widget nomeado com o módulo");
assert(xml.includes("t-esc="), "texto do payload sai por t-esc");
assert(!xml.includes("t-raw"), "t-raw é proibido (XSS por dado de segurança)");
assert(xml.includes("t-foreach=\"operacoes\""), "chips CRUD percorrem a ordem");
assert(xml.includes("t-on-click"), "áreas recolhem/expandem");
assert(!xml.includes("t-on-change") && !xml.includes("type=\"checkbox\""),
    "matriz é somente leitura");
console.log("✓ 1: template bem-formado, escapado e somente leitura");

// ── 2: widget de campo registrado e tipado ────────────────────────────────
assert(/registry\.category\("fields"\)\.add\("acessos_matriz"/.test(js),
    "widget acessos_matriz registrado no registry de campos");
assert(/supportedTypes:\s*\["json"\]/.test(js),
    "widget suporta o campo fields.Json");
assert(js.includes("standardFieldProps"), "props padrão do campo");
assert(!/\beval\s*\(|new Function/.test(js), "sem eval no cliente");
console.log("✓ 2: widget de campo registrado (fields, json)");

// ── 3: manifest — só backend, nada no PDV ──────────────────────────────────
const backend = manifest.match(/'web\.assets_backend':\s*\[([\s\S]*?)\n        \],/);
assert(backend, "bloco web.assets_backend no manifest");
const backendBlock = backend[1];
for (const arquivo of ["acessos_matriz.js", "acessos_matriz.xml", "acessos_matriz.scss"]) {
    assert(backendBlock.includes(arquivo), `${arquivo} em web.assets_backend`);
}
// Nada da matriz no bundle do PDV (contingência/offline intocados).
const pos = manifest.match(/'point_of_sale\._assets_pos':\s*\[([\s\S]*?)\n        \],/);
assert(pos, "bloco point_of_sale._assets_pos no manifest");
assert(!pos[1].includes("acessos_matriz"), "matriz FORA do bundle do PDV");
const ordemJs = backendBlock.indexOf("acessos_matriz.js");
const ordemXml = backendBlock.indexOf("acessos_matriz.xml");
assert(ordemJs < ordemXml, "JS antes do XML (o template usa os helpers)");
console.log("✓ 3: assets só no backend, JS antes do XML");

// ── 4: view do wizard usa a matriz no lugar do bloco de texto ─────────────
assert(viewsPessoa.includes('widget="acessos_matriz"'),
    "wizard da pessoa usa o widget da matriz");
assert(!viewsPessoa.includes('name="acessos_texto"'),
    "bloco de texto de concessões não é mais exibido");
assert(viewsPessoa.includes("dialog_size"), "diálogo abre extra-large");
console.log("✓ 4: wizard troca o texto pela matriz");

// ── 5: helpers puros ───────────────────────────────────────────────────────
const arrayMatch = js.match(/export const OPERACOES_CRUD = (\[[\s\S]*?\n\]);/);
assert(arrayMatch, "OPERACOES_CRUD exportado");
const operacoes = new Function(`return ${arrayMatch[1]};`)();
assert.deepStrictEqual(operacoes.map((op) => op.chave),
    ["read", "create", "write", "unlink"],
    "ordem CRUD: Consultar · Criar · Editar · Excluir");
assert.deepStrictEqual(operacoes.map((op) => op.rotulo),
    ["Consultar", "Criar", "Editar", "Excluir"], "rótulos em português");
assert(operacoes.every((op) => op.icone), "todo chip tem ícone");

const classeChip = new Function("concedido", extractBody(js, "classeChip(concedido)"));
assert.strictEqual(classeChip(true), "o_acessos_chip_ligado");
assert.strictEqual(classeChip(false), "o_acessos_chip_apagado");
assert.strictEqual(classeChip(undefined), "o_acessos_chip_apagado");

const tituloChip = new Function(
    "operacao", "concedido", extractBody(js, "tituloChip(operacao, concedido)")
);
assert(tituloChip("Consultar", true).includes("concedido"));
assert(tituloChip("Consultar", false).includes("sem este direito"),
    "ausência é dita em palavras, não só pela cor");

const resumoArea = new Function("quantidade", extractBody(js, "resumoArea(quantidade)"));
assert.strictEqual(resumoArea(1), "1 modelo");
assert.strictEqual(resumoArea(4), "4 modelos");
console.log("✓ 5: helpers puros com comportamento correto");

// ── 6: cor como semântica (classes existem no SCSS) ────────────────────────
for (const classe of ["o_acessos_chip_ligado", "o_acessos_chip_apagado"]) {
    assert(scss.includes(`.${classe}`), `estilo ${classe} definido`);
}
assert(scss.includes(".o_acessos_matriz"), "estilos escopados na matriz");
console.log("✓ 6: chips estilizados e escopados");

console.log("\nTodos os contratos da matriz de acessos passaram.");

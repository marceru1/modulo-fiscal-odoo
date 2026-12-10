/**
 * Teste unitário (Node puro, sem Odoo) da feature acessos-quadro-visual.
 *
 * Valida o CONTRATO dos arquivos do quadro (o componente não é montado fora
 * do backend):
 *   - client action registrada com a tag da view; menu sob a raiz Acessos;
 *   - template bem-formado, sem `&` cru, `t-esc` e NUNCA `t-raw`;
 *   - assets só em `web.assets_backend` (nada no PDV), matriz antes do quadro,
 *     JS antes do XML;
 *   - reuso do widget da matriz (import), sem redeclarar OPERACOES_CRUD;
 *   - lista FECHADA de RPCs: o drag nunca aplica direto (DEC-023);
 *   - helpers puros (busca sem acento, badge, contadores, decidirDrop…).
 *
 * Rodar: node meu_modulo_fiscal/tests/test_acessos_quadro_ui.js
 */
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const MODULE_ROOT = path.join(__dirname, "..");
const read = (p) => fs.readFileSync(p, "utf8");

const js = read(path.join(
    MODULE_ROOT, "static", "src", "js", "acessos_quadro.js"
));
const xml = read(path.join(
    MODULE_ROOT, "static", "src", "xml", "acessos_quadro.xml"
));
const scss = read(path.join(
    MODULE_ROOT, "static", "src", "css", "acessos_quadro.scss"
));
const views = read(path.join(
    MODULE_ROOT, "views", "acessos_quadro_views.xml"
));
const manifest = read(path.join(MODULE_ROOT, "__manifest__.py"));

const TAG = "meu_modulo_fiscal.acessos_quadro";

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

/** `&` só pode existir como entidade XML (regressão real da fase 1). */
function assertEntidadesValidas(source, arquivo) {
    const semComentarios = source.replace(/<!--[\s\S]*?-->/g, "");
    const semEntidades = semComentarios.replace(
        /&(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);/g, ""
    );
    const indice = semEntidades.indexOf("&");
    assert.strictEqual(
        indice,
        -1,
        `${arquivo}: "&" cru fora de entidade XML — perto de ` +
            `"...${semEntidades.slice(Math.max(0, indice - 40), indice + 10)}..."`
    );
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

function fn(signature, deps = {}) {
    const nomes = Object.keys(deps);
    return new Function(
        ...nomes,
        `return function (${signature.slice(
            signature.indexOf("(") + 1, signature.indexOf(")")
        )}) {${extractBody(js, signature)}};`
    )(...nomes.map((nome) => deps[nome]));
}

// ── 1: template bem-formado, escapado e somente leitura ───────────────────
assertEntidadesValidas(xml, "acessos_quadro.xml");
assertEntidadesValidas(views, "acessos_quadro_views.xml");
assertBalancedTags(xml);
assert(xml.includes(`<t t-name="meu_modulo_fiscal.AcessosQuadro">`),
    "template do quadro nomeado com o módulo");
assert(xml.includes("t-esc="), "texto do payload sai por t-esc");
const xmlSemComentarios = xml.replace(/<!--[\s\S]*?-->/g, "");
assert(!xmlSemComentarios.includes("t-raw"),
    "t-raw é proibido (XSS por dado de segurança)");
// O select de adicionar perfil usa t-on-change (edição inline, DEC-035);
// filtros continuam sem t-on-change.
const changes = [...xmlSemComentarios.matchAll(/t-on-change="[^"]*"/g)];
assert(
    changes.length === 1 && xmlSemComentarios.includes("adicionarPerfil(ev)"),
    "o único t-on-change é do select de adicionar perfil"
);
console.log("✓ 1: template bem-formado, escapado e sem t-raw");

// ── 2: client action registrada + view + menu ─────────────────────────────
assert(js.includes(`export const TAG = "${TAG}"`), "TAG exportada");
assert(
    new RegExp(`registry\\.category\\("actions"\\)\\.add\\(TAG,`).test(js),
    "componente registrado no registry de ações"
);
assert(views.includes('model="ir.actions.client"'), "view é client action");
assert(
    views.includes(`<field name="tag">${TAG}</field>`),
    "view usa a tag registrada pelo JS"
);
assert(/<menuitem[^>]*name="Quadro"/.test(views), "menu Quadro");
assert(views.includes('parent="menu_acessos_root"'), "menu sob Acessos");
assert(views.includes('sequence="5"'), "Quadro antes de Pessoas (sequência 5)");
assert(views.includes('groups="base.group_system"'), "menu restrito ao grupo nativo");
console.log("✓ 2: client action, view e menu coerentes");

// ── 3: manifest — só backend, nada no PDV, matriz antes do quadro ─────────
const backend = manifest.match(/'web\.assets_backend':\s*\[([\s\S]*?)\n        \],/);
assert(backend, "bloco web.assets_backend no manifest");
const backendBlock = backend[1];
for (const arquivo of ["acessos_quadro.js", "acessos_quadro.xml", "acessos_quadro.scss"]) {
    assert(backendBlock.includes(arquivo), `${arquivo} em web.assets_backend`);
}
assert(backendBlock.includes("acessos_quadro_views.xml") === false,
    "views não entram em assets");
const pos = manifest.match(/'point_of_sale\._assets_pos':\s*\[([\s\S]*?)\n        \],/);
assert(pos, "bloco point_of_sale._assets_pos no manifest");
assert(!pos[1].includes("acessos_quadro"), "quadro FORA do bundle do PDV");
assert(
    backendBlock.indexOf("acessos_matriz.js") < backendBlock.indexOf("acessos_quadro.js"),
    "a matriz vem antes do quadro (o quadro a importa)"
);
assert(
    backendBlock.indexOf("acessos_quadro.js") < backendBlock.indexOf("acessos_quadro.xml"),
    "JS antes do XML (o template usa os métodos do componente)"
);
console.log("✓ 3: assets só no backend e na ordem certa");

// ── 4: reuso do widget da matriz (DEC-021) ────────────────────────────────
assert(
    js.includes('from "@meu_modulo_fiscal/js/acessos_matriz"'),
    "quadro importa o widget da matriz"
);
assert(js.includes("AcessosMatrizField"), "componente da matriz referenciado");
assert(
    /static components = \{[^}]*AcessosMatrizField/.test(js),
    "AcessosMatrizField registrado nos components"
);
assert(!js.includes("OPERACOES_CRUD"),
    "quadro NÃO redeclara a ordem CRUD (reuso, não cópia)");
assert(xml.includes("<AcessosMatrizField"), "template monta o widget existente");
assert(
    /record="\{ data: \{ matriz: state\.matriz \} \}"/.test(xml),
    "widget recebe record sintético só com `matriz` (contrato da fase 1)"
);
assert(xml.includes("Detalhes técnicos"),
    "matriz vive dentro de 'Detalhes técnicos' recolhível");
console.log("✓ 4: painel reusa o widget da matriz, sem cópia");

// ── 4b: guardas || [] em todo t-foreach do template ───────────────────────
const foreachMatches = [...xmlSemComentarios.matchAll(/t-foreach="([^"]+)"/g)];
for (const [, expr] of foreachMatches) {
    const ok =
        expr.endsWith(" || []")
        || expr === "contadoresCard(perfil)"
        || expr === "pessoasVisiveis || []"
        || expr === "perfisVisiveis || []";
    assert(ok, `t-foreach "${expr}" deve ter guarda || [] (exceto helpers garantidos)`);
}
console.log("✓ 4b: todo t-foreach do template tem guarda || []");

// ── 5: lista FECHADA de RPCs — o drag nunca aplica (DEC-023) ──────────────
const pares = [...js.matchAll(
    /\.call\(\s*"([^"]+)"\s*,\s*"([^"]+)"/g
)].map((m) => `${m[1]}.${m[2]}`);
const permitidos = [
    "acessos.servico.quadro",
    "acessos.servico.matriz_usuario",
    "acessos.atribuir.perfil.abrir_para_quadro",
];
assert.deepStrictEqual(
    [...new Set(pares)].sort(), [...permitidos].sort(),
    `RPCs fora da whitelist: ${pares.join(", ")}`
);
for (const proibido of ["aplicar", "reaplicar", "write", "create", "unlink"]) {
    assert(
        !pares.some((par) => par.endsWith(`.${proibido}`)),
        `RPC proibido no quadro: ${proibido}`
    );
}
assert(js.includes("export const RPCS_PERMITIDOS"), "whitelist documentada no JS");
assert(!/\beval\s*\(|new Function/.test(js), "sem eval no cliente");
console.log("✓ 5: whitelist de RPC — só quadro, matriz e abrir_para_quadro");

// ── 6: busca sem acento/caixa + toggle "Sem perfil aplicado" ──────────────
const normalizar = fn("normalizar(texto)");
assert.strictEqual(normalizar("  José  "), "jose");
assert.strictEqual(normalizar("AÇÃO"), "acao");

const filtrarPessoas = fn("filtrarPessoas(pessoas, busca, apenasSemPerfil)", {
    normalizar,
});
const pessoas = [
    { id: 1, name: "José Ávila", login: "jose@x", sem_perfil: true },
    { id: 2, name: "RAFAEL", login: "rafael@x", sem_perfil: false },
];
assert.deepStrictEqual(
    filtrarPessoas(pessoas, "jose", false).map((p) => p.id), [1],
    "busca sem acento/caixa pelo nome"
);
assert.deepStrictEqual(
    filtrarPessoas(pessoas, "RAFAEL@X", false).map((p) => p.id), [2],
    "busca pelo login sem caixa"
);
assert.deepStrictEqual(
    filtrarPessoas(pessoas, "", true).map((p) => p.id), [1],
    "toggle filtra sem_perfil"
);
assert.deepStrictEqual(filtrarPessoas(pessoas, "", false).length, 2);
console.log("✓ 6: busca normalizada e toggle coerentes");

// ── 7: badges do rail (verde/âmbar/cadeado) ───────────────────────────────
const badgePessoa = fn("badgePessoa(pessoa)");
assert.strictEqual(badgePessoa({ protegida: true }).tipo, "protegida");
assert.strictEqual(badgePessoa({ protegida: true }).icone.includes("lock"), true);
assert.strictEqual(badgePessoa({ sem_perfil: true }).tipo, "alerta");
assert.strictEqual(badgePessoa({ sem_perfil: true }).rotulo, "!");
const verde = badgePessoa({ n_perfis_ativos: 2 });
assert.strictEqual(verde.tipo, "ok");
assert.strictEqual(verde.rotulo, "2");
for (const item of [
    badgePessoa({ protegida: true }),
    badgePessoa({ sem_perfil: true }),
    verde,
]) {
    assert(item.classe && item.icone && item.titulo,
        "todo badge tem classe, ícone e tooltip em palavras");
    assert(scss.includes(`.${item.classe}`), `estilo ${item.classe} definido`);
}
console.log("✓ 7: badges com classe, ícone e texto (nunca só cor)");

// ── 8: contadores do card com singular/plural ─────────────────────────────
const contadoresCard = fn("contadoresCard(perfil)");
const card1 = contadoresCard({
    n_integrantes: 1, n_areas: 1, n_modelos: 1,
});
const card3 = contadoresCard({
    n_integrantes: 3, n_areas: 2, n_modelos: 7,
});
assert.deepStrictEqual(
    card1.map((item) => item.rotulo),
    ["1 integrante", "1 área", "1 modelo"]
);
assert.deepStrictEqual(
    card3.map((item) => item.rotulo),
    ["3 integrantes", "2 áreas", "7 modelos"]
);
assert(card1.every((item) => item.titulo), "contador tem tooltip honesto");

const rotuloDesatualizados = fn("rotuloDesatualizados(quantidade)");
assert.strictEqual(rotuloDesatualizados(0), "");
assert.strictEqual(rotuloDesatualizados(1), "1 desatualizado");
assert.strictEqual(rotuloDesatualizados(4), "4 desatualizados");

const classeCard = fn("classeCard(perfil)");
assert(classeCard({ ativo: true }).includes("o_acessos_card_ativo"));
assert(classeCard({ ativo: false }).includes("o_acessos_card_arquivado"));

const listaVisivel = fn("listaVisivel(perfis, mostrarArquivados)");
const perfis = [{ id: 1, ativo: true }, { id: 2, ativo: false }];
assert.deepStrictEqual(
    listaVisivel(perfis, false).map((p) => p.id), [1],
    "arquivados escondidos por padrão"
);
assert.deepStrictEqual(
    listaVisivel(perfis, true).map((p) => p.id), [1, 2],
    "toggle mostra arquivados"
);

const rotuloAreaCard = fn("rotuloAreaCard(area)");
assert.strictEqual(rotuloAreaCard({ rotulo: "PDV", modelos: 1 }), "PDV · 1 modelo");
assert.strictEqual(rotuloAreaCard({ rotulo: "PDV", modelos: 4 }), "PDV · 4 modelos");
for (const classe of [
    "o_acessos_card_ativo", "o_acessos_card_arquivado",
    "o_acessos_chip_arquivado", "o_acessos_chip_desatualizado",
]) {
    assert(scss.includes(`.${classe}`), `estilo ${classe} definido`);
}
console.log("✓ 8: cards (contadores, arquivados, desatualizados) coerentes");

// ── 9: a tabela inteira de decidirDrop (DEC-025/030/031) ─────────────────
const decidirDrop = fn("decidirDrop(pessoa, perfil)");
const perfilAtivo = { id: 7, name: "Operação de caixa", ativo: true };
const perfilArquivado = { id: 8, name: "Perfil velho", ativo: false };
const pessoaSem = { id: 1, name: "Fulana", protegida: false, perfis: [] };
const pessoaCom = {
    id: 2, name: "Beltrana", protegida: false,
    perfis: [{ perfil_id: 7, desatualizado: false }],
};
const pessoaDesatualizada = {
    id: 3, name: "Ciclana", protegida: false,
    perfis: [{ perfil_id: 7, desatualizado: true }],
};

assert.strictEqual(
    decidirDrop({ ...pessoaSem, protegida: true }, perfilAtivo).acao, "toast");
assert(decidirDrop({ ...pessoaSem, protegida: true }, perfilAtivo)
    .mensagem.includes("protegida"));
assert.strictEqual(decidirDrop(pessoaSem, perfilArquivado).acao, "toast");
assert(decidirDrop(pessoaSem, perfilArquivado).mensagem.includes("arquivado"));
assert.strictEqual(decidirDrop(pessoaCom, perfilAtivo).acao, "toast");
assert(decidirDrop(pessoaCom, perfilAtivo).mensagem.includes("já tem"));
assert.deepStrictEqual(
    decidirDrop(pessoaDesatualizada, perfilAtivo),
    { acao: "abrir", atribuir: [7], retirar: [7] },
    "vínculo desatualizado abre a reaplicação com prévia"
);
assert.deepStrictEqual(
    decidirDrop(pessoaSem, perfilAtivo),
    { acao: "abrir", atribuir: [7], retirar: [] },
    "caso normal abre a atribuição com prévia"
);
console.log("✓ 9: decidirDrop cobre a tabela inteira da spec");

// ── 9b: detecção de acessos de outras fontes (DEC-034) ────────────────────
const temOutrasFontes = fn("temOutrasFontes(matriz)");
const matrizSemOutras = {
    apps: [{
        linhas: [{
            origens: [{ tipo: "perfil", rotulo: "Operação de caixa" }],
        }],
    }],
};
const matrizComGrupoNativo = {
    apps: [{
        linhas: [{
            origens: [
                { tipo: "perfil", rotulo: "Operação de caixa" },
                { tipo: "grupo", rotulo: "Funcionários" },
            ],
        }],
    }],
};
const matrizComAclPublica = {
    apps: [{
        linhas: [{
            origens: [{ tipo: "sem_grupo", rotulo: "ACL pública" }],
        }],
    }],
};
assert.strictEqual(temOutrasFontes(matrizSemOutras), false,
    "só perfil da ferramenta = sem aviso de outras fontes");
assert.strictEqual(temOutrasFontes(matrizComGrupoNativo), true,
    "origem grupo nativo dispara o aviso");
assert.strictEqual(temOutrasFontes(matrizComAclPublica), true,
    "ACL sem grupo também é outra fonte");
assert.strictEqual(temOutrasFontes(null), false,
    "matriz ausente não quebra");
console.log("✓ 9b: temOutrasFontes detecta origens não-perfil");

// ── 10: estado visual do drop (classe + dica em palavras) ─────────────────
const estadoDrop = fn("estadoDrop(pessoa, perfil)");
assert.strictEqual(estadoDrop({ ...pessoaSem, protegida: true }, perfilAtivo).elegivel, false);
assert.strictEqual(estadoDrop(pessoaSem, perfilArquivado).elegivel, false);
assert(estadoDrop(pessoaSem, perfilArquivado).classe.includes("negado"));
assert(estadoDrop(pessoaSem, perfilAtivo).elegivel, true);
assert(estadoDrop(pessoaSem, perfilAtivo).dica.includes("prévia"));
assert(estadoDrop(pessoaSem, perfilAtivo).classe.includes("ok"));
for (const classe of ["o_acessos_drop_ok", "o_acessos_drop_negado"]) {
    assert(scss.includes(`.${classe}`), `estilo de drop ${classe} definido`);
}
console.log("✓ 10: estado do drop com classe e dica textual");

// ── 11: retirar/reaplicar pelo card (ticket 06) ───────────────────────────
const acaoIntegrante = fn("acaoIntegrante(integrante, tipo)");
assert.deepStrictEqual(
    acaoIntegrante({ perfil_id: 7 }, "retirar"),
    { atribuir_ids: [], retirar_ids: [7] }
);
assert.deepStrictEqual(
    acaoIntegrante({ perfil_id: 7 }, "reaplicar"),
    { atribuir_ids: [7], retirar_ids: [7] }
);
assert(xml.includes("abrirIntegrante(integrante, 'retirar')"),
    "× do integrante abre a retirada");
assert(xml.includes("abrirIntegrante(integrante, 'reaplicar')"),
    "Reaplicar abre a reaplicação");
assert(xml.includes("o_acessos_retirar"), "botão de retirar presente");
assert(xml.includes("Ver pessoas com este perfil"),
    "cards usam 'Ver pessoas com este perfil' no lugar de Expandir");
console.log("✓ 11: retirar e reaplicar pelo card");

// ── 12: drag & drop no template (DEC-033) ─────────────────────────────────
for (const handler of [
    "t-on-dragstart", "t-on-dragend", "t-on-dragover", "t-on-dragleave",
    "t-on-drop",
]) {
    assert(xml.includes(handler), `template tem ${handler}`);
}
assert(js.includes('matchMedia("(pointer: coarse)")'),
    "arrasto desligado em ponteiro grosso (DEC-030)");
assert(js.includes('setData("text/plain"'),
    "Firefox precisa de algum dado para iniciar o arrasto");
assert(xml.includes('t-att-draggable="podeArrastar(pessoa)"'),
    "draggable só quando a pessoa pode ser arrastada (não protegida, ponteiro fino)");
console.log("✓ 12: drag nativo com desligamento em ponteiro grosso");

// ── 12b: ação principal e abas (DEC-034/035) ───────────────────────────────
assert(xml.includes("Editar perfis"),
    "ação principal do centro entra no modo de edição inline");
assert(xml.includes("Salvar"), "modo edição tem botão Salvar");
assert(xml.includes("Cancelar"), "modo edição tem botão Cancelar");
assert(xml.includes("Adicionar perfil"), "select para adicionar perfil");
assert(xml.includes("Acessos da pessoa"), "aba de acessos da pessoa");
assert(xml.includes("Perfis"), "aba de perfis/cartões");
assert(xml.includes("alternarAba('pessoa')"), "navegação entre abas");
assert(xml.includes("alternarAba('perfis')"), "navegação entre abas");
console.log("✓ 12b: ação principal 'Editar perfis' e controles de edição presentes");

// ── 12c: edição inline de perfis (DEC-035) ─────────────────────────────────
const setupBody = extractBody(js, "setup()");
assert(setupBody.includes("editando: false"), "estado de edição começa desligado");
assert(setupBody.includes("adicionar: []"), "estado de adicionar começa vazio");
assert(setupBody.includes("remover: []"), "estado de remover começa vazio");
assert(setupBody.includes("processandoWizard: false"), "estado de processamento começa falso");
assert(
    new RegExp(`\\n    (?:async )?iniciarEdicao\\(`).test(js),
    "método iniciarEdicao existe"
);
assert(
    new RegExp(`\\n    (?:async )?cancelarEdicao\\(`).test(js),
    "método cancelarEdicao existe"
);
assert(
    new RegExp(`\\n    (?:async )?salvarEdicao\\(`).test(js),
    "método salvarEdicao existe"
);
assert(
    new RegExp(`\\n    adicionarPerfil\\(`).test(js),
    "método adicionarPerfil existe"
);
assert(
    new RegExp(`\\n    removerPerfil\\(`).test(js),
    "método removerPerfil existe"
);
assert(
    new RegExp(`\\n    get perfisAplicadosVisiveis\\(`).test(js),
    "getter perfisAplicadosVisiveis existe"
);
assert(
    new RegExp(`\\n    get perfisDisponiveis\\(`).test(js),
    "getter perfisDisponiveis existe"
);
assert(scss.includes(".o_acessos_chip_perfil_removivel"), "estilo de chip removível");
assert(scss.includes(".o_acessos_chip_remover"), "estilo do botão ×");
assert(scss.includes(".o_acessos_adicionar_perfil"), "estilo do select de adicionar");
assert(scss.includes(".o_acessos_painel_acoes_edicao"), "ações de edição usam nome sem typo");
assert(!scss.includes(".o_acessos_painel_acoes_ediciao"), "nome antigo com typo removido");
console.log("✓ 12c: edição inline de perfis com estado, métodos e estilos");

// ── 13: todo helper chamado no template existe na INSTÂNCIA ──────────────
const chamadasDiretas = [
    ...xml.matchAll(/t-[\w-]+="([^"]*)"/g),
].flatMap((m) => [
    ...m[1].matchAll(/(?<![.\w])([a-zA-Z_]\w*)\(/g),
]).map((m) => m[1]);
const chamadasMetodo = [
    ...xml.matchAll(/this\.([a-zA-Z_]\w*)\(/g),
].map((m) => m[1]);
const nomes = [...new Set([...chamadasDiretas, ...chamadasMetodo])].filter(
    (nome) => !["if", "this"].includes(nome)
);
assert(nomes.includes("decidirDrop") === false,
    "decidirDrop não é chamado direto no template (vai por método)");
for (const nome of nomes) {
    assert(
        new RegExp(`\\n    (?:async )?${nome}\\(`).test(js)
        || new RegExp(`\\n    get ${nome}\\(`).test(js),
        `template chama ${nome}() — falta o método/getter no componente`
    );
}
console.log("✓ 13: toda função chamada no template existe no componente");

// ── 14: estado negado fail-closed (DEC-032) ───────────────────────────────
assert(js.includes("AccessError"), "JS reconhece AccessError");
assert(js.includes("this.state.negado = true"), "estado negado ligado na falha");
assert(xml.includes("state.negado"), "template renderiza o estado negado");
assert(xml.includes("Acesso restrito"), "aviso genérico, sem dados");
console.log("✓ 14: estado negado sem dados (fail-closed)");

console.log("\nTodos os contratos do quadro de acessos passaram.");

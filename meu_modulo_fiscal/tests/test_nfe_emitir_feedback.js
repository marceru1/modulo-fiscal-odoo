/**
 * Teste standalone (Node puro, sem Odoo) do feedback pós-Emitir da NF-e
 * (nfe_emitir_feedback.js).
 *
 * O Odoo não roda localmente, então este teste lê o arquivo-fonte e confere
 * o contrato do desfecho no clique (Testing Decisions do nfe-emitir-feedback):
 *   A. patch no FormController.afterExecuteActionButton (Odoo 18:
 *      form_controller.js:640) com guarda nfe_emitir × nfe.documento;
 *   B. poll via ORM `nfe_observar_danfe` (método público — RPC) com teto;
 *   C. toast de autorizada ("disponível para impressão");
 *   D. AlertDialog "Erro na emissão da NF-e" com motivo + suporte;
 *   E. recibo falho ('ignorar') aborta em silêncio (core já mostra o erro);
 *   F. reload do registro (this.model.load) — os botões/campos dependem do
 *      documento_id que só chega no reload;
 *   G. peguntas do módulo: sem env.services.user / env._t (TypeError), os
 *      textos do feedback presentes.
 *
 * Rodar: node meu_modulo_fiscal/tests/test_nfe_emitir_feedback.js
 */
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const SOURCE_PATH = path.join(
    __dirname, "..", "static", "src", "js", "nfe_emitir_feedback.js",
);
const source = fs.readFileSync(SOURCE_PATH, "utf8");

const casos = [];
function caso(nome, condicao) {
    casos.push([nome, condicao]);
}

// ── A. Patch no ponto certo do core (Odoo 18) ───────────────────────────────
caso("header @odoo-module", source.startsWith("/** @odoo-module */"));
caso("importa patch de @web/core/utils/patch",
    source.includes('import { patch } from "@web/core/utils/patch";'));
caso("importa AlertDialog de @web/core/confirmation_dialog/confirmation_dialog",
    source.includes(
        'import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";'));
caso("importa FormController de @web/views/form/form_controller",
    source.includes('import { FormController } from "@web/views/form/form_controller";'));
caso("patch no FormController.prototype",
    source.includes("patch(FormController.prototype"));
caso("override de afterExecuteActionButton",
    source.includes("async afterExecuteActionButton(clickParams)"));
caso("guarda no botão nfe_emitir", source.includes('"nfe_emitir"'));
caso("guarda no modelo nfe.documento",
    source.includes('this.model.root.resModel === "nfe.documento"'));
caso("chama super.afterExecuteActionButton",
    source.includes("super.afterExecuteActionButton(...arguments)"));

// ── B. Poll com teto ────────────────────────────────────────────────────────
caso("poll chama o método público nfe_observar_danfe",
    source.includes("nfe_observar_danfe") &&
    source.includes('orm.call(\n                    "nfe.documento", "nfe_observar_danfe", [resId],'));
caso("MAX_TENTATIVAS = 15", source.includes("MAX_TENTATIVAS = 15;"));
caso("INTERVALO_MS = 2000", source.includes("INTERVALO_MS = 2000;"));
caso("loop continua enquanto processando",
    source.includes('resultado.status !== "processando"'));
caso("setTimeout entre tentativas", source.includes("setTimeout(resolve, INTERVALO_MS)"));

// ── C. Autorizada: toast de sucesso ────────────────────────────────────────
caso("toast de autorizada menciona impressão",
    source.includes("NF-e autorizada! O DANFE já está disponível para impressão"));
caso("toast de sucesso com type success",
    /title:\s*"NF-e emitida",\s*type:\s*"success"/.test(source));

// ── D. Rejeitada: pop-up de erro com motivo + suporte ─────────────────────
caso("pop-up com título Erro na emissão da NF-e",
    source.includes('title: "Erro na emissão da NF-e"'));
caso("pop-up cita o motivo devolvido",
    source.includes("(resultado.motivo ||"));
caso("pop-up orienta suporte",
    source.includes("Entre em contato com o suporte."));
caso("pop-up é AlertDialog", /dialogo\.add\(AlertDialog,\s*\{/.test(source));

// ── E. Recibo falho: aborta em silêncio ────────────────────────────────────
caso("ignorar aborta sem ruído",
    /status === "ignorar"/.test(source) &&
    source.indexOf('status === "ignorar"') < source.indexOf("this.model.load()"));

// ── F. Reload do registro nas saídas ───────────────────────────────────────
caso("reload via this.model.load()", source.includes("await this.model.load();"));
caso("reload DEPOIS do ignorar (só quando há desfecho)",
    source.indexOf("await this.model.load();") < source.indexOf('"rejeitada"'));

// ── G. Convenções do módulo ────────────────────────────────────────────────
caso("NÃO usa env.services.user (pitfall TypeError)",
    !source.includes("env.services.user"));
caso("NÃO chama env._t (pitfall TypeError) — menção em comentário é ok",
    !/(this\.)?env\._t\(/.test(source));
caso("timeout do poll gera aviso NF-e em processamento",
    source.includes("NF-e em processamento"));

let falhas = 0;
for (const [nome, ok] of casos) {
    console.log("%s  %s", ok ? "PASS" : "FAIL", nome);
    if (!ok) falhas++;
}
if (falhas) {
    console.log("\n%d caso(s) falharam.", falhas);
    process.exit(1);
}
console.log("\nContrato do nfe_emitir_feedback OK (%d casos).", casos.length);

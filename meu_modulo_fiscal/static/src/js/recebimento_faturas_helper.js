/** @odoo-module */
// Helpers puros do Recebimento com seleção múltipla de faturas.
//
// Módulo JS puro (sem Odoo) para ser testável em Node: formatação dos
// rótulos do popup e o resumo da seleção (quantidade + soma dos residuais
// marcados). O total PAGO só existe depois que o operador digita os valores —
// este módulo só lida com o estado de seleção.

/**
 * Formata um valor como moeda brasileira (R$ 1.234,56).
 * Aceita number/string/undefined; valores inválidos viram zero.
 */
export function formatarMoeda(valor) {
    const numero = Number(valor);
    const seguro = Number.isFinite(numero) ? numero : 0;
    return "R$ " + seguro.toFixed(2).replace(".", ",");
}

/**
 * Formata a data ISO 'YYYY-MM-DD' que vem do backend como 'DD/MM/AAAA'.
 * Sem data vira '—' (mesmo padrão dos comprovantes).
 */
export function formatarData(isoDate) {
    if (!isoDate) {
        return "—";
    }
    const [ano, mes, dia] = String(isoDate).split("-");
    if (!ano || !mes || !dia) {
        return "—";
    }
    return `${dia}/${mes}/${ano}`;
}

/** Rótulo do payment_state da fatura no popup. */
export function rotuloStatus(state) {
    if (state === "partial") {
        return "Parcial";
    }
    if (state === "not_paid") {
        return "Em aberto";
    }
    return state || "—";
}

/**
 * Resumo das faturas marcadas: quantidade e soma dos residuais.
 *
 * A soma é feita em CENTAVOS (inteiros) para não arrastar poeira de float
 * (0.1 + 0.2 → 0.3, não 0.30000000000000004). Este total é o "Selecionado"
 * do rodapé — estado de seleção, não o valor que será pago (DEC-009).
 */
export function resumoSelecao(faturas, ids) {
    const marcadas = (faturas || []).filter((f) => (ids || []).includes(f.id));
    const centavos = marcadas.reduce(
        (soma, f) => soma + Math.round(Number(f.amount_residual || 0) * 100),
        0
    );
    return {
        quantidade: marcadas.length,
        totalResidual: centavos / 100,
        faturas: marcadas,
    };
}

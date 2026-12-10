/** @odoo-module **/
/**
 * acessos_matriz.js — widget do campo `matriz` (feature acessos-consulta-matriz).
 *
 * Renderiza a consulta de acessos como matriz por área/app, no backend:
 *   - `acessos.consulta.pessoa`: uma linha por modelo, com os chips CRUD;
 *   - `acessos.modelo`: uma linha por pessoa (ticket 05).
 *
 * O payload vem de `acessos.servico` já pronto (DEC-013): este arquivo só
 * decide cor/rótulo e desenha. Todo texto editável (modelo, descrição, nome
 * de grupo, domínio) sai por `t-esc` — nunca `t-raw`/`Markup`.
 *
 * Bundle: web.assets_backend. NADA aqui vai para `point_of_sale._assets_pos`.
 */
import { Component, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * Ordem de exibição CRUD (spec: Consultar · Criar · Editar · Excluir).
 * Exportado para o teste Node conferir a ordem sem montar o componente.
 */
export const OPERACOES_CRUD = [
    { chave: "read", rotulo: "Consultar", icone: "fa fa-eye" },
    { chave: "create", rotulo: "Criar", icone: "fa fa-plus" },
    { chave: "write", rotulo: "Editar", icone: "fa fa-pencil" },
    { chave: "unlink", rotulo: "Excluir", icone: "fa fa-trash" },
];

/**
 * Classe do chip CRUD: ligado quando o direito existe, apagado quando não.
 * O texto do chip é sempre renderizado — a cor não carrega sentido sozinha.
 */
export function classeChip(concedido) {
    return concedido ? "o_acessos_chip_ligado" : "o_acessos_chip_apagado";
}

/** Tooltip do chip: repete em palavras o que a cor indica. */
export function tituloChip(operacao, concedido) {
    return concedido
        ? `${operacao}: direito concedido`
        : `${operacao}: sem este direito`;
}

/** Resumo textual da área ("3 modelos"), exibido recolhida ou não. */
export function resumoArea(quantidade) {
    const q = quantidade || 0;
    return q === 1 ? "1 modelo" : `${q} modelos`;
}

/**
 * Classe do chip de ORIGEM (DEC-014): perfil da ferramenta (verde-azulado),
 * grupo nativo (laranja) e ACL sem grupo (cor distinta das duas).
 */
export function classeOrigem(tipo) {
    if (tipo === "perfil") {
        return "o_acessos_origem_perfil";
    }
    if (tipo === "grupo") {
        return "o_acessos_origem_grupo";
    }
    return "o_acessos_origem_sem_grupo";
}

/** Ícone do chip de origem — a cor nunca carrega o significado sozinha. */
export function iconeOrigem(tipo) {
    if (tipo === "perfil") {
        return "fa fa-user-circle";
    }
    if (tipo === "grupo") {
        return "fa fa-users";
    }
    return "fa fa-unlock";
}

/** Type word of the origin chip, always shown next to the icon. */
export function rotuloTipoOrigem(tipo) {
    if (tipo === "perfil") {
        return "Perfil";
    }
    if (tipo === "grupo") {
        return "Grupo";
    }
    return "ACL sem grupo";
}

/** Texto visível do chip de origem ("Perfil: Operação de caixa"). */
export function rotuloOrigem(origem) {
    if (origem.tipo === "sem_grupo") {
        return "ACL sem grupo";
    }
    return `${rotuloTipoOrigem(origem.tipo)}: ${origem.rotulo}`;
}

/** Operações de um chip, na ordem CRUD ("Consultar, Editar"). */
export function textoOperacoes(operacoes) {
    const conjunto = new Set(operacoes || []);
    return OPERACOES_CRUD.filter((op) => conjunto.has(op.chave))
        .map((op) => op.rotulo)
        .join(", ") || "";
}

/**
 * Classe do chip de escopo. Só "Filtro específico" recebe destaque: é o
 * domínio que não foi traduzido e precisa ser conferido no detalhe.
 */
export function classeEscopo(classe) {
    return classe === "especifico" ? "o_acessos_escopo_especifico" : "";
}

/** Tooltip do escopo: o rótulo sempre vem acompanhado do caveat (DEC-005). */
export function tituloEscopo(escopo, caveat) {
    return caveat ? `${escopo.rotulo} · ${caveat}` : escopo.rotulo;
}

/** Tooltip do chip de origem: herança, operações e o limite da ACL sem grupo. */
export function tituloOrigem(origem) {
    const partes = [];
    if (origem.via && origem.via.length) {
        partes.push(`herdado de ${origem.via.join(", ")}`);
    }
    const operacoes = textoOperacoes(origem.operacoes);
    if (operacoes) {
        partes.push(`concede ${operacoes}`);
    }
    if (origem.tipo === "sem_grupo") {
        partes.push("vale para todos os usuários, inclusive portal/público");
    }
    return partes.join(" · ");
}

export class AcessosMatrizField extends Component {
    static template = "meu_modulo_fiscal.AcessosMatrizField";
    static props = { ...standardFieldProps };

    setup() {
        this.operacoes = OPERACOES_CRUD;
        // Áreas começam abertas; a escolha do operador vive só na tela.
        this.state = useState({ recolhidas: {} });
    }

    get dados() {
        return this.props.record.data[this.props.name] || {};
    }

    get apps() {
        return this.dados.apps || [];
    }

    get modo() {
        return this.dados.modo || "pessoa";
    }

    get caveat() {
        return this.dados.caveat || "";
    }

    get temDados() {
        return this.apps.length > 0;
    }

    estaRecolhida(area) {
        return Boolean(this.state.recolhidas[area]);
    }

    alternarArea(area) {
        this.state.recolhidas = {
            ...this.state.recolhidas,
            [area]: !this.state.recolhidas[area],
        };
    }

    resumo(app) {
        return resumoArea((app.linhas || []).length);
    }

    // ── Ponte para o template ────────────────────────────────────────────────
    // Owl avalia as expressões do template contra a INSTÂNCIA do componente:
    // funções importadas no módulo não estão no escopo. Estes métodos só
    // delegam aos helpers puros (que ficam exportados para o teste Node).
    classeChip(concedido) {
        return classeChip(concedido);
    }

    tituloChip(operacao, concedido) {
        return tituloChip(operacao, concedido);
    }

    textoOperacoes(operacoes) {
        return textoOperacoes(operacoes);
    }

    classeOrigem(tipo) {
        return classeOrigem(tipo);
    }

    iconeOrigem(tipo) {
        return iconeOrigem(tipo);
    }

    rotuloOrigem(origem) {
        return rotuloOrigem(origem);
    }

    tituloOrigem(origem) {
        return tituloOrigem(origem);
    }

    classeEscopo(classe) {
        return classeEscopo(classe);
    }

    tituloEscopo(escopo, caveat) {
        return tituloEscopo(escopo, caveat);
    }
}

registry.category("fields").add("acessos_matriz", {
    component: AcessosMatrizField,
    displayName: "Matriz de acessos",
    supportedTypes: ["json"],
});

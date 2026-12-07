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
    return quantidade === 1 ? "1 modelo" : `${quantidade} modelos`;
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
        return resumoArea(app.linhas.length);
    }
}

registry.category("fields").add("acessos_matriz", {
    component: AcessosMatrizField,
    displayName: "Matriz de acessos",
    supportedTypes: ["json"],
});

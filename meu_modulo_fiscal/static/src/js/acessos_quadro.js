/** @odoo-module **/
/**
 * acessos_quadro.js — quadro visual de acessos (fase 2: acessos-quadro-visual).
 *
 * Client action de página cheia, registrada na tag da view
 * (`meu_modulo_fiscal.acessos_quadro`). Três colunas: rail de pessoas, cards
 * de perfis e o painel "quem vê o quê" — este último REUSA o widget
 * `AcessosMatrizField` da fase 1 (DEC-021), sem cópia.
 *
 * Regra de ouro (DEC-023): o arrastar NUNCA aplica. Toda mudança passa pelo
 * wizard de prévia existente (`abrir_para_quadro`), que calcula a prévia e
 * devolve a action; só o "Aplicar" do wizard grava, com a assinatura
 * revalidada no servidor. Por isso o JS só chama três RPCs:
 *   `acessos.servico.quadro`, `acessos.servico.matriz_usuario` e
 *   `acessos.atribuir.perfil.abrir_para_quadro`.
 *
 * Bundle: web.assets_backend (depois de acessos_matriz.js). NADA aqui vai
 * para `point_of_sale._assets_pos` — o PDV não recebe asset novo.
 */
import { Component, onWillStart, useState } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";
import { AcessosMatrizField } from "@meu_modulo_fiscal/js/acessos_matriz";

export const TAG = "meu_modulo_fiscal.acessos_quadro";

/** RPCs permitidos — o guard estrutural do teste Node confere esta lista. */
export const RPCS_PERMITIDOS = [
    ["acessos.servico", "quadro"],
    ["acessos.servico", "matriz_usuario"],
    ["acessos.atribuir.perfil", "abrir_para_quadro"],
];

// ── Helpers puros (exportados para o teste Node) ────────────────────────────
// Nenhum helper usa `_t`: os testes avaliam o corpo da função fora do backend.

/** Texto de busca normalizado: sem acento e sem caixa. */
export function normalizar(texto) {
    return String(texto || "")
        .normalize("NFD")
        .replace(/[̀-ͯ]/g, "")
        .toLowerCase()
        .trim();
}

/** Filtra o rail por nome/login e pelo toggle "Sem perfil aplicado". */
export function filtrarPessoas(pessoas, busca, apenasSemPerfil) {
    const alvo = normalizar(busca);
    return (pessoas || []).filter((pessoa) => {
        if (apenasSemPerfil && !pessoa.sem_perfil) {
            return false;
        }
        if (!alvo) {
            return true;
        }
        return (
            normalizar(pessoa.name).includes(alvo)
            || normalizar(pessoa.login).includes(alvo)
        );
    });
}

/**
 * Badge da pessoa no rail. Os três casos carregam texto E ícone: a pessoa
 * protegida usa só o cadeado, porque o número de perfis não se aplica.
 */
export function badgePessoa(pessoa) {
    if (pessoa.protegida) {
        return {
            tipo: "protegida",
            classe: "o_acessos_badge_protegida",
            icone: "fa fa-lock",
            rotulo: "",
            titulo: "Conta protegida: não recebe perfis pelo painel.",
        };
    }
    if (pessoa.sem_perfil) {
        return {
            tipo: "alerta",
            classe: "o_acessos_badge_alerta",
            icone: "fa fa-exclamation",
            rotulo: "!",
            titulo:
                "Sem perfil aplicado — não significa sem acesso: a pessoa "
                + "pode ter grupos nativos.",
        };
    }
    return {
        tipo: "ok",
        classe: "o_acessos_badge_ok",
        icone: "fa fa-user",
        rotulo: String(pessoa.n_perfis_ativos),
        titulo: `${pessoa.n_perfis_ativos} perfil(is) ativo(s) aplicado(s).`,
    };
}

/** Rótulo do chip de desatualizados; vazio quando não há nenhum. */
export function rotuloDesatualizados(quantidade) {
    if (!quantidade) {
        return "";
    }
    return quantidade === 1
        ? "1 desatualizado"
        : `${quantidade} desatualizados`;
}

/** Contadores rotulados do card (singular/plural explícitos). */
export function contadoresCard(perfil) {
    return [
        {
            chave: "integrantes",
            valor: perfil.n_integrantes,
            rotulo: perfil.n_integrantes === 1
                ? "1 integrante"
                : `${perfil.n_integrantes} integrantes`,
            titulo:
                "Pessoas que receberam o perfil pela ferramenta; quem tem "
                + "os mesmos grupos por outra via não entra.",
        },
        {
            chave: "areas",
            valor: perfil.n_areas,
            rotulo: perfil.n_areas === 1
                ? "1 área"
                : `${perfil.n_areas} áreas`,
            titulo:
                "Áreas do catálogo em que o perfil concede algum direito.",
        },
        {
            chave: "modelos",
            valor: perfil.n_modelos,
            rotulo: perfil.n_modelos === 1
                ? "1 modelo"
                : `${perfil.n_modelos} modelos`,
            titulo:
                "Modelos do catálogo com ao menos um direito concedido "
                + "pelo perfil.",
        },
    ];
}

/** Classe do card: sólido (ativo) × tracejado (arquivado, DEC-028). */
export function classeCard(perfil) {
    return perfil.ativo
        ? "o_acessos_card o_acessos_card_ativo"
        : "o_acessos_card o_acessos_card_arquivado";
}

/** Perfis visíveis conforme o toggle "Mostrar arquivados". */
export function listaVisivel(perfis, mostrarArquivados) {
    return (perfis || []).filter(
        (perfil) => mostrarArquivados || perfil.ativo
    );
}

/** Texto do chip de área ("PDV · 4 modelos"). */
export function rotuloAreaCard(area) {
    return area.modelos === 1
        ? `${area.rotulo} · 1 modelo`
        : `${area.rotulo} · ${area.modelos} modelos`;
}

/**
 * A matriz da pessoa indica acessos de outras fontes quando alguma linha tem
 * origem do tipo 'grupo' (nativo) ou 'sem_grupo' (ACL pública). Perfil puro
 * não dispara o aviso (DEC-034).
 */
export function temOutrasFontes(matriz) {
    if (!matriz || !matriz.apps) {
        return false;
    }
    for (const app of matriz.apps) {
        for (const linha of app.linhas || []) {
            for (const origem of linha.origens || []) {
                if (origem.tipo === "grupo" || origem.tipo === "sem_grupo") {
                    return true;
                }
            }
        }
    }
    return false;
}

/** Inicial do avatar (sem depender de locale). */
export function inicial(nome) {
    return String(nome || "").trim().charAt(0).toUpperCase();
}

/**
 * Decisão do drop/botão (DEC-025, DEC-030, DEC-031) — a ÚNICA lógica de
 * decisão; o drag e o botão chamam a mesma função:
 *   protegida → toast; arquivado → toast; já tem e atualizado → toast;
 *   já tem e desatualizado → reaplicar; caso normal → atribuir.
 * Nada aqui grava: `abrir` só pede a prévia.
 */
export function decidirDrop(pessoa, perfil) {
    if (pessoa.protegida) {
        return {
            acao: "toast",
            mensagem:
                "Conta protegida: não recebe perfis pelo painel.",
        };
    }
    if (!perfil.ativo) {
        return {
            acao: "toast",
            mensagem: `O perfil "${perfil.name}" está arquivado e não pode `
                + "ser atribuído.",
        };
    }
    const vinculo = (pessoa.perfis || []).find(
        (item) => item.perfil_id === perfil.id
    );
    if (vinculo && !vinculo.desatualizado) {
        return {
            acao: "toast",
            mensagem: `${pessoa.name} já tem o perfil "${perfil.name}".`,
        };
    }
    if (vinculo) {
        return { acao: "abrir", atribuir: [perfil.id], retirar: [perfil.id] };
    }
    return { acao: "abrir", atribuir: [perfil.id], retirar: [] };
}

/**
 * Estado visual de um card durante o arrasto (classe + dica em palavras).
 * Elegível = o drop abre o wizard; negado = toast, nunca aplica.
 */
export function estadoDrop(pessoa, perfil) {
    if (pessoa.protegida) {
        return {
            elegivel: false,
            classe: "o_acessos_drop_negado",
            dica: "Conta protegida: não recebe perfis.",
        };
    }
    if (!perfil.ativo) {
        return {
            elegivel: false,
            classe: "o_acessos_drop_negado",
            dica: "Perfil arquivado: não pode ser atribuído.",
        };
    }
    const vinculo = (pessoa.perfis || []).find(
        (item) => item.perfil_id === perfil.id
    );
    if (vinculo && !vinculo.desatualizado) {
        return {
            elegivel: true,
            classe: "o_acessos_drop_ok",
            dica: "Já tem o perfil: soltar não altera nada.",
        };
    }
    if (vinculo) {
        return {
            elegivel: true,
            classe: "o_acessos_drop_ok",
            dica: "Soltar reaplica o perfil com prévia.",
        };
    }
    return {
        elegivel: true,
        classe: "o_acessos_drop_ok",
        dica: "Soltar abre a prévia de atribuição.",
    };
}

/**
 * Parâmetros do wizard para um integrante (ticket 06):
 *   retirar    → só retira (o retrato do vínculo define o que sai);
 *   reaplicar  → atribui e retira o mesmo perfil (atualiza o retrato).
 */
export function acaoIntegrante(integrante, tipo) {
    const perfilId = integrante.perfil_id;
    if (tipo === "reaplicar") {
        return { atribuir_ids: [perfilId], retirar_ids: [perfilId] };
    }
    return { atribuir_ids: [], retirar_ids: [perfilId] };
}

// ── Componente ──────────────────────────────────────────────────────────────
export class AcessosQuadro extends Component {
    static template = "meu_modulo_fiscal.AcessosQuadro";
    static components = { AcessosMatrizField, Dropdown, DropdownItem };
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        // O arrasto é só com ponteiro fino (DEC-030); os botões cobrem o resto.
        this.arrastoHabilitado = !window.matchMedia("(pointer: coarse)")
            .matches;
        this._matrizToken = 0;
        this.state = useState({
            carregando: true,
            erro: "",
            negado: false,
            dados: {
                resumo: { pessoas: 0, sem_perfil: 0, desatualizados: 0 },
                pessoas: [],
                perfis: [],
            },
            busca: "",
            apenasSemPerfil: false,
            mostrarArquivados: false,
            expandidos: {},
            selecionadaId: null,
            matriz: null,
            carregandoMatriz: false,
            erroMatriz: "",
            arrastandoId: null,
            alvoId: null,
            abaAtiva: "pessoa",
            editando: false,
            adicionar: [],
            remover: [],
            processandoWizard: false,
        });
        onWillStart(() => this.recarregar());
    }

    // ── Dados ────────────────────────────────────────────────────────────────
    async recarregar() {
        this.state.carregando = true;
        this.state.erro = "";
        try {
            const dados = await this.orm.call("acessos.servico", "quadro", []);
            this.state.dados = dados;
            this.state.negado = false;
            const pessoas = dados.pessoas || [];
            if (
                this.state.selecionadaId
                && !pessoas.some(
                    (pessoa) => pessoa.id === this.state.selecionadaId
                )
            ) {
                // A pessoa saiu da lista: o painel não pode continuar com
                // dados de alguém que não está mais no quadro.
                this.state.selecionadaId = null;
                this.state.matriz = null;
            }
            if (this.state.selecionadaId) {
                await this.carregarMatriz(this.state.selecionadaId);
            }
        } catch (error) {
            if (this._ehAccessError(error)) {
                this.state.negado = true;
                this.state.dados = {
                    resumo: { pessoas: 0, sem_perfil: 0, desatualizados: 0 },
                    pessoas: [],
                    perfis: [],
                };
            } else {
                this.state.erro = this.mensagemErro(error);
            }
        } finally {
            this.state.carregando = false;
        }
    }

    async carregarMatriz(usuarioId) {
        // Corrida de cliques: só a resposta da última pessoa selecionada vale.
        const token = ++this._matrizToken;
        this.state.carregandoMatriz = true;
        this.state.erroMatriz = "";
        this.state.matriz = null;
        try {
            const matriz = await this.orm.call(
                "acessos.servico", "matriz_usuario", [usuarioId]
            );
            if (token === this._matrizToken) {
                this.state.matriz = matriz;
            }
        } catch (error) {
            if (token !== this._matrizToken) {
                return;
            }
            if (this._ehAccessError(error)) {
                this.state.negado = true;
            } else {
                this.state.erroMatriz = this.mensagemErro(error);
            }
        } finally {
            if (token === this._matrizToken) {
                this.state.carregandoMatriz = false;
            }
        }
    }

    async selecionarPessoa(pessoa) {
        this.cancelarEdicao();
        this.state.selecionadaId = pessoa.id;
        await this.carregarMatriz(pessoa.id);
    }

    async selecionarPorId(usuarioId) {
        const pessoa = this.pessoaPorId(usuarioId);
        if (pessoa) {
            await this.selecionarPessoa(pessoa);
        }
    }

    fecharPainel() {
        this._matrizToken++;
        this.state.selecionadaId = null;
        this.state.matriz = null;
        this.state.erroMatriz = "";
        this.state.carregandoMatriz = false;
    }

    alternarAba(aba) {
        this.state.abaAtiva = aba;
    }

    pessoaPorId(usuarioId) {
        return (this.state.dados.pessoas || []).find(
            (pessoa) => pessoa.id === usuarioId
        );
    }

    // ── Getters do template ──────────────────────────────────────────────────
    get resumo() {
        return this.state.dados.resumo;
    }

    get pessoasVisiveis() {
        return filtrarPessoas(
            this.state.dados.pessoas,
            this.state.busca,
            this.state.apenasSemPerfil
        );
    }

    get perfisVisiveis() {
        return listaVisivel(
            this.state.dados.perfis, this.state.mostrarArquivados
        );
    }

    get perfisAtivos() {
        return (this.state.dados.perfis || []).filter(
            (perfil) => perfil.ativo
        );
    }

    get selecionada() {
        return this.pessoaPorId(this.state.selecionadaId);
    }

    get selecionadaTemOutrasFontes() {
        // Se a matriz ainda não carregou, confia na flag do payload do quadro
        // (grupos nativos além dos aplicados pela ferramenta).
        if (this.state.matriz) {
            return temOutrasFontes(this.state.matriz);
        }
        const pessoa = this.selecionada;
        return pessoa ? Boolean(pessoa.tem_outras_fontes) : false;
    }

    get rotuloSemPerfil() {
        return `${this.resumo.sem_perfil} sem perfil aplicado`;
    }

    // ── Edição inline de perfis (DEC-035) ────────────────────────────────────
    get perfisAplicadosVisiveis() {
        const pessoa = this.selecionada;
        if (!pessoa) {
            return [];
        }
        const perfis = pessoa.perfis || [];
        const removendo = new Set(this.state.remover);
        return perfis.filter(
            (perfil) => !removendo.has(perfil.perfil_id)
        );
    }

    get perfisDisponiveis() {
        const pessoa = this.selecionada;
        if (!pessoa) {
            return [];
        }
        const aplicados = new Set(
            (pessoa.perfis || []).map((perfil) => perfil.perfil_id)
        );
        const adicionando = new Set(this.state.adicionar);
        return (this.state.dados.perfis || []).filter(
            (perfil) =>
                perfil.ativo
                && !aplicados.has(perfil.id)
                && !adicionando.has(perfil.id)
        );
    }

    iniciarEdicao() {
        this.state.editando = true;
        this.state.adicionar = [];
        this.state.remover = [];
    }

    cancelarEdicao() {
        this.state.editando = false;
        this.state.adicionar = [];
        this.state.remover = [];
    }

    async salvarEdicao() {
        const pessoa = this.selecionada;
        if (!pessoa) {
            return;
        }
        this.state.editando = false;
        const adicionar = [...this.state.adicionar];
        const remover = [...this.state.remover];
        this.state.adicionar = [];
        this.state.remover = [];
        if (adicionar.length || remover.length) {
            await this.abrirPrevia(pessoa.id, adicionar, remover);
        }
    }

    adicionarPerfil(ev) {
        const perfilId = parseInt(ev.target.value, 10);
        if (!perfilId) {
            return;
        }
        if (!this.state.adicionar.includes(perfilId)) {
            this.state.adicionar.push(perfilId);
        }
        ev.target.value = "";
    }

    removerPerfil(perfilPessoa) {
        const id = perfilPessoa.perfil_id;
        const idxAdicionar = this.state.adicionar.indexOf(id);
        if (idxAdicionar >= 0) {
            this.state.adicionar.splice(idxAdicionar, 1);
            return;
        }
        if (!this.state.remover.includes(id)) {
            this.state.remover.push(id);
        }
    }

    // ── Filtros ──────────────────────────────────────────────────────────────
    alternarSemPerfil() {
        this.state.apenasSemPerfil = !this.state.apenasSemPerfil;
    }

    alternarExpandido(perfilId) {
        this.state.expandidos = {
            ...this.state.expandidos,
            [perfilId]: !this.state.expandidos[perfilId],
        };
    }

    estaExpandido(perfilId) {
        return Boolean(this.state.expandidos[perfilId]);
    }

    // ── Navegação ────────────────────────────────────────────────────────────
    abrirPerfil(perfil) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "acessos.perfil",
            res_id: perfil.id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    abrirListaPerfis() {
        return this.action.doAction("meu_modulo_fiscal.action_acessos_perfis");
    }

    // ── Prévia (único caminho de escrita: o wizard) ──────────────────────────
    async abrirPrevia(usuarioId, atribuirIds, retirarIds) {
        this.state.processandoWizard = true;
        try {
            const acao = await this.orm.call(
                "acessos.atribuir.perfil",
                "abrir_para_quadro",
                [usuarioId, atribuirIds || [], retirarIds || []]
            );
            await this.action.doAction(acao, {
                onClose: () => this.recarregar(),
            });
        } catch (error) {
            this.mostrarToast(this.mensagemErro(error), "danger");
        } finally {
            this.state.processandoWizard = false;
        }
    }

    async executarDecisao(pessoa, perfil, decisao) {
        if (decisao.acao === "toast") {
            this.mostrarToast(decisao.mensagem, "warning");
            return;
        }
        await this.abrirPrevia(pessoa.id, decisao.atribuir, decisao.retirar);
    }

    async atribuirPerfil(pessoa, perfil) {
        await this.executarDecisao(
            pessoa, perfil, decidirDrop(pessoa, perfil)
        );
    }

    async abrirIntegrante(integrante, tipo) {
        const acao = acaoIntegrante(integrante, tipo);
        await this.abrirPrevia(
            integrante.usuario_id, acao.atribuir_ids, acao.retirar_ids
        );
    }

    // ── Drag & drop (DEC-033) ────────────────────────────────────────────────
    podeArrastar(pessoa) {
        return this.arrastoHabilitado && !pessoa.protegida;
    }

    onDragStart(ev, pessoa) {
        if (!this.podeArrastar(pessoa)) {
            // Conta protegida: cancela o gesto e explica em palavras
            // (o cadeado sozinho não basta).
            ev.preventDefault();
            this.mostrarToast(
                "Conta protegida: não recebe perfis pelo painel.", "warning"
            );
            return;
        }
        this.state.arrastandoId = pessoa.id;
        // O Firefox só inicia o arrasto com algum dado; nada sensível vai.
        ev.dataTransfer.setData("text/plain", String(pessoa.id));
        ev.dataTransfer.effectAllowed = "copy";
    }

    onDragEnd() {
        this.state.arrastandoId = null;
        this.state.alvoId = null;
    }

    onDragOver(ev, perfil) {
        if (!this.state.arrastandoId) {
            return;
        }
        const pessoa = this.pessoaPorId(this.state.arrastandoId);
        if (!pessoa) {
            return;
        }
        // Sempre permite o drop para conseguir AVISAR (toast) nos casos
        // negados; quem decide o efeito é `decidirDrop`, nunca o gesto.
        ev.preventDefault();
        const estado = estadoDrop(pessoa, perfil);
        ev.dataTransfer.dropEffect = estado.elegivel ? "copy" : "none";
        if (this.state.alvoId !== perfil.id) {
            this.state.alvoId = perfil.id;
        }
    }

    onDragLeave(perfil) {
        if (this.state.alvoId === perfil.id) {
            this.state.alvoId = null;
        }
    }

    async onDrop(ev, perfil) {
        ev.preventDefault();
        const pessoa = this.pessoaPorId(this.state.arrastandoId);
        this.state.arrastandoId = null;
        this.state.alvoId = null;
        if (!pessoa) {
            return;
        }
        await this.executarDecisao(pessoa, perfil, decidirDrop(pessoa, perfil));
    }

    // ── Apoio ────────────────────────────────────────────────────────────────
    mostrarToast(mensagem, tipo) {
        this.notification.add(mensagem, { type: tipo || "warning" });
    }

    mensagemErro(error) {
        return (
            error?.data?.message
            || error?.message
            || "Não foi possível concluir a operação."
        );
    }

    _ehAccessError(error) {
        return Boolean(
            error?.data?.name
            && String(error.data.name).includes("AccessError")
        );
    }

    // ── Ponte para o template (helpers puros) ────────────────────────────────
    badgePessoa(pessoa) {
        return badgePessoa(pessoa);
    }

    contadoresCard(perfil) {
        return contadoresCard(perfil);
    }

    classeCard(perfil) {
        return classeCard(perfil);
    }

    rotuloAreaCard(area) {
        return rotuloAreaCard(area);
    }

    rotuloDesatualizados(quantidade) {
        return rotuloDesatualizados(quantidade);
    }

    temOutrasFontes(matriz) {
        return temOutrasFontes(matriz);
    }

    inicial(nome) {
        return inicial(nome);
    }

    estadoDrop(pessoa, perfil) {
        return estadoDrop(pessoa, perfil);
    }

    classeDropCard(perfil) {
        if (!this.state.arrastandoId) {
            return "";
        }
        const pessoa = this.pessoaPorId(this.state.arrastandoId);
        return pessoa ? estadoDrop(pessoa, perfil).classe : "";
    }

    dicaDropCard(perfil) {
        if (!this.state.arrastandoId) {
            return "";
        }
        const pessoa = this.pessoaPorId(this.state.arrastandoId);
        return pessoa ? estadoDrop(pessoa, perfil).dica : "";
    }

    classeAlvo(perfil) {
        return this.state.alvoId === perfil.id ? "o_acessos_drop_alvo" : "";
    }
}

registry.category("actions").add(TAG, AcessosQuadro);

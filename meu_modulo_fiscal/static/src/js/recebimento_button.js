/** @odoo-module */
import { Navbar } from "@point_of_sale/app/navbar/navbar";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { renderToElement } from "@web/core/utils/render";
import { PartnerList } from "@point_of_sale/app/screens/partner_list/partner_list";
import { SelectionPopup } from "@point_of_sale/app/utils/input_popups/selection_popup";
import { NumberPopup } from "@point_of_sale/app/utils/input_popups/number_popup";
import { makeAwaitable, ask } from "@point_of_sale/app/store/make_awaitable_dialog";
import { RecebimentoFaturasPopup } from "./recebimento_faturas_popup";
import { formatarMoeda } from "./recebimento_faturas_helper";
import { printFallback } from "./receipt_print_helper";
import { solicitarRefreshSnapshot } from "./fechamento_outbox";

patch(Navbar.prototype, {
    setup() {
        super.setup();
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.orm = useService("orm");
    },

    async showRecebimento() {
        console.log("[RECEBIMENTO] Botao clicado");

        // ── 1. Selecionar cliente via PartnerList ───────────────────────────────
        const selectedPartner = await makeAwaitable(this.dialog, PartnerList, {
            partner: null,
        });

        if (!selectedPartner) {
            // Operador fechou o popup sem selecionar ninguém
            return;
        }

        // ── 2. Buscar faturas em aberto do parceiro via ORM (SERVER-FIRST) ──────
        // pos.session.faturas_aberto_data devolve a lista E o total em aberto
        // de TODAS as faturas (não só da página) + a flag de truncamento.
        let faturasData = null;
        try {
            faturasData = await this.orm.call(
                "pos.session",
                "faturas_aberto_data",
                [[selectedPartner.id]]
            );
        } catch (e) {
            console.error("[RECEBIMENTO] Erro ao buscar faturas:", e);
            this.notification.add("Erro ao consultar faturas do cliente.", { type: "danger" });
            return;
        }
        const invoices = faturasData ? faturasData.faturas : [];

        if (!invoices || invoices.length === 0) {
            this.notification.add(
                `Nenhuma fatura em aberto para ${selectedPartner.name}.`,
                { type: "warning" }
            );
            return;
        }

        // ── 3. Popup de MÚLTIPLA seleção (uma caixinha por fatura) ──────────────
        const selecao = await makeAwaitable(this.dialog, RecebimentoFaturasPopup, {
            title: `Faturas em aberto — ${selectedPartner.name}`,
            faturas: invoices,
            totalLabel: `Total em aberto: ${formatarMoeda(faturasData.total_residual)}`,
            truncado: !!faturasData.truncado,
        });

        if (!selecao) {
            // Operador cancelou a seleção
            return;
        }
        const marcadas = selecao.faturas || [];
        if (marcadas.length === 0) {
            return;
        }

        // ── 4. Um NumberPopup por fatura marcada (DEC-001) ────────────────────
        // Cancelar em QUALQUER um aborta o lote inteiro: nada é registrado
        // (DEC-005).
        const linhas = [];
        for (const invoice of marcadas) {
            const amountResidual = invoice.amount_residual;
            let amount = null;
            while (true) {
                const rawValue = await makeAwaitable(this.dialog, NumberPopup, {
                    title: `Valor a receber — ${invoice.name}`,
                    startingValue: amountResidual.toFixed(2),
                    confirmButtonLabel: "OK",
                });

                if (!rawValue) {
                    // Operador cancelou o NumberPopup → aborta o lote
                    return;
                }

                const parsed = parseFloat(rawValue);
                if (isNaN(parsed)) {
                    this.notification.add("Valor inválido. Digite um número.", { type: "warning" });
                    continue;
                }

                amount = Math.round(parsed * 100) / 100;

                if (amount <= 0) {
                    this.notification.add("Valor inválido. Digite um valor maior que zero.", { type: "warning" });
                    continue;
                }

                // Alinhado com o backend (tolerância de R$ 0,001)
                if (amount < 1.0) {
                    this.notification.add("Valor mínimo de R$ 1,00", { type: "warning" });
                    continue;
                }

                if (amount > amountResidual + 0.001) {
                    this.notification.add("Valor superior ao saldo da fatura (R$ " + amountResidual.toFixed(2) + ")", { type: "warning" });
                    continue;
                }

                break;
            }
            linhas.push({ invoice, amount });
        }

        // ── 5. Forma de pagamento do LOTE (uma só, DEC-008) ───────────────────
        // Métodos configurados no caixa, excluindo pay_later (DEC-003 da
        // feature original): recebimento de fatura não gera NFC-e.
        const paymentMethods = this.pos.models["pos.payment.method"].getAll().filter(
            (pm) => pm.type !== "pay_later"
        );

        if (paymentMethods.length === 0) {
            this.notification.add(
                "Nenhuma forma de pagamento disponível no caixa.",
                { type: "warning" }
            );
            return;
        }

        const methodItems = paymentMethods.map((pm) => ({
            id: pm.id,
            label: pm.name,
            item: pm,
        }));

        const selectedMethodItem = await makeAwaitable(this.dialog, SelectionPopup, {
            title: "Forma de Pagamento",
            list: methodItems,
        });

        if (!selectedMethodItem) {
            // Operador cancelou a seleção do método
            return;
        }

        const selectedMethod = selectedMethodItem;

        // ── 6. Confirmar o lote (lista de faturas + total) ────────────────────
        const totalCentavos = linhas.reduce(
            (soma, linha) => soma + Math.round(linha.amount * 100),
            0
        );
        const total = totalCentavos / 100;
        const detalhe = linhas
            .map((linha) => `${linha.invoice.name}: ${formatarMoeda(linha.amount)}`)
            .join("\n");

        const confirmed = await ask(this.dialog, {
            title: "Confirmar Recebimento",
            body: `Confirma o recebimento de:\n${detalhe}\nTotal: ${formatarMoeda(total)} via ${selectedMethod.name}?`,
            confirmLabel: "Confirmar",
            cancelLabel: "Cancelar",
        });

        if (!confirmed) {
            return;
        }

        // ── 7. Chamar o backend: UM lote, UMA transação (DEC-004) ─────────────
        let response;
        try {
            this.env.services.ui.block({ message: "Registrando recebimento..." });
            response = await this.orm.call(
                "pos.session",
                "create_recebimentos",
                [
                    [this.pos.session.id],
                    linhas.map((linha) => ({
                        invoice_id: linha.invoice.id,
                        amount: Math.round(linha.amount * 100) / 100,
                    })),
                    selectedMethod.id,
                ]
            );
        } catch (e) {
            console.error("[RECEBIMENTO] Erro ao registrar recebimento:", e);
            // Erro de validação do backend (nomeia a fatura) sobe na mensagem;
            // falha de rede/desconhecida cai na mensagem genérica.
            const msg =
                (e && e.data && e.data.message) ||
                "Erro ao registrar recebimento. Verifique a conexão e tente novamente.";
            this.notification.add(msg, { type: "danger" });
            return;
        } finally {
            this.env.services.ui.unblock();
        }

        // ── 8. Resultado: UM comprovante para o lote (DEC-002/DEC-012) ────────
        if (response && response.success) {
            // O lote altera o saldo do caixa: refresca o snapshot do fechamento
            // offline UMA única vez, independentemente do número de faturas.
            solicitarRefreshSnapshot();
            try {
                await this._printComprovante(response.comprovante);
            } catch (e) {
                console.error("[COMPROVANTE] Erro ao imprimir comprovante:", e);
            }
            const reprint = await ask(this.dialog, {
                title: "Pagamento registrado",
                body: `${linhas.length} fatura(s) — ${formatarMoeda(response.comprovante.valor_total)}`,
                confirmLabel: "OK",
                cancelLabel: "Reimprimir",
            });
            if (reprint === false && response.comprovante) {
                // Reimprimir sem nova RPC (re-render + print)
                await this._printComprovante(response.comprovante);
            }
        } else {
            const msg = (response && response.message) || "Erro desconhecido no recebimento.";
            console.error("[RECEBIMENTO] Falha retornada pelo backend:", msg);
            this.notification.add(msg, { type: "danger" });
        }
    },

    /**
     * Monta os dados do comprovante, renderiza o template OWL e imprime na
     * térmica (com fallback window.print via printFallback). Retorna o elemento
     * DOM renderizado — permite reimpressão sem nova RPC (DEC-002).
     *
     * Reutiliza o mesmo mecanismo do fechamento de caixa: renderToElement +
     * printer.printReceipt + printFallback (Boundary "Always do" da spec).
     */
    async _printComprovante(comprovante) {
        const data = {
            empresa: {
                nome: this.pos.company.name || '',
                cnpj: this.pos.company.x_cnpj || '',
                endereco_linha1: this.pos.company.x_endereco_linha1 || '',
                endereco_linha2: this.pos.company.x_endereco_linha2 || '',
            },
            comprovante,
        };
        const report = renderToElement("meu_modulo.ComprovanteParcialReceipt", {
            data,
            formatCurrency: this.env.utils.formatCurrency,
        });
        const printer = this.hardwareProxy.printer;
        if (printer) {
            const { successful } = await printer.printReceipt(report);
            if (!successful) {
                console.warn("[COMPROVANTE] Impressora falhou, usando window.print");
                printFallback(report, "Comprovante de Pagamento");
            }
        } else {
            console.log("[COMPROVANTE] Sem impressora, usando window.print");
            printFallback(report, "Comprovante de Pagamento");
        }
        return report;
    },
});

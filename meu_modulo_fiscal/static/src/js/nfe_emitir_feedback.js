/** @odoo-module */
/**
 * nfe_emitir_feedback.js — feedback do desfecho na hora do clique Emitir.
 *
 * O operador aperta **Emitir** (nfe.documento) e o botão fica indisponível
 * até chegar o DESFECHO da emissão (não o recibo de fila):
 *   - autorizada → toast de sucesso ("já disponível para impressão");
 *   - rejeitada  → pop-up de erro com o motivo devolvido pelo middleware
 *                  e orientação de suporte;
 *   - demora sem desfecho → aviso informativo (nota segue 'enviada'; o botão
 *     Imprimir NF-e revela o desfecho depois, inclusive o motivo da recusa).
 *
 * Mecânica core (Odoo 18, verificado na árvore local):
 *   - addons/web/static/src/views/view_button/view_button_hook.js —
 *     onClickViewButton envolve o fluxo em executeButtonCallback(), que
 *     DESABILITA todos os botões do form enquanto a promise roda, e o hook
 *     afterExecuteAction (FormController.afterExecuteActionButton,
 *     form_controller.js:640) ainda executa DENTRO desse envoltório — o
 *     polling portanto mantém o form travado até o desfecho do middleware.
 *   - doActionButton falhou (ex.: recusa 422 no POST)? o core rejeita,
 *     afterExecuteAction AINDA roda e o erro re-propaga — o método servidor
 *     devolve {'ignorar'} nesse caso (recibo não caiu) e o fluxo aborta sem
 *     duplicar o pop-up de erro do core.
 *
 * Convenções do módulo: `user` NÃO é env.services/user e `_t` NÃO é env._t
 * (TypeError reading 'context' — ver picking_print_helper.js:33-37); as
 * strings ficam em PT-BR literal, o módulo é pt-BR por natureza.
 */
import { patch } from "@web/core/utils/patch";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { FormController } from "@web/views/form/form_controller";

const INTERVALO_MS = 2000;
const MAX_TENTATIVAS = 15;

patch(FormController.prototype, {
    /**
     * Depois do POST do **Emitir** (botão de objeto): ainda sob os botões
     * desabilitados, consulta o desfecho no middleware e decide o feedback.
     * Outros botões (Validar/Imprimir NF-e/Atualizar...) não entram aqui.
     *
     * @param {{ name?: string }} clickParams
     */
    async afterExecuteActionButton(clickParams) {
        if (
            clickParams?.name === "nfe_emitir" &&
            this.model.root.resModel === "nfe.documento"
        ) {
            await this.nfeAguardarDesfecho();
        }
        await super.afterExecuteActionButton(...arguments);
    },

    /**
     * Consulta o desfecho (nfe_observar_danfe) até MAX_TENTATIVAS, sempre
     * recarregando o registro no fim — o botão Imprimir NF-e e o grupo do
     * middleware dependem de nfe_middleware_documento_id que só entra no
     * registro do cliente depois do reload.
     */
    async nfeAguardarDesfecho() {
        const notificacao = this.env.services.notification;
        const dialogo = this.env.services.dialog;
        const resId = this.model.root.resId;
        let resultado = null;

        for (let tentativa = 0; tentativa < MAX_TENTATIVAS; tentativa++) {
            try {
                resultado = await this.env.services.orm.call(
                    "nfe.documento", "nfe_observar_danfe", [resId],
                );
            } catch (_e) {
                resultado = null;
            }
            if (resultado && resultado.status !== "processando") {
                break;
            }
            await new Promise((resolve) => setTimeout(resolve, INTERVALO_MS));
        }

        // Recibo não caiu: o core já mostrou o erro do clique. Sem ruído.
        if (resultado && resultado.status === "ignorar") {
            return;
        }

        // Recarrega o registro com o estado pós-emissão (enviada, documento
        // no middleware, anexo se pronto).
        await this.model.load();

        if (resultado && resultado.status === "pronto") {
            notificacao.add(
                "NF-e autorizada! O DANFE já está disponível para impressão — " +
                "use o botão Imprimir NF-e.",
                { title: "NF-e emitida", type: "success" },
            );
            return;
        }

        if (resultado && resultado.status === "rejeitada") {
            dialogo.add(AlertDialog, {
                title: "Erro na emissão da NF-e",
                body:
                    "A emissão não foi autorizada: " +
                    (resultado.motivo || "sem motivo informado pelo middleware.") +
                    "\nEntre em contato com o suporte.",
                confirmLabel: "Fechar",
            });
            return;
        }

        notificacao.add(
            "A autorização da NF-e ainda não chegou (nota enviada ao " +
            "middleware). Em instantes, o botão Imprimir NF-e abre o DANFE " +
            "se autorizada — ou mostra o motivo, se rejeitada.",
            { title: "NF-e em processamento", type: "info" },
        );
    },
});

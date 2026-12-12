/** @odoo-module */
import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import {
    formatarData,
    formatarMoeda,
    resumoSelecao,
    rotuloStatus,
} from "./recebimento_faturas_helper";

/**
 * Popup de MÚLTIPLA seleção de faturas do Recebimento do PDV.
 *
 * NÃO estende o SelectionPopup do core (DEC-014): o contrato dele fecha e
 * devolve um único payload no clique, incompatível com caixinhas. Reusa o
 * Dialog do core e o mesmo padrão visual/rodapé do popup com total anterior.
 *
 * O payload devolvido pelo `getPayload` (via makeAwaitable) é
 * `{ faturas: [...faturas marcadas...] }`. Cancelar fecha sem payload.
 *
 * Sem atalhos de teclado (DEC-003): a operação é mouse/touch.
 */
export class RecebimentoFaturasPopup extends Component {
    static template = "meu_modulo_fiscal.RecebimentoFaturasPopup";
    static components = { Dialog };
    static props = {
        title: { type: String, optional: true },
        faturas: { type: Array },
        totalLabel: { type: String, optional: true },
        truncado: { type: Boolean, optional: true },
        getPayload: Function,
        close: Function,
    };
    static defaultProps = {
        title: "",
        totalLabel: "",
        truncado: false,
    };

    setup() {
        this.state = useState({ ids: [] });
    }

    get resumo() {
        return resumoSelecao(this.props.faturas, this.state.ids);
    }

    estaMarcada(id) {
        return this.state.ids.includes(id);
    }

    alternar(id) {
        this.state.ids = this.estaMarcada(id)
            ? this.state.ids.filter((marcado) => marcado !== id)
            : [...this.state.ids, id];
    }

    confirmar() {
        if (!this.state.ids.length) {
            return;
        }
        this.props.getPayload({ faturas: this.resumo.faturas });
        this.props.close();
    }

    // Wrappers para o template (funções importadas não são visíveis no QWeb)
    formatarMoeda(valor) {
        return formatarMoeda(valor);
    }
    formatarData(data) {
        return formatarData(data);
    }
    rotuloStatus(state) {
        return rotuloStatus(state);
    }
}

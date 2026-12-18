/** @odoo-module */
/**
 * Extensão do pedido do PDV (Odoo 18) para os totais e o cupom.
 *
 * Persistência (spec §1 — percurso nativo):
 *   - `PosOrder` é um modelo relacional do core; `serialize({ orm: true })`
 *     (related_models.js:190-260) percorre `modelFields` e envia todos os
 *     campos armazenados para `pos.order.sync_from_ui`
 *     (pos_store.js:1223-1225) → `_process_order` (pos_order.py:67) → ORM.
 *   - `modelFields` vêm de `_load_pos_data_relations` (pos_session.py:105),
 *     filtrados por `_load_pos_data_fields` (pos_load_mixin.py:10). Em
 *     `pos.order` o mixin devolve [] e a lista vazia significa TODOS os campos
 *     (spec §1), então os x_* já entram na leitura e na volta do RPC
 *     (`read_pos_data`, pos_order.py:1134).
 *   - A persistência local usa o mesmo `record.serialize()`
 *     (data_service.js:139).
 *
 * Hooks legados aposentados: `export_as_JSON` e `init_from_JSON` não existem
 * no core 18.0 (0 ocorrências nos 610 addons da árvore) e não têm chamador;
 * mantê-los só criava um `super` inexistente à espera de um clique. Para que
 * um campo novo do operador persista, basta ele ser campo armazenado de
 * `pos.order` — não há mais lista manual de sincronização.
 *
 * `export_for_printing` permanece: é o contrato do recibo. O core chama
 * `order.export_for_printing(...)` em `pos_store.js:1584` (getPrintingData) e
 * o XML `order_receipt.xml` lê o dict retornado.
 */

import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { patch } from "@web/core/utils/patch";

patch(PosOrder.prototype, {

    /**
     * Patch no getter taxTotals para adicionar o acréscimo (surtaxa)
     * no total geral do pedido e ajustar o saldo restante de pagamento.
     */
    get taxTotals() {
        const taxTotals = super.taxTotals;
        const acrescimo = this.x_amount_other_value || 0.0;
        if (acrescimo > 0.0) {
            taxTotals.order_total += acrescimo;
            taxTotals.order_remaining += acrescimo;

            const remaining_with_rounding = taxTotals.order_remaining + (taxTotals.order_rounding || 0.0);
            taxTotals.order_has_zero_remaining = Math.abs(remaining_with_rounding) < 0.00001;
        }
        const desconto = this.x_discount_value || 0.0;
        if (desconto > 0.0) {
            taxTotals.order_total -= desconto;
            taxTotals.order_remaining -= desconto;

            const remaining_with_rounding = taxTotals.order_remaining + (taxTotals.order_rounding || 0.0);
            taxTotals.order_has_zero_remaining = Math.abs(remaining_with_rounding) < 0.00001;
        }
        return taxTotals;
    },

    /**
     * @override
     * Chamado na Tela de Recibo, monta o dicionário que o XML `order_receipt.xml`
     * consegue ler para imprimir o cupom térmico (DANFE NFC-e).
     * Aqui tratamos a lógica visual de contagem, mascara de linhas e renderização do QR Code em Base64.
     */
    export_for_printing() {
        const result = super.export_for_printing(...arguments);

        const orderlines = this.get_orderlines();
        let qtd_itens = 0;

        // Identifica o produto de desconto global (pos_discount) para filtrar do DANFE.
        // No padrão SEFAZ, desconto é vDesc (campo de total), não item.
        // Duplicação intencional: mesma lógica de filtro existe em pos_order.py
        // _prepare_nfce_payload (backend) e aqui (frontend) — ver skill brazilian-fiscal-nfe.
        // A duplicação é aceitável porque o backend alimenta o webhook (Focus NFe) e o
        // frontend monta o DANFE impresso — contextos distintos, sem shared runtime.
        const discountProduct = this.config.discount_product_id;
        let descontoGlobal = 0.0;

        // Limpeza dos métodos de pagamento para o rodape do Danfe
        const metodosMap = {};
        for (const p of result.paymentlines) {
            const nome = p.name;
            if (!metodosMap[nome]) {
                metodosMap[nome] = { metodo_nome: nome, metodo_valor: 0 };
            }
            metodosMap[nome].metodo_valor += p.amount;
        }
        const metodos = Object.values(metodosMap);

        // Filtra linhas de desconto global — não são itens do DANFE (padrão SEFAZ: vDesc, não item)
        const danfe_items = orderlines
            .filter((line) => {
                const product = line.get_product();
                if (discountProduct && product.id === discountProduct.id) {
                    descontoGlobal += Math.abs(line.get_price_with_tax());
                    return false;
                }
                return true;
            })
            .map((line, index) => {
                qtd_itens += line.get_quantity();
                const product = line.get_product();
                return {
                    index: String(index + 1).padStart(3, '0'),
                    code: product.barcode || 'SEM CÓDIGO',
                    description: product.display_name,
                    qntd: line.get_quantity(),
                    unit: line.get_unit() ? line.get_unit().name : 'UN',
                    vlr_unit: line.get_unit_price(),
                    desc: line.get_discount(),
                    vlr_total: line.get_price_with_tax()
                };
            });

        result.danfe_items = danfe_items;
        result.danfe_totais = {
            qtd_itens: qtd_itens,
            linhas: danfe_items.length,
            // vProd: get_total_with_tax() soma tudo (produtos + desconto negativo + acréscimo via taxTotals).
            // Somamos descontoGlobal de volta (anula o negativo) e subtraímos o acréscimo para obter vProd puro.
            // Também somamos x_discount_value de volta porque taxTotals já subtraiu.
            valor_total: this.get_total_with_tax() + descontoGlobal - (this.x_amount_other_value || 0.0) + (this.x_discount_value || 0.0),
            // vDesc: desconto por linha (get_total_discount) + desconto global (produto desconto) + desconto fixo em R$
            desconto_total: this.get_total_discount() + descontoGlobal + (this.x_discount_value || 0.0),
            metodos: metodos,
        };

        // Regra de Exibição do QR Code
        // Em notas online (100) usa-se a URL, porém em contingência OFFLINE Focus
        // Usa-se um Code Base64 criptografado internamente
        let qrcodeFinal = this.x_fiscal_qrcode_url;

        if (this.x_fiscal_qrcode_b64) {
            const b64Limpo = this.x_fiscal_qrcode_b64.trim().replace(/\s/g, '');
            qrcodeFinal = `data:image/png;base64,${b64Limpo}`;
        }

        let chaveFinal = this.x_fiscal_chave || "";
        let chaveFormatada = chaveFinal;
        if (chaveFinal.length === 44) {
             chaveFormatada = chaveFinal.match(/.{1,4}/g).join(' ');
        }

        result.x_fiscal = {
            mensagem: this.x_fiscal_mensagem || "",
            status: this.x_fiscal_status || "",
            chave: chaveFinal,
            chave_formatada: chaveFormatada,
            qrcode_b64: this.x_fiscal_qrcode_b64 || "",
            qrcode_url: qrcodeFinal,
            url_consulta: this.x_fiscal_url_consulta || "",
            url_xml: this.x_fiscal_url_xml || "",
            url_pdf: this.x_fiscal_url_pdf || "",
            numero: this.x_fiscal_numero || "",
            serie: this.x_fiscal_serie || "",
            protocolo: this.x_fiscal_protocolo || "",
            offline: this.x_fiscal_offline || false,
        };
        // Detecta pagamento "Conta do Cliente" (pay_later) para mostrar o nome no recibo
        // Importante: isso é só exibição no cupom térmico — NÃO vai para a Focus NFe/SEFAZ
        const temPrazo = (this.payment_ids || []).some(
            (p) => p.payment_method_id && p.payment_method_id.type === 'pay_later'
        );
        if (temPrazo) {
            const client = this.get_partner();
            result.x_cliente_prazo = client ? client.name : '';
        }

        result.x_cpf_nota = this.x_cpf_nota;
        result.x_cnpj_nota = this.x_cnpj_nota;
        result.x_confirmacao_venda = this.x_confirmacao_venda;
        result.x_amount_other_value = this.x_amount_other_value || 0.0;

        result.cashier = result.cashier || (this.cashier ? this.cashier.name : null);

        const my_company = this.company;
        result.empresa = {
            nome: my_company.name || "",
            cnpj: my_company.x_cnpj || "",
            ie: my_company.x_ie || "",
            endereco_linha1: my_company.x_endereco_linha1 || "",
            endereco_linha2: my_company.x_endereco_linha2 || "",
            telefone: my_company.phone || "",
        };

        return result;
    }
});

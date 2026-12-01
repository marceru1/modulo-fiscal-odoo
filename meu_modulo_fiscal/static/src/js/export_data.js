/** @odoo-module */

import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { patch } from "@web/core/utils/patch";

patch(PosOrder.prototype, {

    /**
     * @override
     * Chamado toda vez que o Odoo recarrega os dados do Banco (PostgreSQL) para a Memória (Navegador).
     * Ocorre principalmente no refresh da página (F5) ou fechamento de caixa, permitindo 
     * não perder os dados fiscais injetados que são desenhados na UI.
     * 
     * @param {Object} json Payload nativo reconstruido pelo env.services.orm
     */
    init_from_JSON(json) {
        super.init_from_JSON(...arguments);

        Object.assign(this, {
            x_fiscal_mensagem: json.x_fiscal_mensagem || "",
            x_fiscal_status: json.x_fiscal_status || "",
            x_fiscal_chave: json.x_fiscal_chave || "",
            x_fiscal_qrcode_url: json.x_fiscal_qrcode_url || "",
            x_fiscal_url_consulta: json.x_fiscal_url_consulta || "",
            x_fiscal_url_xml: json.x_fiscal_url_xml || "",
            x_fiscal_url_pdf: json.x_fiscal_url_pdf || "",
            x_fiscal_numero: json.x_fiscal_numero || "",
            x_fiscal_serie: json.x_fiscal_serie || "",
            x_fiscal_protocolo: json.x_fiscal_protocolo || "",
            x_fiscal_qrcode_b64: json.x_fiscal_qrcode_b64 || "",
            x_fiscal_offline: Boolean(json.x_fiscal_offline),
            x_confirmacao_venda: json.x_confirmacao_venda,
            x_cpf_nota: json.x_cpf_nota,
            x_cnpj_nota: json.x_cnpj_nota,
            x_amount_other_value: json.x_amount_other_value || 0.0,
            x_discount_value: json.x_discount_value || 0.0,
            x_contingencia_payload: json.x_contingencia_payload || "",
        });
    },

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
     * Disparado quando a venda finaliza e o Odoo envia os dados do Frontend (UI/Caixa) 
     * para o Backend Odoo Python (models/pos_order.py).
     * 
     * @returns {Object} JSON estruturado com os dados injetáveis nativos + os customizados.
     */
    export_as_JSON() {
        const json = super.export_as_JSON();

        // Envia as decisões do operador pro Banco de Dados
        json.x_cpf_nota = this.x_cpf_nota || "";
        json.x_cnpj_nota = this.x_cnpj_nota || "";
        json.x_confirmacao_venda = !!this.x_confirmacao_venda;
        json.x_amount_other_value = this.x_amount_other_value || 0.0;
        json.x_discount_value = this.x_discount_value || 0.0;
        json.x_contingencia_payload = this.x_contingencia_payload || "";

        return json;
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
            endereco_linha1: my_company.x_cupom_endereco_linha1 || my_company.x_endereco_linha1 || "",
            endereco_linha2: my_company.x_cupom_endereco_linha2 || my_company.x_endereco_linha2 || "",
            telefone: my_company.phone || "",
        };

        return result;
    }
});
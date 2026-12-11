# 05 — Pedidos de compra protegidos + seleção de fornecedor instruída

**What to build:** Pedidos de compra (`purchase.order`) e suas linhas ficam
fora do alcance dos funcionários quando o fornecedor é restrito; a seleção de
um contato comum como fornecedor num pedido é recusada com instrução.

**Blocked by:** 02 — regras de contato e grupo novo.

**Status:** ready-for-agent

## Desenho

- Regras NON-GLOBAL:
  - `rule_fornecedor_purchase_order_padrao`: `groups=[base.group_user]`,
    `domain_force="[('partner_id.x_restrito_efetivo','=',False)]"`.
  - `rule_fornecedor_purchase_order_excecao`: `groups=[grupo_fornecedores_sigilosos]`,
    `domain_force="[('id','!=',False)]"`.
  - Linhas: `rule_fornecedor_purchase_order_line_padrao` e `_excecao` usando
    `[('partner_id.x_restrito_efetivo','=',False)]` (a linha tem `partner_id`
    related armazenado, `addons/purchase/models/purchase_order_line.py:66`).
  - Todas as permissões (read/write/create/unlink). As regras multiempresa
    nativas continuam AND-globais.
- Guarda de seleção ("bloqueia e instrui"): em `purchase.order.create` e em
  `write` que mude `partner_id`, se o parceiro não for restrito (efetivo) e
  não for parceiro de uma empresa própria (`res.company.partner_id`), recusar
  com UserError instruindo a marcar o contato antes. A exceção de empresa
  própria preserva os fluxos autorizados da própria loja (critério de
  aceitação da spec). A CEO também é instruída — classificar antes.
- Quick-create de fornecedor dentro do pedido: o contato nasce com
  `supplier_rank` pelo contexto `res_partner_search_mode='supplier'`
  (`addons/account/models/partner.py:820-830`) e o ticket 05 o marca restrito;
  o pedido então passa.
- Escopo do pre-grill: `stock.picking`, `account.move` de compra, anexos e
  mensagens **não** entram nesta entrega. Registrar como pendência/risco no
  relatório (um picking existente com contato preenchido ainda expõe o nome).

## Critérios de aceitação

- [ ] Funcionário não lista/abre pedido de fornecedor restrito nem suas linhas.
- [ ] CEO com o grupo lista/abre.
- [ ] Selecionar contato comum como fornecedor no pedido é recusado com
      instrução; depois de marcado, funciona.
- [ ] Pedido para empresa própria continua permitido (sem exigir marca).
- [ ] Regras non-global, sem grupos órfãos.
- [ ] Testes no ORM com `with_user` cobrindo pedido, linha e guarda.

## Notas

- O pedido gerado pelo reabastecimento a partir de `supplierinfo` referencia
  fornecedor já marcado (garantido pelo ticket 04), então não quebra.
- Não criar regra em `purchase.order` global: global é AND e mataria a
  exceção (mesma lição do bloqueio de contatos).

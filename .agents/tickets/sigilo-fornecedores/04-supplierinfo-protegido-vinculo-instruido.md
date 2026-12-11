# 04 — Tabela de fornecedores do produto protegida + vínculo bloqueado/instruído

**What to build:** As linhas de fornecedor do produto (`product.supplierinfo`,
a "aba Compras" do produto — DEC-001) ficam invisíveis aos funcionários quando
o parceiro é fornecedor restrito, e o vínculo de um contato comum com um
produto passa a ser recusado com instrução antes de classificar.

**Blocked by:** 02 — regras de contato e grupo novo.

**Status:** ready-for-agent

## Desenho

- O core dá leitura de `product.supplierinfo` a `base.group_user`
  (`addons/product/security/ir.model.access.csv:5`), então ACL não resolve.
  Duas regras NON-GLOBAL no modelo:
  - `rule_fornecedor_supplierinfo_padrao`: `groups=[base.group_user]`,
    `domain_force="[('partner_id.x_restrito_efetivo','=',False)]"`, todas as
    permissões.
  - `rule_fornecedor_supplierinfo_excecao`: `groups=[grupo_fornecedores_sigilosos]`,
    `domain_force="[('id','!=',False)]"`.
  - O domínio que atravessa `partner_id.x_restrito_efetivo` roda como join SQL;
    a regra do parceiro não é reaplicada dentro do join — é isso que permite o
    funcionário ler a linha sem ler o contato.
- Guarda de vínculo ("bloqueia e instrui", decisão do pre-grill): em
  `product.supplierinfo.create` e em `write` que mude `partner_id`, se o
  parceiro **não** tiver `x_restrito_efetivo = True`, recusar com UserError
  claro: marcar o contato como fornecedor restrito antes. Vale inclusive para
  a CEO — o fluxo é classificar primeiro, vincular depois. Um contato criado
  novo pelo quick-create do vínculo nasce restrito pelo ticket 06 e passa —
  mas o campo de parceiro do `supplierinfo` **não** injeta
  `res_partner_search_mode='supplier'` (view nativa), então o caminho normal
  é classificar pela ficha antes; registrar essa limitação.
- Auditoria do vínculo: registrar mensagem no chatter do contato
  (`message_post`) na criação do vínculo, com o produto e o autor — o rastro
  da DEC-002 ("mudança de classificação ou de vínculo").
- Não proteger PDFs/anexos/mensagens nesta entrega (escopo do pre-grill:
  apenas pedidos de compra; o vínculo do produto entra por ser o coração da
  feature). Registrar a lacuna no relatório.

## Critérios de aceitação

- [ ] Funcionário busca/abre a aba Compras do produto e não vê linhas de
      fornecedor restrito; não consegue ler direto nem exportar.
- [ ] Funcionário não cria/edita linha vinculando fornecedor restrito (regra).
- [ ] CEO com o grupo vê e mantém as linhas.
- [ ] Vincular contato comum (não marcado) é recusado com instrução, para
      qualquer usuário; após marcar, o vínculo funciona.
- [ ] Criação de vínculo grava rastro no contato.
- [ ] Regras non-global; sem grupos órfãos.
- [ ] Testes no ORM com `with_user` cobrindo os quatro pontos.

## Notas

- `product.supplierinfo` não tem `mail.thread`; o rastro vai no parceiro.
- O `_select_seller` nativo usa o env do usuário; a regra pode reduzir
  candidatos em fluxos de compra — é o comportamento desejado (não vaza o
  fornecedor). Verificar que o PDV/venda não depende disso.

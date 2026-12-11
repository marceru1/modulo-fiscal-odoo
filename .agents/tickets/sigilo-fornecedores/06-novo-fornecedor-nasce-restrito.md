# 06 — "Novo fornecedor" nasce restrito em qualquer entrada de cadastro

**What to build:** Todo contato criado como fornecedor nasce com a marca de
restrito no primeiro salvamento, independentemente da entrada: ação
**Novo fornecedor**, quick-create pela aba Compras/produto, pela compra, ou
importação. Criar fornecedor sem a permissão é recusado com instrução.

**Blocked by:** 02 — regras e grupo novo.

**Status:** ready-for-agent

## Desenho

- Em `res.partner.create`, quando `supplier_rank > 0` (o core seta 1 no
  contexto `res_partner_search_mode='supplier'`, usado pela ação de
  fornecedores e pelos quick-creates — `addons/account/models/partner.py:820-830`):
  - usuário com `grupo_fornecedores_sigilosos`: força
    `x_fornecedor_restrito = True` (primeiro salvamento já restrito, DEC-003);
  - usuário sem o grupo: recusa com UserError/`AccessError` instruindo a pedir
    a permissão. Não existe janela em que o fornecedor nasça visível.
- A importação passa pelo mesmo `create` (vals com `supplier_rank`): mesma
  regra. Se o arquivo não trouxer `supplier_rank`, o importador pode trazer
  `x_fornecedor_restrito=True` explicitamente — a guarda do ticket 01 já exige
  o grupo.
- Não auto-classificar contato **existente** vinculado como fornecedor — esse
  caminho é o "bloqueia e instrui" dos tickets 04/05.
- Auditoria: a marca forçada entra no tracking (ticket 01), com o autor da
  criação.

## Critérios de aceitação

- [ ] Ação Novo fornecedor (contexto `res_partner_search_mode='supplier'`) com
      usuário autorizado cria contato já restrito.
- [ ] Quick-create pela aba Compras do produto e pelo pedido idem.
- [ ] Importação com `supplier_rank > 0` idem.
- [ ] Usuário sem o grupo não cria fornecedor (erro instrutivo), e o contato
      não fica órfão/visível.
- [ ] Contato comum (sem `supplier_rank`) continua nascendo visível.
- [ ] Testes no ORM cobrindo os três caminhos e a recusa.

## Notas

- Não mexer na ação nativa `account.res_partner_action_supplier`; o gatilho é
  o `supplier_rank` que ela já injeta (menos superfície, menos regressão).
- Cuidado com criações de sistema (empresa/usuário criam parceiros com
  `supplier_rank=0`): não marcar.

# 01 — Prefactor: permissão + marca de fornecedor restrito no contato

**What to build:** O contato (`res.partner`) ganha uma classificação explícita de
fornecedor sigiloso e o módulo ganha o grupo de negócio que autoriza
classificar/ver esses fornecedores. Nenhuma regra de registro é ligada neste
ticket: o comportamento atual (bloqueio por `is_company`) continua valendo.
É o prefactor "make the change easy" — a marca e a permissão existem, testadas,
antes de virar o modelo de segurança no ticket 02.

**Blocked by:** None — can start immediately.

**Status:** ready-for-agent

## Desenho

- Grupo novo `grupo_fornecedores_sigilosos` (categoria oculta, sem
  `implied_ids`, sem ACL própria, sem atribuição no install/upgrade). É a
  permissão de negócio da DEC-004; será concedida apenas pelo perfil do
  ticket 03, via painel.
- `x_fornecedor_restrito` (Boolean, default `False`, `index=True`,
  `tracking=True`): a marca manual da CEO. Campo comum (não
  company_dependent): o sigilo é comercial, não por empresa; as regras
  multiempresa nativas continuam valendo por AND.
- `x_restrito_efetivo` (Boolean, computado `store=True`, `recursive=True`,
  `index=True`): `x_fornecedor_restrito` OU `parent_id.x_restrito_efetivo`.
  É o campo que as regras dos próximos tickets usam. O padrão é o mesmo de
  `product.category.complete_name` (`@api.depends('name', 'parent_id.complete_name')`,
  `recursive=True, store=True` — `odoo/addons/addons/product/models/product_category.py:18-35`).
- Cascata: representante/endereço criado depois sob fornecedor restrito herda;
  mover um contato para baixo de um fornecedor restrito herda; desmarcar o
  fornecedor propaga `False` aos descendentes **sem marca própria** (quem tem
  marca própria continua restrito).
- Guarda de classificação: usuário sem `grupo_fornecedores_sigilosos` não
  pode criar/alterar `x_fornecedor_restrito` (AccessError). `x_restrito_efetivo`
  é somente leitura.
- Fusão de contatos: se qualquer origem for restrita (própria ou efetiva), o
  contato sobrevivente sai restrito. A fusão continua exigindo que o usuário
  veja os dois contatos — sem a permissão ele nem seleciona o restrito.
  `odoo/addons/base/wizard/base_partner_merge.py:383-447` (`_merge` chama
  `src_partners.unlink()`).
- UI: checkbox "Fornecedor Restrito" na ficha do contato, visível apenas para
  o grupo (atributo `groups` no nó da view); coluna opcional na lista. Texto de
  ajuda explica o sigilo e a herança.
- Auditoria: `tracking=True` grava a mudança de classificação no chatter do
  contato (o módulo já depende de `mail`; `res.partner` recebe `mail.thread`).

## Critérios de aceitação

- [ ] Grupo criado, oculto, sem herança e sem membros no install/upgrade.
- [ ] `x_fornecedor_restrito` default False; `x_restrito_efetivo` armazenado e
      recalculado em cascata (criar, mover para baixo, marcar/desmarcar).
- [ ] Filho/neto de restrito têm `x_restrito_efetivo = True`; desmarcar o pai
      devolve False só a quem não tem marca própria.
- [ ] Usuário sem o grupo recebe AccessError ao tentar marcar/desmarcar;
      usuário com o grupo marca.
- [ ] Fusão com origem restrita mantém o sobrevivente restrito.
- [ ] A mudança de marca gera mensagem de tracking no contato.
- [ ] Checkbox só aparece para o grupo; nenhuma regra de registro nova é
      criada neste ticket (o bloqueio antigo continua ativo).
- [ ] Testes novos no seam do ORM (`TransactionCase` + `with_user`), cobrindo
      bloqueado/liberado/padrão; testes existentes de acessos continuam
      verdes (serão reescritos no 02).

## Notas

- Não usar `groups=` no campo: a regra de registro do ticket 02 precisa do
  campo em domínio; a restrição de escrita fica na guarda explícita.
- `recursive=True` é o que evita ciclo/buraco no compute em cadeia.
- Fonte lida no Odoo em execução: `ir_rule.py`, `product_category.py`,
  `base_partner_merge.py`, `ir_model.py` (`_load_records`).

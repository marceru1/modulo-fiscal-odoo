# Code Report — Sigilo de fornecedores no cadastro nativo

**Feature:** `sigilo-fornecedores`  
**Branch:** `marceru1/sigilo-fornecedores` (worktree isolada)  
**Data:** 2026-12-11  
**Spec:** `.agents/specs/sigilo-fornecedores.md`  
**Tickets:** `.agents/tickets/sigilo-fornecedores/` (01–08)

## Resumo

O sigilo deixou de ser "todo contato Empresa é invisível" e passou a ser uma
**marca explícita** de fornecedor restrito (`res.partner.x_fornecedor_restrito`)
com **marca efetiva** herdada em cadeia (`x_restrito_efetivo`, compute
armazenado `recursive=True`). A permissão nova
(`meu_modulo_fiscal.grupo_fornecedores_sigilosos`) é concedida apenas pelo
perfil "Fornecedores sigilosos", via painel; nada é auto-concedido no upgrade.

Protegidos nesta entrega: contato (+ representantes/endereços em qualquer
profundidade), tabela de fornecedores do produto (`product.supplierinfo`),
pedidos de compra + linhas (`purchase.order[.line]`) e as superfícies
derivadas do pedido que a ACL de compras expõe — `purchase.report`
(pivot/relatórios) e `purchase.bill.union` (Compras e Faturas). Fora do
escopo por decisão do pre-grill: `stock.picking`, `account.move` de compra,
anexos e mensagens.

## Tickets e commits

| # | O que entrou | Commit |
|---|---|---|
| 01 | Grupo de permissão; `x_fornecedor_restrito` (tracking); `x_restrito_efetivo` (compute stored recursive); guarda de classificação/criação/movimentação; fusão não lava marca herdada; checkbox na ficha/lista | `f949232` |
| 02 | Regras non-global por marca (bloqueio `base.group_user` + exceção do grupo); delete do modelo antigo na ordem rule→grupo; perfil antigo arquivado por função de dados; testes de contato/perfis reescritos | `3eb697c` |
| 03 | Seed noupdate do perfil "Fornecedores sigilosos" com exatamente o grupo novo; concessão só pelo painel | `1c8183d` |
| 04 | Regras non-global em `product.supplierinfo`; guarda "classificar antes, vincular depois"; rastro no chatter do contato | `abe50b6` |
| 05 | Regras non-global em `purchase.order`, linhas, `purchase.report` e `purchase.bill.union`; guarda de seleção com exceção para empresa própria; `depends += purchase` | `832f1bc`, `22dd94d`, `ca36e72` |
| 06 | Fornecedor nasce restrito em qualquer entrada (`supplier_rank`/contexto `supplier`), com recusa instrutiva sem a permissão | `2e5ae3c` |
| 07 | Script de inventário/migração idempotente, dry-run, lista aprovada, saída só com contagens | `d792224` |

## Arquivos

| Arquivo | Mudança |
|---|---|
| `meu_modulo_fiscal/security/acessos_grupos.xml` | grupo novo; deletes das regras antigas antes do grupo antigo; regras `rule_fornecedor_sigilo_padrao` e `_excecao` |
| `meu_modulo_fiscal/data/acessos_perfis_seed.xml` | perfil antigo sai do seed; perfil novo entra (noupdate); `<function>` de arquivamento fora do noupdate |
| `meu_modulo_fiscal/models/res_partner.py` | campos, compute recursivo, guardas de create/write, detecção de fornecedor no create |
| `meu_modulo_fiscal/models/base_partner_merge.py` | `_update_values` do wizard preserva a marca efetiva na fusão |
| `meu_modulo_fiscal/models/acessos_perfil.py` | `arquivar_perfil_fornecedores_antigo()` idempotente |
| `meu_modulo_fiscal/models/product_supplierinfo.py` | guarda de vínculo + auditoria no chatter |
| `meu_modulo_fiscal/models/purchase_order.py` | guarda de seleção de fornecedor com exceção de empresa própria |
| `meu_modulo_fiscal/security/sigilo_supplierinfo.xml` | 2 regras non-global |
| `meu_modulo_fiscal/security/sigilo_purchase.xml` | 8 regras non-global (pedido, linha, relatório e Compras & Faturas) |
| `meu_modulo_fiscal/views/res_partner_sigilo_views.xml` | checkbox na ficha e coluna opcional na lista, visíveis só ao grupo |
| `meu_modulo_fiscal/scripts/migrar_sigilo_fornecedores.py` | inventário/migração |
| `meu_modulo_fiscal/__manifest__.py` | `depends += purchase`; registra os 2 XMLs de regras e a view |
| `meu_modulo_fiscal/models/__init__.py` | imports novos |
| `meu_modulo_fiscal/tests/__init__.py` | imports dos testes novos |

Testes (gitignored — entraram com `git add -f`):
`tests/test_acessos_contatos_restritos.py` (reescrito),
`tests/test_acessos_perfis.py` (ajustado),
`tests/test_sigilo_fornecedores_contato.py`,
`tests/test_sigilo_fornecedores_criacao.py`,
`tests/test_sigilo_fornecedores_supplierinfo.py`,
`tests/test_sigilo_fornecedores_compras.py`.

## Decisões técnicas (com fonte)

- **Non-global, nunca global.** `ir_rule.py:_get_rules` + `_compute_domain`:
  regras de grupo são OR entre si e AND com as globais. Bloqueio global (AND)
  mataria a exceção. Todas as regras novas têm `groups` e permissões
  read/write/create/unlink.
- **Herança em cadeia.** `x_restrito_efetivo` é `store=True, recursive=True`
  com `@api.depends('x_fornecedor_restrito', 'parent_id.x_restrito_efetivo')`,
  mesmo padrão de `product.category.complete_name` (core). Cobre criação
  tardia, movimentação para baixo da cadeia e reclassificação.
- **Ordem de remoção.** `<delete>` da rule antes do grupo; FK `rule_group_rel`
  é `ON DELETE RESTRICT` e regra órfã vira global. Confirmado no source e no
  relatório de 10/12.
- **Perfil noupdate.** `_load_records` (`odoo/models.py`) pula update de
  registro com `ir_model_data.noupdate=True`; por isso o perfil antigo é
  arquivado por `<function>` (fora do noupdate), não por `<record>`. Remover
  o record do XML não apaga o noupdate.
- **Fusão.** `base_partner_merge.py` já copia a marca própria em
  `_update_values` (valor verdadeiro vence); o override completa a marca
  **herdada**, que a fusão lavaria.
- **Vínculo bloqueado.** `product.supplierinfo` é lido por `base.group_user`
  (`product/security/ir.model.access.csv:5`); ACL não resolve. O domínio da
  regra atravessa `partner_id.x_restrito_efetivo` como join SQL — a regra do
  parceiro não é reaplicada no join.
- **Criação nasce restrita.** O `create` do `account` injeta
  `supplier_rank=1` a partir de `res_partner_search_mode='supplier'` **dentro
  do** `super()` (`account/models/partner.py:817-828`). A detecção antecipa o
  contexto/rank antes do super.
- **Empresa própria.** Guarda de pedido isenta `res.company.partner_id` para
  não quebrar os fluxos autorizados da própria loja (critério da spec).

## Testes escritos (não executados aqui)

Este worktree **não tem servidor**; rodei `compileall`, `py_compile` e parse
de todos os XML. Nenhum teste Odoo foi executado — não afirmo suíte verde.

Contagem por classe (esperada no run da dev):

| Classe | Testes |
|---|---|
| `TestAcessoContatosRestritos` | 13 (era 11) |
| `TestAcessosPerfis` | 11 (era 10) |
| `TestSigiloFornecedorMarca` | 13 |
| `TestSigiloCriacaoFornecedor` | 7 |
| `TestSigiloFornecedorSupplierinfo` | 10 |
| `TestSigiloFornecedoresCompras` | 10 |

Se a dev rodar as 4 classes do comando de 10/12 + as 4 novas, o esperado é
**95** (13+11+22+9+13+7+10+10). Cada classe precisa do próprio prefixo
`/meu_modulo_fiscal:` no `--test-tags` — sem isso a classe sai do run em
silêncio e a contagem "verde" mente (lição de 10/12).

## Migração e operação (ordem importa)

1. **Antes do `-u`** (na cópia com backup): rodar o script em dry-run para
   inventariar o **grupo antigo** — depois do upgrade ele não existe mais.
   Saída só com contagens, sem nomes/CNPJ.
2. **`-u meu_modulo_fiscal`**: aplica regras/perfil novo, deleta regras/grupo
   antigos e arquiva o perfil antigo. Como `purchase` entrou em `depends`, a
   base sem Compras **instala o módulo** neste upgrade (efeito colateral
   desejado; conferir antes em cópia).
3. **Depois do `-u`**: rodar o dry-run de novo e, com a lista aprovada pela
   CEO, `SIGILO_FORNECEDORES_APPLY=1` + `SIGILO_FORNECEDORES_IDS`/`_LISTA`.
   O script marca só os ids aprovados, nunca desmarca e é idempotente.
4. **Concessão**: aplicar o perfil "Fornecedores sigilosos" à conta da CEO
   pelo painel. O painel exige `base.group_system` **e** login no parâmetro
   `meu_modulo_fiscal.acessos_contas_tecnicas` (gap de bootstrap de 10/12
   segue aberto). Se a conta não estiver no parâmetro, o operador ajusta o
   parâmetro ou usa a ficha nativa de usuário, auditado.
5. **Aceitação** (ticket 08): PDV/offline, upgrade repetido, revogação da
   permissão e nova atualização. Executar na dev/cópia.

## Pendências para o orquestrador / dev

1. **`-u` no banco de gente** (`grupo20mais` ou equivalente) com `pg_dump`
   antes — o coder não roda `-u`.
2. **Instalação de `purchase`**: conferir o estado na base e na VPS; o
   upgrade pode instalar Compras onde faltar.
3. **Bootstrap da CEO**: login no parâmetro de contas técnicas + perfil
   aplicado pelo painel. Sem isso, ninguém vê fornecedor restrito (por
   design) e a CEO não consegue classificar.
4. **Suíte na dev**: rodar as 8 classes acima, conferir classe a classe; o
   número esperado total é 93 para esse recorte.
5. **Teste manual PDV**: carga/busca offline sem fornecedor nem representante;
   venda comum e consulta de cliente PJ funcionando; terminal usado antes da
   migração renovando os dados locais.
6. **Segunda atualização e recuperação**: ensaiar em cópia; verificar ausência
   de duplicação, de reconcessão e de janela de exposição.

## Riscos e lacunas conhecidas

- **Fora do escopo (decisão do pre-grill):** `stock.picking`, `account.move`
  de compra, anexos e mensagens. Um picking/recebimento existente com contato
  preenchido ainda expõe o nome; PDFs/anexos/mensagens antigos podem conter o
  fornecedor. Tratar numa entrega seguinte ou na revisão de cópias da
  migração. A regra em `purchase.bill.union` também esconde, por tabela, a
  linha de fatura de fornecedor restrito nessa união — consistente com o
  sigilo, mas o `account.move` isolado segue fora do escopo.
- **Chatter/tracking:** a mudança de classificação gera `mail.message` no
  parceiro. O parceiro fica oculto, mas `mail.message` não está protegido
  nesta entrega (mesma lacuna acima).
- **Desmarcar** um fornecedor com vínculos/pedidos torna essas linhas
  visíveis — é decisão da pessoa autorizada, mas é irreversível na prática
  (o rastro fica no chatter).
- **Importação de contatos:** a classificação automática depende de
  `supplier_rank` nos vals ou do contexto `supplier`. Um import de contatos
  sem rank cria contato comum; o operador precisa marcar na ficha. Documentar
  no procedimento de importação.
- **`_select_seller`** passa a ver menos candidatos para funcionário sem o
  grupo — comportamento desejado, mas não exercitado aqui.
- **MRO do `create`:** a detecção antecipada do `supplier_rank` foi validada
  por leitura do source; confirmar em runtime na dev.
- **`supplier_rank` como string** em import: `bool("0")` é verdadeiro; o pior
  caso é marcar demais (seguro), nunca de menos.

## Estado do repositório

- 9 commits de implementação + este relatório, locais, **sem push e sem
  PR** (regra do coder).
- Suíte e `-u` não executados neste worktree (sem servidor). A validação
  possível aqui passou: `compileall` do módulo, `py_compile` dos arquivos
  novos e parse de todos os XML.
- Spec, tickets e este relatório entraram com `git add -f` (`.agents/` é
  gitignored). Testes também (`tests/` é gitignored).

# 07 — Script de inventário e migração (idempotente, dry-run, sem carteira)

**What to build:** Script de suporte (rodado em `odoo-bin shell`, como o
precedente `meu_modulo_fiscal/scripts/migrar_cadastro_nativo_nfe.py`) que
inventaria os casos de fornecedor/restrição e classifica os registros
aprovados, sem expor nomes, CNPJ ou a carteira em relatório compartilhado.

**Blocked by:** 01, 02, 03, 04, 05, 06 — o modelo e as regras precisam estar
no lugar para o modo apply.

**Status:** done (ensaio de segunda atualização fica para a dev, ticket 08)

## Desenho

- DRY-RUN por padrão; `SIGILO_FORNECEDORES_APPLY=1` aplica. Saída só com
  **contagens**, nunca nomes/documentos: fornecedores (`supplier_rank > 0`),
  contatos com linha de `product.supplierinfo`, parceiros com pedido de
  compra, empresas próprias (`res.company.partner_id`), clientes PJ
  (`customer_rank > 0` e `is_company`), membros do grupo antigo (quando o
  grupo ainda existir — o inventário roda **antes** do `-u`), quantos já estão
  marcados e quantos ids a lista aprovada cobre.
- Lista aprovada por `SIGILO_FORNECEDORES_IDS` (ids separados por vírgula) ou
  arquivo indicado por `SIGILO_FORNECEDORES_LISTA` (um id por linha). A
  classificação é humana (inventário com a CEO); o script não decide sozinho.
- Apply: grava `x_fornecedor_restrito=True` apenas nos ids aprovados (via
  `sudo()`), nunca desmarca, `env.cr.commit()` e verificação pós-apply com
  contagens. Segunda execução = zero mudanças (idempotente).
- Ordem de operação documentada no docstring: (1) dry-run no banco/cópia
  **antes** do `-u` para inventariar o grupo antigo; (2) `-u` do módulo
  (aplica regras, deleta o grupo/regras antigos, arquiva o perfil antigo);
  (3) dry-run de novo para ver o estado; (4) apply com a lista aprovada.
- Verificação: grupo antigo ausente, regras antigas ausentes, perfil antigo
  arquivado, perfil novo presente, `rule_group_rel` sem regras órfãs, contagem
  de restritos == lista aprovada (mais eventuais já marcados).
- O script não concede o grupo novo a ninguém (a concessão é o perfil via
  painel, ticket 03). Registrar como pendência o parâmetro de contas técnicas
  para a CEO chegar ao painel.
- Não usar `os.environ` para configuração de runtime do módulo; aqui é script
  de operação, então env var de apply é aceitável (mesmo precedente NF-e).

## Critérios de aceitação

- [ ] Dry-run não escreve nada e não imprime nomes/CNPJ.
- [ ] Aplicar a mesma lista duas vezes não altera nada na segunda.
- [ ] Apply marca só os ids aprovados; nenhum desmarque.
- [ ] Verificação final detecta grupo/regras antigos remanescentes e falha
      alto (não silencioso).
- [ ] Docstring com a ordem pré/pós `-u` e com o aviso de que o inventário do
      grupo antigo só existe antes do upgrade.
- [ ] Ensaio de segunda atualização e recuperação documentado (executado na
      dev, não nesta worktree).

## Notas

- A saída deste script alimenta a decisão com a CEO e não vira relatório
  compartilhado (spec, Migração item 1).
- `git add -f` no script? O script fica em `meu_modulo_fiscal/scripts/` (não
  gitignored); o relatório/tickets em `.agents/` precisam de `-f`.

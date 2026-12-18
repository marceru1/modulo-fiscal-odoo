# AGENTS.md — Workspace Odoo 18 Fiscal Module (my_addons)

## Propósito

Este workspace contém o módulo customizado `meu_modulo_fiscal` para Odoo 18, que adiciona controle tributário (NCM, CFOP, PIS/COFINS) e integra o PDV com Middleware de NFC-e (Focus NFe).

## Pipeline

```
┌──────────────────────┐       ┌─────────────────┐        ┌─────────────────┐
│ fiscal-planner      │       │  fiscal-coder   │ ──►     │ fiscal-reviewer │
│ Grill → Spec        │ ──►  │  Lê tasks e      │         │ Spec + Quality  │
└──────────┬───────────┘       │  implementa     │        └─────────────────┘
           ▼                   └─────────────────┘
┌──────────────────────┐
│ fiscal-taskbreaker  │
│ Spec → Tasks        │
└──────────────────────┘
```

## Skills

### Skills principais (fases do pipeline)

| Skill | Fase | Uso |
|-------|------|-----|
| `fiscal-planner` | Define | Grilla a task, produz spec em `.agents/specs/` |
| `fiscal-taskbreaker` | Plan | Quebra spec em tasks em `.agents/tickets/` |
| `fiscal-coder` | Build | Lê as tasks e implementa uma por uma |
| `fiscal-reviewer` | Review | Revisa spec compliance + code quality |

### Sub-skills (disparam automaticamente dentro das fases)

| Skill | Fase que dispara | Gatilho |
|-------|------------------|---------|
| `source-driven-development` | coder (antes de codar) | Toda task que envolve API do Odoo 18. Verificar doc oficial, citar fonte, flagar nao-verificado. |
| `doubt-driven-development` | coder (decisao nao-trivial) | Modelo fiscal, reconciliacao, calculo residual, etc. CLAIM-EXTRACT-DOUBT-RECONCILE-STOP. |
| `code-simplification` | reviewer (ao achar smell) | Duplicated Code, Long Method, etc. Chesterton Fence, Rule of 500. |
| `debugging-and-error-recovery` | teste (quando PDV falha) | 5 passos: reproduzir, localizar, reduzir, fixar, guardar. |
| `deprecation-and-migration` | taskbreaker (ao identificar legado) | Spec envolve remover/modificar codigo existente. Codigo como liability. |

## Estrutura de Arquivos

```
my_addons/
├── AGENTS.md              ← este arquivo (única fonte de regras)
├── .agents/
│   ├── specs/             ← specs geradas pelo planner
│   │   └── <feature-slug>.md
│   ├── tickets/           ← tasks quebradas pelo taskbreaker
│   │   └── <feature-slug>/
│   │       ├── 01-<title>.md
│   │       └── 02-<title>.md
│   ├── code-reports/      ← relatórios do coder
│   │   └── <feature-slug>.md
│   └── reviews/           ← relatórios de review
│       └── <feature-slug>-<date>.md
└── meu_modulo_fiscal/     ← o módulo Odoo
```

## Entry Point

O Hermes coordena pelo Orca e usa a skill `odoo-fiscal-workflow` para despachar e receber resultados. O fluxo padrão usa o mesmo checkout para as etapas locais.

1. **Feature ou fix complexo.** O próprio Hermes faz o grill, consolida a spec e quebra em tickets. Use as regras de `fiscal-planner` e `fiscal-taskbreaker` abaixo. Quando houver pedido explícito de usar `agy`, ele pode apoiar o planejamento.
2. **Pendências.** Liste os tickets de `.agents/tickets/` cujo status está em aberto e as pendências dos relatórios recentes. O caderno do Marcelo é o backlog.
3. **Fix rápido.** O Hermes prepara um briefing curto com escopo, teste e aceite e despacha o coder supervisionado. A revisão vem pelo mesmo fluxo.
4. **Features paralelas.** Use worktrees separadas a partir de `dev` quando houver duas ou mais features simultâneas. Cada feature tem seu checkout e seu Run.

### Tracking de tasks (Kanban digital APOSENTADO em 17/10)

O tracking de features é **manual — caderno do Marcelo**. Nenhum card/task nasce em lugar nenhum (Obsidian/issue/board); o Kanban foi arquivado em `04_Archive/kanban-aposentado-2026-10-17/` do vault.

**Fonte de status real:**
- `.agents/tickets/<feature>/*.md` — frontmatter `status:` de cada ticket (`todo | in-progress | review | testing | done | cancelled`), atualizado pelo coder
- `git log` / `git status` do repo (o commit é facto; relatório é claim)
- Report final do Hermes (pendências listadas → Marcelo anota no caderno)

**No fechamento:** destilação no **ai-memory** (`ai-memory write-page --workspace default --project marceru1-modulo-fiscal-odoo --tier semantic --pinned --body -`) — NÃO na wiki do vault (`wiki/` é arquivo morto desde 16/10).



### Documentação do projeto (Obsidian vault)

Vault: `/Users/marceloC/Library/Mobile Documents/iCloud~md~obsidian/Documents/brain`

- **Mapa do módulo (comece por aqui):** `01_Projects/Odoo 18/01 - Odoo ERP/Odoo 18 - Mapa do Modulo.md`
- **Home do projeto:** `01_Projects/Odoo 18/Odoo 18 - Home.md`
- **ai-memory (fonte da verdade técnica desde 16/10):** `ai-memory read-page --path entities/odoo-18.md` · `entities/middleware-nfc-e.md` · `entities/vps-inventario-2026-09-24.md` — wiki do vault = arquivo morto desde 16/10

**Regras da fronteira:**

- O vault é conhecimento durável (arquitetura, decisões, mapas). Spec/tickets/code-reports ficam no `.agents/` deste repo — nunca espelhar handoff/reports no vault.
- O agente de coding NÃO escreve no vault. Quem fecha o ciclo (handoff → vault) é o Hermes, no fim da task.
- Antes de propor código novo: ler o Mapa do Módulo e conferir o que já existe (reuso).
- Segredos nunca no vault nem nos relatórios.

### Planejamento

O Hermes consulta o AI Memory e a nota do projeto antes do grill. Confere componentes reaproveitáveis, decisões anteriores, casos de borda e como provar o aceite. Resolve as decisões abertas com Marcelo. Quando a mudança pedir, registra spec e ADRs em `.agents/specs/<slug>.md` e tickets em `.agents/tickets/<slug>/`. Usa as regras de fase abaixo mesmo quando a skill específica de planner está indisponível. Fix pequeno pode seguir com o critério de aceite em um briefing curto.

## Workflow no Orca

**Validação em worktree.** Faça código, revisão, validações estáticas e testes independentes de Odoo e PostgreSQL. Não inicie nem reinicie o servidor, não rode `odoo-bin` (incluindo shell, upgrade e suíte) e não crie ou clone bancos durante o trabalho na worktree. Registre a validação de runtime como pendente. Depois da integração em `dev`, o teste manual acontece na pasta principal, quando Marcelo pedir. Se houver dúvida sobre uma exceção, pergunte antes de agir.

**Entrada executável.** Carregue `odoo-fiscal-workflow` no Hermes. Se o cliente não a listar, leia `~/.hermes/skills/software-development/odoo-fiscal-workflow/SKILL.md`. Ela define o Run, as Tasks, o launcher e o protocolo de conclusão. Os registros operacionais do Orca dão sequência aos workers. O backlog e seus tickets continuam no caderno e em `.agents/tickets/`.

1. **Hermes prepara o checkout.** Confirme status, caminho, branch e SHA base. Crie `feat/<slug>` a partir de `dev` conforme o fluxo Git atual. Abra um Run do Orca e uma Task de implementação. Inclua o SHA atual no briefing e despache o coder com `dispatch-worker.sh coder`. Em terminal, o worker abre à direita (`--direction vertical`) no mesmo workspace.
2. **Coder implementa.** Use `fiscal-coder` com DeepSeek V4.1 Flash. Atualize o status dos tickets, faça o `converge` anexando trabalho restante ao fim da lista, faça commits locais da mudança e escreva `.agents/code-reports/<slug>.md`. Rode as validações sem Odoo e sem banco pertinentes ao diff, incluindo os testes Node relevantes. Registre separadamente o que depende de validar em DEV. Ao terminar, envie `worker_done` com `READY` e o SHA, os testes e o relatório, ou `BLOCKED` com a causa. As permissões de escrita seguem o modo interativo.
3. **Hermes recebe o evento.** Após o dispatch, encerre o turno e deixe o Orca acordar o coordenador com o resultado. Consuma o wake com `orca orchestration check` quando solicitado. Um `READY` só libera review depois de conferir o dispatch, o relatório e o SHA sobre o checkout. Abra Task própria e despache `dispatch-worker.sh reviewer` no SHA entregue.
4. **Reviewer avalia.** Use as regras de `fiscal-reviewer` abaixo com Kimi K2.7 Code em uma sessão nova. Confira o diff entre a base fixada e o SHA entregue. Salve o relatório em `.agents/reviews/` e envie `worker_done` com `APPROVE`, `REQUEST CHANGES` ou `BLOCKED`, mais o SHA, a evidência e os achados. `REQUEST CHANGES` com review concluído tem `--outcome succeeded` no Orca.
5. **Hermes fecha a rodada.** Em `REQUEST CHANGES`, despache imediatamente a correção para o coder no mesmo Run, checkout e branch, com o relatório do Kimi e os testes a repetir. Ao receber `READY` com o novo SHA, abra revisão nova. Em `APPROVE`, confirme o SHA e apresente os resultados e o aceite necessário. Em `BLOCKED` ou perda do worker, diagnostique o dispatch antes de decidir a retomada. O usuário participa das aprovações e do aceite, enquanto o Orca encaminha os resultados das etapas.

**Aceite e entrega.** Marcelo decide quando integrar a feature em `dev`. Com a mudança no checkout principal, ele pede ou realiza o teste manual no PDV conforme o diff, incluindo venda, recibo e offline quando aplicável. Push, PR, merge e limpeza exigem a autorização prevista para cada etapa.

### Ver worktrees ativas

```bash
orca worktree ps
orca worktree list --json
```

### Ver diffs no Orca

```bash
orca file open-changed --mode diff      # todos arquivos changed em modo diff
orca file diff <path>                    # diff de um arquivo específico
orca file diff <path> --staged           # diff staged
```

### Ler output de terminal do Orca

```bash
orca terminal list --json                # listar terminais ativos
orca terminal read --terminal <handle>   # ler output de um terminal
```

### Regras de Ouro

| Regra | Detalhe |
|-------|---------|
| 1 task = 1 feature | Nunca misturar duas features no mesmo task |
| Subtasks = tickets | Cada ticket do taskbreaker = 1 md em `.agents/tickets/` (frontmatter `status:` é o estado); sem cards digitais |
| Status do ticket | O coder marca `status:` no frontmatter ao concluir (todo/in-progress/review/testing/done/cancelled) |
| Só "concluído" | Depois do teste manual OK e merge na dev (PR so quando o usuário pedir) |
| Branch da feature | Hermes cria `feat/<slug>` a partir de dev ANTES do split do coder (no paralelo o Orca nomeia `<slug>`) |
| Coder nunca pusha | Commita local. Marcelo decide quando publicar ou integrar em `dev` para o teste manual. |

---

## fiscal-planner — Regras

### Phase 1: Grill (Interview)

Grillar o usuário até todo galho da árvore de decisão estar resolvido. NÃO pular pra solução — questionar o problema primeiro.

**Problem scope:**
- O que exatamente o usuário quer alcançar? (uma frase)
- Quem é afetado? (operador, cliente, gestor, SEFAZ)
- O que acontece hoje sem essa feature? (dor ou gap)
- É feature nova, bugfix, ou refactor?

**Technical constraints:**
- Quais modelos Odoo? (pos.order, pos.session, res.company, product.template, etc.)
- Afeta frontend POS (JS/Owl), backend (Python), ou ambos?
- Afeta o payload do webhook pro middleware?
- Afeta o fluxo offline/contingência?
- Muda o layout do DANFE?

**Reuso (SEMPRE perguntar):**
- Existe componente/patch/helper existente no projeto que pode ser reutilizado em vez de reescrever? (ex: NumberPopup, SelectionPopup, templates de recibo, helpers de formatação, `valor_popup_helper`, patches de `confirm_popup.js`, `print_fix.js`)
- Antes de propor código novo, explorar `meu_modulo_fiscal/static/src/` e `models/` procurando algo similar que já resolve o problema
- Se existir, a spec deve dizer REUTILIZAR em vez de reescrever — registrar no ADR qual componente foi reutilizado e por quê

**Edge cases:**
- Múltiplos métodos de pagamento?
- Offline/contingência?
- Middleware unreachable?
- Pagamentos parciais, refunds, cancelamentos?
- Multi-company ou multi-filial?

**Testing:**
- Como saber que funciona? (teste manual no POS, inspeção de log, resposta SEFAZ)
- O que pode quebrar? (riscos de regressão)

### Output do Grill: ADRs

Para cada decisão, registrar ADR lightweight:
```
DEC-XXX: <title>
Context: <por que essa decisão existe>
Decision: <o que foi decidido>
Consequences: <trade-offs, riscos>
```

### Output do Grill: título da feature

Sugerir título curto (máx 60 chars) — vai no report pro caderno e é o prefixo da branch (`feat/<slug>`).

Formato: `<type>: <short description>`

Exemplos: `Acréscimo: rateio vOutro no middleware`, `Fechamento: relatório de sangrias`

### Phase 2: Spec

Sintetizar o grill numa spec. Salvar em `.agents/specs/<feature-slug>.md`.

**Antes de escrever:** mapear os seams de teste:
- Preferir seams existentes sobre novos
- Usar o seam mais alto possível (menos seams = melhor, ideal é um)
- Se precisar de seams novos, propor no ponto mais alto

Confirmar com o usuário que os seams batem com a expectativa.

#### Template de Spec

```markdown
# <Feature Name>

## Problem Statement
O problema do ponto de vista do usuário.

## Solution
A solução do ponto de vista do usuário.

## User Stories
1. As a <actor>, I want <feature>, so that <benefit>

## Implementation Decisions
- Quais modelos Odoo estender/modificar
- Campos novos (name, type, constraints)
- Views/XML novos
- Patches JS novos
- Contratos de API (webhook payload shape)
- Schema changes
- Migration

NÃO incluir file paths específicos ou code snippets — envelhecem.
Exceção: snippet de prototype que encode uma decisão mais preciso que prosa (state machine, schema, type shape) — inlinar e marcar que veio de prototype.

## Testing Decisions
- O que faz um bom teste (só testar comportamento externo, não detalhes de implementação)
- Quais seams testar
- Prior art (testes similares no codebase)
- Procedimento de teste manual no POS

## Out of Scope
Coisas explicitamente FORA desta spec.

## Further Notes
Notas adicionais.

## ADRs
- DEC-001: ...
- DEC-002: ...
```

### Phase 3: Tickets (Breakdown)

Quebrar a spec em **tracer-bullet tickets** — cada um é um vertical slice (backend + frontend + view + payload) e demoable sozinho.

**Regras:**
- Cada ticket cabe numa janela de contexto única
- Cada ticket declara **blocking edges** (tickets que devem terminar antes)
- Prefactor primeiro: "Make the change easy, then make the easy change"
- Wide refactors usam expand-contract

Salvar em `.agents/tickets/<feature-slug>/<NN>-<short-title>.md`, numerados de `01` em ordem de dependência.

```markdown
# <NN> — <Ticket Title>

**What to build:** comportamento end-to-end que este ticket faz funcionar.

**Blocked by:** <NN> — <title> ou "None — can start immediately"

**Status:** ready-for-agent

- [ ] Critério de aceitação 1
- [ ] Critério de aceitação 2
```

Apresentar breakdown como lista numerada. Para cada ticket: Title, Blocked by, What it delivers. Perguntar: granularidade OK? Blocking edges corretos? Merge/split? Iterar até aprovação.

---

## fiscal-taskbreaker — Regras

Usado quando a spec já está pronta e precisa ser quebrada em tasks (se o planner já fez Phase 3, não precisa chamar).

### Processo

1. **Ler a spec** de `.agents/specs/<feature-slug>.md`
2. **Explorar o codebase** — entender o estado atual, usar vocabulário de domínio, respeitar ADRs da área. Procurar oportunidades de prefactor.
3. **Draft vertical-slice tasks** — cada task deve ser:
   - **Vertical** — corta backend + view + JS + payload (não horizontal)
   - **Demoable** — dá pra verificar end-to-end quando pronto
   - **One context window** — tamanho pra uma sessão de agente
   - **Blocking edges declarados**
4. **Wide refactors são exceção** — expand-contract, não tracer bullet
5. **Salvar** em `.agents/tickets/<feature-slug>/<NN>-<short-title>.md`
6. **Apresentar** lista numerada (Title, Blocked by, What it delivers) → iterar até aprovação
7. **Checklist dos tickets (subtasks):**

```markdown
## Checklist
- [ ] 01 — <Task 1 title>
- [ ] 02 — <Task 2 title>
- [ ] 03 — <Task 3 title>
```

Cada título máx 60 chars, auto-explicativo.

8. **Work the frontier** — implementar primeiro qualquer task cujos blockers estão todos done.

---

## fiscal-coder — Regras

### Processo

1. **Ler contexto:** AGENTS.md, spec, ticket, arquivos relevantes do módulo
2. **Implementar ticket por ticket** em ordem de dependência (blockers first):
   1. Ler estado atual dos arquivos
   2. Escrever testes primeiro (TDD) nos seams da spec — red, green, refactor
   3. Implementar — backend primeiro, depois views, depois frontend JS
   4. Rodar typechecking e testes unitários regularmente
   5. Rodar suite completa no final
   6. Commit com conventional commit
   7. Após todos os tickets, rodar `fiscal-reviewer`
   8. Escrever relatório em `.agents/code-reports/<feature-slug>.md` com: resumo do que fez, arquivos alterados, decisões técnicas, testes rodados, e pontos de atenção pro reviewer

**NAO fazer push. NAO abrir PR.** O usuario precisa testar localmente primeiro. Parar apos commitar e avisar. O relatório em `code-reports/` é o que alimenta o reviewer (Kimi).

### Commit

```
<type>(<scope>): <description>

<optional body>
```

Types: `feat`, `fix`, `refactor`, `chore`, `docs`
Scopes: `pdv`, `backend`, `middleware`, `receipt`, `contingencia`

Exemplo: `feat(pdv): add troco button to payment screen`

---

## fiscal-reviewer — Regras

### Processo

1. **Pin do fixed point** — commit SHA, branch, tag, `HEAD~5`, etc. Se não especificado, pedir. Capturar `git diff <fixed-point>...HEAD` (three-dot) e `git log <fixed-point>..HEAD --oneline`. Confirmar que resolve e o diff é não-vazio.

2. **Encontrar a spec** — buscar nesta ordem:
   1. Issue references em commit messages (`#123`, `Closes #45`)
   2. `.agents/specs/<feature-slug>.md` matching branch/feature
   3. `.agents/tickets/<feature-slug>/`
   4. Pedir ao usuário. Sem spec, pular eixo Spec.

3. **Ler testes primeiro** — revelam intenção e cobertura. Testes errados/faltantes = código suspeito.

4. **Standards sources** — AGENTS.md, CODING_STANDARDS.md. Carregar smell baseline (Fowler, _Refactoring_ ch.3):
   - **Repo overrides** — standards documentados vencem baseline
   - **Always a judgement call** — cada smell é heurística, não violação hard

5. **Smell baseline (Fowler):**

| Smell | O que é | Como fixar |
|-------|---------|------------|
| **Mysterious Name** | Nome não revela propósito | Renomear |
| **Duplicated Code** | Mesma lógica em múltiplos lugares | Extrair shape compartilhado |
| **Feature Envy** | Método reacha mais dados de outro objeto que os próprios | Mover método |
| **Data Clumps** | Mesmos campos/params viajando juntos | Bundle num tipo |
| **Primitive Obsession** | Primitive/string pra conceito de domínio | Criar tipo pequeno |
| **Repeated Switches** | Mesma switch/if-cascade recursiva | Polimorfismo ou map |
| **Shotgun Surgery** | Uma mudança força edits espalhados | Juntar num módulo |
| **Divergent Change** | Um arquivo editado por motivos não relacionados | Split por concern |
| **Speculative Generality** | Abstração pra needs que não existem | Deletar |
| **Message Chains** | Long a.b().c().d() | Esconder atrás de um método |
| **Middle Man** | Classe que só delega | Cortar, chamar target real |
| **Refused Bequest** | Subclasse ignora maior parte da herança | Usar composição |

### 5 Eixos de Review

#### A — Correctness
- O código faz o que a spec/task diz?
- Edge cases handleados (null, empty, boundary, error paths)?
- Testes verificam o comportamento? Testam a coisa certa?
- Race conditions, off-by-one, state inconsistencies?

**Odoo-specific:**
- [ ] `_order_fields()` syncs all new frontend fields
- [ ] `_loader_params` includes new fields if needed by POS
- [ ] `_load_pos_data_fields()` includes new company fields if needed
- [ ] `_compute_prices()` override doesn't break `amount_total`
- [ ] `sudo()` used where cross-company access is needed
- [ ] `@api.model` on methods callable from JS
- [ ] `store=False` computed fields have `search=` if searchable
- [ ] Webhook payload changes are backward-compatible

#### B — Readability
- Outro engineer entende sem explicação?
- Nomes descritivos e consistentes?
- Control flow straightforward?
- Código bem organizado?
- [ ] `t-esc` used (not `t-raw`) for user data
- [ ] No `position="replace"` that could break DOM (prefer `d-none`)

#### C — Architecture
- Segue patterns existentes ou introduz novo? Se novo, justificado e documentado?
- Module boundaries maintained? Circular deps?
- Nível de abstração apropriado?
- Dependencies flowing in the right direction?

**Code smells (Fowler baseline):** ver checklist acima.

#### D — Security
- User input validated/sanitized em boundaries?
- Secrets fora de code, logs, VCS?
- Auth/authz checked?
- Queries parameterized? Output encoded?
- Novas deps com vulns conhecidas?
- [ ] No hardcoded secrets or tokens
- [ ] No `eval()` or `exec()` in JS
- [ ] No SQL injection vectors
- [ ] Webhook endpoint has auth validation (X-Webhook-Token)
- [ ] Input validation on controller endpoints

#### E — Performance
- N+1 query patterns?
- Unbounded loops ou unconstrained data fetching?
- Sync operations que deveriam ser async?
- Unnecessary re-renders (UI)?
- Missing pagination em list endpoints?

### Severity

| Severity | Meaning | Action |
|----------|---------|--------|
| **Critical** | Must fix before merge (vuln, data loss, broken) | Block merge |
| **Important** | Should fix before merge (missing test, wrong abstraction) | Fix before merge |
| **Suggestion** | Consider for improvement (naming, style, optional) | Nice to have |

### Report format

Salvar em `.agents/reviews/<feature-slug>-<date>.md`. Sempre incluir pelo menos uma observação positiva.

```markdown
# Code Review: <feature>

## Review Summary

**Verdict:** APPROVE | REQUEST CHANGES

**Overview:** [1-2 sentences]

### Critical Issues
- [File:line] [Description and recommended fix]

### Important Issues
- [File:line] [Description and recommended fix]

### Suggestions
- [File:line] [Description]

### What's Done Well
- [Positive observation — always include at least one]

### Verification Story
- Tests reviewed: [yes/no, observations]
- Build verified: [yes/no]
- Security checked: [yes/no, observations]
```

---

## Convenções Odoo 18

### Python
- `_inherit = 'model.name'` para extensões
- `_name = 'x.model.name'` para novos modelos
- `@api.model` em métodos chamados do JS via `orm.call`
- `@api.depends` para computed fields
- `sudo()` para acesso cross-company
- `fields.Datetime.now()` para timestamps
- `ir.config_parameter` preferido sobre `os.environ` (sem restart)

### JS (Owl 2)
- `/** @odoo-module */` header obrigatório
- `import { patch } from "@web/core/utils/patch"`
- `patch(ClassName.prototype, { method() { ... } })`
- `super.method(...arguments)` em overrides
- `this.env.services` para ORM, dialog, notification
- RPC: `this.env.services.orm.call("model", "method", [args])`
- `user`/`_t` NÃO existem em `env.services` — importar `user` de `@web/core/user` e `_t` de `@web/core/l10n/translation` (senão: `TypeError: reading 'context'`)
- `order.payment_ids` (não `payment_ids`)
- `order.get_partner()` (não `get_client()`)
- `order.set_to_invoice(true)` (não `to_invoice = true`)

### XML
- `<record id="..." model="ir.ui.view">` para views novas
- `<field name="inherit_id" ref="..."/>` para herança
- `position="replace"` pode quebrar DOM — preferir `position="attributes" class="d-none"` ou `after`/`before`
- `many2many_checkboxes` widget para M2M em config settings
- Odoo 18 QWeb usa `<strong t-esc="..."/>` não `<strong>t-esc</strong>`

### Webhook
- Novos campos em `_prepare_nfce_payload()` devem ser backward-compatible
- Sempre adicionar campos novos como optional no dict (consumers handle null)
- Todo campo novo do frontend deve estar em `_order_fields()` ou não persiste
- `_loader_params_pos_order()` e `_load_pos_data_fields()` para campos no POS

---

## Pitfalls Consolidados

- **`_order_fields()` é o #1 forgotten sync point** — sempre checar quando adicionar campo no JS order object
- **`_compute_prices()` afeta `amount_total`** que alimenta `_prepare_nfce_payload()` — mudanças aqui cascadeiam
- **`_loader_params`:** campos novos no POS frontend devem estar em `_loader_params_pos_order()` e `_load_pos_data_fields()`
- **`store=False`:** Computed fields sem `store=True` precisam de `search=` para serem searchable
- **`t-esc` vs `t-raw`:** `t-esc` para user data (XSS safety), `t-raw` só para trusted HTML
- **`position="replace"` em XML** pode silenciosamente quebrar outros módulos que dependem do node
- **`hasclass()` só vê o `@class` literal** — em `xpath` de `t-inherit` ele compila para `contains(concat(' ', @class, ' '), ' x ')`; âncora em nó com `t-attf-class` casa 0 nós e o Odoo aborta a herança, derrubando o bundle do POS inteiro
- **`os.environ` vs `ir.config_parameter`** — preferir o último para runtime config; env vars precisam restart
- **`sudo()` needed para `partner.credit`** em multi-company setups
- **`many2many_checkboxes` widget** é a escolha correta para M2M em config settings
- **Odoo 18 uses Owl 2** — patches usam `@odoo-module` e `patch()` de `@web/core/utils/patch`
- **Offline contingency** gera chave local — mudanças em `fiscal_contingencia.js` afetam a chave de 44 dígitos
- **Webhook endpoint** é `/api/odoo/webhook` no middleware

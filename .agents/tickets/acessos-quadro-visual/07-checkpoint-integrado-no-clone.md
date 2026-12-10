---
id: 07
title: Checkpoint integrado do quadro no clone
status: ready-for-agent
blocked_by: [02, 05, 06]
spec: .agents/specs/acessos-quadro-visual.md
size: S
---

# 07 — Checkpoint integrado do quadro no clone

**What to build:** nenhuma feature nova. Fechar o ciclo: suíte completa, verificação de que PDV e segurança não mudaram, prova ao vivo do roteiro da spec e relatório do coder pronto para o reviewer.

**Blocked by:** 02 — Painel "Quem vê o quê" · 05 — Arrastar a pessoa até o card · 06 — Retirar e reaplicar pelo card

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Rodar em **banco de teste/clone** (nunca produção): `-u meu_modulo_fiscal` sem erro/aviso de view órfã; suíte focada de acessos (`test_acessos_*`) e suíte completa do módulo; `node meu_modulo_fiscal/tests/test_acessos_quadro_ui.js` e `test_acessos_matriz_ui.js`; `.agents/tests/test_manifest_order.py`.
- Greps de fronteira (registrar a saída no relatório): `acessos_quadro` ausente em `point_of_sale._assets_pos`; nenhum `ir.model.access`/`ir.rule`/grupo/CSV de segurança novo no diff; `git diff <base>...HEAD --stat` mostra **só** arquivos novos do quadro + manifesto (nenhum arquivo da fase 1); JS do quadro sem `t-raw`, sem `eval`, sem RPC fora da whitelist.
- Prova ao vivo (agent-browser, `http://localhost:8069`, `--dev=assets`; o Hermes reinicia o server): roteiro "Procedimento manual" da spec, passos 1–10, com capturas. Incluir o layout estreito (< 1100 px) e o usuário **sem** login técnico (sem menu; RPC direta recusada).
- Relatório em `.agents/code-reports/acessos-quadro-visual.md` listando: o que foi verificado na fonte do Odoo × o que ficou **não verificado** (itens (a)–(f) da spec), desvios, e riscos para o reviewer (acoplamento do reuso do widget — DEC-021; duplicação visual do cabeçalho se o ticket 04 da fase 1 chegar antes).
- Status dos tickets 01–06 para `review`; **NÃO** push, **NÃO** PR.

- [ ] Suíte focada e completa verdes; `-u` limpo no clone; `test_manifest_order.py` verde.
- [ ] Greps de fronteira registrados: PDV sem asset de acessos; segurança sem novidade; só arquivos novos + manifesto.
- [ ] Roteiro manual de 10 passos executado ao vivo, com capturas (incluindo estreito e não técnico).
- [ ] Relatório do coder com verificado × não verificado e riscos; tickets 01–06 em `review`; nada pushado.

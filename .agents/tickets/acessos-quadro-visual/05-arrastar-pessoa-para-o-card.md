---
id: 05
title: Arrastar a pessoa do rail até o card abre a prévia
status: ready-for-agent
blocked_by: [03, 04]
spec: .agents/specs/acessos-quadro-visual.md
size: S
---

# 05 — Arrastar a pessoa do rail até o card abre a prévia

**What to build:** o gesto: arrastar uma pessoa do rail e soltar num card de perfil dispara **exatamente** o mesmo caminho do botão do ticket 04 (`decidirDrop` → wizard com prévia). Durante o arrasto, os cards elegíveis se destacam; cards arquivados e pessoas protegidas não aceitam drop (com toast ao soltar/arrastar).

**Blocked by:** 03 — Grid de cards de perfis · 04 — Atribuir perfil pelo quadro via wizard de prévia

**Status:** ready-for-agent

**Notas de implementação / reuso**
- HTML5 nativo (DEC-033): `draggable="true"` na pessoa, `dragstart`/`dragend` no rail, `dragover` (com `preventDefault` só se elegível) e `drop` no card. A pessoa arrastada vive em `state.arrastando` — **não** ler `dataTransfer` no `dragover`. Setar `dataTransfer.setData("text/plain", …)` só para o Firefox iniciar o arrasto (sem dado sensível) e `effectAllowed = "copy"`.
- **Zero lógica nova de decisão:** o handler de drop só chama `decidirDrop` + o executor do ticket 04. Estados: `elegivel`, `alvoAtivo`, classes `o_acessos_drop_ok`/`o_acessos_drop_negado` (com texto/ícone na dica, não só cor).
- Desligar o `draggable` em ponteiro grosso (`matchMedia("(pointer: coarse)")`); os botões do ticket 04 continuam.
- Conferir na fonte/browser (marcar não verificado): comportamento de `dragover`/`drop` dentro do contêiner da client action (não há captura pelo web client); foco/teclado: o card não precisa ser focável, o equivalente por botão já cobre.
- Testes: Node — o template tem os handlers (`t-on-dragstart`, `t-on-dragover`, `t-on-drop`) e o JS **não** tem RPC além da whitelist; helpers `estadoDrop(pessoa, perfil)` (classe/dica) puros. **Prova ao vivo obrigatória** (agent-browser): arrastar pessoa sem perfil → card → wizard com prévia; arrastar para o mesmo perfil → toast; arrastar a conta protegida → toast; cancelar o diálogo não grava nada.

- [ ] Soltar a pessoa no card abre o wizard de prévia (mesmo resultado do botão), nunca aplica direto.
- [ ] Cards elegíveis destacam durante o arrasto; arquivados e protegidas recusam com toast.
- [ ] Soltar em perfil que a pessoa já tem: toast; desatualizado: reaplicação com prévia.
- [ ] Sem ponteiro de precisão, o arrasto fica desligado e os botões bastam.
- [ ] Prova ao vivo do arrasto registrada no relatório do coder; teste Node de contrato verde.

---
id: 02
title: Painel "Quem vê o quê" reusando o widget da matriz
status: ready-for-agent
blocked_by: [01]
spec: .agents/specs/acessos-quadro-visual.md
size: S
---

# 02 — Painel "Quem vê o quê" reusando o widget da matriz

**What to build:** clicar numa pessoa do rail abre, na coluna direita, o painel com cabeçalho (avatar com inicial, nome, login, perfis aplicados como chips, × fechar) e, abaixo, a **matriz existente** da pessoa — o widget `acessos_matriz` da fase 1, **sem cópia**. Trocar de pessoa substitui o painel; contas protegidas abrem normalmente.

**Blocked by:** 01 — Quadro navegável com rail de pessoas

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Reuso (DEC-021): no template do quadro, `<AcessosMatrizField record="{ data: { matriz: matriz } }" name="'matriz'" readonly="true"/>`, importando `AcessosMatrizField` do módulo da fase 1 e registrando-o em `static components`. **Não** redeclarar `OPERACOES_CRUD` nem helpers, **não** copiar o template. O payload vem de `orm.call("acessos.servico", "matriz_usuario", [id])` — fonte única.
- Conferir na fonte (marcar não verificado): nome do módulo de asset para o import; props do widget aceitarem um `record` sintético em `--dev=assets` (`standardFieldProps` valida `record` como objeto).
- Estado do painel: `selecionadaId`, `matriz`, `carregando`, `erro`; corrida de cliques (resposta velha não sobrescreve a nova pessoa). `AccessError` → mesmo estado negado do ticket 01.
- Cabeçalho do painel lê os perfis do payload de `quadro()` (já no rail) — sem RPC extra. Chips com texto + ícone (teal = perfil), flag "desatualizado".
- Atualizar (ticket 01) recarrega também a matriz da pessoa selecionada.
- Se o ticket 04 da fase 1 já tiver colocado pessoa/empresas/grupos no cabeçalho do widget, aceitar a duplicação visual (spec, Further Notes) — não esconder nada do widget.
- Testes: Node — o JS do quadro **importa** `AcessosMatrizField`, não redeclara `OPERACOES_CRUD`, não define template de linha CRUD próprio; só chama `matriz_usuario` para o painel. Prova ao vivo (agent-browser): clicar em RAFAEL mostra a matriz real com chip teal "Perfil: Gestão de caixa" e laranja nos demais.

- [ ] Clicar numa pessoa mostra a matriz por área com chips CRUD, origem e escopo, renderizada pelo widget existente.
- [ ] Cabeçalho mostra pessoa e perfis aplicados (com flag desatualizado); × fecha o painel.
- [ ] Trocar de pessoa rapidamente nunca mostra a matriz da pessoa anterior.
- [ ] Conta protegida abre a matriz normalmente.
- [ ] Teste Node garante o reuso (import do widget; nada duplicado); prova ao vivo registrada no relatório.

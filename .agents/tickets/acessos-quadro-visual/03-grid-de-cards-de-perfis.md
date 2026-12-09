---
id: 03
title: Grid de cards de perfis com integrantes e desatualizado
status: ready-for-agent
blocked_by: [01]
spec: .agents/specs/acessos-quadro-visual.md
size: M
---

# 03 — Grid de cards de perfis com integrantes e desatualizado

**What to build:** a coluna central passa a mostrar um **card por perfil ativo**: nome, chip "Ativo", descrição curta, chips das **áreas cobertas** (texto + ícone), contadores rotulados (Integrantes aplicados pela ferramenta · Áreas cobertas · Modelos) e chip âmbar "N desatualizado(s)". Rodapé: ✎ editar perfil (abre o form existente) e ⌄ expandir. Expandido: **integrantes** (avatar com inicial, nome, login) com flag "desatualizado". Toggle "Mostrar arquivados": perfis arquivados com vínculos aparecem tracejados com chip "Arquivado".

**Blocked by:** 01 — Quadro navegável com rail de pessoas

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Sem backend novo: tudo vem de `quadro().perfis` (ticket 01). Clicar num integrante seleciona a pessoa no rail/painel (reaproveita o estado do ticket 02 quando existir; antes dele só destaca no rail).
- ✎ → `action.doAction({ type: "ir.actions.act_window", res_model: "acessos.perfil", res_id, views: [[false, "form"]] })` (form existente). Atalho "Perfis" do cabeçalho abre `meu_modulo_fiscal.action_acessos_perfis` (xmlid a conferir).
- Helpers puros exportados + método homônimo no componente: `contadoresCard(perfil)` (rótulo com singular/plural, ex.: "1 integrante" / "3 integrantes"), `classeCard(perfil)` (sólido × tracejado), `rotuloDesatualizados(n)`, `listaVisivel(perfis, mostrarArquivados)`.
- Rótulos honestos (DEC-026): tooltip dos integrantes "pessoas que receberam o perfil pela ferramenta; quem tem os mesmos grupos por outra via não entra".
- Todo texto (nomes de perfil/pessoa, descrição) por `t-esc`; nenhum `t-raw`.
- Card expandido guarda estado só na tela (`useState`), como as áreas da matriz.
- Testes: Node (`contadoresCard`, `classeCard`, `listaVisivel`, `rotuloDesatualizados`; chips de área com texto e ícone; classes no SCSS); prova ao vivo: 5 cards seed, RAFAEL como integrante de "Gestão de caixa", marca de desatualizado ao alterar a definição de um perfil no clone.

- [ ] Um card por perfil ativo com integrantes, áreas cobertas e modelos corretos (consistentes com a prévia/Perfis).
- [ ] Expandir lista os integrantes; vínculo desatualizado aparece marcado e o card mostra "N desatualizado(s)".
- [ ] Perfis arquivados com vínculos só aparecem sob o toggle, tracejados e identificados.
- [ ] ✎ abre o form do perfil existente; "Perfis" abre a lista existente.
- [ ] Teste Node dos helpers e do contrato (`t-esc`, sem `t-raw`); sem asset no PDV.

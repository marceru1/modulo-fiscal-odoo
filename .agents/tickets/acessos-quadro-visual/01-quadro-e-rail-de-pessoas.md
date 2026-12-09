---
id: 01
title: Quadro navegável com rail de pessoas (serviço, menu e guarda)
status: ready-for-agent
blocked_by: []
spec: .agents/specs/acessos-quadro-visual.md
size: M
---

# 01 — Quadro navegável com rail de pessoas (serviço, menu e guarda)

**What to build:** o tracer bullet de ponta a ponta. Acessos → **Quadro** abre uma página cheia (client action nova) em 3 colunas onde a coluna central e a direita ainda são placeholders, mas o **rail de pessoas já é real**, alimentado por `acessos.servico.quadro()`: busca, toggle "Sem perfil aplicado", badge verde (nº de perfis ativos) / âmbar "!" (sem perfil) / cadeado (conta protegida), marca ⚠ de desatualizado, chips de resumo e botão Atualizar. Fora da conta técnica: menu oculto e, por RPC/URL direta, estado negado sem dados.

**Blocked by:** None — can start immediately (a branch nasce de `feat/acessos-consulta-matriz`; a matriz da fase 1 só é necessária a partir do ticket 02).

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Backend, arquivo **novo** `models/acessos_quadro.py` (`_inherit = 'acessos.servico'`): `quadro()` com o contrato da spec (pessoas + perfis + resumo; perfis completos já neste ticket para o 03 só renderizar). Guarda `_exigir_administracao_acessos`. `protegida` = `_validar_usuario_alvo` levantando `UserError` (DEC-022) — não duplicar a regra. `areas`/`n_modelos` via `_concessoes_de_grupos` agrupado pela ordem de `_areas_da_matriz`. Registrar o arquivo em `models/__init__.py`.
- View nova `views/acessos_quadro_views.xml`: `ir.actions.client` (tag `meu_modulo_fiscal.acessos_quadro`) + `menuitem` "Quadro" sob `menu_acessos_root`, sequência 5, `groups="base.group_system"` (a árvore já é filtrada para não-técnicos por `acessos_menu.py`). Registrar no manifesto **depois** de `acessos_pessoas_views.xml` (o menu raiz nasce lá).
- Frontend novo: `static/src/js/acessos_quadro.js` (componente `AcessosQuadro`, `registry.category("actions").add(TAG, …)` como `consulta_vendas_caixa_dia.js`), `static/src/xml/acessos_quadro.xml`, `static/src/css/acessos_quadro.scss`. Assets **só** em `web.assets_backend`, JS antes do XML, **depois** de `acessos_matriz.js`; nada em `point_of_sale._assets_pos`; respeitar `.agents/tests/test_manifest_order.py`.
- Helpers puros **exportados** e métodos homônimos no componente (lição da fase 1): `filtrarPessoas(pessoas, busca, apenasSemPerfil)` (sem acento/caixa, nome e login), `badgePessoa(pessoa)` (tipo `ok|alerta|protegida`, texto e ícone), `resumoChips(resumo)`.
- Layout: CSS grid de 3 colunas (rail ≈ 300 px / grid elástico / painel ≈ 400 px) e `@media (max-width: 1100px)` empilhando rail → cards → painel (DEC-030). Cor com ícone **e** texto (verde ok, âmbar alerta, cadeado).
- Estado negado: `try/catch` do `orm.call("acessos.servico", "quadro")`; em `AccessError` mostrar aviso genérico "Acesso restrito" **sem nenhum nome/dado**.
- Rótulos honestos (DEC-026): "Sem perfil aplicado" + tooltip "não significa sem acesso: a pessoa pode ter grupos nativos".
- `source-driven-development` antes de codar: confirmar `standardActionServiceProps`, `useService("orm")`, `Dropdown` (se usado já aqui), nome de módulo de asset. Marcar o não verificado no relatório.
- Testes: `tests/test_acessos_quadro.py` (payload de pessoas e resumo, `sem_perfil`, `n_perfis_ativos` só de perfis ativos, `protegida`, perfis/integrantes/`desatualizado`/arquivado só com vínculo, `areas` = `_concessoes_de_grupos`, guarda: comum, gestor, `group_system` sem login técnico, externo); `tests/test_acessos_quadro_ui.js` (XML sem `&` cru, `t-esc`/sem `t-raw`, action registrada com a tag da view, assets só backend e ordem, função de template = método do componente, helpers puros). Helper existente: `tests/acessos_helper.py`. `git add -f` em `tests/`.

- [ ] Acessos → Quadro abre a página cheia em 3 colunas para a conta técnica; menu oculto para os demais.
- [ ] Rail lista os usuários internos ativos com badge verde (nº de perfis ativos), âmbar "!" sem perfil ou cadeado nas protegidas.
- [ ] Busca sem acento/caixa e toggle "Sem perfil aplicado" filtram o rail; chips de resumo e Atualizar funcionam.
- [ ] `quadro()` recusa não autorizado (chamada direta) e a página mostra estado negado sem dados.
- [ ] Teste Node de contrato (sem `&` cru, `t-esc`, assets só backend) e `TestAcessosQuadro` (payload e guarda) verdes; suíte focada de acessos continua verde; `test_manifest_order.py` verde.
- [ ] Nenhum ACL/`ir.rule`/grupo novo; nenhum arquivo da fase 1 editado além do manifesto.

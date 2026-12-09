# Acessos: quadro visual de perfis (rail, cards e arrastar)

**Data:** 09/12/2026
**Status:** spec fechada (decisão do Marcelo no pre-grill + grill de 09/12) — pronta para tickets.
**Feature-mãe:** `gestao-acessos-por-funcao` (ADRs DEC-001..009) · **Fase 1:** `acessos-consulta-matriz` (DEC-010..019, em review). Esta spec é a **fase 2 da interface visual** e **não supera** nenhum ADR anterior.
**Numeração:** os ADRs desta spec começam em **DEC-020**. O pedido citava "DEC-012+", mas DEC-012..019 já estão tomados pela spec da matriz.
**Título (report/caderno):** `Acessos: quadro visual de perfis (rail, cards e arrastar)` · branch `feat/acessos-quadro-visual` (nasce de `feat/acessos-consulta-matriz`, criada pelo Hermes).

## Problem Statement

Hoje o administrador técnico opera os acessos em telas separadas: Pessoas (lista), Perfis (lista/form) e a matriz de uma pessoa (diálogo). Para responder "quem está em qual perfil, quem ficou sem perfil, o que esta pessoa pode fazer e como movo alguém de função" ele salta entre três telas e monta o quadro na cabeça. A fase 1 entregou o dado certo (matriz por pessoa); falta a **superfície única** que junta pessoas, perfis e matriz e deixa a mudança de perfil a um gesto de distância, **sem abrir mão da prévia assinada** que protege a operação.

## Solution

Uma **página-quadro** no menu Acessos (view full-page, nova action), inspirada nos conceitos do quadro "Access Overview" do `lr_access_policy_manager` e **reconstruída com código próprio em Owl 2**, em 3 colunas:

1. **Rail de pessoas (esquerda):** busca, toggle "Sem perfil aplicado", uma linha por usuário interno com badge — **verde = nº de perfis ativos aplicados**, **âmbar "!" = nenhum perfil aplicado**, **cadeado = conta protegida**.
2. **Grid de cards de perfis (centro):** um card por `acessos.perfil` ativo (sólido), com contadores (integrantes, áreas cobertas, modelos) e chips das áreas; expandir o card lista os **integrantes** (vínculos da ferramenta), com a flag **desatualizado** quando houver.
3. **Painel "Quem vê o quê" (direita):** ao clicar numa pessoa, **reusa o widget `acessos_matriz` da fase 1** (a matriz por área com chips CRUD, origem e escopo) — não é reescrito.

**Mudar perfil** é por **arrastar a pessoa do rail até o card** (ou pelo botão equivalente, sem drag). O gesto **nunca aplica**: ele abre o **wizard de prévia/assinatura que já existe** (`acessos.atribuir.perfil`), já preenchido **e com a prévia calculada**; só o clique explícito em **Aplicar** grava, revalidando a assinatura no servidor. **Retirar** é o × do integrante no card, que abre o mesmo wizard com "Retirar" pré-preenchido.

Não há publicar/despublicar, versão de política nem "última publicação": é a mecânica do LR para um modelo de permissão (ACL por política) que **não temos e não queremos** (DEC-002).

### Mapa do LR → nosso quadro (só conceito, nada copiado)

| LR (referência visual) | Nosso quadro |
|---|---|
| People rail com busca + toggle "Without policy access" | Rail com busca + toggle "Sem perfil aplicado" |
| Badge verde (nº de políticas ativas) / amarelo `!` | Badge verde (nº de perfis ativos) / âmbar `!` / cadeado |
| Card Active (sólido) × Preparing (tracejado) | Card de perfil ativo (sólido) × perfil arquivado (tracejado, só com o toggle "Mostrar arquivados") |
| 3 contadores no card (pessoas, apps, registros) | Integrantes · Áreas cobertas · Modelos |
| Drawer "people covered by this policy" (direct + groups) | Integrantes do perfil (só vínculos; sem "através de grupo de negócio") |
| Painel "Who Sees What" | Widget `acessos_matriz` existente |
| Wizard "Add access" (3 passos) | Nosso wizard de prévia (pessoa → perfis a atribuir/retirar → prévia → Aplicar) |
| Publish/Disable, Version, Last Published, Audit de política | **Fora** (DEC-002). O Histórico da feature-mãe segue sendo o registro |

**Correção de referência (de novo):** no disco, os nomes dos screenshots ainda não batem com o `INTERFACE_REFERENCE.md`. O **quadro** (3 colunas, o layout-alvo e o painel "Who Sees What") está em **`03-policy-form.png`** (Marc Demo) e **`04-add-access-wizard.png`** (David Wilson). `01-board-overview.png` é o formulário da política e `02-board-who-sees-what.png` é o modal "Add access" (o stepper de 3 blocos). Nenhum dos três blocos do modal é copiado: ele só inspira a clareza da prévia.

## User Stories

1. Como administrador técnico, quero ver numa página só as pessoas, os perfis e quem está em cada perfil, para entender a distribuição de funções em segundos.
2. Como administrador técnico, quero ver destacadas as pessoas sem perfil aplicado, para saber quem ainda não foi configurado.
3. Como administrador técnico, quero clicar numa pessoa e ver na hora o que ela pode fazer (matriz por área com origem e escopo), sem abrir outro diálogo.
4. Como administrador técnico, quero arrastar uma pessoa até o card de um perfil e conferir a prévia antes de confirmar, para mudar funções com poucos gestos sem risco de aplicar às cegas.
5. Como administrador técnico, quero ver no card quais integrantes estão desatualizados e reaplicar o perfil a eles, sem que nada se propague sozinho.
6. Como administrador técnico, quero retirar um perfil de uma pessoa pelo card, com a prévia mostrando o que permanece por outras fontes.
7. Como administrador técnico, quero que tudo que o arrastar faz também exista por botão, para usar o quadro sem mouse de precisão.
8. Como responsável pela operação, quero que o quadro seja restrito à conta técnica e não toque no PDV nem na segurança.

## Implementation Decisions

### Fatos verificados (não adivinhados)

Banco vivo `grupo20mais` (SELECTs, 09/12/2026) e código da branch `feat/acessos-consulta-matriz` (`9ba467a`):

- **Pessoas:** 5 usuários internos ativos (`Administrator`/`teste@teste.com` = conta técnica; `suporte`, `Caixa`, `marcelo_teste`, `RAFAEL`). **1** vínculo aplicado (RAFAEL → Gestão de caixa). Conta técnica em `ir.config_parameter` `meu_modulo_fiscal.acessos_contas_tecnicas` = `teste@teste.com`. Portanto, hoje, **4 de 5 pessoas aparecem "sem perfil aplicado"** — o que **não** significa "sem acesso" (podem ter grupos nativos): o rótulo é "Sem perfil aplicado" (DEC-026).
- **Perfis:** 5 seed ativos (Operação de caixa, Gestão de caixa, Operação de estoque, Gestão de estoque, Consulta de vendas), 1 grupo cada. **Catálogo:** 16 modelos em 6 áreas (pdv 4, estoque 3, produto 2, fiscal 5, vendas 1, contatos 1).
- **O que a fase 1 já tem e o quadro reusa:** `acessos.servico.matriz_usuario(usuario_id)` (payload puro, `modo: 'pessoa'`, `apps`, `caveat`); widget `AcessosMatrizField` (`static/src/js/acessos_matriz.js`) que **só lê** `props.record.data[props.name]`; template `meu_modulo_fiscal.AcessosMatrizField`; helpers puros exportados; SCSS escopado em `.o_acessos_matriz`; bundle só `web.assets_backend`.
- **O que a feature-mãe já tem e o quadro reusa:** `acessos.vinculo` (`usuario_id`, `perfil_id`, `grupos_aplicados_ids`, `desatualizado` computado, `action_reaplicar`); `acessos.perfil` (`groups_ids`, `active`, `vinculo_ids`); wizard `acessos.atribuir.perfil` (`usuario_id`, `atribuir_perfil_ids`, `retirar_perfil_ids`, `assinatura`, `previa_texto`, `action_previsualizar`, `action_aplicar` que revalida a assinatura e grava histórico na mesma transação); `acessos.servico.previsualizar/aplicar/reaplicar`, `_validar_usuario_alvo` (recusa root, público, `base.group_system` e logins técnicos) e `_concessoes_de_grupos(grupos)` (modelos/operações que o perfil concede, com herança).
- **Guarda:** `acessos.servico._exigir_administracao_acessos` + mixin `acessos.painel.mixin`. O menu Acessos some para quem não é conta técnica (`ir.ui.menu._filter_visible_menus`, `acessos_menu.py`).
- **Prior art de client action Owl no backend:** `consulta_vendas_caixa_dia.js` (`registry.category("actions").add(TAG, Componente)`, `static props = ["*"]`, `useService("orm")`/`useService("action")`) + `ir.actions.client` com `tag` na view XML.
- **Lição da fase 1 (regressão real):** `&&` cru dentro de atributo de template Owl quebra o bundle (`xmlParseEntityRef`); escreve-se `&amp;&amp;`. O teste Node do quadro **nasce com** a asserção de entidade XML (padrão `assertEntidadesValidas` de `test_acessos_matriz_ui.js`).
- **Lição da fase 1 (template Owl):** função importada no módulo não existe no escopo do template; cada função chamada no XML precisa de método homônimo no componente (teste 9 de `test_acessos_matriz_ui.js`).

**Não verificado na fonte do Odoo 18** (o core não está acessível na pane do planner — o coder confere antes de codar, via `source-driven-development`, e marca no relatório): (a) `standardActionServiceProps` / assinatura de props de uma client action; (b) `Dropdown`/`DropdownItem` de `@web/core/dropdown` (props e eventos); (c) `action.doAction(acao, { onClose })` disparar `onClose` depois que o wizard fecha via `display_notification` com `next: act_window_close`; (d) nome do módulo de asset para importar o widget (`@meu_modulo_fiscal/js/acessos_matriz`); (e) `props.record` como objeto sintético passar na validação de props em modo `--dev=assets`; (f) `notification` service (`add(msg, {type})`) para o toast.

### Formato Owl e arquivos

- **Client action nova** (`ir.actions.client`, tag `meu_modulo_fiscal.acessos_quadro`), página cheia, menu **"Quadro"** sob `menu_acessos_root` (sequência 5, antes de Pessoas), `groups="base.group_system"` como os demais. Menu e RPC herdam a restrição à conta técnica.
- **Arquivos novos** (nenhum arquivo da fase 1 é editado, exceto o manifesto): `models/acessos_quadro.py`, `views/acessos_quadro_views.xml`, `static/src/js/acessos_quadro.js`, `static/src/xml/acessos_quadro.xml`, `static/src/css/acessos_quadro.scss`, `tests/test_acessos_quadro.py`, `tests/test_acessos_quadro_ui.js`.
- **Assets:** só `web.assets_backend`, **depois** de `acessos_matriz.js` (o quadro importa o widget). Nada em `point_of_sale._assets_pos`. Ordem JS antes de XML. `.agents/tests/test_manifest_order.py` continua verde.
- **Render:** todo texto vindo do payload (nome de pessoa/perfil/grupo, domínio) sai por `t-esc`; nunca `t-raw`/`Markup`.

### Contrato do serviço — dados puros, sem HTML

`acessos.servico.quadro()` (guarda `_exigir_administracao_acessos`, arquivo novo `_inherit = 'acessos.servico'`):

```
quadro = {
  resumo:  {pessoas, sem_perfil, desatualizados},          # sem_perfil exclui protegidas
  pessoas: [{id, name, login, protegida,
             perfis: [{vinculo_id, perfil_id, nome, ativo, desatualizado}],
             n_perfis_ativos, sem_perfil, tem_desatualizado}],
  perfis:  [{id, name, descricao, ativo,
             integrantes: [{vinculo_id, usuario_id, nome, login, desatualizado}],
             n_integrantes, n_desatualizados,
             areas: [{area, rotulo, modelos}], n_areas, n_modelos}],
}
```

(prototype de contrato — nomes finais fecham no ticket 01.)

- Pessoas: usuários internos ativos (`share = False`), ordem por nome. `protegida` vem de **chamar `_validar_usuario_alvo` e capturar `UserError`** — a regra continua em **um** lugar (DEC-022).
- Perfis: todos os ativos; arquivados **somente se tiverem vínculo** (o front esconde-os por padrão).
- `areas`/`n_modelos` vêm de `_concessoes_de_grupos(perfil.groups_ids)` agrupado por área do catálogo, na ordem de `_areas_da_matriz`. Perfil sem grupo concede nada → 0 áreas.
- `n_perfis_ativos` conta só vínculos cujo perfil está ativo; `desatualizado` é o computado de `acessos.vinculo` (não recalcular).

**Entrada do wizard** — `acessos.atribuir.perfil.abrir_para_quadro(usuario_id, atribuir_ids, retirar_ids)` (`@api.model`, no mesmo arquivo novo via `_inherit`): cria o wizard já preenchido, chama `action_previsualizar()` e devolve a `ir.actions.act_window` (`target: new`, `res_id`) que ele já devolve. Reuso total do wizard e do serviço; falha de `_validar_usuario_alvo` (pessoa protegida) ou perfil arquivado/inexistente vira `UserError` (toast de erro no cliente). **Esse método nunca chama `aplicar`.**

### Comportamento do quadro

- **Rail:** busca por nome/login (sem acento, sem caixa); toggle "Sem perfil aplicado" (filtra `sem_perfil`); badge verde com o nº de perfis ativos; **âmbar "!"** quando `sem_perfil` e não protegida; **cadeado** quando protegida (sem alerta, **não aceita drop**, mas **abre a matriz normalmente**); marca ⚠ pequena quando `tem_desatualizado`. Clicar seleciona e abre o painel (nova seleção substitui; × fecha).
- **Cabeçalho:** título "Quadro de acessos", chips de resumo (`N sem perfil aplicado` clicável → liga o toggle; `N desatualizados`), botão **Atualizar** (recarrega `quadro()` e o painel), atalho **Perfis** (abre a lista de perfis existente) — sem "Nova política".
- **Cards:** nome + chip "Ativo"; descrição curta; chips de área (texto + ícone); contadores com rótulo ("Integrantes aplicados pela ferramenta", "Áreas cobertas", "Modelos"); chip âmbar "N desatualizado(s)" quando houver; rodapé: ✎ **editar perfil** (abre o form existente do perfil) e ⌄ **expandir**. Expandido: lista de integrantes (avatar com inicial + nome + login), flag "desatualizado" com botão **Reaplicar**, e × **Retirar**. Perfil arquivado (só com "Mostrar arquivados"): borda tracejada, chip "Arquivado", **não aceita drop** (o servidor também recusa), mas permite retirar integrantes.
- **Drag & drop (HTML5 nativo, DEC-033):** o card que aceita drop destaca-se enquanto se arrasta uma pessoa elegível. A decisão do soltar é uma **função pura** `decidirDrop(pessoa, perfil)`:

  | Situação | Resultado |
  |---|---|
  | Pessoa protegida | toast "conta protegida: não recebe perfis pelo painel" |
  | Perfil arquivado | toast "perfil arquivado não pode ser atribuído" |
  | Já tem o perfil e o vínculo está **atualizado** | toast "Fulana já tem o perfil X" (sem efeito) |
  | Já tem o perfil e o vínculo está **desatualizado** | abre o wizard de **reaplicar** (`atribuir=[p]`, `retirar=[p]`) com prévia |
  | Caso normal | abre o wizard de **atribuir** (`atribuir=[p]`) com prévia |

  Pessoa **só** com os grupos nativos do perfil (sem vínculo) cai no caso normal: a prévia mostra o que muda.
- **Equivalente sem arrastar (DEC-030):** cada linha do rail tem o botão "Atribuir perfil…" (dropdown dos perfis ativos) que cai na **mesma** `decidirDrop`/mesmo wizard. Nada do que o arrastar faz fica só no mouse.
- **Depois do wizard:** o quadro recarrega quando o diálogo fecha (aplicado ou não); a seleção e os filtros permanecem. A assinatura de prévia é revalidada pelo servidor em `action_aplicar` (comportamento existente): prévia velha é recusada.
- **Estado negado:** se `quadro()` levantar `AccessError`, a página mostra um aviso genérico de acesso restrito, **sem dados** e sem nome de pessoa/perfil (fail-closed). O menu já nem aparece para quem não é a conta técnica.
- **Estreito (DEC-030):** acima de ~1100 px, 3 colunas (rail ≈ 300 px, grid elástico, painel ≈ 400 px); abaixo, empilham (rail → cards → painel). Drag só com ponteiro fino; os botões continuam.
- **Cor como semântica** (herda a da fase 1): verde-azulado = perfil da ferramenta, laranja = grupo nativo, âmbar = alerta/sem perfil/desatualizado, cinza = ausente. **Nenhum significado só por cor:** todo chip/badge tem texto e ícone.

### O que NÃO muda

- Guarda única `_exigir_administracao_acessos` + mixin. Nenhum ACL/`ir.rule`/grupo/CSV de segurança novo. Nenhuma escrita direta do quadro: **o único RPC com efeito é a criação do wizard transitório** (`abrir_para_quadro`); quem grava acesso é `action_aplicar`, como hoje.
- PDV sem asset novo; sem payload de webhook; sem efeito em fiscal. Sem vestígio da Área CEO.
- Fase 1 em review: **nenhum arquivo dela é editado** (views de consulta, widget, serviço, SCSS da matriz, testes). Único arquivo compartilhado: `__manifest__.py` (acréscimos em listas disjuntas).

## Testing Decisions

**Seam (confirmado pelo Marcelo em 09/12):** principal = o próprio serviço — `acessos.servico.quadro()` e `acessos.atribuir.perfil.abrir_para_quadro()` — exercitado no ORM real com usuários, perfis e vínculos criados na transação. O front é provado por **Node de contrato** (funções puras exportadas do JS) + **prova ao vivo no browser** do drag e do painel. **Sem HOOT/jsdom novo** (o módulo não tem essa infra). Testam-se só comportamentos externos.

- **Python — `tests/test_acessos_quadro.py` (`TestAcessosQuadro`)**, usando `tests/acessos_helper.py`:
  - payload: pessoas internas ativas; `sem_perfil`; `n_perfis_ativos` só de perfis ativos; `protegida` para conta técnica/`base.group_system`/root; `resumo` coerente;
  - perfis: `n_integrantes`; `desatualizado` ao mudar a definição do perfil e ao remover grupo da pessoa (reaproveita a mecânica de `acessos.vinculo`); arquivado só aparece com vínculo e `ativo=False`; `areas` batem com `_concessoes_de_grupos` (consistência quadro × perfil);
  - guarda: `quadro()` e `abrir_para_quadro()` recusam usuário comum, gestor, `group_system` sem login técnico e usuário externo (chamada direta);
  - `abrir_para_quadro`: devolve `act_window` `target new` com `res_id`; wizard vem com `usuario_id`, `atribuir_perfil_ids`/`retirar_perfil_ids` e `assinatura` preenchida; **os grupos da pessoa e a tabela de histórico não mudam** (a prévia não grava); pessoa protegida → `UserError`; perfil arquivado na atribuição → `UserError`; reaplicar (`atribuir=retirar=[p]`) e retirar vêm pré-preenchidos; em seguida `action_aplicar` do wizard devolvido aplica de fato e revalida a assinatura (prévia obsoleta é recusada).
- **Node — `tests/test_acessos_quadro_ui.js`** (padrão de `test_acessos_matriz_ui.js`): XML bem-formado e **sem `&` cru** (a regressão real da fase 1); `t-esc` e **nunca `t-raw`**; action registrada em `registry.category("actions")` com a tag da view; assets só em `web.assets_backend`, **nada** em `point_of_sale._assets_pos`, `acessos_matriz.js` antes de `acessos_quadro.js`; o quadro **importa** `AcessosMatrizField` (reuso) e não redeclara `OPERACOES_CRUD`; **lista fechada de métodos RPC** que o JS chama (`quadro`, `matriz_usuario`, `abrir_para_quadro`) — nenhum `aplicar`, `reaplicar`, `write`, `create`, `unlink`: é o guard estrutural de "o drag nunca aplica direto"; helpers puros (`filtrarPessoas` sem acento/caixa + toggle, `decidirDrop` em todas as linhas da tabela, rótulo/classe do badge, textos dos contadores com singular/plural); toda função chamada no template existe como método do componente; classes estilizadas existem no SCSS.
- **Prova ao vivo (agent-browser, `http://localhost:8069`, `--dev=assets`)** — procedimento no checkpoint: página abre; clicar pessoa mostra a **matriz real**; arrastar pessoa → card abre o wizard **com prévia**; fechar sem aplicar não grava nada; × do integrante abre a retirada com prévia; reaplicar do desatualizado; busca/toggle; layout estreito; usuário não técnico sem menu e sem dados.
- **Prior art:** `tests/test_acessos_pessoa.py` (usuários `gestor`/`simples` no `setUpClass`), `test_acessos_previa.py`, `test_acessos_retirada.py`, `test_acessos_reaplicacao.py`, `test_acessos_matriz_ui.js`.
- `tests/` é gitignored: `git add -f`. Rodar em **banco de teste/clone**, nunca em produção. O banco `grupo20mais` serve para SELECTs de fatos e para a prova ao vivo.

**Procedimento manual (clone):** (1) Acessos → Quadro abre em 3 colunas, 5 pessoas, 5 cards; (2) toggle "Sem perfil aplicado" mostra as pessoas sem vínculo (contas protegidas ficam de fora, com cadeado); (3) clicar numa pessoa abre a matriz com chips teal/laranja e escopo; (4) arrastar uma pessoa sem perfil até "Operação de caixa" abre o wizard com prévia; **Aplicar** → integrante aparece no card ao fechar, badge vira verde 1; (5) soltar de novo o mesmo perfil → toast "já tem"; (6) × no integrante → wizard de retirada com prévia e "o que permanece"; (7) alterar a definição de um perfil → card marca "N desatualizado", **Reaplicar** abre a prévia; (8) arrastar a conta técnica → toast de proteção; (9) como administrador **sem** login técnico: sem menu e, por RPC direta, recusa; (10) PDV carrega sem diferença (bundle intocado).

## Acceptance Criteria

- [ ] Acessos → Quadro abre a página-quadro em 3 colunas (rail, cards, painel) para a conta técnica.
- [ ] Rail: busca sem acento/caixa, toggle "Sem perfil aplicado", badge verde com nº de perfis ativos, âmbar "!" sem perfil, cadeado nas contas protegidas.
- [ ] Cards: um por perfil ativo, com integrantes, áreas cobertas e modelos; expandir lista integrantes com flag "desatualizado"; arquivados só sob toggle, tracejados e sem aceitar drop.
- [ ] Painel direito mostra a matriz da pessoa renderizada pelo **widget `acessos_matriz` existente** (sem cópia do template/helpers).
- [ ] Arrastar pessoa → card abre o wizard de prévia **já com prévia calculada**; nada é gravado até o clique em **Aplicar**; prévia obsoleta continua recusada pelo servidor.
- [ ] Soltar em perfil que a pessoa já tem: toast sem efeito; se desatualizado, abre a reaplicação com prévia.
- [ ] Soltar em/arrastar conta protegida ou perfil arquivado: toast explicativo, nenhum wizard.
- [ ] Existe equivalente por botão para toda ação do drag (atribuir) e para retirar/reaplicar.
- [ ] × do integrante abre a retirada com prévia; só perfis com vínculo da ferramenta são retiráveis pelo quadro.
- [ ] O quadro recarrega ao fechar o wizard, mantendo seleção e filtros.
- [ ] Não autorizado é recusado em `quadro()` e `abrir_para_quadro()` (chamada direta); a página mostra estado negado sem dados; menu continua oculto.
- [ ] Nenhum publicar/despublicar, versão ou histórico de política; nenhum ACL/`ir.rule`/grupo novo; bundle do PDV sem asset novo.
- [ ] Nenhum arquivo da fase 1 editado além do manifesto; `.agents/tests/test_manifest_order.py` verde; suíte do módulo verde.

## Out of Scope

- Publicar/despublicar, versionamento de policy, "Last Published", Audit de política, estado "Preparing" por perfil.
- Atribuição direta por grupo de negócio ("through business groups"), edição de grupos do perfil dentro do quadro, criação de perfil pelo quadro (usa o form existente).
- **Desfazer pela notificação (v3)**: o desfazer é uma nova retirada/atribuição com prévia; o Histórico já registra.
- Wizard "Add access" por modelo/ação/escopo (ACL materializada) e editor de domínios — DEC-002.
- Organograma e linhas de conexão; "Detailed analysis of one data type"; exportação.
- Revogação imediata em sessões abertas (mantém o aviso do wizard existente).
- Qualquer mudança em empresas permitidas, na guarda, no histórico ou nos arquivos da fase 1.

## Further Notes

- **Duplicação visual possível:** o ticket 04 da fase 1 (ainda pendente) coloca pessoa/empresas/grupos em chips **no cabeçalho do widget**. Se isso chegar antes do quadro, o painel direito mostra o cabeçalho do widget abaixo do cabeçalho próprio do quadro (avatar, nome, login). Aceito: o widget continua a única fonte do conteúdo; o quadro não esconde nada dele.
- **Acoplamento do reuso (DEC-021):** o quadro depende do contrato "o widget só lê `record.data[name]`". Se um ticket da fase 1 passar a ler outro campo do record, o teste Node do quadro e a prova ao vivo falham — o sinal certo para extrair um componente apresentacional (prefactor) numa fase posterior, e **não agora**, para não editar arquivos em review.
- **Desempenho:** `quadro()` chama `_concessoes_de_grupos` por perfil (16 modelos × ~5 perfis) e `_validar_usuario_alvo` por pessoa; irrelevante com 5 pessoas e 5 perfis. Se crescer, memoizar o mapa de implicados por chamada.
- **Honestidade dos contadores:** "integrantes" são **vínculos aplicados pela ferramenta**; pessoas que têm os mesmos grupos por outra via não entram. Tooltips dizem isso. O quadro nunca afirma "sem acesso", só "sem perfil aplicado".
- **Merge com a fase 1:** o `__manifest__.py` é o único ponto de contato. As listas de assets são disjuntas; resolver mantendo as linhas da matriz antes das do quadro.
- O vault é atualizado pelo Hermes no fechamento; o agente de coding não escreve nele.

## ADRs

### DEC-020: Quadro é uma client action nova, em arquivos novos
**Context:** a fase 1 está em review e seus tickets 04–07 ainda mexem nas views de consulta, no widget e no serviço; o quadro é uma superfície diferente (página cheia, 3 colunas).
**Decision:** `ir.actions.client` + menu "Quadro" + componente Owl próprio, em arquivos novos; nada da fase 1 é editado além do manifesto.
**Consequences:** sem conflito de merge; navegação e guarda herdam o menu Acessos; a página precisa de estado negado próprio.

### DEC-021: O painel direito reusa o widget `acessos_matriz` por record sintético
**Context:** "REUSAR, não reescrever". O widget lê só `props.record.data[props.name]`; extrair um componente apresentacional exigiria editar `acessos_matriz.js/.xml` em review.
**Decision:** o quadro monta `AcessosMatrizField` com `record = { data: { matriz: <payload de matriz_usuario> } }` e `name = "matriz"`, `readonly`. O payload vem de `acessos.servico.matriz_usuario` (fonte única).
**Consequences:** zero duplicação e zero edição na fase 1; o contrato fica frágil se o widget passar a ler outro campo → guard em teste Node e prova ao vivo; extração do componente fica para uma fase posterior (Chesterton Fence).

### DEC-022: `quadro()` devolve dados puros; "protegida" reusa `_validar_usuario_alvo`
**Context:** DEC-013 (dados puros, `t-esc`) e a regra de contas protegidas já existe em `_validar_usuario_alvo`.
**Decision:** `acessos.servico.quadro()` em arquivo novo (`_inherit`), sem HTML; `protegida` = "`_validar_usuario_alvo` levanta `UserError`". Contadores de áreas vêm de `_concessoes_de_grupos`.
**Consequences:** a política de proteção continua em um lugar só; nenhum segundo critério para divergir; custo de uma exceção capturada por pessoa (irrelevante na escala).

### DEC-023: O arrastar nunca aplica; só abre o wizard de prévia
**Context:** o "Add access" do LR grava; aqui toda mudança passa por prévia revalidada (DEC-006 da mãe).
**Decision:** drop/botão → `abrir_para_quadro` cria o wizard preenchido e **já com prévia**, e o front abre o diálogo; só **Aplicar** grava (`action_aplicar`, assinatura revalidada, histórico na mesma transação). O JS só pode chamar `quadro`, `matriz_usuario` e `abrir_para_quadro` (guard em teste).
**Consequences:** mesma segurança e auditoria da lista Pessoas; o gesto rápido não reduz a confirmação; um clique a menos que o fluxo antigo.

### DEC-024: Retirar pelo quadro só alcança perfis aplicados pela ferramenta
**Context:** decisão 3 da mãe: só grupos controlados são retirados; origem desconhecida nunca.
**Decision:** × do integrante (vínculo) abre o wizard com `retirar_perfil_ids=[perfil]`; não há retirada de grupo nativo avulso no quadro.
**Consequences:** a prévia continua mostrando "o que permanece por outras fontes"; coerente com a política da matriz (herdado ≠ perfil).

### DEC-025: Soltar em perfil que a pessoa já tem
**Context:** evitar diálogo inútil, mas aproveitar o caso do vínculo desatualizado.
**Decision:** vínculo atualizado → toast "já tem" sem efeito; desatualizado → wizard de **reaplicar** com prévia; sem vínculo (mesmo com os grupos nativos) → fluxo normal de atribuir.
**Consequences:** `decidirDrop` é função pura testável; reaplicação continua explícita, pessoa a pessoa (sem propagação silenciosa, decisão da mãe).

### DEC-026: "Sem perfil aplicado" não é "sem acesso"
**Context:** o LR chama de "without policy access" porque a política é a única fonte; aqui a pessoa pode ter grupos nativos sem vínculo (hoje 4 de 5 pessoas).
**Decision:** rótulos "Sem perfil aplicado" e "Integrantes aplicados pela ferramenta", com tooltip explicando; badge âmbar é alerta de configuração, não de acesso.
**Consequences:** nenhuma afirmação falsa de ausência de acesso; a matriz do painel mostra o acesso real.

### DEC-027: "Desatualizado" aparece no card, no integrante e no rail
**Context:** `acessos.vinculo.desatualizado` já existe e nada se propaga sozinho.
**Decision:** chip âmbar "N desatualizado(s)" no card; flag + **Reaplicar** no integrante; marca ⚠ pequena na pessoa do rail; chip de resumo no cabeçalho.
**Consequences:** o quadro torna visível o que a mãe só mostrava em lista; reaplicar reusa `acessos.atribuir.perfil` (prévia).

### DEC-028: Sem publicar, versão ou estado de política; arquivado é o único "tracejado"
**Context:** o LR tem Preparing → Active, versão e audit de política por causa do modelo de ACL por política (DEC-002 proíbe).
**Decision:** o card não tem máquina de estados nem versão; o perfil arquivado (com vínculos) aparece tracejado sob toggle e não recebe drop. O Histórico existente continua o único registro.
**Consequences:** UI mais simples; "arquivar" segue sem revogar acesso (aviso do form do perfil).

### DEC-029: Desfazer pela notificação fica para a v3
**Context:** o LR oferece undo pela notificação; aqui toda mudança já tem prévia e Histórico.
**Decision:** fora desta fase; desfazer = nova retirada/atribuição com prévia.
**Consequences:** nenhum caminho de aplicação sem prévia é criado "por conveniência".

### DEC-030: Responsivo mínimo e toda ação de drag tem botão equivalente
**Context:** quadro é de administrador, mas arrastar não é acessível nem usável em toque.
**Decision:** < ~1100 px as colunas empilham; drag só com ponteiro fino; "Atribuir perfil…" por pessoa (e ✎/×/Reaplicar nos cards) cobre tudo sem mouse de precisão; mesma `decidirDrop`.
**Consequences:** um caminho de código, duas formas de entrada; o teste Node cobre a decisão uma vez.

### DEC-031: Contas protegidas aparecem com cadeado
**Context:** o serviço recusa atribuir perfil a root/público/`group_system`/login técnico, mas a consulta continua útil.
**Decision:** listadas no rail com cadeado, sem alerta, sem aceitar drop; clicar abre a matriz.
**Consequences:** o administrador vê todas as pessoas; a recusa é explicada no toast e no servidor.

### DEC-032: Fail-closed, backend only, guarda intocada
**Context:** DEC-019 da fase 1 e DEC-002 da mãe.
**Decision:** `quadro()`/`abrir_para_quadro()` com `_exigir_administracao_acessos`; assets só em `web.assets_backend`; sem ACL/regra/grupo novo; estado negado sem dados.
**Consequences:** o checkpoint verifica por teste e grep que o PDV e a segurança não mudaram.

### DEC-033: Arrastar com HTML5 nativo
**Context:** a origem (rail) e o alvo (cards) são contêineres diferentes; os hooks de arrastar do core são orientados a reordenar dentro de um contêiner (API a verificar na fonte).
**Decision:** `dragstart`/`dragover`/`drop` nativos do browser; a pessoa arrastada vive no estado do componente (não se lê `dataTransfer` no `dragover`); desligado em ponteiro grosso.
**Consequences:** sem dependência de API interna do Odoo; cobertura de teste do gesto é a prova ao vivo, e a lógica fica em `decidirDrop`.

---

## Rodada de UI de 09/12 — LAYOUT PESSOA-CENTRADO (feedback do Marcelo no checkpoint; VERDICT: REQUEST CHANGES)

O Marcelo testou o quadro ao vivo e a leitura ficou ruim: "os cartões de perfis ficam com o maior espaço, e a resposta que você foi buscar fica apertada na lateral". Direção vinculante:

1. **A pessoa é o centro:** escolher a pessoa numa lista à esquerda; TODO o restante da tela mostra os acessos atuais DELA, com espaço para leitura.
2. Perfis aplicados da pessoa em destaque + **explicação direta** quando houver acessos de outras fontes: "Esta pessoa já possui permissões configuradas no Odoo, além dos perfis deste painel."
3. **Ação principal: "Alterar perfis"** (abre o wizard de prévia existente — o gesto continua nunca aplicando).
4. **Prévia** do que será acrescentado/retirado antes de confirmar (já existe — manter).
5. **"Detalhes técnicos"** recolhido: códigos, grupos, heranças e regras ficam dentro dele (a matriz técnica da fase 1 vira o bloco de detalhe, não a superfície primária).
6. **Aba própria para os cartões de perfis**: descrição compreensível de cada perfil e "Ver pessoas com este perfil" no lugar de "Expandir". **As descrições precisam refletir o que o perfil realmente concede** (concessões previstas já computadas pelo serviço).

### DEC-034: Layout pessoa-centrado
**Context:** checkpoint do 07 reprovado pelo Marcelo — cards dominavam o centro; a matriz da pessoa ficava apertada na lateral; em viewport estreito o rail empilha e empurra tudo pra baixo (medido: `.o_acessos_colunas` com 1189px de altura em 727px de largura).
**Decision:** rail de pessoas à esquerda (seleção) + centro = acessos da pessoa selecionada (perfis aplicados, aviso de outras fontes, ação "Alterar perfis", matriz técnica dentro de "Detalhes técnicos") + cartões numa aba separada com "Ver pessoas com este perfil"; drag&drop continua valendo na aba de perfis.
**Consequences:** o painel direito desaparece como coluna fixa; o widget `acessos_matriz` continua o motor de leitura (DEC-021/DEC-026); a atribuição segue pelo wizard assinado (DEC-023).

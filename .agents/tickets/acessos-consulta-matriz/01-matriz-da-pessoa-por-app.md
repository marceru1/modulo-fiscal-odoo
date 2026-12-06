---
id: 01
title: Matriz da pessoa por app com chips CRUD
status: ready-for-agent
blocked_by: []
spec: .agents/specs/acessos-consulta-matriz.md
size: M
---

# 01 — Matriz da pessoa por app com chips CRUD

**What to build:** o tracer bullet de ponta a ponta. Em Acessos → Pessoas → 🔍, o wizard da pessoa passa a mostrar, **no lugar do bloco de texto de concessões**, uma matriz agrupada por área (PDV, Estoque, Vendas, Fiscal, Contatos, Produto) com uma linha por modelo e os chips **Consultar · Criar · Editar · Excluir** (apagado/cinza quando o direito não existe). Ainda sem escopo e sem chips de origem (tickets 02 e 03).

**Blocked by:** None — can start immediately

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Backend: novo método público `acessos.servico.matriz_usuario(usuario_id)` (guarda `_exigir_administracao_acessos`) **montado sobre** `consulta_usuario` / `_concessoes_modelo` / `_fontes_do_usuario` — não reescrever a leitura. Payload: pessoa, `apps` na ordem de `AREAS` com rótulo, linhas `{modelo, descricao, direitos: {read, create, write, unlink}}`. Só entram modelos com ≥1 direito; modelo não instalado não aparece. Shape final fica neste ticket (spec, "Contrato da matriz").
- `acessos.consulta.pessoa`: novo campo `fields.Json` computado, não armazenado (ex.: `matriz`), **ao lado** dos campos Text atuais (expand; a remoção é o ticket 06).
- Frontend: widget de campo `acessos_matriz` (`supportedTypes: ["json"]`), arquivos próprios `static/src/js/acessos_matriz.js`, `xml/acessos_matriz.xml`, `css/acessos_matriz.scss`; registrar **só** em `web.assets_backend` no manifest (respeitar `.agents/tests/test_manifest_order.py`). Render com `t-esc`. Helpers puros exportados (ordem CRUD, chip ligado/apagado).
- View `acessos_consulta_pessoa_views.xml`: trocar o grupo "Concessões por modelo" pelo widget; manter o aviso "Limite desta consulta". Ação `res.users.action_acessos_consulta_pessoa` ganha `context.dialog_size = 'extra-large'`.
- Interações: recolher/expandir a área. Nada de botão de escrita.
- Conferir na fonte do Odoo 18 a API de widget de campo + `fields.Json` (`source-driven-development`); marcar o não verificado no relatório.
- Reuso de teste: estender `TestAcessosPessoa` (`tests/test_acessos_pessoa.py`) com usuários `gestor` (POS manager) e `simples` (só `base.group_user`) já existentes no `setUpClass`; Node: criar `tests/test_acessos_matriz_ui.js` no padrão de `test_consulta_vendas_caixa_dia_ui.js`.

- [ ] Wizard da pessoa mostra a matriz por área e **não** mostra o bloco de texto de concessões.
- [ ] Linha por modelo com 4 chips CRUD na ordem Consultar/Criar/Editar/Excluir; ausente = apagado.
- [ ] `matriz_usuario` recusa não autorizado (chamada direta) e usuário externo; testes Python verdes (`TestAcessosPessoa`).
- [ ] Teste Node de contrato: `t-esc` (sem `t-raw`), widget registrado, assets só em `web.assets_backend` e **nada** em `point_of_sale._assets_pos`.
- [ ] Nenhum ACL/`ir.rule`/grupo novo; suíte focada de acessos continua verde.
</Content>

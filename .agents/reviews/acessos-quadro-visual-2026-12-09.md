# Code Review: Acessos — quadro visual de perfis (fase 2)

## Review Summary

**Verdict:** APPROVE (condicional ao fechamento do ticket 07 / checkpoint)

**Overview:** A fase 2 entrega a superfície única (rail, cards, painel) reutilizando a matriz e o wizard da fase 1 sem reescrever lógica de segurança. O código está limpo, os contratos estão cobertos por testes Python + Node, e a guarda fail-closed se mantém. O único gating real é o **ticket 07 (checkpoint integrado)**, que ainda está em `ready-for-agent`: falta a prova ao vivo, o relatório do coder e o registro dos greps de fronteira.

**Fixed point:** `1da415a` (spec) · Diff alvo: `6a51f8c` · Log de commits:

```
6a51f8c feat(backend): quadro visual de acessos (rail, cards, painel e prévia)
30875b1 docs(nfe): observação sobre recaptura de forma de pagamento no Atualizar cadastro  ← fora de escopo, ignorado
```

**Arquivos da feature:**

- `meu_modulo_fiscal/models/acessos_quadro.py` — serviço `quadro()` + entrada do wizard `abrir_para_quadro()`
- `meu_modulo_fiscal/static/src/js/acessos_quadro.js` — client action Owl 2
- `meu_modulo_fiscal/static/src/xml/acessos_quadro.xml` — templates
- `meu_modulo_fiscal/static/src/css/acessos_quadro.scss` — estilos escopados
- `meu_modulo_fiscal/views/acessos_quadro_views.xml` — action + menu
- `meu_modulo_fiscal/tests/test_acessos_quadro.py` — `TestAcessosQuadro`
- `meu_modulo_fiscal/tests/test_acessos_quadro_ui.js` — contrato Node
- `meu_modulo_fiscal/__manifest__.py`, `models/__init__.py`, `tests/__init__.py` — registro

Nenhum arquivo da fase 1 foi editado além do manifesto (adição de linhas disjuntas).

---

## Critical Issues

Nenhum.

---

## Important Issues

1. **Ticket 07 ainda não foi executado** (condição de aprovação)
   - `.agents/tickets/acessos-quadro-visual/07-checkpoint-integrado-no-clone.md` está em `ready-for-agent`.
   - Falta: prova ao vivo no browser (10 passos da spec), relatório do coder em `.agents/code-reports/acessos-quadro-visual.md`, e registro dos greps de fronteira.
   - **Ação:** o coder deve rodar o checkpoint e preencher o relatório antes do merge; este review se torna incondicional apenas após esse registro.

2. **`.agents/tests/test_manifest_order.py` não existe**
   - O ticket 07 cita esse teste, mas ele não está no repo. O teste Node `test_acessos_quadro_ui.js` já valida a ordem JS < XML e a ausência do bundle POS, mas não cobre toda a lista de assets do módulo.
   - **Ação:** criar o teste de ordem do manifesto no checkpoint (ou remover a referência do ticket e registrar por que não é necessário).

3. **Dependências de API do Odoo 18 não verificadas na fonte**
   - `DropdownItem onSelected="..."` e `action.doAction(acao, { onClose })` foram marcadas pelo planner como itens a conferir na documentação/fonte do Odoo 18. A lógica está coerente, mas só a prova ao vivo confirmará que o evento dispara após o fechamento do wizard por `display_notification` + `act_window_close`.
   - **Ação:** o coder deve registrar no relatório se a verificação na fonte foi feita e qual foi o resultado.

4. **Risco de acoplamento ao widget da matriz (DEC-021)**
   - O painel reusa `AcessosMatrizField` com um `record` sintético. Se a fase 1 passar a ler outro campo do `record`, o quadro quebra silenciosamente. O teste Node já guarda isso (assertiva de import + prop `matriz`), mas é um risco arquitetural documentado.
   - **Ação:** manter o guard no relatório do coder; não justifica mudança agora (Chesterton Fence da spec).

---

## Suggestions

1. `meu_modulo_fiscal/models/acessos_quadro.py:47-57` `_pessoa_protegida` captura `UserError` de forma ampla. Considerar comentar que `share`/inexistente não ocorre porque o domínio de `quadro()` já filtra usuários internos ativos — ajuda quem ler no futuro.
2. `meu_modulo_fiscal/static/src/js/acessos_quadro.js:275` `this.arrastoHabilitado` é avaliado uma vez no `setup`. Se o usuário alternar entre mouse e touch (raro em desktop), o arrasto não se adapta. Aceitável, mas poderia ser um getter se necessário.
3. `meu_modulo_fiscal/static/src/js/acessos_quadro.js:559` `mostrarToast` aceita `type` vazio e cai em `"warning"`. Documentar ou tipar o parâmetro.
4. `meu_modulo_fiscal/static/src/xml/acessos_quadro.xml:324-327` o atributo `record` do `AcessosMatrizField` usa aspas duplas no XML e aspas simples dentro do objeto. Funciona, mas é um ponto frágil de escaping; o teste Node já o guarda.

---

## What's Done Well

- **Reuso honesto:** `AcessosMatrizField` é importado, nenhum `OPERACOES_CRUD` redeclarado, e o wizard existente é chamado sem cópia.
- **Fail-closed:** `quadro()` e `abrir_para_quadro()` passam por `_exigir_administracao_acessos`; a página renderiza estado negado sem dados.
- **Drag nunca aplica:** a whitelist de RPC contém apenas `quadro`, `matriz_usuario` e `abrir_para_quadro`; `decidirDrop` é pura e testada.
- **Contrato coberto por testes:** `TestAcessosQuadro` tem 20 testes verificando payload, guarda, prévia, reaplicação, retirada e assinatura obsoleta.
- **Contrato de front:** `test_acessos_quadro_ui.js` valida XML bem-formado, sem `&` cru, sem `t-raw`, assets só no backend, import da matriz, whitelist de RPC, helpers puros e handlers de drag.
- **Estilo acessível:** badges e chips sempre carregam texto + ícone; cores não são o único canal de informação (DEC-026/030).
- **Nenhum asset vazou para o PDV:** grepeado zero menção de `acessos_quadro` em `point_of_sale._assets_pos`.

---

## Verification Story

- **Testes Python do quadro (`TestAcessosQuadro`):** 20/20 passaram.
  - Comando: `python3 odoo-bin --config=odoo.conf --database=acessos_integracao_test -u meu_modulo_fiscal --test-enable --test-tags /meu_modulo_fiscal:TestAcessosQuadro --stop-after-init --http-port=8073`
  - Resultado: `0 failed, 0 error(s) of 20 tests`
- **Teste Node do quadro:** 14/14 assertions passaram.
  - Comando: `node meu_modulo_fiscal/tests/test_acessos_quadro_ui.js`
- **Teste Node da matriz (fase 1, reuso):** 9/9 passaram.
  - Comando: `node meu_modulo_fiscal/tests/test_acessos_matriz_ui.js`
- **Suite completa do módulo:** 430 testes executados no banco `acessos_integracao_test`; **4 falhas e 0 erros**, todas em testes de NF-e (endereço da empresa de demo `250 Executive Park Blvd, Suite` vs `Av. 7 de Setembro` e constraints de unicidade de `nfe_config`/`nfe_documento`). Nenhuma falha ou erro veio da feature `acessos-quadro-visual`.
  - Comando: `python3 odoo-bin --config=odoo.conf --database=acessos_integracao_test -u meu_modulo_fiscal --test-enable --test-tags /meu_modulo_fiscal --stop-after-init --http-port=8070`
- **Grepos de fronteira:**
  - `acessos_quadro` não aparece em `point_of_sale._assets_pos`.
  - `t-raw`/`eval`/`new Function` ausentes nos arquivos do quadro.
  - `position="replace"` ausente nos arquivos do quadro.
  - Diff do commit da feature (`1da415a...6a51f8c`) toca apenas arquivos novos do quadro + `__manifest__.py` + `__init__.py` (nenhum arquivo da fase 1).
- **Prova ao vivo:** **não executada** — depende do ticket 07.
- **Relatório do coder:** **ainda não existe** — depende do ticket 07.
- **Build/review:** não há PR/push; conforme processo, merge só após teste manual e pedido do usuário.

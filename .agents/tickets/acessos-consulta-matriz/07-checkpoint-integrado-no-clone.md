---
id: 07
title: Checkpoint integrado no clone (guarda, PDV, roteiro manual)
status: ready-for-agent
blocked_by: [06]
spec: .agents/specs/acessos-consulta-matriz.md
size: XS
---

# 07 — Checkpoint integrado no clone (guarda, PDV, roteiro manual)

**What to build:** portão final da feature, parte automatizada + roteiro manual do Marcelo no clone. Prova que a matriz é só leitura, que a guarda continua única e que o PDV não mudou.

**Blocked by:** 06 — Aposentar os blobs de texto e formatadores

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Automatizado (coder, banco de teste): suíte completa do módulo; guarda de `acessos.painel.mixin` (todo modelo com campo Json da matriz herda o mixin); `grep` de que `point_of_sale._assets_pos` não ganhou arquivo e de que nenhum `ir.model.access.csv`/`ir.rule`/`res.groups` novo entrou; `.agents/tests/test_manifest_order.py` verde; `grep` de que não há `t-raw` nem `eval` nos arquivos novos; nenhuma menção a CEO nos textos novos.
- Manual (Marcelo, clone): roteiro da spec (seção Testing Decisions): 5 usuários na pessoa; chip verde-azulado × laranja; `br.ncm` com chip de ACL sem grupo; `res.partner` com "Filtro específico" e domínio bruto; modelo com linhas por pessoa; administrador **sem** login técnico recusado (tela e RPC); PDV abre e vende como antes. Registrar o resultado em `.agents/code-reports/acessos-consulta-matriz.md`.
- Sem push/PR: só depois do teste manual e quando o Marcelo pedir.

- [ ] Suíte completa verde em banco de teste/clone.
- [ ] Greps de bundle do PDV, segurança nova, `t-raw` e `eval` limpos.
- [ ] Roteiro manual executado e registrado; não autorizado recusado em tela e RPC.
- [ ] Marcelo confirma legibilidade ("ler em segundos") nas duas telas.
</Content>

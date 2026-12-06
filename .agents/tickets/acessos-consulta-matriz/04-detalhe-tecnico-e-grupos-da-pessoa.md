---
id: 04
title: Detalhe técnico por linha e grupos da pessoa em chips
status: ready-for-agent
blocked_by: [03]
spec: .agents/specs/acessos-consulta-matriz.md
size: S
---

# 04 — Detalhe técnico por linha e grupos da pessoa em chips

**What to build:** (a) clicar numa linha da matriz expande o **detalhe técnico**: regras de registro **globais × de grupo** que se aplicam, com nome, operações, grupos e o `domain_force` **bruto**; (b) o cabeçalho do wizard mostra a pessoa, as empresas permitidas e os **grupos efetivos como chips** (perfil teal / nativo laranja, "herdado de …"), no lugar dos textos `empresas_texto` e `grupos_texto`.

**Blocked by:** 03 — Escopo do registro por classe com caveat DEC-005

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Preserva DEC-017: a matriz resume, o detalhe prova. Globais e de grupo continuam **visualmente separadas** e distintas das ACLs; regra inativa marcada como inativa.
- Reuso: `_regras_modelo` (já tem tudo) e a lista `grupos` de `consulta_usuario` (já traz `classificacao`, `perfil_nomes`, `via_nomes`). Payload: `linha.regras` e `grupos`/`empresas` no topo.
- Segurança de render: `domain_force` e nomes são texto editável → `t-esc` em `<code>`/`<span>`; nada de `t-raw`/`Markup`.
- Testes: `TestAcessosPessoa` (grupos com classificação e `via`), `TestAcessosConsulta` (regra global vs de grupo no detalhe, inativa marcada, domínio devolvido idêntico ao `ir.rule`); Node: expansão de linha por helper puro e ausência de `t-raw`.

- [ ] Linha expandida lista regras globais e de grupo separadas, com domínio idêntico ao `ir.rule.domain_force`.
- [ ] Regra inativa aparece marcada; regra de grupo que a pessoa não tem não aparece.
- [ ] Cabeçalho mostra empresas e grupos como chips (perfil teal / nativo laranja / "herdado de …").
- [ ] `empresas_texto`/`grupos_texto` deixam de ser exibidos (remoção física é o ticket 06).
- [ ] Nome de grupo/regra com `<script>` ou `&` aparece como texto literal (teste Node/contrato `t-esc`).
</Content>

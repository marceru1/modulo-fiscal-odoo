---
id: 06
title: Retirar e reaplicar perfil pelo card do integrante
status: ready-for-agent
blocked_by: [03, 04]
spec: .agents/specs/acessos-quadro-visual.md
size: S
---

# 06 — Retirar e reaplicar perfil pelo card do integrante

**What to build:** no card expandido, cada integrante ganha **× Retirar** e, quando desatualizado, **Reaplicar**. Ambos abrem o wizard existente (com prévia já calculada): retirar com `retirar_perfil_ids=[perfil]`, reaplicar com `atribuir=retirar=[perfil]`. Só alcança vínculos da ferramenta; nada é retirado direto.

**Blocked by:** 03 — Grid de cards de perfis · 04 — Atribuir perfil pelo quadro via wizard de prévia

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Reuso total de `abrir_para_quadro` (ticket 04) e do executor do front: `atribuir_ids=[]`, `retirar_ids=[perfil_id]` para retirar; `atribuir_ids=retirar_ids=[perfil_id]` para reaplicar (mesmo contrato de `acessos.vinculo.action_reaplicar`). Não criar RPC novo.
- A retirada em perfil **arquivado** continua permitida (cenário já coberto na feature-mãe, ticket 09): o × aparece também nos cards tracejados.
- Política (DEC-024): a prévia do wizard existente mostra o que permanece por outras fontes; **sem** botão de retirar grupo nativo avulso. Texto de tooltip: "retira só o que a ferramenta aplicou; o que vem de outras fontes permanece".
- Helper puro `acaoIntegrante(integrante, tipo)` → `{ atribuir_ids, retirar_ids }` exportado e testado em Node; whitelist de RPC continua valendo.
- Testes Python: `abrir_para_quadro(uid, [], [p])` traz `retirar_perfil_ids=[p]` e prévia sem gravar; reaplicar traz os dois; retirada de perfil arquivado funciona; aplicar o wizard retorna o vínculo removido/atualizado e o Histórico ganha a entrada (comportamento existente). Prova ao vivo: retirar RAFAEL de "Gestão de caixa" → prévia mostra o que permanece → cancelar mantém o vínculo; reaplicar de um desatualizado limpa a flag após aplicar.

- [ ] × do integrante abre a retirada com prévia e "o que permanece"; cancelar não altera nada.
- [ ] Reaplicar aparece só em vínculo desatualizado e abre a reaplicação com prévia.
- [ ] Só vínculos da ferramenta são retiráveis pelo quadro; arquivado permite retirar.
- [ ] Após aplicar, o quadro recarrega: integrante some/atualiza, badges e contadores corretos.
- [ ] Testes Python (retirada/reaplicação via `abrir_para_quadro`) e Node (`acaoIntegrante`, whitelist de RPC) verdes.

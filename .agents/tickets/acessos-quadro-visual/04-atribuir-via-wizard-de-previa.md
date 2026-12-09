---
id: 04
title: Atribuir perfil pelo quadro via wizard de prévia (botão)
status: ready-for-agent
blocked_by: [01]
spec: .agents/specs/acessos-quadro-visual.md
size: M
---

# 04 — Atribuir perfil pelo quadro via wizard de prévia (botão)

**What to build:** o fluxo completo de atribuição **sem arrastar** (que também é o caminho acessível): em cada pessoa do rail, o botão "Atribuir perfil…" abre um dropdown dos perfis ativos; escolher um abre o **wizard de prévia existente já preenchido e com a prévia calculada**; **Aplicar** grava (assinatura revalidada); ao fechar o diálogo o quadro recarrega mantendo seleção e filtros. A decisão do caso (já tem / desatualizado / protegida / arquivado / normal) já vive numa função pura que o ticket 05 reaproveita no drag.

**Blocked by:** 01 — Quadro navegável com rail de pessoas

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Backend (mesmo arquivo novo `models/acessos_quadro.py`): `acessos.atribuir.perfil.abrir_para_quadro(usuario_id, atribuir_ids, retirar_ids)` (`@api.model`, `_inherit` do wizard): cria o wizard preenchido, chama `action_previsualizar()` e devolve a `act_window` `target new` com `res_id`. **Nunca chama `aplicar`.** Pessoa protegida/inexistente e perfil arquivado/inexistente → `UserError` (via `previsualizar`/`_validar_usuario_alvo`/`_montar_plano`, sem regra nova). Guarda pelo mixin do wizard + `_exigir_administracao_acessos`.
- Frontend: `decidirDrop(pessoa, perfil)` **pura e exportada** (tabela da spec): protegida → toast; arquivado → toast; já tem e atualizado → toast "já tem"; já tem e desatualizado → `{ atribuir:[p], retirar:[p] }`; normal → `{ atribuir:[p], retirar:[] }`. O componente executa o resultado: toast via `notification` service ou `orm.call("acessos.atribuir.perfil", "abrir_para_quadro", [...])` + `action.doAction(acao, { onClose: () => this.recarregar() })`.
- **Guard estrutural:** o JS só pode chamar `quadro`, `matriz_usuario`, `abrir_para_quadro` (teste Node falha se aparecer `aplicar`, `reaplicar`, `write`, `create`, `unlink`).
- Conferir na fonte (marcar não verificado): `Dropdown`/`DropdownItem`, `onClose` disparar após o wizard fechar por `display_notification` + `act_window_close`. Se não disparar, recarregar também no retorno de foco e documentar.
- O wizard existente (`acessos_atribuir_views.xml`) **não é editado**: a prévia já vem pronta porque `abrir_para_quadro` a calcula; "Aplicar" já aparece (`invisible="not assinatura"`).
- Testes Python: `abrir_para_quadro` devolve `act_window` com `res_id`; wizard com `usuario_id`, `atribuir_perfil_ids`, `assinatura` preenchida; **grupos da pessoa e histórico inalterados** após abrir; protegida → `UserError`; perfil arquivado → `UserError`; guarda (comum, gestor, `group_system` sem login técnico, externo); em seguida `action_aplicar` do wizard devolvido aplica de verdade e uma prévia obsoleta é recusada. Node: tabela inteira de `decidirDrop`, whitelist de RPC. Prova ao vivo: atribuir "Operação de caixa" a uma pessoa sem perfil → prévia aberta → fechar sem aplicar não grava → aplicar grava e o badge vira verde 1.

- [ ] Botão "Atribuir perfil…" por pessoa lista só perfis ativos e abre o wizard com prévia já calculada.
- [ ] Abrir o wizard não grava nada; só **Aplicar** grava, revalidando a assinatura (prévia obsoleta recusada).
- [ ] Já tem o perfil → toast sem efeito; desatualizado → wizard de reaplicar com prévia; protegida/arquivado → toast explicativo, sem wizard.
- [ ] O quadro recarrega ao fechar o wizard, mantendo seleção e filtros.
- [ ] `abrir_para_quadro` recusa não autorizado; testes Python e Node (incluindo a whitelist de RPC) verdes.
- [ ] Nenhum arquivo da fase 1 nem as views do wizard existente editados.

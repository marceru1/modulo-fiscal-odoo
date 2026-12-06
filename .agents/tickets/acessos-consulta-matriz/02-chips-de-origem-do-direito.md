---
id: 02
title: Chips de origem do direito (perfil, grupo nativo, ACL sem grupo)
status: ready-for-agent
blocked_by: [01]
spec: .agents/specs/acessos-consulta-matriz.md
size: S
---

# 02 — Chips de origem do direito (perfil, grupo nativo, ACL sem grupo)

**What to build:** cada linha da matriz da pessoa passa a mostrar **de onde vem** o direito: chip **perfil da ferramenta (verde-azulado)**, chip **grupo nativo do Odoo (laranja)** e chip **ACL sem grupo (cor distinta, DEC-005)**.

**Blocked by:** 01 — Matriz da pessoa por app com chips CRUD

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Regra (DEC-014): ACL sem grupo → chip próprio (tooltip: vale para todos, inclusive portal/público). Grupo da ACL ∈ `grupos_aplicados_ids` de um `acessos.vinculo` da pessoa → **perfil** (nome do perfil). Qualquer outro grupo → **grupo nativo** (`full_name`; se herdado, "herdado de …"). **Herdar de grupo de perfil NÃO vira perfil** — mesma política da retirada.
- Reuso: o mapa `perfis_por_grupo` e as vias de herança já são calculados em `consulta_usuario`; o ticket só os reexpõe por fonte. Cada chip carrega `operacoes` (tooltip "concede Consultar, Editar"). Dedupe por (tipo, rótulo).
- Todo chip tem **texto + ícone** (cor não carrega sentido sozinha); SCSS próprio com 3 estilos de origem + cinza para direito ausente.
- Testes: `TestAcessosPessoa` com perfil aplicado via helper `_aplicar_direto` (`tests/acessos_helper.py`): usuário com perfil (teal), usuário só com grupo nativo (laranja), usuário `base.group_user` em `br.ncm` (sem_grupo), grupo herdado de grupo de perfil (laranja + "herdado de"). Fato do banco vivo: só `br.ncm` tem ACL sem grupo no catálogo.

- [ ] Perfil aplicado pela ferramenta aparece como chip de perfil (verde-azulado) com o nome do perfil.
- [ ] Grupo nativo sem vínculo aparece como chip laranja; herdado mostra "herdado de …".
- [ ] Grupo herdado de um grupo de perfil permanece laranja (teste dedicado).
- [ ] ACL sem grupo (`br.ncm`) aparece com chip distinto, nunca omitida.
- [ ] Teste Node cobre a classificação de chip (helpers puros) e a presença de ícone + texto.
</Content>

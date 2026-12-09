---
id: 08
title: Edição inline de perfis no painel da pessoa
status: in-progress
blocked_by: [01, 04]
spec: .agents/specs/acessos-quadro-visual.md
size: M
---

# 08 — Edição inline de perfis no painel da pessoa

**What to build:** substituir o botão "Alterar perfis" (que abria wizard vazio) por uma edição inline no próprio painel da pessoa: botão **Editar perfis**, chips de perfis aplicados com **×** para remover, select **Adicionar perfil…** para adicionar, e **Salvar** abre o wizard de prévia com as mudanças já calculadas. Mantém a segurança existente: só o **Aplicar** do wizard grava, com assinatura revalidada.

**Blocked by:** 01 — Quadro navegável com rail de pessoas; 04 — abrir_para_quadro existente

**Status:** in-progress

**Notas de implementação / reuso**
- Frontend (`acessos_quadro.js`): estado `editando`/`adicionar`/`remover`; getters `perfisAplicadosVisiveis` e `perfisDisponiveis`; métodos `iniciarEdicao`, `cancelarEdicao`, `salvarEdicao`, `adicionarPerfil`, `removerPerfil`.
- `salvarEdicao` chama `abrirPrevia(usuarioId, adicionar, remover)`, que usa o mesmo RPC `acessos.atribuir.perfil.abrir_para_quadro`. Nenhum RPC novo.
- Troca de pessoa ou clique em Cancelar limpa o estado de edição.
- Perfil arquivado aplicado continua visível e pode ser removido. Perfil desatualizado mantém o botão **Reaplicar** separado.
- Template (`acessos_quadro.xml`): botões condicionais, chips com botão ×, select de adicionar.
- Estilos (`acessos_quadro.scss`): `.o_acessos_painel_acoes_ediciao`, `.o_acessos_chip_perfil_removivel`, `.o_acessos_chip_remover`, `.o_acessos_adicionar_perfil`.
- Guarda estrutural no teste Node: whitelist de RPC continua a mesma; `t-on-change` só no select de adicionar perfil.

- [x] Botão "Editar perfis" entra no modo de edição no painel da pessoa.
- [x] Chips de perfis aplicados mostram × no modo edição; clique marca para remover.
- [x] Select "Adicionar perfil…" lista só perfis ativos ainda não aplicados/adicionados.
- [x] Botões Salvar (abre prévia) e Cancelar (limpa estado) funcionam.
- [x] Quadro recarrega ao fechar o wizard, mantendo seleção e filtros.
- [x] Testes Node de contrato passam.
- [ ] Teste manual no browser confirma que o toast de erro sumiu.

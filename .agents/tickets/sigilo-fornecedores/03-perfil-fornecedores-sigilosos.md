# 03 — Perfil "Fornecedores sigilosos" para concessão pelo painel

**What to build:** O grupo novo do ticket 01 vira um perfil seed, aplicável
pelo painel de acessos — a única porta de atribuição (DEC-022). Nada é
atribuído automaticamente: a CEO aplica o perfil à própria conta. O perfil
antigo já foi arquivado no ticket 02.

**Blocked by:** 02 — remoção do grupo antigo e arquivamento do perfil antigo.

**Status:** ready-for-agent

## Desenho

- Seed no `data/acessos_perfis_seed.xml` (`noupdate="1"`), novo xmlid
  `perfil_fornecedores_sigilosos`, nome com no máximo 60 caracteres
  ("Fornecedores sigilosos"), descrição dizendo que dá visão e manutenção de
  fornecedores restritos e que o grupo não altera outros grupos.
  `groups_ids = [(6, 0, [ref('grupo_fornecedores_sigilosos')])]` — **exatamente**
  esse grupo, sem herança.
- Nenhum usuário é criado/alterado pelo módulo. A concessão inicial é a CEO
  aplicando o perfil pelo painel (decisão do pre-grill: "Perfil via painel").
- O gap de bootstrap de 10/12 continua: o painel exige `base.group_system` +
  login no parâmetro `meu_modulo_fiscal.acessos_contas_tecnicas`. Se a conta
  da CEO não estiver no parâmetro, ela não chega ao painel — registrar como
  pendência de deploy (o operador ajusta o parâmetro ou usa a ficha nativa de
  usuário, auditado).
- Atualizar `tests/test_acessos_perfis.py`: `SEED` ganha
  `perfil_fornecedores_sigilosos`; a contagem de registros de perfil no
  `ir.model.data` leva em conta o perfil legado arquivado quando ele existir
  (base atualizada) e não existe em install virgem.

## Critérios de aceitação

- [ ] Perfil seed presente, `noupdate=True`, exatamente com o grupo novo.
- [ ] O perfil não é aplicado a ninguém no install/upgrade; segunda
      atualização não re-concede (respeita revogação anterior).
- [ ] Nome <= 60; descrição reflete o que concede.
- [ ] Teste de seed cobre install virgem e base com o perfil legado arquivado.
- [ ] Teste de "não atribui" segue verde.

## Notas

- O perfil não revoga nada; quem tinha a exceção antiga perdeu o grupo no
  ticket 02 (grupo deletado), mas não recebe o novo.
- Não apontar o perfil antigo para o grupo novo: isso re-concederia a antigos
  membros na próxima reaplicação do vínculo.

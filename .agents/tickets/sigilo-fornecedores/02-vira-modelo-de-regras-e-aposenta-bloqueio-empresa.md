# 02 — Vira o modelo: regras por marca + aposenta o bloqueio por Empresa

**What to build:** As regras de registro de `res.partner` deixam de bloquear
todo contato do tipo Empresa e passam a bloquear a **marca explícita** de
fornecedor restrito. O bloqueio antigo e o grupo/exceção antigos saem, na
ordem segura. É o ticket que muda o comportamento (o prefactor 01 já entregou
campo e permissão).

**Blocked by:** 01 — prefactor da marca e do grupo.

**Status:** ready-for-agent

## Desenho

- Regras NON-GLOBAL (nunca global: global é AND e anula a exceção; semântica
  em `odoo/addons/base/models/ir_rule.py:_compute_domain`):
  - `rule_fornecedor_sigilo_padrao`: `groups=[base.group_user]`,
    `domain_force="[('x_restrito_efetivo','=',False)]"`, read/write/create/unlink.
  - `rule_fornecedor_sigilo_excecao`: `groups=[grupo_fornecedores_sigilosos]`,
    `domain_force="[('id','!=',False)]"`, read/write/create/unlink.
  - Quem tem as duas: OR das regras de grupo → vê tudo. Quem não tem o grupo:
    só a padrão. O superusuário segue técnico.
- Remoção do modelo antigo, **rule antes do grupo** (FK `rule_group_rel` é
  `ondelete='restrict'`; grupo sem regra deixaria a regra órfã e órfã vira
  global):
  - `<delete>` de `rule_contatos_bloqueio_padrao`
  - `<delete>` de `rule_contatos_ver_fornecedores`
  - `<delete>` de `grupo_ver_fornecedores`
- O seed `data/acessos_perfis_seed.xml` referencia `grupo_ver_fornecedores` no
  perfil `perfil_fornecedores`. A remoção do grupo e a do record do perfil
  antigo do seed têm de entrar **no mesmo ticket** — em install virgem o seed
  é criado e o `ref` ao grupo removido explodiria. O record antigo sai do seed
  (em upgrade ele fica, porque é noupdate — ver `odoo/models.py:_load_records`,
  `if not (update and d_noupdate)`).
- Migração do perfil antigo: função de dados idempotente chamada no
  `acessos_perfis_seed.xml` (fora de `<data noupdate="1">`) arquiva
  `perfil_fornecedores` (`active=False`) e atualiza a descrição; o perfil
  continua existindo para preservar o histórico dos vínculos
  (`acessos.vinculo.perfil_id` é `ondelete='cascade'` — deletar perderia a
  história). O grupo antigo, ao ser deletado, cai das relações m2m
  (`res_groups_users_rel`, `acessos_perfil_res_groups_rel`,
  `acessos_vinculo_res_groups_rel` são CASCADE) — nenhum membro antigo ganha
  a permissão nova automaticamente.
- O upgrade não atribui o grupo novo a ninguém (respeita revogação anterior).

## Critérios de aceitação

- [ ] Employee (`base.group_user`, sem o grupo novo) vê contatos comuns
      (Indivíduo **e** Empresa não marcados) e não vê marca restrita.
- [ ] Contato restrito invisível na busca, leitura direta, seletores e
      exportação; escrita/criação também recusadas no servidor.
- [ ] Usuário com `grupo_fornecedores_sigilosos` vê restritos e comuns.
- [ ] Admin funcional (`base.group_system`) sem o grupo novo continua
      bloqueado (o grupo novo não é consequência de ser admin).
- [ ] Bloqueio antigo (`is_company`) e grupo antigo não existem mais;
      `rule_group_rel` sem regras órfãs (prova SQL no deploy).
- [ ] Perfil `perfil_fornecedores` arquivado, com descrição atualizada, sem
      grupos (o grupo antigo caiu); vínculos históricos preservados.
- [ ] Instalação virgem e upgrade partem ambos sem `ref` quebrado.
- [ ] `tests/test_acessos_contatos_restritos.py` reescrito no triângulo
      bloqueado/liberado/padrão; `tests/test_acessos_perfis.py` ajustado para
      o seed sem o perfil antigo (e tolerante ao legado arquivado em base
      atualizada).

## Notas

- Evidência da ordem e do mecanismo: `.agents/code-reports/acessos-menus-fornecedores.md`
  e `entities/acessos-menus-depends-2026-12-10.md` (delete de noupdate, ordem
  rule→grupo, `_process_end` não remove noupdate).
- Não alterar regras multiempresa nativas; elas continuam AND-globais.
- Manter o padrão do módulo: grupo referenciado por XML ID.

---
id: 03
title: Escopo do registro por classe com caveat DEC-005
status: ready-for-agent
blocked_by: [01]
spec: .agents/specs/acessos-consulta-matriz.md
size: M
---

# 03 — Escopo do registro por classe com caveat DEC-005

**What to build:** cada linha da matriz mostra, em linguagem clara, **quais registros** o direito alcança — "Todos os registros", "Só os próprios", "Os próprios e os sem responsável", "Só da empresa X" ou "Filtro específico — ver detalhe" — sempre acompanhado de "outros filtros nativos podem se aplicar".

**Blocked by:** 01 — Matriz da pessoa por app com chips CRUD (mexe nos mesmos arquivos do 02; implementar depois dele para evitar conflito)

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Classificador **conservador por AST** (`ast`, nunca `eval`) sobre `domain_force`, por regra: `todos` (vazio ou `[(1,'=',1)]`), `proprios` (folha única `(campo,'=',user.id)`), `proprios_ou_sem_dono` (`['|', (campo,'=',user.id), (campo,'=',False)]`), `empresa` (todas as folhas em `company_id`/caminho terminado em `company_id` com `company_ids`/`company_id`/`False`), `especifico` (todo o resto). Tabela completa: spec, DEC-015.
- Combinação por operação com a semântica do core (`ir_rule.py::_compute_domain`, L140-168): globais AND; regras de grupo **da pessoa** (`groups ∩ usuario.groups_id`, ativas, com o `perm_*` da operação) OR; sem regra de grupo aplicável → só as globais. Qualquer `todos` entre as de grupo vence; `proprios` + `proprios_ou_sem_dono` → o segundo; mistura de classes → `especifico`. Global `empresa` acrescenta "só da empresa X" (nomes de `usuario.company_ids`); global não reconhecida → `especifico`.
- Reuso: `_regras_modelo` já devolve globais/de grupo com `grupo_ids`, `operacoes` e `domain_force`; reaproveitar, não reconsultar `ir.rule`.
- Saída: `escopos: [{operacoes, classe, rotulo}]` agrupando operações com escopo idêntico; `caveat` constante no payload, mostrado discretamente em cada linha.
- Fatos do banco para os casos de teste: `pos.order` = só global por empresa; `sale.order` tem `Personal Orders` (`user_id = user.id or False`) e `All Orders` (`(1,'=',1)`); `res.partner company` mistura `partner_share` → `especifico`.
- Testes: `TestAcessosConsulta` (`tests/test_acessos_consulta.py`) cria regras reais na transação (global por empresa, de grupo "próprios", "todos", mistura, domínio exótico, regra inativa, regra de outro grupo que a pessoa não tem) e confere a classe/rótulo pelo serviço. Node: rótulos puros.

- [ ] `pos.order` mostra "Só da empresa X" com o nome da empresa da pessoa; pessoa com 2 empresas lista as duas.
- [ ] Grupo com regra "próprios" mostra "Só os próprios"; com regra "todos" mostra "Todos os registros" (vence as demais).
- [ ] Domínio fora da tabela (ex.: `res.partner`) vira "Filtro específico — ver detalhe"; nunca é traduzido.
- [ ] Regra inativa e regra de grupo que a pessoa não possui não alteram o escopo.
- [ ] Operações com escopos diferentes aparecem em linhas de escopo separadas; todas trazem o caveat.
- [ ] Nenhuma chamada a `eval`/`safe_eval` no classificador (teste ou grep).

## Checkpoint: After Tasks 01-03
- [ ] Suíte focada de acessos verde; módulo carrega sem erros.
- [ ] Wizard da pessoa legível de ponta a ponta (CRUD + origem + escopo) para os 5 usuários do banco de teste.
- [ ] Revisão visual com o Marcelo antes de seguir para o modelo.
</Content>

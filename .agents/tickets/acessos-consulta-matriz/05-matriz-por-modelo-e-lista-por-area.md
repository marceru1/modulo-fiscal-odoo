---
id: 05
title: Matriz por modelo (linhas por pessoa) e lista por área
status: ready-for-agent
blocked_by: [02, 03, 04]
spec: .agents/specs/acessos-consulta-matriz.md
size: M
---

# 05 — Matriz por modelo (linhas por pessoa) e lista por área

**What to build:** em Acessos → Consulta de acessos, a lista de modelos abre **agrupada por área**; abrir um modelo mostra **uma linha por pessoa** (usuário interno ativo com algum direito) com chips CRUD, escopo e chips de origem — o espelho de "quem vê isto" — mais o bloco **"Regras de registro do modelo"** (todas as regras, globais × de grupo, domínio bruto) no lugar dos campos Text de concessão e regras.

**Blocked by:** 02 — Chips de origem do direito; 03 — Escopo do registro por classe; 04 — Detalhe técnico e grupos da pessoa

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Backend: `acessos.servico.matriz_modelo(modelo_id)` **reusa o construtor de linha** dos tickets 01–04 (uma linha = uma pessoa × um modelo); nada duplicado. Calcular `_mapa_implicados` e `_concessoes_modelo`/`_regras_modelo` **uma vez** por chamada e filtrar por pessoa. Modelo não instalado → estado vazio explícito.
- `acessos.modelo`: novo `fields.Json` computado não armazenado ao lado dos campos Text atuais (expand). Mesmo widget `acessos_matriz`, que passa a renderizar o payload por modelo (modo pessoa × modo modelo discriminado pelo payload).
- Escopo no modo modelo: texto "das empresas permitidas de cada pessoa" onde o modo pessoa nomeia a empresa; cada linha de pessoa já traz seu escopo real.
- View `acessos_consulta_views.xml`: form troca os grupos "Concessões ao modelo" e "Regras de registro" pelo widget; manter o aviso "Limite desta consulta"; ação `action_acessos_consulta` abre com `search_default_group_area` (a search view já tem o filtro `group_area`).
- Fatos do banco para teste: `br.ncm` (ACL sem grupo → todas as pessoas internas aparecem com chip distinto); `sale.order` com 3 regras de grupo; `nfe.documento` com ACL de grupo + regra global por empresa.
- Testes: `TestAcessosConsulta` (matriz por modelo com usuários de perfis diferentes, usuário sem acesso ao modelo fora da lista, ACL sem grupo, guarda para não autorizado e usuário externo); Node: renderização por modo e agrupamento da lista (contrato das views).

- [ ] Lista de modelos abre agrupada por área.
- [ ] Form do modelo mostra uma linha por pessoa com direito, com CRUD, escopo e origem iguais aos da visão por pessoa (teste de consistência pessoa × modelo).
- [ ] Pessoa sem nenhum direito no modelo não aparece; modelo sem ninguém mostra estado vazio.
- [ ] Bloco "Regras de registro do modelo" separa globais e de grupo com domínio bruto.
- [ ] `matriz_modelo` e o campo Json recusam não autorizado (chamada direta).
- [ ] Sem N+1 óbvio: herança e ACLs/regras carregadas uma vez por chamada (verificado na leitura do código/teste de contagem de queries se barato).
</Content>

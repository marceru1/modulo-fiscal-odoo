---
id: 06
title: Aposentar os blobs de texto e formatadores (contract)
status: ready-for-agent
blocked_by: [04, 05]
spec: .agents/specs/acessos-consulta-matriz.md
size: S
---

# 06 — Aposentar os blobs de texto e formatadores (contract)

**What to build:** com as duas telas já na matriz, remover o que ficou morto: campos Text `acessos_texto`, `grupos_texto`, `empresas_texto` (`acessos.consulta.pessoa`) e `concessao_ler/editar/criar/excluir`, `regras_globais`, `regras_grupo` (`acessos.modelo`), mais os formatadores `_formatar_fontes`, `_formatar_regras`, `_formatar_consulta_usuario`, `_formatar_grupos` do serviço. Os testes legados que travavam o texto são **migrados** para a estrutura (não apagados).

**Blocked by:** 04 — Detalhe técnico e grupos da pessoa; 05 — Matriz por modelo e lista por área

**Status:** ready-for-agent

**Notas de implementação / reuso**
- Chesterton Fence / `deprecation-and-migration`: antes de apagar, `grep` de callers (em 05/12 só aparecem em `acessos_modelo.py`, `acessos_consulta_pessoa.py`, `acessos_servico.py`, as duas views e `tests/test_acessos_consulta.py`). **Ficam** os métodos públicos `concessoes_do_modelo`, `regras_do_modelo`, `consulta_usuario` e `_formatar_concessoes_de_grupos`/`_formatar_previa` (usados pelo fluxo de perfis/prévia — conferir antes de mexer).
- Testes que cobriam texto (ex.: `test_formatacao_texto_traz_todas_as_fontes`) viram asserções sobre `concessoes_do_modelo`/matriz: a cobertura de "todas as fontes aparecem" não pode diminuir.
- Upgrade 18 limpa campos sem declaração; rodar `-u` em banco de **teste** e conferir que não sobram views órfãs nem colunas inesperadas (sem tocar nos vínculos/perfis/histórico).

- [ ] Nenhum campo Text ou formatador listado acima resta no código, nas views ou nos testes.
- [ ] Cobertura equivalente dos testes migrados (mesmos cenários: grupo direto, herdado, ACL sem grupo, regra global/de grupo/inativa).
- [ ] `-u meu_modulo_fiscal` em banco de teste sem erro/aviso de view órfã; perfis, vínculos e histórico intactos.
- [ ] Suíte focada de acessos e suíte completa do módulo verdes.
</Content>

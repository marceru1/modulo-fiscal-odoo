# 08 — Aceitação em cópia: PDV/offline, upgrade e revogação

**What to build:** Roteiro de validação da spec executado **na dev/cópia**
(este worktree não tem servidor). Não é código novo: é a prova de que os
critérios de aceitação externos passam com o upgrade real.

**Blocked by:** 01, 02, 03, 04, 05, 06, 07.

**Status:** ready-for-agent — execução na dev, registrar resultado no relatório

## Desenho

Roteiro (reaproveitar os testes de acesso do módulo e completar manualmente):

1. Cópia da base com `pg_dump` antes do `-u`; rodar o inventário dry-run
   (ticket 07) e guardar as contagens.
2. `-u meu_modulo_fiscal` na cópia; conferir por SQL: grupo/regras antigos
   ausentes, regras novas non-global, perfil antigo arquivado, perfil novo
   seed, nenhum membro do grupo novo (salvo o aplicado pelo painel).
3. Aplicar o perfil "Fornecedores sigilosos" à conta da CEO pelo painel
   (conferir antes que o login está no parâmetro de contas técnicas).
4. Percurso: CEO cria fornecedor PJ e PF, cadastra representante, marca,
   reabre o produto e cadastra condição geral + de variante.
5. Funcionários (caixa, estoque, financeiro, admin funcional sem o grupo)
   procuram o fornecedor em Contatos, produto, seletores, compras, exportação:
   nome, representante, telefone, CNPJ e vínculo indisponíveis; escrita e
   reclassificação recusadas no servidor.
6. Estoquista consulta a BLUSA 0028 e o caixa vende a cliente PJ comum; a
   empresa da própria loja continua utilizável.
7. PDV: sincronizar e trabalhar offline; a carga/busca local não contém o
   fornecedor nem o representante; venda comum conclui. Repetir num terminal
   usado antes da migração e validar a renovação dos dados locais.
8. Revogar a permissão da CEO e repetir o `-u`: a revogação se mantém
   (nenhum data file re-concede).
9. Segunda atualização: sem duplicação, sem reconcessão, sem janela de
   exposição.

## Critérios de aceitação

- [ ] Todos os cenários da tabela da spec observados na cópia.
- [ ] Contagem de testes esperada conferida (classe não pode sair do run
      silenciosamente; `--test-tags` exige o prefixo do módulo por classe).
- [ ] Resultado registrado em `.agents/code-reports/sigilo-fornecedores.md`.
- [ ] Falha volta para o ticket correspondente (não corrigir no calor do
      deploy sem registrar).

## Notas

- Este ticket fica em aberto até a dev rodar; no worktree, o coder registra a
  pendência e não simula resultado.

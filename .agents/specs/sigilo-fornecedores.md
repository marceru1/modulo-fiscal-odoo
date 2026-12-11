# Acessos: sigilo de fornecedores no cadastro nativo

**Data:** 11/12/2026  
**Estado:** spec revisada para validação com a CEO + patch de mecanismo da revisão de 11/12 (semântica non-global, cadeia, auditoria; perguntas abertas ao fim). Implementação pendente.

## Problema

A CEO quer manter os contatos de seus fornecedores no Odoo e consultar quem fornece cada produto. Para os funcionários, inclusive caixa, estoque e financeiro, até o nome da empresa fornecedora é sigiloso. A conferência de mercadoria é externa: a CEO repassa ao estoque a lista de peças e quantidades.

Hoje o módulo restringe os contatos de tipo Empresa e concede uma exceção para ver empresas. Isso atinge clientes PJ e as próprias lojas, enquanto um representante cadastrado como indivíduo pode ficar fora da restrição. No levantamento de 10/12 no banco local `grupo20mais`, três dos quatro contatos ativos do tipo Empresa eram empresas da própria operação. Havia também uma compra confirmada, um recebimento vinculado com contato preenchido e uma linha de fornecedor de produto. Esses números são evidência local; a migração exige inventário por base. [Relatório da implementação anterior](../code-reports/acessos-menus-fornecedores.md)

## Fluxo esperado

1. **CEO, em Contatos.** Em **Novo fornecedor**, abre a ficha nativa e cadastra uma empresa ou pessoa física, o telefone, o WhatsApp e os representantes. O primeiro salvamento já é restrito. Ela consegue reencontrar a ficha antes mesmo de fazer uma compra.
2. **CEO, em Produtos.** Em **BLUSA 0028 → Compras → Adicionar uma linha**, seleciona o contato e informa quantidade mínima, preço, moeda, prazo e, se necessário, variante. Pode cadastrar mais de um fornecedor. Essa lista responde quem fornece o produto. A origem de uma compra específica continua registrada no pedido e no recebimento correspondentes, quando existirem. [Listas de preços de fornecedores no Odoo 18](https://www.odoo.com/documentation/18.0/pt_BR/applications/inventory_and_mrp/purchase/products/pricelist.html)
3. **Caixa e estoque.** Os funcionários usam o mesmo produto para venda, consulta de saldo e conferência pela lista externa. O caixa pode localizar um cliente PJ comum e vender a prazo conforme suas permissões. Esses fluxos não exibem a identidade do fornecedor, seus contatos nem sua relação com o produto.

## Decisões de implementação

| Decisão | Aplicação no módulo |
|---|---|
| DEC-001 · Reutilizar Contatos e Compras | Manter uma ficha em `res.partner` e os vínculos nativos em `product.supplierinfo`, tanto para o produto quanto para suas variantes. O cadastro da CEO, a aba Compras e os pedidos referenciam os mesmos registros. |
| DEC-002 · Classificar o que é sigiloso | Introduzir uma marca explícita de fornecedor restrito. Empresa, indivíduo, etiqueta, existência de compra e `supplier_rank` são critérios insuficientes para decidir sigilo. Representantes e endereços subordinados a um fornecedor restrito recebem a mesma proteção em qualquer profundidade de cadeia, inclusive quando adicionados depois ou movidos para baixo da cadeia; a reclassificação (marcar ou desmarcar) propaga para toda a descendência existente; a fusão de contatos não pode furar nem desligar a proteção; e toda mudança de classificação ou de vínculo gera rastro auditável (histórico da ficha). |
| DEC-003 · Restringir desde a criação | A ação **Novo fornecedor** e as entradas habilitadas para criar ou vincular fornecedor pela aba Compras, por compra ou por importação devem produzir um resultado consistente. Ao associar um contato comum já existente, a CEO deve ser informada do impacto antes de classificá-lo ou cancelar. Uma operação incompleta não pode deixar o fornecedor nem o vínculo visíveis. Somente a pessoa autorizada pode mudar a classificação ou o vínculo. |
| DEC-004 · Autorizar a CEO explicitamente | Criar permissão de negócio específica, inicialmente atribuída apenas à conta confirmada da CEO. Usar os grupos e controles de acesso nativos e preservar as regras multiempresa. O parâmetro de logins técnicos governa o painel de acessos. Ser administrador funcional, ter Compras ou já possuir a exceção antiga não concede a nova permissão. Referenciar grupos por XML ID. Bloqueadores e exceções são regras de registro NON-GLOBAL carregadas por grupo — regra global soma com AND às exceções e as anula; na migração, cada regra antiga sai antes do grupo que a carrega, sob pena de regra órfã se tornar filtro global silencioso. Uma atualização do módulo deve respeitar uma revogação anterior. O superusuário e os administradores de infraestrutura permanecem acessos técnicos privilegiados. |
| DEC-005 · Proteger contato, vínculo e documentos | Aplicar a proteção no servidor ao contato e às linhas de fornecedor, inclusive na consulta e exportação. A aba Compras já exige o grupo nativo de Compras, mas o Odoo concede ao usuário interno leitura de `product.supplierinfo`. A CEO precisa tanto dos direitos nativos para usar Compras quanto da permissão para ver fornecedores restritos. Pedidos, recebimentos, tabelas de preços, PDFs, anexos e mensagens que identificam o fornecedor ficam fora do alcance dos funcionários. O produto e o saldo permanecem consultáveis segundo o papel de cada um. [Segurança no Odoo 18](https://www.odoo.com/documentation/18.0/developer/reference/backend/security.html) |

**Contato com dupla função.** Se o mesmo cadastro for fornecedor sigiloso e cliente PJ de balcão, torná-lo procurável pelo nome já contraria o sigilo integral. Identificar esses casos antes da migração e submetê-los à CEO. Até a decisão sobre o atendimento, manter o cadastro protegido, suas referências e seu histórico.

## Migração

1. Em cópia da base, inventariar com a CEO os fornecedores, representantes, vínculos com produtos, registros de compra e recebimento, empresas próprias, clientes PJ e contas com a exceção antiga. Incluir atribuições diretas e via perfil. O resultado serve à migração e não deve expor a carteira em relatórios compartilhados.
2. Ativar a proteção nova, classificar os registros existentes e atribuir o acesso aprovado à CEO. Preservar os identificadores, as variantes, as condições comerciais e as referências dos documentos existentes. Se houver dados identificáveis em PDFs, anexos ou mensagens já armazenados, revisar o acesso também a essas cópias. Na transição, tratar os registros de classificação incerta como pendentes de revisão antes de ampliar a visibilidade.
3. Substituir o bloqueio por tipo Empresa e a exceção antiga somente após comprovar a cobertura. Migrar explicitamente o perfil **Fornecedores**, criado com `noupdate`, preservando o histórico de atribuições. Arquivar o perfil isoladamente mantém concessões anteriores. Ensaiar uma segunda atualização e a recuperação em cópia para verificar ausência de duplicação, reconcessão e janela de exposição.
4. Na virada, considerar sessões abertas e dados já sincronizados em terminais do PDV. Validar a renovação dos dados locais antes de devolver os terminais à operação. Material previamente exportado ou impresso precisa ser tratado separadamente.

## Critérios de aceitação

Validar em cópia com usuários comuns de cada função, uma conta da CEO, um fornecedor fictício com nome único, um representante, um cliente PJ comum e um produto com variantes. Reaproveitar os testes de acesso a contatos do módulo e completar com um percurso real no backend e no PDV.

| Cenário | Resultado observável |
|---|---|
| CEO cria fornecedores PJ e PF, cadastra um representante e abre novamente o produto | Os contatos nascem restritos. A CEO consulta e altera as condições de dois fornecedores, inclusive uma condição específica de variante. |
| Caixa, estoque, financeiro e administrador funcional sem autorização procuram o fornecedor | Nome, representante, telefone, CNPJ e vínculo com o produto ficam indisponíveis na busca, nos seletores, na leitura direta e na exportação. As operações de escrita e reclassificação também são recusadas pelo servidor. |
| Estoquista consulta a BLUSA 0028; caixa faz venda a cliente PJ | Produto, variantes, código de barras e saldo continuam disponíveis conforme a função. A venda e a consulta do cliente PJ comum funcionam. A empresa da própria loja continua utilizável nos fluxos autorizados. |
| Funcionário consulta superfícies que referenciam a compra | Nas telas autorizadas de produto e estoque, filtros, relatórios, anexos e mensagens não revelam a identidade. O original identificável de compra ou recebimento fica restrito. Remover o papel de Compras de um usuário não conta como prova de proteção dos dados. |
| Caixa sincroniza o PDV e passa a trabalhar offline | A carga e a busca local não contêm o fornecedor nem o representante. O caixa encontra o produto e conclui uma venda comum. Repetir em um terminal usado antes da migração. |
| Atualização ou mudança de papel | A CEO conserva os vínculos nas empresas permitidas. Um antigo membro do perfil não ganha acesso automaticamente. Revogar a nova permissão e repetir o upgrade mantém a revogação. |

## Limites desta entrega

A conferência segue externa. A lista enviada ao estoque deve conter apenas os dados operacionais necessários, como produto e quantidade. Integração com WhatsApp, rastreabilidade por lote ou unidade e redesenho geral dos menus pertencem a decisões futuras. A ficha nativa já permite guardar o número para uso posterior.

## Perguntas abertas (decidir na validação com a CEO / no pre-grill do coder)

- **Quem valida o recebimento no Odoo após a restrição:** a CEO valida os pickings, ou o recebimento entra sem identificação (parceiro limpo na entrada do recebimento)? Record rule bloqueia leitura e escrita — o estoque não pode nem abrir um picking que refere fornecedor restrito, e não existe mecanismo nativo de esconder apenas o campo por usuário.
- **Mecanismo da concessão inicial da permissão:** shell auditado (odoo-bin shell, commit e prova SQL de membros) — o painel de acessos depende do parâmetro de contas técnicas e o gap de bootstrap de 10/12 segue aberto.

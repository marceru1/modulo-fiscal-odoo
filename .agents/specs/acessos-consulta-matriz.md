# Acessos: consulta em matriz visual por app

**Data:** 05/12/2026
**Status:** spec fechada (grill com o Marcelo em 05/12) — pronta para tickets.
**Feature-mãe:** `gestao-acessos-por-funcao` (v1 mergeada em `dev`, ADRs DEC-001..009). Esta spec é a **fase 1 da interface visual**; os ADRs abaixo continuam a numeração (DEC-010+) e **não superam** nenhum ADR anterior.
**Título (report/caderno):** `Acessos: consulta em matriz visual por app` · branch sugerida `feat/acessos-consulta-matriz`.

## Problem Statement

A consulta de acessos da v1 entrega o dado certo e o formato errado. Na pessoa, o wizard é um blob de texto (`acessos_texto`, "um bloco por modelo"); no modelo, são quatro campos Text de "grupo X / herdado Y". Para responder "o que a Fulana pode fazer?" ou "quem mexe em `pos.order`?" o administrador precisa ler parágrafos e montar na cabeça a soma de grupos, herança, ACL sem grupo e regras. O objetivo da feature-mãe era justamente "ler em segundos, sem segurar o modelo de segurança na cabeça".

## Solution

Trocar o texto por uma **matriz visual somente-leitura**, agrupada por área da loja (PDV, Estoque, Vendas, Fiscal, Contatos, Produto):

- **Por pessoa:** cada modelo vira uma linha com os chips **Consultar · Criar · Editar · Excluir** (apagado/cinza quando o direito não existe), uma linha de **escopo** em linguagem clara ("Todos os registros" / "Só os próprios" / "Só da empresa X", sempre com "outros filtros nativos podem se aplicar") e **chips de origem** do direito: **perfil da ferramenta (verde-azulado)** · **grupo nativo do Odoo (laranja)** · **ACL sem grupo (cor distinta)**.
- **Por modelo:** a mesma linguagem visual, com **uma linha por pessoa** que tem algum direito no modelo.
- O detalhe técnico (regras de registro com o **domínio bruto**, DEC-005) fica a um clique, na linha expandida.

A matriz **lê** o estado do Odoo (`res.users`, `res.groups` + fechamento por `implied_ids`, `ir.model.access`, `ir.rule`) e os vínculos da ferramenta (`acessos.vinculo`). Não materializa ACL nem regra e não decide nada sobre segurança (DEC-002 intocada).

## User Stories

1. Como administrador, quero abrir uma pessoa e ver numa tela, por área, o que ela pode consultar/criar/editar/excluir, para entender o acesso em segundos.
2. Como administrador, quero ver de onde vem cada direito (perfil da ferramenta, grupo nativo ou ACL sem grupo), para saber o que posso mexer pelos perfis e o que vem do Odoo.
3. Como administrador, quero ler o escopo de cada direito ("todos", "só os próprios", "só da empresa X"), para não confundir permissão no modelo com acesso a todos os registros.
4. Como administrador, quero abrir um modelo e ver quais pessoas têm acesso a ele e com que direitos, para responder "quem mexe nisto?".
5. Como administrador, quero expandir uma linha e ver as regras de registro com o domínio técnico original, para auditar sem confiar numa tradução simplificada.
6. Como responsável pela operação, quero que a consulta nunca altere acessos e continue restrita à conta de administração técnica.

## Implementation Decisions

### Fatos verificados (não adivinhados)

Banco vivo `grupo20mais` (SELECTs), 05/12/2026:

- Catálogo (`acessos.modelo`): **16 modelos em 6 áreas** — PDV 4 (`pos.config/order/payment.method/session`), Estoque 3, Vendas 1 (`sale.order`), Fiscal 5 (`br.ncm`, `nfe.config/documento/documento.linha`, `x.prazo.movimentacao`), Contatos 1, Produto 2.
- 5 perfis seed ativos (Operação de caixa, Gestão de caixa, Operação de estoque, Gestão de estoque, Consulta de vendas), 5 usuários internos ativos, **1** vínculo aplicado.
- 24 ACLs ativas sem grupo no banco; **no catálogo só `br.ncm`** (CRUD completo para todos). Os `nfe.*` têm 1 ACL cada, **com** grupo.
- 267 `ir.rule` no banco; **18 nos modelos do catálogo**. Regras globais: todas por empresa (`company_id in company_ids`, variações com `+ [False]`, `parent_of`, ou caminho `documento_id.company_id` / `config_id.company_id`) — exceto `res.partner company`, que mistura `partner_share = False`. Regras **de grupo** no catálogo: `sale.order` (Portal; **Personal Orders** = `['|',('user_id','=',user.id),('user_id','=',False)]`; **All Orders** = `[(1,'=',1)]`), `stock.picking` (Portal Follower), `res.partner` (portal).
- Semântica do core (`odoo/addons/base/models/ir_rule.py`, `_compute_domain`, L140-168): regras **globais** (sem grupo) são combinadas com **AND**; regras **de grupo** só entram se o usuário tem o grupo e são combinadas com **OR**; se nenhuma regra de grupo se aplica, só as globais limitam. `_compute_domain` também considera `_inherits` do modelo — a consulta **não** modela isso (coberto pelo caveat).
- Core: `context.dialog_size = 'extra-large'` dimensiona o diálogo de `target: new` (`action_service.js` L1008, `DIALOG_SIZES`).
- Prior art de client/Owl backend: `consulta_vendas_caixa_dia.*` (bundle `web.assets_backend`, helpers puros exportados, teste Node de contrato). Não há suíte HOOT/tour no módulo.
- Correção de referência: na tabela da seção 2 do `INTERFACE_REFERENCE.md` os nomes de arquivo ainda estão trocados. O painel **Who Sees What** (chips CRUD, linha de escopo, chips teal/laranja) está em `03-policy-form.png` (Marc Demo) e `04-add-access-wizard.png` (David Wilson); `01` é o formulário da política e `02` o modal "Add access". Também: o ponto de atenção do relatório da rodada 1 sobre "concessões em campos Text, um bloco por modelo" é o **nº 6**, não o 7.

### Escopo desta fase (leitura)

- Só a consulta ("Who sees what") e a lista por modelo. **Fase v2 futura, fora desta spec e sem ADR de superseding** (a spec-mãe já declara out-of-scope): organograma/linhas de conexão, atribuição por arrastar e soltar, wizard "Add access", publicar/despublicar, editor de domínios, "Detailed analysis of one data type".
- **Licença:** OPL-1 do `lr_access_policy_manager` proíbe copiar código/asset. Só conceitos de UI foram usados; views, Owl, SCSS e Python são próprios.
- Contingência/offline: N/A. UI de backend puro; **zero** assets no bundle do PDV.

### Contrato da matriz (serviço) — dados puros, sem HTML

O `acessos.servico` ganha dois métodos públicos (mesma guarda `_exigir_administracao_acessos`), reusando `_concessoes_modelo`, `_regras_modelo`, `_fontes_do_usuario`, `_vias_de_heranca` e `consulta_usuario` — nada de segunda fonte de verdade:

- `matriz_usuario(usuario_id)` → pessoa (+ empresas), grupos efetivos da pessoa com classificação de origem, e `apps` (áreas na ordem de `AREAS`) → linhas por modelo.
- `matriz_modelo(modelo_id)` → modelo, bloco de regras do modelo e uma linha por usuário interno ativo com algum direito.

Forma da linha (**prototype de contrato**, marcado como decisão de shape; nomes finais fecham no ticket 01):

```
linha = {
  modelo, descricao,
  direitos: {read, create, write, unlink},            # bool, ordem de exibição CRUD
  escopos:  [{operacoes: [...], classe, rotulo}],     # agrupado por escopo idêntico
  origens:  [{tipo: perfil|grupo|sem_grupo, rotulo, operacoes: [...], via: [...]}],
  regras:   {globais: [...], de_grupo: [...]},        # domain_force BRUTO
}
caveat = "Outros filtros nativos podem se aplicar."   # constante no payload
```

O widget **só renderiza** esse payload com `t-esc` (nunca `t-raw`/`Markup`): nomes de grupo, de regra e `domain_force` são texto editável por admin e entram como texto escapado.

### Formato Owl

- **Widget de campo próprio** `acessos_matriz` (`supportedTypes: ["json"]`, assets só em `web.assets_backend`) sobre um **campo `fields.Json` computado, não armazenado**, nos formulários **existentes**: `acessos.consulta.pessoa` (wizard aberto de Pessoas) e `acessos.modelo` (form da Consulta de acessos). Mantém menus, guarda (`acessos.painel.mixin`) e o fluxo de abertura atuais; **sem client action nova**.
- O wizard da pessoa abre com `context.dialog_size = 'extra-large'`.
- Interações: recolher/expandir uma área; expandir a linha para o **detalhe técnico**. Sem edição, sem botões de escrita.
- Helpers puros (classificação de chip, rótulos, ordem CRUD) exportados do JS para teste Node, como em `consulta_vendas_caixa_dia.js`.
- A API de widget/Json do Odoo 18 deve ser conferida na fonte antes de codar (`source-driven-development`); o que não for verificado fica marcado.

### Cor como semântica

Verde-azulado = perfil da ferramenta · laranja = grupo nativo · cinza = direito ausente · **ACL sem grupo = cor/borda distinta das duas** (DEC-005). Nenhum significado só por cor: todo chip tem texto e ícone.

### Agrupamento por app

As 6 **áreas do catálogo** (`acessos.modelo.area`) são os "apps". Zero dado novo; um modelo novo entra na matriz só por registro no catálogo. A categoria nativa de grupos (`ir.module.category`) não serve: "Técnico" concentra 43 grupos e vários apps nem estão no catálogo.

### Origem do direito (por pessoa)

Para cada fonte que concede algum direito à pessoa (saída de `_fontes_do_usuario`):

- **ACL sem grupo** → chip próprio (concede a todos; o tooltip lembra que vale também para portal/público).
- **Grupo da ACL ∈ `grupos_aplicados_ids` de um vínculo da pessoa** → chip **perfil** (teal) com o nome do perfil.
- **Qualquer outro grupo** → chip **grupo nativo** (laranja) com `full_name` do grupo e, se herdado, "herdado de …".

Regra conservadora: **herdar de um grupo de perfil não vira "perfil"** — é a mesma política da retirada (feature-mãe, decisão 3): só grupos controlados são atribuídos à ferramenta.

### Escopo do registro por classe

Por operação concedida, calcula-se a classe do escopo com a semântica do core (globais AND; regras de grupo da pessoa OR). O `domain_force` é classificado por um **classificador conservador por AST** (`ast`, sem `eval`), regra a regra:

| Classe | Reconhece (somente isto) | Rótulo |
|---|---|---|
| `todos` | domínio vazio ou `[(1,'=',1)]`; ausência de regra de grupo aplicável | Todos os registros |
| `proprios` | folha única `(campo, '=', user.id)` | Só os próprios |
| `proprios_ou_sem_dono` | `['|', (campo,'=',user.id), (campo,'=',False)]` | Os próprios e os sem responsável |
| `empresa` | todas as folhas em `company_id`/caminho terminado em `company_id`, com `company_ids`/`company_id`/`False` | Só da empresa X |
| `especifico` | **qualquer outra coisa** | Filtro específico — ver detalhe |

Combinação: regras de grupo aplicáveis → classe mais ampla (qualquer `todos` vence; `proprios` + `proprios_ou_sem_dono` → o segundo; mistura de classes diferentes → `especifico`). Regra global `empresa` acrescenta "só da empresa X" (nomes das empresas da pessoa no modo pessoa; "das empresas permitidas de cada pessoa" no modo modelo); regra global não reconhecida força `especifico`. Operações com escopo idêntico são agrupadas numa linha. Nunca se traduz um domínio fora da tabela: o caveat de DEC-005 acompanha toda linha de escopo.

### Por modelo

Linhas = **pessoas** (usuários internos ativos com ≥1 direito). Mesmo desenho de chip/escopo/origem da visão por pessoa. O form do modelo também mostra o bloco **"Regras de registro do modelo"** (todas as regras, globais × de grupo, domínio bruto), preservando o critério de aceite da v1 de distinguir ACL, regra global e regra de grupo. A lista de modelos abre agrupada por **área**.

### Aposentadoria do texto (expand–contract)

Primeiro as telas passam a usar a matriz (expand); só depois somem os campos Text (`acessos_texto`, `grupos_texto`, `empresas_texto`, `concessao_*`, `regras_*`) e os formatadores `_formatar_fontes/_regras/_consulta_usuario/_grupos` (contract). Eles só são usados por `acessos_modelo.py`, `acessos_consulta_pessoa.py`, `acessos_servico.py`, as duas views e `test_acessos_consulta.py` (grep em 05/12). Os métodos públicos `concessoes_do_modelo`, `regras_do_modelo`, `consulta_usuario` **ficam** (API e testes existentes).

### Segurança e o que NÃO muda

- Guarda única `acessos.servico._exigir_administracao_acessos` + mixin `acessos.painel.mixin`. Os campos Json ficam em modelos que já herdam o mixin; chamada RPC direta por não autorizado continua recusada.
- Nenhum ACL/`ir.rule`/grupo novo, nenhum CSV de segurança novo, nenhuma escrita. Nada em `pos_order`/PDV/fiscal; sem payload de webhook.
- Sem vestígio da Área CEO nos textos, menus ou chips.

## Testing Decisions

**Seam (confirmado pelo Marcelo em 05/12):** o próprio `acessos.servico`, que devolve a estrutura da matriz, exercitado no ORM real com usuários, grupos, ACLs e regras criados na transação. Testam-se só comportamentos externos (direitos, escopo, origem, guarda), nunca detalhe de implementação.

- **Python:** estender `TestAcessosPessoa` (matriz da pessoa: CRUD, origem perfil/grupo/sem_grupo, herdado ≠ perfil, empresas) e `TestAcessosConsulta` (classificador de escopo com regras reais criadas no teste, matriz por modelo, regra global × de grupo, guarda). Helper existente: `tests/acessos_helper.py`.
- **JS (Node puro, contrato):** `tests/test_acessos_matriz_ui.js` no padrão de `test_consulta_vendas_caixa_dia_ui.js` — XML bem-formado, `t-esc` e nunca `t-raw`, widget registrado, assets só em `web.assets_backend` (nunca em `point_of_sale._assets_pos`), helpers puros (chips, ordem CRUD, rótulos).
- Prior art de guarda: `.agents/tests/test_manifest_order.py` (ordem load-bearing do manifest) deve continuar verde.
- `tests/` é gitignored: `git add -f`. Rodar em banco de teste/clone, nunca em produção.

**Procedimento manual (clone):** (1) Acessos → Pessoas → 🔍 para os 5 usuários; conferir CRUD/escopo/origem contra o que o Odoo faz de fato (ex.: abrir uma venda como a pessoa); (2) a pessoa com perfil aplicado mostra chip verde-azulado; os demais, laranja; (3) `br.ncm` mostra o chip de ACL sem grupo; (4) `res.partner` mostra "Filtro específico" com o domínio bruto no detalhe; (5) Consulta de acessos → modelo → linhas por pessoa; (6) como administrador **sem** login técnico, nenhuma das duas telas abre nem por RPC; (7) PDV carrega sem diferença (bundle intocado).

## Acceptance Criteria

- [ ] Wizard da pessoa mostra a matriz por área, sem nenhum bloco de texto de concessões.
- [ ] Cada linha tem os 4 chips CRUD; o direito ausente aparece apagado.
- [ ] Chips de origem distinguem perfil, grupo nativo e ACL sem grupo; herdado de grupo de perfil **não** vira perfil.
- [ ] Escopo em linguagem clara por classe, com o caveat; domínio não reconhecido vira "Filtro específico", nunca uma tradução inventada.
- [ ] Linha expandida mostra regras globais × de grupo com o `domain_force` bruto.
- [ ] Form do modelo mostra uma linha por pessoa com direito, e o bloco de regras do modelo.
- [ ] Lista de modelos abre agrupada por área.
- [ ] Campos Text e formatadores aposentados; testes antigos migrados para a estrutura.
- [ ] Não autorizado recusado nos dois métodos novos e nos campos Json (RPC direta).
- [ ] Suíte do módulo verde; bundle do PDV sem asset novo; sem ACL/regra/grupo novos.

## Out of Scope

- Organograma e linhas de conexão; atribuição por arrastar e soltar; wizard de criação de concessões; publicar/despublicar; editor de domínios; "Detailed analysis of one data type" (**fase v2 futura**).
- Tradução geral de `domain_force` para linguagem natural.
- Cobertura de `_inherits`, segurança de campos/menus e métodos personalizados (permanece o caveat).
- Rail de pessoas, grid de cards e painel de 3 colunas da referência (nesta fase só a coluna "Who Sees What" e a lista por modelo).
- Busca/filtro client-side na matriz e exportação (candidatos de v2; 16 modelos cabem na tela).
- Qualquer escrita, perfis novos, mudanças no histórico ou na guarda.

## Further Notes

- Desempenho: o serviço calcula o mapa de herança uma vez por chamada; na visão por modelo, o custo cresce com usuários × regras. Com 5 usuários internos é irrelevante; se crescer, pré-carregar ACLs/regras por modelo.
- Regra de grupo da pessoa vem de `usuario.groups_id` (já fechado pelo core); não recalcular fechamento.
- Todo chip precisa de texto (acessibilidade) — cor não carrega sentido sozinha.
- O vault é atualizado pelo Hermes no fechamento; o agente de coding não escreve nele.

## ADRs

### DEC-010: Fase 1 é leitura em matriz; interface completa fica para a v2
**Context:** o Marcelo decidiu não comprar o `lr_access_policy_manager` (OPL-1) e reconstruir a interface própria, inspirada nos conceitos.
**Decision:** esta fase entrega só a consulta ("Who sees what" por pessoa e por modelo). Organograma, drag-and-drop, wizard de concessões, publish e editor de domínios ficam como v2 futura.
**Consequences:** sem superseding de ADR; a spec-mãe já declarava esses itens fora de escopo. Nenhum código ou asset do produto comercial é usado.

### DEC-011: As áreas do catálogo são os "apps" da matriz
**Context:** o catálogo tem 6 áreas que já são o vocabulário da loja; a categoria nativa de grupos é grosseira e não cobre o catálogo.
**Decision:** agrupar por `acessos.modelo.area`, na ordem de `AREAS`.
**Consequences:** zero dado novo; modelo fora do catálogo não aparece (por desenho); novo app = novo registro de catálogo.

### DEC-012: Widget Owl sobre campo Json computado nos formulários existentes
**Context:** a guarda, o menu e os diálogos atuais já funcionam; uma client action nova duplicaria autorização e navegação.
**Decision:** widget de campo `acessos_matriz` sobre `fields.Json` computado não armazenado em `acessos.consulta.pessoa` e `acessos.modelo`; diálogo extra-grande na pessoa.
**Consequences:** a leitura herda `acessos.painel.mixin`; Json não armazenado recalcula a cada leitura (aceitável: só admin, dados pequenos); a API do widget precisa ser conferida na fonte do Odoo 18.

### DEC-013: O serviço devolve dados puros; o front só renderiza texto escapado
**Context:** nomes de grupo/regra e `domain_force` são texto editável.
**Decision:** a matriz é uma estrutura (sem HTML/Markup) montada pelo `acessos.servico` sobre as funções existentes; o Owl usa `t-esc`.
**Consequences:** sem vetor de XSS por dado de segurança; o formato pode evoluir sem tocar no Python.

### DEC-014: Origem do direito — perfil só quando o grupo é controlado
**Context:** herança configurada não prova origem histórica (DEC-002/005 da mãe).
**Decision:** teal só se o grupo da ACL está em `grupos_aplicados_ids` de um vínculo da pessoa; qualquer outro grupo é laranja (com "herdado de …"); ACL sem grupo tem chip distinto.
**Consequences:** a matriz nunca atribui à ferramenta o que ela não aplicou; um grupo herdado de um perfil aparece laranja, coerente com a política de retirada.

### DEC-015: Escopo nomeado por classe, com classificador conservador
**Context:** interpretar `domain_force` livremente induziria a erro (DEC-005); mas "Todos / próprios / empresa" é o que o administrador precisa ler.
**Decision:** classes `todos`, `proprios`, `proprios_ou_sem_dono`, `empresa`, `especifico`, reconhecidas por AST contra padrões fechados, combinadas com a semântica do core (globais AND, grupo OR). Tudo fora da tabela vira `especifico` + domínio bruto. `proprios_ou_sem_dono` existe porque a única regra "própria" real do catálogo (`Personal Orders`, `sale.order`) tem exatamente esse formato.
**Consequences:** `res.partner` e regras exóticas aparecem como "Filtro específico" (honesto, às vezes ruidoso); `_inherits` e filtros nativos seguem cobertos só pelo caveat.

### DEC-016: Por modelo, as linhas são pessoas
**Context:** o espelho natural de "o que esta pessoa vê" é "quem vê isto".
**Decision:** a visão por modelo lista usuários internos ativos com algum direito, no mesmo desenho; mais o bloco de regras do modelo; a lista de modelos abre agrupada por área.
**Consequences:** reaproveita o construtor de linha; a visão "por fonte" fica para a v2.

### DEC-017: Detalhe técnico preserva a distinção ACL × regra global × regra de grupo
**Context:** a v1 só foi aceita porque essas três coisas aparecem separadas e com domínio bruto.
**Decision:** a linha expandida e o bloco de regras do modelo mostram globais × de grupo com `domain_force` original.
**Consequences:** a matriz resume; o detalhe prova.

### DEC-018: Expand–contract dos blobs de texto
**Context:** os formatadores e campos Text têm testes e callers (grep 05/12).
**Decision:** primeiro as telas migram; depois somem campos, formatadores e testes legados; métodos públicos de serviço ficam.
**Consequences:** nunca há janela sem tela funcional; o contract fica em ticket próprio.

### DEC-019: Somente leitura, sem novo ACL/regra, sem asset no PDV
**Context:** DEC-002 da mãe.
**Decision:** a matriz é 100% leitura; nenhum ACL, `ir.rule`, grupo ou CSV de segurança novo; assets só em `web.assets_backend`.
**Consequences:** o checkpoint verifica por grep e por teste que o bundle do PDV e a segurança não mudaram.
</Content>

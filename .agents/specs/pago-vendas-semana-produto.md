# PDV: tab Pago — vendas da semana + busca por produto

## Problem Statement

Depois de pago-vendas-do-dia, o tab "Pago" mostra só as vendas do dia corrido, com scroll infinito (sem paginação). O operador tem três dores: (1) o cliente volta na mesma semana pedindo a notinha de uma compra de segunda/terça — hoje ela é inalcançável no PDV; (2) quando o cliente não sabe o cupom nem a data mas diz o que comprou ("Coca-Cola"), não há como achar a notinha pelo produto; (3) o histórico da semana não é consultável no balcão.

## Solution

No tab "Pago" (e somente nele):

1. A lista mostra as **vendas da semana corrente** (segunda 00:00 → domingo 23:59:59:59 do fuso da loja), com o mesmo scroll infinito de 30 em 30 e sem paginação.
2. A busca ganha um campo **"Produto"**: digitar parte do nome do produto e o PDV puxa as notinhas da semana que o contêm.
3. Notinhas de outros dias **da semana** podem ser abertas/reimpressas/estornadas normalmente (a guarda de seleção passa a cobrir a janela da semana).
4. Nada muda nos demais tabs (Em andamento/Pagamento/Recibo), no backend do core nem na sobrescrita `search_paid_order_ids`.

## User Stories

1. As operador de caixa, I want ver as vendas da semana no tab Pago (sem paginação), so that reencontro a notinha de uma compra de segunda num sábado.
2. As operador de caixa, I want digitar um produto na busca e ver só as notinhas que o contêm, so that achar o cupom sem saber número nem data.
3. As operador sem rede, I want que a busca por produto funcione sobre o cache local, so que a contingência não quebre a tela.

## Implementation Decisions

- **REUSO**: estender o patch único do tab Pago (`meu_modulo_fiscal/static/src/js/filtro_pedidos.js`): trocar a janela de dia→semana e adicionar um field na SearchBar. Chips de pagamento, toggle "Mais próximas/Mais antigas", corte incremental de 30, janela de silêncio offline de 3s (DEC-004 da spec anterior) e fallback de ordem do core continuam intactos.
- **Janela da semana** (suplanta DEC-001 da spec pago-vendas-do-dia): início = meia-noite da segunda da semana corrente — ISO: `hoje.weekday - 1` dias atrás (`weekday` é 1=seg…7=dom, garantido pelo ISO); fim = `início + 7 dias`. Fuso do caixa (luxon local), convertida para UTC no mesmo formato do field DATE do core (`yyyy-MM-dd HH:mm:ss`).
- **NÃO usar `startOf("week")` do Luxon**: depende do locale (en-US começa a semana no domingo). Fixar por `weekday`.
- **Domain**: mesma composição atual (config_id + janela AND com o domain do core). O corte client-side lista exibida também usa a janela da semana (sobras do cache entre sessões / virada de semana).
- **Busca por produto** (novo): field da SearchBar `Produto`:
  - `modelField: "lines.product_id.display_name"` → o core (ticket_screen.js:688-692) injeta `["lines.product_id.display_name", "ilike", "%termo%"]` no domain do fetch: a busca server-side acha o produto nas linhas do pedido e o retorno vem paginado dentro da semana. `display_name` é searchable no BaseModel (odoo/odoo/models.py:282, `search='_search_display_name'`, que casa pelo `name` do produto).
  - `repr` client-side (para o fuzzyLookup do core): por pedido = `display_name` (fallback `name`) dos produtos das linhas, unidos por espaço. O filtro local casa com o que o servidor casa.
  - Termo de produto muda a chave de domínio → o offset reinicia sozinho (mecanismo atual de offset por domínio).
- **Guards de seleção**: `getSelectedOrder`/`onClickOrder` passam a validar a janela da **semana** (pedido de semana passada não seleciona; da semana atual sim).
- **Offline/contingência**: DEC-004 intacto. Com a rede fora, o fetch com domain por produto falha em silêncio (sem erro/spinner, janela de 3s); o fuzzyLookup sobre o cache local continua filtrando por produto — o operador acha o que já está carregado no cache.
- **Zero mudança backend/XML**: `search_paid_order_ids` (meu_modulo_fiscal/models/pos_order.py) recebe o domain pronto e o ORM resolve a relação `lines.product_id.display_name`; o dropdown de campos da SearchBar é gerado automaticamente de `_getSearchFields` (getSearchBarConfig). Deploy é só asset JS, sem restart do Odoo.

## Testing Decisions

- Bom teste = comportamento externo: lista visível, domain enviado, resultado do backend.
- **Seams** (mesmos da spec anterior):
  1. `getFilteredOrderList()`/`_pagoListaVisivel` — janela da semana + corte incremental;
  2. `_computeSyncedOrdersDomain`/`_fetchSyncedOrders` — janela da semana no domain + ilike quando o campo Produto está ativo;
  3. `getSelectedOrder`/`onClickOrder` — guarda da semana;
  4. backend `search_paid_order_ids` recebe domain relacional (`[['lines.product_id.display_name','ilike','%X%']]`) e devolve só pedidos com o produto — teste Python.
- Prior art: `tests/test_filtro_pedidos.js` (Node puro, mock de `super`) e `tests/test_pago_vendas_do_dia.py`.
- Manual no PDV: (a) lista mostra compras desde a segunda (de semana passada, não); (b) digitar parte do nome em "Produto" puxa só as notinhas que o contêm; (c) abrir notinha de segunda e reimprimir; (d) "Valor"/"Data"/chips/ordenar continuam funcionando dentro da semana; (e) offline: busca por produto sobre o cache não quebra.

## Out of Scope

- Vendas de semanas anteriores (continuam alcançáveis só no backend).
- Seletor de intervalos/data custom; escolha de outra semana específica.
- Busca por código de barras/código interno no campo Produto (nome cobre; pode ser follow-up).
- Demais tabs do PDV; backend do core; payload do webhook.

## ADRs

- **DEC-001: Janela da semana corrente (seg–dom), fuso do caixa**
  Context: notinhas da semana inteira têm de estar alcançáveis no PDV; Luxon `startOf("week")` é locale-dependente (en-US = domingo).
  Decision: início = segunda 00:00 ISO da semana atual (`hoje.weekday - 1`), fim = +7 dias, fuso do caixa; SUPERA DEC-001/DEC-003 da spec pago-vendas-do-dia.
  Consequences: reimpressão/estorno de outros dias da semana passa a existir no PDV (aceito — é o pedido); relógio do dispositivo define a janela (aceito, como hoje); virada de semana entra no próximo render/fetch, sem timer.
- **DEC-002: Busca por produto com domain server-side + fuzzyLookup client-side**
  Context: produto vive nas linhas (One2many), não no cabeçalho; sem domain server-side a busca só alcançaria o cache já carregado (30 em 30) — insuficiente para "puxar a notinha da semana".
  Decision: field Produto com modelField `lines.product_id.display_name` (ilike server-side dentro da semana) e repr client-side com os display_name das linhas.
  Consequences: online = semana inteira pesquisável; offline = cache local apenas (igual ao campo Valor hoje); termo de produto reinicia o offset automaticamente pela chave de domínio. **Escopo do casamento (verificado no core 18.0):** o `display_name` de `product.product` tem search próprio — `product.product._search_display_name` (addons/product/models/product_product.py:552-571) casa `name` (do template) **OU** `default_code` **OU** `barcode`, em ilike. Ele **não** casa o sufixo de atributos da variante: esse sufixo só entra no texto de `display_name` (`_compute_display_name`, l.492-549 → `"[código] nome, atributos"`), que é o texto usado pelo `repr` client-side. Consequência aceita: termo presente no nome/código/barcode casa server-side **e** client-side; termo que exista só no sufixo da variante (ex.: "Azul") casa **apenas no client/offline**, sobre o cache já carregado. O nome cobre o caso de uso ("Coca-Cola", "arroz") e o `fuzzyLookup` local mantém a busca coerente com o que está em tela. Follow-up possível (fora desta spec): domain composto explícito (`name`, `default_code`, `barcode` e/ou atributo) se a busca por variante virar necessidade de operação.
- **DEC-003: Zero mudança backend/XML**
  Context: `search_paid_order_ids` já recebe o domain pronto; dropdown é gerado do `_getSearchFields`.
  Decision: mudança apenas em `filtro_pedidos.js` + testes (JS e Python).
  Consequences: deploy sem restart; regressão limitada ao tab Pago; a relação `lines.product_id.display_name` é o único insumo novo do backend.

## Further Notes

- Risco de regressão: expectativas da janela-do-dia em `tests/test_filtro_pedidos.js` e a guarda `getSelectedOrder`/`onClickOrder` (hoje bloqueia pedido fora de hoje; passará a bloquear pedido fora da semana).
- **Escopo do casamento por produto (verificado na fonte):** server-side = `name` (do template) **|** `default_code` **|** `barcode` em ilike (`product.product._search_display_name`, addons/product/models/product_product.py:552-571); o sufixo de atributos da variante só casa no client/offline, porque só o `display_name` o carrega. Se a operação precisar buscar por atributo de variante server-side, é follow-up com domain composto.
- Atalhos de teclado: letras apenas, nunca dígitos — nenhum atalho novo para o campo.

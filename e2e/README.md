# E2E — aceite Playwright do PDV fiscal (NFC-e)

Suíte de aceite **pela interface real** do Odoo 18: login normal, abertura de
caixa, venda fiscal, recibo, consulta no backend e reimpressão. Ela é o teste
de **paridade** do baseline (comportamento atual) para as lanes 03/04 da
feature `pdv-odoo18-sync-nfce-assincrona`.

## Estado desta entrega

- **Escrito e validado estaticamente na worktree:** `AUT-01`, `PDV-01`
  (CPF e CNPJ em vendas distintas), `PDV-08a`/`PDV-08b` (conta a prazo:
  dentro do limite e bloqueio), provisionamento idempotente, preflight,
  reporter de evidência.
- **Execução runtime:** a suíte não sobe Odoo nem Postgres; a bateria local
  desta lane rodou contra o DEV já em execução, com o provisionamento aplicado
  no shell do Odoo. O aceite manual no PDV continua operacional e pendente
  quando o ambiente/diff exigir.
- **PDV-02..09 / FIS-01..05 / NFE-01** estão na matriz abaixo como planejados,
  com a lane/dependência que falta.
- O middleware real (ou simulador) e o retorno fiscal dependem do ambiente de
  runtime; a suíte registra `x_fiscal_status` observado como evidência e só
  exige um status quando `ODOO_E2E_EXPECT_FISCAL_STATUS` está definido.

## Por que serial

O cenário usa **uma conta e um caixa compartilhados** e o PDV guarda estado no
navegador (IndexedDB/sessionStorage) por origem. Rodar em paralelo exigiria
contas, sessões e caixas independentes por worker (spec §4). O projeto `pdv`
usa `workers: 1`, `fullyParallel: false` e `mode: "serial"` nos specs.

## Pré-requisitos de runtime

1. Odoo 18 com `meu_modulo_fiscal` instalado em **base de teste dedicada**
   (DEV ou homologação isolada), acessível por HTTPS/HTTP pelo runner.
2. Empresa brasileira (**BRL**) na base. O provisionamento **não cria empresa**
   nem troca país/moeda: ele usa a empresa existente e só completa campos
   fiscais **vazios** (CNPJ/IE/endereço/UF/ambiente). Isso evita recriar
   estrutura contábil sem validação em runtime.
3. `meu_modulo_fiscal.middleware_url` configurado e apontando para o middleware
   de homologação/simulador. O provisionamento grava esse destino como
   snapshot no arquivo de execução.
4. Node >= 20.12 no runner e o Chromium do bundle Playwright instalado **no
   ambiente de runtime** (nunca na worktree de desenvolvimento). Nesta entrega
   o `package.json` fixa `@playwright/test` **1.65.2**, cujo Chromium é a
   revisão **1255** (159.0.8154.6). O preflight grava a versão efetiva no
   `preflight.json`; instale o navegador com a MESMA versão do pacote.

## Provisionamento (uma vez + rotações)

Rodar **no shell do Odoo** (não pelo Playwright), com a base de teste:

```bash
ODOO_E2E_PROVISION=1 \
ODOO_E2E_COMPANY='E2E Playwright' \
ODOO_E2E_EMAIL='playwright-pdv@example.test' \
ODOO_E2E_BASE_URL='https://odoo-dev.example.test' \
ODOO_E2E_SECRET_FILE="$HOME/.config/odoo-e2e/pdv.env" \
odoo-bin shell -d odoo_e2e --no-http < e2e/provisioning/provision_e2e.py
```

O destino do arquivo de execução/segredo pode ser trocado por
`ODOO_E2E_ENV_FILE` (ex.: apontar direto para um `e2e/.env` gitignored); o
arquivo é sempre gravado com permissão 0600 e a reescrita **preserva** chaves
não gerenciadas pelo script (allowlists e opções do runner) e a senha anterior
quando não houve rotação.

Sem `ODOO_E2E_PROVISION=1` o script é **dry-run** e só relata o que faria.

O script é idempotente e garante:

- usuário interno `playwright-pdv@example.test`, grupos mínimos
  (`base.group_user`, `point_of_sale.group_pos_user`,
  `stock.group_stock_user`), empresa de teste, `lang=en_US`;
- senha longa gerada na primeira execução, gravada em arquivo **0600 fora do
  repo** (`~/.config/odoo-e2e/pdv.env` por padrão);
- diário de caixa + contas de diferença de caixa + meio de pagamento dinheiro;
- meio de pagamento **A Prazo** (`E2E A Prazo`): `pay_later` sem diário — o
  core deriva o tipo de `journal_id` vazio
  (`addons/point_of_sale/models/pos_payment_method.py:103-110`);
- caixa `E2E Playwright Caixa` com cash control, impressão automática
  desligada e os dois meios (`E2E Dinheiro` + `E2E A Prazo`);
- produto fiscal `E2E-NFCE-01` (NCM/CFOP/ICMS/PIS/COFINS) e clientes
  sintéticos `E2E-CPF` / `E2E-CNPJ` com documentos válidos;
- parceiros da conta a prazo: `E2E-PRAZO` (limite `ODOO_E2E_PRAZO_LIMIT`,
  padrão 100,00), `E2E-PRAZO-ZERADO` (limite 0) e `E2E-PRAZO-EXCEDIDO`
  (limite abaixo do preço do produto, para bloqueio determinístico);
- snapshot `ODOO_E2E_MIDDLEWARE_URL` + `ODOO_E2E_PROVISIONED_AT`.

**Rotação de senha:** rode de novo com `ODOO_E2E_ROTATE_PASSWORD=1`; o arquivo
de segredo é reescrito (0600). A conta nunca usa a senha/sessão pessoal do
Marcelo.

**Mudou o destino do middleware?** Rode o provisionamento de novo. O preflight
recusa snapshot fora da allowlist ou vencido
(`ODOO_E2E_MAX_PROVISION_AGE_MINUTES`, padrão 1440).

## Configuração do runner

Copie `e2e/.env.example` para `e2e/.env` (gitignored) ou exporte as variáveis.
O arquivo de segredo gerado pode ser copiado para `e2e/.env`, mas **não versione
nenhum dos dois**.

Obrigatórias: base URL, db, login, senha, empresa, allowlists de base/db/host
do middleware, snapshot do middleware e timestamp de provisionamento.

O preflight (global setup) confere, **antes de qualquer venda**:

- origem/base e banco contra as allowlists;
- usuário interno, empresa e grupos mínimos;
- empresa BR/BRL, `x_ambiente_fiscal=homologacao` (produção exige
  `ODOO_E2E_ALLOW_PRODUCTION=1` explícito) e dados fiscais mínimos;
- caixa serial, cash control, meio de pagamento dinheiro e meio a prazo
  (`pay_later`, sem diário) no caixa;
- produto fiscal e clientes sintéticos;
- parceiros da conta a prazo com limite coerente com o cenário (com folga,
  zerado e abaixo do preço do produto) e saldo do `E2E-PRAZO` dentro do
  limite — o preflight falha antes da venda se execuções anteriores
  consumiram o limite;
- destino do middleware contra a allowlist e a janela de validade do snapshot.

Qualquer falha aborta a suíte **sem criar venda**.

## Instalação e execução

```bash
# Somente no ambiente de runtime:
npm install --prefix e2e
npx --prefix e2e playwright install chromium

# Lista os testes sem executar (não precisa de navegador nem de Odoo):
npm --prefix e2e run test:list

# Execução serial do aceite:
npm --prefix e2e test

# Modo visível (roteiros operacionais):
ODOO_E2E_HEADED=1 npm --prefix e2e test
```

> `npm --prefix e2e ...` executa com o cwd em `e2e/`, então o
> `playwright.config.js` é carregado. Se rodar o binário a partir da raiz do
> repo, informe a config explicitamente:
> `npx --prefix e2e playwright test --config e2e/playwright.config.js --list`
> (sem `--config`, o Playwright usa a config default e ignora projetos/global
> setup).

A validação estática da worktree usa apenas `npm install --prefix e2e` (sem
browsers), a listagem acima e `node --check`.

## storageState (credencial)

- Caminho padrão: `e2e/.auth/pdv.json` (diretório ignorado pelo Git).
- Gravado pelo projeto `auth` após **login pela tela normal**; permissão 0600.
- Se a sessão expirar, o helper refaz o login e regrava o arquivo (AUT-01).
- O global setup recusa storageState dentro do repo fora de `e2e/.auth/`.
- Traces/vídeos/screenshots de falha não são publicados neste repositório; o
  reporter de evidência inclui apenas dados sanitizados. Trace e vídeo ficam
  **desligados por padrão** (`ODOO_E2E_TRACE=1`/`ODOO_E2E_VIDEO=1` habilitam);
  como podem conter cookie de sessão e cupom, sanitize antes de compartilhar.

## Matriz planejada

| ID | Cenário | Estado nesta lane | Dependência / observação |
|---|---|---|---|
| AUT-01 | Login pela tela normal, storageState, expiração + re-login, destino fora da allowlist interrompe sem escrever | **Implementado** | Execução duas vezes é operacional; a renovação é testada na suíte |
| PDV-01 | Venda fiscal online com CPF e CNPJ em vendas distintas; pedido no backend com perfil de teste; cupom correspondente | **Implementado (baseline)** | Retorno fiscal/autorização no middleware é runtime; `ODOO_E2E_EXPECT_FISCAL_STATUS` ativa a exigência |
| PDV-02 | Trocar CPF↔CNPJ, limpar documento, vender sem documento e não fiscal | **Implementado (baseline)** | CPF→CNPJ na mesma sessão com campo anterior limpo, zero à esquerda, documento limpo e venda não fiscal; pedido é assertado antes do cupom |
| PDV-03 | Acréscimo, desconto fixo, zero, centavos, combinado, desconto global e reembolso | **Parcial (baseline)** | Acréscimo de centavos, desconto fixo com troco e ajuste zero; item de preço zero, `pos_discount` e reembolso ficam para lane 03/04 |
| PDV-04 | A prazo, recebimento parcial e múltiplas faturas | **Parcial (baseline)** | `PDV-08a` (dentro do limite, fatura/movimentações/saldo) e `PDV-08b` (limite excedido/zero) cobrem a fatia a prazo; recebimento parcial e múltiplas faturas seguem pendentes |
| PDV-05 | Offline → contingência → volta online | Planejado | Lane 04 — identidade de contingência e recibo provisório |
| PDV-06 | Queda na confirmação, resposta perdida e duplo clique | Planejado | Lane 04 — fila persistida e retomada |
| PDV-07 | Reload após rede, outro contexto e reimpressão | **Parcial (baseline)** | Reimpressão em contexto NOVO (só storageState, sem IndexedDB) pela aba Paid do TicketScreen; estado vem do backend |
| PDV-08 | Pendentes, sangria e fechamento offline | Planejado | Lane 04 — replay de caixa |
| PDV-09 | Upgrade com pedido histórico e pendente do bundle anterior | Planejado | Lane 03 + perfil de navegador guardado do build anterior |
| FIS-01 | Simulador retém o POST em barreira controlável | Planejado | Lane 04/05 + simulador alcançável pelo Odoo |
| FIS-02 | Timeout após aceite, 429, 5xx, 401, 422 | Planejado | Simulador + política de retentativa |
| FIS-03 | Falha local na preparação/inserção, rollback, replay, queda do worker | Planejado | Lane 04 — atomicidade no ORM |
| FIS-04 | Autorização rápida, pendência, rejeição, callbacks duplicados | Planejado | Lane 04 — recibo definitivo e impressão |
| FIS-05 | Dois caixas/empresas, acesso indevido | Planejado | Lane 04 — segunda empresa/contas |
| NFE-01 | Transferência → validar → emitir → consultar/DANFE (NF-e 55) | Fora desta lane | Feature/refatoração de NF-e 55 (lane 02 e suíte própria) |

> **Numeração:** os IDs `PDV-08a`/`PDV-08b` vêm do brief da lane 08 (conta a
> prazo) e são a fatia a prazo do cenário **PDV-04** desta matriz. Eles não
> substituem o `PDV-08` da tabela (pendentes/sangria/fechamento offline), que
> continua planejado para a lane 04.

## Evidência esperada

Cada execução grava, em `.artifacts/` (ignorado pelo Git):

- `preflight.json` — commit, branch, versões do Playwright/Chromium, ambiente
  sanitizado e checks executados;
- `e2e-evidence.json` e `e2e-evidence.md` — cenário, teste, resultado,
  duração, commit/ambiente e IDs de pedidos (`orderId`, `name`,
  `pos_reference`, total, `x_fiscal_status`), com CPF/CNPJ mascarados;
- `playwright-report/` e `test-results/` — relatório HTML e artefatos locais de
  falha (não versionar; revisar antes de compartilhar).

O aceite é o relatório com: cenário, resultado, commit, ambiente, IDs dos
pedidos de teste e evidência sanitizada. Nada de senha, cookie, token, corpo
HTTP bruto ou documento completo do cliente.

## O que fica pendente de runtime

- Executar `PDV-01`/`AUT-01` contra a base real e o middleware de homologação.
- Confirmar que o usuário provisionado consegue abrir/fechar o caixa e vender
  (permissões reais da base).
- Confirmar o retorno fiscal/autorização e o recibo definitivo; o baseline
  aceita ausência de retorno e registra o estado observado.
- Rodar a suíte duas vezes seguidas (AUT-01) e com a sessão expirada entre as
  execuções.
- Guardar o perfil do navegador com pedido pendente do bundle anterior para o
  PDV-09 antes da migração.
- A limpeza entre execuções (`ODOO_E2E_CLEANUP=1`) só apaga pedidos das
  fixtures criados por execuções anteriores no mesmo caixa; se a sessão
  anterior foi fechada, a remoção pelo runner pode ser bloqueada — registre e
  limpe pelo shell na base de teste.
- **Refinar o seletor do popup de CPF/CNPJ** (`enterConsumerDocument`): hoje é o
  genérico `.modal input.form-control`, ancorado no source do addon mas nunca
  visto em navegador. A primeira execução em DEV deve confirmar a
  classe/placeholder do popup fiscal (`cpf_input_popup.js`); se o popup passar a
  ter mais de um campo (ex.: seletor de tipo CPF/CNPJ), ajustar antes de reusar
  o helper nas lanes seguintes (PDV-02 em diante). O refino é dependente de
  runtime — não foi reescrito às cegas.
- **Confirmar o caminho do Numpad** (acréscimo/desconto e troco): o
  NumberPopup e a PaymentScreen não têm input; os helpers clicam nos botões do
  Numpad do core (desktop). A primeira execução deve confirmar `ui.isSmall`
  falso no viewport padrão e o texto do separador decimal.
- **Confirmar a aba Paid e a busca do TicketScreen** em contexto novo
  (PDV-07): o helper seleciona o filtro SYNCED, digita a referência e pressiona
  Enter. Se a lista paginar/ordenar de outra forma na base real, ajustar o
  recorte (o pedido recém-criado deve estar na primeira página).
- **Confirmar se o recibo fiscal bloqueia com o middleware parado.** O PDV-02
  verifica pedido pago + documento ANTES do cupom; se a tela de recibo não
  abrir depois dos 15s de `_awaitFiscalReturn` + timeout do webhook, o achado
  fica registrado pela falha do passo de cupom e pelo pedido anotado.
- **Documentos com zero à esquerda passam pela SEFAZ?** Se
  `ODOO_E2E_EXPECT_FISCAL_STATUS=autorizado` for usado, confirmar que o
  middleware de homologação aceita os documentos sintéticos
  `01234567890`/`01234567000195` (válidos por módulo 11, sem cliente
  provisionado).
- **Ordem dos patches do PDV (confirmada no run local):** o popup fiscal
  ("Deseja confirmar a venda?") pergunta ANTES da checagem de limite; a ordem
  efetiva das camadas de `validateOrder` não segue a ordem do manifesto.
  O PDV-08b responde "Não" (não fiscal) e só então espera o aviso de limite; a
  venda continua barrada e sem pedido no backend.
- **PDV-08c (corte em centavos) fica pendente de runtime.** Reproduzir o
  bloqueio de poeira de float exige um contato com dívida 22,99 e limite 23,00
  (commits 66e516f/2fe2406). O provisionamento não apaga débito real, então não
  há como montar esse saldo de forma idempotente pelo e2e; a fronteira está
  coberta pelo helper puro nos testes Node
  (`meu_modulo_fiscal/tests/test_auto_invoice_pay_later.js`, casos de
  arredondamento em centavos).
- **Saldo acumulado do `E2E-PRAZO` entre execuções.** Cada PDV-08a bem-sucedido
  posta uma fatura de R$ 10,00 no contato e o provisionamento não a apaga (é
  dado contábil real). O limite padrão (R$ 100,00) absorve várias execuções;
  quando o saldo consumir a folga, o preflight para antes da venda com
  `PRAZO_LIMIT_EXHAUSTED` e instrui a aumentar `ODOO_E2E_PRAZO_LIMIT` (e rodar o
  provisionamento) ou usar um parceiro sem histórico.

## Decisões desta lane

- **Empresa existente, não criada pelo script.** Criar empresa em Odoo exige
  plano de contas/diários e não pode ser validado nesta worktree; o script
  recusa país/moeda divergentes e completa só campos vazios.
- **Snapshot do destino do middleware via provisionamento.** O usuário POS não
  lê `ir.config_parameter` (ACL `base.group_system`); em vez de dar acesso
  global de configuração à conta de teste, o provisionamento grava o destino e
  o timestamp, e o preflight exige snapshot dentro da allowlist e da janela de
  validade. Rode o provisionamento após mudar o destino.
- **Impressão verificada no renderer + chamada de `window.print`.** O passo de
  impressão não depende de impressora física (aceite operacional fica para
  quando layout/driver mudarem).
- **Sem espera fixa nos helpers do PDV.** A busca de produto aguarda a grade
  refletir o filtro (contagem de cards) e a espera do pedido usa `expect.poll`
  (mesmo padrão de `waitForExpectedFiscalStatus`); o timeout é apenas teto.
- **Erro do runner sanitizado na evidência.** O campo `error` do
  `e2e-evidence.*` passa por máscara de CPF/CNPJ e remoção de URL/header de
  sessão antes de ser gravado, limitado a uma linha.
- **Locators user-facing primeiro.** Botões/itens nativos usam
  `getByRole`/`getByPlaceholder` (ex.: Sim/Não, Print Receipt, Search
  Orders...). CSS ancorado no source do core aparece só onde o componente Owl
  não publica ARIA (cards de meio de pagamento, `.total`, Numpad, filtro do
  TicketScreen) — sempre com o arquivo de origem citado no comentário.
- **PDV-02 tem documentos sintéticos próprios.** `ODOO_E2E_CPF_LEADING_ZERO` e
  `ODOO_E2E_CNPJ_LEADING_ZERO` (padrões válidos iniciados por `0`) provam que o
  zero à esquerda sobrevive ao popup → sync → ORM. Não são clientes
  provisionados; a limpeza opt-in inclui esses documentos no domínio fechado.
- **Pedido assertado antes do cupom nos cenários fiscais.** O PDV-02 espera o
  pedido pago no backend por documento + watermark de id (capturado antes da
  venda, sem depender de fuso) antes de aguardar a tela de recibo. Com
  middleware parado, a evidência da venda/ pedido pago fica registrada mesmo se
  a tela bloquear — hipótese a confirmar em DEV.
- **Reimpressão só na aba Paid.** O TicketScreen abre no filtro de ordens
  ativas; pedidos finalizados vêm de `search_paid_order_ids` quando o filtro
  SYNCED ("Paid") é escolhido. O helper seleciona esse filtro e busca pelo
  número do pedido, sem espera fixa.
- **PDV-07 usa contexto de navegador novo.** O contexto original é fechado e o
  novo recebe apenas o `storageState`; sem IndexedDB/sessionStorage, a
  reimpressão prova que os dados vêm do backend.
- **Contexto QA do projeto.** `e2e/.agents/qa-project-context.md` registra
  stack, ambientes, riscos, metas e convenções no formato da skill
  `qa-project-context` (skill `playwright-automation` do repo qa-skills).

# nfe-danfe-impressao — Botão Imprimir NF-e no form (DANFE via middleware)

Data: 16/12/2026 · Branch: `feat/nfe-danfe-impressao` (a partir de `dev` @ 8508355)

## Resumo

Botão **Imprimir NF-e** no header do form da `nfe.documento`, visível só
quando `nfe_middleware_documento_id` está preenchido (o recibo do Emitir).
Primeiro clique: `GET /api/odoo/nfe/{documento_id}/danfe` (mesma base URL
`meu_modulo_fiscal.middleware_url` e token `meu_modulo_fiscal.nfe_webhook_secret`
do webhook NF-e) → 200 `application/pdf` grava `ir.attachment` vinculado à
nota e abre em nova aba. Cliques repetidos REUSAM o anexo (zero HTTP).
Rejeitada mostra o motivo do middleware; demais respostas pedem nova
tentativa, para o operador, com mensagem de "tente novamente".

## Arquivos alterados

- `models/nfe_danfe.py` — NOVO: classificador puro do contrato (stdlib-only,
  sem importar o Odoo).
- `models/nfe_documento.py` — `nfe_imprimir_danfe` (público, RPC), helpers
  `_nfe_anexo_danfe`/`_nfe_nome_anexo_danfe`/`_nfe_abrir_pdf`/
  `_nfe_baixar_danfe`/`_nfe_anexar_danfe`; constante `NFE_DANFE_PATH`;
  `_nfe_config_webhook` extrai `_nfe_config_base` (mensagens de config
  single-source; comportamento idêntico).
- `views/nfe_documento_views.xml` — botão após Emitir, `btn-secondary`,
  `invisible="not nfe_middleware_documento_id"`, sem `confirm` (clique é
  de leitura).
- `models/res_config_settings.py` + `views/res_config_settings_views.xml` —
  help do `nfe_webhook_timeout` cobre o GET (reusa o MESMO timeout do POST).
- `tests/test_nfe_danfe.py` + `tests/__init__.py` — suíte Odoo (HTTP mockado).
- `.agents/tests/test_nfe_danfe_classificacao.py` — prova standalone sem Odoo.

## Contrato do GET (pro middleware implementar)

```
GET {middleware_url}/api/odoo/nfe/{documento_id}/danfe
Header: X-Webhook-Token: {meu_modulo_fiscal.nfe_webhook_secret}
```

Classificação do cliente (função pura `classificar_resposta_danfe`,
`models/nfe_danfe.py`; matriz provada em `.agents/tests/`):

| Resposta                          | Comportamento no Odoo                                        |
|-----------------------------------|--------------------------------------------------------------|
| 200 + `application/pdf` + corpo   | PDF anexado à nota (`DANFE {referencia}.pdf`) e aberto; reuso |
| 200 + pdf + corpo vazio           | erro "DANFE vazio", sem anexo                                |
| JSON `status: 'rejeitada'` + `motivo`/`erro` (qualquer HTTP) | `UserError` com o motivo; sem anexo |
| 1xx/2xx sem PDF (JSON 'processando', HTML) | "Aguarde alguns instantes e clique Imprimir NF-e de novo" |
| 404                               | documento não encontrado (triagem)                           |
| 401/403                           | token recusado (triagem)                                     |
| demais (429, 5xx)                 | mesma mensagem de nova tentativa                             |
| rede/timeout (RequestException)   | mesma mensagem de nova tentativa; estado intacto             |

O alias `erro` é aceito no lugar de `motivo` (tolerância; normativo é
`motivo`). Rejeitada vence o código HTTP: `{'status': 'rejeitada'}` em 500
mostra o motivo da SEFAZ.

## Decisões técnicas

1. **Reuso por nome de anexo** (`res_model=res_model`, `res_id`, `name="DANFE
   {name}.pdf"`): a referência da nota é imutável (sequência). Pedido
   explícito ("cliques repetidos reutilizam o mesmo anexo"). Recusa não grava
   anexo — só PDF pronto grava. NÃO há re-download (se a nota for refesa no
   middleware, o anexo ficaria velho): fora de escopo desta rodada.
2. **Classificador puro separado** (`nfe_danfe.py`, stdlib-only): a rota ainda
   não existe no middleware, e o contrato é a peça mutável — provável fora de
   servidor (15 casos PASS executados de verdade) e reimplementável lá sem
   arrastar `odoo`. Mesmo padrão do `fechamento_offline_core.js` (núcleo puro +
   cola fina). A cola (`_nfe_baixar_danfe`) fica magra: só HTTP + mensagens.
3. **Abertura via `/web/content/{id}`** (`act_url`, `target: 'new'`): Odoo 18
   roteia `addons/web/controllers/binary.py:66`; o anexo é lido pelo acesso ao
   registro vinculado (`ir.attachment.check` cobra `read` na NOTE —
   `ir_attachment.py:453-500`) — sem token/ad-hoc.
4. **Anexo criado com `sudo`** e `raw=` bytes (convenção 18,
   `upload_attachment`): o anexo é gravação de fluxo (mesma razão dos
   snapshots), e o read volta pelo item 3.
5. **`_nfe_config_base`** extraído de `_nfe_config_webhook` — as duas chamadas
   (POST do Emitir, GET do DANFE) compartilham mensagens de config fail-closed.
6. **Timeout reusado** (`nfe_webhook_timeout`, default 10s) — help atualizado.

## Testes rodados (worktree, sem Odoo/Postgres — regra AGENTS.md)

- `python3 .agents/tests/test_nfe_danfe_classificacao.py` → 15/15 PASS.
- `python3 -m py_compile` nos 5 arquivos Python tocados → OK.
- lxml nos 2 XML tocados → parse OK; prova estática do header (ordem dos
  botões, `invisible` correto, método público sem `_`, campo declarado no
  arch) → OK.
- Suíte Odoo `tests/test_nfe_danfe.py` (14 casos: guarda sem documento_id,
  200 pdf → anexo+abertura com URL/token/timeout, charset no Content-Type,
  corpo vazio, reuso sem HTTP, rejeitada com motivo/alias/genérico, 200 'processando'/202/429/500, 404, 401, timeout, fail-closed sem URL/token).

## Pendente de runtime (validação em DEV, quando o Marcelo pedir)

1. Suite completa com `-u meu_modulo_fiscal` (carrega o botão, view e testes).
2. Teste manual: nota enviada com recibo → botão aparece; com middleware
   SEM a rota → deve dar a mensagem de nova tentativa (não traceback).
3. Com a rota implementada: DANFE real abrindo em aba nova e reuso do anexo
   no segundo clique.

## Pontos de atenção pro reviewer

- Botão continua visível se a nota voltar a Rascunho por correção fiscal
  (documento_id permanece) — imprime o DANFE do que foi enviado, não da nota
  editada. Decisão: o gate solicitado é só `nfe_middleware_documento_id`.
- Status `rejeitada` vir do callback futuro: o GET do DANFE serve de leitura
  de status até o callback de rejeição existir (documento no middleware).
- `_nfe_corpo_resposta` (POST) reusada no GET — ValueError cobre
  JSONDecodeError do requests (subclasse de ValueError).

## Converge result

Nada restante: spec de 1 ticket fechado. Observação registrada (não mudou
código): anexo velho após reemissão/carta de correção no middleware.

---

# FIXES ROUND 1 — nfe-emitir-feedback (feedback do desfecho no clique Emitir)

Marcão (16/12): "esse botão não tá tendo um feedback legal". Pediu: clicar
Emitir → botão indisponível esperando a resposta → **se autorizada, toast
"foi autorizado e já disponível pra impressão"**; **se não, pop-up de erro
("deu erro na emissão, contate o suporte")**.

## Como fechou (sem tocar no middleware)

O POST do Emitir é RECIBO de fila (DEC do webhook). O desfecho chega depois
— então o frontend faz o POLLING do GET do DANFE (rota já na dev do
middleware, `c5a8dd7`): 200 pdf = autorizada; JSON `rejeitada` = recusa com
motivo; JSON 'processando' = continua esperando.

- **Mecânica core (verificada na árvore local):** `useViewButtons` →
  `executeButtonCallback` (`view_button_hook.js`) desabilita TODOS os botões
  do form enquanto `execute()` roda, e `afterExecuteAction`
  (`FormController.afterExecuteActionButton`, `form_controller.js:640`) roda
  DENTRO desse envoltório → o poll herda o travamento que o Marcelo pediu.
- **`nfe_observar_danfe`** (método público, RPC): NUNCA levanta — devolve
  {'ignorar'|'pronto'|'rejeitada'+motivo|'processando'|'indisponivel'}.
  'pronto' já anexa o PDF (reuso no botão Imprimir); recibo falho (state !=
  enviada) → 'ignorar' (o core já mostrou o erro do clique; sem ruído).
- **`_nfe_consultar_danfe`** extraída de `_nfe_baixar_danfe` (GET +
  classificação pura; RequestException propaga; mensagens do Imprimir
  NF-e inalteradas — suíte antiga verde).
- **`nfe_emitir_feedback.js`** (web.assets_backend): patch em
  `afterExecuteActionButton` com guarda `nfe_emitir` × `nfe.documento`;
  poll 15×2s; toast sucesso / `AlertDialog` ("Erro na emissão da NF-e",
  motivo + "Entre em contato com o suporte.") / aviso "em processamento";
  `this.model.load()` após o desfecho (botão Imprimir NF-e e grupo
  Middleware dependem do reload).

## Arquivos

- `models/nfe_documento.py` — `_nfe_consultar_danfe` + `nfe_observar_danfe`.
- `static/src/js/nfe_emitir_feedback.js` — NOVO + manifest assets_backend.
- `tests/test_nfe_danfe.py` — helpers p/ nível de módulo (nota_enviada/
  resposta_pdf/resposta_json/anexos_danfe) + base `NfeDanfeComum` + classe
  `TestNfeObservarDanfe` (7 casos). Suíte antiga: 14 casos intactos.
- `tests/test_nfe_emitir_feedback.js` — NOVO, contrato Node (26 casos).

## Rodados

- `node tests/test_nfe_emitir_feedback.js` → 26/26 PASS.
- `py_compile` (model, tests, manifest) + AST (método público RPC, zero
  referência morta a `resposta.` em `_nfe_baixar_danfe`).

## Pendente runtime

Suite com `-u` + teste manual do ciclo: Emitir → travado → toast/pop-up.
Com `NFE_ENVIAR=0` (kill-switch) o desfecho nunca chega → aviso "em
processamento" (comportamento correto; teste real exige NFE_ENVIAR=1).

## Pontos pro reviewer

- Poll de 30s mantém o cursor/botões travados — decisão do pedido (o
  operador espera o desfecho). Reversível: MAX_TENTATIVAS/INTERVALO_MS.
- 'ignorar' cobre 422/401/500 do POST (core já exibe; JS aborta) — o guard
  é server-side truth (`state == 'enviada'`), não estado stale do cliente.

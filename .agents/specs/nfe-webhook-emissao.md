# NF-e webhook: integração de emissão (lado Odoo)

**Branch:** `feat/api-nfe` · **Data:** 10/12/2026 · **Contrato fonte:** `.agents/specs/nfe-webhook-api-contrato.md` no repositório do middleware (`/Users/marceloC/Desktop/odoo-18.0/middleware/middleware-nfce`, branch `feat/nfe-emissao` — endpoint ainda NÃO em produção; integrar apontando pro middleware **TEST**).

## Problem Statement

O botão **Emitir** da `nfe.documento` era simulação de navegador (console.log do JSON, nada enviado). O middleware implementou o endpoint de recebimento NF-e (`POST /api/odoo/nfe`) e o módulo precisa transmitir server-side, tratar as respostas do contrato e bloquear notas fadadas a falhar na emissão.

## Solution

`nfe_emitir` faz `requests.post` com `X-Webhook-Token` próprio (timeout 10s). A resposta é **recibo de fila, não autorização** — 200 grava `enviada` + `documento_id`; `422 erro_fiscal` sobe a mensagem ao operador; `401/429/500`/rede mantêm a nota Validada para reenvio (idempotência por `nota.referencia`). A whitelist de tributos v1 bloqueia em **Validar NF-e**.

## Implementation Decisions

- **Base URL:** reuso do parâmetro `meu_modulo_fiscal.middleware_url` (MESMA do PDV — contrato §4.2); **token:** parâmetro NOVO `meu_modulo_fiscal.nfe_webhook_secret` (separado do secret do PDV; `0000` só em dev/TEST, produção string forte). Sem fallback de `os.environ` para NF-e — fail-closed.
- **Payload:** `_nfe_preparar_envio()` intocado — mesmo JSON da simulação 03/12 byte a byte, com os ajustes de 09/12 (UF sigla, `codigo_produto`, unidade por xmlid, `pagamento.forma=90`). Middleware confirmado tolerante (`NfeWebhookRequest` valida `pagamento.forma`/`unidade` como string livre).
- **Estado novo:** `enviada` + campos de recibo `nfe_middleware_documento_id`, `nfe_enviada_em` (escrita só via `sudo` nos métodos do fluxo — `CAMPOS_ORIGEM`).
- **Whitelist:** `CSOSN_EMISSAO_V1 = ('102','103','400')` e `CST_PISCOFINS_EMISSAO_V1 = '07'`; viram pendência do item em `_nfe_pendencias()` (nota não valida → não envelhece presa no middleware).
- **Edita fiscal nota enviada:** volta a Rascunho (referência preservada; reenvio posterior seguro por idempotência).
- **Simulação aposentada:** `nfe_emitir_simulacao.js` + teste node removidos (deprecada pelo próprio contrato §4.1).

## Testing Decisions

- HTTP sempre mockado nesta worktree (sem servidor rodando); comportamento do POST/respostas coberto por testes com `patch('requests.post')`; payload testado direto no builder.
- Suíte completa (428+) roda no tree principal com servidor — os seams não mudaram (`nfe_helper`, `nfe.config`).

## Out of Scope

- **Callback de retorno** (chave/número/protocolo/XML: `POST <odoo>/api/nfe/retorno`) — contrato a fechar quando a fase do emissor fechar (spec do middleware §4.4/§6).
- Deploy do middleware TEST (`ODOO_NFE_WEBHOOK_SECRET=0000` no Dokploy + `NFE_EMITENTE_CNPJ`) — infra, não código.

## ADRs

- **DEC-701:** token NF-e separado, `ir.config_parameter`, sem fallback env — falha explícita melhor que envio silencioso errado.
- **DEC-702:** whitelist vira pendência da validação (não do envio) — reusa o fluxo de pendências existente e impede "nota presa" o mais cedo possível do ciclo.
- **DEC-703:** recibo em estado próprio `enviada` + campos de recibo; sem número fiscal/fase SEFAZ no Odoo (middleware é dono da numeração).
- **DEC-704:** simulação removida no mesmo commit que entra o POST (código morto não sobrevive à troca de transporte; o payload segue testado no builder).

# Code Report: NF-e webhook (emissão de verdade no lugar da simulação)

**Branch:** `feat/api-nfe` · 10/12/2026 · Commits: `6736aff` (consolidação do stash 09/12), `7f2ca12` (integração), docs (este).

## Resumo

- **Base:** `feat/api-nfe` estava 16 dias atrás da dev e sem a fundação NF-e → fast-forward para `a4da808` (sem conflito; branch não tinha commit próprio). Stash `@{0}` do acesso (`On feat/acessos-quadro-visual: WIP NF-e...`) aplicado com sucesso e **commitado** (6736aff) como a consolidação que estava pendente desde 09/12. O stash **continua listado** (não dropado) — pode ser descartado se você confirmar que a consolidação já está em `feat/api-nfe`.
- **`nfe_emitir` real:** POST em `{middleware_url}/api/odoo/nfe` com `X-Webhook-Token: nfe_webhook_secret`, timeout `nfe_webhook_timeout` (default 10s). Payload é o mesmo dict de `_nfe_preparar_envio()` (03/12 + ajustes 09/12). Contrato de respostas completo implementado (200/ja_recebido/422 fiscal/422 estrutura/401/429/500/rede).
- **Recibo:** state `enviada` + `nfe_middleware_documento_id` + `nfe_enviada_em`; notificação `display_notification` lembra que o recibo não é autorização.
- **Whitelist v1:** pendência por item na `Validar NF-e` (CSOSN 102/103/400; PIS/COFINS 07) — nota fora da whitelist NÃO valida (não vira nota presa).
- **Settings:** `nfe_webhook_secret` + `nfe_webhook_timeout` no `res.config.settings` + view (bloco "Configuração Fiscal NF-e (modelo 55)").
- **Simulação aposentada:** `static/src/js/nfe_emitir_simulacao.js` e `tests/test_nfe_emitir_simulacao.js` removidos; asset saiu do manifest; `NFE_SIMULACAO_TAG` removido.

## Arquivos alterados

- `models/nfe_documento.py` — transmissão, recibo, whitelist, state `enviada`
- `models/res_config_settings.py` — token/timeout NF-e
- `views/nfe_documento_views.xml` — confirm real, statusbar, grupo Middleware, badge/filtro
- `views/res_config_settings_views.xml` — bloco NF-e 55
- `__manifest__.py`, `static/src/js/*` (remoção), `tests/test_nfe_emissao.py` (reescrita)

## Decisões técnicas

1. Fail-closed sem fallback de env para URL/token NF-e (PDV mantém o fallback histórico — toque ZERO em `pos_order.py`).
2. `erro_validacao` (422 estrutura) NÃO é mensagem pro operador: loga e pede triagem técnica; `erro_fiscal` vai direto no `UserError` (ex. "Emissor NF-e não configurado (NFE_EMITENTE_CNPJ ausente).").
3. Reenvio técnico (401/429/500/rede/timeout) nunca muda estado: a nota fica Validada e o botão continua clicável.
4. Nota `enviada` editada fiscalmente volta a rascunho; reenvio usa a MESMA `referencia` (idempotência do middleware garante sem duplicação).

## Testes

- Reescrita de `tests/test_nfe_emissao.py`: a era da simulação (action client/console) saiu; entrou contratos do POST (mock): feliz, ja_recebido, 422 fiscal/estrutura, 401/429/500, timeout, sem token, guardas pré-HTTP, whitelist, e o payload intacto via `_nfe_preparar_envio()`.
- Rodado AQUI: `py_compile` (modelo/settings/manifest/tests), XML bem-formado (2 views). **Não rodado:** suíte completa (worktree sem servidor) — rodar no tree principal com `-u meu_modulo_fiscal` antes do PR (comando do `odoo18-local-verify`).

## Pontos de atenção pro reviewer

1. `test_nfe_validacao.py`/`test_nfe_documento.py` podem ter asserções acopladas à simulação (não li um a um) — suíte completa é quem dirá.
2. Edição fiscal de nota `enviada` → rascunho → reemitir com mesma referência: o middleware responde `ja_recebido`, mas **não está claro se substitui o payload cru armazenado ou ignora** — abrir na fase do emissor (com o payload do item corrigido importa pra emissão real).
3. Sem fallback de env no lado NF-e: primeiro POST em ambiente novo pede os dois parâmetros explicitamente.
4. Nenhum segredo no código/logs; token nunca logado (payload logado só em `DEBUG`).
5. Branch NÃO pushada — push/PR só quando você pedir, depois do teste manual.

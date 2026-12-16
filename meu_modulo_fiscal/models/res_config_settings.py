from odoo import fields, models

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # I7: parâmetros do middleware lidos em runtime via ir.config_parameter.
    # Substituem o cache estático de os.environ do pos_order.py.
    middleware_url = fields.Char(
        string='URL do Middleware',
        config_parameter='meu_modulo_fiscal.middleware_url',
        help='URL base do Middleware Laravel (ex: http://127.0.0.1:8000). '
             'Lida em runtime via ir.config_parameter — não exige restart do Odoo.',
    )
    webhook_secret = fields.Char(
        string='Webhook Secret',
        config_parameter='meu_modulo_fiscal.webhook_secret',
        help='Shared secret enviado no header X-Webhook-Token. '
             'Deixe vazio se o middleware estiver em rede interna.',
    )
    # N10: timeout configurável do webhook (default 5s, valor histórico hardcoded)
    webhook_timeout = fields.Float(
        string='Timeout do Webhook (segundos)',
        config_parameter='meu_modulo_fiscal.webhook_timeout',
        default=5.0,
        help='Tempo máximo (em segundos) para aguardar resposta do Middleware '
             'ao despachar uma venda via webhook. Default: 5 segundos.',
    )

    # Contrato NF-e (09/12/2026): token do webhook NF-e é SEPARADO do secret
    # do PDV — o endpoint /api/odoo/nfe valida X-Webhook-Token próprio. A
    # base URL é a MESMA (middleware_url acima). Em dev/TEST o middleware
    # usa '0000'; em PRODUÇÃO sempre string forte. Nunca versionar valor real.
    nfe_webhook_secret = fields.Char(
        string='Token Webhook NF-e',
        config_parameter='meu_modulo_fiscal.nfe_webhook_secret',
        help='Token do header X-Webhook-Token do endpoint NF-e (/api/odoo/nfe). '
             'Separado do secret do PDV. Dev/TEST: "0000"; produção: string forte.',
    )
    # Timeout do POST NF-e (default 10s: a resposta é só o recibo de fila).
    nfe_webhook_timeout = fields.Float(
        string='Timeout Webhook NF-e (segundos)',
        config_parameter='meu_modulo_fiscal.nfe_webhook_timeout',
        default=10.0,
        help='Tempo máximo do POST da NF-e e também do GET do DANFE '
             '(botão Imprimir NF-e). Default: 10 segundos — a resposta do '
             'POST é apenas o recibo; a autorização SEFAZ acontece na fila.',
    )

"""Caixa do PDV (``pos.config``): série e maior número de contingência.

Fronteira da spec §2: o caixa guarda o high-water mark numérico da sua série
offline e o RPC que o PDV consulta antes de emitir em contingência. O cálculo
e o RPC existentes são os mesmos — só mudaram de arquivo.
"""

import logging

from odoo import fields, models

_logger = logging.getLogger(__name__)


class PosConfig(models.Model):
    """Extensão do pos.config para persistir o contador de contingência (DEC-011)."""
    _inherit = 'pos.config'


    x_contingencia_ultimo_numero = fields.Integer(
        string='Último Nº Contingência',
        default=0,
        help='High-water mark: maior número de NFC-e emitido em contingência '
             'nesta série. Atualizado automaticamente a cada sync de venda offline. '
             'Nunca decrementar manualmente.'
    )

    def _get_max_numero_contingencia(self, serie):
        """
        Helper compartilhado (I6) que devolve o maior número de NFC-e emitido
        em contingência para uma série, cruzando duas fontes:

          1. High-water mark persistido no pos.config (x_contingencia_ultimo_numero)
          2. Scan de segurança nos pos.order da série (captura updates feitos pelo
             callback do middleware que não passam pelo create/write do POS)

        Se o scan achar um número maior que o HWM, o HWM é corrigido em-place.

        Args:
            serie (str): série de contingência (ex: "700" + config_id).

        Returns:
            tuple[int, int, int]: (resultado, hwm, scan) — resultado=max(hwm, scan).
                Devolve hwm e scan separadamente para logging detalhado nos callers.
        """
        self.ensure_one()
        # Fonte primária: high-water mark do pos.config (atualizado a cada sync)
        hwm = self.x_contingencia_ultimo_numero or 0

        # Fonte secundária: scan do pos.order (captura updates feitos pelo callback
        # do middleware que não passam pelo create/write do POS)
        pedidos = self.env['pos.order'].sudo().search(
            [('x_fiscal_serie', '=', serie)],
            order='id desc',
            limit=50
        )
        scan = 0
        for pedido in pedidos:
            try:
                n = int(pedido.x_fiscal_numero or 0)
                if n > scan:
                    scan = n
            except (ValueError, TypeError):
                continue

        resultado = max(hwm, scan)

        # Corrige drift se o scan achou número maior que o high-water mark
        if resultado > hwm:
            self.sudo().write({'x_contingencia_ultimo_numero': resultado})

        return resultado, hwm, scan

    def get_ultimo_numero_contingencia(self):
        """
        RPC público para o JS consultar o contador atualizado em tempo real.
        Chamado antes de cada emissão offline como última linha de defesa
        contra duplicidade de numeração.

        Returns:
            int: Maior número já emitido para a série deste caixa.
        """
        self.ensure_one()
        # Série de contingência OFFLINE: 700 + ID do caixa (separada da série online 600+ID)
        # DEC-012: séries online (6xx) e offline (7xx) são namespaces distintos
        serie = str(700 + self.id)

        # I6: scan delegado ao helper compartilhado _get_max_numero_contingencia
        resultado, hwm, scan = self._get_max_numero_contingencia(serie)

        _logger.info(
            '[CONTINGENCIA-RPC] config_id=%d | série=%s | hwm=%d | scan=%d | resultado=%d',
            self.id, serie, hwm, scan, resultado
        )
        return resultado

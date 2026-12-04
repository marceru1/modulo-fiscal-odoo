# -*- coding: utf-8 -*-
"""Guarda comum aos modelos dos painéis de acessos.

Os modelos do painel (catálogo, perfis, vínculos e histórico) não são
administrados por grupo nativo apenas: a autorização é a conta de
administração técnica. Concentrar a checagem em ``_check_access`` cobre
leitura, escrita, criação e exclusão — inclusive chamadas RPC diretas —
porque ``check_access``, ``has_access`` e ``_filtered_access`` passam por
esse ponto único (odoo/models.py). Não intercepta o ORM de outros modelos
(DEC-002).
"""

from odoo import models


class AcessosPainelMixin(models.AbstractModel):
    _name = 'acessos.painel.mixin'
    _description = 'Guarda dos modelos do painel de acessos'

    def _check_access(self, operation):
        self.env['acessos.servico']._exigir_administracao_acessos()
        return super()._check_access(operation)

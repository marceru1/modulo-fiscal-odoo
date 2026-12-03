# -*- coding: utf-8 -*-
"""Guarda comum aos modelos dos painéis de acessos.

Os modelos do painel (catálogo, perfis, vínculos e histórico) não são
administrados por grupo nativo apenas: a autorização é a conta de
administração técnica. Concentrar a checagem em ``check_access`` cobre
leitura, escrita, criação e exclusão — inclusive chamadas RPC diretas —
sem interceptar o ORM de outros modelos (DEC-002).
"""

from odoo import models


class AcessosPainelMixin(models.AbstractModel):
    _name = 'acessos.painel.mixin'
    _description = 'Guarda dos modelos do painel de acessos'

    def check_access(self, operation):
        self.env['acessos.servico']._exigir_administracao_acessos()
        return super().check_access(operation)

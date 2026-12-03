# -*- coding: utf-8 -*-
"""Visibilidade do menu Acessos por conta de administração técnica.

O menu já é restrito ao grupo nativo ``base.group_system`` (defesa em
profundidade). Esse grupo, porém, também alcança administradores funcionais
que NÃO são a conta técnica. Aqui a árvore do menu é removida para eles — sem
tocar em nenhum outro menu e sem interceptar o ORM.
"""

from odoo import models


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    def _filter_visible_menus(self):
        menus = super()._filter_visible_menus()
        raiz = self.env.ref(
            'meu_modulo_fiscal.menu_acessos_root', raise_if_not_found=False
        )
        if not raiz or self.env['acessos.servico']._eh_conta_tecnica():
            return menus

        # parent_path termina com o próprio id ('432/' na raiz, '432/433/'
        # no filho): o prefixo identifica a subárvore inteira do menu Acessos.
        prefixo = raiz.parent_path or f"{raiz.id}/"
        return menus.filtered(
            lambda menu: not (menu.parent_path or '').startswith(prefixo)
        )

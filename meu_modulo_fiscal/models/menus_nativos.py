# -*- coding: utf-8 -*-
"""Restauração dos grupos NATIVOS dos menus-raiz tocados pela gestão de acessos.

PIVOT 12/12: `views/acessos_menus.xml` fazia `replace (6)` para
`base.group_system` em 10 menus-raiz de outros módulos. Remover o xmlid NÃO
restaura o m2m — o Odoo não limpa campo omitido no upgrade. Este model é a
fonte única do mapa nativo e da restauração, usada por:

- `data/restaurar_menus_nativos.xml` (roda a cada `-u`, idempotente);
- `scripts/restaurar_menus_nativos.py` (prova/recuperação via shell).

Os menus de módulos OPCIONAIS são resolvidos com `raise_if_not_found=False`:
o módulo não depende mais de sale/hr/calendar/project_todo/
spreadsheet_dashboard/utm (essas depends existiam só por causa do
acessos_menus.xml). O `-i` em base limpa não pode crashar por xmlid ausente.

Fonte dos grupos nativos: os data files dos módulos donos
(`account/views/account_menuitem.xml`, `hr/views/hr_views.xml`,
`calendar/views/calendar_views.xml`, `mail/views/mail_menus.xml`,
`utm/views/utm_menus.xml`, `odoo/addons/base/views/base_menus.xml`).
Menus sem `groups` no módulo dono ficam com groups_id vazio.
"""

from odoo import api, models


class MenusNativos(models.AbstractModel):
    _name = 'menus.nativos'
    _description = 'Restauração dos grupos nativos dos menus-raiz'

    # (menu xmlid, grupos nativos). Tupla vazia = menu nativo sem grupos.
    MENUS = (
        ('account.menu_finance', (
            'account.group_account_readonly',
            'account.group_account_invoice',
        )),
        ('sale.sale_menu_root', ()),
        ('hr.menu_hr_root', (
            'hr.group_hr_manager',
            'hr.group_hr_user',
            'base.group_user',
        )),
        ('calendar.mail_menu_calendar', ('base.group_user',)),
        ('mail.menu_root_discuss', ('base.group_user',)),
        ('project_todo.menu_todo_todos', ()),
        ('spreadsheet_dashboard.spreadsheet_dashboard_menu_root', ()),
        ('utm.menu_link_tracker_root', ('base.group_no_one',)),
        ('base.menu_management', ('base.group_system',)),
        ('base.menu_tests', ()),
    )

    @api.model
    def mapa(self):
        """Mapa declarativo: [(menu xmlid, (grupos nativos xmlids)), ...]."""
        return self.MENUS

    @api.model
    def _grupos_nativos(self, grupos_xmlids):
        grupos = self.env['res.groups']
        for xmlid in grupos_xmlids:
            grupo = self.env.ref(xmlid, raise_if_not_found=False)
            if grupo:
                grupos |= grupo
        return grupos

    @api.model
    def restaurar(self, dry_run=False):
        """Restaura o ``groups_id`` nativo de cada menu-raiz existente.

        Idempotente. Retorna uma lista de dicts com o estado antes/depois
        (nomes de grupos), a flag ``alterado`` e ``ausente`` (módulo dono não
        instalado). É a prova usada pelo script e pelos testes.
        """
        resultado = []
        for menu_xmlid, grupos_xmlids in self.mapa():
            menu = self.env.ref(menu_xmlid, raise_if_not_found=False)
            if not menu:
                resultado.append({
                    'menu': menu_xmlid,
                    'antes': (), 'depois': (), 'alterado': False,
                    'ausente': True,
                })
                continue
            nativos = self._grupos_nativos(grupos_xmlids)
            antes = tuple(sorted(menu.groups_id.mapped('name')))
            alterado = set(menu.groups_id.ids) != set(nativos.ids)
            if alterado and not dry_run:
                menu.groups_id = [(6, 0, nativos.ids)]
            depois = tuple(sorted(nativos.mapped('name'))) if alterado else antes
            resultado.append({
                'menu': menu_xmlid,
                'antes': antes,
                'depois': depois,
                'alterado': alterado,
                'ausente': False,
            })
        return resultado

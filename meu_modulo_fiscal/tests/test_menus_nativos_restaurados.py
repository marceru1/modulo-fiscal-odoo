# -*- coding: utf-8 -*-
"""Os 10 menus-raiz voltam ao ``groups_id`` NATIVO (pivot 12/12).

Prova o `data/restaurar_menus_nativos.xml` + `models/menus_nativos.py`.
Remover `views/acessos_menus.xml` NÃO desfaz o m2m: o replace para
``base.group_system`` aplicado em 10/12 fica no banco até uma escrita
explícita. O mapa abaixo vem dos data files dos módulos DONOS
(account/hr/calendar/mail/utm/base), independente da implementação.

Menus de módulos não instalados são ignorados — o módulo deixou de depender
deles no mesmo pivot.
"""

from odoo.tests import TransactionCase

# (menu xmlid, grupos nativos xmlids). Tupla vazia = nativo sem grupos.
NATIVO = (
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

MENUS_NFE = ('menu_nfe_root', 'menu_nfe_notas', 'menu_nfe_config')


class TestMenusNativosRestaurados(TransactionCase):
    def _ref(self, xmlid):
        return self.env.ref(xmlid, raise_if_not_found=False)

    def _ids_esperados(self, grupos_xmlids):
        grupos = self.env['res.groups']
        for xmlid in grupos_xmlids:
            registro = self._ref(xmlid)
            if registro:
                grupos |= registro
        return set(grupos.ids)

    def test_menus_existentes_estao_no_estado_nativo(self):
        # base sempre existe: o mapa não pode passar por vacuidade.
        self.assertTrue(self._ref('base.menu_management'))
        for menu_xmlid, grupos in NATIVO:
            menu = self._ref(menu_xmlid)
            if not menu:
                continue
            with self.subTest(menu=menu_xmlid):
                self.assertEqual(
                    set(menu.groups_id.ids),
                    self._ids_esperados(grupos),
                    '%s deveria estar no groups_id nativo' % menu_xmlid,
                )

    def test_restauracao_desfaz_replace_de_group_system(self):
        grupo_system = self.env.ref('base.group_system')
        alvos = self.env['ir.ui.menu']
        for menu_xmlid, _grupos in NATIVO:
            menu = self._ref(menu_xmlid)
            if menu:
                alvos |= menu
        # Estado que o acessos_menus.xml deixou no upgrade de 10/12.
        alvos.write({'groups_id': [(6, 0, grupo_system.ids)]})
        self.assertTrue(alvos)

        self.env['menus.nativos'].restaurar()

        for menu_xmlid, grupos in NATIVO:
            menu = self._ref(menu_xmlid)
            if not menu:
                continue
            with self.subTest(menu=menu_xmlid):
                self.assertEqual(
                    set(menu.groups_id.ids),
                    self._ids_esperados(grupos),
                    '%s não foi restaurado' % menu_xmlid,
                )

    def test_restauracao_idempotente(self):
        self.env['menus.nativos'].restaurar()
        linhas = self.env['menus.nativos'].restaurar()
        self.assertFalse(
            [linha for linha in linhas if linha['alterado']],
            'segunda execução não pode achar menu fora do estado nativo',
        )

    def test_menus_da_nfe_sem_grupo_proprio(self):
        for nome in MENUS_NFE:
            with self.subTest(menu=nome):
                self.assertFalse(
                    self.env.ref('meu_modulo_fiscal.' + nome).groups_id,
                    '%s não pode ter grupo próprio' % nome,
                )

    def test_painel_de_acessos_removido(self):
        self.assertFalse(self._ref('meu_modulo_fiscal.menu_acessos_root'))

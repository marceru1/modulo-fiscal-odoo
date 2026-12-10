# -*- coding: utf-8 -*-
"""Contatos: bloqueio PADRÃO de Empresa + exceção "Fornecedores".

Semântica do motor (``odoo/addons/base/models/ir_rule.py:_compute_domain``):
regras de grupo são OR entre si e AND com as globais. O bloqueio é
NON-GLOBAL em ``base.group_user``; a exceção é NON-GLOBAL em
``grupo_ver_fornecedores``. Nunca globalizar o bloqueio — global é AND e
mataria a exceção.

Seam: o motor NATIVO de ACL/record rules no ORM real, com ``with_user``.
O core não tem ACL de "fornecedor"; a distinção confiável do cadastro é
``res.partner.is_company`` (Empresa × Indivíduo) e fornecedores nascem Empresa.
"""

from odoo.tests import TransactionCase

# Menus-raiz que devem exigir base.group_system (acessos_menus.xml).
MENUS_GROUP_SYSTEM = (
    'account.menu_finance',
    'sale.sale_menu_root',
    'hr.menu_hr_root',
    'calendar.mail_menu_calendar',
    'mail.menu_root_discuss',
    'project_todo.menu_todo_todos',
    'spreadsheet_dashboard.spreadsheet_dashboard_menu_root',
    'utm.menu_link_tracker_root',
    'base.menu_management',
    'base.menu_tests',
)


class TestAcessoContatosRestritos(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_system = cls.env.ref('base.group_system')
        cls.grupo_ver = cls.env.ref(
            'meu_modulo_fiscal.grupo_ver_fornecedores'
        )

        cls.empresa = cls.env['res.partner'].create({
            'name': 'Fornecedor Empresa Teste',
            'is_company': True,
        })
        cls.individuo = cls.env['res.partner'].create({
            'name': 'Cliente Indivíduo Teste',
            'is_company': False,
        })

        def novo_usuario(login, grupos):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'groups_id': [(6, 0, [grupo.id for grupo in grupos])],
                'company_id': cls.env.company.id,
                'company_ids': [(6, 0, [cls.env.company.id])],
            })

        # Interno sem a exceção: bloqueado por padrão.
        cls.sem_excecao = novo_usuario(
            'contatos_sem_excecao', [cls.grupo_user]
        )
        # Interno com a exceção: vê Empresa e Indivíduo.
        cls.com_excecao = novo_usuario(
            'contatos_com_excecao', [cls.grupo_user, cls.grupo_ver]
        )
        # Admin padrão (group_system + group_user) SEM a exceção: também
        # bloqueado — "ninguém" vê Empresa por padrão.
        cls.ceo = novo_usuario(
            'contatos_ceo_padrao', [cls.grupo_system, cls.grupo_user]
        )

    def _buscar(self, usuario):
        return self.env['res.partner'].with_user(usuario).search([
            ('id', 'in', [self.empresa.id, self.individuo.id]),
        ])

    # ── Bloqueio padrão (sem a exceção) ─────────────────────────────────────
    def test_sem_excecao_ve_individuo(self):
        self.assertIn(self.individuo, self._buscar(self.sem_excecao))

    def test_sem_excecao_nao_ve_empresa(self):
        self.assertNotIn(self.empresa, self._buscar(self.sem_excecao))

    # ── Exceção "Fornecedores" ──────────────────────────────────────────────
    def test_com_excecao_ve_individuo(self):
        self.assertIn(self.individuo, self._buscar(self.com_excecao))

    def test_com_excecao_ve_empresa(self):
        self.assertIn(self.empresa, self._buscar(self.com_excecao))

    # ── O default vale para todo interno (inclusive admin sem exceção) ──────
    def test_ceo_padrao_nao_ve_empresa(self):
        self.assertNotIn(self.empresa, self._buscar(self.ceo))

    # ── Grupo e regras ──────────────────────────────────────────────────────
    def test_grupo_excecao_sem_heranca(self):
        self.assertFalse(self.grupo_ver.implied_ids)

    def test_bloqueio_e_de_grupo_e_nao_global(self):
        regra = self.env.ref(
            'meu_modulo_fiscal.rule_contatos_bloqueio_padrao'
        )
        # Tem grupo = não global; global (AND) mataria a exceção.
        self.assertEqual(regra.groups, self.grupo_user)
        self.assertIn('is_company', regra.domain_force)
        self.assertIn('False', regra.domain_force)

    def test_excecao_e_de_grupo_e_nao_global(self):
        regra = self.env.ref(
            'meu_modulo_fiscal.rule_contatos_ver_fornecedores'
        )
        self.assertEqual(regra.groups, self.grupo_ver)
        self.assertIn('id', regra.domain_force)

    # ── Seed do painel ──────────────────────────────────────────────────────
    def test_perfil_seed_fornecedores(self):
        perfil = self.env.ref('meu_modulo_fiscal.perfil_fornecedores')
        self.assertEqual(perfil.name, 'Fornecedores')
        self.assertLessEqual(len(perfil.name), 60)
        self.assertEqual(perfil.groups_ids, self.grupo_ver)
        self.assertEqual(len(perfil.groups_ids), 1)

    # ── Menus ────────────────────────────────────────────────────────────────
    def test_menus_raiz_atras_de_group_system(self):
        for xmlid in MENUS_GROUP_SYSTEM:
            with self.subTest(menu=xmlid):
                menu = self.env.ref(xmlid)
                # Replace (6): estado final é SOMENTE base.group_system.
                self.assertEqual(
                    menu.groups_id, self.grupo_system,
                    '%s deveria exigir SOMENTE base.group_system' % xmlid,
                )

    def test_contatos_continua_aberto(self):
        # Operador precisa achar cliente para a venda a prazo. O app Contacts
        # é interface opcional (o módulo não depende dele): sem o app instalado
        # o menu não existe e a asserção não se aplica.
        contacts_instalado = self.env['ir.module.module'].sudo().search_count(
            [('name', '=', 'contacts'), ('state', '=', 'installed')]
        )
        if not contacts_instalado:
            self.skipTest('módulo contacts não instalado neste banco de teste')
        contatos = self.env.ref('contacts.menu_contacts')
        self.assertNotIn(self.grupo_system, contatos.groups_id)

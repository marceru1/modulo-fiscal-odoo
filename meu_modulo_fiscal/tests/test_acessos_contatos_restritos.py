# -*- coding: utf-8 -*-
"""Contatos restritos: grupo + record rule por ``is_company``.

Seam: o motor NATIVO de ACL/record rules no ORM real, com ``with_user``. A
regra NÃO é global — só incide sobre quem recebe o grupo restritivo. O core
não tem ACL de "fornecedor"; a distinção confiável do cadastro é
``res.partner.is_company`` (Empresa × Indivíduo) e fornecedores nascem Empresa.
"""

from odoo.tests import TransactionCase

# Menus-raiz que devem passar a exigir base.group_system (acessos_menus.xml).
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
        cls.grupo_restrito = cls.env.ref(
            'meu_modulo_fiscal.grupo_contatos_restritos'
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

        cls.restrito = novo_usuario(
            'contatos_restritos', [cls.grupo_user, cls.grupo_restrito]
        )
        cls.sem_restricao = novo_usuario(
            'contatos_sem_restricao', [cls.grupo_user]
        )
        cls.ceo = novo_usuario('contatos_ceo', [cls.grupo_system])

    def _buscar(self, usuario):
        return self.env['res.partner'].with_user(usuario).search([
            ('id', 'in', [self.empresa.id, self.individuo.id]),
        ])

    # ── Record rule: quem tem o grupo só enxerga Indivíduo ───────────────────
    def test_com_grupo_le_individuo(self):
        self.assertIn(self.individuo, self._buscar(self.restrito))

    def test_com_grupo_nao_ve_empresa(self):
        self.assertNotIn(self.empresa, self._buscar(self.restrito))

    def test_sem_grupo_ve_individuo_e_empresa(self):
        parceiros = self._buscar(self.sem_restricao)
        self.assertIn(self.individuo, parceiros)
        self.assertIn(self.empresa, parceiros)

    def test_ceo_sem_grupo_ve_empresa(self):
        self.assertIn(self.empresa, self._buscar(self.ceo))

    # ── Grupo e regra ────────────────────────────────────────────────────────
    def test_grupo_sem_heranca(self):
        # Sem implied_ids: as permissões continuam vindo do grupo nativo já
        # existente (group_user); o grupo só RESTRINGE via record rule.
        self.assertFalse(self.grupo_restrito.implied_ids)

    def test_regra_e_de_grupo_e_nao_global(self):
        regra = self.env.ref('meu_modulo_fiscal.rule_contatos_restritos')
        self.assertEqual(regra.groups, self.grupo_restrito)
        self.assertIn('is_company', regra.domain_force)
        self.assertIn('False', regra.domain_force)

    # ── Seed do painel ───────────────────────────────────────────────────────
    def test_perfil_seed_contem_apenas_o_grupo_restritivo(self):
        perfil = self.env.ref(
            'meu_modulo_fiscal.perfil_contatos_sem_empresas'
        )
        self.assertLessEqual(len(perfil.name), 60)
        self.assertEqual(perfil.groups_ids, self.grupo_restrito)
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
        # Operador precisa achar cliente para a venda a prazo.
        contatos = self.env.ref('contacts.menu_contacts')
        self.assertNotIn(self.grupo_system, contatos.groups_id)

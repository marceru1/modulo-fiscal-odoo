# -*- coding: utf-8 -*-
"""Contatos: sigilo por marca explícita de fornecedor restrito (ticket 02).

Substitui o bloqueio por ``is_company`` (10/12) pelo bloqueio da marca
efetiva ``x_restrito_efetivo``. Semântica do motor
(``odoo/addons/base/models/ir_rule.py:_compute_domain``): regras de grupo são
OR entre si e AND com as globais. O bloqueio é NON-GLOBAL em
``base.group_user``; a exceção é NON-GLOBAL em ``grupo_fornecedores_sigilosos``.
Nunca globalizar o bloqueio — global é AND e mataria a exceção.

Seam: o motor NATIVO de ACL/record rules no ORM real, com ``with_user``.
A marca é explícita; a herança para representantes/endereços é coberta no
teste do ticket 01.
"""

from odoo.exceptions import AccessError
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
        cls.grupo_sigilo = cls.env.ref(
            'meu_modulo_fiscal.grupo_fornecedores_sigilosos'
        )

        # Contatos comuns (não sigilosos) — a virada libera Empresa comum.
        cls.empresa_livre = cls.env['res.partner'].create({
            'name': 'Cliente PJ Comum Teste',
            'is_company': True,
        })
        cls.individuo = cls.env['res.partner'].create({
            'name': 'Cliente Indivíduo Teste',
            'is_company': False,
        })
        # Fornecedores restritos (criados como superusuário: a guarda passa).
        cls.restrito_empresa = cls.env['res.partner'].create({
            'name': 'Fornecedor Sigiloso Empresa Teste',
            'is_company': True,
            'x_fornecedor_restrito': True,
        })
        cls.restrito_individuo = cls.env['res.partner'].create({
            'name': 'Fornecedor Sigiloso Indivíduo Teste',
            'is_company': False,
            'x_fornecedor_restrito': True,
        })
        # Representante e endereço: restritos SÓ pela cadeia.
        cls.representante = cls.env['res.partner'].create({
            'name': 'Representante Sigiloso Teste',
            'is_company': False,
            'parent_id': cls.restrito_empresa.id,
        })
        cls.endereco = cls.env['res.partner'].create({
            'name': 'Endereço Sigiloso Teste',
            'is_company': False,
            'parent_id': cls.representante.id,
        })
        cls.todos = (
            cls.empresa_livre | cls.individuo | cls.restrito_empresa
            | cls.restrito_individuo | cls.representante | cls.endereco
        )

        def novo_usuario(login, grupos):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'groups_id': [(6, 0, [grupo.id for grupo in grupos])],
                'company_id': cls.env.company.id,
                'company_ids': [(6, 0, [cls.env.company.id])],
            })

        # Interno sem a permissão: bloqueado para restritos.
        cls.sem_permissao = novo_usuario(
            'contatos_sem_permissao', [cls.grupo_user]
        )
        # Interno com a permissão: vê tudo.
        cls.com_permissao = novo_usuario(
            'contatos_com_permissao', [cls.grupo_user, cls.grupo_sigilo]
        )
        # Admin funcional SEM a permissão: também bloqueado.
        cls.admin_sem_permissao = novo_usuario(
            'contatos_admin_sem_permissao',
            [cls.grupo_system, cls.grupo_user],
        )

    def _buscar(self, usuario):
        return self.env['res.partner'].with_user(usuario).search([
            ('id', 'in', self.todos.ids),
        ])

    # ── Bloqueio padrão (sem a permissão) ───────────────────────────────────
    def test_sem_permissao_ve_contatos_comuns(self):
        visiveis = self._buscar(self.sem_permissao)
        self.assertIn(self.empresa_livre, visiveis)
        self.assertIn(self.individuo, visiveis)

    def test_sem_permissao_nao_ve_restritos(self):
        visiveis = self._buscar(self.sem_permissao)
        self.assertNotIn(self.restrito_empresa, visiveis)
        self.assertNotIn(self.restrito_individuo, visiveis)

    def test_sem_permissao_nao_ve_cadeia_restrita(self):
        visiveis = self._buscar(self.sem_permissao)
        self.assertNotIn(self.representante, visiveis)
        self.assertNotIn(self.endereco, visiveis)

    # ── Exceção ──────────────────────────────────────────────────────────────
    def test_com_permissao_ve_tudo(self):
        visiveis = self._buscar(self.com_permissao)
        for parceiro in self.todos:
            with self.subTest(parceiro=parceiro.name):
                self.assertIn(parceiro, visiveis)

    # ── O default vale para todo interno (inclusive admin sem permissão) ─────
    def test_admin_sem_permissao_nao_ve_restrito(self):
        visiveis = self._buscar(self.admin_sem_permissao)
        self.assertIn(self.empresa_livre, visiveis)
        self.assertNotIn(self.restrito_empresa, visiveis)

    # ── Escrita e criação também são recusadas no servidor ───────────────────
    def test_sem_permissao_nao_escreve_restrito(self):
        with self.assertRaises(AccessError):
            self.restrito_empresa.with_user(self.sem_permissao).write({
                'name': 'Tentativa de alteração',
            })

    def test_sem_permissao_nao_cria_restrito(self):
        with self.assertRaises(AccessError):
            self.env['res.partner'].with_user(self.sem_permissao).create({
                'name': 'Fornecedor Proibido',
                'x_fornecedor_restrito': True,
            })

    # ── Regras: non-global e o campo certo ───────────────────────────────────
    def test_bloqueio_e_de_grupo_e_nao_global(self):
        regra = self.env.ref(
            'meu_modulo_fiscal.rule_fornecedor_sigilo_padrao'
        )
        # Tem grupo = não global; global (AND) mataria a exceção.
        self.assertEqual(regra.groups, self.grupo_user)
        self.assertIn('x_restrito_efetivo', regra.domain_force)
        self.assertIn('False', regra.domain_force)

    def test_excecao_e_de_grupo_e_nao_global(self):
        regra = self.env.ref(
            'meu_modulo_fiscal.rule_fornecedor_sigilo_excecao'
        )
        self.assertEqual(regra.groups, self.grupo_sigilo)
        self.assertIn('id', regra.domain_force)

    def test_modelo_antigo_removido(self):
        for xmlid in (
            'rule_contatos_bloqueio_padrao',
            'rule_contatos_ver_fornecedores',
            'grupo_ver_fornecedores',
        ):
            with self.subTest(xmlid=xmlid):
                self.assertFalse(
                    self.env.ref(
                        'meu_modulo_fiscal.' + xmlid,
                        raise_if_not_found=False,
                    ),
                    '%s não deveria existir no modelo novo' % xmlid,
                )

    def test_grupo_permissao_sem_heranca(self):
        self.assertFalse(self.grupo_sigilo.implied_ids)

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

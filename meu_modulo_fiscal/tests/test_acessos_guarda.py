# -*- coding: utf-8 -*-
"""Guarda de administração dos painéis de acessos (ticket 01).

Seam: métodos públicos de ``acessos.servico`` exercitados no ORM real com
``with_user``, e a visibilidade de menu calculada pelo próprio Odoo
(``ir.ui.menu._visible_menu_ids``). O motor de segurança nativo não é
simulado: os usuários de teste têm grupos nativos reais.
"""

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase

from ..models.acessos_servico import PARAM_CONTAS_TECNICAS


class TestAcessosGuarda(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_system = cls.env.ref('base.group_system')
        cls.grupo_user = cls.env.ref('base.group_user')

        # Conta de administração técnica: grupo nativo de configurações E
        # login listado no parâmetro. É o administrador autorizado da feature.
        cls.tecnico = cls.env['res.users'].create({
            'name': 'Técnico Acessos',
            'login': 'acessos_tecnico',
            'groups_id': [(6, 0, [cls.grupo_system.id])],
            'company_ids': [(6, 0, [cls.env.company.id])],
        })
        # Admin funcional: tem o grupo nativo mas NÃO é a conta técnica.
        cls.funcional = cls.env['res.users'].create({
            'name': 'Admin Funcional Acessos',
            'login': 'acessos_funcional',
            'groups_id': [(6, 0, [cls.grupo_system.id])],
            'company_ids': [(6, 0, [cls.env.company.id])],
        })
        # Usuário comum: nem grupo nativo de configurações.
        cls.comum = cls.env['res.users'].create({
            'name': 'Usuário Comum Acessos',
            'login': 'acessos_comum',
            'groups_id': [(6, 0, [cls.grupo_user.id])],
            'company_ids': [(6, 0, [cls.env.company.id])],
        })

        cls.env['ir.config_parameter'].sudo().set_param(
            PARAM_CONTAS_TECNICAS, 'acessos_tecnico'
        )

    def tearDown(self):
        self.env['ir.config_parameter'].sudo().set_param(PARAM_CONTAS_TECNICAS, False)
        super().tearDown()

    # ── Guarda no servidor ───────────────────────────────────────────────────
    def test_conta_tecnica_adminstra(self):
        self.env['acessos.servico'].with_user(self.tecnico)._exigir_administracao_acessos()
        pessoas = self.env['acessos.servico'].with_user(self.tecnico).listar_pessoas()
        self.assertTrue(pessoas)

    def test_superusuario_sempre_autorizado(self):
        # env.su (upgrade/CLI) não é barrado pela lista de logins.
        self.env['acessos.servico'].sudo()._exigir_administracao_acessos()

    def test_admin_funcional_recusado_por_chamada_direta(self):
        servico = self.env['acessos.servico'].with_user(self.funcional)
        with self.assertRaises(AccessError):
            servico._exigir_administracao_acessos()
        with self.assertRaises(AccessError):
            servico.listar_pessoas()

    def test_usuario_comum_recusado_por_chamada_direta(self):
        servico = self.env['acessos.servico'].with_user(self.comum)
        with self.assertRaises(AccessError):
            servico._exigir_administracao_acessos()

    def test_parametro_vazio_falha_fechado(self):
        self.env['ir.config_parameter'].sudo().set_param(PARAM_CONTAS_TECNICAS, False)
        with self.assertRaises(AccessError):
            self.env['acessos.servico'].with_user(self.tecnico)._exigir_administracao_acessos()

    # ── Lista Pessoas ────────────────────────────────────────────────────────
    def test_lista_somente_internos(self):
        publico = self.env.ref('base.public_user')
        pessoas = self.env['acessos.servico'].with_user(self.tecnico).listar_pessoas()
        ids = {pessoa['id'] for pessoa in pessoas}

        self.assertIn(self.comum.id, ids)
        self.assertNotIn(publico.id, ids)

    def test_lista_traz_grupos_e_empresas(self):
        pessoas = self.env['acessos.servico'].with_user(self.tecnico).listar_pessoas()
        comum = next(pessoa for pessoa in pessoas if pessoa['id'] == self.comum.id)

        self.assertIn('Usuário Comum Acessos', comum['name'])
        self.assertEqual(comum['login'], 'acessos_comum')
        self.assertIn(self.env.company.id, comum['empresa_ids'])
        self.assertIn(self.grupo_user.id, comum['grupo_ids'])

    # ── Menu ──────────────────────────────────────────────────────────────────
    def _menus_visiveis(self, usuario):
        # Mesmo caminho do cliente web: search em ir.ui.menu passa por
        # _filter_visible_menus (o _visible_menu_ids cru é cacheado por grupo).
        return set(self.env['ir.ui.menu'].with_user(usuario).search([]).ids)

    def test_tecnico_ve_menu_acessos(self):
        menus = self._menus_visiveis(self.tecnico)
        self.assertIn(self.env.ref('meu_modulo_fiscal.menu_acessos_root').id, menus)
        self.assertIn(self.env.ref('meu_modulo_fiscal.menu_acessos_pessoas').id, menus)

    def test_admin_funcional_nao_ve_menu_acessos(self):
        menus = self._menus_visiveis(self.funcional)
        self.assertNotIn(self.env.ref('meu_modulo_fiscal.menu_acessos_root').id, menus)
        self.assertNotIn(self.env.ref('meu_modulo_fiscal.menu_acessos_pessoas').id, menus)

    def test_usuario_comum_nao_ve_menu_acessos(self):
        menus = self._menus_visiveis(self.comum)
        self.assertNotIn(self.env.ref('meu_modulo_fiscal.menu_acessos_root').id, menus)

    # ── Upgrade seguro ───────────────────────────────────────────────────────
    def test_instalacao_nao_toca_usuarios(self):
        """Instalar/atualizar não cria nem altera usuários por dados do módulo.

        Não há hook de instalação e nenhum registro ``res.users`` do módulo:
        o upgrade não pode atribuir grupos nem empresas a ninguém.
        """
        registros_usuario = self.env['ir.model.data'].search([
            ('module', '=', 'meu_modulo_fiscal'),
            ('model', '=', 'res.users'),
        ])
        self.assertFalse(registros_usuario)

        caminho_manifesto = __file__.rsplit('/tests/', 1)[0] + '/__manifest__.py'
        with open(caminho_manifesto, encoding='utf-8') as arquivo:
            conteudo = arquivo.read()
        self.assertNotIn("'post_init_hook'", conteudo)
        self.assertNotIn("'post_load'", conteudo)

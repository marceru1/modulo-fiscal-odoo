# -*- coding: utf-8 -*-
"""Consulta de acessos de uma pessoa (ticket 04).

Seam: ``acessos.servico.consulta_usuario`` no ORM real, com usuários de
grupos nativos distintos. Os grupos efetivos já vêm materializados em
``groups_id``; a origem exibida é a herança atual (``implied_ids``), sem
inventar histórico. Nada é alterado na consulta.
"""

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase

from ..models.acessos_servico import PARAM_CONTAS_TECNICAS


class TestAcessosPessoa(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_system = cls.env.ref('base.group_system')
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_pos_manager = cls.env.ref('point_of_sale.group_pos_manager')
        cls.grupo_pos_user = cls.env.ref('point_of_sale.group_pos_user')

        cls.empresa_b = cls.env['res.company'].create({
            'name': 'Empresa B Acessos Pessoa',
        })

        cls.tecnico = cls.env['res.users'].create({
            'name': 'Técnico Pessoa',
            'login': 'acessos_tecnico_pessoa',
            'groups_id': [(6, 0, [cls.grupo_system.id])],
        })
        cls.gestor = cls.env['res.users'].create({
            'name': 'Gestor de Caixa',
            'login': 'acessos_gestor_caixa',
            'groups_id': [(6, 0, [cls.grupo_pos_manager.id])],
            'company_ids': [(6, 0, [cls.env.company.id, cls.empresa_b.id])],
        })
        cls.simples = cls.env['res.users'].create({
            'name': 'Usuário Simples',
            'login': 'acessos_simples',
            'groups_id': [(6, 0, [cls.grupo_user.id])],
            'company_ids': [(6, 0, [cls.env.company.id])],
        })

        cls.env['ir.config_parameter'].sudo().set_param(
            PARAM_CONTAS_TECNICAS, 'acessos_tecnico_pessoa'
        )

    def tearDown(self):
        self.env['ir.config_parameter'].sudo().set_param(PARAM_CONTAS_TECNICAS, False)
        super().tearDown()

    def _consulta(self, usuario):
        return self.env['acessos.servico'].consulta_usuario(usuario.id)

    def _grupo(self, dados, grupo):
        return next(g for g in dados['grupos'] if g['id'] == grupo.id)

    def _modelo(self, dados, nome):
        return next(m for m in dados['modelos'] if m['name'] == nome)

    # ── Grupos efetivos e origem ─────────────────────────────────────────────
    def test_grupos_diretos_e_herdados(self):
        dados = self._consulta(self.gestor)

        gestor = self._grupo(dados, self.grupo_pos_manager)
        pos_user = self._grupo(dados, self.grupo_pos_user)
        interno = self._grupo(dados, self.grupo_user)

        self.assertEqual(gestor['origem'], 'direto')
        self.assertEqual(pos_user['origem'], 'herdado')
        self.assertIn(self.grupo_pos_manager.id, pos_user['via_ids'])
        self.assertEqual(interno['origem'], 'herdado')

    def test_grupos_sem_perfil_ficam_como_origem_desconhecida(self):
        dados = self._consulta(self.simples)
        interno = self._grupo(dados, self.grupo_user)

        self.assertEqual(interno['classificacao'], 'desconhecida')
        self.assertEqual(interno['perfil_ids'], [])

    # ── Concessões apontam o grupo de origem ─────────────────────────────────
    def test_concessao_aponta_grupo_de_origem(self):
        dados = self._consulta(self.gestor)
        modelo = self._modelo(dados, 'pos.order')

        fontes = modelo['operacoes']['read']
        do_pos_user = [
            fonte for fonte in fontes
            if fonte['tipo'] == 'grupo'
            and fonte['grupo_id'] == self.grupo_pos_user.id
        ]
        self.assertTrue(do_pos_user)
        self.assertEqual(do_pos_user[0]['origem'], 'herdado')
        self.assertIn(self.grupo_pos_manager.id, do_pos_user[0]['via_grupo_ids'])

    def test_usuario_so_base_user_recebe_acl_sem_grupo(self):
        dados = self._consulta(self.simples)

        # pos.order só tem ACL para o grupo do PDV: base.group_user não entra.
        pos_order = self._modelo(dados, 'pos.order')
        self.assertFalse([
            fonte for fonte in pos_order['operacoes']['read']
            if fonte['tipo'] == 'grupo'
        ])

        # ACL sem grupo (br.ncm) continua concedendo leitura-base a todos.
        br_ncm = self._modelo(dados, 'br.ncm')
        self.assertTrue([
            fonte for fonte in br_ncm['operacoes']['read']
            if fonte['tipo'] == 'sem_grupo'
        ])

    # ── Empresas e regras ────────────────────────────────────────────────────
    def test_empresas_permitidas_visiveis_e_intactas(self):
        antes = self.gestor.company_ids.ids
        dados = self._consulta(self.gestor)

        self.assertIn(self.empresa_b.id, dados['usuario']['empresa_ids'])
        self.assertEqual(self.gestor.company_ids.ids, antes)

    def test_regras_relacionadas_aparecem(self):
        dados = self._consulta(self.gestor)
        nfe = self._modelo(dados, 'nfe.documento')

        self.assertIn(
            'NF-e: notas fiscais por empresa emitente',
            [regra['name'] for regra in nfe['regras_globais']],
        )

    # ── Guarda ───────────────────────────────────────────────────────────────
    def test_nao_autorizado_recusado(self):
        with self.assertRaises(AccessError):
            self.env['acessos.servico'].with_user(self.gestor).consulta_usuario(
                self.simples.id
            )

    def test_usuario_externo_recusado(self):
        publico = self.env.ref('base.public_user')
        with self.assertRaises(UserError):
            self._consulta(publico)

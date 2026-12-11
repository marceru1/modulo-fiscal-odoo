# -*- coding: utf-8 -*-
"""Perfis: definição, seed e concessões previstas (ticket 06).

Seam: ``acessos.perfil`` e ``acessos.servico._concessoes_de_grupos`` no ORM
real, com ``with_user``. A guarda é a mesma dos demais modelos do painel
(``check_access`` do ``acessos.painel.mixin``) — esconder o menu não é
controle suficiente.
"""

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase

from ..models.acessos_servico import PARAM_CONTAS_TECNICAS

SEED = {
    'perfil_operacao_caixa': ['point_of_sale.group_pos_user'],
    'perfil_gestao_caixa': ['point_of_sale.group_pos_manager'],
    'perfil_operacao_estoque': ['stock.group_stock_user'],
    'perfil_gestao_estoque': ['stock.group_stock_manager'],
    'perfil_consulta_vendas': ['meu_modulo_fiscal.group_consulta_vendas'],
    'perfil_fornecedores_sigilosos': [
        'meu_modulo_fiscal.grupo_fornecedores_sigilosos',
    ],
}
# sigilo-fornecedores (ticket 02): o perfil antigo saiu do seed; em base
# atualizada o registro noupdate permanece e é arquivado pela função de dados.
LEGADO_ARQUIVADO = 'meu_modulo_fiscal.perfil_fornecedores'


class TestAcessosPerfis(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_system = cls.env.ref('base.group_system')
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_pos_user = cls.env.ref('point_of_sale.group_pos_user')

        cls.tecnico = cls.env['res.users'].create({
            'name': 'Técnico Perfis',
            'login': 'acessos_tecnico_perfis',
            'groups_id': [(6, 0, [cls.grupo_system.id])],
            'company_ids': [(6, 0, [cls.env.company.id])],
        })
        cls.funcional = cls.env['res.users'].create({
            'name': 'Funcional Perfis',
            'login': 'acessos_funcional_perfis',
            'groups_id': [(6, 0, [cls.grupo_system.id])],
            'company_ids': [(6, 0, [cls.env.company.id])],
        })
        cls.comum = cls.env['res.users'].create({
            'name': 'Comum Perfis',
            'login': 'acessos_comum_perfis',
            'groups_id': [(6, 0, [cls.grupo_user.id])],
            'company_ids': [(6, 0, [cls.env.company.id])],
        })

        cls.env['ir.config_parameter'].sudo().set_param(
            PARAM_CONTAS_TECNICAS, 'acessos_tecnico_perfis'
        )

    def tearDown(self):
        self.env['ir.config_parameter'].sudo().set_param(
            PARAM_CONTAS_TECNICAS, False
        )
        super().tearDown()

    def _modelo(self, usuario):
        return self.env['acessos.perfil'].with_user(usuario)

    def _concessoes(self, perfil):
        return {
            item['modelo']: item['operacoes']
            for item in self.env['acessos.servico']._concessoes_de_grupos(
                perfil.groups_ids
            )
        }

    # ── Administração técnica ────────────────────────────────────────────────
    def test_tecnico_cria_edita_e_arquiva(self):
        perfil = self._modelo(self.tecnico).create({
            'name': 'Perfil Teste',
            'descricao': 'Criado pelo teste',
            'groups_ids': [(6, 0, [self.grupo_pos_user.id])],
        })
        self.assertEqual(perfil.groups_ids, self.grupo_pos_user)
        # Concessões previstas são calculadas na criação.
        self.assertIn('pos.order', perfil.concessoes_previstas)

        perfil.write({'name': 'Perfil Teste Renomeado'})
        self.assertEqual(perfil.name, 'Perfil Teste Renomeado')

        perfil.action_archive()
        self.assertFalse(perfil.active)
        # Arquivar não revoga: os grupos do perfil permanecem.
        self.assertEqual(perfil.groups_ids, self.grupo_pos_user)

        perfil.action_unarchive()
        self.assertTrue(perfil.active)

    # ── Guarda: nem leitura nem escrita fora da conta técnica ────────────────
    def test_funcional_recusado_por_chamada_direta(self):
        modelo = self._modelo(self.funcional)
        with self.assertRaises(AccessError):
            modelo.search([])
        with self.assertRaises(AccessError):
            modelo.create({'name': 'Perfil proibido'})

        # ``has_access`` também passa pela guarda (ponto único _check_access);
        # não pode devolver True para o admin funcional.
        with self.assertRaises(AccessError):
            self.env['acessos.perfil'].with_user(self.funcional).has_access(
                'read'
            )

        seed = self.env.ref('meu_modulo_fiscal.perfil_operacao_caixa')
        with self.assertRaises(AccessError):
            seed.with_user(self.funcional).write({'name': 'Alterado'})

    def test_comum_recusado(self):
        modelo = self._modelo(self.comum)
        with self.assertRaises(AccessError):
            modelo.search([])
        with self.assertRaises(AccessError):
            modelo.create({'name': 'Perfil proibido'})

    # ── Seed ────────────────────────────────────────────────────────────────
    def test_matriz_seed_presente_e_editavel(self):
        for xmlid, grupos in SEED.items():
            with self.subTest(perfil=xmlid):
                perfil = self.env.ref('meu_modulo_fiscal.' + xmlid)
                esperados = {self.env.ref(grupo).id for grupo in grupos}
                self.assertEqual(set(perfil.groups_ids.ids), esperados)

        # Edição pelo painel é permitida e persiste (o seed é dado, não código).
        perfil = self.env.ref('meu_modulo_fiscal.perfil_operacao_caixa')
        perfil.with_user(self.tecnico).write({
            'descricao': 'Editado pelo painel',
        })
        self.assertEqual(perfil.descricao, 'Editado pelo painel')

    def test_seed_nao_e_sobrescrito_no_upgrade(self):
        # noupdate=1 no ir.model.data: o upgrade não reescreve edições.
        registros = self.env['ir.model.data'].search([
            ('module', '=', 'meu_modulo_fiscal'),
            ('model', '=', 'acessos.perfil'),
        ])
        legado = self.env.ref(LEGADO_ARQUIVADO, raise_if_not_found=False)
        # Install virgem não cria o legado; base atualizada o mantém (noupdate).
        self.assertEqual(len(registros), len(SEED) + (1 if legado else 0))
        self.assertTrue(all(registro.noupdate for registro in registros))

    def test_perfil_antigo_arquivado_quando_existir(self):
        legado = self.env.ref(LEGADO_ARQUIVADO, raise_if_not_found=False)
        if not legado:
            self.skipTest('install virgem: perfil legado não existe')
        self.assertFalse(legado.active)
        # O grupo antigo foi removido; a m2m caiu junto (cascade).
        self.assertFalse(legado.groups_ids)

    def test_install_nao_atribui_perfis_nem_grupos(self):
        # O módulo não cria usuários e a seed não aplica perfis a ninguém.
        self.assertFalse(self.env['ir.model.data'].search([
            ('module', '=', 'meu_modulo_fiscal'),
            ('model', '=', 'res.users'),
        ]))
        grupo_consulta = self.env.ref(
            'meu_modulo_fiscal.group_consulta_vendas'
        )
        self.assertFalse(grupo_consulta.users)

    def test_sem_rastro_de_ceo(self):
        # DEC-009: nenhum perfil/grupo CEO nesta task.
        self.assertFalse(
            self.env['acessos.perfil'].search([('name', 'ilike', 'CEO')])
        )
        xids_grupos = self.env['ir.model.data'].search([
            ('module', '=', 'meu_modulo_fiscal'),
            ('model', '=', 'res.groups'),
        ])
        self.assertEqual(
            set(xids_grupos.mapped('name')),
            {'group_consulta_vendas', 'grupo_ver_fornecedores'},
        )

    # ── Concessões previstas ────────────────────────────────────────────────
    def test_consulta_de_vendas_so_concede_leitura(self):
        perfil = self.env.ref('meu_modulo_fiscal.perfil_consulta_vendas')
        concessoes = self._concessoes(perfil)

        # Somente leitura nos modelos do catálogo usados pela consulta. A
        # análise (report.pos.order) recebe a ACL no ticket 05, mas não está
        # no catálogo — a prévia é, por desenho, a mesma lista da consulta.
        self.assertEqual(concessoes.get('pos.order'), ['Consultar'])
        self.assertEqual(concessoes.get('pos.config'), ['Consultar'])
        # A prévia textual reusa a mesma leitura.
        self.assertIn(
            'pos.order — Pedidos do PDV: Consultar',
            perfil.concessoes_previstas,
        )

    def test_perfil_herda_grupos_implicados(self):
        # Gestão de caixa tem group_pos_manager, que implica group_pos_user;
        # as ACLs do grupo implicado também são previstas.
        perfil = self.env.ref('meu_modulo_fiscal.perfil_gestao_caixa')
        self.assertEqual(
            self._concessoes(perfil).get('pos.order'),
            ['Consultar', 'Editar', 'Criar', 'Excluir'],
        )

    def test_concessoes_previstas_batem_com_consulta(self):
        # Toda operação prevista por um perfil existe na consulta do modelo
        # com fonte de um grupo efetivo do perfil (nunca por ACL sem grupo).
        perfil = self.env.ref('meu_modulo_fiscal.perfil_operacao_caixa')
        efetivos = set(perfil.groups_ids.ids)
        for grupo in perfil.groups_ids:
            efetivos |= set(grupo.trans_implied_ids.ids)

        for item in self.env['acessos.servico']._concessoes_de_grupos(
                perfil.groups_ids):
            consulta = self.env['acessos.servico'].concessoes_do_modelo(
                item['modelo']
            )
            for operacao in item['operacoes']:
                chave = {
                    'Consultar': 'read', 'Editar': 'write',
                    'Criar': 'create', 'Excluir': 'unlink',
                }[operacao]
                fontes = consulta['operacoes'][chave]
                self.assertTrue(any(
                    fonte['grupo_id'] and fonte['grupo_id'] in efetivos
                    for fonte in fontes
                ), '%s/%s sem fonte do perfil' % (item['modelo'], operacao))

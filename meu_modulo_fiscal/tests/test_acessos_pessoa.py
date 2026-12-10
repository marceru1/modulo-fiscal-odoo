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
from .acessos_helper import AcessosCenarioMixin


class TestAcessosPessoa(AcessosCenarioMixin, TransactionCase):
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

    def _matriz(self, usuario):
        return self.env['acessos.servico'].matriz_usuario(usuario.id)

    def _linha(self, matriz, modelo):
        for app in matriz['apps']:
            for linha in app['linhas']:
                if linha['modelo'] == modelo:
                    return linha
        return None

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

    # ── Matriz por área (acessos-consulta-matriz, ticket 01) ─────────────────
    def test_matriz_agrupa_por_area_na_ordem_do_catalogo(self):
        from ..models.acessos_modelo import AREAS

        matriz = self._matriz(self.gestor)
        ordem = [chave for chave, _rotulo in AREAS]
        areas = [app['area'] for app in matriz['apps']]

        self.assertEqual(matriz['modo'], 'pessoa')
        self.assertEqual(matriz['pessoa']['id'], self.gestor.id)
        self.assertEqual(areas, [area for area in ordem if area in areas])
        self.assertTrue(all(app['linhas'] for app in matriz['apps']))
        self.assertTrue(matriz['caveat'])

    def test_matriz_direitos_crud_do_gestor(self):
        linha = self._linha(self._matriz(self.gestor), 'pos.order')

        self.assertTrue(linha['descricao'])
        self.assertEqual(linha['direitos'], {
            'read': True, 'create': True, 'write': True, 'unlink': True,
        })

    def test_matriz_so_modelos_com_direito(self):
        matriz = self._matriz(self.simples)

        # base.group_user não tem ACL em pos.order.
        self.assertIsNone(self._linha(matriz, 'pos.order'))
        # ACL sem grupo (br.ncm) concede a todos.
        self.assertTrue(self._linha(matriz, 'br.ncm')['direitos']['read'])

    # ── Origem do direito (acessos-consulta-matriz, ticket 02) ───────────────
    def test_origem_perfil_quando_grupo_e_controlado(self):
        perfil = self._novo_perfil(
            'Operação de caixa teste', [self.grupo_pos_user],
        )
        self._aplicar_direto(self.simples, [perfil])

        linha = self._linha(self._matriz(self.simples), 'pos.order')
        perfis = [item for item in linha['origens'] if item['tipo'] == 'perfil']

        self.assertTrue(perfis)
        self.assertEqual(perfis[0]['rotulo'], perfil.name)
        self.assertIn('read', perfis[0]['operacoes'])

    def test_origem_grupo_nativo_sem_vinculo(self):
        linha = self._linha(self._matriz(self.gestor), 'pos.order')
        grupos = [item for item in linha['origens'] if item['tipo'] == 'grupo']

        self.assertTrue(grupos)
        pos_user = next(
            item for item in grupos if item['rotulo'].endswith('User')
        )
        # O gestor herda o grupo de usuário do PDV do grupo de administrador.
        self.assertTrue(pos_user['via'])
        self.assertTrue(
            all(item['tipo'] != 'perfil' for item in linha['origens']),
        )

    def test_grupo_herdado_de_perfil_permanece_grupo(self):
        # O perfil aplica o grupo base; o ACL está no grupo HENRADO por ele.
        derivado = self._novo_grupo('Herdado do perfil teste')
        base = self._novo_grupo('Perfil base teste', implied=[derivado])
        perfil = self._novo_perfil('Perfil com herança teste', [base])
        self.env['ir.model.access'].create({
            'name': 'ACL do grupo herdado (teste)',
            'model_id': self.env.ref('meu_modulo_fiscal.model_br_ncm').id,
            'group_id': derivado.id,
            'perm_read': True,
        })
        self._aplicar_direto(self.simples, [perfil])

        linha = self._linha(self._matriz(self.simples), 'br.ncm')
        herdado = next(
            item for item in linha['origens']
            if item['tipo'] == 'grupo'
            and item['rotulo'] == 'Herdado do perfil teste'
        )

        self.assertIn('Perfil base teste', herdado['via'])
        self.assertNotIn(
            'Perfil com herança teste',
            [item['rotulo'] for item in linha['origens']
             if item['tipo'] == 'perfil'],
        )

    def test_acl_sem_grupo_aparece_como_origem_propria(self):
        linha = self._linha(self._matriz(self.simples), 'br.ncm')
        sem_grupo = [
            item for item in linha['origens'] if item['tipo'] == 'sem_grupo'
        ]

        self.assertTrue(sem_grupo)
        self.assertEqual(
            set(sem_grupo[0]['operacoes']),
            {'read', 'write', 'create', 'unlink'},
        )

    def test_origens_deduplicadas_por_tipo_e_rotulo(self):
        linha = self._linha(self._matriz(self.gestor), 'pos.order')
        chaves = [(item['tipo'], item['rotulo']) for item in linha['origens']]

        self.assertEqual(len(chaves), len(set(chaves)))

    def test_campo_matriz_do_wizard_calcula(self):
        wizard = self.env['acessos.consulta.pessoa'].with_context(
            default_usuario_id=self.gestor.id,
        ).create({})

        self.assertEqual(wizard.matriz['modo'], 'pessoa')
        self.assertTrue(wizard.matriz['apps'])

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

    def test_matriz_nao_autorizado_recusada(self):
        with self.assertRaises(AccessError):
            self.env['acessos.servico'].with_user(
                self.gestor,
            ).matriz_usuario(self.simples.id)

    def test_matriz_usuario_externo_recusado(self):
        publico = self.env.ref('base.public_user')
        with self.assertRaises(UserError):
            self._matriz(publico)

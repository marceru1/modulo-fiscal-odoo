# -*- coding: utf-8 -*-
"""Quadro visual de acessos (fase 2: acessos-quadro-visual).

Seam principal: ``acessos.servico.quadro()`` e
``acessos.atribuir.perfil.abrir_para_quadro()`` no ORM real. Os usuários de
teste têm grupos nativos reais; a prévia é exercitada sem simular o motor de
segurança. Nenhum teste grava além da própria transação.
"""

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase

from .acessos_helper import AcessosCenarioMixin


class TestAcessosQuadro(AcessosCenarioMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._preparar_acessos()

        cls.comum = cls._novo_usuario('quadro_comum', cls.grupo_user)
        cls.gestor = cls._novo_usuario(
            'quadro_gestor', cls.grupo_pos_manager,
        )
        cls.perfil_caixa = cls._novo_perfil(
            'Quadro Operação de caixa', [cls.grupo_pos_user],
        )
        cls.perfil_gestao = cls._novo_perfil(
            'Quadro Gestão de caixa', [cls.grupo_pos_manager],
        )
        cls.perfil_estoque = cls._novo_perfil(
            'Quadro Operação de estoque', [cls.grupo_stock_user],
        )
        cls.perfil_arquivado = cls._novo_perfil(
            'Quadro Perfil arquivado', [cls.grupo_stock_manager],
            ativo=False,
        )

    def tearDown(self):
        self.env['ir.config_parameter'].sudo().set_param(
            'meu_modulo_fiscal.acessos_contas_tecnicas', False,
        )
        super().tearDown()

    # ── Apoio ─────────────────────────────────────────────────────────────────
    def _quadro(self, usuario=None):
        return self._servico(usuario or self.tecnico).quadro()

    def _pessoa(self, dados, usuario):
        return next(
            pessoa for pessoa in dados['pessoas']
            if pessoa['id'] == usuario.id
        )

    def _perfil(self, dados, perfil):
        return next(
            item for item in dados['perfis'] if item['id'] == perfil.id
        )

    def _abrir(self, usuario_alvo, atribuir=(), retirar=(), usuario=None):
        ambiente = self._servico(usuario or self.tecnico)
        return ambiente.env['acessos.atribuir.perfil'].abrir_para_quadro(
            usuario_alvo.id, list(atribuir), list(retirar),
        )

    # ── Payload de pessoas ───────────────────────────────────────────────────
    def test_pessoas_internas_ativas_e_flags(self):
        dados = self._quadro()
        ids = {pessoa['id'] for pessoa in dados['pessoas']}

        self.assertIn(self.comum.id, ids)
        self.assertNotIn(self.env.ref('base.public_user').id, ids)

        comum = self._pessoa(dados, self.comum)
        self.assertFalse(comum['protegida'])
        self.assertTrue(comum['sem_perfil'])
        self.assertEqual(comum['n_perfis_ativos'], 0)
        self.assertFalse(comum['tem_desatualizado'])
        # group_user é nativo, então a pessoa já tem outras fontes de acesso.
        self.assertTrue(comum['tem_outras_fontes'])

    def test_conta_tecnica_e_protegida(self):
        dados = self._quadro()
        for usuario in (self.tecnico, self.funcional):
            pessoa = self._pessoa(dados, usuario)
            self.assertTrue(pessoa['protegida'])
            # Protegida não entra no alerta de "sem perfil aplicado".
            self.assertFalse(pessoa['sem_perfil'])
            # Contas técnicas têm group_system → outras fontes.
            self.assertTrue(pessoa['tem_outras_fontes'])

    def test_n_perfis_ativos_ignora_arquivado(self):
        self._aplicar_direto(self.comum, [self.perfil_arquivado])
        pessoa = self._pessoa(self._quadro(), self.comum)

        self.assertEqual(pessoa['n_perfis_ativos'], 0)
        self.assertTrue(pessoa['sem_perfil'])
        self.assertEqual(len(pessoa['perfis']), 1)
        self.assertFalse(pessoa['perfis'][0]['ativo'])

    def test_aplicar_perfil_move_para_verde(self):
        self._aplicar_direto(self.comum, [self.perfil_caixa])
        dados = self._quadro()
        pessoa = self._pessoa(dados, self.comum)

        self.assertEqual(pessoa['n_perfis_ativos'], 1)
        self.assertFalse(pessoa['sem_perfil'])
        self.assertEqual(pessoa['perfis'][0]['perfil_id'], self.perfil_caixa.id)
        # group_user continua nativo, então ainda há outras fontes.
        self.assertTrue(pessoa['tem_outras_fontes'])

        card = self._perfil(dados, self.perfil_caixa)
        self.assertEqual(card['n_integrantes'], 1)
        self.assertEqual(card['integrantes'][0]['usuario_id'], self.comum.id)

    def test_tem_outras_fontes_quando_grupo_nativo_extra(self):
        self._aplicar_direto(self.comum, [self.perfil_caixa])
        self.comum.write({
            'groups_id': [Command.link(self.grupo_stock_user.id)],
        })
        pessoa = self._pessoa(self._quadro(), self.comum)

        self.assertTrue(pessoa['tem_outras_fontes'])

    def test_concessoes_previstas_no_card(self):
        card = self._perfil(self._quadro(), self.perfil_caixa)

        self.assertIn('concessoes_previstas', card)
        self.assertIn('PDV', card['concessoes_previstas'])
        self.assertIn('Consultar', card['concessoes_previstas'])

    # ── Payload de perfis ────────────────────────────────────────────────────
    def test_arquivado_sem_vinculo_nao_aparece(self):
        ids = {perfil['id'] for perfil in self._quadro()['perfis']}
        self.assertNotIn(self.perfil_arquivado.id, ids)

    def test_arquivado_com_vinculo_aparece(self):
        self._aplicar_direto(self.comum, [self.perfil_arquivado])
        card = self._perfil(self._quadro(), self.perfil_arquivado)

        self.assertFalse(card['ativo'])
        self.assertEqual(card['n_integrantes'], 1)
        self.assertEqual(card['integrantes'][0]['usuario_id'], self.comum.id)

    def test_desatualizado_ao_mudar_perfil(self):
        self._aplicar_direto(self.comum, [self.perfil_gestao])
        self.perfil_gestao.write({
            'groups_ids': [Command.link(self.grupo_pos_user.id)],
        })
        dados = self._quadro()

        pessoa = self._pessoa(dados, self.comum)
        self.assertTrue(pessoa['tem_desatualizado'])
        self.assertTrue(pessoa['perfis'][0]['desatualizado'])

        card = self._perfil(dados, self.perfil_gestao)
        self.assertEqual(card['n_desatualizados'], 1)
        self.assertTrue(card['integrantes'][0]['desatualizado'])

    def test_desatualizado_ao_remover_grupo_da_pessoa(self):
        self._aplicar_direto(self.comum, [self.perfil_caixa])
        self.comum.write({
            'groups_id': [Command.unlink(self.grupo_pos_user.id)],
        })
        pessoa = self._pessoa(self._quadro(), self.comum)

        self.assertTrue(pessoa['tem_desatualizado'])
        self.assertTrue(pessoa['perfis'][0]['desatualizado'])

    def test_areas_consistentes_com_concessoes(self):
        servico = self._servico(self.tecnico)
        rotulos = dict(servico._areas_da_matriz())
        area_do_modelo = {
            modelo.name: modelo.area
            for modelo in self.env['acessos.modelo'].search([])
        }
        esperado = {}
        for concessao in servico._concessoes_de_grupos(
            self.perfil_gestao.groups_ids
        ):
            area = area_do_modelo.get(concessao['modelo'])
            if area:
                esperado[area] = esperado.get(area, 0) + 1

        card = self._perfil(self._quadro(), self.perfil_gestao)
        obtido = {
            area['area']: area['modelos'] for area in card['areas']
        }
        self.assertEqual(obtido, esperado)
        self.assertEqual(card['n_areas'], len(esperado))
        self.assertEqual(card['n_modelos'], sum(esperado.values()))
        for area in card['areas']:
            self.assertEqual(area['rotulo'], rotulos[area['area']])

    def test_resumo_coerente(self):
        self._aplicar_direto(self.comum, [self.perfil_gestao])
        self.perfil_gestao.write({
            'groups_ids': [Command.link(self.grupo_pos_user.id)],
        })
        dados = self._quadro()
        resumo = dados['resumo']

        self.assertEqual(resumo['pessoas'], len(dados['pessoas']))
        self.assertEqual(
            resumo['sem_perfil'],
            len([p for p in dados['pessoas'] if p['sem_perfil']]),
        )
        self.assertEqual(
            resumo['desatualizados'],
            sum(
                1 for pessoa in dados['pessoas']
                for perfil in pessoa['perfis']
                if perfil['desatualizado']
            ),
        )

    # ── Guarda (DEC-032) ─────────────────────────────────────────────────────
    def test_quadro_recusa_nao_tecnico(self):
        for usuario in (self.funcional, self.comum, self.gestor):
            with self.assertRaises(AccessError):
                self._servico(usuario).quadro()

    def test_quadro_recusa_usuario_externo(self):
        with self.assertRaises(AccessError):
            self._servico(
                self.env.ref('base.public_user')
            ).quadro()

    def test_abrir_para_quadro_recusa_nao_tecnico(self):
        for usuario in (self.funcional, self.comum, self.gestor):
            with self.assertRaises(AccessError):
                self._abrir(
                    self.comum, [self.perfil_caixa], usuario=usuario,
                )

    # ── Entrada do wizard (prévia já calculada; nunca aplica) ────────────────
    def test_abrir_para_quadro_abre_previa_sem_gravar(self):
        grupos_antes = set(self.comum.groups_id.ids)
        historico_antes = self.env['acessos.historico'].search_count([])
        vinculos_antes = self.env['acessos.vinculo'].search_count([
            ('usuario_id', '=', self.comum.id),
        ])

        acao = self._abrir(self.comum, [self.perfil_caixa.id])
        wizard = self.env['acessos.atribuir.perfil'].browse(acao['res_id'])

        self.assertEqual(acao['type'], 'ir.actions.act_window')
        self.assertEqual(acao['target'], 'new')
        self.assertEqual(wizard.usuario_id, self.comum)
        self.assertEqual(wizard.atribuir_perfil_ids, self.perfil_caixa)
        self.assertTrue(wizard.assinatura)
        self.assertTrue(wizard.previa_texto)
        # Prévia não grava: grupos, histórico e vínculos ficam iguais.
        self.assertEqual(set(self.comum.groups_id.ids), grupos_antes)
        self.assertEqual(
            self.env['acessos.historico'].search_count([]),
            historico_antes,
        )
        self.assertEqual(
            self.env['acessos.vinculo'].search_count([
                ('usuario_id', '=', self.comum.id),
            ]),
            vinculos_antes,
        )

    def test_abrir_para_quadro_pessoa_protegida(self):
        for usuario in (self.tecnico, self.funcional):
            with self.assertRaises(UserError):
                self._abrir(usuario, [self.perfil_caixa.id])
        with self.assertRaises(UserError):
            self._abrir(
                self.env.ref('base.user_root'), [self.perfil_caixa.id],
            )

    def test_abrir_para_quadro_perfil_arquivado(self):
        with self.assertRaises(UserError):
            self._abrir(self.comum, [self.perfil_arquivado.id])

    def test_abrir_para_quadro_reaplicar_aplica_e_limpa_flag(self):
        self._aplicar_direto(self.comum, [self.perfil_gestao])
        self.comum.write({
            'groups_id': [Command.unlink(self.grupo_pos_manager.id)],
        })
        vinculo = self.env['acessos.vinculo'].search([
            ('usuario_id', '=', self.comum.id),
            ('perfil_id', '=', self.perfil_gestao.id),
        ])
        self.assertTrue(vinculo.desatualizado)

        acao = self._abrir(
            self.comum,
            [self.perfil_gestao.id], [self.perfil_gestao.id],
        )
        wizard = self.env['acessos.atribuir.perfil'].browse(acao['res_id'])
        self.assertEqual(wizard.atribuir_perfil_ids, self.perfil_gestao)
        self.assertEqual(wizard.retirar_perfil_ids, self.perfil_gestao)
        # A prévia não altera o vínculo: a flag só some depois de aplicar.
        self.assertTrue(vinculo.desatualizado)
        wizard.action_aplicar()
        self.assertFalse(vinculo.desatualizado)
        self.assertIn(self.grupo_pos_manager.id, self.comum.groups_id.ids)

    def test_abrir_para_quadro_retirar_aplica(self):
        self._aplicar_direto(self.comum, [self.perfil_caixa])
        vinculo = self.env['acessos.vinculo'].search([
            ('usuario_id', '=', self.comum.id),
            ('perfil_id', '=', self.perfil_caixa.id),
        ])

        acao = self._abrir(self.comum, [], [self.perfil_caixa.id])
        wizard = self.env['acessos.atribuir.perfil'].browse(acao['res_id'])
        self.assertEqual(wizard.retirar_perfil_ids, self.perfil_caixa)
        self.assertFalse(wizard.atribuir_perfil_ids)

        wizard.action_aplicar()
        self.assertFalse(vinculo.exists())
        self.assertNotIn(self.grupo_pos_user.id, self.comum.groups_id.ids)

    def test_abrir_para_quadro_retirada_de_arquivado(self):
        self._aplicar_direto(self.comum, [self.perfil_arquivado])
        acao = self._abrir(self.comum, [], [self.perfil_arquivado.id])
        wizard = self.env['acessos.atribuir.perfil'].browse(acao['res_id'])

        # O m2m esconde arquivados por padrão; a leitura sem filtro prova que
        # a retirada levou o perfil arquivado.
        self.assertEqual(
            wizard.with_context(active_test=False).retirar_perfil_ids,
            self.perfil_arquivado,
        )
        wizard.action_aplicar()
        self.assertFalse(self.env['acessos.vinculo'].search([
            ('usuario_id', '=', self.comum.id),
            ('perfil_id', '=', self.perfil_arquivado.id),
        ]))

    def test_previa_obsoleta_e_recusada_no_aplicar(self):
        acao = self._abrir(self.comum, [self.perfil_caixa.id])
        wizard = self.env['acessos.atribuir.perfil'].browse(acao['res_id'])
        # Muda o estado que a assinatura viu, depois da prévia.
        self.comum.write({
            'groups_id': [Command.link(self.grupo_stock_user.id)],
        })
        with self.assertRaises(UserError):
            wizard.action_aplicar()

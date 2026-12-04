# -*- coding: utf-8 -*-
"""Prévia de atribuição/retirada de perfis (ticket 07).

Seam: ``acessos.servico.previsualizar`` no ORM real. A prévia não escreve
nada; grupos fora de controle e de origem ambígua nunca aparecem como
retirados; a assinatura muda quando o estado da pessoa ou a definição do
perfil muda (e será consumida pelo ticket 08).
"""

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase

from .acessos_helper import AcessosCenarioMixin


class TestAcessosPrevia(AcessosCenarioMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._preparar_acessos()
        cls.perfil_caixa = cls._novo_perfil(
            'Perfil Caixa Teste', cls.grupo_pos_user,
        )
        cls.perfil_gestao = cls._novo_perfil(
            'Perfil Gestão Teste', cls.grupo_pos_manager,
        )
        cls.perfil_estoque = cls._novo_perfil(
            'Perfil Estoque Teste', cls.grupo_stock_user,
        )
        cls.perfil_a = cls._novo_perfil(
            'Perfil A Compartilhado',
            [cls.grupo_stock_user, cls.grupo_consulta_vendas],
        )
        cls.perfil_b = cls._novo_perfil(
            'Perfil B Compartilhado', [cls.grupo_consulta_vendas],
        )
        cls.usuario = cls._novo_usuario('previa_usuario', cls.grupo_user)
        cls.grupo_externo = cls._novo_grupo('Grupo Externo Teste')

    def _tipos(self, dados):
        return {item['id']: item['tipo'] for item in dados['efetivo_pos']}

    # ── Estrutura da prévia ──────────────────────────────────────────────────
    def test_previa_lista_adicionados_e_efetivo(self):
        dados = self._previa(self.usuario, atribuir=[self.perfil_caixa.id])

        self.assertEqual(
            self._ids(dados['adicionados']), {self.grupo_pos_user.id},
        )
        self.assertEqual(dados['retirados'], [])
        self.assertIn(self.grupo_user.id, self._ids(dados['desconhecidos']))
        tipos = self._tipos(dados)
        self.assertEqual(tipos[self.grupo_pos_user.id], 'adicionado')
        self.assertEqual(tipos[self.grupo_user.id], 'atual')

    def test_efetivo_inclui_grupos_herdados(self):
        dados = self._previa(self.usuario, atribuir=[self.perfil_gestao.id])
        tipos = self._tipos(dados)

        self.assertEqual(tipos[self.grupo_pos_manager.id], 'adicionado')
        self.assertEqual(tipos[self.grupo_pos_user.id], 'herdado')
        self.assertEqual(tipos[self.grupo_stock_user.id], 'herdado')

    def test_previa_nao_escreve_nada(self):
        grupos_antes = self.usuario.groups_id.ids
        vinculos_antes = self.env['acessos.vinculo'].search_count([
            ('usuario_id', '=', self.usuario.id),
        ])

        self._previa(
            self.usuario,
            atribuir=[self.perfil_caixa.id],
            retirar=[self.perfil_b.id],
        )

        self.assertEqual(self.usuario.groups_id.ids, grupos_antes)
        self.assertEqual(
            self.env['acessos.vinculo'].search_count([
                ('usuario_id', '=', self.usuario.id),
            ]),
            vinculos_antes,
        )

    # ── Cenários 3, 4 e 5 da spec ────────────────────────────────────────────
    def test_grupo_fora_de_controle_preservado(self):
        self.usuario.write({'groups_id': [(4, self.grupo_externo.id)]})

        dados = self._previa(self.usuario, atribuir=[self.perfil_caixa.id])

        self.assertIn(self.grupo_externo.id, self._ids(dados['desconhecidos']))
        self.assertNotIn(self.grupo_externo.id, self._ids(dados['retirados']))
        self.assertIn(self.grupo_externo.id, self.usuario.groups_id.ids)

    def test_grupo_compartilhado_permanece_ao_retirar_um_perfil(self):
        self._aplicar_direto(self.usuario, [self.perfil_a, self.perfil_b])

        dados = self._previa(self.usuario, retirar=[self.perfil_a.id])
        retirados = self._ids(dados['retirados'])
        mantidos = {item['id']: item for item in dados['mantidos']}

        self.assertNotIn(self.grupo_consulta_vendas.id, retirados)
        self.assertIn(self.grupo_stock_user.id, retirados)
        self.assertIn(self.grupo_consulta_vendas.id, mantidos)
        self.assertTrue(any(
            'Perfil B' in motivo
            for motivo in mantidos[self.grupo_consulta_vendas.id]['motivos']
        ))

    def test_acesso_residual_por_fonte_externa(self):
        grupo_externo = self._novo_grupo(
            'Externo que herda vendas', implied=[self.grupo_consulta_vendas],
        )
        self._aplicar_direto(self.usuario, [self.perfil_b])
        self.usuario.write({'groups_id': [(4, grupo_externo.id)]})

        dados = self._previa(self.usuario, retirar=[self.perfil_b.id])
        mantidos = {item['id']: item for item in dados['mantidos']}

        self.assertNotIn(
            self.grupo_consulta_vendas.id, self._ids(dados['retirados']),
        )
        self.assertIn(self.grupo_consulta_vendas.id, mantidos)
        self.assertTrue(any(
            'herdado de' in motivo
            for motivo in mantidos[self.grupo_consulta_vendas.id]['motivos']
        ))

    def test_origem_ambigua_preservada(self):
        # Grupo controlado por um perfil, mas sem vínculo (origem ambígua).
        self.usuario.write({'groups_id': [(4, self.grupo_stock_user.id)]})

        dados = self._previa(self.usuario, atribuir=[self.perfil_caixa.id])

        self.assertIn(self.grupo_stock_user.id, self._ids(dados['ambiguos']))
        self.assertNotIn(self.grupo_stock_user.id, self._ids(dados['retirados']))

    # ── Revalidação ──────────────────────────────────────────────────────────
    def test_assinatura_muda_com_estado_do_usuario(self):
        primeira = self._previa(
            self.usuario, atribuir=[self.perfil_caixa.id],
        )['assinatura']
        self.usuario.write({'groups_id': [(4, self.grupo_stock_user.id)]})
        segunda = self._previa(
            self.usuario, atribuir=[self.perfil_caixa.id],
        )['assinatura']

        self.assertNotEqual(primeira, segunda)

    def test_assinatura_muda_com_definicao_do_perfil(self):
        primeira = self._previa(
            self.usuario, atribuir=[self.perfil_caixa.id],
        )['assinatura']
        self.perfil_caixa.write({
            'groups_ids': [(4, self.grupo_stock_manager.id)],
        })
        segunda = self._previa(
            self.usuario, atribuir=[self.perfil_caixa.id],
        )['assinatura']

        self.assertNotEqual(primeira, segunda)

    # ── Empresas ─────────────────────────────────────────────────────────────
    def test_empresas_permitidas_inalteradas(self):
        usuario = self._novo_usuario(
            'previa_usuario_empresas', self.grupo_user,
            empresas=[self.env.company, self.empresa_b],
        )
        antes = usuario.company_ids.ids

        dados = self._previa(usuario, atribuir=[self.perfil_caixa.id])

        self.assertEqual(usuario.company_ids.ids, antes)
        self.assertIn(
            self.empresa_b.id,
            {empresa['id'] for empresa in dados['empresas']},
        )

    # ── Perfil arquivado ─────────────────────────────────────────────────────
    def test_retirada_de_perfil_arquivado_permitida(self):
        arquivado = self._novo_perfil(
            'Perfil Arquivado Teste', [self.grupo_stock_user], ativo=False,
        )
        self._aplicar_direto(self.usuario, [arquivado])

        dados = self._previa(self.usuario, retirar=[arquivado.id])
        self.assertIn(self.grupo_stock_user.id, self._ids(dados['retirados']))

    def test_atribuicao_de_perfil_arquivado_recusada(self):
        arquivado = self._novo_perfil(
            'Perfil Arquivado Teste 2', [self.grupo_stock_user], ativo=False,
        )
        with self.assertRaises(UserError):
            self._previa(self.usuario, atribuir=[arquivado.id])

    # ── Guarda ───────────────────────────────────────────────────────────────
    def test_nao_autorizado_recusado(self):
        with self.assertRaises(AccessError):
            self._servico(self.funcional).previsualizar(
                self.usuario.id, [self.perfil_caixa.id],
            )

    def test_conta_protegida_recusada(self):
        with self.assertRaises(UserError):
            self._servico().previsualizar(
                self.tecnico.id, [self.perfil_caixa.id],
            )

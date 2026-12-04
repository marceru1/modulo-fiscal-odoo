# -*- coding: utf-8 -*-
"""Retirada, troca e combinação de perfis (ticket 09).

Mesmos seams dos tickets 07/08, agora cobrindo a política de retirada:
remove só grupos controlados que nenhum perfil restante exige; grupo
compartilhado fica enquanto sobrar um perfil; origem ambígua e herança
externa nunca são removidas silenciosamente. Tudo auditado na mesma
transação.
"""

from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import TransactionCase

from ..models.acessos_servico import AcessosServico
from .acessos_helper import AcessosCenarioMixin


class TestAcessosRetirada(AcessosCenarioMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._preparar_acessos()
        cls.perfil_a = cls._novo_perfil(
            'Perfil A Retirada',
            [cls.grupo_stock_user, cls.grupo_consulta_vendas],
        )
        cls.perfil_b = cls._novo_perfil(
            'Perfil B Retirada', [cls.grupo_consulta_vendas],
        )
        cls.perfil_gestao = cls._novo_perfil(
            'Perfil Gestão Retirada', [cls.grupo_stock_manager],
        )
        cls.usuario = cls._novo_usuario('retirada_usuario', cls.grupo_user)
        cls.grupo_externo = cls._novo_grupo('Externo Retirada')

    def _plano(self, atribuir=(), retirar=()):
        return self._previa(self.usuario, atribuir, retirar)

    def _aplicar(self, atribuir=(), retirar=(), assinatura=None):
        return self._servico(self.tecnico).aplicar(
            self.usuario.id, list(atribuir), list(retirar), assinatura,
        )

    def _vinculo(self, perfil):
        return self.env['acessos.vinculo'].search([
            ('usuario_id', '=', self.usuario.id),
            ('perfil_id', '=', perfil.id),
        ])

    def _nome(self, grupo):
        return grupo.full_name or grupo.name

    # ── Grupo compartilhado e combinação ─────────────────────────────────────
    def test_retirada_preserva_grupo_compartilhado(self):
        self._aplicar_direto(self.usuario, [self.perfil_a, self.perfil_b])
        plano = self._plano(retirar=[self.perfil_a.id])

        resultado = self._aplicar(retirar=[self.perfil_a.id],
                                  assinatura=plano['assinatura'])

        self.assertIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        self.assertNotIn(
            self.grupo_stock_user.id, self.usuario.groups_id.ids,
        )
        self.assertFalse(self._vinculo(self.perfil_a))
        self.assertTrue(self._vinculo(self.perfil_b))

        historico = self.env['acessos.historico'].browse(
            resultado['historico_id']
        )
        self.assertEqual(historico.tipo, 'retirar')
        self.assertIn(
            self._nome(self.grupo_stock_user), historico.grupos_removidos,
        )
        self.assertNotIn(
            self._nome(self.grupo_consulta_vendas),
            historico.grupos_removidos,
        )
        self.assertIn(
            self._nome(self.grupo_consulta_vendas),
            historico.permanece_por_fonte,
        )
        self.assertIn('Perfil B Retirada', historico.permanece_por_fonte)

    def test_combinacao_aplica_os_dois_perfis(self):
        plano = self._plano(atribuir=[self.perfil_a.id, self.perfil_b.id])

        resultado = self._aplicar(
            atribuir=[self.perfil_a.id, self.perfil_b.id],
            assinatura=plano['assinatura'],
        )

        self.assertTrue(self._vinculo(self.perfil_a))
        self.assertTrue(self._vinculo(self.perfil_b))
        self.assertIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        self.assertIn(self.grupo_stock_user.id, self.usuario.groups_id.ids)
        historico = self.env['acessos.historico'].browse(
            resultado['historico_id']
        )
        self.assertEqual(historico.tipo, 'aplicar')

    # ── Troca atômica ────────────────────────────────────────────────────────
    def test_troca_remove_e_adiciona_na_mesma_operacao(self):
        self._aplicar_direto(self.usuario, [self.perfil_a])
        plano = self._plano(
            atribuir=[self.perfil_b.id], retirar=[self.perfil_a.id],
        )

        resultado = self._aplicar(
            atribuir=[self.perfil_b.id], retirar=[self.perfil_a.id],
            assinatura=plano['assinatura'],
        )

        self.assertFalse(self._vinculo(self.perfil_a))
        vinculo_b = self._vinculo(self.perfil_b)
        self.assertTrue(vinculo_b)
        self.assertEqual(
            vinculo_b.grupos_aplicados_ids.ids, [self.grupo_consulta_vendas.id],
        )
        self.assertIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        self.assertNotIn(
            self.grupo_stock_user.id, self.usuario.groups_id.ids,
        )
        historico = self.env['acessos.historico'].browse(
            resultado['historico_id']
        )
        self.assertEqual(historico.tipo, 'trocar')
        self.assertEqual(
            set(historico.perfil_ids.ids),
            {self.perfil_a.id, self.perfil_b.id},
        )

    # ── Perfil arquivado ─────────────────────────────────────────────────────
    def test_retirada_de_perfil_arquivado(self):
        arquivado = self._novo_perfil(
            'Perfil Arquivado Retirada', [self.grupo_stock_user], ativo=False,
        )
        self._aplicar_direto(self.usuario, [arquivado])
        plano = self._plano(retirar=[arquivado.id])

        resultado = self._aplicar(
            retirar=[arquivado.id], assinatura=plano['assinatura'],
        )

        self.assertNotIn(
            self.grupo_stock_user.id, self.usuario.groups_id.ids,
        )
        self.assertFalse(
            self.env['acessos.vinculo'].search([
                ('usuario_id', '=', self.usuario.id),
                ('perfil_id', '=', arquivado.id),
            ])
        )
        self.assertTrue(resultado['historico_id'])

    # ── Fontes externas e origem ambígua ─────────────────────────────────────
    def test_acesso_residual_externo_nao_e_removido(self):
        grupo_externo = self._novo_grupo(
            'Externo herda vendas retirada',
            implied=[self.grupo_consulta_vendas],
        )
        self._aplicar_direto(self.usuario, [self.perfil_b])
        self.usuario.write({'groups_id': [(4, grupo_externo.id)]})

        plano = self._plano(retirar=[self.perfil_b.id])
        self.assertNotIn(
            self.grupo_consulta_vendas.id, self._ids(plano['retirados']),
        )

        resultado = self._aplicar(
            retirar=[self.perfil_b.id], assinatura=plano['assinatura'],
        )

        self.assertIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        historico = self.env['acessos.historico'].browse(
            resultado['historico_id']
        )
        self.assertNotIn(
            self._nome(self.grupo_consulta_vendas),
            historico.grupos_removidos,
        )

    def test_origem_ambigua_nao_e_removida(self):
        # stock_manager é controlado (definição do perfil de gestão), mas está
        # no usuário sem vínculo — origem ambígua, para revisão.
        self.usuario.write({'groups_id': [(4, self.grupo_stock_manager.id)]})
        self._aplicar_direto(self.usuario, [self.perfil_b])

        plano = self._plano(retirar=[self.perfil_b.id])
        self.assertIn(
            self.grupo_stock_manager.id, self._ids(plano['ambiguos']),
        )

        self._aplicar(
            retirar=[self.perfil_b.id], assinatura=plano['assinatura'],
        )

        self.assertIn(
            self.grupo_stock_manager.id, self.usuario.groups_id.ids,
        )

    # ── Revalidação e atomicidade ────────────────────────────────────────────
    def test_previa_desatualizada_na_retirada(self):
        self._aplicar_direto(self.usuario, [self.perfil_a])
        plano = self._plano(retirar=[self.perfil_a.id])
        self.usuario.write({'groups_id': [(4, self.grupo_externo.id)]})

        with self.assertRaises(UserError):
            self._aplicar(
                retirar=[self.perfil_a.id], assinatura=plano['assinatura'],
            )

        self.assertTrue(self._vinculo(self.perfil_a))
        self.assertIn(
            self.grupo_stock_user.id, self.usuario.groups_id.ids,
        )

    def test_falha_na_retirada_reverte_tudo(self):
        self._aplicar_direto(self.usuario, [self.perfil_a])
        plano = self._plano(retirar=[self.perfil_a.id])
        grupos_antes = set(self.usuario.groups_id.ids)
        vinculos_antes = self.env['acessos.vinculo'].search_count([
            ('usuario_id', '=', self.usuario.id),
        ])

        with patch.object(
            AcessosServico, '_registrar_historico',
            side_effect=UserError('falha forçada na retirada'),
        ):
            with self.assertRaises(UserError):
                with self.env.cr.savepoint():
                    self._aplicar(
                        retirar=[self.perfil_a.id],
                        assinatura=plano['assinatura'],
                    )

        self.env.invalidate_all()
        self.assertEqual(set(self.usuario.groups_id.ids), grupos_antes)
        self.assertEqual(
            self.env['acessos.vinculo'].search_count([
                ('usuario_id', '=', self.usuario.id),
            ]),
            vinculos_antes,
        )
        self.assertTrue(self._vinculo(self.perfil_a))

    # ── Empresas ─────────────────────────────────────────────────────────────
    def test_empresas_inalteradas_na_retirada(self):
        usuario = self._novo_usuario(
            'retirada_usuario_empresas', self.grupo_user,
            empresas=[self.env.company, self.empresa_b],
        )
        self._aplicar_direto(usuario, [self.perfil_b])
        antes = usuario.company_ids.ids
        plano = self._previa(usuario, retirar=[self.perfil_b.id])

        self._servico(self.tecnico).aplicar(
            usuario.id, [], [self.perfil_b.id], plano['assinatura'],
        )

        self.assertEqual(usuario.company_ids.ids, antes)

# -*- coding: utf-8 -*-
"""Reaplicação explícita ao editar perfil em uso (ticket 10).

Editar a definição de um perfil NÃO propaga nada. O vínculo fica
"desatualizado" e o administrador reaplica pessoa a pessoa, com prévia
individual e histórico. Arquivar o perfil também não revoga acessos.
"""

from odoo.exceptions import UserError
from odoo.tests import TransactionCase

from .acessos_helper import AcessosCenarioMixin


class TestAcessosReaplicacao(AcessosCenarioMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._preparar_acessos()
        cls.perfil = cls._novo_perfil(
            'Perfil Reaplicação', [cls.grupo_stock_user],
        )
        cls.usuario = cls._novo_usuario('reaplicacao_usuario', cls.grupo_user)
        cls.outro = cls._novo_usuario('reaplicacao_outro', cls.grupo_user)

    def _vinculo(self, usuario, perfil):
        return self.env['acessos.vinculo'].search([
            ('usuario_id', '=', usuario.id),
            ('perfil_id', '=', perfil.id),
        ])

    def _plano(self, usuario, perfis):
        return self._previa(
            usuario, atribuir=[p.id for p in perfis],
            retirar=[p.id for p in perfis],
        )

    def _reaplicar(self, usuario, perfis, assinatura):
        return self._servico(self.tecnico).reaplicar(
            usuario.id, [p.id for p in perfis], assinatura,
        )

    # ── Sem propagação automática ────────────────────────────────────────────
    def test_editar_perfil_nao_altera_usuario(self):
        self._aplicar_direto(self.usuario, [self.perfil])

        self.perfil.write({
            'groups_ids': [(4, self.grupo_consulta_vendas.id)],
        })

        self.assertIn(self.grupo_stock_user.id, self.usuario.groups_id.ids)
        self.assertNotIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        self.assertTrue(self._vinculo(self.usuario, self.perfil).desatualizado)

    def test_integrante_desatualizado_sinalizado_na_pessoas(self):
        self._aplicar_direto(self.usuario, [self.perfil])
        self.perfil.write({
            'groups_ids': [(4, self.grupo_consulta_vendas.id)],
        })
        self.env.invalidate_all()

        resumo = self.usuario.with_user(self.tecnico).acessos_perfis_resumo
        self.assertIn(self.perfil.name, resumo)
        self.assertIn('desatualizado', resumo)

    def test_sem_propagacao_em_lote(self):
        self._aplicar_direto(self.usuario, [self.perfil])
        self._aplicar_direto(self.outro, [self.perfil])
        self.perfil.write({
            'groups_ids': [(4, self.grupo_consulta_vendas.id)],
        })

        self.assertNotIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        self.assertNotIn(
            self.grupo_consulta_vendas.id, self.outro.groups_id.ids,
        )

        plano = self._plano(self.usuario, [self.perfil])
        self._reaplicar(self.usuario, [self.perfil], plano['assinatura'])

        self.assertIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        self.assertNotIn(
            self.grupo_consulta_vendas.id, self.outro.groups_id.ids,
        )
        self.assertTrue(self._vinculo(self.outro, self.perfil).desatualizado)

    # ── Reaplicação com prévia e histórico ───────────────────────────────────
    def test_reaplicar_adiciona_grupo_novo(self):
        self._aplicar_direto(self.usuario, [self.perfil])
        self.perfil.write({
            'groups_ids': [(4, self.grupo_consulta_vendas.id)],
        })
        plano = self._plano(self.usuario, [self.perfil])
        self.assertIn(
            self.grupo_consulta_vendas.id, self._ids(plano['adicionados']),
        )

        resultado = self._reaplicar(
            self.usuario, [self.perfil], plano['assinatura'],
        )

        self.assertIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        vinculo = self._vinculo(self.usuario, self.perfil)
        self.assertEqual(
            set(vinculo.grupos_aplicados_ids.ids),
            {self.grupo_stock_user.id, self.grupo_consulta_vendas.id},
        )
        self.assertFalse(vinculo.desatualizado)
        historico = self.env['acessos.historico'].browse(
            resultado['historico_id']
        )
        self.assertEqual(historico.tipo, 'reaplicar')

    def test_reaplicar_remove_grupo_tirado_do_perfil(self):
        perfil = self._novo_perfil(
            'Perfil Reaplicação Remoção',
            [self.grupo_stock_user, self.grupo_consulta_vendas],
        )
        self._aplicar_direto(self.usuario, [perfil])
        perfil.write({'groups_ids': [(6, 0, [self.grupo_stock_user.id])]})

        plano = self._plano(self.usuario, [perfil])
        self.assertIn(
            self.grupo_consulta_vendas.id, self._ids(plano['retirados']),
        )

        self._reaplicar(self.usuario, [perfil], plano['assinatura'])

        self.assertNotIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        vinculo = self._vinculo(self.usuario, perfil)
        self.assertEqual(
            vinculo.grupos_aplicados_ids.ids, [self.grupo_stock_user.id],
        )
        self.assertFalse(vinculo.desatualizado)

    def test_arquivar_perfil_nao_revoga_acessos(self):
        self._aplicar_direto(self.usuario, [self.perfil])
        grupos_antes = set(self.usuario.groups_id.ids)

        self.perfil.write({'active': False})

        self.assertEqual(set(self.usuario.groups_id.ids), grupos_antes)
        vinculo = self._vinculo(self.usuario, self.perfil)
        self.assertTrue(vinculo)
        self.assertFalse(vinculo.desatualizado)

    # ── Prévia obrigatória e revalidação ─────────────────────────────────────
    def test_reaplicacao_exige_previa(self):
        self._aplicar_direto(self.usuario, [self.perfil])
        with self.assertRaises(UserError):
            self._reaplicar(self.usuario, [self.perfil], None)

    def test_reaplicacao_so_de_perfis_aplicados(self):
        with self.assertRaises(UserError):
            self._servico(self.tecnico).reaplicar(
                self.usuario.id, [self.perfil.id], 'assinatura-qualquer',
            )

    def test_reaplicacao_desatualizada_recusada(self):
        self._aplicar_direto(self.usuario, [self.perfil])
        plano = self._plano(self.usuario, [self.perfil])
        self.perfil.write({
            'groups_ids': [(4, self.grupo_consulta_vendas.id)],
        })

        with self.assertRaises(UserError):
            self._reaplicar(self.usuario, [self.perfil], plano['assinatura'])

        self.assertNotIn(
            self.grupo_consulta_vendas.id, self.usuario.groups_id.ids,
        )
        self.assertTrue(self._vinculo(self.usuario, self.perfil).desatualizado)

    # ── Botão do integrante ──────────────────────────────────────────────────
    def test_botao_reaplicar_abre_previa_do_vinculo(self):
        self._aplicar_direto(self.usuario, [self.perfil])
        vinculo = self._vinculo(self.usuario, self.perfil)

        acao = vinculo.with_user(self.tecnico).action_reaplicar()

        self.assertEqual(acao['res_model'], 'acessos.atribuir.perfil')
        self.assertEqual(
            acao['context']['default_usuario_id'], self.usuario.id,
        )
        self.assertEqual(
            acao['context']['default_atribuir_perfil_ids'],
            [(6, 0, [self.perfil.id])],
        )

# -*- coding: utf-8 -*-
"""Aplicação de perfis com histórico auditado (ticket 08).

Seam: ``acessos.servico.aplicar`` no ORM real. A prévia é revalidada por
assinatura; grupos e vínculo e histórico nascem na mesma transação. Histórico
é somente criação — write/unlink são bloqueados no modelo e na ACL.
"""

from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase

from ..models.acessos_servico import AcessosServico
from .acessos_helper import AcessosCenarioMixin


class TestAcessosAplicacao(AcessosCenarioMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._preparar_acessos()
        cls.perfil = cls._novo_perfil(
            'Perfil Aplicação', [cls.grupo_pos_user],
        )
        cls.perfil_estoque = cls._novo_perfil(
            'Perfil Estoque Aplicação', [cls.grupo_stock_user],
        )
        cls.usuario = cls._novo_usuario('aplicacao_usuario', cls.grupo_user)
        cls.grupo_externo = cls._novo_grupo('Externo Aplicação')

    def _plano(self, atribuir=(), retirar=()):
        return self._previa(self.usuario, atribuir, retirar)

    def _aplicar(self, atribuir, retirar, assinatura, usuario_servico=None):
        return self._servico(usuario_servico or self.tecnico).aplicar(
            self.usuario.id, list(atribuir), list(retirar), assinatura,
        )

    def _vinculo(self, perfil):
        return self.env['acessos.vinculo'].search([
            ('usuario_id', '=', self.usuario.id),
            ('perfil_id', '=', perfil.id),
        ])

    # ── Fluxo feliz e histórico ──────────────────────────────────────────────
    def test_aplicar_grava_grupos_vinculo_e_historico(self):
        plano = self._plano(atribuir=[self.perfil.id])

        resultado = self._aplicar([self.perfil.id], [], plano['assinatura'])

        self.assertIn(self.grupo_pos_user.id, self.usuario.groups_id.ids)
        vinculo = self._vinculo(self.perfil)
        self.assertTrue(vinculo)
        self.assertEqual(
            vinculo.grupos_aplicados_ids.ids, [self.grupo_pos_user.id],
        )

        historico = self.env['acessos.historico'].browse(
            resultado['historico_id']
        )
        self.assertTrue(historico.exists())
        self.assertEqual(historico.autor_id, self.tecnico)
        self.assertEqual(historico.usuario_id, self.usuario)
        self.assertEqual(historico.tipo, 'aplicar')
        self.assertEqual(historico.perfil_ids.ids, [self.perfil.id])
        self.assertTrue(historico.data)
        self.assertTrue(historico.antes)
        self.assertTrue(historico.depois)
        nome_grupo = self.grupo_pos_user.full_name or self.grupo_pos_user.name
        self.assertIn(nome_grupo, historico.grupos_adicionados)

    def test_aplicacao_preserva_grupo_fora_de_controle(self):
        self.usuario.write({'groups_id': [(4, self.grupo_externo.id)]})
        plano = self._plano(atribuir=[self.perfil.id])

        self._aplicar([self.perfil.id], [], plano['assinatura'])

        self.assertIn(self.grupo_externo.id, self.usuario.groups_id.ids)
        self.assertNotIn(
            self.grupo_externo.id,
            self._vinculo(self.perfil).grupos_aplicados_ids.ids,
        )

    def test_resumo_perfis_na_pessoas(self):
        plano = self._plano(atribuir=[self.perfil.id])
        self._aplicar([self.perfil.id], [], plano['assinatura'])
        self.env.invalidate_all()

        resumo = self.usuario.with_user(self.tecnico).acessos_perfis_resumo
        self.assertIn(self.perfil.name, resumo)
        # Quem não administra não vê nada — nem erro na leitura. O cache do
        # campo computado é por transação: invalida antes de trocar o usuário.
        self.env.invalidate_all()
        sem_acesso = self.usuario.with_user(self.funcional).acessos_perfis_resumo
        self.assertEqual(sem_acesso, '')

    # ── Revalidação da prévia ────────────────────────────────────────────────
    def test_previa_desatualizada_por_mudanca_do_usuario(self):
        plano = self._plano(atribuir=[self.perfil.id])
        self.usuario.write({'groups_id': [(4, self.grupo_stock_user.id)]})

        with self.assertRaises(UserError):
            self._aplicar([self.perfil.id], [], plano['assinatura'])

        self.assertNotIn(self.grupo_pos_user.id, self.usuario.groups_id.ids)
        self.assertFalse(self._vinculo(self.perfil))

    def test_previa_desatualizada_por_mudanca_do_perfil(self):
        plano = self._plano(atribuir=[self.perfil.id])
        self.perfil.write({'groups_ids': [(4, self.grupo_stock_user.id)]})

        with self.assertRaises(UserError):
            self._aplicar([self.perfil.id], [], plano['assinatura'])

        self.assertNotIn(self.grupo_pos_user.id, self.usuario.groups_id.ids)

    def test_assinatura_e_obrigatoria(self):
        with self.assertRaises(UserError):
            self._aplicar([self.perfil.id], [], None)

        self.assertNotIn(self.grupo_pos_user.id, self.usuario.groups_id.ids)

    # ── Atomicidade ──────────────────────────────────────────────────────────
    def test_falha_no_historico_nao_deixa_parcial(self):
        plano = self._plano(atribuir=[self.perfil.id])
        grupos_antes = set(self.usuario.groups_id.ids)
        vinculos_antes = self.env['acessos.vinculo'].search_count([
            ('usuario_id', '=', self.usuario.id),
        ])
        historicos_antes = self.env['acessos.historico'].search_count([])

        with patch.object(
            AcessosServico, '_registrar_historico',
            side_effect=UserError('falha forçada no histórico'),
        ):
            with self.assertRaises(UserError):
                with self.env.cr.savepoint():
                    self._aplicar([self.perfil.id], [], plano['assinatura'])

        self.env.invalidate_all()
        self.assertEqual(set(self.usuario.groups_id.ids), grupos_antes)
        self.assertEqual(
            self.env['acessos.vinculo'].search_count([
                ('usuario_id', '=', self.usuario.id),
            ]),
            vinculos_antes,
        )
        self.assertEqual(
            self.env['acessos.historico'].search_count([]),
            historicos_antes,
        )

    # ── Histórico imutável ───────────────────────────────────────────────────
    def test_historico_nao_edita_nem_exclui(self):
        plano = self._plano(atribuir=[self.perfil.id])
        resultado = self._aplicar([self.perfil.id], [], plano['assinatura'])
        historico = self.env['acessos.historico'].browse(
            resultado['historico_id']
        )

        with self.assertRaises(UserError):
            historico.write({'resumo': 'adulterado'})
        with self.assertRaises(UserError):
            historico.unlink()

        vazio = self.env['acessos.historico'].with_user(self.tecnico).browse()
        with self.assertRaises(AccessError):
            vazio.check_access('write')
        with self.assertRaises(AccessError):
            vazio.check_access('unlink')
        vazio.check_access('create')  # criação pelo serviço é permitida

    # ── Empresas e isolamento fiscal ─────────────────────────────────────────
    def test_empresas_e_regra_fiscal_preservadas(self):
        usuario = self._novo_usuario(
            'aplicacao_usuario_empresas', self.grupo_user,
            empresas=[self.env.company, self.empresa_b],
        )
        antes = usuario.company_ids.ids
        plano = self._previa(usuario, atribuir=[self.perfil.id])

        self._servico(self.tecnico).aplicar(
            usuario.id, [self.perfil.id], [], plano['assinatura'],
        )

        self.assertEqual(usuario.company_ids.ids, antes)
        regra = self.env.ref('meu_modulo_fiscal.rule_nfe_documento_empresa')
        self.assertIn('company_id', regra.domain_force)

    # ── Guarda ───────────────────────────────────────────────────────────────
    def test_nao_autorizado_recusado(self):
        plano = self._plano(atribuir=[self.perfil.id])
        with self.assertRaises(AccessError):
            self._aplicar(
                [self.perfil.id], [], plano['assinatura'],
                usuario_servico=self.funcional,
            )

    def test_conta_protegida_recusada(self):
        with self.assertRaises(UserError):
            self._servico().aplicar(
                self.tecnico.id, [self.perfil.id], [], 'assinatura-qualquer',
            )

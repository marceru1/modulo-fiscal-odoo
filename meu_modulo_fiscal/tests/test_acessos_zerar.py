# -*- coding: utf-8 -*-
"""Operação de baseline "zerar" (ticket 11 / DEC-008).

Seam: métodos públicos ``acessos.servico.previsualizar_zerar`` e
``acessos.servico.zerar`` no ORM real, com ``with_user`` e contas nativas
distintas. A operação é auditada (prévia + histórico na mesma transação),
preserva login e contas de administração, limpa o template
``base.default_user`` e nunca roda no install/upgrade.
"""

from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase

from .acessos_helper import AcessosCenarioMixin


class TestAcessosZerar(AcessosCenarioMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._preparar_acessos()
        cls.template = cls.env.ref('base.default_user')
        cls.usuario = cls._novo_usuario('zerar_usuario', cls.grupo_user)
        cls.usuario.write({
            'groups_id': [
                Command.link(cls.grupo_pos_user.id),
                Command.link(cls.grupo_stock_user.id),
            ],
        })
        cls.arquivado = cls._novo_usuario('zerar_arquivado', cls.grupo_user)
        cls.arquivado.write({
            'groups_id': [Command.link(cls.grupo_stock_user.id)],
            'active': False,
        })
        cls.perfil = cls._novo_perfil('Perfil Zerar', [cls.grupo_pos_user])

    # ── Helpers ──────────────────────────────────────────────────────────────
    def _ids_preservados(self):
        grupo = self.env.ref('base.group_user')
        return set(grupo.ids) | set(grupo.trans_implied_ids.ids)

    def _previa(self):
        return self._servico(self.tecnico).previsualizar_zerar()

    def _zerar(self, assinatura, usuario=None):
        return self._servico(usuario or self.tecnico).zerar(assinatura)

    def _historico_zerar(self):
        return self.env['acessos.historico'].search(
            [('tipo', '=', 'zerar')], order='id',
        )

    def _item_afetado(self, dados, usuario):
        return next(
            item for item in dados['afetados'] if item['id'] == usuario.id
        )

    # ── Prévia sem efeito ────────────────────────────────────────────────────
    def test_previa_nao_altera_nada(self):
        usuario_antes = set(self.usuario.groups_id.ids)
        template_antes = set(self.template.groups_id.ids)
        historico_antes = self.env['acessos.historico'].search_count([])

        dados = self._previa()

        self.assertTrue(dados['assinatura'])
        self.assertIn(
            self.grupo_user.id,
            {item['id'] for item in dados['grupos_preservados']},
        )
        item = self._item_afetado(dados, self.usuario)
        self.assertIn(
            self.grupo_pos_user.id,
            {grupo['id'] for grupo in item['grupos_removidos']},
        )
        self.assertIn(
            self.tecnico.id, {item['id'] for item in dados['preservados']},
        )
        self.assertIn(
            self.funcional.id, {item['id'] for item in dados['preservados']},
        )
        self.assertTrue(dados['template']['grupos_removidos'])

        self.env.invalidate_all()
        self.assertEqual(set(self.usuario.groups_id.ids), usuario_antes)
        self.assertEqual(set(self.template.groups_id.ids), template_antes)
        self.assertEqual(
            self.env['acessos.historico'].search_count([]), historico_antes,
        )

    def test_previa_inclui_usuario_arquivado_sem_tocar(self):
        dados = self._previa()

        item = self._item_afetado(dados, self.arquivado)
        self.assertFalse(item['ativo'])
        self.assertIn(
            self.grupo_stock_user.id,
            {grupo['id'] for grupo in item['grupos_removidos']},
        )

    # ── Execução ─────────────────────────────────────────────────────────────
    def test_zerar_remove_grupos_preserva_login_e_contas_admin(self):
        preservados = self._ids_preservados()
        protegidos = [
            self.tecnico,
            self.funcional,
            self.env.ref('base.user_admin'),
            self.env.ref('base.user_root'),
        ]
        antes_protegidos = {
            usuario.id: set(usuario.groups_id.ids) for usuario in protegidos
        }
        empresas_antes = self.usuario.company_ids.ids

        dados = self._previa()
        resultado = self._zerar(dados['assinatura'])

        self.env.invalidate_all()
        self.assertEqual(set(self.usuario.groups_id.ids), preservados)
        self.assertEqual(set(self.arquivado.groups_id.ids), preservados)
        for usuario in protegidos:
            self.assertEqual(
                set(usuario.groups_id.ids),
                antes_protegidos[usuario.id],
                'conta protegida foi alterada: %s' % usuario.login,
            )
        self.assertEqual(set(self.template.groups_id.ids), preservados)
        self.assertEqual(self.usuario.company_ids.ids, empresas_antes)
        self.assertGreaterEqual(resultado['alterados'], 2)
        self.assertGreater(resultado['template_grupos_removidos'], 0)

    def test_novo_usuario_nasce_sem_grupos_de_fabrica(self):
        dados = self._previa()
        self._zerar(dados['assinatura'])

        novo = self.env['res.users'].create({
            'name': 'Novo Zerar',
            'login': 'novo_zerar_baseline',
            'company_ids': [Command.set([self.env.company.id])],
        })

        self.assertEqual(set(novo.groups_id.ids), self._ids_preservados())
        self.assertNotIn(self.grupo_pos_user.id, novo.groups_id.ids)
        self.assertNotIn(self.grupo_stock_user.id, novo.groups_id.ids)

    def test_admin_com_grupo_extra_nao_e_tocado(self):
        self.tecnico.write({
            'groups_id': [Command.link(self.grupo_pos_user.id)],
        })
        antes = set(self.tecnico.groups_id.ids)

        dados = self._previa()
        self._zerar(dados['assinatura'])

        self.assertEqual(set(self.tecnico.groups_id.ids), antes)

    def test_acls_regras_e_herancas_intactas(self):
        acls_antes = sorted(self.env['ir.model.access'].search([]).ids)
        regras_antes = sorted(
            self.env['ir.rule'].with_context(active_test=False).search([]).ids
        )
        implied_antes = sorted(self.env.ref('base.group_user').implied_ids.ids)
        regra_fiscal = self.env.ref(
            'meu_modulo_fiscal.rule_nfe_documento_empresa'
        )
        dominio_antes = regra_fiscal.domain_force

        dados = self._previa()
        self._zerar(dados['assinatura'])

        self.assertEqual(
            sorted(self.env['ir.model.access'].search([]).ids), acls_antes,
        )
        self.assertEqual(
            sorted(self.env['ir.rule'].with_context(
                active_test=False
            ).search([]).ids),
            regras_antes,
        )
        self.assertEqual(
            sorted(self.env.ref('base.group_user').implied_ids.ids),
            implied_antes,
        )
        self.assertEqual(regra_fiscal.domain_force, dominio_antes)

    # ── Histórico ────────────────────────────────────────────────────────────
    def test_historico_auditado_por_usuario_e_resumo(self):
        dados = self._previa()
        resultado = self._zerar(dados['assinatura'])

        registros = self._historico_zerar()
        self.assertEqual(len(registros), len(resultado['historico_ids']))

        resumos = registros.filtered(lambda registro: not registro.usuario_id)
        self.assertEqual(len(resumos), 1)
        self.assertIn('Baseline zerado', resumos.resumo)
        self.assertEqual(resumos.autor_id, self.tecnico)

        por_usuario = registros.filtered(lambda registro: registro.usuario_id)
        self.assertIn(self.usuario.id, por_usuario.usuario_id.ids)
        self.assertIn(self.arquivado.id, por_usuario.usuario_id.ids)

        entrada = por_usuario.filtered(
            lambda registro: registro.usuario_id == self.usuario
        )[:1]
        self.assertEqual(entrada.autor_id, self.tecnico)
        self.assertEqual(entrada.tipo, 'zerar')
        self.assertEqual(entrada.assinatura_previa, dados['assinatura'])
        nome_pos = self.grupo_pos_user.full_name or self.grupo_pos_user.name
        self.assertIn(nome_pos, entrada.grupos_removidos)
        self.assertTrue(entrada.antes)
        self.assertTrue(entrada.depois)

    def test_falha_no_historico_nao_deixa_parcial(self):
        dados = self._previa()
        usuario_antes = set(self.usuario.groups_id.ids)
        template_antes = set(self.template.groups_id.ids)
        classe = type(self.env['acessos.servico'])

        with patch.object(
            classe, '_registrar_historico_zerar',
            side_effect=UserError('falha forçada no histórico'),
        ):
            with self.assertRaises(UserError):
                with self.env.cr.savepoint():
                    self._zerar(dados['assinatura'])

        self.env.invalidate_all()
        self.assertEqual(set(self.usuario.groups_id.ids), usuario_antes)
        self.assertEqual(set(self.template.groups_id.ids), template_antes)
        self.assertFalse(self._historico_zerar())

    # ── Revalidação da prévia ────────────────────────────────────────────────
    def test_previa_desatualizada_por_mudanca_de_usuario(self):
        dados = self._previa()
        self.usuario.write({
            'groups_id': [Command.link(self.grupo_consulta_vendas.id)],
        })

        with self.assertRaises(UserError):
            self._zerar(dados['assinatura'])

        self.assertIn(self.grupo_pos_user.id, self.usuario.groups_id.ids)
        self.assertFalse(self._historico_zerar())

    def test_previa_desatualizada_por_mudanca_do_template(self):
        dados = self._previa()
        self.template.write({
            'groups_id': [Command.link(self.grupo_consulta_vendas.id)],
        })

        with self.assertRaises(UserError):
            self._zerar(dados['assinatura'])

        self.assertIn(self.grupo_pos_user.id, self.usuario.groups_id.ids)

    def test_assinatura_e_obrigatoria(self):
        with self.assertRaises(UserError):
            self._zerar(None)

        self.assertIn(self.grupo_pos_user.id, self.usuario.groups_id.ids)
        self.assertFalse(self._historico_zerar())

    def test_segunda_execucao_e_noop_auditada(self):
        dados = self._previa()
        self._zerar(dados['assinatura'])
        self.env.invalidate_all()

        dados2 = self._previa()
        self.assertFalse(dados2['tem_alteracao'])
        self.assertEqual(dados2['totais']['grupos_removidos'], 0)
        self.assertFalse(dados2['template']['grupos_removidos'])

        antes = self._historico_zerar()
        resultado = self._zerar(dados2['assinatura'])
        novos = self._historico_zerar() - antes

        self.assertEqual(resultado['alterados'], 0)
        self.assertEqual(set(self.usuario.groups_id.ids), self._ids_preservados())
        self.assertEqual(len(novos), 1)
        self.assertFalse(novos.usuario_id)

    # ── Vínculos de perfil ───────────────────────────────────────────────────
    def test_vinculos_permanecem_sem_apagar_historico(self):
        self._aplicar_direto(self.usuario, [self.perfil])
        vinculo = self.env['acessos.vinculo'].search([
            ('usuario_id', '=', self.usuario.id),
            ('perfil_id', '=', self.perfil.id),
        ])
        snapshot = vinculo.grupos_aplicados_ids.ids

        dados = self._previa()
        self.assertIn(
            self.perfil.name,
            {item['perfil_nome'] for item in dados['vinculos']},
        )

        self._zerar(dados['assinatura'])
        self.env.invalidate_all()

        self.assertTrue(vinculo.exists())
        self.assertEqual(vinculo.grupos_aplicados_ids.ids, snapshot)
        self.assertNotIn(self.grupo_pos_user.id, self.usuario.groups_id.ids)
        entrada = self._historico_zerar().filtered(
            lambda registro: registro.usuario_id == self.usuario
        )[:1]
        self.assertIn(self.perfil.id, entrada.perfil_ids.ids)

    def test_vinculo_desatualizado_apos_zerar_e_reaplicavel(self):
        self._aplicar_direto(self.usuario, [self.perfil])
        vinculo = self.env['acessos.vinculo'].search([
            ('usuario_id', '=', self.usuario.id),
            ('perfil_id', '=', self.perfil.id),
        ])
        dados = self._previa()

        self._zerar(dados['assinatura'])
        self.env.invalidate_all()
        self.assertTrue(vinculo.desatualizado)

        servico = self._servico(self.tecnico)
        plano = servico.previsualizar(
            self.usuario.id, [self.perfil.id], [self.perfil.id],
        )
        servico.reaplicar(
            self.usuario.id, [self.perfil.id], plano['assinatura'],
        )
        self.env.invalidate_all()

        self.assertFalse(vinculo.desatualizado)
        self.assertIn(self.grupo_pos_user.id, self.usuario.groups_id.ids)

    # ── Guarda ───────────────────────────────────────────────────────────────
    def test_admin_funcional_nao_administra_o_zerar(self):
        servico = self._servico(self.funcional)
        with self.assertRaises(AccessError):
            servico.previsualizar_zerar()
        with self.assertRaises(AccessError):
            servico.zerar('assinatura-qualquer')

    def test_usuario_comum_nao_administra_o_zerar(self):
        servico = self._servico(self.usuario)
        with self.assertRaises(AccessError):
            servico.previsualizar_zerar()
        with self.assertRaises(AccessError):
            servico.zerar('assinatura-qualquer')

    def test_wizard_respeita_a_guarda(self):
        with self.assertRaises(AccessError):
            self.env['acessos.zerar'].with_user(self.funcional).create({})
        with self.assertRaises(AccessError):
            self.env['acessos.zerar'].with_user(self.usuario).create({})

    # ── Entrada no painel Pessoas ────────────────────────────────────────────
    def test_acao_do_painel_pessoas_existe(self):
        acao = self.env.ref('meu_modulo_fiscal.action_acessos_zerar')
        self.assertEqual(acao.res_model, 'acessos.zerar')
        self.assertEqual(acao.target, 'new')

        formulario = self.env.ref(
            'meu_modulo_fiscal.view_acessos_zerar_form'
        )
        self.assertIn('action_previsualizar', formulario.arch)
        self.assertIn('action_zerar', formulario.arch)

        pessoas = self.env.ref('meu_modulo_fiscal.view_acessos_pessoas_list')
        self.assertIn('Zerar acessos (baseline)', pessoas.arch)

    # ── Nunca automático no install/upgrade ──────────────────────────────────
    def test_sem_chamada_automatica_no_upgrade(self):
        registros = self.env['ir.model.data'].search([
            ('module', '=', 'meu_modulo_fiscal'),
            ('model', 'in', ['res.users', 'acessos.zerar']),
        ])
        self.assertFalse(registros)
        self.assertFalse(self.env['ir.cron'].search([
            ('code', 'ilike', 'zerar'),
        ]))
        self.assertFalse(self.env['ir.actions.server'].search([
            ('code', 'ilike', 'zerar'),
        ]))

        caminho_manifesto = (
            __file__.rsplit('/tests/', 1)[0] + '/__manifest__.py'
        )
        with open(caminho_manifesto, encoding='utf-8') as arquivo:
            conteudo = arquivo.read()
        self.assertNotIn("'post_init_hook'", conteudo)
        self.assertNotIn("'post_load'", conteudo)

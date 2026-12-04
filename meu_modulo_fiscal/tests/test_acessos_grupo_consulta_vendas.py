# -*- coding: utf-8 -*-
"""Grupo "Consulta de vendas" — leitura isolada por empresa (ticket 05).

Seam: ``pos.order.get_vendas_caixa_dia`` no ORM real com ``with_user`` e
empresas distintas, mais o próprio motor nativo de ACL/record rules (sem
simulação). O grupo concede SOMENTE leitura; a escrita continua vindo apenas
de quem tem o grupo nativo do PDV (as permissões do Odoo são aditivas —
https://www.odoo.com/documentation/18.0/developer/reference/backend/security.html).
"""

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase

TZ = "America/Manaus"
DIA = "2026-11-10"

# Modelos lidos pela consulta, pelo detalhe da venda e pela análise do PDV.
MODELOS_LEITURA = (
    'pos.order',
    'pos.order.line',
    'pos.session',
    'pos.config',
    'pos.payment',
    'pos.payment.method',
    'report.pos.order',
)

# Modelos em que o grupo NÃO pode escrever, criar nem excluir.
MODELOS_SEM_ESCRITA = (
    'pos.order',
    'pos.order.line',
    'pos.session',
    'pos.config',
    'pos.payment',
    'pos.payment.method',
)


class TestAcessosGrupoConsultaVendas(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_consulta = cls.env.ref(
            'meu_modulo_fiscal.group_consulta_vendas'
        )
        cls.empresa_a = cls.env.company
        cls.empresa_b = cls.env['res.company'].create({
            'name': 'Empresa B Consulta de Vendas',
        })

        cls.caixa_a, cls.sessao_a = cls._novo_caixa(
            cls.empresa_a, 'Caixa A', 'CA'
        )
        cls.caixa_b, cls.sessao_b = cls._novo_caixa(
            cls.empresa_b, 'Caixa B', 'CB'
        )

        cls.pedido_a = cls._criar_pedido(cls.sessao_a, valor=100.0)
        cls.pedido_b = cls._criar_pedido(cls.sessao_b, valor=250.0)

        cls.usuario = cls.env['res.users'].create({
            'name': 'Consulta de Vendas Teste',
            'login': 'consulta_vendas_teste',
            'company_id': cls.empresa_a.id,
            'company_ids': [(6, 0, [cls.empresa_a.id])],
            'groups_id': [(6, 0, [cls.grupo_user.id, cls.grupo_consulta.id])],
        })
        # Mesmo perfil de loja, mas sem o grupo de consulta.
        cls.sem_grupo = cls.env['res.users'].create({
            'name': 'Sem Consulta de Vendas Teste',
            'login': 'sem_consulta_vendas_teste',
            'company_id': cls.empresa_a.id,
            'company_ids': [(6, 0, [cls.empresa_a.id])],
            'groups_id': [(6, 0, [cls.grupo_user.id])],
        })

    @classmethod
    def _novo_caixa(cls, empresa, nome, codigo):
        # Journal explícito da empresa: o default do pos.config vem da
        # empresa do usuário que cria (aqui, a A) e quebraria o check_company.
        journal = cls.env['account.journal'].create({
            'name': 'Journal %s' % nome,
            'code': codigo,
            'type': 'sale',
            'company_id': empresa.id,
        })
        metodo = cls.env['pos.payment.method'].create({
            'name': 'Dinheiro %s' % nome,
            'company_id': empresa.id,
        })
        caixa = cls.env['pos.config'].create({
            'name': nome,
            'company_id': empresa.id,
            'journal_id': journal.id,
            'invoice_journal_id': journal.id,
            'payment_method_ids': [(4, metodo.id)],
        })
        sessao = cls.env['pos.session'].create({
            'config_id': caixa.id,
            'user_id': cls.env.uid,
        })
        sessao.action_pos_session_open()
        return caixa, sessao

    @classmethod
    def _criar_pedido(cls, sessao, valor):
        return cls.env['pos.order'].create({
            'session_id': sessao.id,
            'date_order': DIA + ' 12:00:00',
            'state': 'paid',
            'amount_total': valor,
            'amount_tax': 0.0,
            'amount_paid': valor,
            'amount_return': 0.0,
        })

    def _consultar(self, usuario, config_ids):
        return (
            self.env['pos.order']
            .with_user(usuario)
            .with_context(tz=TZ)
            .get_vendas_caixa_dia(config_ids, [DIA])
        )

    # ── Leitura e isolamento por empresa ─────────────────────────────────────
    def test_grupo_le_modelos_da_consulta(self):
        for modelo in MODELOS_LEITURA:
            with self.subTest(modelo=modelo):
                # Recordset vazio: confere a ACL do modelo, não registros.
                self.env[modelo].with_user(self.usuario).browse().check_access(
                    'read'
                )

    def test_usuario_do_grupo_executa_consulta(self):
        resultado = self._consultar(self.usuario, [self.caixa_a.id])
        self.assertEqual([venda['id'] for venda in resultado['vendas']],
                         [self.pedido_a.id])

    def test_consulta_nao_alcanca_empresa_nao_permitida(self):
        # O caixa da outra empresa nem aparece no search do usuário.
        with self.assertRaises(UserError):
            self._consultar(self.usuario, [self.caixa_b.id])

    def test_busca_direta_so_devolve_empresa_permitida(self):
        # Não assume base vazia: a base de teste pode ter pedidos legítimos da
        # empresa A. O que importa é o isolamento — nada da empresa B.
        pedidos = self.env['pos.order'].with_user(self.usuario).search([])

        self.assertIn(self.pedido_a, pedidos)
        self.assertNotIn(self.pedido_b, pedidos)
        self.assertTrue(
            all(pedido.company_id == self.empresa_a for pedido in pedidos)
        )

    # ── Somente leitura ──────────────────────────────────────────────────────
    def test_grupo_nao_escreve_cria_nem_exclui(self):
        for modelo in MODELOS_SEM_ESCRITA:
            with self.subTest(modelo=modelo):
                vazio = self.env[modelo].with_user(self.usuario).browse()
                for operacao in ('write', 'create', 'unlink'):
                    with self.assertRaises(AccessError):
                        vazio.check_access(operacao)

    def test_escrita_em_pedido_negada(self):
        with self.assertRaises(AccessError):
            self.pedido_a.with_user(self.usuario).write({'amount_total': 0.0})

    def test_usuario_sem_grupo_recebe_erro_de_acesso(self):
        with self.assertRaises(AccessError):
            self._consultar(self.sem_grupo, [self.caixa_a.id])

    # ── Navegação ────────────────────────────────────────────────────────────
    def _menus_visiveis(self, usuario):
        # Mesmo caminho do cliente web: search em ir.ui.menu passa por
        # _filter_visible_menus (grupos do usuário).
        return set(self.env['ir.ui.menu'].with_user(usuario).search([]).ids)

    def test_menu_da_consulta_visivel_para_o_grupo(self):
        menus = self._menus_visiveis(self.usuario)
        for xmlid in (
            'menu_consulta_vendas_perfil',
            'menu_consulta_vendas_perfil_dia',
            'menu_consulta_vendas_perfil_analise',
        ):
            with self.subTest(menu=xmlid):
                self.assertIn(
                    self.env.ref('meu_modulo_fiscal.' + xmlid).id, menus
                )

    def test_menu_da_consulta_oculto_sem_o_grupo(self):
        menus = self._menus_visiveis(self.sem_grupo)
        self.assertNotIn(
            self.env.ref('meu_modulo_fiscal.menu_consulta_vendas_perfil').id,
            menus,
        )

    # ── Install/upgrade seguro ───────────────────────────────────────────────
    def test_grupo_criado_sem_atribuicao_nem_heranca(self):
        # Install/upgrade cria o grupo sem atribuí-lo a ninguém: o único
        # usuário com ele é o criado por este teste. E não herda o PDV
        # (herdar group_pos_user concederia escrita).
        self.assertEqual(self.grupo_consulta.users, self.usuario)
        self.assertFalse(self.grupo_consulta.implied_ids)

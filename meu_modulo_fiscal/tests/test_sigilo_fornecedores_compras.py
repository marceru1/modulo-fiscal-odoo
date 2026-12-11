# -*- coding: utf-8 -*-
"""Sigilo de fornecedores em pedidos de compra (ticket 05).

Seam: ORM real (``TransactionCase`` + ``with_user``). Duas camadas:
1) record rules NON-GLOBAL em ``purchase.order`` e ``purchase.order.line``
   escondem o pedido/linha do fornecedor restrito de quem não tem o grupo de
   negócio (e a exceção pelo grupo libera);
2) guarda de seleção: usar um contato comum (não marcado) como fornecedor é
   recusado com instrução — classificar na ficha primeiro. Empresa própria é a
   exceção.

Semântica do motor em ``odoo/addons/base/models/ir_rule.py:_compute_domain``:
regras de grupo são OR entre si e AND com as globais.
"""

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase

GRUPO_SIGILO = 'meu_modulo_fiscal.grupo_fornecedores_sigilosos'


class TestSigiloFornecedoresCompras(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_compras = cls.env.ref('purchase.group_purchase_user')
        cls.grupo_sigilo = cls.env.ref(GRUPO_SIGILO)

        cls.fornecedor_restrito = cls.env['res.partner'].create({
            'name': 'Fornecedor Restrito Compras Teste',
            'is_company': True,
            'x_fornecedor_restrito': True,
        })
        cls.contato_comum = cls.env['res.partner'].create({
            'name': 'Contato Comum Compras Teste',
            'is_company': True,
        })
        cls.empresa_propria = cls.env.company.partner_id

        cls.produto = cls.env['product.product'].create({
            'name': 'Produto Sigilo Compras Teste',
            'type': 'consu',
        })

        # Criados como superusuário: a guarda e as regras não interferem.
        cls.pedido_restrito = cls.env['purchase.order'].create({
            'partner_id': cls.fornecedor_restrito.id,
        })
        cls.linha_restrita = cls.env['purchase.order.line'].create({
            'order_id': cls.pedido_restrito.id,
            'product_id': cls.produto.id,
            'product_qty': 1.0,
            'price_unit': 10.0,
        })

        def novo_usuario(login, grupos):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'groups_id': [(6, 0, [grupo.id for grupo in grupos])],
                'company_id': cls.env.company.id,
                'company_ids': [(6, 0, [cls.env.company.id])],
            })

        cls.sem_sigilo = novo_usuario(
            'compras_sem_sigilo', [cls.grupo_user, cls.grupo_compras]
        )
        cls.com_sigilo = novo_usuario(
            'compras_com_sigilo',
            [cls.grupo_user, cls.grupo_compras, cls.grupo_sigilo],
        )

    # ── Leitura: pedido e linha ──────────────────────────────────────────────
    def test_sem_sigilo_nao_ve_pedido(self):
        pedidos = self.env['purchase.order'].with_user(self.sem_sigilo).search([
            ('id', '=', self.pedido_restrito.id),
        ])
        self.assertFalse(pedidos)

    def test_sem_sigilo_nao_ve_linha(self):
        linhas = self.env['purchase.order.line'].with_user(
            self.sem_sigilo
        ).search([
            ('id', '=', self.linha_restrita.id),
        ])
        self.assertFalse(linhas)

    def test_com_sigilo_ve_pedido_e_linha(self):
        self.assertEqual(
            self.env['purchase.order'].with_user(self.com_sigilo).search_count([
                ('id', '=', self.pedido_restrito.id),
            ]),
            1,
        )
        self.assertEqual(
            self.env['purchase.order.line'].with_user(
                self.com_sigilo
            ).search_count([
                ('id', '=', self.linha_restrita.id),
            ]),
            1,
        )

    # ── Guarda de seleção ("bloqueia e instrui") ────────────────────────────
    def test_contato_comum_bloqueado(self):
        with self.assertRaises(UserError):
            self.env['purchase.order'].create({
                'partner_id': self.contato_comum.id,
            })

    def test_troca_para_contato_comum_bloqueada(self):
        pedido = self.env['purchase.order'].create({
            'partner_id': self.fornecedor_restrito.id,
        })
        with self.assertRaises(UserError):
            pedido.write({'partner_id': self.contato_comum.id})

    def test_empresa_propria_permitida(self):
        pedido = self.env['purchase.order'].create({
            'partner_id': self.empresa_propria.id,
        })
        self.assertTrue(pedido.exists())

    # ── Regra de criação: usuário sem o grupo não cria com restrito ─────────
    def test_sem_sigilo_nao_cria_com_restrito(self):
        with self.assertRaises(AccessError):
            self.env['purchase.order'].with_user(self.sem_sigilo).create({
                'partner_id': self.fornecedor_restrito.id,
            })

    # ── Relatório/pivot de compras (superfície derivada) ────────────────────
    def test_sem_sigilo_nao_ve_relatorio(self):
        linhas = self.env['purchase.report'].with_user(self.sem_sigilo).search([
            ('order_id', '=', self.pedido_restrito.id),
        ])
        self.assertFalse(linhas)

    def test_com_sigilo_ve_relatorio(self):
        linhas = self.env['purchase.report'].with_user(self.com_sigilo).search([
            ('order_id', '=', self.pedido_restrito.id),
        ])
        self.assertTrue(linhas)

    # ── Regras non-global ────────────────────────────────────────────────────
    def test_regras_sao_de_grupo_e_nao_globais(self):
        pares = (
            ('rule_fornecedor_purchase_order_padrao', self.grupo_user),
            ('rule_fornecedor_purchase_order_excecao', self.grupo_sigilo),
            ('rule_fornecedor_purchase_order_line_padrao', self.grupo_user),
            ('rule_fornecedor_purchase_order_line_excecao', self.grupo_sigilo),
            ('rule_fornecedor_purchase_report_padrao', self.grupo_user),
            ('rule_fornecedor_purchase_report_excecao', self.grupo_sigilo),
            ('rule_fornecedor_bill_union_padrao', self.grupo_user),
            ('rule_fornecedor_bill_union_excecao', self.grupo_sigilo),
        )
        for xmlid, grupo in pares:
            with self.subTest(regra=xmlid):
                regra = self.env.ref('meu_modulo_fiscal.' + xmlid)
                self.assertEqual(regra.groups, grupo)
                if xmlid.endswith('_padrao'):
                    self.assertIn('x_restrito_efetivo', regra.domain_force)
                else:
                    self.assertIn('id', regra.domain_force)

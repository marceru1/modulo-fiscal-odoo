# -*- coding: utf-8 -*-
"""Criação de fornecedor nasce restrita em qualquer entrada (ticket 06).

Seam: ORM real (``TransactionCase`` + ``with_user``). O ponto delicado é o
MRO: este módulo carrega depois do ``account``, então nosso ``create`` roda
ANTES do ``create`` do ``account`` — que injeta ``supplier_rank = 1`` a partir
do contexto ``res_partner_search_mode='supplier'`` DENTRO do ``super()``
(``addons/account/models/partner.py:817-828``). Por isso a detecção aceita
tanto o rank explícito nos vals quanto o contexto da ação.
"""

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase

GRUPO_SIGILO = 'meu_modulo_fiscal.grupo_fornecedores_sigilosos'


class TestSigiloCriacaoFornecedor(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_sigilo = cls.env.ref(GRUPO_SIGILO)

        cls.com_permissao = cls.env['res.users'].create({
            'name': 'Criação CEO',
            'login': 'sigilo_criacao_ceo',
            'groups_id': [(6, 0, [cls.grupo_user.id, cls.grupo_sigilo.id])],
            'company_id': cls.env.company.id,
            'company_ids': [(6, 0, [cls.env.company.id])],
        })
        cls.sem_permissao = cls.env['res.users'].create({
            'name': 'Criação Operador',
            'login': 'sigilo_criacao_operador',
            'groups_id': [(6, 0, [cls.grupo_user.id])],
            'company_id': cls.env.company.id,
            'company_ids': [(6, 0, [cls.env.company.id])],
        })

    def _criar(self, usuario, vals, modo=None):
        modelo = self.env['res.partner'].with_user(usuario)
        if modo:
            modelo = modelo.with_context(res_partner_search_mode=modo)
        return modelo.create(vals)

    # ── Contexto da ação Novo fornecedor / quick-create ─────────────────────
    def test_contexto_supplier_autorizado_nasce_restrito(self):
        parceiro = self._criar(
            self.com_permissao,
            {'name': 'Fornecedor Novo Autorizado'},
            modo='supplier',
        )
        self.assertTrue(parceiro.x_fornecedor_restrito)
        self.assertTrue(parceiro.x_restrito_efetivo)
        # O rank é injetado pelo account dentro do super; confirma o caminho.
        self.assertEqual(parceiro.supplier_rank, 1)

    def test_contexto_supplier_sem_permissao_recusa(self):
        with self.assertRaises(AccessError):
            self._criar(
                self.sem_permissao,
                {'name': 'Fornecedor Novo Proibido'},
                modo='supplier',
            )
        self.assertFalse(self.env['res.partner'].search([
            ('name', '=', 'Fornecedor Novo Proibido'),
        ]))

    def test_contexto_customer_nao_restrito(self):
        parceiro = self._criar(
            self.com_permissao,
            {'name': 'Cliente Contexto'},
            modo='customer',
        )
        self.assertFalse(parceiro.x_fornecedor_restrito)

    def test_criacao_comum_nao_restrita(self):
        parceiro = self._criar(
            self.com_permissao, {'name': 'Cliente Comum'},
        )
        self.assertFalse(parceiro.x_fornecedor_restrito)

    # ── Rank explícito (importação e demais entradas) ───────────────────────
    def test_supplier_rank_explicito_nasce_restrito(self):
        parceiro = self._criar(self.com_permissao, {
            'name': 'Fornecedor Rank Explicito',
            'supplier_rank': 2,
        })
        self.assertTrue(parceiro.x_fornecedor_restrito)

    def test_supplier_rank_explicito_sem_permissao_recusa(self):
        with self.assertRaises(AccessError):
            self._criar(self.sem_permissao, {
                'name': 'Fornecedor Rank Proibido',
                'supplier_rank': 1,
            })

    def test_rank_zero_explicito_nao_forca(self):
        # A chave presente manda: o account não sobrescreve (0 = não fornecedor).
        parceiro = self._criar(
            self.com_permissao,
            {'name': 'Contato Rank Zero', 'supplier_rank': 0},
            modo='supplier',
        )
        self.assertFalse(parceiro.x_fornecedor_restrito)

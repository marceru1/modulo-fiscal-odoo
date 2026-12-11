# -*- coding: utf-8 -*-
"""Sigilo de fornecedores no vínculo produto × fornecedor (ticket 04).

Seam: ORM real, ``TransactionCase`` + ``with_user``. O ponto sensível é que a
regra de ``product.supplierinfo`` atravessa ``partner_id.x_restrito_efetivo``
como join SQL — o funcionário filtra a linha sem conseguir ler o contato.

ACLs do core: ``base.group_user`` lê ``product.supplierinfo``;
``purchase.group_purchase_manager`` cria/edita. Por isso o "funcionário" usa
``group_purchase_user`` (só leitura) e o "gestor" usa
``group_purchase_manager`` (escrita), sempre sem o grupo de sigilo.
"""

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase

GRUPO_SIGILO = 'meu_modulo_fiscal.grupo_fornecedores_sigilosos'


class TestSigiloFornecedorSupplierinfo(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_sigilo = cls.env.ref(GRUPO_SIGILO)
        cls.grupo_purchase_user = cls.env.ref('purchase.group_purchase_user')
        cls.grupo_purchase_manager = cls.env.ref(
            'purchase.group_purchase_manager'
        )

        # Contatos: um restrito, dois comuns.
        cls.fornecedor_restrito = cls.env['res.partner'].create({
            'name': 'Fornecedor Sigiloso Supplierinfo',
            'is_company': True,
            'x_fornecedor_restrito': True,
        })
        cls.fornecedor_comum = cls.env['res.partner'].create({
            'name': 'Fornecedor Comum Supplierinfo',
            'is_company': True,
        })
        cls.outro_comum = cls.env['res.partner'].create({
            'name': 'Outro Comum Supplierinfo',
            'is_company': True,
        })

        cls.produto = cls.env['product.template'].create({
            'name': 'BLUSA SIGILO 0028',
        })

        # Linhas criadas como superusuário: a guarda e a regra passam.
        cls.linha_restrita = cls.env['product.supplierinfo'].create({
            'partner_id': cls.fornecedor_restrito.id,
            'product_tmpl_id': cls.produto.id,
            'price': 10.0,
        })
        cls.linha_comum = cls.env['product.supplierinfo'].create({
            'partner_id': cls.fornecedor_comum.id,
            'product_tmpl_id': cls.produto.id,
            'price': 20.0,
        })

        def novo_usuario(login, grupos):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'groups_id': [(6, 0, [grupo.id for grupo in grupos])],
                'company_id': cls.env.company.id,
                'company_ids': [(6, 0, [cls.env.company.id])],
            })

        # Funcionário de compras: lê pela ACL do core, sem o sigilo.
        cls.funcionario = novo_usuario(
            'supplierinfo_funcionario',
            [cls.grupo_purchase_user, cls.grupo_user],
        )
        # Gestor de compras sem o sigilo: pode criar/editar pela ACL.
        cls.gestor_sem_sigilo = novo_usuario(
            'supplierinfo_gestor_sem',
            [cls.grupo_purchase_manager, cls.grupo_user],
        )
        # CEO: gestor + permissão de sigilo.
        cls.ceo = novo_usuario(
            'supplierinfo_ceo',
            [cls.grupo_purchase_manager, cls.grupo_user, cls.grupo_sigilo],
        )

    def _buscar(self, usuario):
        return self.env['product.supplierinfo'].with_user(usuario).search([
            ('id', 'in', [self.linha_restrita.id, self.linha_comum.id]),
        ])

    # ── Visibilidade ─────────────────────────────────────────────────────────
    def test_funcionario_nao_ve_linha_restrita(self):
        visiveis = self._buscar(self.funcionario)
        self.assertIn(self.linha_comum, visiveis)
        self.assertNotIn(self.linha_restrita, visiveis)

    def test_funcionario_nao_le_direto(self):
        with self.assertRaises(AccessError):
            self.linha_restrita.with_user(self.funcionario).read(['price'])

    def test_ceo_ve_as_duas(self):
        visiveis = self._buscar(self.ceo)
        self.assertIn(self.linha_comum, visiveis)
        self.assertIn(self.linha_restrita, visiveis)

    # ── Regras non-global ────────────────────────────────────────────────────
    def test_regras_non_global(self):
        padrao = self.env.ref(
            'meu_modulo_fiscal.rule_fornecedor_supplierinfo_padrao'
        )
        excecao = self.env.ref(
            'meu_modulo_fiscal.rule_fornecedor_supplierinfo_excecao'
        )
        # Tem grupo = não global (global é AND e mataria a exceção).
        self.assertEqual(padrao.groups, self.grupo_user)
        self.assertIn('x_restrito_efetivo', padrao.domain_force)
        self.assertEqual(excecao.groups, self.grupo_sigilo)
        self.assertIn('id', excecao.domain_force)

    # ── Guarda "classificar antes" ───────────────────────────────────────────
    def test_vinculo_contato_comum_recusado(self):
        with self.assertRaisesRegex(
            UserError, 'marcado como fornecedor restrito'
        ):
            self.env['product.supplierinfo'].with_user(
                self.gestor_sem_sigilo
            ).create({
                'partner_id': self.fornecedor_comum.id,
                'product_tmpl_id': self.produto.id,
                'price': 30.0,
            })

    def test_edicao_para_contato_comum_recusada(self):
        with self.assertRaisesRegex(
            UserError, 'marcado como fornecedor restrito'
        ):
            self.linha_comum.with_user(self.gestor_sem_sigilo).write({
                'partner_id': self.outro_comum.id,
            })

    def test_ceo_marca_e_vincula(self):
        novo = self.env['res.partner'].create({
            'name': 'Fornecedor Novo CEO',
            'is_company': True,
        })
        novo.with_user(self.ceo).write({'x_fornecedor_restrito': True})
        linha = self.env['product.supplierinfo'].with_user(self.ceo).create({
            'partner_id': novo.id,
            'product_tmpl_id': self.produto.id,
            'price': 50.0,
        })
        self.assertTrue(linha.exists())
        self.assertTrue(novo.x_fornecedor_restrito)

    # ── Regra na escrita (não é a guarda) ────────────────────────────────────
    def test_gestor_sem_sigilo_nao_edita_linha_restrita(self):
        with self.assertRaises(AccessError):
            self.linha_restrita.with_user(self.gestor_sem_sigilo).write({
                'price': 11.0,
            })

    def test_gestor_sem_sigilo_nao_cria_vinculo_restrito(self):
        # A guarda passa (contato marcado); quem recusa é a record rule de
        # create — AccessError específico, não UserError.
        with self.assertRaises(AccessError):
            self.env['product.supplierinfo'].with_user(
                self.gestor_sem_sigilo
            ).create({
                'partner_id': self.fornecedor_restrito.id,
                'product_tmpl_id': self.produto.id,
                'price': 30.0,
            })

    # ── Auditoria ────────────────────────────────────────────────────────────
    def test_criacao_gera_rastro_no_contato(self):
        self.env['product.supplierinfo'].create({
            'partner_id': self.fornecedor_restrito.id,
            'product_tmpl_id': self.produto.id,
            'price': 40.0,
        })
        mensagens = self.fornecedor_restrito.message_ids.filtered(
            lambda mensagem: (
                'Vínculo de fornecedor' in (mensagem.body or '')
                and 'BLUSA SIGILO 0028' in (mensagem.body or '')
            )
        )
        self.assertTrue(mensagens)

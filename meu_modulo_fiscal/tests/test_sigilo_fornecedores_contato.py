# -*- coding: utf-8 -*-
"""Sigilo de fornecedores: marca explícita e herança em cadeia (ticket 01).

Seam: ORM real (``TransactionCase`` + ``with_user``). Este ticket é
PREFACTOR: campo, herança, guarda e auditoria. Nenhuma record rule nova aqui
— o bloqueio antigo por ``is_company`` continua ativo e é reescrito no
ticket 02. Por isso os testes de permissão usam um contato Indivíduo: um
usuário ``base.group_user`` sem o grupo antigo ainda não pode escrever em
contato Empresa (regra de 10/12).

Fonte da herança recursiva: ``product.category.complete_name``
(``@api.depends('name', 'parent_id.complete_name')``, ``recursive=True,
store=True``). Fonte da fusão: ``base.partner.merge.automatic.wizard._merge``
— ``_update_values`` já copia a marca própria; a marca herdada é completada
em ``models/base_partner_merge.py``.
"""

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase

GRUPO_SIGILO = 'meu_modulo_fiscal.grupo_fornecedores_sigilosos'


class TestSigiloFornecedorMarca(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_sigilo = cls.env.ref(GRUPO_SIGILO)

        cls.com_permissao = cls.env['res.users'].create({
            'name': 'Sigilo CEO',
            'login': 'sigilo_ceo',
            'groups_id': [(6, 0, [cls.grupo_user.id, cls.grupo_sigilo.id])],
            'company_id': cls.env.company.id,
            'company_ids': [(6, 0, [cls.env.company.id])],
        })
        cls.sem_permissao = cls.env['res.users'].create({
            'name': 'Sigilo Operador',
            'login': 'sigilo_operador',
            'groups_id': [(6, 0, [cls.grupo_user.id])],
            'company_id': cls.env.company.id,
            'company_ids': [(6, 0, [cls.env.company.id])],
        })

        # Indivíduo: a regra antiga (bloqueio de Empresa) não interfere.
        cls.fornecedor = cls.env['res.partner'].create({
            'name': 'Fornecedor Sigiloso Teste',
            'is_company': False,
        })
        cls.representante = cls.env['res.partner'].create({
            'name': 'Representante Teste',
            'parent_id': cls.fornecedor.id,
        })
        cls.endereco = cls.env['res.partner'].create({
            'name': 'Endereço Teste',
            'parent_id': cls.representante.id,
        })

    # ── Default e herança ────────────────────────────────────────────────────
    def test_default_nao_restrito(self):
        self.assertFalse(self.fornecedor.x_fornecedor_restrito)
        self.assertFalse(self.fornecedor.x_restrito_efetivo)

    def test_heranca_em_cadeia(self):
        self.fornecedor.x_fornecedor_restrito = True
        self.assertTrue(self.fornecedor.x_restrito_efetivo)
        self.assertTrue(self.representante.x_restrito_efetivo)
        self.assertTrue(self.endereco.x_restrito_efetivo)
        # A marca PRÓPRIA não desce: só a efetiva.
        self.assertFalse(self.representante.x_fornecedor_restrito)
        self.assertFalse(self.endereco.x_fornecedor_restrito)

    def test_criado_depois_herda(self):
        self.fornecedor.x_fornecedor_restrito = True
        novo = self.env['res.partner'].create({
            'name': 'Novo Representante',
            'parent_id': self.fornecedor.id,
        })
        self.assertTrue(novo.x_restrito_efetivo)

    def test_movido_para_baixo_herda(self):
        self.fornecedor.x_fornecedor_restrito = True
        outro = self.env['res.partner'].create({'name': 'Outro Contato'})
        self.assertFalse(outro.x_restrito_efetivo)
        outro.write({'parent_id': self.fornecedor.id})
        self.assertTrue(outro.x_restrito_efetivo)

    def test_desmarcar_propaga_aos_herdados(self):
        self.fornecedor.x_fornecedor_restrito = True
        self.assertTrue(self.endereco.x_restrito_efetivo)
        self.fornecedor.x_fornecedor_restrito = False
        self.assertFalse(self.fornecedor.x_restrito_efetivo)
        self.assertFalse(self.representante.x_restrito_efetivo)
        self.assertFalse(self.endereco.x_restrito_efetivo)

    def test_marca_propria_sobrevive_a_desmarca_do_pai(self):
        self.representante.x_fornecedor_restrito = True
        self.fornecedor.x_fornecedor_restrito = True
        self.fornecedor.x_fornecedor_restrito = False
        # O representante tem marca própria; ele e a descendência continuam.
        self.assertTrue(self.representante.x_fornecedor_restrito)
        self.assertTrue(self.representante.x_restrito_efetivo)
        self.assertTrue(self.endereco.x_restrito_efetivo)

    # ── Guarda de classificação ──────────────────────────────────────────────
    def test_sem_permissao_nao_marca(self):
        with self.assertRaises(AccessError):
            self.fornecedor.with_user(self.sem_permissao).write({
                'x_fornecedor_restrito': True,
            })
        self.assertFalse(self.fornecedor.x_fornecedor_restrito)

    def test_com_permissao_marca(self):
        self.fornecedor.with_user(self.com_permissao).write({
            'x_fornecedor_restrito': True,
        })
        self.assertTrue(self.fornecedor.x_fornecedor_restrito)
        self.assertTrue(self.fornecedor.x_restrito_efetivo)

    def test_sem_permissao_nao_cria_sob_restrito(self):
        self.fornecedor.x_fornecedor_restrito = True
        with self.assertRaises(AccessError):
            self.env['res.partner'].with_user(self.sem_permissao).create({
                'name': 'Filho Proibido',
                'parent_id': self.fornecedor.id,
            })

    def test_sem_permissao_nao_move_para_baixo_de_restrito(self):
        self.fornecedor.x_fornecedor_restrito = True
        solto = self.env['res.partner'].create({'name': 'Contato Solto'})
        with self.assertRaises(AccessError):
            solto.with_user(self.sem_permissao).write({
                'parent_id': self.fornecedor.id,
            })

    # ── Auditoria ────────────────────────────────────────────────────────────
    def test_classificacao_gera_tracking(self):
        self.fornecedor.x_fornecedor_restrito = True
        mensagens = self.fornecedor.message_ids.filtered(
            lambda m: m.tracking_value_ids
        )
        self.assertTrue(mensagens)

    # ── Fusão ────────────────────────────────────────────────────────────────
    def test_fusao_com_origem_restrita_nao_lava(self):
        self.fornecedor.x_fornecedor_restrito = True
        destino = self.env['res.partner'].create({'name': 'Destino Comum'})
        wizard = self.env['base.partner.merge.automatic.wizard'].create({})
        wizard._merge(
            [self.fornecedor.id, destino.id],
            dst_partner=destino,
            extra_checks=False,
        )
        self.assertTrue(destino.exists())
        self.assertTrue(destino.x_fornecedor_restrito)
        self.assertFalse(self.fornecedor.exists())

    def test_fusao_com_marca_apenas_herdada_nao_lava(self):
        # representante é restrito só pela cadeia (marca própria False).
        self.fornecedor.x_fornecedor_restrito = True
        self.assertFalse(self.representante.x_fornecedor_restrito)
        destino = self.env['res.partner'].create({'name': 'Destino Comum 2'})
        wizard = self.env['base.partner.merge.automatic.wizard'].create({})
        wizard._merge(
            [self.representante.id, destino.id],
            dst_partner=destino,
            extra_checks=False,
        )
        self.assertTrue(destino.exists())
        self.assertTrue(destino.x_restrito_efetivo)

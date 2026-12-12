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


class TestSigiloVisibilidadeContato(TransactionCase):
    """Visibilidade de ``res.partner`` restrito (record rules do sigilo).

    Migrado de ``test_acessos_contatos_restritos.py`` no pivot 12/12: a
    gestão de acessos saiu, mas o triângulo bloqueio/exceção/cadeia é da
    feature sigilo e continua coberto aqui.

    Semântica do motor (``ir_rule.py:_compute_domain``): regras de grupo são
    OR entre si e AND com as globais. O bloqueio é NON-GLOBAL em
    ``base.group_user``; a exceção é NON-GLOBAL no grupo de sigilo.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_system = cls.env.ref('base.group_system')
        cls.grupo_sigilo = cls.env.ref(GRUPO_SIGILO)

        # Contatos comuns (não sigilosos): continuam visíveis.
        cls.empresa_livre = cls.env['res.partner'].create({
            'name': 'Cliente PJ Comum Teste',
            'is_company': True,
        })
        cls.individuo = cls.env['res.partner'].create({
            'name': 'Cliente Indivíduo Teste',
            'is_company': False,
        })
        # Restritos pela marca própria (criados como superusuário).
        cls.restrito_empresa = cls.env['res.partner'].create({
            'name': 'Fornecedor Sigiloso Empresa Teste',
            'is_company': True,
            'x_fornecedor_restrito': True,
        })
        cls.restrito_individuo = cls.env['res.partner'].create({
            'name': 'Fornecedor Sigiloso Indivíduo Teste',
            'is_company': False,
            'x_fornecedor_restrito': True,
        })
        # Representante e endereço: restritos SÓ pela cadeia.
        cls.representante = cls.env['res.partner'].create({
            'name': 'Representante Sigiloso Teste',
            'is_company': False,
            'parent_id': cls.restrito_empresa.id,
        })
        cls.endereco = cls.env['res.partner'].create({
            'name': 'Endereço Sigiloso Teste',
            'is_company': False,
            'parent_id': cls.representante.id,
        })
        cls.todos = (
            cls.empresa_livre | cls.individuo | cls.restrito_empresa
            | cls.restrito_individuo | cls.representante | cls.endereco
        )

        def novo_usuario(login, grupos):
            return cls.env['res.users'].create({
                'name': login,
                'login': login,
                'groups_id': [(6, 0, [grupo.id for grupo in grupos])],
                'company_id': cls.env.company.id,
                'company_ids': [(6, 0, [cls.env.company.id])],
            })

        cls.sem_permissao = novo_usuario(
            'sigilo_vis_sem_permissao', [cls.grupo_user]
        )
        cls.com_permissao = novo_usuario(
            'sigilo_vis_com_permissao', [cls.grupo_user, cls.grupo_sigilo]
        )
        # Admin funcional SEM a permissão: também bloqueado.
        cls.admin_sem_permissao = novo_usuario(
            'sigilo_vis_admin_sem_permissao',
            [cls.grupo_system, cls.grupo_user],
        )

    def _buscar(self, usuario):
        return self.env['res.partner'].with_user(usuario).search([
            ('id', 'in', self.todos.ids),
        ])

    # ── Bloqueio padrão (sem a permissão) ───────────────────────────────────
    def test_sem_permissao_ve_contatos_comuns(self):
        visiveis = self._buscar(self.sem_permissao)
        self.assertIn(self.empresa_livre, visiveis)
        self.assertIn(self.individuo, visiveis)

    def test_sem_permissao_nao_ve_restritos(self):
        visiveis = self._buscar(self.sem_permissao)
        self.assertNotIn(self.restrito_empresa, visiveis)
        self.assertNotIn(self.restrito_individuo, visiveis)

    def test_sem_permissao_nao_ve_cadeia_restrita(self):
        visiveis = self._buscar(self.sem_permissao)
        self.assertNotIn(self.representante, visiveis)
        self.assertNotIn(self.endereco, visiveis)

    # ── Exceção ──────────────────────────────────────────────────────────────
    def test_com_permissao_ve_tudo(self):
        visiveis = self._buscar(self.com_permissao)
        for parceiro in self.todos:
            with self.subTest(parceiro=parceiro.name):
                self.assertIn(parceiro, visiveis)

    # ── O default vale para todo interno (inclusive admin sem permissão) ─────
    def test_admin_sem_permissao_nao_ve_restrito(self):
        visiveis = self._buscar(self.admin_sem_permissao)
        self.assertIn(self.empresa_livre, visiveis)
        self.assertNotIn(self.restrito_empresa, visiveis)

    # ── Escrita e criação também são recusadas no servidor ───────────────────
    def test_sem_permissao_nao_escreve_restrito(self):
        with self.assertRaises(AccessError):
            self.restrito_empresa.with_user(self.sem_permissao).write({
                'name': 'Tentativa de alteração',
            })

    def test_sem_permissao_nao_cria_restrito(self):
        with self.assertRaises(AccessError):
            self.env['res.partner'].with_user(self.sem_permissao).create({
                'name': 'Fornecedor Proibido',
                'x_fornecedor_restrito': True,
            })

    # ── Regras: non-global e o campo certo ───────────────────────────────────
    def test_bloqueio_e_de_grupo_e_nao_global(self):
        regra = self.env.ref(
            'meu_modulo_fiscal.rule_fornecedor_sigilo_padrao'
        )
        # Tem grupo = não global; global (AND) mataria a exceção.
        self.assertEqual(regra.groups, self.grupo_user)
        self.assertIn('x_restrito_efetivo', regra.domain_force)
        self.assertIn('False', regra.domain_force)

    def test_excecao_e_de_grupo_e_nao_global(self):
        regra = self.env.ref(
            'meu_modulo_fiscal.rule_fornecedor_sigilo_excecao'
        )
        self.assertEqual(regra.groups, self.grupo_sigilo)
        self.assertIn('id', regra.domain_force)

    def test_modelo_antigo_removido(self):
        for xmlid in (
            'rule_contatos_bloqueio_padrao',
            'rule_contatos_ver_fornecedores',
            'grupo_ver_fornecedores',
        ):
            with self.subTest(xmlid=xmlid):
                self.assertFalse(
                    self.env.ref(
                        'meu_modulo_fiscal.' + xmlid,
                        raise_if_not_found=False,
                    ),
                    '%s não deveria existir no modelo novo' % xmlid,
                )

    def test_grupo_permissao_sem_heranca(self):
        self.assertFalse(self.grupo_sigilo.implied_ids)

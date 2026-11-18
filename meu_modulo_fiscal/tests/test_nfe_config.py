# -*- coding: utf-8 -*-
"""Grupos e configuração fiscal da NF-e por empresa (ticket 02)."""

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase
from psycopg2 import IntegrityError


class TestNfeConfig(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.empresa_a = cls.env.company
        cls.empresa_b = cls.env['res.company'].create({'name': 'Empresa B NF-e'})
        cls.grupo_usuario = cls.env.ref('meu_modulo_fiscal.group_nfe_usuario')
        cls.grupo_responsavel = cls.env.ref('meu_modulo_fiscal.group_nfe_responsavel_fiscal')

        cls.usuario_nfe = cls.env['res.users'].create({
            'name': 'Usuário NF-e',
            'login': 'nfe_usuario_teste',
            'groups_id': [(6, 0, [cls.env.ref('base.group_user').id, cls.grupo_usuario.id])],
            'company_id': cls.empresa_a.id,
            'company_ids': [(6, 0, [cls.empresa_a.id])],
        })
        cls.responsavel = cls.env['res.users'].create({
            'name': 'Responsável Fiscal NF-e',
            'login': 'nfe_responsavel_teste',
            'groups_id': [(6, 0, [cls.env.ref('base.group_user').id, cls.grupo_responsavel.id])],
            'company_id': cls.empresa_a.id,
            'company_ids': [(6, 0, [cls.empresa_a.id, cls.empresa_b.id])],
        })

    def _criar_config(self, empresa=None, **vals):
        return self.env['nfe.config'].create({
            'company_id': (empresa or self.empresa_a).id,
            **vals,
        })

    # ── Ambiente e independência da NFC-e ────────────────────────────────────
    def test_ambiente_padrao_homologacao(self):
        config = self._criar_config()

        self.assertEqual(config.ambiente, 'homologacao')

    def test_ambiente_nao_usa_o_da_nfce(self):
        """O ambiente da NFC-e (produção) não define o da NF-e."""
        self.empresa_a.x_ambiente_fiscal = 'producao'
        csc_id_antes = self.empresa_a.x_csc_id

        config = self._criar_config()

        self.assertEqual(config.ambiente, 'homologacao')
        self.assertEqual(self.empresa_a.x_ambiente_fiscal, 'producao')
        self.assertEqual(self.empresa_a.x_csc_id, csc_id_antes)

    # ── Reuso de CNPJ/IE + campos estruturados ───────────────────────────────
    def test_cnpj_e_ie_vem_do_cadastro_da_empresa(self):
        self.empresa_a.x_cnpj = '26343314000180'
        self.empresa_a.x_ie = '053917464'

        config = self._criar_config()

        self.assertEqual(config.cnpj, '26343314000180')
        self.assertEqual(config.ie, '053917464')

    def test_endereco_estruturado_e_campos_fiscais_gravam(self):
        config = self._criar_config(
            crt='1',
            ibge_municipio='1302702',
            serie=6,
            logradouro='Av. 7 de Setembro',
            numero='767',
            bairro='Centro',
            complemento='Sala 2',
            municipio='Itacoatiara',
            uf='13',
            cep='69100000',
        )

        self.assertEqual(config.crt, '1')
        self.assertEqual(config.ibge_municipio, '1302702')
        self.assertEqual(config.serie, 6)
        self.assertEqual(config.numero, '767')
        self.assertEqual(config.uf, '13')

    def test_uf_sugerida_do_cadastro_sem_parse(self):
        self.empresa_a.x_uf_codigo = '13'
        config = self.env['nfe.config'].new({'company_id': self.empresa_a.id})

        config._onchange_company_id_uf()

        self.assertEqual(config.uf, '13')
        self.assertFalse(config.logradouro, "Não deve inventar logradouro a partir do texto livre")

    def test_ibge_so_digitos(self):
        with self.assertRaises(ValidationError):
            self._criar_config(ibge_municipio='13A2702')

    def test_config_unica_por_empresa(self):
        self._criar_config()

        # Constraint é SQL (robusta a cliques simultâneos). Na RPC o Odoo
        # converte a violação em ValidationError (odoo/service/model.py:131);
        # no ORM direto do teste ela chega como IntegrityError.
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self._criar_config()

    # ── Aba NF-e na página da empresa (amenda 18/11 — DEC-010) ─────────────
    def test_aba_nfe_cria_e_grava_a_mesma_configuracao(self):
        """Fonte única: a aba escreve no nfe.config da empresa."""
        self.empresa_a.x_nfe_razao_social = 'LOJAS 20+ ROUPAS E ACESSORIOS LTDA'
        self.empresa_a.x_nfe_bairro = 'Centro'

        config = self.env['nfe.config'].search(
            [('company_id', '=', self.empresa_a.id)]
        )
        self.assertEqual(len(config), 1)
        self.assertEqual(config.razao_social, 'LOJAS 20+ ROUPAS E ACESSORIOS LTDA')
        self.assertEqual(config.bairro, 'Centro')

    def test_aba_nfe_le_a_configuracao_existente(self):
        config = self._criar_config(razao_social='Razão existente', bairro='Bairro X')

        self.assertEqual(self.empresa_a.x_nfe_razao_social, 'Razão existente')
        self.assertEqual(self.empresa_a.x_nfe_bairro, 'Bairro X')
        self.assertEqual(
            self.env.ref('meu_modulo_fiscal.action_nfe_config').res_model,
            'nfe.config',
        )

    def test_aba_de_cada_empresa_mostra_somente_seus_dados(self):
        """Critério 11: matriz e filial exibem a aba, com dados isolados."""
        self._criar_config(self.empresa_a, razao_social='Razão da matriz')
        self._criar_config(self.empresa_b, razao_social='Razão da filial')

        self.assertEqual(self.empresa_a.x_nfe_razao_social, 'Razão da matriz')
        self.assertEqual(self.empresa_b.x_nfe_razao_social, 'Razão da filial')

        self.empresa_b.write({'x_nfe_razao_social': 'Nova razão da filial'})
        config_a = self.env['nfe.config'].search(
            [('company_id', '=', self.empresa_a.id)]
        )
        self.assertEqual(config_a.razao_social, 'Razão da matriz')

    def test_aba_nfe_salva_incompleta(self):
        """Salvar empresa com dados NF-e incompletos continua permitido."""
        self.empresa_a.write({'x_nfe_razao_social': 'Só a razão social'})

        config = self.env['nfe.config'].search(
            [('company_id', '=', self.empresa_a.id)]
        )
        self.assertEqual(config.razao_social, 'Só a razão social')
        self.assertFalse(config.bairro)

    def test_aba_nfe_nao_altera_campos_da_nfce(self):
        """Critério 15: a aba NF-e não toca na aba Fiscal NFC-e."""
        self.empresa_a.write({
            'x_ambiente_fiscal': 'producao',
            'x_csc_id': '000001',
            'x_csc_token': 'token-nfce',
            'x_endereco_linha1': 'Av. 7 DE SETEMBRO, 767',
            'x_endereco_linha2': 'Centro, Itacoatiara, AM',
        })

        self.empresa_a.write({
            'x_nfe_razao_social': 'Razão NF-e',
            'x_nfe_logradouro': 'Rua Outra',
            'x_nfe_ambiente': 'homologacao',
        })

        self.assertEqual(self.empresa_a.x_ambiente_fiscal, 'producao')
        self.assertEqual(self.empresa_a.x_csc_id, '000001')
        self.assertEqual(self.empresa_a.x_csc_token, 'token-nfce')
        self.assertEqual(self.empresa_a.x_endereco_linha1, 'Av. 7 DE SETEMBRO, 767')
        self.assertEqual(self.empresa_a.x_endereco_linha2, 'Centro, Itacoatiara, AM')

    def test_aba_nfe_nao_grava_no_cadastro_da_empresa(self):
        self.empresa_a.write({'name': 'Empresa A Inalterada'})
        nome_antes = self.empresa_a.name

        self.empresa_a.write({'x_nfe_razao_social': 'Razão própria da NF-e'})

        self.assertEqual(self.empresa_a.name, nome_antes)
        # O valor foi para a configuração, não para um campo próprio da empresa.
        config = self.env['nfe.config'].search(
            [('company_id', '=', self.empresa_a.id)]
        )
        self.assertEqual(config.razao_social, 'Razão própria da NF-e')

    def test_razao_social_nao_e_sugerida_do_nome_de_exibicao(self):
        """Sufixo interno da filial ("RIO PRETO") não é razão social."""
        filial = self.env['res.company'].create({
            'name': 'LOJAS TESTE ROUPAS E ACESSORIOS LTDA (RIO PRETO)',
        })

        filial.x_nfe_razao_social = 'LOJAS 20+ RIO PRETO'

        config = self.env['nfe.config'].search([('company_id', '=', filial.id)])
        self.assertEqual(config.razao_social, 'LOJAS 20+ RIO PRETO')

    def test_sugestao_so_em_campo_vazio_e_sem_sincronia(self):
        self.empresa_a.write({'x_cnpj': '26343314000180', 'x_ie': '053917464'})
        config = self._criar_config()

        self.assertEqual(config.cnpj, '26343314000180')
        self.assertEqual(config.ie, '053917464')

        # Cadastro muda depois: a configuração NÃO acompanha em silêncio.
        self.empresa_a.write({'x_cnpj': '11222333000144'})
        self.assertEqual(config.cnpj, '26343314000180')

        # Campo já preenchido nunca é sobrescrito na criação.
        outra = self.env['nfe.config'].create({
            'company_id': self.empresa_b.id, 'cnpj': '99888777000166',
        })
        self.assertEqual(outra.cnpj, '99888777000166')

    def test_sugestoes_do_upgrade_preservam_valores_preenchidos(self):
        """Critério 12: o -u não zera valores já preenchidos."""
        config = self._criar_config(
            razao_social='Razão conferida', bairro='Centro', cfop='5152',
        )
        self.empresa_a.write({'x_cnpj': '26343314000180', 'x_ie': '053917464'})

        self.env['nfe.config']._nfe_preencher_sugestoes()

        self.assertEqual(config.razao_social, 'Razão conferida')
        self.assertEqual(config.bairro, 'Centro')
        self.assertEqual(config.cfop, '5152')
        self.assertEqual(config.cnpj, '26343314000180')  # vazio → sugestão
        self.assertEqual(config.ie, '053917464')

    def test_aba_nfe_visivel_e_aba_nfce_preservada(self):
        arch = self.env.ref(
            'meu_modulo_fiscal.view_company_form_inherit_nfe'
        ).arch

        self.assertIn('name="fiscal_nfe"', arch)
        for campo in ('x_nfe_razao_social', 'x_nfe_cnpj', 'x_nfe_ie',
                      'x_nfe_ind_ie_dest', 'x_nfe_crt', 'x_nfe_bairro',
                      'x_nfe_ibge_municipio', 'x_nfe_cep', 'x_nfe_conferida'):
            self.assertIn('name="%s"' % campo, arch, "campo %s na aba" % campo)

        arch_nfce = self.env.ref(
            'meu_modulo_fiscal.view_company_form_inherit_fiscal'
        ).arch
        self.assertIn('name="fiscal_nfce"', arch_nfce)
        self.assertIn('name="x_ambiente_fiscal"', arch_nfce)

    def test_usuario_nfe_nao_grava_na_aba(self):
        with self.assertRaises(AccessError):
            self.empresa_a.with_user(self.usuario_nfe).write({
                'x_nfe_razao_social': 'Tentativa',
            })

    def test_aba_de_empresa_fora_das_permitidas_nao_expoe_config(self):
        config_b = self._criar_config(self.empresa_b, razao_social='Segredo B')

        self.assertFalse(
            self.empresa_b.with_user(self.usuario_nfe).x_nfe_razao_social,
        )
        self.assertEqual(config_b.razao_social, 'Segredo B')

    # ── Acesso ───────────────────────────────────────────────────────────────
    def test_responsavel_implica_usuario(self):
        self.assertTrue(
            self.responsavel.has_group('meu_modulo_fiscal.group_nfe_usuario'),
            "Responsável fiscal deve herdar as ações do Usuário NF-e",
        )

    def test_usuario_nfe_nao_acessa_configuracao(self):
        config = self._criar_config()

        with self.assertRaises(AccessError):
            self.env['nfe.config'].with_user(self.usuario_nfe).search([])
        with self.assertRaises(AccessError):
            config.with_user(self.usuario_nfe).read(['crt'])
        with self.assertRaises(AccessError):
            self.env['nfe.config'].with_user(self.usuario_nfe).create({
                'company_id': self.empresa_a.id,
            })

    def test_responsavel_le_e_grava_configuracao(self):
        config = self._criar_config()

        lido = config.with_user(self.responsavel).read(['crt', 'ambiente'])
        self.assertEqual(lido[0]['ambiente'], 'homologacao')
        config.with_user(self.responsavel).write({'serie': 7})
        self.assertEqual(config.serie, 7)

    def test_responsavel_so_ve_configuracao_das_empresas_permitidas(self):
        config_a = self._criar_config(self.empresa_a)
        config_b = self._criar_config(self.empresa_b, crt='3')

        visiveis = self.env['nfe.config'].with_user(self.responsavel).search([])
        self.assertIn(config_a, visiveis)
        self.assertIn(config_b, visiveis)

        # Restringindo as empresas permitidas, a configuração da B desaparece.
        self.responsavel.company_ids = [(6, 0, [self.empresa_a.id])]
        visiveis = self.env['nfe.config'].with_user(self.responsavel).search([])
        self.assertIn(config_a, visiveis)
        self.assertNotIn(config_b, visiveis)
        with self.assertRaises(AccessError):
            config_b.with_user(self.responsavel).read(['crt'])

    def test_menu_configuracao_so_para_responsavel(self):
        menu = self.env.ref('meu_modulo_fiscal.menu_nfe_config')
        self.assertIn(self.grupo_responsavel, menu.groups_id)

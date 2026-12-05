# -*- coding: utf-8 -*-
"""Snapshot fiscal e endereços copiados na nota (ticket 07)."""

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase

from .nfe_helper import NfeTransferMixin


class TestNfeDadosFiscais(NfeTransferMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._nfe_preparar_cenario()
        # A nota expõe a transferência: ler/atualizar a nota exige acesso ao
        # estoque, como no fluxo real (spec, seção 7).
        cls.usuario_nfe = cls.env['res.users'].create({
            'name': 'Usuário NF-e Fiscal',
            'login': 'nfe_usuario_fiscal',
            'groups_id': [(6, 0, [
                cls.env.ref('base.group_user').id,
                cls.env.ref('stock.group_stock_user').id,
            ])],
            'company_id': cls.env.company.id,
            'company_ids': [(6, 0, [cls.env.company.id])],
        })

    def _config_completa(self, empresa=None):
        return self._nfe_config_completa(empresa)

    def _nota(self, picking):
        return self.env['nfe.documento']._nfe_obter_ou_criar(picking)

    # ── Snapshot do emitente e dos itens ─────────────────────────────────────
    def test_snapshot_do_emitente_e_dos_itens(self):
        self.env.company.write({'x_cnpj': '26343314000180', 'x_ie': '053917464'})
        config = self._config_completa()
        ncm = self.env['br.ncm'].search([], limit=1)
        self.produto.x_ncm_id = ncm
        self.produto.x_cfop = '5102'
        picking = self._criar_transferencia()

        nota = self._nota(picking)
        linha = nota.linha_ids

        # Cabeçalho: tudo da configuração da empresa emitente.
        self.assertEqual(nota.emitente_cnpj, self.env.company.x_cnpj)
        self.assertEqual(nota.emitente_ie, self.env.company.x_ie)
        self.assertEqual(nota.emitente_crt, config.crt)
        self.assertEqual(nota.emitente_ibge_municipio, '1302702')
        self.assertEqual(nota.emitente_logradouro, 'Av. 7 de Setembro')
        self.assertEqual(nota.emitente_numero, '767')
        self.assertEqual(nota.emitente_bairro, 'Centro')
        self.assertEqual(nota.emitente_complemento, 'Sala 2')
        self.assertEqual(nota.emitente_municipio, 'Itacoatiara')
        self.assertEqual(nota.emitente_uf, '13')
        self.assertEqual(nota.emitente_cep, '69100000')
        self.assertEqual(nota.ambiente, 'homologacao')
        self.assertEqual(nota.serie, 5)

        # Item: descrição, NCM, CFOP e tributação da operação.
        self.assertTrue(linha.descricao)
        self.assertEqual(linha.ncm, ncm.code)
        self.assertEqual(linha.cfop, '5152')
        self.assertEqual(linha.origem, '0')
        self.assertEqual(linha.icms_cst_csosn, '102')
        self.assertEqual(linha.pis_cst, '07')
        self.assertEqual(linha.cofins_cst, '07')
        # CFOP comercial do produto não é sobrescrito.
        self.assertEqual(self.produto.x_cfop, '5102')

    def test_snapshot_prefere_o_cadastro_nativo(self):
        """Endereço/identificação nativos vencem o config legado."""
        self._config_completa()
        estado = self.env['res.country.state'].search([
            ('code', '=', 'AM'),
            ('country_id.code', '=', 'BR'),
        ], limit=1)
        self.assertTrue(estado, "Estado AM não encontrado")
        self.env.company.partner_id.write({
            'vat': '11222333000181',
            'phone': '9230000000',
            'email': 'nativo@teste.com',
            'street_name': 'Rua Nativa',
            'street_number': '123',
            'street2': 'Bairro Nativo',
            'city': 'Manaus',
            'state_id': estado.id,
            'zip': '69000000',
        })
        self.env.company.write({'l10n_br_ie_code': '111222333'})

        nota = self._nota(self._criar_transferencia())

        self.assertEqual(nota.emitente_cnpj, '11222333000181')
        self.assertEqual(nota.emitente_ie, '111222333')
        self.assertEqual(nota.emitente_telefone, '9230000000')
        self.assertEqual(nota.emitente_email_fiscal, 'nativo@teste.com')
        self.assertEqual(nota.emitente_logradouro, 'Rua Nativa')
        self.assertEqual(nota.emitente_numero, '123')
        self.assertEqual(nota.emitente_bairro, 'Bairro Nativo')
        self.assertEqual(nota.emitente_municipio, 'Manaus')
        self.assertEqual(nota.emitente_uf, '13')
        self.assertEqual(nota.emitente_cep, '69000000')

    def test_snapshot_da_destinataria(self):
        self.filial.write({'x_cnpj': '11222333000144', 'x_ie': '999888777'})
        self._config_completa()
        self._config_completa(self.filial)  # configuração da filial
        picking = self._criar_transferencia()

        nota = self._nota(picking)

        self.assertEqual(nota.destinataria_cnpj, self.filial.x_cnpj)
        self.assertEqual(nota.destinataria_crt, '1')
        self.assertEqual(nota.destinataria_ibge_municipio, '1302702')
        self.assertEqual(nota.destinataria_logradouro, 'Av. 7 de Setembro')
        self.assertEqual(nota.destinataria_numero, '767')
        self.assertEqual(nota.destinataria_municipio, 'Itacoatiara')
        self.assertEqual(nota.destinataria_uf, '13')

    def test_snapshot_da_identificacao_das_duas_empresas(self):
        """Revisão 18/11 (DEC-010): identificação completa da aba NF-e."""
        config = self._config_completa()
        config.write({
            'razao_social': 'LOJAS 20+ ROUPAS E ACESSORIOS LTDA',
            'nome_fantasia': 'LOJAS 20+',
            'cnae': '4781400',
            'iest': '053917464',
        })
        # Identificação/contato agora vêm do cadastro nativo.
        self.env.company.partner_id.write({
            'phone': '9233334444',
            'email': 'fiscal@lojas20.com.br',
            'l10n_br_isuf_code': '210220125',
        })
        self.env.company.write({'l10n_br_im_code': '123456'})
        config_filial = self._config_completa(self.filial)
        config_filial.write({
            'razao_social': 'LOJAS 20+ RIO PRETO',
            'ind_ie_dest': '9',
        })
        self.filial.partner_id.write({
            'phone': '9235556666',
            'email': 'riopreto@lojas20.com.br',
        })
        nota = self._nota(self._criar_transferencia())

        self.assertEqual(nota.emitente_razao_social, 'LOJAS 20+ ROUPAS E ACESSORIOS LTDA')
        self.assertEqual(nota.emitente_nome_fantasia, 'LOJAS 20+')
        self.assertEqual(nota.emitente_telefone, '9233334444')
        self.assertEqual(nota.emitente_email_fiscal, 'fiscal@lojas20.com.br')
        self.assertEqual(nota.emitente_inscricao_municipal, '123456')
        self.assertEqual(nota.emitente_cnae, '4781400')
        self.assertEqual(nota.emitente_iest, '053917464')
        self.assertEqual(nota.emitente_isuf, '210220125')
        self.assertEqual(nota.emitente_crt, config.crt)

        self.assertEqual(nota.destinataria_razao_social, 'LOJAS 20+ RIO PRETO')
        self.assertEqual(nota.destinataria_ind_ie_dest, '9')
        self.assertEqual(nota.destinataria_telefone, '9235556666')
        self.assertEqual(nota.destinataria_email_fiscal, 'riopreto@lojas20.com.br')

    # ── Captura da origem protegida no servidor (FIXES ROUND 1) ─────────────
    def test_write_direto_de_campos_de_captura_da_linha_e_rejeitado(self):
        self._config_completa()
        nota = self._nota(self._criar_transferencia())
        linha = nota.linha_ids

        for vals in (
            {'quantidade': 1.0},
            {'custo_unitario': 0.01},
            {'product_id': False},
            {'uom_id': False},
            {'move_id': False},
        ):
            with self.assertRaises(UserError):
                linha.with_user(self.usuario_nfe).write(vals)

        self.assertEqual(linha.quantidade, 10.0)

    # ── Atualização cadastral explícita (ticket 07 amendado) ────────────────
    def test_atualizar_cadastro_recaptura_e_preserva_itens(self):
        config = self._config_completa()
        nota = self._nota(self._criar_transferencia())
        quantidade = nota.linha_ids.quantidade
        custo = nota.linha_ids.custo_unitario
        nome_antigo = nota.emitente_razao_social

        # Cadastro muda DEPOIS do preparo: a nota não muda sozinha...
        config.write({'razao_social': 'RAZÃO NOVA', 'bairro': 'Bairro Novo'})
        self.assertEqual(nota.emitente_razao_social, nome_antigo)
        self.assertEqual(nota.emitente_bairro, 'Centro')

        # ...até a atualização cadastral EXPLÍCITA.
        nota.nfe_atualizar_cadastro()

        self.assertEqual(nota.emitente_razao_social, 'RAZÃO NOVA')
        self.assertEqual(nota.emitente_bairro, 'Bairro Novo')
        self.assertEqual(nota.state, 'rascunho')
        self.assertEqual(nota.linha_ids.quantidade, quantidade)
        self.assertEqual(nota.linha_ids.custo_unitario, custo)

    def test_atualizar_cadastro_volta_nota_validada_para_rascunho(self):
        nota = self._nfe_preparar_nota_valida()
        nota.nfe_validar()
        self.assertEqual(nota.state, 'validada')

        nota.nfe_atualizar_cadastro()

        self.assertEqual(nota.state, 'rascunho')

    def test_usuario_interno_atualiza_cadastro(self):
        self._config_completa()
        nota = self._nota(self._criar_transferencia())

        nota.with_user(self.usuario_nfe).nfe_atualizar_cadastro()

        self.assertEqual(nota.state, 'rascunho')

    # ── Critério 5: snapshot não é recalculado ───────────────────────────────
    def test_mudanca_no_cadastro_e_na_config_nao_atualiza_a_nota(self):
        config = self._config_completa()
        ncm = self.env['br.ncm'].search([], limit=1)
        self.produto.x_ncm_id = ncm
        picking = self._criar_transferencia()
        nota = self._nota(picking)

        config.write({'cfop': '5151', 'logradouro': 'Rua Nova'})
        outro_ncm = self.env['br.ncm'].search([('id', '!=', ncm.id)], limit=1)
        self.produto.write({'x_ncm_id': outro_ncm.id, 'name': 'Nome novo do produto'})
        # Reabre/reprepara.
        self.assertEqual(picking.action_nfe_emitir()['res_id'], nota.id)

        self.assertEqual(nota.linha_ids.cfop, '5152')
        self.assertEqual(nota.emitente_logradouro, 'Av. 7 de Setembro')
        self.assertEqual(nota.linha_ids.ncm, ncm.code)

    # ── Pagamento e transporte padrão ────────────────────────────────────────
    def test_pagamento_padrao_outros_e_transporte_simples(self):
        self._config_completa()
        nota = self._nota(self._criar_transferencia())

        self.assertEqual(nota.forma_pagamento, '2')
        self.assertEqual(nota.valor_pagamento, 0.0)
        self.assertEqual(nota.modalidade_frete, '9')

    def test_snapshot_operacao_vem_do_picking(self):
        self._config_completa()
        picking = self._criar_transferencia()
        picking.write({
            'x_nfe_tipo_operacao': '0',
            'x_nfe_cfop': '6152',
            'x_nfe_natureza_operacao': 'Venda de mercadoria',
            'x_nfe_forma_pagamento': '1',
        })

        nota = self._nota(picking)

        self.assertEqual(nota.tipo_operacao, '0')
        self.assertEqual(nota.natureza_operacao, 'Venda de mercadoria')
        self.assertEqual(nota.forma_pagamento, '1')
        self.assertEqual(nota.linha_ids.cfop, '6152')

    # ── Acesso ao snapshot ───────────────────────────────────────────────────
    def test_usuario_le_o_snapshot_sem_acesso_a_config_da_filial(self):
        self.filial.write({'x_cnpj': '11222333000144'})
        self._config_completa()
        config_filial = self._config_completa(self.filial)
        nota = self._nota(self._criar_transferencia())

        self.assertEqual(
            nota.with_user(self.usuario_nfe).read(['destinataria_cnpj'])[0]['destinataria_cnpj'],
            self.filial.x_cnpj,
        )
        with self.assertRaises(AccessError):
            config_filial.with_user(self.usuario_nfe).read(['logradouro'])

    def test_usuario_interno_ajusta_fiscal(self):
        self._config_completa()
        nota = self._nota(self._criar_transferencia())
        linha = nota.linha_ids

        linha.with_user(self.usuario_nfe).write({'cfop': '5151'})
        nota.with_user(self.usuario_nfe).write({'emitente_logradouro': 'Rua Nova'})

        self.assertEqual(linha.cfop, '5151')
        self.assertEqual(nota.emitente_logradouro, 'Rua Nova')

    def test_sem_configuracao_a_nota_e_criada_com_campos_vazios(self):
        """Sem config, a nota usa os defaults da transferência; a pendência é da validação."""
        nota = self._nota(self._criar_transferencia())

        self.assertFalse(nota.emitente_crt)
        self.assertEqual(nota.linha_ids.cfop, '5152')
        self.assertEqual(nota.natureza_operacao, 'Transferência de mercadoria')
        self.assertEqual(nota.state, 'rascunho')

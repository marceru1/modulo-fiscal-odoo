# -*- coding: utf-8 -*-
"""Validação local da nota com pendências por campo e item (ticket 08)."""

from odoo.tests import TransactionCase

from .nfe_helper import NfeTransferMixin


class TestNfeValidacao(NfeTransferMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._nfe_preparar_cenario()
        cls.usuario_nfe = cls.env['res.users'].create({
            'name': 'Usuário NF-e Validação',
            'login': 'nfe_usuario_validacao',
            'groups_id': [(6, 0, [cls.env.ref('base.group_user').id])],
            'company_id': cls.env.company.id,
            'company_ids': [(6, 0, [cls.env.company.id])],
        })
        cls.outro_usuario = cls.env['res.users'].create({
            'name': 'Outro Usuário Validação',
            'login': 'nfe_outro_usuario_validacao',
            'groups_id': [(6, 0, [cls.env.ref('base.group_user').id])],
            'company_id': cls.env.company.id,
            'company_ids': [(6, 0, [cls.env.company.id])],
        })

    # ── Caminho feliz ────────────────────────────────────────────────────────
    def test_validar_nota_completa(self):
        nota = self._nfe_preparar_nota_valida()

        resultado = nota.nfe_validar()

        self.assertIs(resultado, True)
        self.assertEqual(nota.state, 'validada')
        self.assertFalse(nota.pendencias)

    def test_usuario_nfe_pode_validar(self):
        nota = self._nfe_preparar_nota_valida()

        nota.with_user(self.usuario_nfe).nfe_validar()

        self.assertEqual(nota.state, 'validada')

    # ── Pendências ───────────────────────────────────────────────────────────
    def test_pendencias_por_campo_e_por_item(self):
        # Zera também o cadastro nativo: ele é a fonte primária do snapshot.
        self.env.company.partner_id.write({
            'vat': False,
            'phone': False,
            'email': False,
            'street': False,
            'street2': False,
            'city': False,
            'state_id': False,
            'zip': False,
            'l10n_br_isuf_code': False,
        })
        self.env.company.write({
            'l10n_br_ie_code': False,
            'l10n_br_im_code': False,
        })
        picking = self._criar_transferencia()
        picking.x_nfe_cfop = False  # força a pendência de CFOP neste cenário
        nota = self.env['nfe.documento']._nfe_obter_ou_criar(picking)

        acao = nota.nfe_validar()

        self.assertEqual(nota.state, 'rascunho')
        self.assertEqual(acao['type'], 'ir.actions.act_window')
        pendencias = nota.pendencias
        self.assertIn("Configuração fiscal da empresa ausente", pendencias)
        self.assertIn("Emitente: CNPJ ausente", pendencias)
        self.assertIn("Destinatária: CNPJ ausente", pendencias)
        self.assertIn("NCM ausente", pendencias)
        self.assertIn("CFOP ausente", pendencias)
        self.assertIn(self.produto.display_name, pendencias)

    def test_pendencia_de_custo_e_quantidade(self):
        self._nfe_config_completa()
        self.produto.x_ncm_id = self.env['br.ncm'].search([], limit=1)
        self.env.company.write({'x_cnpj': '26343311800180', 'x_ie': '1'})
        # Sem custo cadastrado.
        self.produto.with_company(self.env.company).standard_price = 0.0
        nota = self.env['nfe.documento']._nfe_obter_ou_criar(self._criar_transferencia())

        nota.nfe_validar()

        self.assertIn("custo unitário ausente", nota.pendencias)

    def test_configuracao_nao_conferida_e_pendencia(self):
        nota = self._nfe_preparar_nota_valida()
        self.env['nfe.config'].search([('company_id', '=', self.env.company.id)]).write({
            'cfop': '5151',  # alterar tributário desmarca a conferência
        })

        nota.nfe_validar()

        self.assertEqual(nota.state, 'rascunho')
        self.assertIn("não conferida", nota.pendencias)

    def test_origem_que_deixou_de_ser_elegivel_nao_valida(self):
        nota = self._nfe_preparar_nota_valida()
        nota.picking_id.x_nfe_filial_id = False

        nota.nfe_validar()

        self.assertEqual(nota.state, 'rascunho')
        self.assertIn("Cliente", nota.pendencias)

    # ── Validação por PAPEL (amenda 18/11 — critérios 14 e 19) ──────────────
    def test_destinataria_sem_crt_serie_ou_ambiente_valida(self):
        """Critério 19: receber a nota não exige emissão própria."""
        nota = self._nfe_preparar_nota_valida()
        nota.write({'destinataria_crt': False})

        nota.nfe_validar()

        self.assertEqual(nota.state, 'validada', nota.pendencias)
        self.assertFalse(nota.destinataria_crt)

    def test_destinataria_sem_ind_ie_dest_nao_valida(self):
        nota = self._nfe_preparar_nota_valida()
        nota.write({'destinataria_ind_ie_dest': False})

        nota.nfe_validar()

        self.assertEqual(nota.state, 'rascunho')
        self.assertIn("Destinatária: situação perante o ICMS (indIEDest) ausente", nota.pendencias)

    def test_destinataria_contribuinte_sem_ie_nao_valida(self):
        nota = self._nfe_preparar_nota_valida()
        nota.write({'destinataria_ind_ie_dest': '1', 'destinataria_ie': False})

        nota.nfe_validar()

        self.assertEqual(nota.state, 'rascunho')
        self.assertIn("Destinatária: Inscrição Estadual ausente", nota.pendencias)

    def test_destinataria_nao_contribuinte_sem_ie_valida(self):
        nota = self._nfe_preparar_nota_valida()
        nota.write({'destinataria_ind_ie_dest': '9', 'destinataria_ie': False})

        nota.nfe_validar()

        self.assertEqual(nota.state, 'validada', nota.pendencias)

    def test_emitente_exige_identificacao_e_razao_social(self):
        nota = self._nfe_preparar_nota_valida()
        nota.write({'emitente_razao_social': False, 'emitente_ie': False})

        nota.nfe_validar()

        self.assertEqual(nota.state, 'rascunho')
        self.assertIn("Emitente: razão social ausente", nota.pendencias)
        self.assertIn("Emitente: Inscrição Estadual ausente", nota.pendencias)

    def test_pendencia_identifica_empresa_e_campo(self):
        nota = self._nfe_preparar_nota_valida()
        nota.write({'destinataria_bairro': False})

        nota.nfe_validar()

        pendencias = nota.pendencias
        self.assertIn("Destinatária: bairro ausente", pendencias)
        self.assertIn(self.filial.name, pendencias)

    # ── Volta para Rascunho ao corrigir ──────────────────────────────────────
    def test_editar_item_fiscal_de_nota_validada_volta_para_rascunho(self):
        nota = self._nfe_preparar_nota_valida()
        nota.nfe_validar()
        self.assertEqual(nota.state, 'validada')

        nota.linha_ids.with_user(self.outro_usuario).write({'cfop': '5151'})

        self.assertEqual(nota.state, 'rascunho')

    def test_editar_cabecalho_fiscal_de_nota_validada_volta_para_rascunho(self):
        nota = self._nfe_preparar_nota_valida()
        nota.nfe_validar()

        nota.with_user(self.outro_usuario).write({'emitente_numero': '768'})

        self.assertEqual(nota.state, 'rascunho')

    def test_usuario_interno_edita_fiscal_e_revalida(self):
        nota = self._nfe_preparar_nota_valida()
        nota.nfe_validar()

        nota.linha_ids.with_user(self.usuario_nfe).write({'ncm': '0000.00.00'})

        self.assertEqual(nota.linha_ids.ncm, '0000.00.00')
        self.assertEqual(nota.state, 'rascunho', "correção fiscal exige nova validação")

    # ── Efeitos colaterais e estados ─────────────────────────────────────────
    def test_validar_nao_altera_estoque_nem_financeiro(self):
        nota = self._nfe_preparar_nota_valida()
        picking = nota.picking_id
        quantidades = picking.move_ids.mapped('quantity')
        moves = self.env['stock.move'].search_count([])
        faturas = self.env['account.move'].search_count([])

        nota.nfe_validar()

        self.assertEqual(picking.move_ids.mapped('quantity'), quantidades)
        self.assertEqual(self.env['stock.move'].search_count([]), moves)
        self.assertEqual(self.env['account.move'].search_count([]), faturas)

    def test_estados_somente_rascunho_e_validada(self):
        estados = [chave for chave, _rotulo in self.env['nfe.documento']._fields['state'].selection]

        self.assertEqual(estados, ['rascunho', 'validada'])

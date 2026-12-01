# -*- coding: utf-8 -*-
"""Endereço do cupom derivado do cadastro nativo da empresa.

O cupom/comprovantes devem imprimir o endereço nativo (Informações gerais →
Endereço). As linhas ``x_endereco_linha1/2`` são apenas fallback legado
enquanto o endereço nativo estiver vazio.
"""

from odoo.tests import TransactionCase


class TestCupomEndereco(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.state_am = cls.env['res.country.state'].search([
            ('code', '=', 'AM'),
            ('country_id.code', '=', 'BR'),
        ], limit=1)
        if not cls.state_am:
            country = cls.env.ref('base.br')
            cls.state_am = cls.env['res.country.state'].create({
                'name': 'Amazonas',
                'code': 'AM',
                'country_id': country.id,
            })

    def setUp(self):
        super().setUp()
        self.company.write({
            'street': False,
            'street2': False,
            'city': False,
            'state_id': False,
            'x_endereco_linha1': False,
            'x_endereco_linha2': False,
        })

    def test_endereco_nativo_tem_prioridade_sobre_o_legado(self):
        self.company.write({
            'street': 'Av. 7 de Setembro, 767',
            'street2': 'Centro',
            'city': 'Itacoatiara',
            'state_id': self.state_am.id,
            'x_endereco_linha1': 'LEGADO 1',
            'x_endereco_linha2': 'LEGADO 2',
        })

        self.assertEqual(
            self.company.x_cupom_endereco_linha1,
            'Av. 7 de Setembro, 767, Centro',
        )
        self.assertEqual(self.company.x_cupom_endereco_linha2, 'Itacoatiara, AM')

    def test_fallback_legado_quando_nativo_vazio(self):
        self.company.write({
            'x_endereco_linha1': 'Av. 7 DE SETEMBRO, 767, Centro',
            'x_endereco_linha2': 'Itacoatiara, AM',
        })

        self.assertEqual(
            self.company.x_cupom_endereco_linha1,
            'Av. 7 DE SETEMBRO, 767, Centro',
        )
        self.assertEqual(self.company.x_cupom_endereco_linha2, 'Itacoatiara, AM')

    def test_sem_virgula_sobrando_quando_falta_complemento(self):
        self.company.write({
            'street': 'Av. 7 de Setembro, 767',
            'city': 'Itacoatiara',
            'state_id': self.state_am.id,
        })

        self.assertEqual(
            self.company.x_cupom_endereco_linha1,
            'Av. 7 de Setembro, 767',
        )
        self.assertEqual(self.company.x_cupom_endereco_linha2, 'Itacoatiara, AM')

    def test_cidade_sem_uf_nao_quebra(self):
        self.company.write({'city': 'Itacoatiara'})

        self.assertEqual(self.company.x_cupom_endereco_linha2, 'Itacoatiara')

    def test_sem_endereco_nenhum_fica_vazio(self):
        self.assertFalse(self.company.x_cupom_endereco_linha1)
        self.assertFalse(self.company.x_cupom_endereco_linha2)

    def test_campos_do_cupom_sao_carregados_no_pos(self):
        config = self.env['pos.config'].search([], limit=1)
        campos = self.env['res.company']._load_pos_data_fields(config.id)

        self.assertIn('x_cupom_endereco_linha1', campos)
        self.assertIn('x_cupom_endereco_linha2', campos)

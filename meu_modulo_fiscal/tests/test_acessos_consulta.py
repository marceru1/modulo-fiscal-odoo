# -*- coding: utf-8 -*-
"""Consulta de acessos por modelo — ACLs e fontes (ticket 02).

Seam: ``acessos.servico.concessoes_do_modelo`` no ORM real. As fontes vêm de
``ir.model.access`` (grupo direto e grupos que o herdam) e de ACLs sem grupo,
que nunca podem ser omitidas (DEC-005). O modelo do painel também é testado
por chamada direta (a guarda roda no ``check_access``).
"""

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase

from ..models.acessos_servico import PARAM_CONTAS_TECNICAS


class TestAcessosConsulta(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grupo_system = cls.env.ref('base.group_system')
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.tecnico = cls.env['res.users'].create({
            'name': 'Técnico Consulta',
            'login': 'acessos_tecnico_consulta',
            'groups_id': [(6, 0, [cls.grupo_system.id])],
            'company_ids': [(6, 0, [cls.env.company.id])],
        })
        cls.funcional = cls.env['res.users'].create({
            'name': 'Funcional Consulta',
            'login': 'acessos_funcional_consulta',
            'groups_id': [(6, 0, [cls.grupo_system.id])],
            'company_ids': [(6, 0, [cls.env.company.id])],
        })
        cls.env['ir.config_parameter'].sudo().set_param(
            PARAM_CONTAS_TECNICAS, 'acessos_tecnico_consulta'
        )

    def tearDown(self):
        self.env['ir.config_parameter'].sudo().set_param(PARAM_CONTAS_TECNICAS, False)
        super().tearDown()

    def _servico(self, usuario=None):
        servico = self.env['acessos.servico']
        return servico.with_user(usuario) if usuario else servico

    def _fontes(self, modelo, operacao):
        dados = self._servico().concessoes_do_modelo(modelo)
        return dados['operacoes'][operacao]

    # ── Grupo direto e herdado ────────────────────────────────────────────────
    def test_grupo_direto_concede(self):
        grupo_pos_user = self.env.ref('point_of_sale.group_pos_user')
        fontes = self._fontes('pos.order', 'read')

        diretas = [
            fonte for fonte in fontes
            if fonte['tipo'] == 'grupo' and fonte['grupo_id'] == grupo_pos_user.id
        ]
        self.assertTrue(diretas)
        self.assertFalse(diretas[0]['via_grupo_id'])

    def test_grupo_que_herda_aparece_como_fonte(self):
        grupo_pos_user = self.env.ref('point_of_sale.group_pos_user')
        grupo_pos_manager = self.env.ref('point_of_sale.group_pos_manager')
        fontes = self._fontes('pos.order', 'read')

        herdadas = [
            fonte for fonte in fontes
            if fonte['tipo'] == 'herdado'
            and fonte['grupo_id'] == grupo_pos_user.id
            and fonte['via_grupo_id'] == grupo_pos_manager.id
        ]
        self.assertTrue(herdadas)

    # ── ACL sem grupo ─────────────────────────────────────────────────────────
    def test_acl_sem_grupo_aparece_nas_quatro_operacoes(self):
        acl = self.env.ref('meu_modulo_fiscal.access_br_ncm')
        for operacao in ('read', 'write', 'create', 'unlink'):
            fontes = self._fontes('br.ncm', operacao)
            sem_grupo = [f for f in fontes if f['tipo'] == 'sem_grupo']
            self.assertTrue(sem_grupo, operacao)
            self.assertEqual(sem_grupo[0]['acl_id'], acl.id)
            self.assertFalse(sem_grupo[0]['grupo_id'])

    def test_modelo_sem_acl_nao_concede_nada(self):
        acls = self.env['ir.model.access'].search([
            ('model_id.model', '=', 'br.ncm'),
        ])
        self.assertTrue(acls)
        acls.write({'active': False})

        for operacao in ('read', 'write', 'create', 'unlink'):
            self.assertEqual(self._fontes('br.ncm', operacao), [], operacao)

    # ── Catálogo ─────────────────────────────────────────────────────────────
    def test_catalogo_seed_presente(self):
        catalogo = self._servico().listar_catalogo()
        nomes = {modelo['name'] for modelo in catalogo}

        self.assertIn('pos.order', nomes)
        self.assertIn('br.ncm', nomes)
        self.assertIn('nfe.documento', nomes)
        self.assertIn('res.partner', nomes)

    def test_filtro_por_area(self):
        catalogo = self._servico().listar_catalogo('pdv')
        self.assertTrue(catalogo)
        self.assertTrue(all(modelo['area'] == 'pdv' for modelo in catalogo))
        self.assertIn('pos.order', {modelo['name'] for modelo in catalogo})

    # ── Guarda e formatação ──────────────────────────────────────────────────
    def test_nao_autorizado_recusado_no_servico(self):
        with self.assertRaises(AccessError):
            self._servico(self.funcional).concessoes_do_modelo('pos.order')

    def test_nao_autorizado_recusado_no_modelo(self):
        with self.assertRaises(AccessError):
            self.env['acessos.modelo'].with_user(self.funcional).search_read([])

    def test_formatacao_texto_traz_todas_as_fontes(self):
        texto = self._servico()._formatar_fontes(
            self._fontes('pos.order', 'read')
        )
        self.assertIn('Grupo:', texto)
        self.assertIn('Herdado:', texto)

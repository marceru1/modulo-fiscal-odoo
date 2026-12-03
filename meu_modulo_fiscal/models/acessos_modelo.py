# -*- coding: utf-8 -*-
"""Catálogo de modelos da consulta de acessos (ticket 02).

Cada registro é só a referência a um modelo real do Odoo e a área da loja a
que pertence. As concessões NÃO são copiadas para cá: são lidas de
``ir.model.access`` (e, no ticket 03, de ``ir.rule``) na hora da consulta.
"""

from odoo import _, api, fields, models

AREAS = [
    ('pdv', 'PDV'),
    ('estoque', 'Estoque'),
    ('vendas', 'Vendas'),
    ('fiscal', 'Fiscal'),
    ('contatos', 'Contatos'),
    ('produto', 'Produto'),
]

OPERACOES = [
    ('read', 'Concessões de consulta (ACL)', 'concessao_ler'),
    ('write', 'Concessões de edição (ACL)', 'concessao_editar'),
    ('create', 'Concessões de criação (ACL)', 'concessao_criar'),
    ('unlink', 'Concessões de exclusão (ACL)', 'concessao_excluir'),
]


class AcessosModelo(models.Model):
    _name = 'acessos.modelo'
    _inherit = ['acessos.painel.mixin']
    _description = 'Modelo do catálogo de acessos'
    _order = 'area, name'

    name = fields.Char(
        string='Modelo', required=True, index=True,
        help='Nome técnico do modelo no Odoo (ex.: pos.order).',
    )
    descricao = fields.Char(string='Descrição')
    area = fields.Selection(AREAS, string='Área', required=True)
    instalado = fields.Boolean(
        string='Modelo instalado', compute='_compute_instalado',
    )

    concessao_ler = fields.Text(
        string='Consultar', compute='_compute_concessoes',
    )
    concessao_editar = fields.Text(
        string='Editar', compute='_compute_concessoes',
    )
    concessao_criar = fields.Text(
        string='Criar', compute='_compute_concessoes',
    )
    concessao_excluir = fields.Text(
        string='Excluir', compute='_compute_concessoes',
    )

    regras_globais = fields.Text(
        string='Regras globais', compute='_compute_regras',
    )
    regras_grupo = fields.Text(
        string='Regras de grupo', compute='_compute_regras',
    )

    @api.depends('name')
    def _compute_instalado(self):
        for registro in self:
            registro.instalado = bool(
                self.env['ir.model']._get(registro.name)
            )

    @api.depends('name')
    def _compute_concessoes(self):
        servico = self.env['acessos.servico']
        for registro in self:
            dados = servico._concessoes_modelo(registro.name)
            for operacao, _rotulo, campo in OPERACOES:
                setattr(
                    registro,
                    campo,
                    servico._formatar_fontes(dados['operacoes'][operacao]),
                )

    @api.depends('name')
    def _compute_regras(self):
        servico = self.env['acessos.servico']
        for registro in self:
            dados = servico._regras_modelo(registro.name)
            registro.regras_globais = servico._formatar_regras(dados['globais'])
            registro.regras_grupo = servico._formatar_regras(dados['de_grupo'])

# -*- coding: utf-8 -*-
"""Perfil de acesso por função (ticket 06).

Um perfil é apenas um conjunto NOMEADO de grupos nativos — não duplica
permissões nem cria motor próprio (DEC-002). As permissões continuam vindo de
``res.groups``/``ir.model.access``; a aplicação do perfil às pessoas e a
prévia ficam nos tickets de aplicação.
"""

from odoo import api, fields, models


class AcessosPerfil(models.Model):
    _name = 'acessos.perfil'
    _inherit = ['acessos.painel.mixin']
    _description = 'Perfil de acesso por função'
    _order = 'name'

    name = fields.Char(string='Perfil', required=True, index=True)
    descricao = fields.Text(string='Descrição da função')
    groups_ids = fields.Many2many(
        'res.groups',
        string='Grupos nativos',
        help='Grupos do Odoo que este perfil concede. As permissões dos '
             'grupos se somam; o perfil não revoga acessos de outra fonte.',
    )
    active = fields.Boolean(
        default=True,
        help='Arquivar não revoga acessos já aplicados: apenas tira o perfil '
             'das listas de escolha.',
    )
    vinculo_ids = fields.One2many(
        'acessos.vinculo', 'perfil_id', string='Integrantes',
        help='Pessoas que receberam este perfil pela ferramenta. O estado '
             '"desatualizado" indica que a definição do perfil mudou ou que a '
             'pessoa não possui mais os grupos aplicados; a pessoa ainda não '
             'foi reaplicada.',
    )
    concessoes_previstas = fields.Text(
        string='Concessões previstas',
        compute='_compute_concessoes_previstas',
        help='ACLs que os grupos deste perfil concedem, por modelo do '
             'catálogo da consulta — inclui os grupos herdados. Não inclui '
             'ACLs sem grupo (valem para todos) nem modelos fora do catálogo.',
    )

    @api.model
    def arquivar_perfil_fornecedores_antigo(self):
        """Aposenta o perfil "Fornecedores" do modelo por tipo Empresa.

        Chamado por ``<function>`` no seed (fora do ``noupdate``) a cada
        upgrade. O registro noupdate não pode ser atualizado por ``<record>``
        (``_load_records`` pula update de noupdate); a função é o caminho
        explícito. Arquivar preserva o histórico dos vínculos e NÃO revoga
        grupos: o grupo antigo é removido no ``security/acessos_grupos.xml``.
        Idempotente: se já está arquivado, não escreve.
        """
        perfil = self.env.ref(
            'meu_modulo_fiscal.perfil_fornecedores',
            raise_if_not_found=False,
        )
        if perfil and perfil.active:
            perfil.write({
                'active': False,
                'descricao': (
                    'Arquivado: substituído pelo perfil "Fornecedores '
                    'sigilosos" (sigilo por marca explícita). Arquivar não '
                    'revoga concessões já feitas; o grupo antigo foi '
                    'removido na migração.'
                ),
            })

    @api.depends('groups_ids')
    def _compute_concessoes_previstas(self):
        servico = self.env['acessos.servico']
        for perfil in self:
            perfil.concessoes_previstas = (
                servico._formatar_concessoes_de_grupos(
                    servico._concessoes_de_grupos(perfil.groups_ids)
                )
            )

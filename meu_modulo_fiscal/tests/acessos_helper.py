# -*- coding: utf-8 -*-
"""Cenário compartilhado dos testes de prévia/aplicação de perfis.

Não é um TestCase: as classes de teste herdam junto com ``TransactionCase``.
Os usuários usam grupos NATIVOS reais; o serviço é exercitado no ORM, sem
simular o motor de segurança.
"""

from odoo import Command

from ..models.acessos_servico import PARAM_CONTAS_TECNICAS


class AcessosCenarioMixin:
    LOGIN_TECNICO = 'acessos_tecnico_teste'
    NOME_EMPRESA_B = 'Empresa B acessos'

    @classmethod
    def _preparar_acessos(cls):
        cls.grupo_system = cls.env.ref('base.group_system')
        cls.grupo_user = cls.env.ref('base.group_user')
        cls.grupo_pos_user = cls.env.ref('point_of_sale.group_pos_user')
        cls.grupo_pos_manager = cls.env.ref('point_of_sale.group_pos_manager')
        cls.grupo_stock_user = cls.env.ref('stock.group_stock_user')
        cls.grupo_stock_manager = cls.env.ref('stock.group_stock_manager')
        cls.grupo_consulta_vendas = cls.env.ref(
            'meu_modulo_fiscal.group_consulta_vendas'
        )
        cls.empresa_b = cls.env['res.company'].create({
            'name': cls.NOME_EMPRESA_B,
        })
        cls.tecnico = cls._novo_usuario(cls.LOGIN_TECNICO, cls.grupo_system)
        cls.funcional = cls._novo_usuario(
            cls.LOGIN_TECNICO + '_func', cls.grupo_system,
        )
        cls.env['ir.config_parameter'].sudo().set_param(
            PARAM_CONTAS_TECNICAS, cls.LOGIN_TECNICO,
        )

    # ── Fábricas ──────────────────────────────────────────────────────────────
    @classmethod
    def _novo_usuario(cls, login, grupo, empresas=None):
        empresas = empresas or [cls.env.company]
        return cls.env['res.users'].create({
            'name': login,
            'login': login,
            'groups_id': [(6, 0, [grupo.id])],
            'company_ids': [(6, 0, [empresa.id for empresa in empresas])],
        })

    @classmethod
    def _novo_perfil(cls, nome, grupos, ativo=True):
        return cls.env['acessos.perfil'].create({
            'name': nome,
            'groups_ids': [(6, 0, [grupo.id for grupo in grupos])],
            'active': ativo,
        })

    @classmethod
    def _novo_grupo(cls, nome, implied=None):
        return cls.env['res.groups'].create({
            'name': nome,
            'implied_ids': [(6, 0, [grupo.id for grupo in implied or []])],
        })

    # ── Estado semeado sem o serviço ─────────────────────────────────────────
    @classmethod
    def _aplicar_direto(cls, usuario, perfis):
        """Cria vínculos e materializa os grupos como o serviço faria."""
        grupos = cls.env['res.groups']
        for perfil in perfis:
            cls.env['acessos.vinculo'].create({
                'usuario_id': usuario.id,
                'perfil_id': perfil.id,
                'grupos_aplicados_ids': [(6, 0, perfil.groups_ids.ids)],
            })
            grupos |= perfil.groups_ids | perfil.groups_ids.trans_implied_ids
        if grupos:
            usuario.write({
                'groups_id': [Command.link(grupo.id) for grupo in grupos],
            })

    # ── Apoio ─────────────────────────────────────────────────────────────────
    def _servico(self, usuario=None):
        servico = self.env['acessos.servico']
        return servico.with_user(usuario) if usuario else servico

    def _previa(self, usuario, atribuir=(), retirar=()):
        return self._servico().previsualizar(
            usuario.id, list(atribuir), list(retirar),
        )

    def _ids(self, itens):
        return {item['id'] for item in itens}

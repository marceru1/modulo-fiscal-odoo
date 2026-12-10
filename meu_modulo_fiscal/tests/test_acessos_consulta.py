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

    # ── Regras de registro (ticket 03) ───────────────────────────────────────
    def _regras(self, modelo):
        return self._servico().regras_do_modelo(modelo)

    def _criar_regra(self, modelo_xmlid, nome, grupos=None, ativo=True,
                     dominio="[('id', '!=', 0)]", permissoes=None):
        valores = {
            'name': nome,
            'model_id': self.env.ref(modelo_xmlid).id,
            'domain_force': dominio,
            'groups': [(6, 0, [grupo.id for grupo in grupos or []])],
            'active': ativo,
        }
        for campo, ligado in (permissoes or {}).items():
            valores[f'perm_{campo}'] = ligado
        return self.env['ir.rule'].create(valores)

    def test_regra_global_do_modelo_fiscal(self):
        dados = self._regras('nfe.documento')
        regra = next(
            (r for r in dados['globais'] if r['name'] == 'NF-e: notas fiscais por empresa emitente'),
            None,
        )
        self.assertIsNotNone(regra)
        self.assertEqual(regra['grupo_ids'], [])
        self.assertIn('company_id', regra['domain_force'])

    def test_regra_de_grupo_e_separada_das_globais(self):
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'Regra só do grupo',
            grupos=[self.grupo_user],
        )
        dados = self._regras('br.ncm')

        self.assertTrue(dados['de_grupo'])
        regra = next(r for r in dados['de_grupo'] if r['name'] == 'Regra só do grupo')
        self.assertEqual(regra['grupo_ids'], [self.grupo_user.id])
        self.assertNotIn('Regra só do grupo', [r['name'] for r in dados['globais']])

    # ── Escopo do registro (acessos-consulta-matriz, ticket 03) ─────────────
    def _novo_usuario_matriz(self, login, grupos, empresas=None):
        return self.env['res.users'].create({
            'name': login,
            'login': login,
            'groups_id': [(6, 0, [grupo.id for grupo in grupos])],
            'company_ids': [
                (6, 0, [empresa.id for empresa in empresas or [self.env.company]])
            ],
        })

    def _matriz(self, usuario):
        return self._servico().matriz_usuario(usuario.id)

    def _escopos(self, usuario, modelo):
        matriz = self._matriz(usuario)
        for app in matriz['apps']:
            for linha in app['linhas']:
                if linha['modelo'] == modelo:
                    return linha['escopos']
        self.fail('%s não está na matriz de %s' % (modelo, usuario.name))

    def _escopo_da_operacao(self, escopos, operacao):
        return next(
            escopo for escopo in escopos if operacao in escopo['operacoes']
        )

    def test_classificador_conservador_por_dominio(self):
        servico = self._servico()
        casos = [
            ('', 'todos'),
            ('[]', 'todos'),
            ("[(1,'=',1)]", 'todos'),
            (""" [(1, '=', 1)] """, 'todos'),
            ("[('user_id','=',user.id)]", 'proprios'),
            ("[('create_uid','=',user.id)]", 'proprios'),
            (
                "['|', ('user_id','=',user.id), ('user_id','=',False)]",
                'proprios_ou_sem_dono',
            ),
            ("[('company_id','in',company_ids)]", 'empresa'),
            ("[('documento_id.company_id','in',company_ids)]", 'empresa'),
            ("[('company_id','in',company_ids + [False])]", 'empresa'),
            (
                " ['|', ('company_id','parent_of', company_ids), "
                "('company_id', '=', False)]",
                'empresa',
            ),
            (
                "['|', '|', ('partner_share', '=', False), "
                "('company_id', 'parent_of', company_ids), "
                "('company_id', '=', False)]",
                'especifico',
            ),
            ("[('id','child_of',user.commercial_partner_id.id)]", 'especifico'),
            (
                "[('company_id','in',company_ids),('user_id','=',user.id)]",
                'especifico',
            ),
            ("[('user_id','!=',user.id)]", 'especifico'),
            ('isto não é um domínio', 'especifico'),
        ]
        for dominio, esperado in casos:
            self.assertEqual(
                servico._classe_dominio(dominio), esperado,
                'domínio: %s' % dominio,
            )

    def test_escopo_empresa_nomeia_a_empresa(self):
        usuario = self._novo_usuario_matriz(
            'escopo_empresa', [self.grupo_user, self.env.ref('point_of_sale.group_pos_user')],
        )
        escopo = self._escopo_da_operacao(
            self._escopos(usuario, 'pos.order'), 'read',
        )

        self.assertEqual(escopo['classe'], 'empresa')
        self.assertIn(self.env.company.name, escopo['rotulo'])

    def test_escopo_empresa_lista_as_duas_empresas(self):
        empresa_b = self.env['res.company'].create({'name': 'Empresa B Matriz'})
        usuario = self._novo_usuario_matriz(
            'escopo_duas_empresas',
            [self.grupo_user, self.env.ref('point_of_sale.group_pos_user')],
            empresas=[self.env.company, empresa_b],
        )
        escopo = self._escopo_da_operacao(
            self._escopos(usuario, 'pos.order'), 'read',
        )

        self.assertEqual(escopo['classe'], 'empresa')
        self.assertIn(self.env.company.name, escopo['rotulo'])
        self.assertIn(empresa_b.name, escopo['rotulo'])

    def test_regra_de_grupo_proprios_e_sem_dono(self):
        usuario = self._novo_usuario_matriz('escopo_proprios', [self.grupo_user])
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'Próprios (teste)',
            grupos=[self.grupo_user],
            dominio="['|', ('create_uid','=',user.id), ('create_uid','=',False)]",
            permissoes={'read': True},
        )
        escopo = self._escopo_da_operacao(
            self._escopos(usuario, 'br.ncm'), 'read',
        )

        self.assertEqual(escopo['classe'], 'proprios_ou_sem_dono')
        self.assertEqual(escopo['rotulo'], 'Os próprios e os sem responsável')

    def test_regra_de_grupo_todos_vence_as_demais(self):
        usuario = self._novo_usuario_matriz('escopo_todos', [self.grupo_user])
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'Próprios (teste)',
            grupos=[self.grupo_user],
            dominio="[('create_uid','=',user.id)]",
            permissoes={'read': True},
        )
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'Todos (teste)',
            grupos=[self.grupo_user], dominio="[(1,'=',1)]",
            permissoes={'read': True},
        )
        escopo = self._escopo_da_operacao(
            self._escopos(usuario, 'br.ncm'), 'read',
        )

        self.assertEqual(escopo['classe'], 'todos')
        self.assertEqual(escopo['rotulo'], 'Todos os registros')

    def test_escopo_mistura_de_classes_vira_especifico(self):
        # nfe.documento tem company_id e create_uid (br.ncm não tem empresa).
        usuario = self._novo_usuario_matriz('escopo_mistura', [self.grupo_user])
        self._criar_regra(
            'meu_modulo_fiscal.model_nfe_documento', 'Por empresa (teste)',
            grupos=[self.grupo_user],
            dominio="[('company_id','in',company_ids)]",
            permissoes={'read': True},
        )
        self._criar_regra(
            'meu_modulo_fiscal.model_nfe_documento', 'Próprios (teste)',
            grupos=[self.grupo_user],
            dominio="[('create_uid','=',user.id)]",
            permissoes={'read': True},
        )
        escopo = self._escopo_da_operacao(
            self._escopos(usuario, 'nfe.documento'), 'read',
        )

        self.assertEqual(escopo['classe'], 'especifico')
        self.assertIn('Filtro específico', escopo['rotulo'])

    def test_regra_inativa_e_de_outro_grupo_nao_alteram(self):
        usuario = self._novo_usuario_matriz('escopo_inativa', [self.grupo_user])
        grupo_manager = self.env.ref('point_of_sale.group_pos_manager')
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'Inativa (teste)',
            grupos=[self.grupo_user], ativo=False,
            dominio="[(1,'=',1)]", permissoes={'read': True},
        )
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'De outro grupo (teste)',
            grupos=[grupo_manager], dominio="[(1,'=',1)]",
            permissoes={'read': True},
        )
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'Próprios (teste)',
            grupos=[self.grupo_user],
            dominio="[('create_uid','=',user.id)]",
            permissoes={'read': True},
        )
        escopo = self._escopo_da_operacao(
            self._escopos(usuario, 'br.ncm'), 'read',
        )

        self.assertEqual(escopo['classe'], 'proprios')

    def test_escopos_diferentes_ficam_em_linhas_separadas(self):
        usuario = self._novo_usuario_matriz('escopo_separado', [self.grupo_user])
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'Próprios na leitura (teste)',
            grupos=[self.grupo_user],
            dominio="[('create_uid','=',user.id)]",
            permissoes={
                'read': True, 'write': False, 'create': False, 'unlink': False,
            },
        )
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'Todos na escrita (teste)',
            grupos=[self.grupo_user], dominio="[(1,'=',1)]",
            permissoes={
                'read': False, 'write': True, 'create': True, 'unlink': True,
            },
        )
        escopos = self._escopos(usuario, 'br.ncm')

        self.assertEqual(len(escopos), 2)
        leitura = self._escopo_da_operacao(escopos, 'read')
        escrita = self._escopo_da_operacao(escopos, 'write')
        self.assertEqual(leitura['classe'], 'proprios')
        self.assertEqual(escrita['classe'], 'todos')
        self.assertEqual(
            set(escrita['operacoes']), {'create', 'write', 'unlink'},
        )
        self.assertTrue(self._matriz(usuario)['caveat'])

    def test_res_partner_dominio_nao_reconhecido(self):
        usuario = self._novo_usuario_matriz('escopo_partner', [self.grupo_user])
        escopo = self._escopo_da_operacao(
            self._escopos(usuario, 'res.partner'), 'read',
        )

        self.assertEqual(escopo['classe'], 'especifico')
        self.assertIn('Filtro específico', escopo['rotulo'])

    def test_regra_inativa_aparece_marcada(self):
        self._criar_regra(
            'meu_modulo_fiscal.model_br_ncm', 'Regra desligada', ativo=False,
        )
        regra = next(
            r for r in self._regras('br.ncm')['globais']
            if r['name'] == 'Regra desligada'
        )
        self.assertFalse(regra['ativo'])

    def test_modelo_sem_regras(self):
        dados = self._regras('br.ncm')
        self.assertEqual(dados['globais'], [])
        self.assertEqual(dados['de_grupo'], [])

    def test_regras_nao_se_misturam_com_acls(self):
        regras = self._regras('pos.order')
        acls = self._servico().concessoes_do_modelo('pos.order')

        self.assertEqual(set(regras), {'modelo', 'globais', 'de_grupo'})
        self.assertEqual(set(acls), {'modelo', 'operacoes'})
        self.assertNotIn('operacoes', regras)

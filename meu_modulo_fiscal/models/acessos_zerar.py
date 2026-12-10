# -*- coding: utf-8 -*-
"""Operação de baseline "zerar" (ticket 11 / DEC-008).

Parte de um estado limpo: remove os grupos dos usuários internos preservando
o essencial de login (``base.group_user`` e a herança que o core materializa),
não toca contas de administração/serviço e limpa o template
``base.default_user`` para que usuários novos não nasçam com grupos de
fábrica. ACLs, regras e heranças nativas ficam intactas (DEC-002).

A operação é sempre explícita e auditada: prévia calculada no servidor,
revalidada por assinatura no momento da execução e histórico gravado na MESMA
transação. Nunca roda em install/upgrade — não há data record, hook, cron ou
migration chamando estes métodos.
"""

import hashlib

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class AcessosServico(models.AbstractModel):
    _inherit = 'acessos.servico'

    # ── Peças do plano ───────────────────────────────────────────────────────
    @api.model
    def _grupo_login(self):
        """Grupo nativo mínimo para a pessoa continuar sendo usuária interna."""
        return self.env.ref('base.group_user')

    @api.model
    def _grupos_login_preservados(self):
        """``base.group_user`` + herança que o Odoo materializa no login.

        O core re-adiciona os grupos implicados por ``group_user`` em todo
        ``groups_id``; mantê-los explicitamente evita uma escrita que seria
        desfeita na mesma chamada.
        """
        grupo = self._grupo_login()
        return self.env['res.groups'].sudo().browse(sorted(
            set(grupo.ids) | set(grupo.trans_implied_ids.ids)
        ))

    @api.model
    def _template_usuarios(self):
        """Template ``base.default_user`` (fonte dos grupos de usuário novo)."""
        return self.env.ref('base.default_user', raise_if_not_found=False)

    @api.model
    def _contas_zerar_protegidas(self, internos):
        """Contas que o zerar não toca, com o motivo de cada uma.

        Regra do ticket 11: conta de administração técnica, administradores
        nativos, superusuário/OdooBot e o próprio template. Públicos/portal
        ficam fora do escopo por não serem usuários internos.
        """
        grupo_system = self.env.ref('base.group_system')
        logins_tecnicos = self._logins_tecnicos()
        motivos = {}

        def proteger(usuario, motivo):
            if usuario and usuario.id in internos.ids:
                motivos.setdefault(usuario.id, []).append(motivo)

        proteger(
            self.env.ref('base.user_root', raise_if_not_found=False),
            _('Superusuário / OdooBot'),
        )
        proteger(
            self.env.ref('base.user_admin', raise_if_not_found=False),
            _('Conta de administração'),
        )
        proteger(self._template_usuarios(), _('Template de usuários'))
        for usuario in internos:
            if usuario.has_group('base.group_system'):
                proteger(usuario, _('Administrador (base.group_system)'))
            if usuario.login in logins_tecnicos:
                proteger(usuario, _('Conta de administração técnica'))
        return motivos

    # ── Prévia ───────────────────────────────────────────────────────────────
    @api.model
    def _lista_grupos(self, grupos):
        return [{
            'id': grupo.id,
            'nome': grupo.full_name or grupo.name,
        } for grupo in grupos]

    @api.model
    def _montar_plano_zerar(self):
        """Estado atual → o que será removido dos internos e do template.

        Não escreve nada. A assinatura cobre todos os usuários internos não
        protegidos e o template: qualquer mudança concorrente invalida a
        prévia antes da execução.
        """
        grupo_login = self._grupo_login()
        preservados = self._grupos_login_preservados()
        ids_preservados = set(preservados.ids)

        internos = self.env['res.users'].sudo().with_context(
            active_test=False
        ).search([('share', '=', False)], order='name, id')
        template = self._template_usuarios()
        if template:
            internos -= template

        motivos_protegidos = self._contas_zerar_protegidas(internos)
        ids_protegidos = set(motivos_protegidos)
        afetados = internos.filtered(lambda usuario: usuario.id not in ids_protegidos)

        def removidos_de(usuario):
            return self.env['res.groups'].sudo().browse(sorted(
                set(usuario.groups_id.ids) - ids_preservados
            ))

        afetados_dados = []
        for usuario in afetados:
            removidos = removidos_de(usuario)
            afetados_dados.append({
                'id': usuario.id,
                'nome': usuario.name,
                'login': usuario.login,
                'ativo': usuario.active,
                'grupos_removidos': self._lista_grupos(removidos),
                'tem_alteracao': bool(removidos),
            })

        preservados_dados = []
        for usuario in internos:
            motivos = motivos_protegidos.get(usuario.id)
            if motivos:
                preservados_dados.append({
                    'id': usuario.id,
                    'nome': usuario.name,
                    'login': usuario.login,
                    'motivos': motivos,
                })

        template_dados = {
            'id': False,
            'nome': _('Template de usuários'),
            'login': False,
            'grupos_removidos': [],
            'grupos_mantidos': [],
        }
        if template:
            template_dados = {
                'id': template.id,
                'nome': template.name,
                'login': template.login,
                'grupos_removidos': self._lista_grupos(
                    self.env['res.groups'].sudo().browse(sorted(
                        set(template.groups_id.ids) - ids_preservados
                    ))
                ),
                'grupos_mantidos': self._lista_grupos(
                    template.groups_id & preservados
                ),
            }

        vinculos = self.env['acessos.vinculo'].sudo().search([
            ('usuario_id', 'in', afetados.ids),
        ]) if afetados else self.env['acessos.vinculo']
        vinculos_dados = [{
            'usuario_id': vinculo.usuario_id.id,
            'usuario_nome': vinculo.usuario_id.name,
            'perfil_id': vinculo.perfil_id.id,
            'perfil_nome': vinculo.perfil_id.name,
        } for vinculo in vinculos]

        conteudo = (
            tuple(sorted(
                (usuario.id, tuple(sorted(usuario.groups_id.ids)))
                for usuario in afetados
            )),
            tuple(sorted(template.groups_id.ids)) if template else (),
            tuple(sorted(ids_preservados)),
            tuple(sorted(ids_protegidos)),
        )
        assinatura = hashlib.sha1(repr(conteudo).encode('utf-8')).hexdigest()

        tem_alteracao = bool(
            template_dados['grupos_removidos']
        ) or any(item['tem_alteracao'] for item in afetados_dados)

        return {
            'assinatura': assinatura,
            'grupo_login': {
                'id': grupo_login.id,
                'nome': grupo_login.full_name or grupo_login.name,
            },
            'grupos_preservados': self._lista_grupos(preservados),
            'afetados': afetados_dados,
            'preservados': preservados_dados,
            'template': template_dados,
            'vinculos': vinculos_dados,
            'totais': {
                'afetados': len(afetados_dados),
                'com_alteracao': sum(
                    1 for item in afetados_dados if item['tem_alteracao']
                ),
                'grupos_removidos': sum(
                    len(item['grupos_removidos']) for item in afetados_dados
                ),
                'preservados': len(preservados_dados),
                'vinculos': len(vinculos_dados),
            },
            'tem_alteracao': tem_alteracao,
        }

    @api.model
    def previsualizar_zerar(self):
        """Prévia somente leitura da operação de baseline."""
        self._exigir_administracao_acessos()
        return self._montar_plano_zerar()

    @api.model
    def _formatar_previa_zerar(self, dados):
        """Texto da prévia exibido no wizard (nenhum efeito)."""
        linhas = [
            _('Remove os grupos dos usuários internos, mantendo o essencial '
              'de login (%(grupo)s) e preservando as contas de administração '
              'e de serviço.',
              grupo=dados['grupo_login']['nome']),
            _('ACLs, regras e heranças nativas NÃO são alteradas. O template '
              '%s é limpo para usuários novos. Esta operação nunca roda em '
              'install/upgrade.',
              'base.default_user'),
            '',
            _('Usuários internos afetados: %s', dados['totais']['afetados']),
        ]
        if not dados['afetados']:
            linhas.append(_('- nenhum'))
        for item in dados['afetados']:
            grupos = ', '.join(
                grupo['nome'] for grupo in item['grupos_removidos']
            ) or _('nenhum grupo removível')
            sufixo = '' if item['ativo'] else _(' [arquivado]')
            linhas.append(
                '- %s (%s)%s: %s'
                % (item['nome'], item['login'], sufixo, grupos)
            )

        linhas.append('')
        linhas.append(_('Contas preservadas: %s', dados['totais']['preservados']))
        if not dados['preservados']:
            linhas.append(_('- nenhuma'))
        for item in dados['preservados']:
            linhas.append('- %s (%s): %s' % (
                item['nome'], item['login'], '; '.join(item['motivos']),
            ))

        linhas.append('')
        template = dados['template']
        linhas.append(_('Template base.default_user:'))
        linhas.append(_('- grupos que serão removidos: %s',
                        ', '.join(
                            grupo['nome']
                            for grupo in template['grupos_removidos']
                        ) or _('nenhum')))
        linhas.append(_('- grupos mantidos: %s',
                        ', '.join(
                            grupo['nome'] for grupo in template['grupos_mantidos']
                        ) or _('nenhum')))

        linhas.append('')
        linhas.append(_(
            'Vínculos de perfil mantidos: %(total)s. Eles continuam '
            'registrados e o histórico não é apagado, mas os grupos saem do '
            'usuário — reaplique pessoa a pessoa para restaurar os acessos.',
            total=dados['totais']['vinculos'],
        ))
        for item in dados['vinculos']:
            linhas.append('- %s → %s' % (
                item['usuario_nome'], item['perfil_nome'],
            ))
        return '\n'.join(linhas)

    # ── Execução ─────────────────────────────────────────────────────────────
    @api.model
    def _validar_assinatura_zerar(self, plano, assinatura):
        if not assinatura or assinatura != plano['assinatura']:
            raise UserError(_(
                'A prévia do zerar está desatualizada: os grupos dos usuários '
                'internos ou o template base.default_user mudaram. Gere a '
                'prévia novamente antes de executar.'
            ))

    @api.model
    def _registrar_historico_zerar(self, plano, estados, template_antes,
                                   template_depois):
        """Grava a operação na MESMA transação: um resumo + uma entrada por
        usuário cujos grupos mudaram."""
        historico = self.env['acessos.historico']
        grupos = self.env['res.groups'].sudo()

        def nomes(ids):
            return '\n'.join(
                grupo.full_name or grupo.name
                for grupo in grupos.browse(sorted(ids))
            )

        ids_usuarios = [estado['usuario'].id for estado in estados]
        perfis_por_usuario = {}
        for vinculo in self.env['acessos.vinculo'].sudo().search([
            ('usuario_id', 'in', ids_usuarios),
        ]):
            perfis_por_usuario.setdefault(vinculo.usuario_id.id, set()).add(
                vinculo.perfil_id.id
            )

        registros = historico
        alterados = 0
        grupos_removidos = 0
        for estado in estados:
            antes = estado['antes']
            depois = estado['depois']
            if antes == depois:
                continue
            alterados += 1
            grupos_removidos += len(antes - depois)
            registros |= historico.create({
                'usuario_id': estado['usuario'].id,
                'perfil_ids': [Command.set(sorted(
                    perfis_por_usuario.get(estado['usuario'].id, set())
                ))],
                'tipo': 'zerar',
                'resumo': _('Zerar acessos (baseline)'),
                'grupos_adicionados': nomes(depois - antes),
                'grupos_removidos': nomes(antes - depois),
                'antes': nomes(antes),
                'depois': nomes(depois),
                'assinatura_previa': plano['assinatura'],
            })

        resumo = _(
            'Baseline zerado: %(afetados)s usuário(s) interno(s) '
            'processado(s), %(alterados)s com grupos removidos '
            '(%(grupos)s grupo(s) no total); %(protegidos)s conta(s) '
            'preservada(s); template base.default_user com %(template)s '
            'grupo(s) removido(s); %(vinculos)s vínculo(s) de perfil '
            'mantido(s) para reaplicação explícita.',
            afetados=len(estados),
            alterados=alterados,
            grupos=grupos_removidos,
            protegidos=len(plano['preservados']),
            template=len(template_antes - template_depois),
            vinculos=len(plano['vinculos']),
        )
        registros |= historico.create({
            'usuario_id': False,
            'tipo': 'zerar',
            'resumo': resumo,
            'assinatura_previa': plano['assinatura'],
        })
        return registros

    @api.model
    def _executar_zerar(self, plano):
        """Aplica o plano e grava o histórico na MESMA transação.

        Só escreve ``groups_id``; empresas permitidas, ACLs, regras, heranças
        e vínculos de perfil não são tocados. Se qualquer passo falhar, a
        transação inteira (grupos + template + histórico) é desfeita.
        """
        ids_preservados = {item['id'] for item in plano['grupos_preservados']}
        usuarios = self.env['res.users'].sudo().browse(
            [item['id'] for item in plano['afetados']]
        )

        estados = []
        for usuario in usuarios:
            antes = set(usuario.groups_id.ids)
            if antes != ids_preservados:
                usuario.write({
                    'groups_id': [Command.set(sorted(ids_preservados))],
                })
            depois = set(usuario.groups_id.ids)
            estados.append({
                'usuario': usuario,
                'antes': antes,
                'depois': depois,
            })

        template = self._template_usuarios()
        template_antes = set(template.groups_id.ids) if template else set()
        if template and template_antes != ids_preservados:
            template.write({
                'groups_id': [Command.set(sorted(ids_preservados))],
            })
        template_depois = set(template.groups_id.ids) if template else set()

        registros = self._registrar_historico_zerar(
            plano, estados, template_antes, template_depois,
        )
        return {
            'assinatura': plano['assinatura'],
            'afetados': len(estados),
            'alterados': sum(
                1 for estado in estados
                if estado['antes'] != estado['depois']
            ),
            'grupos_removidos': sum(
                len(estado['antes'] - estado['depois'])
                for estado in estados
            ),
            'template_grupos_removidos': len(template_antes - template_depois),
            'protegidos': len(plano['preservados']),
            'vinculos': len(plano['vinculos']),
            'historico_ids': registros.ids,
        }

    @api.model
    def zerar(self, assinatura=None):
        """Executa o baseline revalidando a prévia mostrada."""
        self._exigir_administracao_acessos()
        plano = self._montar_plano_zerar()
        self._validar_assinatura_zerar(plano, assinatura)
        return self._executar_zerar(plano)


class AcessosZerar(models.TransientModel):
    _name = 'acessos.zerar'
    _inherit = ['acessos.painel.mixin']
    _description = 'Zerar acessos (baseline)'

    assinatura = fields.Char(string='Assinatura da prévia', readonly=True)
    tem_alteracao = fields.Boolean(string='Tem alteração', readonly=True)
    previa_texto = fields.Text(string='Prévia', readonly=True)

    def action_previsualizar(self):
        """Calcula a prévia no estado atual e grava assinatura + texto."""
        self.ensure_one()
        servico = self.env['acessos.servico']
        dados = servico.previsualizar_zerar()
        self.write({
            'assinatura': dados['assinatura'],
            'tem_alteracao': dados['tem_alteracao'],
            'previa_texto': servico._formatar_previa_zerar(dados),
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Zerar acessos (baseline)'),
            'res_model': self._name,
            'res_id': self.id,
            'views': [[False, 'form']],
            'view_mode': 'form',
            'target': 'new',
        }

    def action_zerar(self):
        """Executa a prévia mostrada, revalidando a assinatura no servidor."""
        self.ensure_one()
        if not self.assinatura:
            raise UserError(_('Gere a prévia antes de executar o zerar.'))
        resultado = self.env['acessos.servico'].zerar(self.assinatura)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Baseline zerado'),
                'message': _(
                    '%(afetados)s usuário(s) processado(s), %(alterados)s com '
                    'grupos removidos. O histórico foi registrado. Reaplique '
                    'os perfis necessários pessoa a pessoa.',
                    afetados=resultado['afetados'],
                    alterados=resultado['alterados'],
                ),
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

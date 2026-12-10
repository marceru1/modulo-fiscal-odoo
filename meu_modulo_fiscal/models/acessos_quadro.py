# -*- coding: utf-8 -*-
"""Quadro visual de acessos (fase 2: acessos-quadro-visual).

Leitura pura no serviço: ``quadro()`` devolve pessoas, perfis e resumo em
dados puros, sem HTML (DEC-022) — o widget da matriz continua a fonte única
do painel "quem vê o quê" (DEC-021).

Entrada do wizard: ``abrir_para_quadro`` cria o wizard de prévia já
preenchido e com a prévia calculada. Nunca aplica: quem grava é
``action_aplicar`` com a assinatura revalidada (DEC-023). Nenhuma regra de
autorização nova — a guarda e ``_validar_usuario_alvo`` continuam as únicas.
"""

from odoo import api, models
from odoo.exceptions import UserError


class AcessosServicoQuadro(models.AbstractModel):
    _inherit = 'acessos.servico'

    # ── Contrato do quadro ───────────────────────────────────────────────────
    @api.model
    def quadro(self):
        """Pessoas, perfis e resumo do quadro (somente leitura)."""
        self._exigir_administracao_acessos()
        pessoas = self._quadro_pessoas()
        perfis = self._quadro_perfis()
        return {
            'resumo': {
                'pessoas': len(pessoas),
                'sem_perfil': len(
                    [pessoa for pessoa in pessoas if pessoa['sem_perfil']]
                ),
                'desatualizados': sum(
                    len([
                        perfil for perfil in pessoa['perfis']
                        if perfil['desatualizado']
                    ])
                    for pessoa in pessoas
                ),
            },
            'pessoas': pessoas,
            'perfis': perfis,
        }

    @api.model
    def _pessoa_protegida(self, usuario):
        """Protegida = ``_validar_usuario_alvo`` recusa (DEC-022).

        A regra de contas protegidas vive em UM lugar; aqui só se observa a
        recusa para marcar o cadeado, sem duplicar o critério.
        """
        try:
            self._validar_usuario_alvo(usuario.id)
        except UserError:
            return True
        return False

    @api.model
    def _quadro_pessoas(self):
        usuarios = self.env['res.users'].search(
            [('share', '=', False)], order='name, id',
        )
        vinculos = self.env['acessos.vinculo'].search([
            ('usuario_id', 'in', usuarios.ids),
        ])
        por_usuario = {}
        for vinculo in vinculos:
            por_usuario.setdefault(vinculo.usuario_id.id, []).append(vinculo)

        pessoas = []
        for usuario in usuarios:
            vinculos_usuario = por_usuario.get(usuario.id, [])
            perfis = [{
                'vinculo_id': vinculo.id,
                'perfil_id': vinculo.perfil_id.id,
                'nome': vinculo.perfil_id.name,
                'ativo': vinculo.perfil_id.active,
                'desatualizado': vinculo.desatualizado,
            } for vinculo in vinculos_usuario]
            protegida = self._pessoa_protegida(usuario)
            n_ativos = len([
                perfil for perfil in perfis if perfil['ativo']
            ])
            # Grupos aplicados pela ferramenta nesta pessoa. Se a pessoa tem
            # grupos nativos além desses, o centro avisa (DEC-034).
            grupos_do_perfil = set()
            for vinculo in vinculos_usuario:
                grupos_do_perfil |= set(vinculo.grupos_aplicados_ids.ids)
            tem_outras_fontes = bool(
                set(usuario.groups_id.ids) - grupos_do_perfil
            )
            pessoas.append({
                'id': usuario.id,
                'name': usuario.name,
                'login': usuario.login,
                'protegida': protegida,
                'perfis': perfis,
                'n_perfis_ativos': n_ativos,
                # O rótulo é "sem perfil aplicado", não "sem acesso" (DEC-026)
                # e a conta protegida não entra no alerta de configuração.
                'sem_perfil': n_ativos == 0 and not protegida,
                'tem_desatualizado': any(
                    perfil['desatualizado'] for perfil in perfis
                ),
                'tem_outras_fontes': tem_outras_fontes,
            })
        return pessoas

    @api.model
    def _areas_do_perfil(self, perfil, rotulos, area_do_modelo):
        """Áreas cobertas por um perfil, na ordem declarada do catálogo."""
        contagem = {}
        for concessao in self._concessoes_de_grupos(perfil.groups_ids):
            area = area_do_modelo.get(concessao['modelo'])
            if area:
                contagem[area] = contagem.get(area, 0) + 1
        return [{
            'area': chave,
            'rotulo': rotulo,
            'modelos': contagem[chave],
        } for chave, rotulo in rotulos if contagem.get(chave)]

    @api.model
    def _quadro_perfis(self):
        perfis = self.env['acessos.perfil'].with_context(
            active_test=False
        ).search([], order='name, id')
        vinculos = self.env['acessos.vinculo'].search([])
        por_perfil = {}
        for vinculo in vinculos:
            por_perfil.setdefault(vinculo.perfil_id.id, []).append(vinculo)

        rotulos = self._areas_da_matriz()
        area_do_modelo = {
            modelo.name: modelo.area
            for modelo in self.env['acessos.modelo'].search([])
        }

        resultado = []
        for perfil in perfis:
            integrantes = [{
                'vinculo_id': vinculo.id,
                'usuario_id': vinculo.usuario_id.id,
                'nome': vinculo.usuario_id.name,
                'login': vinculo.usuario_id.login,
                'perfil_id': perfil.id,
                'desatualizado': vinculo.desatualizado,
            } for vinculo in por_perfil.get(perfil.id, [])]
            integrantes.sort(key=lambda item: (
                item['nome'] or '', item['usuario_id'],
            ))
            # Arquivado só interessa se ainda aplica a alguém; o front esconde
            # os arquivados sem "Mostrar arquivados" (DEC-028).
            if not perfil.active and not integrantes:
                continue
            areas = self._areas_do_perfil(perfil, rotulos, area_do_modelo)
            concessoes = self._concessoes_de_grupos(perfil.groups_ids)
            resultado.append({
                'id': perfil.id,
                'name': perfil.name,
                'descricao': perfil.descricao or '',
                # Texto legível do que o perfil realmente concede no catálogo,
                # sem jargão interno (DEC-034).
                'concessoes_previstas': self._formatar_concessoes_de_grupos(
                    concessoes
                ),
                'ativo': perfil.active,
                'integrantes': integrantes,
                'n_integrantes': len(integrantes),
                'n_desatualizados': len([
                    item for item in integrantes if item['desatualizado']
                ]),
                'areas': areas,
                'n_areas': len(areas),
                'n_modelos': sum(area['modelos'] for area in areas),
            })
        return resultado


class AcessosAtribuirPerfilQuadro(models.TransientModel):
    _inherit = 'acessos.atribuir.perfil'

    def _sem_filtro_de_arquivados(self):
        """Lê os perfis sem esconder os arquivados.

        Arquivado não pode ser ATRIBUÍDO, mas a RETIRADA dele continua
        permitida (política da feature-mãe). Sem ``active_test=False`` o
        campo m2m esconde o perfil arquivado e a retirada pelo quadro viraria
        um no-op — a prévia e o aplicar passariam sem os ids certos.
        """
        return self.with_context(active_test=False)

    def _acao_com_arquivados(self, acao):
        """Leva ``active_test=False`` ao formulário do wizard.

        Assim o chip do perfil arquivado aparece no campo de retirada (e
        volta na escrita do cliente), em vez de sumir da tela.
        """
        if isinstance(acao, dict) and acao.get('res_model') == self._name:
            contexto = dict(acao.get('context') or {})
            contexto['active_test'] = False
            acao['context'] = contexto
        return acao

    def action_previsualizar(self):
        return self._acao_com_arquivados(super(
            AcessosAtribuirPerfilQuadro, self._sem_filtro_de_arquivados()
        ).action_previsualizar())

    def action_aplicar(self):
        return super(
            AcessosAtribuirPerfilQuadro, self._sem_filtro_de_arquivados()
        ).action_aplicar()

    @api.model
    def abrir_para_quadro(self, usuario_id, atribuir_ids=None,
                          retirar_ids=None):
        """Cria o wizard preenchido e devolve a prévia já calculada.

        Nunca aplica (DEC-023): a única escrita é o registro transitório do
        wizard. Pessoa protegida/inexistente e perfil arquivado/inexistente
        viram ``UserError`` pelas regras existentes (``_validar_usuario_alvo``
        e ``_montar_plano``), sem critério novo.
        """
        servico = self.env['acessos.servico']
        servico._exigir_administracao_acessos()
        usuario = servico._validar_usuario_alvo(usuario_id)
        assistente = self.create({
            'usuario_id': usuario.id,
            'atribuir_perfil_ids': [(
                6, 0, servico._normalizar_ids(atribuir_ids),
            )],
            'retirar_perfil_ids': [(
                6, 0, servico._normalizar_ids(retirar_ids),
            )],
        })
        return assistente.action_previsualizar()

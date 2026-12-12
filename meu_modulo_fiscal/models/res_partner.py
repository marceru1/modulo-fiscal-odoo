from odoo import _, api, fields, models
from odoo.exceptions import AccessError

# Grupo de negócio da DEC-004 (spec sigilo-fornecedores): criado em
# security/sigilo_partner.xml, concedido EXCLUSIVAMENTE por
# scripts/conceder_sigilo_fornecedores.py (bash). Sem caminho de UI desde o
# pivot 12/12. Referenciado por XML ID, nunca por id fixo.
GRUPO_FORNECEDORES_SIGILOSOS = (
    'meu_modulo_fiscal.grupo_fornecedores_sigilosos'
)


def prazo_faturas_abertas_domain(partner_id):
    """Domain das faturas EM ABERTO do parceiro (fonte única).

    DEC-003 da spec prazo-pagar-no-cadastro: o popup de Recebimento do PDV e o
    dropdown do wizard do cadastro leem da MESMA query — o que o gerente vê é o
    que o PDV vê. Fatura de cliente (out_invoice) postada e não quitada.
    """
    return [
        ('partner_id', '=', partner_id),
        ('move_type', '=', 'out_invoice'),
        ('payment_state', 'in', ['not_paid', 'partial']),
        ('state', '=', 'posted'),
    ]


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # ── Sigilo de fornecedores (spec sigilo-fornecedores, ticket 01) ────────
    # Marca EXPLÍCITA (DEC-002): empresa, indivíduo, etiqueta, compra ou rank
    # não decidem sigilo. O nome e o vínculo de um fornecedor restrito só
    # aparecem para quem tem o grupo de negócio.
    x_fornecedor_restrito = fields.Boolean(
        string='Fornecedor Restrito',
        default=False,
        index=True,
        tracking=True,
        help='Marca o contato como fornecedor sigiloso. Sem a permissão '
             '"Fornecedores sigilosos", funcionários não enxergam o contato, '
             'seus representantes, endereços, vínculos com produtos nem '
             'pedidos de compra.',
    )
    # Marca EFETIVA (própria OU herdada de qualquer ancestral). Herda para
    # representantes/endereços em qualquer profundidade, inclusive criados
    # depois ou movidos para baixo da cadeia. É o campo que as record rules
    # dos tickets 02/04/05 usam — a regra nunca olha só a marca própria.
    # `recursive=True` é o padrão do core para compute em cadeia
    # (product.category.complete_name).
    x_restrito_efetivo = fields.Boolean(
        string='Restrito (efetivo)',
        compute='_compute_x_restrito_efetivo',
        store=True,
        recursive=True,
        index=True,
        help='Marca própria ou herdada de um ancestral. Somente leitura: '
             'muda quando a classificação ou a posição na cadeia muda.',
    )

    @api.depends('x_fornecedor_restrito', 'parent_id.x_restrito_efetivo')
    def _compute_x_restrito_efetivo(self):
        for partner in self:
            partner.x_restrito_efetivo = (
                partner.x_fornecedor_restrito
                or bool(
                    partner.parent_id
                    and partner.parent_id.x_restrito_efetivo
                )
            )

    def _sigilo_pode_classificar(self):
        """Quem pode mudar a classificação (DEC-003/DEC-004).

        O superusuário e o carregamento do módulo (``env.su``) passam — são
        acessos técnicos privilegiados. A permissão nova NÃO vem de
        ``base.group_system`` nem do grupo antigo "Fornecedores".
        """
        return bool(
            self.env.su
            or self.env.user.has_group(GRUPO_FORNECEDORES_SIGILOSOS)
        )

    def _sigilo_exige_permissao(self):
        if not self._sigilo_pode_classificar():
            raise AccessError(_(
                'Somente quem tem a permissão "Fornecedores sigilosos" pode '
                'classificar contatos como fornecedor restrito.'
            ))

    def _sigilo_criacao_eh_fornecedor(self, vals):
        """Detecta criação de fornecedor ANTES do ``super().create``.

        O ``create`` do ``account`` injeta ``supplier_rank = 1`` a partir do
        contexto ``res_partner_search_mode='supplier'`` DENTRO do
        ``super()`` (``addons/account/models/partner.py:817-828``). Como
        este módulo carrega depois, nosso ``create`` roda primeiro e não vê
        o rank ainda. Por isso: se a chave veio nos vals, ela manda; senão,
        o contexto da ação (Novo fornecedor/quick-create) decide.
        """
        if 'supplier_rank' in vals:
            return bool(vals.get('supplier_rank'))
        return self.env.context.get('res_partner_search_mode') == 'supplier'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # DEC-003: o primeiro salvamento de um fornecedor já é restrito,
            # em qualquer entrada (ação Novo fornecedor, quick-create pela
            # aba Compras/pedido e importação). Sem a permissão, não cria:
            # não existe janela em que o fornecedor nasça visível.
            if self._sigilo_criacao_eh_fornecedor(vals):
                if self._sigilo_pode_classificar():
                    vals['x_fornecedor_restrito'] = True
                else:
                    self._sigilo_exige_permissao()
            if vals.get('x_fornecedor_restrito'):
                self._sigilo_exige_permissao()
            # Criar sob cadeia restrita é criar um contato que nasce
            # invisível para o usuário: mesma autorização da classificação.
            parent_id = vals.get('parent_id')
            if parent_id and not self._sigilo_pode_classificar():
                parent = self.env['res.partner'].sudo().browse(parent_id)
                if parent.x_restrito_efetivo:
                    self._sigilo_exige_permissao()
        return super().create(vals_list)

    def write(self, vals):
        if 'x_fornecedor_restrito' in vals:
            self._sigilo_exige_permissao()
        if 'parent_id' in vals and not self._sigilo_pode_classificar():
            # Mover um contato para baixo de um restrito o torna restrito;
            # só quem classifica pode fazer isso.
            parent = self.env['res.partner'].sudo().browse(
                vals.get('parent_id') or []
            )
            if parent and parent.x_restrito_efetivo:
                self._sigilo_exige_permissao()
        return super().write(vals)

    # DEC-A/DEC-B da spec prazo-por-contato: a conta a prazo vive no contato.
    # O limite e o saldo são os campos nativos (credit_limit / credit) da aba
    # Faturamento; aqui ficam só o histórico e o gatilho do wizard.
    x_historico_prazo_ids = fields.One2many(
        'x.prazo.movimentacao',
        'partner_id',
        string='Histórico A Prazo',
        readonly=True,
    )

    x_prazo_tem_fatura_aberta = fields.Boolean(
        string='Tem Fatura A Prazo em Aberto',
        compute='_compute_prazo_tem_fatura_aberta',
        store=False,
        help='Controla a visibilidade do botão Registrar Pagamento na ficha '
             '(DEC-J: botão só com saldo a prazo em aberto).',
    )

    def _prazo_faturas_abertas(self, limit=50):
        """Faturas em aberto do parceiro + o TOTAL residual, tudo no backend.

        O total soma TODAS as faturas abertas do parceiro — não só a página
        exibida. Com o recebimento em lote, um total que ignorasse as faturas
        além do limite seria uma mentira na tela do operador.

        Args:
            limit (int): teto de faturas exibidas (o popup do PDV não pagina;
                50 cobre o caso real de uso).

        Returns:
            dict: {'faturas': [{id, name, invoice_date_due, amount_residual,
            payment_state}...], 'total_residual': float, 'truncado': bool} —
            faturas ordenadas por vencimento; 'truncado' indica que existem
            mais faturas abertas do que a lista devolvida.
        """
        self.ensure_one()
        dominio = prazo_faturas_abertas_domain(self.id)
        # Busca um a mais para saber se a lista foi cortada sem uma segunda
        # query de contagem.
        faturas = self.env['account.move'].search_read(
            dominio,
            ['name', 'invoice_date_due', 'amount_residual', 'payment_state'],
            limit=limit + 1,
            order='invoice_date_due',
        )
        truncado = len(faturas) > limit
        faturas = faturas[:limit]
        # `date` cru não sobe por JSON (TypeError no serializador): normaliza
        # para string 'YYYY-MM-DD' — o JS já fatia ano-mês-dia no label.
        for f in faturas:
            f['invoice_date_due'] = str(f['invoice_date_due'] or '')
        # Soma no banco no domínio COMPLETO (uma agregação, sem carregar os
        # registros): o total em aberto não pode depender do limite da lista.
        agregado = self.env['account.move']._read_group(
            dominio, aggregates=['amount_residual:sum']
        )
        total = agregado[0][0] if agregado else 0.0
        return {
            'faturas': faturas,
            'total_residual': total or 0.0,
            'truncado': truncado,
        }

    def _compute_prazo_tem_fatura_aberta(self):
        for partner in self:
            partner.x_prazo_tem_fatura_aberta = bool(
                self.env['account.move'].search_count(
                    prazo_faturas_abertas_domain(partner.id)
                )
            )

    # Desativado em 07/11: pagamento a prazo so pelo Recebimento do PDV ou
    # pelo botao nativo da fatura (outstanding voltou ao manifest). O wizard
    # x.prazo.pagamento.wizard ficou dormente (import/ACL/view comentados).
    # Reativar: reverter o commit da data.
    # def action_registrar_pagamento_prazo(self):
    #     """Abre o wizard de pagamento da conta a prazo do contato (DEC-B)."""
    #     self.ensure_one()
    #     return {
    #         'type': 'ir.actions.act_window',
    #         'name': 'Registrar Pagamento',
    #         'res_model': 'x.prazo.pagamento.wizard',
    #         'view_mode': 'form',
    #         'view_id': self.env.ref(
    #             'meu_modulo_fiscal.view_prazo_pagamento_wizard_form'
    #         ).id,
    #         'target': 'new',
    #         'context': {'default_partner_id': self.id},
    #     }

    @api.model
    def prazo_limite_credito(self, partner_id):
        """Leitura mínima de crédito para o PDV (DEC-G da spec).

        ``credit`` e ``credit_limit`` são restritos aos grupos de contabilidade
        do core; o caixa não os tem. Este é o ÚNICO seam que o PDV usa: roda
        com ``sudo()`` e devolve SÓ esses dois números — nenhum outro campo do
        contato é exposto. O limite é lido no contexto da empresa do usuário
        (``credit_limit`` é company_dependent).

        O nome É público por necessidade: ``odoo/service/model.py``
        (``get_public_method``) rejeita métodos prefixados por ``_`` em qualquer
        chamada RPC (``/web/dataset/call_kw`` incluso) — a versão ``_prazo_`` do
        seam nunca chegava ao servidor e travava a venda a prazo com RPC_ERROR.

        Args:
            partner_id (int|False): contato do pedido.

        Returns:
            dict: ``{'credit': float, 'credit_limit': float}``; zeros quando o
            contato não existe (o cliente trata como sem limite).
        """
        partner = (
            self.sudo().browse(partner_id).exists() if partner_id
            else self.sudo().browse()
        )
        if not partner:
            return {'credit': 0.0, 'credit_limit': 0.0}
        return {
            'credit': partner.credit or 0.0,
            'credit_limit': partner.credit_limit or 0.0,
        }

{
    'name': "Módulo Fiscal Brasil - NFC-e",
    'version': '1.0',
    'summary': 'Adiciona controle tributário (NCM, CFOP, PIS/COFINS) aos produtos e integra o PDV com Middleware de NFC-e (Focus NFe).',
    'description': '<p>Adiciona controle tributário e integra com Middleware NFC-e.</p>',
    'author': 'Marcelo',
    'category': 'Sales/Point of Sale',
    'depends': [
        'product',
        'point_of_sale',
        'stock',
        # sigilo-fornecedores (ticket 05): pedidos de compra protegidos.
        # Sem esta dependência o _inherit de purchase.order e os refs
        # purchase.model_* quebram o load; em base sem Compras, o upgrade
        # INSTALA o módulo (efeito lateral desejado da feature).
        'purchase',
        # account/stock/product sustentam os modelos fiscais e o prazo; mail
        # é usado pelo message_post do sigilo (mail.mt_note). Os apps que só
        # existiam para os menus da gestão de acessos (sale, hr, calendar,
        # project_todo, spreadsheet_dashboard, utm) saíram no pivot 12/12:
        # a restauração dos menus resolve cada xmlid com
        # raise_if_not_found=False (models/menus_nativos.py).
        'account',
        'mail',
    ],
    'data': [
        'data/br.ncm.csv',
        # nfe-modelo-55: record rules da NF-e por empresa (sem grupos próprios).
        'security/nfe_security.xml',
        # gestao-acessos-por-funcao: grupo próprio "Consulta de vendas"
        # (antes do ACL CSV, que o referencia). O bloco sigilo foi movido
        # para sigilo_partner.xml (pivot 12/12); este arquivo sai no ticket 03.
        'security/acessos_grupos.xml',
        # sigilo-fornecedores (pivot 12/12): grupo de negócio + regras
        # non-global de res.partner. Carregado ANTES dos arquivos abaixo,
        # que fazem ref ao grupo.
        'security/sigilo_partner.xml',
        # sigilo-fornecedores (ticket 04): regras da tabela de fornecedores
        # do produto (o core dá leitura a base.group_user; ACL não resolve).
        'security/sigilo_supplierinfo.xml',
        # sigilo-fornecedores (ticket 05): regras de purchase.order e linhas.
        'security/sigilo_purchase.xml',
        'security/ir.model.access.csv',
        # gestao-acessos-por-funcao: catálogo de modelos da consulta de acessos.
        'data/acessos_catalogo.xml',
        # gestao-acessos-por-funcao: matriz seed de perfis (noupdate=1 —
        # upgrade não sobrescreve edições do painel; não aplica a ninguém).
        'data/acessos_perfis_seed.xml',
        # etiquetas-produto-impressao: paperformats, reports e templates QWeb
        # antes das views — a view do wizard referencia a action registrada aqui.
        'report/etiquetas_reports.xml',
        'report/etiqueta_styles.xml',
        'report/etiqueta_bijuteria_template.xml',
        'report/etiqueta_confeccao_template.xml',
        'views/etiquetas_wizard_views.xml',
        'views/etiquetas_menu_views.xml',
        'views/campos_fiscais_views.xml',
        # rastreio-produto: troca só o widget do campo is_storable no form do
        # template (confirmação ao desmarcar). Sem position="replace".
        'views/rastreio_produto_views.xml',
        'views/res_company_views.xml',
        'views/res_config_settings_views.xml',
        # prazo-por-contato: historico + botao Registrar Pagamento na aba
        # Faturamento nativa do contato (grupo Credit Limits) e a lista de
        # movimentacoes que antes vivia na view do funcionario.
        'views/res_partner_prazo_views.xml',
        # sigilo-fornecedores (ticket 01): marca "Fornecedor Restrito" na
        # ficha/lista, visível só para o grupo de negócio.
        'views/res_partner_sigilo_views.xml',
        # DESATIVADO 07/11 (pagamento a prazo: so Recebimento do PDV ou
        # fatura nativa do Odoo): wizard do botao "Registrar Pagamento" do
        # cadastro ficou dormente (import/ACL/action/testes comentados).
        # 'views/prazo_pagamento_wizard_views.xml',
        # PIVOT 12/12: restaura o groups_id NATIVO dos 10 menus-raiz que a
        # gestão de acessos prendia em base.group_system. Via <function>
        # porque os módulos donos de menus opcionais saíram das depends.
        'data/restaurar_menus_nativos.xml',
        # prazo-por-contato (ticket 08): liga account_use_credit_limit nas
        # empresas para o grupo nativo Credit Limits aparecer na ficha do
        # contato (idempotente — só empresas com a flag falsa).
        'data/prazo_credito_config.xml',
        # prazo-fatura-na-aba: retroativo one-shot da fatura no histórico
        # A Prazo (idempotente — roda a cada upgrade sem efeito colateral).
        'data/prazo_fatura_backfill.xml',
        # DESATIVADO 07/11: o widget nativo "pagamento/outstanding" da fatura
        # do Odoo VOLTOU — é um dos caminhos válidos de recebimento (PDV ou
        # fatura nativa). Reverter o hide junto com o wizard.
        # 'views/account_move_hide_outstanding.xml',
        'views/pos_session_fechamento_views.xml',
        'views/web_login_cleanup.xml',
        'views/pos_order_report_analise_views.xml',
        'views/consulta_vendas_caixa_dia_views.xml',
        # gestao-acessos-por-funcao: operação de baseline "zerar" (ticket 11).
        # Carregada ANTES da lista Pessoas — a lista referencia esta action.
        'views/acessos_zerar_views.xml',
        # gestao-acessos-por-funcao: menu Acessos + lista Pessoas (leitura).
        'views/acessos_pessoas_views.xml',
        # acessos-quadro-visual: menu "Quadro" sob a raiz Acessos (depois da
        # view que cria o menu raiz). Client action de página cheia.
        'views/acessos_quadro_views.xml',
        'views/acessos_consulta_views.xml',
        'views/acessos_consulta_pessoa_views.xml',
        'views/acessos_perfis_views.xml',
        'views/acessos_atribuir_views.xml',
        'views/acessos_historico_views.xml',
        # navegação do perfil "Consulta de vendas" (mesmas actions da
        # consulta existente, fora da raiz do PDV).
        'views/acessos_consulta_vendas_menu_views.xml',
        # nfe-modelo-55: filial destinatária na transferência de estoque
        # (origem da NF-e modelo 55).
        'views/stock_picking_nfe_views.xml',
        # nfe-modelo-55: configuração fiscal por empresa + menu Faturamento → NF-e.
        'views/nfe_config_views.xml',
        'views/nfe_documento_views.xml',
        'views/nfe_menus.xml',
        # nfe-modelo-55: referência estável do documento (noupdate).
        'data/nfe_sequence.xml',
        # nfe-modelo-55 (revisão 18/11): sugestões iniciais da configuração
        # NF-e a partir do cadastro nativo, só em campo vazio (idempotente).
        'data/nfe_config_sugestoes.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'meu_modulo_fiscal/static/src/lib/qrious.js',
            'meu_modulo_fiscal/static/src/js/fiscal_contingencia.js',
            # atalhos-teclado-pdv: popup de confirmação operável por teclado
            # (DEC-006: subclasse do SelectionPopup, não patch — patch vazaria
            # pra todos os popups de seleção do Odoo). JS antes do XML.
            'meu_modulo_fiscal/static/src/js/confirm_sale_popup.js',
            'meu_modulo_fiscal/static/src/xml/confirm_sale_popup.xml',
            'meu_modulo_fiscal/static/src/js/confirm_popup.js',
            'meu_modulo_fiscal/static/src/js/auto_invoice_pay_later.js',
            'meu_modulo_fiscal/static/src/js/export_data.js',

            'meu_modulo_fiscal/static/src/js/pos_menu_cleanup.js',
            'meu_modulo_fiscal/static/src/xml/payment_buttons_cleanup.xml',
            'meu_modulo_fiscal/static/src/xml/order_receipt.xml',
            'meu_modulo_fiscal/static/src/css/order_receipt.css',
            # I11: iguala altura Cliente/Acréscimo/Desconto na PaymentScreen
            'meu_modulo_fiscal/static/src/css/payment_screen.css',
            # I3: CSS compartilhado do fechamento de caixa (antes duplicado em 3 lugares)
            'meu_modulo_fiscal/static/src/css/fechamento.css',
            'meu_modulo_fiscal/static/src/xml/acrescimo_button.xml',
            # I9: helper compartilhado entre acrescimo_popup.js e desconto_popup.js
            'meu_modulo_fiscal/static/src/js/valor_popup_helper.js',
            'meu_modulo_fiscal/static/src/js/acrescimo_popup.js',
            'meu_modulo_fiscal/static/src/xml/desconto_button.xml',
            'meu_modulo_fiscal/static/src/js/desconto_popup.js',
            'meu_modulo_fiscal/static/src/js/print_fix.js',
            # validacao-cpf-popup: popup de CPF com validação client-side (bloqueia
            # Apply/ENTER com CPF inválido — evita rejeição da SEFAZ via Focus NFe)
            'meu_modulo_fiscal/static/src/js/cpf_input_popup.js',
            'meu_modulo_fiscal/static/src/xml/cpf_input_popup.xml',
            # I3: helper compartilhado de impressão térmica (fallback window.print)
            'meu_modulo_fiscal/static/src/js/receipt_print_helper.js',
            # fechamento-offline-fila: módulos puros (cálculo local, máquina de
            # replay, outbox persistida), runtime e patches. JS antes do XML e
            # dos patches que os importam.
            'meu_modulo_fiscal/static/src/js/fechamento_offline_core.js',
            'meu_modulo_fiscal/static/src/js/fechamento_replay.js',
            'meu_modulo_fiscal/static/src/js/fechamento_outbox.js',
            'meu_modulo_fiscal/static/src/js/fechamento_offline_runtime.js',
            # estado pendente: banner da navbar + bloqueio de venda. JS antes
            # do XML — o template usa os getters do patch.
            'meu_modulo_fiscal/static/src/js/fechamento_pendente_ui.js',
            # gatilhos do replay automático (online, boot com pendência, 30 s).
            'meu_modulo_fiscal/static/src/js/fechamento_replay_triggers.js',
            'meu_modulo_fiscal/static/src/xml/fechamento_pendente.xml',
            'meu_modulo_fiscal/static/src/css/fechamento_pendente.css',
            # recibo-sangria-impresso: template antes do patch (patch usa renderToElement)
            'meu_modulo_fiscal/static/src/xml/sangria_receipt.xml',
            'meu_modulo_fiscal/static/src/js/cash_move_popup_patch.js',
            'meu_modulo_fiscal/static/src/js/fechamento_button.js',
            'meu_modulo_fiscal/static/src/xml/fechamento_button.xml',
            # simplificar-fechamento: remove inputs "Counted" de bank/PIX do popup
            'meu_modulo_fiscal/static/src/xml/fechamento_simplificar.xml',
            'meu_modulo_fiscal/static/src/xml/fechamento_receipt.xml',
            'meu_modulo_fiscal/static/src/xml/comprovante_parcial_receipt.xml',
            # recebimento-multiplas-faturas: popup de seleção múltipla
            # (uma caixinha por fatura) + comprovante único com lista e total.
            # Componente próprio (não herda o SelectionPopup do core, DEC-014);
            # helper puro antes do componente, JS antes do XML, e o popup antes
            # do recebimento_button.js que o importa.
            'meu_modulo_fiscal/static/src/js/recebimento_faturas_helper.js',
            'meu_modulo_fiscal/static/src/js/recebimento_faturas_popup.js',
            'meu_modulo_fiscal/static/src/xml/recebimento_faturas_popup.xml',
            'meu_modulo_fiscal/static/src/js/recebimento_button.js',
            'meu_modulo_fiscal/static/src/xml/recebimento_button.xml',
            # botao-atualizar-pdv: item "Atualizar" no menu sanduíche (recupera
            # tela travada sem F5). O XML ancora no node criado por
            # recebimento_button.xml — precisa vir DEPOIS dele nesta lista.
            'meu_modulo_fiscal/static/src/js/atualizar_button.js',
            'meu_modulo_fiscal/static/src/xml/atualizar_button.xml',
            # Logo Grupo 20+ na navbar do POS (override point_of_sale.Navbar)
            # + nome do caixa ao lado da logo (getter caixaLabel do patch).
            # JS antes do XML — o template usa o getter do patch.
            'meu_modulo_fiscal/static/src/js/pos_navbar_logo.js',
            'meu_modulo_fiscal/static/src/xml/pos_navbar_logo.xml',
            'meu_modulo_fiscal/static/src/css/pos_navbar_caixa.css',

            # filtro-pedidos-pagos-pos: filtros client-side na lista de pedidos
            # pagos (chips de tipo de pagamento + search "Valor"/"Data / Hora").
            # JS antes do XML — o template usa os métodos do patch.
            'meu_modulo_fiscal/static/src/js/filtro_pedidos.js',
            'meu_modulo_fiscal/static/src/xml/filtro_pedidos.xml',

            # preco-badge-produto-pdv: badge de preço no card do produto
            # (ProductCard herda + get_price da pricelist da sessão).
            # JS antes do XML — o template usa o getter do patch.
            'meu_modulo_fiscal/static/src/js/preco_badge_produto.js',
            'meu_modulo_fiscal/static/src/xml/preco_badge_produto.xml',
            'meu_modulo_fiscal/static/src/css/preco_badge_produto.css',

            # atalhos-pdv-tabela-classica: tabela clássica fiscal A-V.
            # PaymentScreen A/D · ProductScreen C/E/F/I/J/L/P/Q/V · Navbar B/G/M.
            # Substituiu integralmente o esquema de atalhos anterior (removido
            # no ticket 01), que conflitava nas letras A-E.
            'meu_modulo_fiscal/static/src/js/atalhos_tabela_classica.js',
            # Legenda visual dos atalhos (ticket 05). O JS registra o
            # componente nas telas (patch de statics `components`); o XML o
            # renderiza. JS antes do XML.
            'meu_modulo_fiscal/static/src/js/atalhos_legend.js',
            'meu_modulo_fiscal/static/src/xml/atalhos_legend.xml',
            'meu_modulo_fiscal/static/src/css/atalhos_legend.css',

            # atalhos-pagamento-setas: setas percorrem métodos + Validar e
            # Enter aciona o item destacado (entradas arrowup/arrowdown/enter
            # na tabela acima). O JS de ação vem ANTES da tabela porque a
            # tabela importa as funções dele; o destaque é atributo de DOM
            # pintado pelo CSS (não há template novo).
            'meu_modulo_fiscal/static/src/js/atalhos_pagamento_setas.js',
            'meu_modulo_fiscal/static/src/css/atalhos_pagamento_setas.css',

        ],
        'web.assets_web': [
            'meu_modulo_fiscal/static/src/js/user_menu_cleanup.js',
        ],
        # impressao-transferencia-interna: print dialog A4 do delivery slip
        # (stock.picking internal/incoming) em vez de download de PDF.
        'web.assets_backend': [
            'meu_modulo_fiscal/static/src/js/picking_print_helper.js',
            # etiquetas-produto-impressao: botão de impressão direta no wizard de
            # etiquetas. O JS registra o campo que fala com o QZ Tray (instalado
            # no PC da impressora); o XML o renderiza. JS antes do XML.
            'meu_modulo_fiscal/static/src/js/etiqueta_qz_print.js',
            'meu_modulo_fiscal/static/src/xml/etiqueta_qz_print.xml',
            # selo-ambiente-teste: badge "TESTE" no navbar (só renderiza com
            # env var ODOO_ENV_LABEL setada no container; PROD não recebe).
            'meu_modulo_fiscal/static/src/js/env_badge.js',
            'meu_modulo_fiscal/static/src/xml/env_badge.xml',
            'meu_modulo_fiscal/static/src/css/env_badge.scss',
            # consulta-vendas-caixa-dia: client action backend (caixa -> dia ->
            # tabela). JS antes do XML — o template usa os helpers do componente.
            'meu_modulo_fiscal/static/src/js/consulta_vendas_caixa_dia.js',
            'meu_modulo_fiscal/static/src/xml/consulta_vendas_caixa_dia.xml',
            # consulta-vendas-caixa-dia-ui-ux: estilos escopados na consulta
            # (nunca no bundle do POS nem em componentes globais do backend).
            'meu_modulo_fiscal/static/src/css/consulta_vendas_caixa_dia.scss',
            # rastreio-produto: widget do is_storable no form do produto
            # (modal de confirmação ao desmarcar). JS antes do XML — o
            # template usa a classe/handler registrados no JS.
            'meu_modulo_fiscal/static/src/js/rastreio_produto.js',
            'meu_modulo_fiscal/static/src/xml/rastreio_produto.xml',
            # acessos-consulta-matriz: widget do campo Json `matriz` nos
            # formulários de acessos. Só backend — NUNCA no bundle do POS.
            # JS antes do XML — o template usa os helpers do componente.
            'meu_modulo_fiscal/static/src/js/acessos_matriz.js',
            'meu_modulo_fiscal/static/src/xml/acessos_matriz.xml',
            'meu_modulo_fiscal/static/src/css/acessos_matriz.scss',
            # acessos-quadro-visual (fase 2): quadro de 3 colunas que REUSA o
            # widget da matriz. Só backend — NUNCA no bundle do PDV. O JS do
            # quadro importa a matriz, então vem DEPOIS dela; JS antes do XML
            # (o template usa os métodos do componente).
            'meu_modulo_fiscal/static/src/js/acessos_quadro.js',
            'meu_modulo_fiscal/static/src/xml/acessos_quadro.xml',
            'meu_modulo_fiscal/static/src/css/acessos_quadro.scss',
        ],
    },
    'installable': True,
    'application': False,
    'license': 'OPL-1',
}
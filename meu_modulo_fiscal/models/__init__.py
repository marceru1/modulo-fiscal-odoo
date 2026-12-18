from . import x_prazo_movimentacao
from . import account_payment
from . import account_move
from . import res_partner
# sigilo-fornecedores: vínculo produto × fornecedor restrito (ticket 04).
from . import product_supplierinfo
# sigilo-fornecedores: pedido de compra não expõe fornecedor comum (ticket 05).
from . import purchase_order
# sigilo-fornecedores: a fusão nativa não pode lavar a marca herdada.
from . import base_partner_merge
from . import pos_payment_method
from . import campos_fiscais
from . import rastreio_produto
from . import recursos_variantes
from . import pos_order
# Contingência/retorno fiscal do pedido, caixa e sessão em arquivos próprios
# (spec §2: uma fronteira por arquivo).
from . import pos_order_contingencia
from . import pos_config
from . import pos_session
from . import consulta_vendas_caixa_dia
from . import tabela_ncm
from . import ir_http
from . import res_company
from . import res_config_settings
from . import report_pos_order
# NF-e modelo 55: origem na transferência de estoque (feature nfe-modelo-55).
from . import stock_picking
from . import nfe_config
# Aba NF-e na página da empresa: janela para o nfe.config (fonte única).
from . import res_company_nfe
# Consulta/reuso do DANFE (mixin abstrato herdado por nfe.documento) — spec §2.
from . import nfe_documento_danfe
from . import nfe_documento
# Item da NF-e 55 em arquivo próprio (spec §2: fronteira documento × item).
from . import nfe_documento_linha
# PIVOT 12/12: restauração (idempotente) dos grupos nativos dos 10 menus-raiz
# que a gestão de acessos prendia em base.group_system.
from . import menus_nativos

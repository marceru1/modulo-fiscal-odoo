from . import test_recebimento
from . import test_prazo_fatura
from . import test_prazo_contato
from . import test_prazo_limite_pdv
# Desativado 07/11 junto com o wizard do cadastro (dormente).
# from . import test_prazo_pagamento_wizard
from . import test_prazo_credito_config
from . import test_fechamento_simplificado
from . import test_fechamento_offline_snapshot
from . import test_fechamento_offline_parity
from . import test_fechamento_report_doctype
from . import test_etiquetas_wizard
from . import test_analise_vendas_pdv
from . import test_consulta_vendas_caixa_dia
from . import test_pago_vendas_do_dia
from . import test_rastreio_produto_default
from . import test_nfe_elegibilidade
from . import test_nfe_config
from . import test_nfe_config_tributaria
from . import test_nfe_documento
from . import test_nfe_custo
from . import test_nfe_acesso
from . import test_nfe_dados_fiscais
from . import test_nfe_validacao
from . import test_nfe_emissao
from . import test_nfe_danfe
from . import test_nfe_divergencia

# Sigilo de fornecedores (ticket 01: marca explícita e herança em cadeia).
from . import test_sigilo_fornecedores_contato
# Sigilo de fornecedores (ticket 04: vínculo produto × fornecedor).
from . import test_sigilo_fornecedores_supplierinfo
# Sigilo de fornecedores (ticket 05: pedidos de compra).
from . import test_sigilo_fornecedores_compras
# Sigilo de fornecedores (ticket 06: fornecedor nasce restrito).
from . import test_sigilo_fornecedores_criacao
# PIVOT 12/12: menus-raiz restaurados ao groups_id nativo.
from . import test_menus_nativos_restaurados

# Lane 03: persistência do PDV pelo percurso nativo do core 18
# (sync_from_ui → _process_order → read_pos_data) e upgrade idempotente.
from . import test_pdv_sincronizacao_nativa

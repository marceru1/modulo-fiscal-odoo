#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Provisionamento idempotente do ambiente Playwright (rodar no Odoo shell).

Uso (na base DEV/homologação de teste, NUNCA em produção):

    ODOO_E2E_PROVISION=1 \
    ODOO_E2E_COMPANY='E2E Playwright' \
    ODOO_E2E_EMAIL='playwright-pdv@example.test' \
    ODOO_E2E_SECRET_FILE="$HOME/.config/odoo-e2e/pdv.env" \
    odoo-bin shell -d <db> --no-http < e2e/provisioning/provision_e2e.py

O que garante (idempotente — rodar de novo não duplica):
- usuário interno e2e com grupos mínimos (vender/abrir/fechar/consultar);
- dados fiscais mínimos da empresa de teste (somente campos VAZIOS);
- diário de caixa + meio de pagamento em dinheiro;
- meio de pagamento A Prazo (`pay_later`, sem diário — é assim que o core
  deriva o tipo, ver `pos_payment_method.py:103-110`);
- caixa (pos.config) serial com cash control e os dois meios;
- produto fiscal e clientes sintéticos com CPF/CNPJ válidos;
- parceiros da conta a prazo com `credit_limit` (um dentro do limite da venda
  de teste, um zerado e um abaixo do preço do produto, para o cenário de
  bloqueio).

Senha:
- primeira execução: gera senha longa e grava no arquivo 0600 fora do repo;
- execuções seguintes: NÃO altera a senha, a menos que
  ODOO_E2E_ROTATE_PASSWORD=1 ou ODOO_E2E_PASSWORD seja informada.

Sem ODOO_E2E_PROVISION=1 o script é DRY-RUN: só relata o que faria.

Os nomes/IDs não são renomeados; o script nunca apaga registros.
"""

import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

from odoo import fields

PREFIX = "[e2e-provision]"

DEFAULT_EMAIL = "playwright-pdv@example.test"
DEFAULT_COMPANY = ""
DEFAULT_POS_CONFIG = "E2E Playwright Caixa"
DEFAULT_CASH_JOURNAL = "E2E Caixa"
DEFAULT_CASH_JOURNAL_CODE = "E2EC"
DEFAULT_PAYMENT_METHOD = "E2E Dinheiro"
# O tipo `pay_later` NÃO é gravado: o core o deriva de journal_id vazio
# (`@api.depends('journal_id','split_transactions')` em
# addons/point_of_sale/models/pos_payment_method.py:103-110).
DEFAULT_PAYMENT_METHOD_PRAZO = "E2E A Prazo"
PRAZO_REF = "E2E-PRAZO"
PRAZO_ZERADO_REF = "E2E-PRAZO-ZERADO"
PRAZO_EXCEDIDO_REF = "E2E-PRAZO-EXCEDIDO"
DEFAULT_PRODUCT_REF = "E2E-NFCE-01"
DEFAULT_PRODUCT_NAME = "E2E Produto Fiscal"
DEFAULT_CPF = "52998224725"
DEFAULT_CNPJ = "11222333000181"
DEFAULT_NCM_CODE = "6109.10.00"
DEFAULT_COMPANY_CNPJ = "26343314000180"
DEFAULT_SECRET_FILE = "~/.config/odoo-e2e/pdv.env"


def log(message):
    print("%s %s" % (PREFIX, message))


def _values_pending(record, values):
    """Devolve só os campos cujo valor difere do registro.

    Idempotência de verdade: reexecutar o provisionamento com um caixa aberto
    não pode reescrever um meio de pagamento já correto — o core recusa
    ``write`` em pos.payment.method com sessão aberta
    (addons/point_of_sale/models/pos_payment_method.py:136-145). O mesmo vale
    para pos.config: campos proibidos com sessão aberta só passam pelo
    contexto de bypass.
    """
    pending = {}
    for field, value in values.items():
        current = record[field]
        if isinstance(value, (list, tuple)) and value and isinstance(value[0], (list, tuple)):
            command = value[0][0]
            ids = value[0][2] if len(value[0]) > 2 else []
            if command == fields.Command.SET and sorted(current.ids) == sorted(ids or []):
                continue
            pending[field] = value
            continue
        if hasattr(current, "_fields"):
            # many2one: compara id; o registro pode vir como recordset ou id.
            current_id = current.id or False
            incoming_id = value.id if hasattr(value, "id") else (value or False)
            if current_id == incoming_id:
                continue
            pending[field] = value
            continue
        if current == value:
            continue
        pending[field] = value
    return pending


def apply_write(record, values, label):
    """Escreve apenas o que difere; em DRY-RUN só relata o que faria."""
    pending = _values_pending(record, values)
    if not pending:
        log("%s: já está conforme." % label)
        return record
    if DRY_RUN:
        log("%s: atualizaria %s" % (label, ", ".join(sorted(pending))))
        return record
    record.write(pending)
    log("%s: atualizado (%s)" % (label, ", ".join(sorted(pending))))
    return record


def fail(message):
    raise SystemExit("%s ERROR: %s" % (PREFIX, message))


def env_text(name, default=""):
    return (os.environ.get(name) or default).strip()


def env_flag(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def env_float(name, default):
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        fail("%s precisa ser numérico: %r" % (name, raw))


def digits(value):
    return "".join(ch for ch in str(value or "") if ch.isdigit())


DRY_RUN = not env_flag("ODOO_E2E_PROVISION")
FILL_COMPANY = env_flag("ODOO_E2E_FILL_COMPANY", True)
ROTATE_PASSWORD = env_flag("ODOO_E2E_ROTATE_PASSWORD")

EMAIL = env_text("ODOO_E2E_EMAIL", DEFAULT_EMAIL)
COMPANY_NAME = env_text("ODOO_E2E_COMPANY", DEFAULT_COMPANY)
POS_CONFIG_NAME = env_text("ODOO_E2E_POS_CONFIG", DEFAULT_POS_CONFIG)
CASH_JOURNAL_NAME = env_text("ODOO_E2E_CASH_JOURNAL", DEFAULT_CASH_JOURNAL)
CASH_JOURNAL_CODE = env_text("ODOO_E2E_CASH_JOURNAL_CODE", DEFAULT_CASH_JOURNAL_CODE)
PAYMENT_METHOD_NAME = env_text("ODOO_E2E_PAYMENT_METHOD", DEFAULT_PAYMENT_METHOD)
PAYMENT_METHOD_PRAZO_NAME = env_text(
    "ODOO_E2E_PAYMENT_METHOD_PRAZO", DEFAULT_PAYMENT_METHOD_PRAZO
)
# Limite do parceiro "E2E Prazo" (venda de teste = preço do produto). O default
# mantém folga para várias execuções: cada venda a prazo bem-sucedida ACRESCENTA
# ao saldo do contato (faturas postadas), e o provisionamento não apaga débito.
PRAZO_LIMIT = env_float("ODOO_E2E_PRAZO_LIMIT", 100.0)
# Limite abaixo do preço do produto: bloqueio determinístico, sem depender do
# saldo acumulado (10,00 > 5,00 em qualquer execução).
PRAZO_EXCEDIDO_LIMIT = env_float("ODOO_E2E_PRAZO_EXCEDIDO_LIMIT", 5.0)
PRODUCT_REF = env_text("ODOO_E2E_PRODUCT_REF", DEFAULT_PRODUCT_REF)
PRODUCT_NAME = env_text("ODOO_E2E_PRODUCT_NAME", DEFAULT_PRODUCT_NAME)
PRODUCT_PRICE = env_float("ODOO_E2E_PRODUCT_PRICE", 10.0)
CPF = digits(env_text("ODOO_E2E_CPF", DEFAULT_CPF))
CNPJ = digits(env_text("ODOO_E2E_CNPJ", DEFAULT_CNPJ))
NCM_CODE = env_text("ODOO_E2E_NCM_CODE", DEFAULT_NCM_CODE)
COMPANY_CNPJ = digits(env_text("ODOO_E2E_COMPANY_CNPJ", DEFAULT_COMPANY_CNPJ))
SECRET_FILE = Path(
    os.path.expanduser(
        env_text("ODOO_E2E_ENV_FILE")
        or env_text("ODOO_E2E_SECRET_FILE", DEFAULT_SECRET_FILE)
    )
).expanduser()
PASSWORD_FROM_ENV = os.environ.get("ODOO_E2E_PASSWORD") or ""

PRODUCT_CFOP = env_text("ODOO_E2E_PRODUCT_CFOP", "5102")
PRODUCT_ICMS = env_text("ODOO_E2E_PRODUCT_ICMS", "102")
PRODUCT_PIS = env_text("ODOO_E2E_PRODUCT_PIS", "07")
PRODUCT_COFINS = env_text("ODOO_E2E_PRODUCT_COFINS", "07")


def resolve_company(env):
    if COMPANY_NAME:
        companies = env["res.company"].search([("name", "=", COMPANY_NAME)])
        if len(companies) != 1:
            fail(
                "empresa %r: esperado exatamente 1 registro, encontrado %d. "
                "Crie/selecione a base de teste correta ou ajuste ODOO_E2E_COMPANY."
                % (COMPANY_NAME, len(companies))
            )
        return companies
    if not env_flag("ODOO_E2E_ALLOW_DEFAULT_COMPANY"):
        fail(
            "ODOO_E2E_COMPANY não definido. Informe a empresa de teste ou, "
            "conscientemente, defina ODOO_E2E_ALLOW_DEFAULT_COMPANY=1."
        )
    log("AVISO: usando a empresa padrão do shell: %s" % env.company.name)
    return env.company


def fill_company_fiscal(env, company):
    """Preenche SOMENTE campos vazios; nunca sobrescreve cadastro existente."""
    updates = {}
    if not company.country_id:
        updates["country_id"] = env.ref("base.br").id
    elif company.country_id.code != "BR":
        fail(
            "empresa %r está no país %s; o aceite NFC-e exige BR. "
            "Use uma empresa brasileira de teste (não alteramos país automaticamente)."
            % (company.name, company.country_id.code)
        )
    if company.currency_id and company.currency_id.name != "BRL":
        fail(
            "empresa %r usa %s; o aceite exige BRL (não alteramos moeda automaticamente)."
            % (company.name, company.currency_id.name)
        )
    if not company.state_id:
        state = env["res.country.state"].search(
            [("country_id.code", "=", "BR"), ("code", "=", "AM")], limit=1
        )
        if not state:
            fail("estado AM não encontrado; base sem dados de país BR?")
        updates["state_id"] = state.id
    if not company.vat:
        updates["vat"] = COMPANY_CNPJ
    if not company.x_cnpj:
        updates["x_cnpj"] = COMPANY_CNPJ
    if not company.x_ie:
        updates["x_ie"] = env_text("ODOO_E2E_COMPANY_IE", "130000000")
    if not company.x_endereco_linha1:
        updates["x_endereco_linha1"] = "AV. E2E, 100"
    if not company.x_endereco_linha2:
        updates["x_endereco_linha2"] = "CENTRO, MANAUS, AM"
    if not company.x_uf_codigo:
        updates["x_uf_codigo"] = "13"
    if not company.x_ambiente_fiscal:
        updates["x_ambiente_fiscal"] = "homologacao"
    if not updates:
        log("empresa %r: dados fiscais já completos." % company.name)
        return company
    if DRY_RUN:
        log("empresa %r: preencheria %s" % (company.name, ", ".join(sorted(updates))))
        return company
    company.write(updates)
    log("empresa %r: campos fiscais vazios preenchidos: %s" % (company.name, ", ".join(sorted(updates))))
    return company


def ensure_user(env, company):
    groups = [
        env.ref("base.group_user"),
        env.ref("point_of_sale.group_pos_user"),
        env.ref("stock.group_stock_user"),
    ]
    vals = {
        "name": "E2E Playwright PDV",
        "login": EMAIL,
        "email": EMAIL,
        "lang": "en_US",
        "tz": "America/Manaus",
        "active": True,
        "share": False,
        "company_id": company.id,
        "company_ids": [(6, 0, [company.id])],
        "groups_id": [(6, 0, [group.id for group in groups])],
    }
    user = env["res.users"].with_context(active_test=False).search([("login", "=", EMAIL)], limit=2)
    if len(user) > 1:
        fail("login %r duplicado; corrija manualmente antes de provisionar." % EMAIL)

    password = ""
    password_known = False
    if user:
        if not DRY_RUN:
            user.write(vals)
        log("usuário %r já existe (id=%s); grupos/empresa reconciliados." % (EMAIL, user.id))
        if PASSWORD_FROM_ENV or ROTATE_PASSWORD:
            password = PASSWORD_FROM_ENV or secrets.token_urlsafe(32)
            if not DRY_RUN:
                user.write({"password": password})
            password_known = True
            log("senha do usuário e2e rotacionada.")
        else:
            log("senha NÃO alterada (use ODOO_E2E_ROTATE_PASSWORD=1 para rotacionar).")
    else:
        password = PASSWORD_FROM_ENV or secrets.token_urlsafe(32)
        password_known = True
        if DRY_RUN:
            log("criaria o usuário interno %r nos grupos mínimos." % EMAIL)
            return None, password, password_known
        user = env["res.users"].with_company(company).create(dict(vals, password=password))
        log("usuário interno %r criado (id=%s)." % (EMAIL, user.id))

    if not DRY_RUN:
        for xmlid in ("point_of_sale.group_pos_user", "stock.group_stock_user"):
            if not user.has_group(xmlid):
                fail("usuário criado/atualizado sem o grupo %s." % xmlid)
    return user, password, password_known


def first_account(env, company, account_type):
    return env["account.account"].with_company(company).search(
        [("company_ids", "in", company.id), ("account_type", "=", account_type)], limit=1
    )


def ensure_cash_journal(env, company):
    journal = env["account.journal"].search(
        [("name", "=", CASH_JOURNAL_NAME), ("company_id", "=", company.id), ("type", "=", "cash")],
        limit=2,
    )
    if len(journal) > 1:
        fail("mais de um diário de caixa %r na empresa." % CASH_JOURNAL_NAME)
    if not journal:
        if DRY_RUN:
            log("criaria o diário de caixa %r (%s)." % (CASH_JOURNAL_NAME, CASH_JOURNAL_CODE))
            return None
        journal = env["account.journal"].with_company(company).create(
            {
                "name": CASH_JOURNAL_NAME,
                "code": CASH_JOURNAL_CODE,
                "type": "cash",
                "company_id": company.id,
            }
        )
        log("diário de caixa %r criado (id=%s)." % (CASH_JOURNAL_NAME, journal.id))
    else:
        log("diário de caixa %r já existe (id=%s)." % (CASH_JOURNAL_NAME, journal.id))

    # O pos.config exige profit/loss accounts no diário de caixa
    # (_check_profit_loss_cash_journal, pos_config.py).
    updates = {}
    if not journal.profit_account_id:
        account = company.default_cash_difference_income_account_id or first_account(
            env, company, "income"
        )
        if not account:
            fail("sem conta de receita para profit_account_id do diário de caixa.")
        updates["profit_account_id"] = account.id
    if not journal.loss_account_id:
        account = company.default_cash_difference_expense_account_id or first_account(
            env, company, "expense"
        )
        if not account:
            fail("sem conta de despesa para loss_account_id do diário de caixa.")
        updates["loss_account_id"] = account.id
    if updates:
        if DRY_RUN:
            log("completaria contas de diferença de caixa: %s" % ", ".join(sorted(updates)))
        else:
            journal.write(updates)
            log("contas de diferença de caixa completadas.")
    return journal


def ensure_payment_method(env, company, journal):
    method = env["pos.payment.method"].with_context(active_test=False).search(
        [("name", "=", PAYMENT_METHOD_NAME), ("company_id", "=", company.id)], limit=2
    )
    if len(method) > 1:
        fail("mais de um meio de pagamento %r na empresa." % PAYMENT_METHOD_NAME)
    if DRY_RUN and not method:
        log("criaria o meio de pagamento %r (dinheiro)." % PAYMENT_METHOD_NAME)
        return None
    vals = {
        "name": PAYMENT_METHOD_NAME,
        "company_id": company.id,
        "journal_id": journal.id,
        "payment_method_type": "none",
        "active": True,
    }
    if method:
        apply_write(method, vals, "meio de pagamento %r" % PAYMENT_METHOD_NAME)
        log("meio de pagamento %r reconciliado (id=%s)." % (PAYMENT_METHOD_NAME, method.id))
    else:
        method = env["pos.payment.method"].with_company(company).create(vals)
        log("meio de pagamento %r criado (id=%s)." % (PAYMENT_METHOD_NAME, method.id))
    if not DRY_RUN and not method.is_cash_count:
        fail("meio de pagamento %r não ficou como dinheiro (journal cash)." % PAYMENT_METHOD_NAME)
    return method


def ensure_pay_later_method(env, company):
    """Meio de pagamento A Prazo (``pay_later``) do caixa e2e.

    O core NÃO tem um campo gravado de tipo: ``type`` é computado de
    ``journal_id`` — sem diário, vira ``pay_later``
    (addons/point_of_sale/models/pos_payment_method.py:103-110). Por isso o
    método é criado com ``journal_id`` vazio e ``split_transactions`` (mesmo
    shape do "Customer Account" que o core cria em
    pos_config.py:998-1007). Não é "journal crediário": não existe diário
    desse tipo no core; usar um diário cash/bank mudaria o tipo para
    cash/bank e o fluxo a prazo do módulo nunca seria exercido.
    """
    method = env["pos.payment.method"].with_context(active_test=False).search(
        [("name", "=", PAYMENT_METHOD_PRAZO_NAME), ("company_id", "=", company.id)],
        limit=2,
    )
    if len(method) > 1:
        fail("mais de um meio de pagamento %r na empresa." % PAYMENT_METHOD_PRAZO_NAME)
    vals = {
        "name": PAYMENT_METHOD_PRAZO_NAME,
        "company_id": company.id,
        "journal_id": False,
        "split_transactions": True,
        "payment_method_type": "none",
        "active": True,
    }
    if DRY_RUN and not method:
        log("criaria o meio de pagamento %r (A Prazo/pay_later)." % PAYMENT_METHOD_PRAZO_NAME)
        return None
    if method:
        apply_write(method, vals, "meio de pagamento %r" % PAYMENT_METHOD_PRAZO_NAME)
        log("meio de pagamento %r reconciliado (id=%s)." % (PAYMENT_METHOD_PRAZO_NAME, method.id))
    else:
        method = env["pos.payment.method"].with_company(company).create(vals)
        log("meio de pagamento %r criado (id=%s)." % (PAYMENT_METHOD_PRAZO_NAME, method.id))
    if not DRY_RUN and method.type != "pay_later":
        fail(
            "meio de pagamento %r não ficou pay_later (type=%s); confira journal_id vazio."
            % (PAYMENT_METHOD_PRAZO_NAME, method.type)
        )
    return method


def ensure_product(env, company):
    ncm = env["br.ncm"].search([("code", "=", NCM_CODE)], limit=1)
    if not ncm:
        ncm = env["br.ncm"].search([], limit=1)
    if not ncm:
        fail("tabela br.ncm vazia; instale/atualize meu_modulo_fiscal antes.")
    template = env["product.template"].with_context(active_test=False).search(
        [("default_code", "=", PRODUCT_REF)], limit=2
    )
    if len(template) > 1:
        fail("mais de um produto com default_code=%r." % PRODUCT_REF)
    vals = {
        "name": PRODUCT_NAME,
        "default_code": PRODUCT_REF,
        "list_price": PRODUCT_PRICE,
        "available_in_pos": True,
        "sale_ok": True,
        "type": "consu",
        "taxes_id": [(6, 0, [])],
        "x_ncm_id": ncm.id,
        "x_origem": "0",
        "x_cfop": PRODUCT_CFOP,
        "x_icms": PRODUCT_ICMS,
        "x_pis": PRODUCT_PIS,
        "x_cofins": PRODUCT_COFINS,
    }
    if "is_storable" in env["product.template"]._fields:
        vals["is_storable"] = False
    if DRY_RUN and not template:
        log("criaria o produto fiscal %r (%s, R$ %.2f)." % (PRODUCT_NAME, PRODUCT_REF, PRODUCT_PRICE))
        return None
    if template:
        apply_write(template, vals, "produto %r" % PRODUCT_REF)
        log("produto %r reconciliado (id=%s, NCM=%s)." % (PRODUCT_REF, template.id, ncm.code))
    else:
        template = env["product.template"].with_company(company).create(vals)
        log("produto %r criado (id=%s, NCM=%s)." % (PRODUCT_REF, template.id, ncm.code))
    return template


def ensure_partner(env, company, ref, name, document=None, credit_limit=None):
    partner = env["res.partner"].with_context(active_test=False).search([("ref", "=", ref)], limit=2)
    if len(partner) > 1:
        fail("mais de um parceiro com ref=%r." % ref)
    vals = {
        "name": name,
        "ref": ref,
        "customer_rank": 1,
        "active": True,
    }
    if document:
        vals["vat"] = document
    if credit_limit is not None:
        # credit_limit é company_dependent e restrito aos grupos de
        # contabilidade no formulário; o shell roda como superusuário e usa o
        # contexto da empresa e2e para gravar o valor certo.
        vals["credit_limit"] = credit_limit
    if DRY_RUN and not partner:
        log(
            "criaria o cliente sintético %r (%s%s)."
            % (
                ref,
                name,
                "" if credit_limit is None else ", limite %.2f" % credit_limit,
            )
        )
        return None
    record = partner.with_company(company) if partner else env["res.partner"].with_company(company)
    if partner:
        apply_write(record, vals, "cliente %r" % ref)
        log("cliente %r reconciliado (id=%s)." % (ref, partner.id))
    else:
        partner = record.create(vals)
        log("cliente %r criado (id=%s)." % (ref, partner.id))
    return partner


def ensure_pos_config(env, company, payment_methods):
    config = env["pos.config"].with_context(active_test=False).search(
        [("name", "=", POS_CONFIG_NAME), ("company_id", "=", company.id)], limit=2
    )
    if len(config) > 1:
        fail("mais de um caixa %r na empresa." % POS_CONFIG_NAME)
    vals = {
        "name": POS_CONFIG_NAME,
        "company_id": company.id,
        # ATENCAO (runtime): esta lista SUBSTITUI os meios de pagamento do
        # caixa, removendo qualquer outro meio ja configurado. Decisao
        # deliberada para o caixa dedicado "E2E Playwright Caixa"; se esta base
        # for compartilhada com outros roteiros que usem o MESMO caixa, a
        # reconciliacao pode interferir neles. Revisar antes de rodar em base
        # compartilhada (nao alterar as cegas).
        "payment_method_ids": [(6, 0, [method.id for method in payment_methods])],
        "active": True,
        "module_pos_restaurant": False,
        "is_order_printer": False,
        "iface_print_auto": False,
        "iface_print_skip_screen": False,
        "iface_cashdrawer": False,
    }
    if not config:
        warehouse = env["stock.warehouse"].with_company(company).search(
            [("company_id", "=", company.id)], limit=1
        )
        if not warehouse:
            fail("empresa %r sem depósito (stock.warehouse)." % company.name)
        vals["warehouse_id"] = warehouse.id
        if warehouse.pos_type_id:
            vals["picking_type_id"] = warehouse.pos_type_id.id
        sale_journal = env["account.journal"].with_company(company)._ensure_company_account_journal()
        vals["journal_id"] = sale_journal.id
        invoice_journal = env["account.journal"].with_company(company).search(
            [("type", "=", "sale"), ("company_id", "=", company.id)], limit=1
        )
        if invoice_journal:
            vals["invoice_journal_id"] = invoice_journal.id
        if DRY_RUN:
            log("criaria o caixa %r com cash control e meio de pagamento em dinheiro." % POS_CONFIG_NAME)
            return None
        config = env["pos.config"].with_company(company).create(vals)
        log("caixa %r criado (id=%s)." % (POS_CONFIG_NAME, config.id))
    else:
        # Sessão aberta proíbe mudar payment_method_ids por padrão
        # (pos_config.py:503-512); o contexto de bypass existe para ajustes
        # programáticos no caixa. O frontend do PDV recarrega a lista de meios
        # ao abrir uma nova sessão de navegador.
        apply_write(
            config.with_context(bypass_payment_method_ids_forbidden_change=True),
            vals,
            "caixa %r" % POS_CONFIG_NAME,
        )
        log("caixa %r reconciliado (id=%s)." % (POS_CONFIG_NAME, config.id))
    if not DRY_RUN and not config.cash_control:
        fail("caixa %r sem cash_control após reconciliar os meios de pagamento." % POS_CONFIG_NAME)
    return config


def write_secret_file(env, company, config, password, password_known):
    middleware_url = (
        env["ir.config_parameter"].sudo().get_param("meu_modulo_fiscal.middleware_url") or ""
    ).strip()
    if not middleware_url:
        log(
            "AVISO: meu_modulo_fiscal.middleware_url vazio. O preflight do Playwright "
            "vai bloquear até o destino ser configurado e o provisionamento rodar de novo."
        )
    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    values = [
        ("ODOO_E2E_BASE_URL", env_text("ODOO_E2E_BASE_URL")),
        ("ODOO_E2E_DB", env.cr.dbname),
        ("ODOO_E2E_EMAIL", EMAIL),
        ("ODOO_E2E_COMPANY", company.name),
        ("ODOO_E2E_POS_CONFIG", POS_CONFIG_NAME),
        ("ODOO_E2E_PRODUCT_REF", PRODUCT_REF),
        ("ODOO_E2E_PAYMENT_METHOD", PAYMENT_METHOD_NAME),
        ("ODOO_E2E_PAYMENT_METHOD_PRAZO", PAYMENT_METHOD_PRAZO_NAME),
        ("ODOO_E2E_CPF", CPF),
        ("ODOO_E2E_CNPJ", CNPJ),
        ("ODOO_E2E_MIDDLEWARE_URL", middleware_url),
        ("ODOO_E2E_PROVISIONED_AT", timestamp),
    ]
    if password_known and password:
        values.insert(3, ("ODOO_E2E_PASSWORD", password))
    managed_keys = {key for key, _ in values} | {"ODOO_E2E_PASSWORD"}
    existing_values = {}
    existing_other = []
    if SECRET_FILE.exists():
        # Preserva chaves não gerenciadas (allowlists, opções do runner) e uma
        # senha anterior quando esta execução não rotacionou.
        for raw_line in SECRET_FILE.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                existing_other.append(raw_line)
                continue
            if "=" not in line:
                existing_other.append(raw_line)
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key in managed_keys:
                existing_values[key] = value.strip()
            else:
                existing_other.append(raw_line)
    merged = dict(existing_values)
    merged.update({key: value for key, value in values if value})
    ordered_keys = [
        "ODOO_E2E_BASE_URL",
        "ODOO_E2E_DB",
        "ODOO_E2E_EMAIL",
        "ODOO_E2E_PASSWORD",
        "ODOO_E2E_COMPANY",
        "ODOO_E2E_POS_CONFIG",
        "ODOO_E2E_PRODUCT_REF",
        "ODOO_E2E_PAYMENT_METHOD",
        "ODOO_E2E_PAYMENT_METHOD_PRAZO",
        "ODOO_E2E_CPF",
        "ODOO_E2E_CNPJ",
        "ODOO_E2E_MIDDLEWARE_URL",
        "ODOO_E2E_PROVISIONED_AT",
    ]
    lines = ["# Gerado por e2e/provisioning/provision_e2e.py — contém segredo, modo 0600."]
    for key in ordered_keys:
        if merged.get(key):
            lines.append("%s=%s" % (key, merged[key]))
    if not merged.get("ODOO_E2E_PASSWORD"):
        lines.append(
            "# ODOO_E2E_PASSWORD ausente; rode com ODOO_E2E_ROTATE_PASSWORD=1 para gerar uma nova."
        )
    lines.extend(existing_other)
    content = "\n".join(lines) + "\n"
    SECRET_FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = SECRET_FILE.with_name(SECRET_FILE.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, content.encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(str(tmp), str(SECRET_FILE))
    os.chmod(str(SECRET_FILE), 0o600)
    log("arquivo de segredo/execução gravado em %s (0600)." % SECRET_FILE)
    log("middleware snapshot: %s" % (middleware_url or "<vazio>"))
    log("provisionado em: %s" % timestamp)
    if not env_text("ODOO_E2E_BASE_URL"):
        log(
            "AVISO: ODOO_E2E_BASE_URL não informado no shell; copie a base URL do runner "
            "para o .env do Playwright."
        )


def main():
    if "env" not in globals():
        fail("este script precisa rodar dentro de `odoo-bin shell`.")
    log("modo: %s" % ("DRY-RUN (defina ODOO_E2E_PROVISION=1 para aplicar)" if DRY_RUN else "APLICAR"))
    company = resolve_company(env)
    if FILL_COMPANY:
        company = fill_company_fiscal(env, company)
    else:
        log("ODOO_E2E_FILL_COMPANY=0: dados fiscais da empresa não serão completados.")

    user, password, password_known = ensure_user(env, company)
    journal = ensure_cash_journal(env, company)
    payment_method = ensure_payment_method(env, company, journal) if journal else None
    pay_later_method = ensure_pay_later_method(env, company) if journal else None
    if payment_method and pay_later_method:
        ensure_product(env, company)
        ensure_partner(env, company, "E2E-CPF", "E2E Consumidor CPF", CPF)
        ensure_partner(env, company, "E2E-CNPJ", "E2E Consumidor CNPJ", CNPJ)
        # Conta a prazo (PDV-08): a conta vive no CONTATO e o limite é o
        # credit_limit nativo (spec prazo-por-contato, DEC-G). O provisionamento
        # NÃO reseta saldo/faturas: cada execução bem-sucedida do e2e soma ao
        # saldo, então o limite abaixo tem folga (ODOO_E2E_PRAZO_LIMIT).
        ensure_partner(
            env, company, PRAZO_REF, "E2E Prazo", credit_limit=PRAZO_LIMIT
        )
        ensure_partner(
            env, company, PRAZO_ZERADO_REF, "E2E Prazo Zerado", credit_limit=0.0
        )
        ensure_partner(
            env,
            company,
            PRAZO_EXCEDIDO_REF,
            "E2E Prazo Excedido",
            credit_limit=PRAZO_EXCEDIDO_LIMIT,
        )
        config = ensure_pos_config(env, company, [payment_method, pay_later_method])
    else:
        config = None

    if not DRY_RUN:
        env.cr.commit()
        if config:
            write_secret_file(env, company, config, password, password_known)
        log(
            "OK: empresa=%s usuário=%s caixa=%s produto=%s"
            % (company.name, EMAIL, POS_CONFIG_NAME, PRODUCT_REF)
        )
        log(
            "Copie/aponte o arquivo %s para o runner (e2e/.env) e preencha as allowlists "
            "ODOO_E2E_ALLOWED_*." % SECRET_FILE
        )
    else:
        log("DRY-RUN concluído; nenhuma alteração foi gravada.")


main()

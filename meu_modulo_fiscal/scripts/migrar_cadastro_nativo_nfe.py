# -*- coding: utf-8 -*-
# pyright: reportUndefinedVariable=false
"""Copia o cadastro estruturado da NF-e para o cadastro nativo da empresa.

Uso (Odoo shell, SEM escrever):
    odoo-bin shell -c odoo.conf -d grupo20mais --no-http \
        < meu_modulo_fiscal/scripts/migrar_cadastro_nativo_nfe.py

Uso (aplicando):
    NFE_MIGRATE_APPLY=1 odoo-bin shell ... < ...

Regras:
- Só preenche campo nativo VAZIO. Nunca sobrescreve valor existente.
- Se o nativo já tem valor diferente do nfe.config, registra CONFLITO e não
  escreve — a decisão é humana.
- Não toca na aba Fiscal NFC-e (x_cnpj, x_ie, x_endereco_linha*, x_uf_codigo)
  nem nos campos de operação do nfe.config.

Empresa canônica de Rio Preto (decisão 03/12): empresa 5 ("lojas rio"), por
ser a que tem o cadastro NF-e completo. A empresa 2 fica sinalizada como
duplicata para limpeza posterior.
"""
import os
import re

from odoo.addons.meu_modulo_fiscal.models.nfe_config import UF_IBGE_SELECTION

APPLY = os.environ.get('NFE_MIGRATE_APPLY') == '1'

UF_SIGLA = {}
for chave, rotulo in UF_IBGE_SELECTION:
    UF_SIGLA[chave] = rotulo.split(' - ')[0].strip().upper()


def norm(valor):
    if not valor:
        return ''
    return re.sub(r'\s+', ' ', str(valor)).strip().upper()


def digitos(valor):
    return re.sub(r'\D', '', str(valor or ''))


def alfanumerico(valor):
    return re.sub(r'[^0-9A-Za-z]', '', str(valor or '')).upper()


def mesmo_valor(campo, atual, novo):
    if campo == 'state_id':
        return (atual.id if atual else 0) == (novo or 0)
    if campo in ('vat', 'phone', 'zip'):
        return digitos(atual) == digitos(novo)
    if campo in ('l10n_br_ie_code', 'l10n_br_im_code', 'l10n_br_isuf_code'):
        return alfanumerico(atual) == alfanumerico(novo)
    if campo == 'email':
        return (atual or '').strip().lower() == (novo or '').strip().lower()
    return norm(atual) == norm(novo)


def plano_empresa(company, config):
    partner = company.partner_id
    p_vals = {}
    c_vals = {}
    conflitos = []

    def preencher(registro, campo, valor, origem='nfe.config'):
        if not valor:
            return
        atual = registro[campo]
        if not atual:
            alvo = p_vals if registro._name == 'res.partner' else c_vals
            alvo[campo] = valor
        elif not mesmo_valor(campo, atual, valor):
            conflitos.append(
                f'{registro._name}.{campo}: nativo={atual!r} x {origem}={valor!r}'
            )

    # Identificação
    preencher(partner, 'vat', digitos(config.cnpj))
    preencher(company, 'l10n_br_ie_code', config.ie)
    preencher(partner, 'phone', config.telefone)
    preencher(partner, 'email', config.email_fiscal)
    preencher(company, 'l10n_br_im_code', config.inscricao_municipal)
    preencher(partner, 'l10n_br_isuf_code', config.isuf)

    # Endereço — grava direto nos campos estruturados (o inverso atualiza street)
    preencher(partner, 'street_name', (config.logradouro or '').strip())
    preencher(partner, 'street_number', (config.numero or '').strip())
    preencher(partner, 'street_number2', (config.complemento or '').strip())
    preencher(partner, 'street2', config.bairro)
    preencher(partner, 'city', config.municipio)
    preencher(partner, 'zip', config.cep)
    if config.uf:
        sigla = UF_SIGLA.get(config.uf)
        estado = env['res.country.state'].search([
            ('code', '=', sigla),
            ('country_id.code', '=', 'BR'),
        ], limit=1)
        if not estado:
            conflitos.append(f'UF {config.uf!r}: estado {sigla!r} não encontrado no Odoo')
        else:
            preencher(partner, 'state_id', estado.id, origem='nfe.config.uf')
    if not partner.country_id:
        brasil = env.ref('base.br', raise_if_not_found=False)
        if brasil:
            p_vals['country_id'] = brasil.id

    return p_vals, c_vals, conflitos


plano = []
for config in env['nfe.config'].search([], order='company_id'):
    company = config.company_id
    p_vals, c_vals, conflitos = plano_empresa(company, config)
    plano.append((company, p_vals, c_vals, conflitos))

print('=' * 78)
print('MODO:', 'APPLY (vai gravar)' if APPLY else 'DRY-RUN (não grava nada)')
print('=' * 78)
for company, p_vals, c_vals, conflitos in plano:
    print(f'\nEmpresa {company.id} — {company.name}')
    for campo, valor in p_vals.items():
        print(f'  partner.{campo:24} <- {valor!r}')
    for campo, valor in c_vals.items():
        print(f'  company.{campo:24} <- {valor!r}')
    for conflito in conflitos:
        print(f'  CONFLITO: {conflito}')
    if not p_vals and not c_vals and not conflitos:
        print('  (nada a preencher)')

if APPLY:
    for company, p_vals, c_vals, conflitos in plano:
        if p_vals:
            company.partner_id.write(p_vals)
        if c_vals:
            company.write(c_vals)
    env.cr.commit()
    print('\nCOMMIT aplicado.')

    print('\n' + '=' * 78)
    print('VERIFICAÇÃO PÓS-APPLY')
    print('=' * 78)
    for company, _p, _c, _x in plano:
        p = company.partner_id
        print(f'\nEmpresa {company.id} — {company.name}')
        print(f'  vat={p.vat!r} ie={company.l10n_br_ie_code!r} phone={p.phone!r} email={p.email!r}')
        print(f'  street_name={p.street_name!r} street_number={p.street_number!r} '
              f'street_number2={p.street_number2!r}')
        print(f'  street={p.street!r} street2={p.street2!r} city={p.city!r} '
              f'state={p.state_id.code!r} zip={p.zip!r} country={p.country_id.code!r}')

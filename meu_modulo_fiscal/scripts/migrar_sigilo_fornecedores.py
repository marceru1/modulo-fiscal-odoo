# -*- coding: utf-8 -*-
"""Inventário e migração do sigilo de fornecedores.

Uso (Odoo shell, SEM escrever):
    odoo-bin shell -c odoo.conf -d <base> --no-http \
        < meu_modulo_fiscal/scripts/migrar_sigilo_fornecedores.py

Uso (aplicando a lista aprovada):
    SIGILO_FORNECEDORES_APPLY=1 \
    SIGILO_FORNECEDORES_IDS=12,34,56 \
    odoo-bin shell ... < ...

ou, com um arquivo (um id por linha, comentários com #):
    SIGILO_FORNECEDORES_APPLY=1 \
    SIGILO_FORNECEDORES_LISTA=/caminho/lista.txt \
    odoo-bin shell ... < ...

Regras:
- DRY-RUN é o padrão. Nada é escrito sem SIGILO_FORNECEDORES_APPLY=1.
- A classificação é HUMANA (inventário com a CEO). O script não decide quem
  é fornecedor sigiloso: ele marca exatamente os ids da lista aprovada.
- Nunca desmarca. Segunda execução com a mesma lista não altera nada.
- A saída só tem CONTAGENS: nenhum nome, CNPJ, telefone ou razão social.
- O inventário do grupo antigo só existe ANTES do `-u` que o remove. Ordem:
  (1) dry-run na cópia antes do upgrade; (2) `-u meu_modulo_fiscal`;
  (3) dry-run de novo; (4) apply com a lista aprovada.
- O script NÃO concede o grupo novo a ninguém. A concessão inicial é o perfil
  "Fornecedores sigilosos" aplicado pelo painel (a conta precisa estar no
  parâmetro `meu_modulo_fiscal.acessos_contas_tecnicas`).
"""
import os

APPLY = os.environ.get('SIGILO_FORNECEDORES_APPLY') == '1'
IDS_ENV = os.environ.get('SIGILO_FORNECEDORES_IDS', '')
LISTA_PATH = os.environ.get('SIGILO_FORNECEDORES_LISTA', '')

MODULO = 'meu_modulo_fiscal'
GRUPO_NOVO = MODULO + '.grupo_fornecedores_sigilosos'
GRUPO_ANTIGO = MODULO + '.grupo_ver_fornecedores'
REGRA_ANTIGA_PADRAO = MODULO + '.rule_contatos_bloqueio_padrao'
REGRA_ANTIGA_EXCECAO = MODULO + '.rule_contatos_ver_fornecedores'
PERFIL_ANTIGO = MODULO + '.perfil_fornecedores'
PERFIL_NOVO = MODULO + '.perfil_fornecedores_sigilosos'

PARTNER = env['res.partner']
TEM_MARCA = 'x_fornecedor_restrito' in PARTNER._fields
TEM_EFETIVO = 'x_restrito_efetivo' in PARTNER._fields


def ler_ids():
    """Lê a lista aprovada (env ou arquivo). Só números; ignora comentários."""
    brutos = []
    if IDS_ENV:
        brutos.extend(IDS_ENV.split(','))
    if LISTA_PATH and os.path.exists(LISTA_PATH):
        with open(LISTA_PATH, encoding='utf-8') as arquivo:
            for linha in arquivo:
                linha = linha.split('#', 1)[0].strip()
                if linha:
                    brutos.append(linha)
    ids = []
    for bruto in brutos:
        bruto = str(bruto).strip()
        if not bruto:
            continue
        if not bruto.isdigit():
            raise SystemExit(f'ID inválido na lista aprovada: {bruto!r}')
        ids.append(int(bruto))
    return sorted(set(ids))


def contar_parceiros(domain):
    return PARTNER.sudo().search_count(domain)


def inventario():
    """Contagens agregadas — nunca nomes/documentos."""
    print('=' * 78)
    print('MODO:', 'APPLY (vai gravar)' if APPLY else 'DRY-RUN (não grava nada)')
    print('Marca nova no banco:', 'SIM' if TEM_MARCA else 'NÃO (módulo não atualizado)')
    print('=' * 78)

    print('\nCONTAGENS DA BASE')
    print('  fornecedores (supplier_rank > 0)........:', contar_parceiros(
        [('supplier_rank', '>', 0)]))
    print('  parceiros com linha de supplierinfo.....:', len(
        env['product.supplierinfo'].sudo().search([]).mapped('partner_id')))
    print('  parceiros em pedido de compra...........:', len(
        env['purchase.order'].sudo().search(
            [('partner_id', '!=', False)]
        ).mapped('partner_id')))
    print('  empresas próprias......................:', len(
        env['res.company'].sudo().search([]).mapped('partner_id')))
    print('  clientes PJ (empresa com customer_rank):', contar_parceiros(
        [('is_company', '=', True), ('customer_rank', '>', 0)]))
    if TEM_MARCA:
        print('  já marcados como restritos..............:', contar_parceiros(
            [('x_fornecedor_restrito', '=', True)]))

    grupo_antigo = env.ref(GRUPO_ANTIGO, raise_if_not_found=False)
    if grupo_antigo:
        membros = env['res.users'].sudo().search_count(
            [('groups_id', 'in', grupo_antigo.ids)]
        )
        print('  membros do grupo antigo (pré-upgrade)..:', membros)
    else:
        print('  grupo antigo............................: ausente (já removido)')

    return ler_ids()


def validar_lista(ids):
    if not ids:
        print('\nLISTA APROVADA VAZIA: informe SIGILO_FORNECEDORES_IDS ou '
              'SIGILO_FORNECEDORES_LISTA.')
        return []
    existentes = PARTNER.sudo().browse(ids).exists()
    faltando = sorted(set(ids) - set(existentes.ids))
    print('\nLISTA APROVADA')
    print('  ids informados..........................:', len(ids))
    print('  ids existentes..........................:', len(existentes))
    if faltando:
        print('  ids inexistentes (verificar planilha)...:', faltando)
    if TEM_MARCA:
        ja = existentes.filtered(lambda p: p.x_fornecedor_restrito)
        print('  já restritos............................:', len(ja))
        print('  a marcar agora..........................:', len(existentes - ja))
    return existentes


def aplicar(existentes):
    if not APPLY:
        print('\nDRY-RUN: nada gravado. Para aplicar, use '
              'SIGILO_FORNECEDORES_APPLY=1.')
        return
    if not TEM_MARCA:
        raise SystemExit(
            'A coluna x_fornecedor_restrito não existe. Rode '
            '`-u meu_modulo_fiscal` antes do apply.'
        )
    a_marcar = existentes.sudo().filtered(
        lambda p: not p.x_fornecedor_restrito
    )
    if a_marcar:
        a_marcar.write({'x_fornecedor_restrito': True})
        env.cr.commit()
    print('\nAPPLY: %d contato(s) marcado(s), %d já estavam restritos.' % (
        len(a_marcar), len(existentes) - len(a_marcar)))


def verificar():
    print('\n' + '=' * 78)
    print('VERIFICAÇÃO PÓS-APPLY')
    print('=' * 78)
    problemas = []

    for xmlid, rotulo in (
        (GRUPO_ANTIGO, 'grupo antigo'),
        (REGRA_ANTIGA_PADRAO, 'regra antiga (padrão)'),
        (REGRA_ANTIGA_EXCECAO, 'regra antiga (exceção)'),
    ):
        if env.ref(xmlid, raise_if_not_found=False):
            problemas.append(f'{rotulo} ainda existe: {xmlid}')
        else:
            print(f'  {rotulo}: ausente (ok)')

    perfil_antigo = env.ref(PERFIL_ANTIGO, raise_if_not_found=False)
    if perfil_antigo:
        if perfil_antigo.active:
            problemas.append('perfil antigo "Fornecedores" ainda está ativo')
        else:
            print('  perfil antigo: arquivado (ok)')
    else:
        print('  perfil antigo: ausente (ok)')

    if not env.ref(GRUPO_NOVO, raise_if_not_found=False):
        problemas.append('grupo novo ausente — módulo não atualizado?')
    if not env.ref(PERFIL_NOVO, raise_if_not_found=False):
        problemas.append('perfil novo ausente — ticket 03 não aplicado?')

    if TEM_MARCA:
        print('  contatos restritos no banco............:', contar_parceiros(
            [('x_fornecedor_restrito', '=', True)]))

    if problemas:
        print('\nPROBLEMAS:')
        for problema in problemas:
            print('  -', problema)
        raise SystemExit(1)
    print('\nVerificação OK (sem dados identificáveis na saída).')


ids = inventario()
existentes = validar_lista(ids)
if APPLY and not existentes:
    raise SystemExit(
        'Nada a aplicar: a lista aprovada está vazia ou nenhum id existe.'
    )
aplicar(existentes)
if APPLY:
    verificar()

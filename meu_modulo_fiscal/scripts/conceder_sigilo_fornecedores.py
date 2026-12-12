# -*- coding: utf-8 -*-
"""Concessão do selo "Fornecedores sigilosos" EXCLUSIVAMENTE por bash.

PIVOT 12/12: a gestão de acessos saiu do módulo. Este script é o único
caminho para conceder/revogar o grupo de negócio do sigilo de fornecedores.

Uso (Odoo shell, DRY-RUN — nada é escrito):
    odoo-bin shell -c odoo.conf -d <base> --no-http \
        < meu_modulo_fiscal/scripts/conceder_sigilo_fornecedores.py

Variáveis de ambiente:
    SIGILO_LOGIN   login(s) alvo, separados por vírgula. OBRIGATÓRIO.
    SIGILO_APPLY   =1 grava. Ausente/0 = dry-run.
    SIGILO_REVOGAR =1 revoga em vez de conceder.

Regras:
- DRY-RUN é o padrão. Nada é escrito sem SIGILO_APPLY=1.
- Idempotente: já membro (conceder) ou já fora (revogar) não escreve.
- A saída só tem CONTAGENS/ESTADOS e a prova de membros do MESMO run; o
  login alvo é ecoado porque foi o operador quem o informou.
- Não altera implied_ids nem qualquer outro grupo do usuário.
"""
import os

GROUP_XMLID = 'meu_modulo_fiscal.grupo_fornecedores_sigilosos'

APPLY = os.environ.get('SIGILO_APPLY') == '1'
REVOGAR = os.environ.get('SIGILO_REVOGAR') == '1'
LOGINS = [
    login.strip()
    for login in os.environ.get('SIGILO_LOGIN', '').split(',')
    if login.strip()
]

grupo = env.ref(GROUP_XMLID, raise_if_not_found=False)  # noqa: F821
if not grupo:
    raise SystemExit(
        'Grupo ausente: security/sigilo_partner.xml não foi carregado. '
        'Rode `-u meu_modulo_fiscal` antes.'
    )
if not LOGINS:
    raise SystemExit(
        'Informe SIGILO_LOGIN=<login>[,<login>...]. Nada foi feito.'
    )

Usuarios = env['res.users'].sudo()  # noqa: F821
usuarios = Usuarios.search([('login', 'in', LOGINS)])
encontrados = set(usuarios.mapped('login'))
desconhecidos = sorted(set(LOGINS) - encontrados)

acao = 'REVOGAR' if REVOGAR else 'CONCEDER'
print('=' * 78)
print('GRUPO:', grupo.name)
print('AÇÃO :', acao)
print('MODO :', 'APPLY (vai gravar)' if APPLY else 'DRY-RUN (não grava nada)')
print('=' * 78)
print('  implied_ids do grupo..................:',
      len(grupo.sudo().implied_ids), '(esperado: 0)')
print('  membros antes..........................:', len(grupo.sudo().users))
print('  logins informados......................:', len(LOGINS))
print('  logins encontrados.....................:', len(encontrados))

if desconhecidos:
    raise SystemExit(
        'Login(s) inexistente(s): %s. Nada foi feito.'
        % ', '.join(desconhecidos)
    )

membros = grupo.sudo().users
alvos = usuarios
if REVOGAR:
    alterar = alvos & membros
    ja_ok = alvos - membros
else:
    alterar = alvos - membros
    ja_ok = alvos & membros

print('  sem mudança (idempotente)..............:', len(ja_ok))
print('  a alterar..............................:', len(alterar))

if APPLY and alterar:
    # (4, id) adiciona; (3, id) remove. Nenhum outro grupo é tocado.
    comando = (3, grupo.id) if REVOGAR else (4, grupo.id)
    alterar.write({'groups_id': [comando]})
    env.cr.commit()  # noqa: F821

# ── Prova de membros NO MESMO RUN (relida do banco) ───────────────────────
print('\nPROVA (estado relido)')
membros = grupo.sudo().users
for login in LOGINS:
    user = Usuarios.search([('login', '=', login)], limit=1)
    if not user:
        print('  %s -> usuário inexistente' % login)
        continue
    print('  %s -> membro: %s | interno: %s' % (
        login,
        'SIM' if user in membros else 'NÃO',
        'NÃO' if user.share else 'SIM',
    ))
print('  membros totais.........................:', len(membros))

if not APPLY:
    print('\nDRY-RUN: nada gravado. Para aplicar, use SIGILO_APPLY=1.')
elif alterar:
    print('\nAPPLY: %d usuário(s) %s.' % (
        len(alterar), 'revogado(s)' if REVOGAR else 'concedido(s)'))
else:
    print('\nAPPLY: nada a fazer (idempotente).')

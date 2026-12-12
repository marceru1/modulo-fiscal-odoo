# -*- coding: utf-8 -*-
"""Restaura e PROVA o groups_id nativo dos 10 menus-raiz do pivot 12/12.

Uso (Odoo shell, DRY-RUN — nada é escrito):
    odoo-bin shell -c odoo.conf -d <base> --no-http \
        < meu_modulo_fiscal/scripts/restaurar_menus_nativos.py

Uso (aplicando):
    MENUS_NATIVOS_APPLY=1 odoo-bin shell ... < ...

Regras:
- DRY-RUN é o padrão. O `-u` já aplica a restauração via
  data/restaurar_menus_nativos.xml; este script serve para conferir e para
  recuperar um banco sem rodar o upgrade.
- Idempotente: menu já nativo não é reescrito.
- Só imprime xmlids/estados; nenhum dado de parceiro ou usuário.
"""
import os

APPLY = os.environ.get('MENUS_NATIVOS_APPLY') == '1'

modelo = env['menus.nativos']  # noqa: F821
linhas = modelo.restaurar(dry_run=not APPLY)

print('=' * 78)
print('MODO:', 'APPLY (vai gravar)' if APPLY else 'DRY-RUN (não grava nada)')
print('=' * 78)
for linha in linhas:
    if linha['ausente']:
        print('  %-58s ausente (módulo não instalado)' % linha['menu'])
        continue
    destino = ' -> '.join(linha['depois']) or '(sem grupos)'
    origem = ' + '.join(linha['antes']) or '(sem grupos)'
    marca = 'ALTERAR' if linha['alterado'] else 'ok'
    print('  %-58s %s | %s | %s' % (linha['menu'], marca, origem, destino))

if APPLY:
    env.cr.commit()  # noqa: F821

pendentes = [l for l in modelo.restaurar(dry_run=True) if l['alterado']]
print('\nPROVA: menus fora do estado nativo =', len(pendentes))
if pendentes:
    for linha in pendentes:
        print('  PENDENTE:', linha['menu'])
    raise SystemExit(1)

if not APPLY:
    print('DRY-RUN: nada gravado. Para aplicar, use MENUS_NATIVOS_APPLY=1.')
print('OK: todos os menus existentes estão no estado nativo.')

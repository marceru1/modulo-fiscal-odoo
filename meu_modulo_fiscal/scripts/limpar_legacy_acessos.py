# -*- coding: utf-8 -*-
"""Limpeza dos dados legados da gestão de acessos ANTES do `-u`.

PIVOT 12/12: os modelos `acessos.*` saíram do módulo. As tabelas e os
registros ficam no banco até alguém apagá-los. Rodar este script ANTES de
`-u meu_modulo_fiscal` evita:

- FK RESTRICT: `ir.model.access.group_id` aponta para o grupo
  `group_consulta_vendas` com `ondelete='restrict'`;
- linhas noupdate órfãs: `_process_end` não apaga noupdate e, quando o
  modelo não está mais registrado, ele dá `continue` — o seed/catálogo
  sobreviveria;
- `ir.model` stale: o metadata dos modelos acessos.* continuaria listado
  apontando para tabelas apagadas.

Uso (DRY-RUN — nada é escrito):
    odoo-bin shell -c odoo.conf -d <base> --no-http \
        < meu_modulo_fiscal/scripts/limpar_legacy_acessos.py

Uso (aplicando):
    LIMPAR_ACESSOS_APPLY=1 odoo-bin shell ... < ...

Somente SQL: o script NÃO depende dos modelos acessos.* (que já não
existem no código). A saída só tem contagens.
"""
import os

APPLY = os.environ.get('LIMPAR_ACESSOS_APPLY') == '1'
CR = env.cr  # noqa: F821

GRUPO_MODULO = 'meu_modulo_fiscal'
GRUPO_NOME = 'group_consulta_vendas'
PARAM_LIKE = 'meu_modulo_fiscal.acessos%'


def tabelas_existentes():
    CR.execute("""
        SELECT table_name FROM information_schema.tables
        WHERE table_schema = 'public'
    """)
    return {linha[0] for linha in CR.fetchall()}


EXISTENTES = tabelas_existentes()


def contar(sql, params=None):
    CR.execute(sql, params)
    return CR.fetchone()[0]


def apagar(tabela, where='TRUE', params=None):
    """Conta e (no APPLY) apaga. Retorna quantas linhas existiam."""
    if tabela not in EXISTENTES:
        print('  %-40s tabela ausente (ignorada)' % tabela)
        return 0
    antes = contar('SELECT count(*) FROM %s WHERE %s' % (tabela, where), params)
    print('  %-40s %6d linha(s)%s' % (
        tabela, antes, '' if APPLY else '  [dry-run]'))
    if APPLY and antes:
        CR.execute('DELETE FROM %s WHERE %s' % (tabela, where), params)
    return antes


print('=' * 78)
print('MODO:', 'APPLY (vai gravar)' if APPLY else 'DRY-RUN (não grava nada)')
print('=' * 78)

# ── 0) PRÉ-CONDIÇÃO (antes de qualquer escrita): nenhuma regra pode apontar
#       para o grupo. Remover esse vínculo em silêncio tornaria a regra
#       GLOBAL (= AND com tudo), que é exatamente o pitfall do sigilo. ─────
CR.execute("""
    SELECT res_id FROM ir_model_data
    WHERE module = %s AND name = %s
""", (GRUPO_MODULO, GRUPO_NOME))
linha = CR.fetchone()
gid = linha[0] if linha else None
if gid and 'rule_group_rel' in EXISTENTES:
    regras = contar(
        'SELECT count(*) FROM rule_group_rel WHERE group_id = %s', (gid,)
    )
    if regras:
        raise SystemExit(
            'ABORTADO: %d regra(s) apontam para o grupo %s. O vínculo não '
            'pode ser removido em silêncio (a regra viraria GLOBAL). Nada '
            'foi apagado; trate manualmente antes do -u.'
            % (regras, GRUPO_NOME)
        )

# ── 1) Tabelas dos modelos acessos.* (rel primeiro: FK para as bases) ──────
tabelas = sorted(
    (t for t in EXISTENTES if t.startswith('acessos_')),
    key=lambda t: (not t.endswith('_rel'), t),
)
print('\n1) TABELAS acessos_* (%d)' % len(tabelas))
total_tabelas = sum(apagar(t) for t in tabelas)
print('  total de linhas.......................:', total_tabelas)

# ── 2) Xmlids dos modelos acessos.* (noupdate incluso) ────────────────────
print('\n2) XMLIDS de modelos acessos.*')
apagar('ir_model_data', "model LIKE 'acessos.%'")

# ── 3) Metadata ir.model (campos/ACLs/regras caem por cascade) ────────────
print('\n3) METADATA ir.model')
apagar('ir.model', "model LIKE 'acessos.%'")

# ── 4) Grupo group_consulta_vendas: liberar o RESTRICT antes do -u ────────
print('\n4) GRUPO %s' % GRUPO_NOME)
if not gid:
    print('  grupo ausente (já removido) — nada a fazer')
else:
    apagar('ir_model_access', 'group_id = %s', (gid,))
    apagar('res_groups_users_rel', 'gid = %s', (gid,))
    # implied nos DOIS sentidos (gid/hid).
    if 'res_groups_implied_rel' in EXISTENTES:
        alvos = contar(
            'SELECT count(*) FROM res_groups_implied_rel '
            'WHERE gid = %s OR hid = %s', (gid, gid)
        )
        print('  %-40s %6d linha(s)%s' % (
            'res_groups_implied_rel (gid/hid)', alvos,
            '' if APPLY else '  [dry-run]'))
        if APPLY and alvos:
            CR.execute(
                'DELETE FROM res_groups_implied_rel '
                'WHERE gid = %s OR hid = %s', (gid, gid)
            )
    # O registro do grupo fica para o _process_end apagar (o xmlid sai do
    # módulo). Sem ACL/membro/regra apontando, o unlink é seguro.

# ── 5) Parâmetro da conta técnica (feature removida) ──────────────────────
print('\n5) PARÂMETROS ir.config_parameter')
apagar('ir_config_parameter', "key LIKE %s", (PARAM_LIKE,))

if APPLY:
    CR.commit()  # noqa: F821
    print('\nAPPLY: alterações gravadas (commit). Rode `-u meu_modulo_fiscal`.')
else:
    print('\nDRY-RUN: nada gravado. Para aplicar, use LIMPAR_ACESSOS_APPLY=1.')

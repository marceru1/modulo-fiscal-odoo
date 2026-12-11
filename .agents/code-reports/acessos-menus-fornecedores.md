# Code Report — Acessos: contatos restritos (sem empresas) + menus nativos

**Feature:** `feat/acessos-menus-fornecedores`
**Data:** 2026-12-10

## Resumo (modelo final)

- **DEFAULT:** todo usuário interno (`base.group_user`) só enxerga contatos do
  tipo **Indivíduo**. Bloqueio por record rule **NON-GLOBAL** com
  `groups=[base.group_user]` e domínio `[('is_company', '=', False)]`.
- **EXCEÇÃO:** perfil **"Fornecedores"** (grupo
  `meu_modulo_fiscal.grupo_ver_fornecedores`) libera ver/manter contatos de
  **Empresa** (inclui fornecedores). Regra **NON-GLOBAL** com
  `groups=[grupo_ver_fornecedores]` e domínio `[('id', '!=', False)]`.
- **Menus-raiz nativos:** os 10 exigem **somente** `base.group_system`
  (replace); `contacts.menu_contacts` fica aberto. NF-e é backoffice-only.

A semântica que sustenta o desenho está em
`odoo/addons/base/models/ir_rule.py:_compute_domain`: regras de grupo são
**OR entre si** e o resultado é **AND** com as globais
(`AND(globais + [OR(regras_de_grupo)])`). Por isso o bloqueio **nunca** pode
ser global — global é AND e mataria a exceção.

## Arquivos

| Arquivo | Mudança |
|---|---|
| `meu_modulo_fiscal/security/acessos_grupos.xml` | **delete** de `rule_contatos_restritos` e `grupo_contatos_restritos` (rule ANTES do grupo); novo `grupo_ver_fornecedores`; `rule_contatos_bloqueio_padrao` (grupo_user) e `rule_contatos_ver_fornecedores` (exceção) |
| `meu_modulo_fiscal/data/acessos_perfis_seed.xml` | **delete** explícito de `perfil_contatos_sem_empresas` (arquivo é noupdate); novo seed `perfil_fornecedores` ("Fornecedores") com apenas o grupo de exceção |
| `meu_modulo_fiscal/tests/test_acessos_contatos_restritos.py` | reescrito: sem exceção não vê Empresa; com exceção vê ambas; admin padrão bloqueado; regras non-global; seed; menus mantidos |
| `meu_modulo_fiscal/tests/test_acessos_perfis.py` | `SEED` troca o perfil antigo por `perfil_fornecedores`; grupos do módulo = `{group_consulta_vendas, grupo_ver_fornecedores}` |

Arquivos da rodada anterior (menus/replace e NF-e backoffice-only) permanecem
como estão: `views/acessos_menus.xml`, `views/nfe_menus.xml`,
`tests/test_nfe_acesso.py`.

## Decisões e cuidados

- **Ordem dos deletes:** a regra antiga sai **antes** do grupo. Se o grupo
  fosse apagado com a regra viva, `rule_group_rel` ficaria vazio e a regra
  viraria **global** (AND) — mataria a exceção. O FK `rule_group_rel` é
  `ON DELETE RESTRICT`, o que também confirma a necessidade da ordem.
  `acessos_perfil_res_groups_rel`, `acessos_vinculo_res_groups_rel` e
  `res_groups_users_rel` são `ON DELETE CASCADE`: links caem com o grupo.
- **Delete de seed noupdate:** `<delete>` executa no upgrade mesmo dentro de
  `<data noupdate="1">` (`odoo/tools/convert.py:_tag_delete`); o loader só
  pula *update* de registros noupdate, não o comando de delete.
- **Distinção Empresa × Indivíduo:** `res.partner.is_company`; o core não tem
  ACL de fornecedor e fornecedores nascem Empresa.
- **Escopo:** as regras valem para read/write/create/unlink. Consequência
  pretendida: interno sem a exceção também **não cria/edita** contato Empresa
  (inclusive a criação de uma `res.company`, que gera partner `is_company`).
  Quem precisa disso recebe o perfil "Fornecedores".
- **Admin/CEO:** `base.group_system` implica `base.group_user`; o bloqueio
  padrão vale para ele também (teste `test_ceo_padrao_nao_ve_empresa`). Para
  enxergar fornecedores, aplique o perfil "Fornecedores".
- **Loading do upgrade:** roda como `SUPERUSER_ID` com `su=True`
  (`odoo/api.py:Environment.__new__`), então o bloqueio não interfere nos
  data files durante o `-u`.

## Testes rodados (foreground)

Comando (banco `consulta_vendas_check`, `-u` aplica XML e executa os deletes):

```
python3 odoo-bin -c odoo.conf -d consulta_vendas_check \
  --db-filter='^consulta_vendas_check$' --http-port 8071 -u meu_modulo_fiscal \
  --test-enable \
  --test-tags "/meu_modulo_fiscal:TestAcessoContatosRestritos,\
/meu_modulo_fiscal:TestAcessosPerfis,\
/meu_modulo_fiscal:TestAcessosQuadro,\
/meu_modulo_fiscal:TestNfeAcesso" \
  --stop-after-init
```

- **`0 failed, 0 error(s) of 52 tests`** (`odoo.tests.result`, 2026-12-10
  20:54:22). Inclui `TestAcessoContatosRestritos` (11), `TestAcessosPerfis`
  (10), `TestAcessosQuadro` (22), `TestNfeAcesso` (9).
- Node: **NODE-ALL-PASS (24 arquivos)**.

### Estado no banco (pós `-u`)

- `grupo_contatos_restritos`, `rule_contatos_restritos` e
  `perfil_contatos_sem_empresas` → **0** registros em `ir.model_data`;
- bloqueio: grupo "Internal User" (`base.group_user`) + `is_company=False`;
- exceção: grupo "Contatos: ver empresas (incl. fornecedores)" +
  `id != False`;
- perfil "Fornecedores" com **exatamente** o grupo de exceção; seed
  `noupdate=t`;
- os 10 menus-raiz → somente `base.group_system`; `contacts.menu_contacts`
  aberto; NF-e somente `group_system`.

## Verificação do PDV (zero patch)

A busca de cliente do POS roda no usuário do operador e as record rules
filtram empresas automaticamente; com o novo default, o operador sem a
exceção vê só Indivíduo. Sem `sudo()`/bypass no caminho:

- `addons/point_of_sale/models/pos_load_mixin.py:19-26` — loader genérico usa
  `self.search_read(domain, fields)` (ORM, sem sudo).
- `addons/point_of_sale/models/pos_session.py:176-181` — carrega
  `self.env[model]._load_pos_data(response)` (env do operador).
- `addons/point_of_sale/models/pos_config.py:864-882` — SQL cru só monta ids
  candidatos, sem `sudo()`; o `search_read` seguinte reaplica as regras.
- `partner_list.js:77-91` — busca client-side sobre os parceiros carregados.
- Cliente criado no POS nasce Indivíduo (`is_company` default `False`,
  `odoo/addons/base/models/res_partner.py:286`).

## Pendências (para o orquestrador)

1. **Deploy:** os deletes + grupo/regras/seed só entram com
   `-u meu_modulo_fiscal` no banco que a UI abre (`grupo20mais`). Não rodei
   `-u` no `grupo20mais` — isso é do orquestrador.
2. **Perfil "Fornecedores":** aplicar a quem precisa ver/criar empresas
   (inclui o próprio CEO, se ele precisar). Sem o perfil, até o admin fica
   restrito a Indivíduos — comportamento pedido ("ninguém vê por padrão").
3. **Sem push/PR** — commit local apenas, conforme regra do coder.

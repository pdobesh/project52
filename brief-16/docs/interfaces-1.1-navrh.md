# `ds-interfaces-v1.md`, verze 1.1: návrh změn

Stav: **schválil vlastník 2026-12-24 a je zapsaný** v `ds-interfaces-v1.md` celý, beze změny. Text níže
zůstává ve znění, které vlastník schvaloval; „návrh“ v něm tedy popisuje stav před schválením.
Patří k otázce 4 v [plánu Briefu 16](../PLAN.md#rozhodne-vlastník). Číslo bodu je číslo v
`review/rozhodnuti-vlastnika-2026-12-24.md`.

Po schválení se změny zapíšou najednou, s řádkem v `brief-16/contracts/CHANGELOG.md`. Položku, kterou
vlastník odmítne, jde vynechat; ostatní na ní nestojí, kromě 6, která zmiňuje `ci/heavy.sh` z 5.

## Přehled

| # | Změna | § | Komu chybí | Kde to stojí |
|---|---|---|---|---|
| 1 | Verze 1.1, jméno souboru zůstává | úvod | všem | návrh |
| 2 | Modul `evalqueue` a kontrakt živých volání | 1, 2, 8, 9 | 16, 17, 18, 20 | modul rozhodl vlastník (bod 11); jméno a 5 minut platnosti lease jsou návrh |
| 3 | Komu patří `iam:PassRole` | 3 | 16, 17, 19 | rozhodl vlastník 2026-12-24 |
| 4 | Pole `executor_contract_sha256` | 6 | 20 | bod 20; podle plánu Briefu 20 ho vlastník schválil |
| 5 | Těžké testy mimo povinný check | 1, 2 | 16, 19, 20 | rozsah rozhodl vlastník 2026-12-24 (bod 12); jméno `ci/heavy.sh` je návrh |
| 6 | Řádky `stream-v1` nejsou v Gitu | 4 | 19 | bod 23; říká to zadání Briefu 19, krok 2 |
| 7 | Tvar `drill_run_id` | 6 | 17, 19 | bod 25, návrh |
| 8 | Názvy Briefu 18 | 2, 3, 6, 8 | 17, 18 | bod 27; jména jsou ze zadání Briefu 18, způsob hashování politiky je návrh |
| 9 | Položky registru modelů | 3, 6 | 17, 18 | bod 28; návrh D5 z plánu Briefu 17 |
| 10 | `tools/mask.py` | 1, 10 | 16 | návrh; `oidc_env.sh` ho volá |
| 11 | Zkušební prostředky sondy | 3 | 16 až 20 | návrh |
| 12 | Balíčky funkcí | 2, 3 | 17 až 20 | návrh (X-10), plány s ním už počítají |
| 13 | Tabulka odchylek a vedlejší soubory | 2, 6 | 16, 17, 19 | návrh |
| 14 | Kam přijdou fixtures ze sondy | 8 | 17, 18, 20 | návrh |
| 15 | Drift proudy mají 60 dávek | 4 | 19 | bod 24, **nerozhodnuto**; je tu proto, že mění stejný řádek jako 6 |

## Přesné znění

Řádek s `-` je úsek, který v dnešním souboru stojí právě jednou, a `+` je jeho náhrada. Kde `-` chybí,
patří řádky s `+` hned za řádek, který obsahuje uvedený úsek.

### 1. Verze
Zadání se nemění a odkazují na `ds-interfaces-v1.md`. Jméno souboru proto zůstává a verzi nese nadpis.

```diff
-# Data-science interfaces, version 1
+# Data-science interfaces, version 1.1
```
```diff
-A change needs a new version, a line in
+A change needs a new version in the title (the file name stays), a line in
```

### 2. Modul `evalqueue` a kontrakt živých volání
Strop, tempo a zápis hlídá jeden kód místo čtyř. Dobu platnosti lease dnešní znění neuvádí.

```diff
-Python packages: `labsim` and `evalstats` (under `brief-16/`)
+Python packages: `labsim`, `evalstats` and `evalqueue` (under `brief-16/`)
```
```diff
-|JSON Schemas, `stats-golden-v1.json`, `CHANGELOG.md`|
+|JSON Schemas, `stats-golden-v1.json`, `live-call-contract-v1.md`, `README.md`, `CHANGELOG.md`|
```
```diff
-[--resume <run_id>]`|Section 9|
+[--resume <run_id>]`|Section 9. The script calls the model only through `evalqueue`|
```
```diff
 |16 to 17, 18, 19, 20|roles of Brief 16, buckets, tables, queue|
+|16 to 17, 18, 20|`evalqueue`|`brief-16/contracts/live-call-contract-v1.md`, its cases and a stand-in without AWS|import of the package at a pinned commit|
```
```diff
-with `holder` and `expires_at`, renewed every minute, released at the end.
+with `holder` and `expires_at`, valid for 5 minutes, renewed every minute, released at the end.
```
```diff
 - Rate: at most 8 calls per minute
+- Contract: `brief-16/contracts/live-call-contract-v1.md`. The workflow takes, renews and releases the lease. `run_live.sh` supplies the tasks, the prompt and the grading. Only the module `evalqueue` calls Bedrock: it checks the lease, counts the call in `rl-ds-budget` before it sends it, keeps the rate and writes all result lines of a finished attempt once.
```

### 3. Komu patří `iam:PassRole`
```diff
-(roles `rl-ds-fn-*`, to Lambda only) is in the bootstrap of Brief 16.
+(roles `rl-ds-fn-*`, to Lambda only) is one managed policy in the bootstrap of Brief 16, attached to `rl-ds-ci-apply` and `rl-ds-operator` only.
```

### 4. Dva hashe kontraktů v `sandbox-run/v1`
```diff
-`prompt_sha256`, `contract_sha256`, `code_sha256`
+`prompt_sha256`, `contract_sha256`, `executor_contract_sha256`, `code_sha256`
```
```diff
-`question_id` holds the `task_id` of the question;
+`question_id` holds the `task_id` of the question; `contract_sha256` is the hash of the analysis contract, `executor_contract_sha256` that of the executor contract;
```

### 5. Těžké testy mimo povinný check
Jeden název skriptu pro všechny, aby `ci.yml` nemusel znát jména jednotlivých briefů. Patří sem čtyři
útoky na zdroje (20), plná přestavba `stream-v1` (19, chce ji tak zadání) a plná mřížka (16).

```diff
-`README.md`, `ci/offline.sh`, `bootstrap/`, `infra/<stack>/`
+`README.md`, `ci/`, `tools/`, `plan/`, `contracts/`, `bootstrap/`, `infra/<stack>/`
```
```diff
 |Offline tests|
+|Heavy tests (optional)|`brief-NN/ci/heavy.sh`|Runs in the job `heavy` of `ci.yml`, which the required check does not wait for. Same limits as `ci/offline.sh`. What it measured is committed with the hash of the commit it ran on, also after a failure|
```

### 6. Řádky `stream-v1` nejsou v Gitu
```diff
-a batch is 200 tasks; the injection manifest is a label file|
+a batch is 200 tasks; the injection manifest is a label file. The rows (about 2.2 million) never enter Git: Git holds `manifest.json`, `dgp.yaml`, the injection manifest and `SHA256SUMS`; `ci/offline.sh` rebuilds `reference` and one stream per split and type, `ci/heavy.sh` rebuilds all|
```

### 7. Tvar `drill_run_id`
Stejný tvar pro nácviky releasů (17) a drift drilly (19). Nesmí prozradit, co se nacvičuje.

```diff
-`run_id` is `b<NN>-<YYYYMMDDTHHMMSSZ>-<8 hex>`.
+`run_id` is `b<NN>-<YYYYMMDDTHHMMSSZ>-<8 hex>`. `drill_run_id` is `dr-<YYYYMMDDTHHMMSSZ>-<8 hex>` and names no drill type, stream or fault.
```

### 8. Názvy Briefu 18
Režim `/rl/ds/cascade/mode` není `true` nebo vypnuto, jak přepínače popisuje `CLAUDE.md`, ale chová se
stejně bezpečně: cokoli jiného než `certified` znamená předat vše člověku.

```diff
-`/rl/ds/cascade/mode` (`18-decide`);
+`/rl/ds/cascade/mode` (`18-decide`; `certified` or `escalate_all`, any other value or an unreadable one means `escalate_all`);
```
```diff
 |Results|`brief-NN/results/*.ndjson`|
+|Summary files|`brief-18/results/certificate-v1.json`, `brief-18/results/holdout-score-v1.json`|Counts and bounds, never a line per task; not result lines|
```
```diff
-A later change is a new version and a row in the deviations table.
+A later change is a new version and a row in the deviations table. `policy_sha256` is the SHA-256 of `brief-18/policy/policy-v1.json` in the same canonical form.
```
```diff
-|none|`brief-18/results/`, cited by Brief 17|
+|none|`brief-18/results/holdout-score-v1.json`, cited by Brief 17|
```

### 9. Položky registru modelů
Atributy jsou z návrhu D5. Plán Briefu 17 některé jen opisuje („klíč manifestu, commit, čas“), takže
jména `manifest_key`, `git_commit`, `created_at`, `run_id`, `updated_at` a název schématu jsou můj návrh.

Kdo kterou položku píše, neuhlídá IAM: podmínit přístup k položkám umí jen hodnotou partition key
(`dynamodb:LeadingKeys`), a tou je tady `model_id`, stejný pro `version#` i `alias#`. Drží to kód a
podmíněný zápis. Na účtu jsem to nezkoušel.

```diff
-|write `snapshots/`, `models/`|
+|write `snapshots/`, `models/` and registry items `version#`|
```
```diff
-|publish versions, move alias `live`|
+|publish versions, move alias `live`, write registry item `alias#live`|
```
```diff
-`brief-17/contracts/data-snapshot-v1.schema.json`,
+`brief-17/contracts/data-snapshot-v1.schema.json`, `brief-17/contracts/registry-item-v1.schema.json`,
```
```diff
 - `data-snapshot/v1`: `snapshot_id`
+- `registry-item/v1`, table `rl-ds-registry`. Item `version#<artefact_sha256>`, written once by `rl-ds-ci-train` and never changed: `model_id`, `artefact_sha256`, `canonical_sha256`, `snapshot_id`, `manifest_key`, `git_commit`, `status` (`candidate`), `created_at`; later states are in `release-log/`. Item `alias#live`, written by `rl-ds-ci-release` and `rl-ds-fn-model-rollback`, every write conditional on `revision`: `model_id`, `artefact_sha256`, `version`, `previous_artefact_sha256`, `previous_version`, `state` (`canary`, `live` or `rolled_back`), `run_id`, `updated_at`, `revision`, `alarm_at`, `rolled_back_at`.
```

### 10. `tools/mask.py`
Bez něj převzatý `oidc_env.sh` skončí chybou.

```diff
-`tools/` (`oidc_env.sh`, `apply.py`, taken over from `project51`)
+`tools/` (`oidc_env.sh`, `mask.py`, `apply.py`, taken over from `project51`)
```
```diff
-`tools/oidc_env.sh`, `tools/apply.py` and the golden-file policy tests
+`tools/oidc_env.sh`, `tools/mask.py`, `tools/apply.py` and the golden-file policy tests
```

### 11. Zkušební prostředky sondy
Práva musí mít přesná jména, proto musí být předem daná. Vejde se sem i zkušební bucket Briefu 18 a
ruční test 2 Briefu 20 (`rl-ds-probe-sandbox`).

```diff
 ||`packages/<stack>/`|
+||`probe/`|`rl-ds-operator`|
```
```diff
 |Schedules and rules|
+|Probe resources|`rl-ds-probe-<name>` for everything a test creates (function, alarm, rule); bucket `rl-ds-probe-<name>-<account>-eu-north-1`; item `probe` in `rl-ds-locks`. Deleted right after the test, with the log group|
```

### 12. Balíčky funkcí
```diff
 |Terraform stack|
+|Function packages|`brief-NN/tools/build_package.sh <out_dir>`|One or more zips: Python 3.12, `cp312` manylinux x86_64 wheels, dependencies with hashes, at most 250 MB unpacked. `terraform.yml` builds and uploads them|
```
```diff
-||`packages/<stack>/`|
+||`packages/<stack>/<sha256>.zip`|
```

### 13. Tabulka odchylek a vedlejší soubory
Tabulka uvnitř hashovaného plánu by při každém zápisu změnila `plan_sha256`. Zpoždění, kanály a časy
nácviků nemají v `eval-result-v1` pole a web číst podsložku nebude.

```diff
-a row in the deviations table.
+a row in the deviations table, `brief-NN/plan/deviations.md`, outside the hashed file.
```
```diff
 |Results|`brief-NN/results/*.ndjson`|
+|Side files|`brief-NN/results/detail/`|What `eval-result-v1` has no field for, such as delays and times; the site does not read them|
```

### 14. Kam přijdou fixtures ze sondy
```diff
 |16 to 17, 18, 19, 20|`stats-golden-v1`|
+|16 to 17, 18, 20|fixtures of the suite `b16-probe`|own fixture|`brief-16/handover/b16-probe/`|
```

### 15. Délka drift proudů
Zadání Briefu 19 ji neuvádí. Se 60 dávkami vyjde 2 180 000 řádků, tedy jeho „about 2.2 million“.

```diff
-`drift`, 20 streams per drift type;
+`drift`, 20 streams of 60 batches per drift type;
```

## Řádek do `CHANGELOG.md`

```text
1.1 - names and fields only, no existing field changed: `evalqueue` and the live-call contract, holder of the pass-role policy, `executor_contract_sha256`, `ci/heavy.sh`, `stream-v1` rows outside Git, `drill_run_id`, names of Brief 18, registry items, `tools/mask.py`, probe resources, function packages, deviations and side files, probe fixtures, length of drift streams.
```

## Co z toho plyne pro ostatní

- **Brief 19:** `rl-ds-monitor-probe` se přejmenuje na `rl-ds-probe-monitor`; plná přestavba `stream-v1`
  přijde do `ci/heavy.sh`.
- **Brief 20:** `ci/resource-drills.sh` se přejmenuje na `ci/heavy.sh`.
- **Brief 17:** časy nácviků do `results/detail/`; důvod v D5, že release role má právo jen na položky
  aliasu, neplatí jako ochrana v IAM (viz 9).
- **`CLAUDE.md`** (jen vlastník): mezi balíčky Briefu 16 chybí `evalqueue` a věta o přepínačích nezná
  režim s jinou hodnotou než `true`.

## Co v návrhu není

- **Brief 18:** název a rozměry metriky pro alarm `rl-ds-decide-audit` a schéma záznamu rozhodnutí.
  Jeho plán je uvádí jako chybějící, ale nic nenavrhuje. Dokud zůstanou uvnitř Briefu 18, interfaces je
  nepotřebují.
- **Mapování po suite** a význam `source` a `violation`: přijdou do `brief-16/contracts/README.md`.
- **Scénář Briefu 10** v `evalruns`: otázka 9 v plánu Briefu 16.

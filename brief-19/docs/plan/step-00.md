### Krok 0: Sonda a oprávnění
**Vstupy a závislosti.** Interfaces 1.2 (§2, §3, §6), `docs/lab-settings.md`, `brief-16/PLAN.md` (krok 0, 1, oddíl Sonda). Psaní na nikoho nečeká. Vlna 1 čeká na `probe_ds.py`; vlna 2 na aplikovaný bootstrap (v něm `rl-ds-fn-probe` od Briefu 17 a část operátora Briefu 19) a na `16-base`.
**Soubory** (vše pod `brief-19/`)

| Cesta | Obsah |
|---|---|
| `ci/offline.sh` | první soubor briefu, viz 0.1; s ním `tests/test_environment.py`, jen standardní knihovna |
| `requirements.in`, `requirements.txt` | pro testy: `numpy`, `scipy`, `pytest`, `PyYAML`, `jsonschema`; zámek s hashi |
| `requirements-lambda.in`, `requirements-lambda.txt` (**návrh**) | jen `numpy` 2.5.5 a `scipy` 1.18.1, kola cp312 manylinux x86_64 s hashi; tentýž zámek použije krok 11 |
| `bootstrap/roles.yaml`, `bootstrap/policies/` | 2 role a 5 šablon: `rl-ds-fn-monitor.json.tftpl`, `rl-ds-ci-drill.json.tftpl`, `rl-ds-ci-apply.brief-19.json.tftpl`, `rl-ds-ci-plan.brief-19.json.tftpl`, `rl-ds-operator.brief-19.json.tftpl`; `README.md` (**návrh**) s důvodem každého výroku |
| `tools/build_probe_package.sh <out_dir>`, `tools/probe_handler.py` (**návrh**) | zip jen pro sondu; mimo `build_package.sh`, jinak by ho `terraform.yml` nahrál do `packages/` |
| `probe.yaml`, `tests/test_policies.py`, `tests/test_probe.py` | položky P1 až P6; viz Testy |

**Postup**
- 0.1 `ci/offline.sh` a `tests/test_environment.py`: první commit, sám. **0.2** `requirements*.in` a zámky; `offline.sh` přejde na `pytest`.
- 0.3 Ověřit akce, typy zdrojů a podmínky z tabulek níže proti Service Authorization Reference a čtecí volání proti zdrojáku provideru 6.75.0. Tabulky jsou z paměti, dokumentaci jsem neotevřel. Rozdíl opravit v tabulce i testu. **0.4** `roles.yaml` a pět šablon, testy politik.
- 0.5 Skript a handler zkušebního zipu; dvojí stavba dá stejný SHA-256; zapsat zabalenou a rozbalenou velikost.
- 0.6 `probe.yaml` a testy. **0.7** Brána, commit, zpráva Briefu 16 (pořadí předání níže).
- 0.8 Vlastník: vlna 1; bootstrap a `16-base`; vlna 2. Maskované výsledky ukládá `probe_ds.py`, ručně se neupravují. **0.9** Po kroku 11 porovnat části apply a plan se skutečným stackem: chybějící právo mock provider neukáže.

**Podrobnosti: minimální `ci/offline.sh`.** Bash, zastaví na první chybě, spouští se z `brief-19/` jako `bash ci/offline.sh` (spustitelný bit se z Windows nemusí přenést). Pořadí: (1) Python je 3.12; (2) v prostředí není žádná proměnná `AWS_*`, při nálezu vypíše jen její jméno a skončí chybou; (3) `boto3` ani `botocore` nejdou najít; (4) spustí testy složky `tests/`, v prvním commitu přes `unittest`, od 0.2 přes `pytest`; nula nalezených testů je chyba. Nic neinstaluje, instalaci dělá job z `requirements.txt`. Pozdější kroky jen přidávají.

**Podrobnosti: položky `probe.yaml`.** Každá má: ID, službu, operaci, parametry, vlnu, zapisuje ano/ne, stojí peníze ano/ne, význam „go“, co rozhoduje, úklid. Názvy polí určí Brief 16. Parametry nesmí nést číslo účtu ani ARN; role se uvádí jménem.

| ID, vlna | Operace a parametry | Go | No-go | Úklid |
|---|---|---|---|---|
| P1, vlna 1, čte | `lambda` `GetAccountSettings`, bez parametrů. Shodné s Day-0, běží jednou | odpověď; souběh aspoň 1, `CodeSizeUnzipped` aspoň 262 144 000, `CodeSizeZipped` aspoň 52 428 800 | nižší limit balíčku: přepočítat ořez před krokem 11. Chyba přístupu ze SCP: krok 11 stojí, rozhodne vlastník; kroky 13 a 14 běží | žádný |
| P2, vlna 2, zapisuje | `events` `PutRule`: `rl-ds-probe-monitor`, `rate(15 minutes)`, stav `DISABLED`, povinné tagy, bez cíle; potom `DescribeRule` | `DescribeRule` vrátí týž rozvrh a stav | rozvrh v kroku 11 nejde; vlastník rozhodne o náhradě (Scheduler by chtěl změnu interfaces) | `DeleteRule` |
| P3, vlna 2, zapisuje | `cloudwatch` `PutMetricData`: `RL/DS`, metrika `rl-ds-probe-monitor` (**návrh**), hodnota 1, bez rozměrů, jeden bod | volání projde bez chyby | odmítnutí: opravit podmínku jmenného prostoru dřív než krok 11 | nejde; zapsat jako zbytek, vyprší sama |
| P4, vlna 2, zapisuje | `cloudwatch` `PutMetricAlarm`: `rl-ds-probe-monitor` nad metrikou P3, `Sum`, perioda 900 s, 1 období, práh 1, `GreaterThanOrEqualToThreshold`, chybějící data `notBreaching`, bez akcí, tagy; potom `DescribeAlarms` přesným jménem | alarm se vrátí s týmž nastavením | limit alarmů: spočítat je a říct vlastníkovi; odmítnutí `DescribeAlarms`: viz oprávnění | `DeleteAlarms` |
| P5, vlna 2, zapisuje, stojí pod 0,01 USD (odhad) | `lambda` `CreateFunction`: `rl-ds-probe-lambda`, role `rl-ds-fn-probe`, Python 3.12, x86_64, 1 024 MB, timeout 300 s, tagy, nikdy rezervovaný souběh; počkat na `Active`; `Invoke` dvakrát synchronně | viz měření pod tabulkou | viz pod tabulkou | `DeleteFunction`, `DeleteLogGroup`, všechny verze zipu v `probe/19-monitor/` |
| P6, mimo vlny | test 7 pro `drift-drills.yml`: první běh vypíše claims přes `tools/oidc_env.sh` | `sub` a `job_workflow_ref` se rovnají trust policy | roli nepřebírat, opravit trust přes Brief 16 | žádný |

- **Zip pro P5:** do 52 428 800 bajtů přímým nahráním; nad to `probe/19-monitor/<sha256>.zip` v bucketu `rl-ds-registry` (zapisuje `rl-ds-operator`) a funkce ze S3. Rozbaleně nejvýš 262 144 000 bajtů. Stack má pro širší sadu s `pandas` a `statsmodels` 57 MB po ořezu, takže dvojice bude menší; přesné číslo dá 0.5. Ořez: složky `tests`, `__pycache__`, `*.pyi`, ladicí symboly.
- **Co handler udělá:** syntetická reference 20 000 × 10 z pevného seedu, 60 dávek po 200 řádcích, na každou 10 KS testů a 2 chí-kvadráty (`scipy`). AWS nevolá, z `b19_*` nic neimportuje. Vrátí verze Pythonu, `numpy`, `scipy`, dobu importu, dobu výpočtu, nejvyšší RSS procesu a počet testů 720. Měří se v odpovědi, nezávisle na právu číst log.
- **Go pro P5:** obě volání bez `FunctionError`, 720 testů, RSS nejvýš 768 MB, doba nejvýš 150 s (poloviny a tři čtvrtiny limitu jsou **návrh**). První volání je studené, druhé teplé.
- **No-go pro P5:** jen kvůli paměti nebo času jednou opakovat celý test s 2 048 MB; projde-li, krok 11 vezme 2 048 MB. Neprojde-li, krok 11 zpracuje v jednom spuštění méně dávek a uloží stav. Chyba importu: opravit balíček, zopakovat. Odmítnuté předání role: chyba bootstrapu, zpráva Briefu 16, nikdy ne jiná role.
- **Souběh s Briefem 17:** `rl-ds-probe-lambda` používá i jeho test 1. Testy běží po sobě. Před P5 `GetFunction`: existující funkce znamená zastavit, ne přepsat (**návrh**). Úklid běží i po chybě, „nenalezeno“ při něm není chyba; zbytek hlásí `probe_ds.py`.

**Podrobnosti: role v `roles.yaml`.** Cesta `/rl/ds/`, relace 3 600 s. `rl-ds-fn-monitor` důvěřuje jen `lambda.amazonaws.com`. Popis: čte vyjmenované klíče pod `drill/`, píše `monitor/`, metriky `RL/DS`. `rl-ds-ci-drill`: GitHub OIDC, soubor `drift-drills.yml` v `refs/heads/main`, subjekt s číselným prefixem z lab-settings a příponou `ref:refs/heads/main`, `aud` `sts.amazonaws.com`, jen `StringEquals`.

**Podrobnosti: oprávnění.** `RUNS` a `REG` jsou `${runs_bucket}` a `${registry_bucket}`. Každý výrok S3 má i podmínku `s3:ResourceAccount` = `${account_id}`, každý výrok se zdrojem `*` i `aws:RequestedRegion` = `${region}`. Každý výrok má vlastní `Sid`.

| Politika | Akce | Zdroj a podmínka | Proč, krok |
|---|---|---|---|
| `rl-ds-fn-monitor` | `s3:GetObject` | `RUNS/drill/*/batches/*`, `RUNS/drill/*/labels/*`, `RUNS/drill/*/index.json` | vstupy běhu; `result/` ne; 11 |
| | `s3:GetObject`, `s3:PutObject` | `RUNS/monitor/*` | stav, log poplachů, výsledek; bez mazání; 11 |
| | `s3:ListBucket` | `RUNS`, `s3:prefix` jako `drill/*`, `monitor/*` | najít běhy; 11 |
| | `ssm:GetParameter` | `parameter/rl/ds/monitor/enabled` | přepínač; 11 |
| | `cloudwatch:PutMetricData` | `*`, `cloudwatch:namespace` = `RL/DS` | akce nemá typ zdroje; 11 |
| | `logs:CreateLogStream`, `logs:PutLogEvents` | `log-group:/aws/lambda/rl-ds-monitor:*` | skupinu zakládá Terraform; 11 |
| `rl-ds-ci-drill` | `s3:PutObject` | `RUNS/drill/*` | dávky, labely, soupis, výsledek; 12 |
| | `s3:GetObject` | `RUNS/monitor/*` | výsledek monitoru; 12 |
| | `s3:ListBucket` | `RUNS`, `s3:prefix` jako `monitor/*` | čekání na výsledek; 12 |
| `rl-ds-operator`, část | `lambda:CreateFunction`, `GetFunction`, `GetFunctionConfiguration`, `InvokeFunction`, `DeleteFunction`, `TagResource` | `function:rl-ds-probe-lambda` | P5 |
| | `logs:DescribeLogStreams`, `GetLogEvents`, `FilterLogEvents`, `DeleteLogGroup` | log group `/aws/lambda/rl-ds-probe-lambda`, i s `:*` | P5 a úklid |
| | `events:PutRule`, `DescribeRule`, `DeleteRule`, `TagResource` | `rule/rl-ds-probe-monitor` | P2 |
| | `cloudwatch:PutMetricAlarm`, `DescribeAlarms`, `DeleteAlarms`, `TagResource` | `alarm:rl-ds-probe-monitor` | P4 |
| | `cloudwatch:PutMetricData` | `*`, `cloudwatch:namespace` = `RL/DS` | P3 |
| | `s3:PutObject`, `GetObject`, `DeleteObject`, `DeleteObjectVersion` | `REG/probe/19-monitor/*` | zip nad limit; P5 |
| | `cloudwatch:DescribeAlarms`, `DescribeAlarmHistory` | čtyři alarmy `rl-ds-monitor-*` vypsané jménem | důkaz drillů; 15 |
| | `logs:DescribeLogStreams`, `GetLogEvents`, `FilterLogEvents` | log group `/aws/lambda/rl-ds-monitor`, i s `:*` | hledání chyb; 15 |
| | `s3:GetObject` | `RUNS/drill/*`, `RUNS/monitor/*` | `pull_results.py`; 15 |
| | `s3:ListBucket`, `s3:ListBucketVersions` | `RUNS`, `s3:prefix` jako `drill/*`, `monitor/*`; `REG`, `s3:prefix` jako `probe/19-monitor/*`, `packages/19-monitor/*` | stažení a kontrola zbytků; 15, úklid |
| | `ssm:PutParameter`, `ssm:GetParameter` | `parameter/rl/ds/monitor/enabled` | přepínač; 15 |

Části `rl-ds-ci-apply` a `rl-ds-ci-plan` po zdrojích stacku `19-monitor` (krok 11). Apply dostane oba sloupce, plan jen „čtení“.

| Zdroj Terraformu, přesné jméno | Čtení (plan i apply) | Vytvořit, změnit, zrušit (jen apply) |
|---|---|---|
| funkce `rl-ds-monitor` | `lambda:GetFunction`, `GetFunctionConfiguration`, `GetFunctionCodeSigningConfig`, `ListVersionsByFunction`, `ListTags` | `lambda:CreateFunction`, `UpdateFunctionCode`, `UpdateFunctionConfiguration`, `DeleteFunction`, `TagResource`, `UntagResource` |
| oprávnění funkce pro pravidlo | `lambda:GetPolicy` | `lambda:RemovePermission`; zvlášť `lambda:AddPermission` s podmínkou `lambda:Principal` = `events.amazonaws.com` |
| pravidlo a cíl `rl-ds-monitor` | `events:DescribeRule`, `ListTargetsByRule`, `ListTagsForResource` | `events:PutRule`, `EnableRule`, `DisableRule`, `DeleteRule`, `PutTargets`, `RemoveTargets`, `TagResource`, `UntagResource` |
| čtyři alarmy, vypsané jménem | `cloudwatch:DescribeAlarms`, `ListTagsForResource` | `cloudwatch:PutMetricAlarm`, `DeleteAlarms`, `TagResource`, `UntagResource` |
| log group `/aws/lambda/rl-ds-monitor`, i s `:*` | `logs:ListTagsForResource`; `logs:DescribeLogGroups` na `*` | `logs:CreateLogGroup`, `PutRetentionPolicy`, `DeleteRetentionPolicy`, `DeleteLogGroup`, `TagResource`, `UntagResource` |
| parametr `/rl/ds/monitor/enabled` | `ssm:GetParameter`, `GetParameters`, `ListTagsForResource`; `ssm:DescribeParameters` na `*` | `ssm:PutParameter`, `DeleteParameter`, `AddTagsToResource`, `RemoveTagsFromResource` |
| zip `REG/packages/19-monitor/*` | nic, plan zná jen klíč | `s3:PutObject`, `s3:GetObject`; `s3:ListBucket` na `REG` s prefixem `packages/19-monitor/*`. Mazat nesmí, zbytky maže vlastník |

- **Ze základu Briefu 16, v částech není:** stav a zámek `19-monitor`, `iam:GetRole`, `iam:PassRole`. Jméno bucketu stack skládá z proměnných, zdroj dat pro bucket nepoužije, a tak nepotřebuje práva číst jeho nastavení.
- **Chybějící objekt:** `s3:ListBucket` s podmínkou prefixu nejspíš způsobí, že čtení neexistujícího klíče vrátí 403, ne 404. Monitor i job proto existenci zjišťují vždy výpisem prefixu (`drill/` s oddělovačem `/`, `monitor/<drill_run_id>/`), nikdy pokusem o čtení. 403 je vždy chyba, nikdy „ještě není“.
- **`cloudwatch:DescribeAlarms`** volat vždy s přesnými jmény a typem metrických alarmů. Když P4 ukáže, že omezení na jméno nefunguje, zdroj bude `*` s podmínkou Regionu, zvlášť domluvené s Briefem 16. **Prefix `inference-log/`** (SHOULD) dnes právo nemá; přepnutí parametru znamená novou verzi politiky.
- **Velikosti** (přepočítal jsem pokusnou sestavou těchto tabulek bez mezer, dvanáct číslic účtu): apply 2 927, plan 1 538, operátor 3 212, `rl-ds-fn-monitor` 1 325, `rl-ds-ci-drill` 651 znaků; limit části je 6 144. Velikosti balíčků jsou převzaté ze stacku.

**Pořadí předání Briefu 16:** (1) `ci/offline.sh`; (2) `roles.yaml` a šablony se seznamem požadavků z konce tohoto souboru, před oknem vlastníka 1; (3) `probe.yaml` a stavba zkušebního zipu; (4) po kroku 11 oprava částí, pokud 0.9 najde rozdíl; (5) v kroku 12 zpráva o `drift-drills.yml` a P6. Když se části do prvního apply nestihnou, jdou do dalšího a čeká jen vlna 2 a kroky 11, 12 a 15.

**Testy** Prostředí: podstrčená `AWS_REGION` a podstrčený modul `boto3` musí `offline.sh` shodit; prázdná složka testů také.
- Politiky: po dosazení (`<ACCT>`) se množina akcí, zdrojů a podmínek rovná tabulkám. Musí selhat: přidaná akce, `Deny` v části, jakákoli akce `iam:`, `rl-ds-*`, zástupný znak v akci, `PutMetricData` bez jmenného prostoru, `AddPermission` bez podmínky, výrok S3 bez `s3:ResourceAccount`, část nad 6 144 znaků, neznámá proměnná šablony.
- Oddělení: `rl-ds-fn-monitor` nesmí nic zapsat do `drill/` ani číst `result/`; `rl-ds-ci-drill` nesmí psát do `monitor/` ani mít akci `cloudwatch:`; plan nemá žádnou zapisující akci.
- Trust: `rl-ds-fn-monitor` nemá GitHub; `rl-ds-ci-drill` má jediný soubor. Musí selhat `StringLike`, jiný workflow a ID repozitáře `project51`.
- `probe.yaml`: vytvářené zdroje se jmenují `rl-ds-probe-*`, funkce má jen `rl-ds-fn-probe`, každá zapisující položka má značku a úklid (P3 důvod, proč nejde). Musí selhat jméno `rl-ds-monitor-probe`, dvanáctimístné číslo a role `rl-ds-fn-monitor`. Zip: dvě stavby mají stejný hash; stavba přes limit skončí chybou.

**Hotovo, když** testy projdou bez AWS; kontrola částí Briefu 16 je přijala; Brief 16 potvrdil všechny požadavky; P1 až P5 mají zapsaný výsledek go nebo no-go a po vlně 2 zbyla jen metrika z P3. P6 se uzavře až v kroku 12.
**Commity:** (a) `ci/offline.sh` a test prostředí; (b) zámky; (c) `bootstrap/` a testy, **brána**; (d) `tools/` a `probe.yaml` s testy, **brána**. Výsledky sondy commituje Brief 16. Vždy jen vyjmenované cesty, žádný push bez slova vlastníka.

## Rozpory a chyby
1. **PLAN krok 0 a otázka 8, `rl-ds-monitor-probe`:** odporuje interfaces §3. Oprava: `rl-ds-probe-monitor` pro pravidlo a alarm, `rl-ds-probe-lambda` pro funkci. Starý název má i `brief-16/PLAN.md`, oddíl Sonda.
2. **PLAN krok 0 a uzavřená otázka 5, zkušební funkce s rolí `rl-ds-fn-monitor`:** nově `rl-ds-fn-probe`. Zkušební kód tak nemá zápis do `monitor/`. Změnu má potvrdit vlastník, otázku 5 uzavíral on.
3. **PLAN krok 0, zip nejvýš 50 MB:** důvod padl, operátor smí psát do `probe/`. Větší zip se ověří také, nečeká na nasazení.
4. **PLAN krok 0 a stack A3, „limit souběhu a paměti“ z nastavení účtu:** `GetAccountSettings` podle mé znalosti paměť nevrací, jen souběh a velikosti kódu. Paměť ukáže test 1 Briefu 17 (2 048 MB) a P5. Ověřit ve vlně 1.
5. **PLAN krok 0 nemá test 7 pro `drift-drills.yml`**, ač ho `brief-16/PLAN.md` dává briefu, kterému workflow patří. Doplněno jako P6.
6. **`lambda:AddPermission`:** základ role apply v `project51` ho zakazuje výrokem Deny na všechno a Brief 16 z něj vychází. Přenesený beze změny by apply `19-monitor` (i pravidlo Briefu 17) zastavil; Allow v části Deny nepřebije.
7. **`rules.py` z `project51`:** zdroj `*` povoluje jen vyjmenovaným akcím a `cloudwatch:PutMetricData` mezi nimi není. Předání role tam navíc platí jen pro funkci téhož jména, takže `rl-ds-fn-probe` pro `rl-ds-probe-lambda` potřebuje výjimku.

## Potřebuji od jiných fází
- **Brief 16:** názvy polí `probe.yaml` a `roles.yaml`; `probe_ds.py` umí složený test s čekáním, dvojím voláním a úklidem po chybě; `PutMetricData` a obě `Describe*` mezi akcemi se zdrojem `*`; v základu apply Deny na `AddPermission` jen pro jiný `lambda:Principal` než `events.amazonaws.com`; předání `rl-ds-fn-probe` funkci `rl-ds-probe-lambda`; cesty stavu a zámku `19-monitor` v základu; job briefu nainstaluje `requirements.txt`.
- **Brief 17:** šablona `rl-ds-fn-probe` v prvním bootstrapu; po testu 1 smazat `rl-ds-probe-lambda` i s log group.
- **Krok 11 (stack):** jména přesně podle tabulky, jméno bucketu bez zdroje dat, žádný další zdroj bez doplnění části; `build_package.sh` použije `requirements-lambda.txt`; paměť a timeout podle P5; běhy se hledají výpisem prefixu.
- **Krok 12 (workflow):** čekání výpisem `monitor/<drill_run_id>/`; job nečte `drill/`, kontrolu zápisu dělá z odpovědi zápisu; první běh jen vypíše claims.
- **Krok 5 (monitor) a úklid:** referenční souhrn je součástí zipu, role nemá právo číst ho jinde. Labely v `drill/<drill_run_id>/labels/`, soupis v `index.json`. `teardown.sh` jen vypisuje pod `rl-ds-operator`; mazání `drill/`, `monitor/` a `packages/19-monitor/` potřebuje jiný profil vlastníka.

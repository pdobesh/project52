# Fáze 7: krok 11 (stack `19-monitor`, balíček funkce) a Úklid po drillech
Nic neběželo v AWS ani se neinstalovalo. „Dok.“ = ověřeno v dokumentaci (odkazy na konci kroku 11). Ceny a časy jsou odhady.
### Krok 11: Stack `infra/19-monitor` a balíček funkce
**Vstupy**
- Brána 1: bootstrap s rolí `rl-ds-fn-monitor` a třemi částmi politik, `16-base` (oba buckety), obě vlny sondy. Kód a testy jdou napsat dřív, čeká jen apply. `b19_monitor` (kroky 3 a 5), `reference-summary-v1.json`, `thresholds-v1.json` (krok 8), `plan_sha256` (krok 9), `terraform.yml` od Briefu 16. Ostrý balíček až po tagu `plan-b19-v1`, aby se prahy už neměnily.
**Soubory**

| Cesta v `brief-19/` | Obsah |
|---|---|
| `b19_monitor/lambda_handler.py` (**návrh** jména) | jen vstup a výstup: přepínač, S3, metriky; počítá společná funkce monitoru |
| `b19_monitor/run_store.py` (**návrh**) | hledání běhů, kontrola soupisu, stav, výsledek; klient S3 se předává zvenku, takže testy nepotřebují `boto3` |
| `infra/19-monitor/versions.tf`, `backend.tf`, `providers.tf` | Terraform a provider podle lab-settings, prázdný `backend "s3"`, `default_tags` (`ManagedBy` = `19-monitor`) |
| `infra/19-monitor/variables.tf`, `locals.tf` | proměnné níže; názvy bucketů a ARN role složené z partition, čísla účtu a Regionu |
| `infra/19-monitor/function.tf`, `schedule.tf`, `alarms.tf`, `switch.tf`, `outputs.tf` | zdroje níže; výstupy jen jména, žádné ARN |
| `infra/19-monitor/.terraform.lock.hcl`, `backend.hcl.example`, `tests/*.tftest.hcl` | zámek pro `linux_amd64` i `windows_amd64`; vzor bez čísla účtu; testy |
| `tools/build_package.sh`, `tools/make_zip.py` (**návrh**) | stavba balíčku; druhý soubor zapisuje zip deterministicky |
| `tools/requirements-lambda.in` a `.txt` (**návrh**) | jen `numpy` 2.5.5 a `scipy` 1.18.1 (stack A4), s hashi |
| `tools/teardown.sh` | viz Úklid |

**Postup**
- 11.1 `run_store.py` a handler s falešným S3, SSM a CloudWatch; testy pořadí, opakování a chyb níže. 11.2 Zamknout závislosti, napsat stavbu, postavit dvakrát ve WSL a dvakrát v CI, porovnat SHA-256; změřit velikost zipu i rozbalenou a zapsat ji do README. 11.3 Napsat stack, čtyři kontroly podle PLAN, Terraform testy, brána, commit. 11.4 Zpráva session Briefu 16: přidat root `brief-19/infra/19-monitor` a balíček do `terraform.yml`; předat seznam proměnných a akcí (Podrobnosti). 11.5 Souhrn plánu a ceny vlastníkovi, jeho schválení v prostředí `ds`, apply, kontrola po nasazení.
**Podrobnosti: zdroje Terraformu.** Proměnné: `package_sha256` (64 hex), `input_prefix` (validace dovolí jen `drill/`; `inference-log/` je SHOULD a zároveň chce rozšířit roli), `plan_sha256`.

| Zdroj | Důležité atributy |
|---|---|
| `aws_cloudwatch_log_group` | `/aws/lambda/rl-ds-monitor`, retence 14 dní (**návrh**); vzniká před funkcí. Role funkce nemá `logs:CreateLogGroup`, takže se skupina po destroy sama neobnoví |
| `aws_lambda_function` | `rl-ds-monitor`; `python3.12`; `x86_64`; 1 024 MB; timeout 300 s; `publish = true` (stack A5); S3 klíč `packages/19-monitor/<package_sha256>.zip`; `reserved_concurrent_executions` vůbec neuvádět |
| proměnné prostředí funkce | `RUNS_BUCKET`, `INPUT_PREFIX`, `PACKAGE_SHA256`, `PLAN_SHA256`, `OPENBLAS_NUM_THREADS` = 1 |
| `aws_lambda_function_event_invoke_config` | 0 opakování, stáří události nejvýš 300 s. Výchozí jsou 2 opakování a 6 h (dok. 1); další pokus tu stejně přijde za 15 minut |
| `aws_cloudwatch_event_rule` a `_target` | `rl-ds-monitor`, `rate(15 minutes)`, zapnuté; cíl má nejvýš 2 opakování a stáří události 300 s |
| `aws_lambda_permission` | jen `events.amazonaws.com`, `source_arn` = ARN pravidla |
| `aws_ssm_parameter` | `/rl/ds/monitor/enabled`, `String`, `Standard`, `value` = `false`, `lifecycle.ignore_changes = [value]`, bez `overwrite` |
| 4 × `aws_cloudwatch_metric_alarm` | tabulka níže; bez akcí, bez rozměrů a bez metrické matematiky |

- `source_code_hash` se neuvádí: nový obsah = nový klíč = aktualizace funkce. Objekt ani bucket se nečte jako data source: zip při plánu ještě v S3 není a role plánu by potřebovala další práva. **Přepínač a Terraform:** `ignore_changes` chrání hodnotu při každém dalším apply. Zpět na `false` se vrátí, jen když parametr vznikne znovu (destroy, replace), což je bezpečný směr. Vlastník mění jen hodnotu, ne typ ani tier; jejich změna by se v plánu ukázala.
**Podrobnosti: jedno spuštění funkce**
1. **Přepínač.** Přečíst parametr (časový limit spojení i čtení 2 s, jeden pokus navíc). Jen přesně `true` znamená zapnuto; chyba znamená vypnuto a stará hodnota z cache se po 10 s nepoužije. Vypnuto: jeden řádek logu, konec bez chyby, žádný zápis do S3 ani metrika. `numpy` a `scipy` se importují až po kroku 2, aby prázdné spuštění bylo levné.
2. **Nezpracované běhy.** Vypsat podsložky pod `drill/`, nechat jen jména tvaru `dr-<YYYYMMDDTHHMMSSZ>-<8 hex>`. Nezpracovaný běh má `index.json`, nemá `monitor/<id>/result.json` a jeho soupis je mladší než 3 h (**návrh**). Stránkování výpisu je povinné. Řadí se podle ID, tedy od nejstaršího. (3) **Proč 3 h:** soupis devátého běhu vznikne při vypnutém přepínači. Bez limitu by ho pozdější zapnutí zpracovalo a doklad „výsledek nevznikl“ by přestal platit. Prošlý běh se jen zapíše do logu.
4. **Soupis.** Zkontrolovat tvar, 1 až 60 dávek, prefix. Klíče dávek si funkce skládá sama z čísla dávky, nikdy je nebere ze soupisu. Každý stažený objekt se porovná s hashem v soupisu. (5) **Stav.** Načíst `monitor/<id>/state.json` i s ETagem. Neshoduje-li se v něm hash soupisu, prahů nebo souhrnu, stav se zahodí a běh jde od dávky 0. (6) **Dávky.** Od `next_batch` vzestupně, vždy všechny zbývající v jednom spuštění. K dávce *b* se čtou labely dávky *b* − 3 (pro *b* < 3 žádné) a volá se společná funkce. Labely dávek 57 až 59 se tedy nepoužijí, stejně jako offline.
7. **Uložení stavu** po každých 20 dávkách, při časovém limitu a na konci. Poplachy jsou součástí stavu, S3 neumí připisovat. (8) **Časový limit.** Před každou dávkou a před každým během: zbývá-li méně než 60 s, uložit stav a skončit čtení. Další spuštění naváže. Jeden běh se do 300 s má vejít celý; ověří to sonda. (9) **Konec běhu,** v tomto pořadí: stav `computed`, `alerts.ndjson`, jedno odeslání tří drift metrik, `result.json` podmíněně (`If-None-Match`). Pád mezi kroky způsobí nejvýš druhé odeslání metrik, nikdy chybějící poplach.
10. **Přepínač se čte znovu** před každým během a před odesláním metrik. Po vypnutí uprostřed se uloží stav, metriky, výsledek ani heartbeat už nejdou ven. (11) **Konec spuštění.** Když žádný běh neskončil chybou: poslat tři nuly do drift metrik a heartbeat 1, a to i bez práce. Zastavení časovým limitem není chyba. **Souběžné nebo dvojí doručení** je možné i bez chyby (dok. 1). Nový stav se zapisuje s `If-None-Match`, další s `If-Match` na načtený ETag; 412 nebo 409 znamená, že běh dělá jiné spuštění, a tohle ho opustí bez metrik (dok. 2). Obě by spočítala totéž.
- **Chyba v jednom běhu.** Vada dat (hash, tvar, chybějící dávka) je trvalá: `result.json` se `status` = `rejected` a kódem důvodu, ostatní běhy pokračují, heartbeat jde. Přechodná chyba (S3, CloudWatch): běh se opustí bez výsledku, ostatní pokračují, nakonec funkce vyhodí výjimku a heartbeat neposílá.
- **`state.json`** (**návrh**): `schema`, `drill_run_id`, `index_sha256`, `thresholds_sha256`, `reference_sha256`, `next_batch`, `status` (`running`, `computed`), `detector_state` (vrací ho společná funkce), `alerts[]`. Floaty v plné přesnosti, ne na 6 míst; jinak by pokračování nedalo totéž co jeden průchod.
- **`result.json`** (**návrh**): `schema`, `drill_run_id`, `status` (`done`, `rejected`), `reason`, `n_batches`, `n_alerts` po monitorech, `first_alarm` po monitorech (`batch`, `channel` nebo null), `alerts_sha256`, `index_sha256`, `thresholds_sha256`, `reference_sha256`, `package_sha256`, `plan_sha256`, `started_at`, `finished_at`. Živě se s offline rovná dávka a kanál přesně, statistika s tolerancí 1e-9 kvůli jinému procesoru. **Log:** ID běhu, počty, doba, kód chyby. Žádné řádky dat, jméno bucketu ani ARN.
**Podrobnosti: metriky a alarmy** (jména metrik **návrh**; jmenný prostor `RL/DS`, bez rozměrů, minutové rozlišení)

| Alarm | Metrika | Statistika, perioda | Periody / body | Práh | Chybějící data |
|---|---|---|---|---|---|
| `rl-ds-monitor-data-drift` | `DataDriftAlerts` | Sum, 900 s | 1 / 1 | ≥ 1 | `notBreaching` |
| `rl-ds-monitor-prediction-drift` | `PredictionDriftAlerts` | Sum, 900 s | 1 / 1 | ≥ 1 | `notBreaching` |
| `rl-ds-monitor-accuracy` | `AccuracyAlerts` | Sum, 900 s | 1 / 1 | ≥ 1 | `notBreaching` |
| `rl-ds-monitor-heartbeat` | `MonitorHeartbeat` | Sum, 300 s | 7 / 7 | < 1 | `breaching` |

- **Drift:** hodnota je počet poplachových dávek v běhu. Alarm se vyhodnocuje každou minutu v klouzavém okně (dok. 3). `OK` po drillu nastane, až poplach vypadne z okna nebo přijde novější nula; počítat s 15 až 30 minutami. Víc drillů po sobě splyne v jeden stav `ALARM`, takže počet drillů se z historie nečte. **Heartbeat:** bod přijde každou třetí periodu. V okně 35 minut je proto vždy aspoň jeden dobrý bod, i když jedno spuštění vypadne; do `ALARM` ho převedou až dvě po sobě. Perioda 900 s s jedním bodem by při posunu startu o pár sekund mohla blikat.
- **Zpoždění po vypnutí:** CloudWatch hledá i starší body, než je okno (dok. 4), a přesný dosah neuvádí. `ALARM` čekat nejdřív asi 35 minut po posledním heartbeatu, horní mez změří devátý běh; historii číst po 90 minutách. Krátká perioda tuhle nejistotu zmenšuje. **Hned po nasazení** je přepínač vypnutý, heartbeat tedy přejde do `ALARM`. To je správně. **Před devátým během** musí být všechny čtyři alarmy v `OK`; jinak drift alarm po vypnutí sám přejde `ALARM` → `OK` a doklad „žádný stav se nezměnil“ neplatí.
- **Kvóta zdarma** je 10 metrik a 10 alarmů (dok. 5). Tady 4 a 4, s Briefy 17 a 18 je alarmů 7. Kvóta platí pro celý účet: před apply sečíst i alarmy a metriky ostatních repozitářů.
**Podrobnosti: balíček**
- Instalace do prázdné složky: jen kola, `manylinux_2_28_x86_64`, cp312, s hashi, bez závislostí navíc a bez `.pyc`. Tento tag doporučuje AWS pro Python 3.12 (dok. 6). Obsah: `numpy`, `scipy`, z `b19_monitor` jen společná funkce, detektory, `run_store.py` a handler, dva JSON z `plan/`. Bez dema, scoreru a koeficientů (řádky už mají `pred`). `boto3` se bere z runtime a jeho verze se zapíše do logu; AWS doporučuje balit ho s sebou (dok. 6), tady rozhoduje velikost.
- **Ořez:** `tests/`, `__pycache__`, `*.pyi`, v `*.dist-info` jen `METADATA` a licence. Bez `strip`: výsledek by závisel na verzi binutils. Po ořezu import z rozbaleného zipu a golden případy; `numpy.testing` může sahat do `numpy/_core/tests`, potom se ta jediná složka vrátí a důvod zapíše. **Zip:** seřazené cesty, čas 1980-01-01, práva 644 a 755, deflate úroveň 9 z Pythonu. Stejné bajty platí jen při stejné verzi `zlib`; stavba ji vypíše. `terraform.yml` staví jednou a apply nahraje tentýž soubor.
- Kontroly stavby: rozbaleno nejvýš 250 MB, žádný zakázaný soubor (leak test z PLAN), jeden řádek se SHA-256. Přes 50 MB nevadí, nasazuje se z S3; pro sondu ho operátor nahraje do `probe/`.
**Podrobnosti: práva, která krok potřebuje** (předat kroku 0)
- `rl-ds-fn-monitor`: `s3:GetObject` na `drill/*` **i `monitor/*`**, `s3:PutObject` na `monitor/*`, `s3:ListBucket` s podmínkou na oba prefixy (bez něj chybějící objekt vrací 403 místo 404, dok. 7), `ssm:GetParameter`, `cloudwatch:PutMetricData` s podmínkou `RL/DS`, `logs:CreateLogStream` a `PutLogEvents`. `rl-ds-ci-apply` a čtecí protějšky pro `rl-ds-ci-plan`: přesně pojmenované zdroje z tabulky, včetně `PutFunctionEventInvokeConfig`, `PublishVersion`, tagování, `s3:GetObject` na `packages/19-monitor/*` a mazání pro destroy.
**Testy**
- Python: 60 dávek najednou = přerušení po 7, 20 a 41 dávkách, stejné `alerts` i výsledek; dvě spuštění proti sobě, druhé dostane 412; běh bez soupisu se přeskočí; vadný hash dá `rejected` a další běh projde; hodnoty přepínače `True`, `1`, prázdná a chyba SSM = vypnuto; vypnuto = nula zápisů; prošlý běh bez výsledku; pád po metrikách.
- Terraform (mock provider, ukázkové číslo účtu z dokumentace AWS, jen když `<ACCT>` neprojde): právě 4 alarmy a jejich přesné hodnoty, `source_arn` je ARN pravidla, 0 opakování, retence, tagy, timeout a paměť, `input_prefix` = `inference-log/` musí selhat. Textová kontrola `.tf` v `ci/offline.sh`: žádná reserved concurrency, Scheduler, S3 notifikace ani role; `ignore_changes` obsahuje `value`. Mock test to neukáže. Musí selhat na podstrčené kopii: pátý alarm, `source_arn` pryč, `ignore_changes` pryč.
**První nasazení a kontrola po něm**
1. Pull request, plan, souhrn. Očekávané vytvoření: 11 zdrojů (log group, funkce, nastavení volání, pravidlo, cíl, oprávnění, parametr, 4 alarmy); změněno 0, zrušeno 0. (2) Vlastník schválí apply. Opakovaný plan je prázdný. (3) Čtením pod `claude-ro`: runtime, paměť, timeout, pravidlo zapnuté, oprávnění s ARN pravidla, 4 alarmy, parametr `false`. Do 20 minut je v logu řádek „vypnuto“; import ani role nespadly.
4. Vlastník pod `rl-ds-operator` nastaví `true`. Do 20 minut jsou všechny alarmy v `OK`. Potom nový plan: musí být prázdný, to je živý důkaz `ignore_changes`. Nakonec přepínač zpět na `false` až do kroku 15. (5) Návrat zpět: přepínač `false`; oprava kódu je nový commit a nový balíček, nikdy ruční nahrání.
**Měsíční cena** (sazby Lambda a CloudWatch podle stacku A6, S3 sazby z paměti, neověřené pro `eu-north-1`)

| Položka | Odhad |
|---|---|
| Lambda, 2 920 prázdných spuštění po 1 s při 1 GB, bez volné kvóty | 0,05 USD |
| Lambda, 9 drillů po 60 s | 0,01 USD |
| S3: výpisy při trvale zapnutém monitoru 0,03; zápisy drillů a uložení pod 0,02 | 0,05 USD |
| Metriky a alarmy v kvótě; mimo ni 4 × 0,30 + 4 × 0,10 | 0, nejhůř 1,60 USD |
| Celkem | asi 0,1 USD, nejhůř 1,7 USD; strop briefu 2 USD |

Naplánovaná pravidla počítám jako bez poplatku; ceník EventBridge je výslovně neuvádí.
**Hotovo, když** testy projdou, dvě stavby mají stejný hash, opakovaný plan je prázdný před i po změně přepínače, čtyři alarmy přešly do `OK` a vlastník viděl souhrn i cenu.
**Commity:** (a) handler, `run_store.py`, testy; (b) `tools/` s balíčkem, **brána**; (c) `infra/19-monitor/` s testy, **brána**; (d) maskovaný doklad o nasazení, **brána**. Před každým pushem brána a slovo vlastníka.
**Dokumentace AWS**
1. https://docs.aws.amazon.com/lambda/latest/dg/invocation-async-error-handling.html (2) https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html (3) https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarm-evaluation.html (4) https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-missing-data.html (5) https://aws.amazon.com/cloudwatch/pricing/ (6) https://docs.aws.amazon.com/lambda/latest/dg/python-package.html (7) https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html
### Úklid po drillech
**Vstupy:** krok 15 hotový, řádky `b19-live` a maskovaná historie alarmů na `main`. **Soubor:** `brief-19/tools/teardown.sh`, jen čte; sám nic neruší ani nemaže.
**Postup**
- U.1 Režim `before`: commitnutých běhů `b19-live` je 9, SHA-256 řádků sedí se zdrojem v `drill/<id>/result/`, historie alarmů je uložená, přepínač je `false`, žádný `drift-drills.yml` neběží. Jinak chyba a konec. U.2 Vlastník dostane souhrn plánu destroy: vytvořeno 0, změněno 0, zrušeno tolik, kolik má stav. Destroy provede vlastník, vždy před `16-base`. U.3 Režim `after`: projít soupis níže a u každé položky vypsat `nenalezeno`, nebo počet, velikost a důvod. Zamítnuté čtení je `neověřeno`, nikdy `nenalezeno`.
- U.4 Vlastník rozhodne o smazání objektů včetně verzí; je nevratné. Potom znovu `after` a maskovaný výstup do README.

| Zbytek | Očekávání po destroy |
|---|---|
| funkce a verze, pravidlo, 4 alarmy, parametr, `/aws/lambda/rl-ds-monitor` | nenalezeno |
| objekty, staré verze a delete markery pod `drill/`, `monitor/`, `packages/19-monitor/` | zůstanou do vyprázdnění bucketů s `16-base`; buckety mají verzování |
| sonda: `rl-ds-probe-monitor`, `rl-ds-probe-lambda` a její log group, `probe/` | nenalezeno; sdílenou funkci hlásit, nemazat, může patřit Briefu 17 |
| anomaly model | nenalezeno (pásmo se nezavádí, otázka 9, **návrh**) |
| metriky v `RL/DS` | smazat nejdou, vyprší samy; bez nových bodů se neúčtují |
| objekt stavu Terraformu a jeho verze, role a politiky | stav zůstává jako záznam; role ruší až bootstrap Briefu 16 |

**Testy** (offline, nahrané odpovědi): 9 z 9 běhů projde; 8 z 9 musí selhat; přepínač `true` musí selhat; stará verze bez aktuálního objektu se vypíše; `AccessDenied` dá `neověřeno`; výstup s číslem účtu musí selhat na masce.
**Hotovo, když** je stack zrušený, každý zbytek vypsaný s důvodem a výstup commitnutý. **Commity:** skript s testy, **brána**; potom doklad, **brána**.
## Rozpory a chyby
1. **PLAN, krok 0, role `rl-ds-fn-monitor`** jen „zapisuje `monitor/`“. Stav a kontrolu hotových běhů ale musí i číst. Oprava: přidat čtení `monitor/*` a výpis obou prefixů, před odevzdáním politik Briefu 16. (2) **PLAN, krok 15:** „žádný ze tří drift alarmů stav nezměnil“ platí, jen když byly před vypnutím v `OK`. Oprava: podmínka výše, nebo znění „žádný nepřešel do `ALARM`“. (3) **PLAN, krok 15:** job skončí po 45 minutách, heartbeat ale může přejít do `ALARM` až později. Historii číst po 90 minutách.
4. **Destroy nemá cestu.** Ruší vlastník, ale podle lab-settings pro stack žádný lokální profil není a PLAN Briefu 16 destroy v `terraform.yml` nepopisuje. Návrh: ruční vstup `destroy` se stejným schválením `ds`; rozhodne vlastník s Briefem 16. (5) **PLAN, krok 0, zip pro sondu nejvýš 50 MB** už neplatí: podle interfaces 1.2 smí operátor zapisovat do `probe/`. (6) **Stack A5** chce `publish = true`, ačkoli monitor alias nemá. Držím se stacku; neškodí to.
7. **EventBridge** označuje naplánovaná pravidla za starší funkci a doporučuje Scheduler (https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-create-rule-schedule.html). Rozhodnutí B19-01 neměním, patří do ADR 0002.
## Potřebuji od jiných fází
- **Krok 0:** práva výše; ve vlně 2 změřit na skutečném balíčku dobu importu, paměť, velikost a dobu 60 dávek; čtecí práva operátora pro `teardown.sh` včetně verzí objektů. **Kroky 3 a 5:** čistá funkce bez hodin a souborů; stav jde uložit do JSON beze ztráty; dávka 200 řádků, labely *b* − 3 nebo nic; řádek poplachu s `batch`, `monitor`, `channel`, `statistic`, `limit`. **Krok 8:** oba JSON v kanonickém tvaru s hashem; setříděné hodnoty `reference` pro KS (asi 220 000 čísel) se vejdou do souhrnu.
- **Krok 12:** klíče `batches/batch-<NN>.ndjson` a `labels/batch-<NN>.ndjson` (**návrh**, `NN` 00 až 59, číslo dávky, ke které labely patří); `index.json` jako poslední, s `n_batches` a SHA-256 každého objektu; čekání na `result.json`, kde `rejected` je neúspěch. **Krok 15:** pořadí 8 běhů, čekání na `OK` všech čtyř alarmů, vypnutí, devátý běh, historie po 90 minutách; přepínač nezapínat dřív než 3 h po devátém soupisu. **Brief 16:** root a balíček v `terraform.yml`, jedna stavba pro plan i apply, vstup pro destroy.

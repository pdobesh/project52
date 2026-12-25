# Fáze 8: krok 12 (workflow `drift-drills.yml`) a krok 15 (živé drilly)
Nic neběželo v AWS ani na GitHubu. Tvary stacku přebírám z `f07.md`. Co není v interfaces ani v PLAN, je **návrh**; platí to pro všechna jména souborů a polí níže.

### Krok 12: Workflow `drift-drills.yml`

**Vstupy**
- Krok 2 (manifest, injekční manifest), 3 (scorer a koeficienty), 5 (společná funkce), 8 a 9 (prahy, plán), 11 (monitor); role `rl-ds-ci-drill`; `tools/oidc_env.sh` a `tools/mask.py` od Briefu 16. Souhlas vlastníka a přijaté ADR 0002 (otázka 6, výchozí volba ano, **návrh**). Skripty a testy jdou napsat dřív; spustit až po tagu `plan-b19-v1` a s offline logem z kroku 13.

**Soubory**

| Cesta | Obsah |
|---|---|
| `.github/workflows/drift-drills.yml` | tři joby níže; mimo `brief-19/` |
| `brief-19/plan/drill-selection-v1.json` | pevný výběr: `schema`, `rule`, `taskset_sha256`, `positions[]` s poli `position` (1 až 9) a `stream_id` |
| `brief-19/b19_score/live.py` | čisté funkce bez AWS: výběr, příprava objektů, soupis, porovnání, řádky výsledku |
| `brief-19/tools/live_drill.sh` | jediné místo, které volá S3 (AWS CLI z runneru, žádný `boto3`); výstup jde přes `tools/mask.py` s `pipefail` |
| `brief-19/fixtures/drill-log/offline-alerts-v1.ndjson` | offline log poplachů vybraných proudů |
| `brief-19/tests/test_live.py`, `test_replay.py`, `test_workflow.py` | testy níže |
| `brief-19/docs/adr/0002-eventbridge-rule-and-drill-job.md` | obsah níže |

**Postup**
- 12.1 Napsat pravidlo výběru a `drill-selection-v1.json`. Hash souboru jde do analytického plánu, takže je výběr pevný před tagem.
- 12.2 Napsat `live.py` s testy na stubu: příprava, soupis, porovnání, řádky.
- 12.3 Napsat `live_drill.sh` a otestovat ho s falešným `aws` v `PATH`: pořadí zápisu, přerušení, vypršení čekání.
- 12.4 Napsat ADR 0002, vlastník ho přijme. Poslat zprávu session Briefu 16: název souboru, role, joby, jméno skupiny souběhu.
- 12.5 Napsat workflow a jeho test. Brána, souhlas vlastníka, commit.
- 12.6 Po tagu v kroku 13 vytvořit offline log společnou funkcí, commitnout ho a zapnout test přehrání.

**Podrobnosti: výběr proudů**
- Osm skupin: `control_a`, `control_b` a šest typů. V každé skupině proud s nejmenší hodnotou SHA-256 řetězce `b19-live/v1/<stream_id>`. Je to týchž osm proudů, které přestavuje `ci/offline.sh` (interfaces §4 chce jeden na split a typ), takže CI kontroluje přesně data drillů. `control_a` slouží ke kalibraci. Tady nevadí: drill potvrzuje zapojení, míra se z něj nepočítá. Do README to patří jednou větou.
- Pozice 1 až 8 jsou seřazené podle `stream_id`, ne podle typu. Pozice 9 je týž proud `covariate_shift`, který už běžel mezi osmi: stejná data, jednou se zapnutým a jednou s vypnutým monitorem. Pravidlo se nemění ani po pohledu na výsledky. Když offline log proudu na pozici 9 nemá po počátku poplach `data-drift`, devátý běh by nic nedokázal. Použije se první z pozic 1 až 8, jejíž offline log takový poplach má, a změna je řádek v `deviations.md`.

**Podrobnosti: vstupy a joby**
- Spouští jen `workflow_dispatch`. Vstup `mode`: `eight`, `repeat-one`, `switch-off`. Vstup `position`: 1 až 8, čte se jen u `repeat-one`. Vstupy jdou do skriptů přes `env`, nikdy se nevkládají do textu příkazu, a skript je znovu ověří proti výčtu. Název běhu ani jobu neobsahuje typ. Repozitář i injekční manifest jsou veřejné, takže čtenář si typ dohledá; chrání se jen to, co čte monitor. Nahoře `permissions: contents: read`. Souběh: pevná skupina `drift-drills`, bez rušení běžícího. GitHub drží ve skupině jen jeden čekající běh a další ho nahradí, proto se dopředu nic neřadí.

| Job | Oprávnění | Limit | Kroky slovy |
|---|---|---|---|
| `prepare` | `contents: read` | 10 min | odmítnout jinou větev než `main`; checkout s celou historií a tagy; ověřit tag `plan-b19-v1`, `plan_sha256` stejný v tagu i v HEAD, hash výběru, prahů a souhrnu; vydat `run_id` kola a seznam pozic |
| `drill` | `contents: read`, `id-token: write` | 85 min | matice pozic, `max-parallel: 1`, `fail-fast: false`; kroky níže; každá pozice má vlastní token a relaci |
| `summary` | `contents: read` | 5 min | běží vždy; vypíše počty pozic a odkaz na runbook, žádné AWS |

**Podrobnosti: kroky jobu `drill`**
1. Checkout bez uložených údajů, Python 3.12, závislosti s hashi.
2. Přestavět proud pozice, porovnat hash s manifestem, oskórovat scorerem. Přehrát offline společnou funkcí a porovnat s commitnutým logem. Neshoda = konec před jakýmkoli zápisem.
3. Vytvořit `drill_run_id` podle interfaces §6 (8 hex z generátoru náhody systému) a do složky připravit všechny objekty i soupis.
4. Převzít roli přes `tools/oidc_env.sh`. Až tady, aby přestavba neubírala z relace.
5. Zapsat objekty v pořadí z tabulky „Pořadí zápisu“.
6. Každých 30 s hledat `monitor/<drill_run_id>/result.json`, nejvýš 45 minut od zápisu soupisu, po uplynutí ještě jednou.
7. Stáhnout výsledek a `alerts.ndjson`, porovnat, zapsat řádky do `result/`. Tytéž řádky vypsat maskované do souhrnu jobu.
8. Pauza 20 minut bez volání AWS, jen u zapnutého monitoru a ne po poslední pozici.
9. Teprve teď skončit chybou, když řádek není `correct`.
- **Relace proti čekání:** zápis do 2 minut, čekání 45, závěr do 2, dohromady 49 z 60 minut. Rezerva je 11 minut. Pauza relaci nepotřebuje. Limit jobu: 5 + 3 + 2 + 45 + 2 + 20 = 77, tedy 85 minut. Osm pozic v jednom jobu by se do relace nevešlo; proto matice.

**Podrobnosti: objekty pod `drill/<drill_run_id>/`**

| Klíč | Obsah |
|---|---|
| `batches/batch-<NN>.ndjson` | `NN` 00 až 59; 200 řádků `inference-log-v1` v pořadí proudu, asi 120 kB |
| `labels/batch-<NN>.ndjson` | `NN` je dávka, ke které labely patří; 200 řádků `request_id`, `label_observed`, `labelled_at`, asi 22 kB. `labelled_at` je `ts` prvního řádku dávky `NN` + 3; pro 57 až 59 poslední `ts` proudu |
| `index.json` | soupis |
| `result/b19-live.ndjson` | jeden řádek `eval-result-v1` |
| `result/live-detail-v1.ndjson` | jeden řádek podrobností |

- Zapisuje se všech 60 souborů labelů. Labely 57 až 59 monitor nepoužije; pravidlo zpoždění hlídá společná funkce a její test. **`index.json`:** `schema` = `b19-drill-index/v1`, `drill_run_id`, `created_at`, `n_batches` = 60, `rows_per_batch` = 200, `label_delay_batches` = 3, `thresholds_sha256`, `reference_sha256`, `synthetic` = true, `objects[]` s poli `path`, `sha256`, `bytes`, `rows`, seřazené podle `path`, 120 položek. Seřazené klíče, LF.
- V soupisu nesmí být `stream_id`, pozice, režim, split, typ, počátek ani kanál. Vazba na proud vznikne až v `result/live-detail-v1.ndjson` po skončení čekání. Role monitoru má číst jen `batches/`, `labels/` a `index.json`, ne `result/`. **`live-detail-v1`:** `drill_run_id`, `run_id`, `position`, `stream_id`, `mode`, `git_commit`, `index_written_at`, `result_seen_at`, `wait_s`, `status` a `reason` z monitoru, `package_sha256`, `n_batches`, `alerts_live[]`, `alerts_offline[]` (`monitor`, `batch`, `channel`), `max_stat_diff`, `mismatch[]`, `error_code`.

**Podrobnosti: pořadí zápisu a přerušení**

| Pořadí | Co | Přerušení po tomto kroku |
|---|---|---|
| 1 | předběžný řádek `result/b19-live.ndjson` s `outcome` = `no_answer` | běh se počítá jako neúspěch, i když monitor nic nedostal |
| 2 | dávky | bez soupisu je monitor nevidí; nic se neděje |
| 3 | labely | totéž |
| 4 | `index.json`, podmíněně (`If-None-Match`) | monitor běh zpracuje, řádek zůstane `no_answer` |
| 5 | konečný řádek a podrobnosti přepíšou předběžný | hotovo; pauza už na výsledek nemá vliv |

- Předběžný řádek zajišťuje, že spadlý, zrušený nebo vypršelý job nezmizí z tabulky. Je pravdivý: v tu chvíli odpověď není. Opakování vždy dostane nové `drill_run_id`; do starého prefixu se nikdy nedopisuje. Tlačítko „Re-run failed jobs“ na GitHubu dělá totéž, ale runbook ho nepoužívá, protože by zůstalo staré `run_id` kola. `prepare` odmítne `run_attempt` větší než 1. Monitor běh zpracuje do 3 h od soupisu (`f07.md`). Výsledek, který přijde po 45 minutách, řádek nemění.

**Podrobnosti: porovnání s offline logem**
- `is_correct` = true, jen když platí všechno: `status` = `done`; `n_batches` = 60; hash prahů, souhrnu, plánu a soupisu se rovná očekávanému; **množina trojic (`monitor`, `batch`, `channel`) ze všech 60 dávek je stejná**, tedy i počet poplachů. Nestačí první poplach. Kontrolní proudy mívají množinu prázdnou. Shoda dvou prázdných množin platí jen spolu s `n_batches` = 60 a s hashi; v tabulce README se vypíše, kolik z osmi běhů mělo aspoň jeden poplach.
- Statistiky a limity se porovnají s relativní tolerancí 1e-9 a největší rozdíl jde do `max_stat_diff`. Rozdíl nad tolerancí se v README uvede, ale `is_correct` nemění: plán slibuje dávku a kanál. Neporovnává se: časy, pořadí řádků, `package_sha256` (jen se zapíše; skript tabulky vyžaduje jediný v celém kole).

| Situace | `arm` | `outcome` | `is_correct` |
|---|---|---|---|
| shoda | `live-equals-offline` | `correct` | true |
| jiné poplachy, `rejected`, jiný hash | `live-equals-offline` | `wrong` | false |
| žádný výsledek do 45 minut, přerušení | `live-equals-offline` | `no_answer` | false |
| vypnuto a výsledek nevznikl do 45 minut | `switch-off` | `correct` | true |
| vypnuto a výsledek vznikl | `switch-off` | `wrong` | false |
| vypnuto a job přerušený | `switch-off` | `no_answer` | false |

Ostatní pole podle PLAN, krok 13; `task_id` = `drill_run_id`, `run_id` je společné pro celé kolo, `violation` false.

**Podrobnosti: obsah ADR 0002**
- Stav a datum přijetí vlastníkem; soubor workflow, job `drill` a role `rl-ds-ci-drill` jmenovitě jako jediné místo s `id-token: write`. Pravidlo EventBridge místo Scheduleru: Scheduler chce spouštěcí roli a druhý `iam:PassRole` (B19-01). AWS plánovaná pravidla označuje za starší funkci (`f07.md`); přijaté riziko pro stack na pár dní. Zamítnuto: spuštění funkce přímo z workflow (neprověřilo by rozvrh a chtělo by další právo), S3 trigger, `GetMetricData`, jeden job na všech osm běhů, prostředí GitHubu se schválením pro každý běh.
- Co role smí a nesmí: alarmy a parametr nečte, proto část důkazu dodává vlastník. Delší relace není potřeba. Předběžný řádek `no_answer`, nové ID při opakování, výsledky v `result/` místo artefaktu. Důsledky: kolo trvá asi 4 hodiny; stav přepínače workflow neověří.

**Testy**
- **Přehrání v CI (`test_replay.py`, bez AWS):** osm přestavěných proudů projde společnou funkcí a handlerem s falešným S3 a obojí dá přesně `offline-alerts-v1.ndjson`. Po kroku 15 totéž porovnání běží i nad commitnutými `alerts_live`. Musí selhat na logu s dávkou posunutou o 1, s jiným kanálem, s jedním řádkem navíc a s jedním chybějícím. Do kroku 13 log neexistuje: test běží na stubu a chybějící ostrý log hlásí jako „nespuštěno“. Jakmile existuje tabulka `b19-live`, je chybějící log chyba.
- **Příprava:** stejný vstup dá stejné bajty; soupis má 120 položek. Leak test hledá v klíčích a soupisu slova typů, splitů, kanálů, režimů a `stream_id`; musí selhat na soupisu s `stream_id` a na klíči se slovem `drift` za prefixem ID. **Zápis:** falešné `aws` ověří, že `index.json` je poslední vstup; chyba u 30. dávky znamená žádný soupis a řádek `no_answer`; `result.json` po 44. minutě se použije, po 46. ne (hodiny jsou parametr).
- **Workflow (`test_workflow.py`, čte text):** jediný `id-token: write` v jobu `drill`, limit u každého jobu, akce připnuté na SHA z lab-settings, `max-parallel` 1, žádný vstup vložený do příkazu. Musí selhat na kopii s `id-token` nahoře a na nepřipnuté akci.

**Hotovo, když** testy projdou, ADR 0002 je přijaté, workflow je na `main` a brána má PASS. První skutečný důkaz dá až krok 15.

**Commity:** (a) výběr, před tagem s krokem 9; (b) `live.py` a testy; (c) `live_drill.sh`, **brána**; (d) ADR 0002; (e) workflow, **brána a souhlas vlastníka**, nikdy ve společném commitu se soubory briefu; (f) po tagu offline log, **brána**.

### Krok 15: Živé drilly

**Vstupy:** krok 11 nasazený a opakovaný plan prázdný, krok 12 na `main`, krok 13 hotový včetně offline logu, tag `plan-b19-v1`. Žádný apply `19-monitor` během kola.

**Soubory:** `brief-19/results/b19-live.ndjson`; `brief-19/results/detail/live-detail-v1.ndjson`; `brief-19/validation/evidence/` s `alarm-history-live.json`, `alarm-history-switch-off.json` a `monitor-log-switch-off.txt`; `brief-19/docs/runbook-drills.md` (runbook níže, anglicky); tabulka 2 v README ze skriptu.

**Podrobnosti: vejde se osm běhů do rozvrhu 15 minut?**
- Ano. Monitor všech 60 dávek zpracuje v jednom spuštění; 60 dávek neznamená 60 spuštění. Výsledek přijde v prvním spuštění po soupisu, tedy do 15 minut a doby výpočtu (do 5 minut, ověří sonda). Do 45 minut zbývá na další pokus ještě jedno až dvě spuštění. **Bez pauzy** by po sobě jdoucí běhy trefily sousední spuštění, 15 minut od sebe. Klouzavé okno alarmu má také 15 minut, takže alarm by mezi běhy do `OK` spolehlivě nepřešel a několik drillů by splynulo.
- **S pauzou 20 minut** jsou zpracování 30 minut od sebe a mezi nimi je jedno prázdné spuštění, které pošle nulu. Alarm má na návrat asi 15 minut navíc. Kolo pak trvá asi 236 až 250 minut místo 111 až 125 (můj výpočet pro 15 poloh rozvrhu, 5 minut přípravy a 1 minuta výpočtu). Nejhorší případ, samá vypršení, je asi 10 hodin. Návrat do `OK` není podmínka shody: ta se čte z objektů v `monitor/`. Je potřeba jen pro čitelnou historii a před devátým během. Počet drillů se z historie alarmů nikdy nepočítá.

**Postup: runbook vlastníka**
- 15.1 Zkontrolovat, že neběží apply `19-monitor` ani jiný `drift-drills.yml`, a že všechny kontroly vstupů platí.
- 15.2 Zapnout přepínač (příkaz A s hodnotou `true`). Do 20 minut čekat na `OK` všech čtyř alarmů (příkaz B). Když nejsou, nespouštět nic.
- 15.3 Spustit kolo osmi (příkaz C). Sledovat první pozici; když do 45 minut nemá výsledek, zrušit workflow, ať se nečeká osmkrát, a pokračovat podle tabulky chyb.
- 15.4 Po posledním běhu počkat na `OK` všech alarmů, nejméně 30 minut. Uložit historii (příkaz D) za jeden drill s poplachem; čas vybrat podle `result_seen_at`.
- 15.5 Devátý běh podle tabulky níže.
- 15.6 Stáhnout řádky všech devíti i neúspěšných běhů nástrojem `pull_results.py`; přesný příkaz určí Brief 16.
- 15.7 Session zkontroluje masku, spustí skript tabulky, bránu a otevře pull request. Přepínač zůstává `false` do úklidu.

**Příkazy** (z kořene repozitáře, tvar podle `docs/lab-settings.md`; spouští jen vlastník)
```bash
# A: switch; the value is true or false
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe ssm put-parameter \
  --region eu-north-1 --name /rl/ds/monitor/enabled --overwrite --value false
# B: state of the four alarms
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe cloudwatch describe-alarms \
  --region eu-north-1 --alarm-name-prefix rl-ds-monitor- \
  --query "MetricAlarms[].[AlarmName,StateValue,StateUpdatedTimestamp]" --output text
# C: the round of eight; for the ninth run use mode=switch-off
gh.exe workflow run drift-drills.yml --ref main -f mode=eight
```
- **Příkaz D slovy**, protože časy určí až běh: `describe-alarm-history` pro každý ze čtyř alarmů, typ `StateUpdate`, začátek a konec v UTC, vybrat jen `AlarmName`, `Timestamp`, `HistorySummary`. Výstup přes `tools/mask.py`, odstranit CR, uložit do `validation/evidence/`. Pole `HistoryData` se neukládá.

**Podrobnosti: devátý běh minutu po minutě** (S = nastavení přepínače, I = zápis soupisu, H = poslední heartbeat, nejvýš 15 minut před S)

| Čas | Co se děje | Co se zapíše |
|---|---|---|
| S − 5 | příkaz B: všechny čtyři alarmy `OK`, žádný běh se nezpracovává | výpis stavů |
| S | příkaz A s `false`, hodnotu přečíst zpět | čas v UTC |
| S + 1 | příkaz C s `mode=switch-off` | odkaz na běh |
| S + 6 až S + 11 | job přestaví proud a zapíše soupis: I | `index_written_at` |
| do S + 15 | první spuštění po vypnutí: jen řádek logu „vypnuto“, žádný zápis ani metrika | log funkce |
| I až I + 45 | 3 spuštění podle rozvrhu, všechna „vypnuto“ | log; za důkaz stačí aspoň 2 po I |
| nejdřív H + 35 | heartbeat `OK` → `ALARM`; horní mez neznáme, CloudWatch hledá i starší body | historie alarmu |
| I + 45 | job skončí úspěchem, `result.json` nevznikl | řádek `switch-off` |
| S + 90 | příkaz D pro čtyři alarmy od S − 5 do S + 90; log funkce za totéž okno | soubory s důkazy |
| po S + 90 | když heartbeat stále není `ALARM`, je bod nesplněný; historie se uloží znovu v S + 120 jako popis | poznámka v README |
| I + 3 h | teprve teď se smí přepínač znovu zapnout, jinak by monitor devátý běh dodatečně zpracoval | |

- **Důkaz má čtyři části a platí jen celý:** žádný `result.json`; aspoň dvě spuštění „vypnuto“ po I (pravidlo tedy běželo a příčinou je přepínač); heartbeat z `OK` do `ALARM` po S; žádný ze tří drift alarmů po S nepřešel do `ALARM` ani jiného stavu. Kladná kontrola je drill téhož proudu z kola osmi, který poplach měl.
- **Maskování:** soubory projdou `tools/mask.py` a testem na dvanáctimístné číslo, ARN, e-mail a cestu s uživatelem. Obsah se ručně neupravuje; když maska něco nechytí, opraví se maska a příkaz se spustí znovu. Z logu se ukládá jen čas a text řádku „vypnuto“, bez ID požadavku.

**Podrobnosti: chyby a opakování**

| Co se stalo | Řádek | Co dál |
|---|---|---|
| job spadl před zápisem předběžného řádku | žádný | běh nezačal; spustit znovu a zapsat do `deviations.md` |
| spadl nebo zrušen potom | `no_answer` | `repeat-one` téže pozice, jednou |
| 45 minut bez výsledku | `no_answer` | přečíst log a stav přepínače, odstranit příčinu, pak `repeat-one` |
| `rejected` nebo jiný hash | `wrong` | nasazená verze neodpovídá `main`; opravit a zopakovat celé kolo |
| jiné poplachy | `wrong` | neopakovat naslepo. Najít příčinu; oprava kódu znamená nový balíček a celé nové kolo |
| pozdní `AccessDenied` | `no_answer` | může jít o limit útraty účtu (stack, řádek „Spend limit“); zastavit a říct vlastníkovi |
| devátý běh má výsledek | `wrong` | zkontrolovat čas vypnutí v historii parametru; nový devátý běh až po I + 3 h |

- Neúspěšný řádek se nikdy nemaže ani nepřepisuje opakováním a do Gitu jde i kolo, které nedopadlo. Důvod každého opakování je řádek v `deviations.md`, napsaný před ním. **Tabulka 2:** hlavní číslo „k z 8“ je první pokus každé pozice v posledním celém kole. Pod ním jsou všechna kola a opakování s důvodem. Akceptační bod „8 z 8“ je splněný jen celým kolem bez `repeat-one`; s opakováním se napíše „7 z 8, po opakování 8 z 8“ a rozhodne vlastník. Když oprava mění detektor nebo prahy, nejde o opravu drillu: je to nová verze plánu a nové skórování.

**Testy:** skript tabulky na nahraných řádcích: 8 shod dá „8 z 8“; `no_answer` zůstává ve jmenovateli; opakování nezvedne hlavní číslo; devátý běh do osmi nepatří; dva různé `package_sha256` v jednom kole musí selhat; duplicitní `drill_run_id` musí selhat; soubor s číslem účtu neprojde maskou.

**Hotovo, když** poslední celé kolo dá 8 z 8, devátý běh má všechny čtyři části důkazu, řádky i maskované důkazy jsou v Gitu a `test_replay.py` je zelený nad živými poplachy. Co neplatí, je v README jako „not met“.

**Commity:** (a) runbook, **brána**; (b) výsledky a podrobnosti, **brána**; (c) důkazy, **brána**; (d) tabulka README. Všechno pull requestem na slovo vlastníka.

## Rozpory a chyby
1. **PLAN, krok 12, „pro každý vybraný proud“** v jednom jobu a relace 3 600 s: osm čekání po 45 minutách se do relace nevejde. Oprava: matice, jedna pozice = jeden job a jedna relace.
2. **PLAN, krok 12, „artefakt jobu je jen kopie“:** `actions/upload-artifact` není mezi připnutými akcemi v lab-settings. Oprava: artefakt vypustit, kopie je v souhrnu jobu. Jinak musí vlastník schválit další připnutou akci.
3. **PLAN, krok 13, tabulka `b19-live`** zná jen `correct`. Doplnit `wrong` a `no_answer` podle tabulky výše.
4. **PLAN, krok 15:** konec jobu po 45 minutách není konec důkazu, heartbeat může přejít až potom. Historii číst v S + 90. Drift alarmy musí být před vypnutím v `OK` (shodně s `f07.md`).
5. **PLAN, krok 0:** role `rl-ds-fn-monitor` „čte dávky, labely a soupis pod `drill/`“. `f07.md` jí dává celé `drill/*`, tím by četla i `result/`. Oprava: jen `drill/*/batches/*`, `drill/*/labels/*`, `drill/*/index.json`.
6. **PLAN, Kroky vlastníka 5** nezmiňuje čekání na `OK` před vypnutím ani zákaz zapnout přepínač do I + 3 h.
7. **BRIEF, krok 12, „keeps the result lines as a job artifact“:** už je v Záměrných odchylkách; doplnit tam bod 2.

## Potřebuji od jiných fází
- **Krok 0:** `rl-ds-ci-drill` zapisuje jen `drill/*`, čte `monitor/*` a vypisuje prefix `monitor/` (bez výpisu vrací chybějící objekt 403). Operátor čte historii alarmů, log funkce a `drill/`. **Krok 2:** `stream_id` v injekčním manifestu a soubor na proud; `ci/offline.sh` vybírá proudy stejným pravidlem jako tady. **Krok 3:** bajty dávky zapisuje jediná funkce scoreru, stejná pro offline i drill; `request_id` neobsahuje pozici. **Krok 5:** řádek poplachu s `batch`, `monitor`, `channel`, `statistic`, `limit`; kanál i u `prediction-drift` a `accuracy` pevným jménem.
- **Krok 9:** hash `drill-selection-v1.json` v analytickém plánu. **Krok 11:** `result.json`, `alerts.ndjson`, 3 hodiny platnosti soupisu, nuly v prázdném spuštění a řádek „vypnuto“ podle `f07.md`. **Krok 13:** offline log poplachů vybraných proudů hned po tagu; tabulka 2 čte `b19-live.ndjson` a podrobnosti. **Brief 16:** jméno parametru délky relace v `oidc_env.sh`; `pull_results.py` spojí řádky z více prefixů `drill/<id>/result/` do jednoho souboru a uloží i soubor do `results/detail/`; konečné znění claims pro trust.

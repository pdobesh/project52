# Fáze 10: kroky 16 a 17, `ci/offline.sh`, leak test, harmonogram

Přepočítáno: meze `cp_bound` pro 17 až 20 z 20, 7 a 8 z 8, 0 a 1 z 20, 10 a 11 z 1 800, 8 a 9 z 30; pravděpodobnosti průchodu rozpočtem; 12 testů na 30 dávkách; počet slov abstraktu; hrubý čas zápisu 116 000 řádků. Ostatní čísla jsou převzatá z PLAN a BRIEF.

### Krok 16: README
**Vstupy:** kostra po kroku 9 (bez výsledků); tabulka 1 po kroku 13, metodické tabulky po kroku 14, tabulka 2 po kroku 15. Nečeká se na konec, jen se doplňují stavy.

**Soubory** (jména **návrh**)
- `brief-19/README.md`: ruční text a generované bloky mezi dvojicí značek v HTML komentáři (`b19:<blok>:begin`, `b19:<blok>:end`).
- `b19_score/readme_blocks.py`: režim `write` přepíše obsah bloků, `check` je postaví v paměti a při rozdílu skončí chybou s názvem bloku.
- `b19_score/figures.py` a `docs/figures/fig1..3.svg`: textové SVG ze standardní knihovny, stejný vstup dá stejné bajty.
- `validation/plan-tag-v1.json`: jméno tagu, commit, čas tagu, `plan_sha256` spočtený z obsahu commitu, čas prvního řádku `b19-control`, `b19-drift` a prvního `drill_run_id`.

**Osnova: odkud je každé číslo** (cesty v `brief-19/`, text anglicky)

| Oddíl | Obsah | Zdroj čísel | Skript, blok |
|---|---|---|---|
| Stav (nad oddíly) | stav R1 až R5, co neběželo | existence souborů níže | `readme_blocks`, `status` |
| 1 Problem | monitor běží, ale nikdo nezměřil, co vidí; výměna významu tříd není ve vstupech vidět | žádná | ručně |
| 2 Decision | co se podle měření rozhodne: který monitor hlídá který typ, co se z něj netvrdí; odkaz na ADR 0001 | žádná | ručně |
| 3 Metric and plan | rozpočet, H, jednotka, matice, velikosti driftu, hash, tag, počet zkoušených konfigurací | `plan/analysis-plan-v1.yaml`, `plan/thresholds-v1.json`, `validation/plan-tag-v1.json`, `fixtures/labsim/v1/stream-v1/manifest.json` | `readme_blocks`, `plan` |
| 4 Baseline | definice statického limitu a PSI, věta, že se nekalibrují a jejich falešné poplachy se počítají stejně | tytéž řádky jako tabulka 1 | ručně, bez čísel |
| 5 Counts with intervals | tabulka 1, tabulka 2, dvě metodické tabulky, patička z BRIEF | `results/b19-control.ndjson`, `b19-drift.ndjson`, `b19-live.ndjson`, `results/detail/stream-detail-v1.ndjson`, `results/detail/method-tables-v1.json` | `readme_blocks`, `table1`, `table2`, `method1`, `method2`, `footer` |
| 6 Cost | živá volání 0; odhad ceny a její meze; velikost balíčku | `validation/evidence/` (maskovaný doklad `rl-ds-budget`, souhrn plánu, velikost balíčku) | `cost` |
| 7 Failures | seznam podle pravidel F1 až F6 níže | výsledky, `plan/deviations.md`, `results/detail/heavy-rebuild-v1.json` | `failures` |
| 8 What it does not show | menší posuny než injektované, míry z živých běhů, korelované dávky, text a embeddingy, skutečná data, regulované použití | odkaz na velikosti v `dgp.yaml` | ručně |
| 9 Run | jediný příkaz `bash ci/offline.sh` z `brief-19/`, WSL, Python 3.12 s `requirements.txt` | žádná | ručně |
| 10 AI assistance | jedna věta a odkaz na DECISIONS.md | žádná | ručně |

**Postup**
- 16.1 Po kroku 9 napsat ruční text, značky a `readme_blocks` nad malými falešnými výsledky v `tests/`; blok bez vstupu vypíše „not run“.
- 16.2 Po kroku 13 a 14 `write`, kontrola řádků proti `results/` podle třídění níže, tři grafy.
- 16.3 Po kroku 15 blok `table2`; po úklidu zbytky a skutečná cena. 16.4 Vlastník přečte celé README; teprve jeho změny ručního textu se zapíšou do DECISIONS.

**Podrobnosti: tabulka 1.** 30 řádků: šest typů v pořadí BRIEF × (`data-drift`, `prediction-drift`, `accuracy`, `static-limit`, `psi`). Nad tabulkou věta „source: measured; detectors ran on simulated streams“.

| Sloupec | Pravidlo |
|---|---|
| Expectation | `expected`, `measured`, `not expected` z plánu; u baseline `baseline` |
| Detected within H | `k of 20 (lower bound 0.xx)`; 20 → 0.86, 19 → 0.78, 18 → 0.72, 17 → 0.66; při k = 0 mez 0.00 |
| Delay, batches | `median (min–max), c censored`. Minutí se řadí za všechny detekce a má hodnotu H. n = 20, medián je průměr 10. a 11. hodnoty; je-li některá z nich cenzurovaná, píše se `>H`. U `accuracy` navíc totéž v označených dávkách |
| Channel named | `k of n`, n = detekce do H u typů s kanálem v manifestu; pod tabulkou „chance: 1 in 12“, jen pro `data-drift`. Typ bez kanálu, jiný monitor nebo n = 0: `—` |
| Alarm before onset | `k of 20` proudů; jmenovatel detekcí se tím nemění |
| False alarms, `control_b` | `x of 1,800 (upper 0.xxxx)`, `k of 30 streams (upper 0.xx)`; u `accuracy` i 1 710 vyhodnocených dávek. Překročení se značí `over budget` |

- Pod tabulkou povinná věta: mez z 1 800 dávek platí jen při nezávislých dávkách, rozhoduje i mez po proudech. Mez se čte z pomocné funkce `cp_bound`, nikdy z textu.
- **Tabulka 2:** osm řádků (`drill_run_id`, dávka a kanál živě a offline, shoda), součet `k of 8`, bez míry; pod ní zvlášť devátý běh. `drill_run_id` se s proudem spojí až v `results/detail/`, nikdy pod `batches/`, `labels/` ani v `index.json`.
- **Failures:** F1 každá ze 7 buněk `expected` pod 18 z 20; F2 každý monitor přes kterékoli pravidlo rozpočtu; F3 živý běh bez shody nebo bez výsledku; F4 neúspěšný běh `heavy.sh`; F5 řádky odchylek; F6 akceptační kontroly „not met“. Prázdná skupina píše `none`, nevynechá se.

**Stavy README.** Stav určí soubory, ne člověk; `check` selže, když nesedí.

| Stav | Podmínka | Co README ukazuje |
|---|---|---|
| R1 plán | je `analysis-plan-v1.yaml`, není `plan-tag-v1.json` | plán a prahy; všechny výsledky „not run“ |
| R2 otagováno | je i záznam o tagu | čas tagu; výsledky „not run“ |
| R3 offline | jsou `b19-control` a `b19-drift` | tabulka 1 a metody; tabulka 2: „Live drills: not run. No claim about the deployed monitor.“, nikdy `0 of 8`; živé kontroly „not met (not run)“ |
| R4 živě | je `b19-live` s 9 běhy; při méně R3 a „n of 9 runs finished“ | obě tabulky, cena |
| R5 zrušeno | je doklad z `teardown.sh` | navíc zbytky s důvodem |

**Testy**
- Kontrola projde na commitnutém README. Musí selhat: změna jedné číslice v bloku, smazaná značka, řádek výsledku s jiným `plan_sha256`, 19 proudů u typu, dvojí klíč (`suite_id`, `task_id`, `arm`, `trial_no`), rozpor `is_correct` a zpoždění v `detail/`.
- Kontrola slov mimo bloky kódu: `proves`, `compliant`, `validated`, `pre-registered`, `traffic`, `production`, `GMP` bez „modelled on draft“, číslo s `%` kromě „95%“. Musí selhat na podstrčené větě pro každé slovo. Patička se porovná s BRIEF znak po znaku.
- Číslo se dvěma a více desetinnými místy v ručním textu je chyba; patří do bloku. Pořadí deseti oddílů je pevné. Medián má případ 10 detekcí a 10 minutí (`>H`).

**Hotovo, když** `check` projde ve stavu R4 a R5, tabulka 1 má 30 řádků, seznam F1 až F6 je úplný. **Commity:** (a) `readme_blocks`, testy; (b) kostra README, **brána** (obsahuje příkaz); (c) README s offline výsledky, **brána**; (d) živé výsledky, **brána**; (e) úklid, **brána**.

### Krok 17: Závěrečné soubory
**Vstupy:** kroky 13 až 16. ADR 0001 se píše už před tagem, ADR 0002 před krokem 12, DECISIONS průběžně; na konec zbývá TALK a stav claims.

**Postup:** 17.1 ADR 0001 se stavem `proposed`, vlastník změní na `accepted`. 17.2 `claims.yaml` se všemi řádky a stavem `not run`. 17.3 DECISIONS. 17.4 TALK po R4. 17.5 `b19_score/claims_check.py` (**návrh**) do `offline.sh`. 17.6 Předání Briefu 16.

**`validation/claims.yaml`.** Interfaces tvar nedávají, pravidla jen „requirement, risk, test, evidence path“. **Návrh:** seznam záznamů s poli `id`, `requirement`, `risk`, `test` (cesta testu nebo příkaz), `evidence` (seznam cest v repozitáři), `evidence_ids` (interfaces §7, smí být prázdné), `status` (`met`, `not met`, `not run`), `confirmed_by` (`ci`, `owner`). Tabulka je zároveň matice akceptace; A = kontrola z BRIEF, P = navíc z PLAN.

| ID, kontrola | Riziko | Krok | Test | Důkaz | Kdo potvrdí |
|---|---|---|---|---|---|
| C19-01, A1 CI bez AWS: detektory proti `scipy`, meze proti golden případům | chyba v detektoru vypadá jako vlastnost dat | 4 až 7 | `tests/`, kroky 3 a 4 `offline.sh` | běh `ci` na commitu | CI |
| C19-02, A1 podmnožina = hashe | data nejdou zopakovat | 1, 2 | krok 5 `offline.sh`; vše `heavy.sh` | `SHA256SUMS`, `results/detail/heavy-rebuild-v1.json`; `ev:taskset:` | CI |
| C19-03, A1 leak test | monitor zná odpověď předem | 3, 11, 12 | L1 až L10 | `tests/` a běh `ci` | CI |
| C19-04, A1 přehrání logu poplachů | tabulka neodpovídá kódu | 12, 13 | krok 7 `offline.sh` | `results/detail/alarm-log-v1.ndjson` (**návrh**) | CI |
| C19-05, A2 tag starší než skórování a první drill | plán upravený podle výsledku | 9 | `claims_check` nad záznamem o tagu | `validation/plan-tag-v1.json`; `ev:plan:` | vlastník (tag), CI (časy, hash) |
| C19-06, A3 x z 1 800 a k z 30 s mezí, překročení zůstává | monitor zahltí člověka | 4, 13 | `check` blok `table1` | `results/b19-control.ndjson`; `ev:run:` | CI |
| C19-07, A4 k z 20, zpoždění, cenzura, neúspěch pod 18 | přehlédnutý drift, zamlčená minutí | 13, 16 | `check` bloky `table1`, `failures` | `results/b19-drift.ndjson`, `results/detail/stream-detail-v1.ndjson` | CI |
| C19-08, A5 `concept_swap`: počty vstupních monitorů vedle accuracy | falešná jistota ze sledování vstupů | 13 | test, že 5 řádků typu je v tabulce | totéž | CI |
| C19-09, A6 dvě metodické tabulky | špatně nastavené limity | 14 | krok 9 `offline.sh` | `results/detail/method-tables-v1.json` | CI |
| C19-10, A7 živě 8 z 8 | nasazený monitor počítá jinak | 15 | porovnání v `drift-drills.yml` | `results/b19-live.ndjson`; devět `ev:drill:` | vlastník |
| C19-11, A7 vypnuto: žádný drift alarm, heartbeat ano | tiché vypnutí monitoru | 15 | devátý běh | maskovaná historie čtyř alarmů ve `validation/evidence/` | vlastník |
| C19-12, A8 nejvýš 4 alarmy, nic po hodinách | nečekaná cena | 11 | Terraform testy, stráž Briefu 16 | testy a maskovaný souhrn plánu | CI, vlastník (nasazený stav) |
| C19-13, A8 0 volání modelu | skrytá závislost na modelu | 15 | čtení `rl-ds-budget`; chybějící položka = 0 volání | maskovaný doklad | vlastník |
| C19-14, P testy Terraformu, zrušený stack, zbytky | zapomenuté zdroje | 11, úklid | `tools/teardown.sh` | maskovaný výstup | vlastník |
| C19-15, P pět otázek | výsledku nikdo nerozumí | 17 | vlastník odpoví bez nápovědy, datum do DECISIONS | `DECISIONS.md` | vlastník |

- `claims_check` selže, když: chybí některé ID, `met` má neexistující nebo prázdný důkaz, důkaz vede mimo `brief-19/`, `not run` má výsledky, čas tagu není ostře menší než časy skórování a drillů, `plan_sha256` nesedí v kterémkoli řádku. Hash v ID důkazu má 16 znaků.

**`DECISIONS.md`:** (1) What the coding agent wrote: tabulka cesta, commit; (2) What the owner reviewed or changed: datum, co, výsledek; vyplňuje se jen podle skutečné zprávy vlastníka, jinak „not reviewed“; dnes doložené: 60 dávek, `iam:PassRole`, lab-settings, verze interfaces 1.2; (3) Alternatives rejected: Scheduler, S3 trigger, Model Monitor, jedno pravidlo rozpočtu, hladina 0,00025 vedle CUSUM, společný test na 1 800 dávek jako jediný, `river` v MUST; (4) Errors found in the plan and how they were fixed; (5) Not run or not verified; (6) Deviations: odkaz; (7) Understanding check: datum.

**`TALK.md`:** název „A drift monitor is an instrument: measure it first“ (**návrh**). Abstrakt, 99 slov, bez výsledků, aby platil při každém dopadu:
> A drift monitor is usually trusted because it is running, not because anyone measured it. This lab treats the monitor as an instrument. A false-alarm budget is fixed first, limits are set on one group of simulated control streams and checked on another, and the plan is hashed and tagged before scoring. Six kinds of seeded drift then estimate how often each monitor alarms in time, how late, and whether it names the right input. A concept swap leaves the inputs unchanged, so only late labels can show it. A few live drills check the wiring, not the rates.
- **Grafy:** (1) detekce do H jako k z 20 s dolní mezí, typ × monitor; (2) falešné poplachy na `control_b` po monitorech a baseline s čarou rozpočtu; (3) časová osa jednoho proudu `concept_swap`: vstupní monitory a accuracy, počátek a zpoždění labelů. Zdroj pod každým grafem; proud pro (3) je první podle ID, ne nejhezčí.
- **Jedno selhání** podle pevného pořadí: první položka F2, jinak F1, jinak F3; jsou-li prázdné, chyba návrhu: hladina 0,00025 vedle CUSUM s limitem 5 by dala asi 24 místo 3 z 1 000 (PLAN krok 5). **Místo a termín:** „to be decided by the owner“, nic se nenavrhuje.

**`docs/adr/0001-budget-first-and-hand-written-detectors.md`:** Status, Context, Decision, Consequences, Alternatives. Rozhodnutí: rozpočet před injekcí; `control_a` jen ladí, `control_b` jen kontroluje; dvě pravidla rozpočtu a důvod jednotky; dělení cíle mezi testy a CUSUM; vlastní detektory (stejný kód offline i v Lambda, známé délky běhu, malý zip); řešení nul v kanálu 12; chování při neshodě hashe. Důsledky: projde 0,95 při 3 z 1 000, 0,60 při 5 z 1 000; limity z asi 5 poplachů jsou nepřesné; nezávislé dávky jsou předpoklad.

**Hotovo, když** `claims_check` projde, žádný řádek nemá `met` bez důkazu, abstrakt má nejvýš 100 slov (test počítá). **Commity:** ADR 0001 a claims (před tagem); DECISIONS, TALK, grafy; `validation/evidence/`, **brána**. Před každým pushem brána vždy.

### Průřez: `ci/offline.sh` a `ci/heavy.sh`
Spouští se `bash ci/offline.sh` z `brief-19/`; závislosti instaluje job Briefu 16 z `requirements.txt`, skript nic nestahuje. První chyba ho zastaví, každý krok vypíše dobu. Časy jsou rozpočty, ne měření; první běh CI je opraví.

| # | Krok | Rozpočet |
|---|---|---|
| 1 | Prostředí: Python 3.12, žádná `AWS_*` (vypíše jen jméno), žádné `boto3` ani `botocore`, `OPENBLAS_NUM_THREADS=1` | 5 s |
| 2 | Statika: zákaz importů mezi balíčky, žádný pickle, LF, textová kontrola `.tf` a politik | 10 s |
| 3 | `pytest` bez pomalých: seed, golden případy mezí, `scipy`, scorer, stav monitoru | 60 s |
| 4 | Čísla kroku 6 (simulace s pevným seedem) | 60 s |
| 5 | Schémata všech fixtures a výsledků; přestavba `reference` a 8 proudů (116 000 řádků) do dočasné složky, hashe | 60 s |
| 6 | Leak test L1 až L10 nad balíčky drillů z kroku 5 | 30 s |
| 7 | Přehrání logu poplachů: stub vždy; 8 proudů proti `alarm-log-v1.ndjson`, až když existuje | 30 s |
| 8 | Demo na stubu, výstup proti uloženému | 10 s |
| 9 | Dvě metodické tabulky, výsledek proti commitnutému souboru | 60 s |
| 10 | `plan_sha256`, `claims_check`, `readme_blocks check`, slova, abstrakt | 10 s |

- Součet 335 s, tedy asi 5,6 minuty. Cíl do 8 minut, jobu navrhnout `timeout-minutes` 15. Pouhý zápis 116 000 řádků (JSON a SHA-256, bez logiky generátoru) tu trval 13 s. Překročí-li krok dvojnásobek rozpočtu, jeho simulace jde do `heavy.sh`, přesné výpočty zůstanou.
- **Před tagem** krok 5 proudy `control_b` a `drift` jen staví a hashuje. Krok 7 je přes detektory nepustí: bez záznamu o tagu skórovací funkce skončí chybou. To má vlastní test.
- **`ci/heavy.sh`** (nepovinný job): celá `stream-v1` proti `SHA256SUMS` po proudech, unikátní `request_id`, větší simulace. Zapíše `results/detail/heavy-rebuild-v1.json`: commit, začátek, konec, počet souborů shodných a neshodných, stav. Jde do Gitu i po neúspěchu, přes **bránu**.

### Průřez: leak test
Každý případ má kladný běh na skutečném kódu a negativní na upravené kopii v dočasné složce; negativní musí skončit chybou s číslem případu.

| Případ | Kontrola | Musí selhat |
|---|---|---|
| L1 kód | `b19_monitor` neimportuje `b19_stream`, `b19_score`; ve zdroji není `dgp.yaml`, `labels.ndjson`, jméno injekčního manifestu ani typu driftu; jediná výjimka je `demo.py` | přidaný import; řetězec `dgp.yaml` |
| L2 zip | táž kontrola nad seznamem souborů pro zip a v `build_package.sh` nad hotovým zipem; bez `demo.py`, scoreru a fixtures | zip s `demo.py`; zip s `dgp.yaml` |
| L3 čtení za běhu | háček na otevření souboru: funkce monitoru smí otevřít jen prahy a souhrn | funkce, která otevře manifest |
| L4 klíče | pod `drill/<id>/` jen tvary dávek, labelů a `index.json` podle povoleného vzoru | klíč se jménem typu; navíc soubor `manifest.json` |
| L5 soupis | přesný seznam polí; žádné ID proudu, split, typ, počátek, kanál | pole `stream_id`; pole `onset` |
| L6 řádky dávek | přesně pole `inference-log-v1`, `source` = `drill` | `split`, `summary`, `group_id`, `fault_class`, `bayes_p`, každé zvlášť |
| L7 řádky labelů | přesně `request_id`, `label_observed`, `labelled_at`; hodnota `unseen` je povolená jen tady | pole `fault_class`; hodnota mimo 6 tříd a `unseen` |
| L8 rozlišitelnost | kontrolní a šest driftových balíčků má stejné klíče, počty řádků, časy a konstantní pole; bajty neobsahují jména typů, splitů ani ID proudu | 61. dávka; posunutý čas; ID proudu v ID řádku |
| L9 zpoždění | změna labelů dávky *b* nezmění žádný výstup před dávkou *b* + 3; novější label je chyba | label podaný v *b* + 2 |
| L10 ID běhu | tvar podle interfaces §6, náhodná část není začátek ID proudu ani hashe | ID s příponou typu; 8 hex z ID proudu |

Prahy, souhrn a stav se kontrolují v L5 stejným způsobem (povolená pole). Skutečný seznam proudů je ve vstupech workflow a ve veřejném Gitu; test hlídá, že ho nedostane monitor, ne že je tajný.

### Průřez: harmonogram
Zadání dává dvě sessions po asi pěti hodinách; pořadí je po pull requestech (PR), protože `origin/main` už existuje a po prvním pushi má mít brief vlastní větev a worktree (pravidla). Každý push a merge = slovo vlastníka a brána.

| PR | Obsah (kroky) | Čeká na | Brána před commitem |
|---|---|---|---|
| 1 | minimální `offline.sh`, zámky (0) | nic | ne |
| 2 | `bootstrap/`, `probe.yaml` (0), hned předat Briefu 16 | PR 1 | ano |
| 3 | generátor, stub (1), scorer a kontrola chybovosti (3) | PR 1 | ano, fixtures |
| 4 | zmrazená sada (2), `heavy.sh` | **merge PR 3** | ano, fixtures |
| 5 | detektory, čísla, baseline, demo (4 až 7, 10), L1, L3, L5, L9 | PR 3 | ne |
| 6 | kalibrace, plán, odchylky, ADR 0001, kostra README, claims (8, 9) | PR 4 a 5 | ano, README |
| V1 | **vlastník: anotovaný tag `plan-b19-v1` na commitu v `main`** | merge PR 6 | |
| 7 | skórování, tabulky, log poplachů, README R3 (13, 14, 16) | V1 | ano, výsledky |
| 8 | stack a balíček (11), L2; psát lze po PR 5 | V1 kvůli `plan_sha256` | ano |
| 9 | ADR 0002, `drift-drills.yml` (12), L4, L6 až L8, L10 | otázka 6, zpráva Briefu 16 | ano |
| V2 | **vlastník: Brána 1** (sonda, bootstrap, `16-base`), potom apply `19-monitor` | Brief 16, PR 2 a 8 | |
| V3 | **vlastník: 8 běhů, vypnutí, devátý běh, historie alarmů, stažení řádků** (15) | V2, PR 7 a 9 | |
| 10 | živé výsledky, README R4, TALK, DECISIONS, claims (16, 17) | V3 | ano |
| V4, 11 | **vlastník: destroy**; doklad o zbytcích, README R5 | PR 10 | ano |

- **Kritická cesta:** 1 → 3 → 4 → 6 → V1 → 8 → V2 → V3 → 10 → V4 → 11. Vnější větev: 2 → okno vlastníka 1 Briefu 16 → V2; její délku Brief 19 neurčuje, proto jde PR 2 hned.
- **Souběžně:** 2 s 3; 4 s 5; po V1 7, 8 a 9. Když se zdrží Brief 16, hotové jsou PR 1 až 9 a README zůstane poctivě v R3.
- **V3 trvá** podle mezí z plánu asi 3 hodiny: zapnutí do 20 minut, běhy do 45, návrat alarmů do `OK` 15 až 30, devátý běh s historií po 90. Je to součet mezí, ne měření; platí, když osm běhů proběhne v jednom okně.
- **Vlastník čeká na:** otázku 6 a zbytek 8 před PR 9, merge každého PR, V1 až V4. **Brief 16 dodá:** `ci.yml`, role, `16-base`, `terraform.yml`, `pull_results.py`.

**Understanding check: kde je odpověď**
1. Tři druhy a výměna významu: PLAN Cíl, krok 5, matice v kroku 9; výsledek C19-08. Vidí ji jen accuracy, o 3 dávky později.
2. Rozpočet předem, dvě sady: PLAN krok 4, 8, Omezení „Limity se neladí…“; ADR 0001.
3. 12 kanálů, 30 dávek: BRIEF Known pitfalls, PLAN krok 5. Na hladině 0,05 aspoň jeden poplach v 0,46 dávek a prakticky v každém běhu (1 − 0,95^360, při nezávislosti).
4. Baseline z 2 000 řádků: PLAN krok 14; její vlastní chyba se přičte ke každé dávce stejným směrem a CUSUM ji sčítá, 0,23 proti 0,06.
5. 20 z 20 dovolí tvrdit pravděpodobnost detekce nejméně 0,86 (jednostranně 95 %, pro injektovanou velikost); 8 z 8 jen shodné zapojení. Mez by byla 0,69, míra se z nich ale neuvádí: PLAN krok 13, 15 a patička.

## Rozpory a chyby
1. **`generator_commit` a merge rebasem.** PLAN krok 2 chce jen „commitnutý dřív“. Merge rebasem na GitHubu ale commitům změní hash, takže manifest by ukazoval na commit mimo `main`. Oprava: sadu zmrazit až po merge generátoru (PR 3 → 4). Totéž platí pro tag a pro hash v `heavy-rebuild-v1.json`.
2. **Důkaz stáří tagu.** Lehký tag nemá čas a mělký checkout v CI tagy nevidí. Oprava: anotovaný tag a commitnutý `plan-tag-v1.json`. Čas tagu je z hodin vlastníka, ne nezávislé razítko; README to řekne.
3. **Mez z 1 800 dávek** (BRIEF krok 4, 16) je interval přes dávky, ne přes jednotku; pravidla chtějí test, který na sloučených pokusech selže. Nechat podle zadání s poznámkou a výjimku v testu pojmenovat.
4. **Tvar `claims.yaml`** nikde není, jen čtyři slova v pravidlech. Schéma musí potvrdit Brief 16, jinak pět briefů odevzdá pět tvarů.
5. **Role monitoru:** kdo jí dá čtení na celé `drill/*`, dá jí i `drill/<id>/result/`, kde je offline výsledek. PLAN krok 0 jmenuje jen dávky, labely a soupis; politika musí mít tři vzory, ne jeden.
6. **PLAN, Kroky vlastníka, poslední odstavec** („Jméno profilu a interpret Pythonu zatím určené nejsou“) je zastaralý, určuje je `docs/lab-settings.md`.
7. **Buňky `not expected`:** PLAN krok 9 dává detekci jen dolní mez, která při 0 z 20 nic neříká. Horní by byla 0,14. Návrh: doplnit ji do plánu před tagem, potom už ne.
8. **PLAN, tabulka pořadí, krok 16 po 15:** README je potřeba už v R1 a R3; čeká jen tabulka 2.
9. **„Detektory proti golden případům“** (BRIEF, PLAN): ty testují jen meze a binomické funkce, detektory ověřuje `scipy`. Stejně to našla fáze kroku 5; C19-01 je podle toho.

## Potřebuji od jiných fází
- **Krok 0:** `requirements.txt` instaluje job Briefu 16; čtení `rl-ds-budget` pro doklad C19-13 (operátor nebo `claude-ro`).
- **Krok 1, 2:** `channel` null u typů bez jednoho kanálu; proudy pro podmnožinu mají pevný seznam (jeden na split a typ).
- **Krok 5, 13:** `cp_bound`; pravidlo správného kanálu u `broken_feature` před tagem; `stream-detail-v1` s poli proud, typ, monitor, dávka poplachu, zpoždění, zpoždění v označených dávkách, cenzura, kanál, správnost kanálu, poplachy před počátkem, počet poplachů; `alarm-log-v1.ndjson` ve tvaru řádků poplachu; odmítnutí skórovat bez záznamu o tagu.
- **Krok 14:** jeden JSON s počty k z n, počtem běhů, seedem a střední délkou běhu; do 60 s.
- **Krok 12, 15:** mapa `drill_run_id` → proud v `detail/`; maskované doklady ve `validation/evidence/` (**návrh** cesty).
- **Brief 16:** schéma `claims.yaml`; `timeout-minutes` 15; stráž na sloučené pokusy s výjimkou z Rozporu 3; `pull_results.py` má složit devět běhů do jednoho `b19-live.ndjson` (jeho plán popisuje jeden prefix na spuštění).

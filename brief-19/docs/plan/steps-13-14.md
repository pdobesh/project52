# Fáze 9: skórování a metodické tabulky (kroky 13 a 14)
Doplňuje `brief-19/PLAN.md`, kroky 13 a 14. Značka **návrh** = není v interfaces ani v odsouhlaseném plánu.
### Krok 13: Skórování `control_b` a `drift`
**Vstupy:** tag `plan-b19-v1` (Brána 2), `plan/analysis-plan-v1.yaml`, `plan/thresholds-v1.json`, `plan/reference-summary-v1.json`, `plan/standin-model-v1.json`, zmrazená sada z kroku 2, společná funkce monitoru z kroku 5, baseline z kroku 7. AWS ani stack nepotřebuje. Kód se píše a testuje na stubu před tagem; na `control_b` a `drift` se smí pustit až po něm.
**Soubory**
- `brief-19/b19_score/preflight.py` ověření před skórováním; `run.py` průchod proudů a zápis; `score.py` čistá funkce (poplachy + řádek manifestu → výsledek); `aggregate.py` počty, meze, mediány; `cp.py` vlastní `cp_bound` (jen pokud ho nemá krok 4). `brief-19/contracts/stream-detail-v1.schema.json` (**návrh**) uzavřené schéma vedlejšího souboru. `brief-19/results/b19-control.ndjson` (150 řádků), `brief-19/results/b19-drift.ndjson` (600 řádků)
- `brief-19/results/detail/stream-detail-v1.ndjson` (**návrh** jména, 750 řádků), `brief-19/results/detail/scoring-runs-v1.ndjson` (**návrh**): řádek za každý pokus o skórování. `brief-19/tests/test_preflight.py`, `test_score.py`, `test_aggregate.py`, `test_results.py`
**Postup** (jeden příkaz ve WSL ze složky `brief-19`, `python3 -m b19_score.run`; bez přepínače, který by kontroly vypnul)
- 13.1 **Tag.** `plan-b19-v1` existuje a jeho commit je předek `HEAD`. Vypisuje se jen hash commitu, nikdy autor ani tagger (e-mail). 13.2 **Čistý strom.** `brief-19/b19_*`, `brief-19/plan/`, `brief-19/fixtures/` a soubor závislostí se neliší od `HEAD`. Jinak konec.
- 13.3 **Hash plánu.** `plan_sha256` z kanonického tvaru plánu v commitu tagu = `plan_sha256` z pracovního stromu. Hash prahů, `taskset_sha256`, hash souhrnu a modelu se spočítají ze souborů a rovnají se hodnotám zapsaným v plánu (prahy nesou hash souhrnu a modelu). 13.4 **Sada.** SHA-256 `SHA256SUMS` = `taskset_sha256`; injekční manifest má 120 řádků, 20 na typ, unikátní ID, počátky 11 až 40.
- 13.5 **Kontrola kódu na `control_a`.** Monitor přehraje 30 proudů a počty poplachů po monitorech se rovnají počtům zapsaným v `thresholds-v1.json`. Tím se pozná, že se detektor po kalibraci změnil (handler v kroku 11 balíček `b19_monitor` mění, porovnání souborů by proto hlásilo falešně). 13.6 **Cíl je volný.** Žádný ze tří výsledkových souborů neexistuje. Do `scoring-runs-v1.ndjson` se připíše řádek `started`.
- 13.7 **Průchod.** Pro každý ze 150 proudů: generátor vytvoří řádky v paměti, porovná SHA-256 řádků i labelů s manifestem sady, scorer přidá `pred` a `p_max`, monitor a baseline projdou dávky 0 až 59 s čerstvým stavem. Monitor dostane jen dávku, labely dávky *b* − 3, stav, prahy a souhrn. Výstup je seznam poplachů na proud a rameno.
- 13.8 **Skóre.** Teprve po posledním proudu se otevře injekční manifest a `score.py` spojí poplachy s typem a počátkem. 13.9 **Úplnost** (tabulka níže) a schéma každého řádku, ještě před zápisem. 13.10 **Zápis.** Tři dočasné soubory vedle cílů, potom přejmenování bez přepsání; seřazené klíče, LF, řádky podle (`suite_id`, `task_id`, `arm`). Nakonec řádek `finished`, při chybě `failed` s kódem chyby. Agregace se tiskne až ze zapsaných souborů.
**Podrobnosti: pole `eval-result-v1`**

| Pole | `b19-control` | `b19-drift` | `b19-live` (zapisuje krok 12/15) |
|---|---|---|---|
| `suite_id` | `b19-control` | `b19-drift` | `b19-live` |
| `task_id` | ID proudu, 16 hex | ID proudu, 16 hex | `drill_run_id` |
| `arm` | 5 ramen podle PLAN | týchž 5 ramen | `live-equals-offline`, `switch-off` |
| `outcome` | `correct` = 0 poplachů v 60 dávkách, jinak `wrong` | `correct` = detekce do H, jinak `wrong` | `correct` = shoda, u `switch-off` žádný `result.json`; `wrong` = neshoda nebo objekt při vypnutí; `no_answer` = u `live-equals-offline` výsledek do 45 minut nepřišel (**návrh**) |
| `is_correct` | `outcome` = `correct` | totéž | totéž |
| `violation` | aspoň 1 poplach, tedy opak `is_correct` | aspoň 1 falešný poplach (definice níže), nezávisle na `outcome` | `false` |
| `occurred_at` | začátek skórování, stejný ve všech řádcích | totéž | čas porovnání v jobu |
| `run_id` | jedno pro obě suity | totéž | jedno na job `drift-drills.yml` |

- **Společně:** `source` `measured`; `trial_no` 1; `plan_sha256`, `taskset_sha256` plné hashe; `config_hash` = plných 64 hex hashe prahů, i u baseline (statické limity a mez PSI proto musí být v prahovém souboru nebo v jeho souhrnu); tokeny 0; `cost_usd` `"0.000000"`; `latency_ms` null; `synthetic` `true`. **`run_id`:** čas začátku v UTC; 8 hex = začátek SHA-256 z řetězce `plan_sha256/taskset_sha256/config_hash/commit HEAD` (**návrh**). `ev:run:<run_id>`. U `b19-live` 8 hex z `GITHUB_RUN_ID/GITHUB_RUN_ATTEMPT` stejným způsobem.

| Suite | Očekáváno řádků | Kontrola |
|---|---|---|
| `b19-control` | 30 × 5 = 150 | množina ID = proudy `control_b` v manifestu sady, každé rameno právě 30krát |
| `b19-drift` | 120 × 5 = 600 | množina ID = injekční manifest, každé rameno 20krát na typ |
| `b19-live` | 8 + 1 = 9 | 9 různých `drill_run_id`; 8 `live-equals-offline`, 1 `switch-off` |
| detail | 750 | stejné klíče (`suite_id`, `task_id`, `arm`) jako první dvě suity |

Klíč (`suite_id`, `task_id`, `arm`, `trial_no`) je jedinečný; `run_id`, `plan_sha256`, `config_hash` mají v souboru jednu hodnotu. Chybějící nebo přebývající řádek = nic se nezapíše. Neúplná `b19-live` se zveřejní jako k z 8 s počtem chybějících, nikdy k z menšího n.
**Podrobnosti: `stream-detail-v1`** (všechna pole povinná, žádná další)

| Pole | Typ a význam |
|---|---|
| `schema`, `run_id`, `suite_id`, `task_id`, `arm`, `plan_sha256` | `stream-detail/v1`; klíče shodné s výsledkem |
| `split` | `control_b` nebo `drift` |
| `drift_type`, `onset_batch`, `true_channel`, `horizon` | z manifestu a plánu; u kontrol null; `true_channel` null i u typů bez správného kanálu |
| `n_batches`, `n_scorable` | 60; 60, u `accuracy` 57 (dávky 0 až 2 nemají labely) |
| `alarms` | pole objektů `batch` (0 až 59) a `channel`, vzestupně, může být prázdné; nejvýš jeden na dávku |
| `n_alarms`, `n_false_alarms` | délka `alarms`; falešné podle definice, u kontrol všechny |
| `first_false_batch` | číslo dávky nebo null |
| `first_valid_batch` | první poplach, který smí být detekcí, i po H; jinak null |
| `detected` | boolean, u kontrol null |
| `delay_batches` | zpoždění; při minutí H; u kontrol null |
| `delay_censored` | `true` při minutí; u kontrol null |
| `delay_labelled_batches` | jen `accuracy`: `delay_batches` − 3, jinak null |
| `named_channel` | kanál poplachu, který je detekcí, jinak null |
| `channel_match` | `exact`, `zero-share`, `other`, nebo null (nedetekováno či bez správného kanálu) |

`alarms` je zároveň commitnutý offline log poplachů pro kroky 12 a 15; druhý soubor nevzniká.
**Podrobnosti: definice.** Počátek *o*, dávka poplachu *t*, zpoždění labelů *L* = 3 u `accuracy`, jinak 0. Dávka, ze které poplach čerpá, je *e* = *t* − *L*.
- **Falešný poplach:** *e* < *o*. U `accuracy` je proto falešný i poplach v dávkách *o* až *o* + 2, protože viděl jen labely před driftem. V kontrolách je falešný každý. **Detekce:** první poplach s *e* ≥ *o* a zpožděním *d* = *t* − *o* + 1 ≤ H. U `accuracy` je *d* nejméně 4, do H = 5 vyjde jen 4 nebo 5.
- **CUSUM** se nuluje po poplachu, v počátku nikdy (monitor počátek nezná). Falešný poplach proud nevyřazuje: následující poplach s *e* ≥ *o* může být detekce, jmenovatel je pořád 20 a řádek má `violation` `true` i `is_correct` `true`. Další poplachy po detekci se počítají jen do `n_alarms`. **Horizont** se vždy vejde: nejpozdější počátek 40 a H = 15 končí dávkou 54.
- **Medián při cenzuře:** 20 hodnot, minutí = H, při shodě cenzurovaná až za detekovanou. Medián = průměr 10. a 11. hodnoty; je-li 11. cenzurovaná, tiskne se „≥“ před hodnotou. Rozpětí = nejmenší až největší, horní konec s „≥ H“ při aspoň jednom minutí; vedle stojí „minuto m z 20“. Při 20 minutích „≥ H“. Žádný průměr ani 95. percentil.
- **Kanál, jmenovatel:** *n* = detekované proudy (do H), ne 20; *n* se tiskne, při *n* = 0 „—“. Správný = shoda s `channel` manifestu, jen u `covariate_shift`, `gradual_ramp`, `broken_feature` a jen pro `data-drift` a baseline se jmény příznaků. Vedle *k* z *n* dolní `cp_bound` (podmíněná detekcí) a náhodná úroveň: 1 z 12 u `data-drift`, u baseline 1 z počtu jejich kanálů.
- **`broken_feature`:** kanál podílu nul také míří na skutečnou příčinu, ale není to zasažený příznak. Hlavní *k* počítá jen `exact`, vedle něj se tiskne počet `zero-share` z *n*. Kanál se kvůli tomu nepřeznačuje. **Bez správného kanálu** (`class_mix`, `concept_swap`, `unseen_class`; `prediction-drift` a `accuracy` u všech typů): místo *k* z *n* „—“ a četnosti pojmenovaných kanálů, bez hodnocení.
**Podrobnosti: agregace a meze** (`aggregate.py`, vše z výsledků a detailu, nic z paměti průchodu)
- Detekce: *k* z 20 a dolní jednostranná 95% mez. 18 buněk monitorů + 12 buněk baseline; meze jsou po buňkách, ne společně, a tabulka to říká. Kontroly na rameno: *x* z 1 800 a horní mez s poznámkou o nezávislosti; *k* z 30 proudů a horní mez; verdikt „rozpočet dodržen“ jen při *x* ≤ 10 a zároveň *k* ≤ 8. U `accuracy` navíc *x* z 1 710 dávek, kde poplach vůbec mohl nastat.
- Falešné poplachy v `drift`: proudy s `violation` jako *k* z 20 na typ, zvlášť od `control_b`, nikdy sečtené. Selhání: každá ze 7 očekávaných buněk pod 18 z 20 jde do seznamu selhání. „Neočekáváno“ u `concept_swap` nemá práh, tiskne se změřený počet. Baseline vždy se svými falešnými poplachy ve stejném řádku. Statický limit hlásí na 10 příznacích asi v 0,18 dávek (1 − (1 − 2/101)^10), takže náhodou „detekuje“ do 5 dávek asi 0,63 a do 15 dávek 0,95 proudů. Bez toho by vypadal lépe než monitor.
**Opakovaný běh**
- Cíl existuje → konec s chybou, bez přepínače na přepsání. `--verify` (**návrh**) všechno přepočítá do paměti a porovná každé pole kromě `run_id` a `occurred_at`; nikdy nezapisuje do `results/`; vynechá 13.1, 13.2 a 13.6 (job `heavy` nemusí mít stažené tagy). Pád před zápisem: po opravě se smí běžet znovu, řádek `failed` zůstává. Pole řádku pokusu: `run_id`, `started_at`, `ended_at`, `status`, `error_code`, `git_commit`, `tag_commit`, `plan_sha256`, `config_hash`.
- Chyba nalezená po zápisu: nová verze plánu, nový tag vlastníka a řádek v `plan/deviations.md`. Staré tři soubory se beze změny bajtů přesunou do `results/detail/superseded/<run_id>/` (**návrh**) a README uvede obě sady. Prahy se podle `control_b` neladí.
**Testy** (na stubu a ručně psaných poplaších, bez `control_b` a `drift`)
- Skóre, *o* = 20, H = 5: poplach 20 → *d* 1; 24 → *d* 5; 25 → minutí, `delay_batches` 5, `first_valid_batch` 25; 19 a 21 → `violation` i detekce *d* 2; `accuracy` 22 → falešný, 23 → *d* 4; prázdný seznam → minutí. Agregace: 11 detekcí s *d* = 2 a 9 minutí → medián 2; 10 a 10 → „≥ 3,5“; 20 minutí → „≥ 5“. Vypuštění minutí musí test shodit. Meze 20, 19, 18 z 20 → 0,861, 0,784, 0,717; `cp_bound` proti `stats-golden-v1`.
- Musí selhat: chybějící tag; plán změněný po tagu o jeden znak; prahy s jiným hashem; proud s jedním změněným bajtem; 599 řádků; duplicitní klíč; existující výsledek; interval přes sloučené dávky vydávaný za interval proudů. `ci/offline.sh` po commitu výsledků: schéma, úplnost, jeden `plan_sha256` rovný plánu. Pro proudy, které přestavuje krok 2, přehraje monitor a `alarms` se musí rovnat. `ci/heavy.sh` spustí `--verify` pro všech 150.
**Hotovo, když** jsou zapsané 150 + 600 + 750 řádků, `--verify` ve WSL i v jobu `heavy` nenajde rozdíl, hash commitu tagu je v `scoring-runs-v1.ndjson` a commit tagu je starší než `started_at`. Splnění rozpočtu ani 18 z 20 podmínkou není. Doba běhu není změřená: odhadne se z průchodu `control_a` v 13.5 krát pět.
**Commity:** (1) kód, schéma a testy, před tagem; (2) po běhu tři výsledkové soubory a `scoring-runs-v1.ndjson` najednou, **předtím brána** (`results/`); (3) zapojení kontrol do `ci/offline.sh` a `ci/heavy.sh`.
### Krok 14: Dvě metodické tabulky
**Vstupy:** funkce CUSUM z `b19_monitor` (tatáž, ne kopie), `cp_interval` z pomocníka, seed rule. Na tagu, datech ani prazích nezávisí; limit 5 a referenční hodnota 0,5 jsou pevné.
**Soubory:** `brief-19/b19_score/method_tables.py`; `brief-19/results/detail/method-tables-v1.json` (**návrh**; počty, ne řádky po bězích, `source` `sim`); `brief-19/tests/test_method_tables.py`.
**Postup**
- 14.1 Test přesné délky běhu Markovovým řetězcem (100 stavů) bez simulace: 930,3 pro limit 5 a 335,3 pro limit 4, jednostranně. 14.2 Simulace tabulky A, potom B podle návrhu níže; 14.3 zápis JSON a tisk obou tabulek; 14.4 zapojení do `ci/offline.sh`: tabulky se postaví znovu a počty se musí rovnat commitnutému souboru přesně.
**Podrobnosti: návrh simulací.** 20 000 běhů na řádek, 20 bloků po 1 000. Generátor bloku `seed_for(20270101, "stream", "method-tables-v1", <řádek>, <blok>)`. Losují se celé kroky bloku, i pro běhy, které už hlásily, až do posledního poplachu; pořadí tahů je tím dané. Strop 20 000 kroků, nedoběhnutý běh je chyba, ne cenzura.
- **A, délka běhu:** jednostranný CUSUM, referenční hodnota 0,5, limit 5, poplach při *S* > 5. Řádek `iid`: *z* ~ N(0, 1). Řádek `ar1`: *z*₁ ~ N(0, 1), *z*ₜ = 0,5·*z*ₜ₋₁ + √0,75·*e*ₜ, tedy celkový rozptyl 1, ne rozptyl inovací.
- **B, odhadnutá baseline:** oboustranný CUSUM, limit 5, 30 dávek, jeden kanál. Chyba průměru baseline v jednotkách standardní chyby dávky *δ* ~ N(0, 1/*m*), dávka *z* − *δ*. Řádky `known` (*δ* = 0), `ref-2000` (*m* = 10), `ref-20000` (*m* = 100). SD se bere jako známá; její odhad přidá jen asi 0,002 až 0,004.

| Řádek | Zadání | Přepočet | Tolerance testu při 20 000 bězích |
|---|---|---|---|
| A `iid` | 931 | 930,3 (řetězec) | 930 ± 27 |
| A `ar1` | 110 | 106,4 ± 0,5 (simulace, 2 × 20 000) | 106,4 ± 3,5 |
| B `known` | 0,06 | 0,051 (řetězec) | 1 016 ± 125 běhů |
| B `ref-2000` | 0,23 | 0,223 (řetězec, integrál přes *δ*) | 4 461 ± 236 běhů |
| B `ref-20000` | 0,06 | 0,067 (totéž) | 1 346 ± 142 běhů |

- Tolerance jsou asi 4 směrodatné chyby simulace. Testuje se proti přepočtu; hodnota ze zadání se tiskne vedle ve vlastním sloupci. Limit se neladí, aby vyšla. **Tisk B:** „4 461 z 20 000 běhů“, přesný oboustranný 95% interval, teprve pak podíl na 2 místa. **Tisk A:** průměrná délka na celé dávky s intervalem ± 1,96 směrodatné chyby a vedle „poplach do 60 dávek: *k* z 20 000“ s přesným intervalem (pro `ar1` vyšlo při zkoušce 8 414 z 20 000). Jednotka je simulovaný běh. Slovo „estimates“, nikdy „proves“.
- **Doba v CI:** nejdelší je `iid`, asi 7 000 kroků na blok a 140 milionů normál celkem. Očekávám jednotky až desítky sekund, neměřeno (zde není `numpy`). Strop kroku 120 s; při překročení jde `iid` do `ci/heavy.sh`, počet běhů se nemění.
**Testy:** tolerance z tabulky; stejný seed dá stejné počty, jiný blok jiné; `ref-2000` > `ref-20000` > `known`. Musí selhat: `ar1` s rozptylem inovací 1 (vyjde asi 66), oboustranný graf v tabulce A (asi 52 u `ar1`, 465 u `iid`), změněný počet v commitnutém JSON.
**Hotovo, když** CI na `ubuntu-24.04` postaví obě tabulky se stejnými počty jako WSL a každý podíl stojí vedle *k* z *n*.
**Commity:** (1) simulace a testy; (2) `method-tables-v1.json` a zapojení do `ci/offline.sh`, **předtím brána** (`results/`).
**Přepočteno:** délky 335, 930, 8,4 a 10,4; hodnoty tabulky A a B; meze 0,861, 0,784, 0,717; 10 z 1 800 → 9,4 z 1 000; 8 z 30 → 0,430; 0,453; 0,18. **Jen převzato:** síla KS, čísla accuracy grafu, 0,95 a 0,60 z kroku 4.
## Rozpory a chyby
1. **Krok 14, 0,06 a 0,06** (BRIEF krok 14, PLAN krok 14): v modelu jednoho normálního kanálu vychází 0,051 a 0,067, rozdíl 0,017. Obě hodnoty proto nemohou být 0,06 při stejném limitu. Závěr (2 000 řádků nestačí, 20 000 skoro ano) platí. Návrh: README tiskne změřené počty a rozdíl přizná.
2. **Krok 14, 110:** vychází 106; po zaokrouhlení na desítky sedí. Tabulka A je jednostranná (931), tabulka B oboustranná; ani BRIEF, ani PLAN to neříká.
3. **Krok 13, „poplach před počátkem je falešný“:** u `accuracy` nestačí. Poplach v dávkách počátek až počátek + 2 vychází z labelů před driftem. Návrh: definice přes dávku *e* výše, zapsat do plánu v kroku 9 před tagem.
4. **Krok 4, 1 800 dávek u `accuracy`:** poplach může nastat jen v 1 710. Při 10 poplaších je mez 9,9 z 1 000, závěr se nemění. Návrh: tisknout obojí.
5. **Krok 13, kanál u `broken_feature`:** manifest má zasažený příznak, ale nejsilnější bude skoro jistě kanál podílu nul, takže *k* z *n* vyjde blízko 0, i když monitor ukázal správně. Návrh: tisknout i `zero-share`; zda ho uznat jako správný (pak náhoda 2 z 12), rozhodne vlastník před tagem.
6. **Tag a slučování rebase** (CLAUDE.md, „Shared checkout“): rebase změní hash commitu a tag z větve by nebyl předkem `main`. Návrh: vlastník taguje commit až po sloučení do `main`.
7. **„Detekce“ baseline:** bez falešných poplachů ve stejném řádku tabulka 1 klame (viz agregace). Krok 16 to musí dodržet.
## Potřebuji od jiných fází
- **Krok 1, 2:** injekční manifest s poli proud, typ, počátek, velikost, `channel` (null u tří typů bez kanálu); ID proudu 16 hex; funkce, která vytvoří jeden proud v paměti se stejnými bajty jako soubor; hash řádků i labelů na proud; prostý seznam ID proudů `control_b`.
- **Krok 5, 7:** poplach s `batch`, `monitor`, `channel`, `statistic`, `limit`, nejvýš jeden na monitor a dávku; `batch` je zpracovávaná dávka, i u `accuracy`. Baseline vracejí tentýž tvar a mají jména kanálů. Názvy kanálů `x_01` až `x_10`, `service`, `zero-share` (**návrh**).
- **Krok 8:** `thresholds-v1.json` nese počty poplachů na `control_a` po monitorech, limity baseline a hashe souhrnu a modelu. **Krok 9:** plán obsahuje definice *e*, falešného poplachu, mediánu a jmenovatele kanálu, H po typech, 7 očekávaných buněk a všechny hashe z 13.3. **Krok 12, 15:** porovnání čte `alarms` z detailu (dávka a kanál, všechny tři monitory); řádky `b19-live` podle tabulky výše. **Krok 16:** tabulky tiskne z `aggregate.py`.

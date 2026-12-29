# Brief 19: Drift drills s rozpočtem falešných poplachů – plán

Stav: hotovo (porovnáno s originály a přečíslováno podle zadání, vlastník ho odsouhlasil 24. 12. 2026; potom uzavřené otázky 1 až 5; ostatní Otevřené otázky zůstávají k rozhodnutí)

Zadání je [BRIEF.md](BRIEF.md) a nemění se. Kroky 0 až 17 v tomto plánu mají stejná čísla jako v zadání. Kde se plán od zadání odchyluje záměrně, je to v oddíle [Záměrné odchylky](#záměrné-odchylky-od-zadání). Přednost před plánem mají `CLAUDE.md` (dál *pravidla*), `ds-interfaces-v1.md` (dál *interfaces*) a `reference-ds-stack.md` (dál *stack*). U nastavení platí `docs/lab-settings.md`, které vlastník schválil 24. 12. 2026. Co v těchto textech není, je označeno **návrh**. ID B19-xx a X-xx odkazují na `review/konzistence-2026-12-24.md`, „rozhodnutí N“ na `review/rozhodnuti-vlastnika-2026-12-24.md`.

## Podrobné plány kroků
Kroky jsou rozpracované v `docs/plan/`: [0](docs/plan/step-00.md), [1 a 2](docs/plan/steps-01-02.md), [3](docs/plan/step-03.md), [4 a 8](docs/plan/steps-04-08.md), [5 až 7](docs/plan/steps-05-07.md), [9 a 10](docs/plan/steps-09-10.md), [11 a úklid](docs/plan/step-11-teardown.md), [12 a 15](docs/plan/steps-12-15.md), [13 a 14](docs/plan/steps-13-14.md), [16, 17 a CI](docs/plan/steps-16-17-ci.md). Kde se liší od tohoto souboru, platí tento soubor; kde se liší mezi sebou, platí oddíl [Sjednocení](#sjednocení-podrobných-plánů).

## Sjednocení podrobných plánů
Vlastník 24. 12. 2026 rozhodl, že se fáze mají programovat. Body níže jsou technické opravy rozporů; to, co mění zadání nebo odsouhlasené rozhodnutí, je navíc v [Rozhodnutích před tagem](#rozhodnutí-před-tagem).

1. **Sonda (interfaces 1.2):** název `rl-ds-monitor-probe` odpadá. Funkce je `rl-ds-probe-lambda` s rolí `rl-ds-fn-probe`, pravidlo a alarm `rl-ds-probe-monitor`; zip nad 50 MB smí přes `probe/`.
2. **Role monitoru** `monitor/` čte, vypisuje a zapisuje; pod `drill/` čte jen `batches/`, `labels/` a `index.json`, nikdy `result/`.
3. **Workflow:** jeden proud = jeden job s vlastní relací role (8 čekání po 45 minutách se do 3 600 s nevejde). Kroky `upload-artifact` se nepoužijí.
4. **Řádky `b19-live`** mají `outcome` `correct`, `wrong` nebo `no_answer`; předběžný `no_answer` se zapíše před daty.
5. **Podíl nul a chybějících:** chí-kvadrát má očekávaný podíl nejméně 5 dělit počtem hodnot, jinak by ho spustila jediná náhodná nula.
6. **Accuracy:** vyhodnotitelných dávek je 1 710 (57 × 30) z 1 800, tisknou se obě čísla. Poplach s pořadím 1 až 3 stojí jen na datech před počátkem, je falešný.
7. **Generátor:** vlastní šum rodiny `stream` S = 0,80, aby chybovost v klidu byla asi 0,20 (před zmrazením se ověří pásmo 0,17 až 0,23). Dvojice tříd pro `concept_swap` se zvolí tak, aby chybovost po změně byla aspoň 0,34. Pořadí: generátor, trénink scoreru, kontrola S, zmrazení sady.
8. **Git:** sada se zmrazí až po zapsání generátoru do `main` (`generator_commit` se po rebase mění). Tag `plan-b19-v1` je anotovaný.
9. **`stats-golden-v1`** ověřuje jen meze a testy, ne detektory. Detektory se testují proti `scipy` a vlastním případům.
10. **Leak test:** injekční manifest smí číst jen `demo.py`, který není v zipu monitoru.
11. **Model:** při neshodě hashe scorer skončí chybou a nic nezapíše (`CLAUDE.md` chce pravidla, scorer Briefu 19 je nemá).
12. **Brief 16** potřebuje vědět, že základní role apply v `project51` zakazuje `lambda:AddPermission` a `rules.py` nepovoluje `cloudwatch:PutMetricData` na `*`.

## Rozhodnutí před tagem
U A až C se programuje výchozí volba, změnit ji lze do tagu `plan-b19-v1`.

| Č. | Otázka | Výchozí volba |
|---|---|---|
| A | `broken_feature`: nejsilnější bývá kanál podílu nul, ne zasažený příznak | uznat oba (náhodná úroveň 2 z 12), vedle tisknout přísný počet |
| B | limit accuracy 6 ze zadání dává asi 0,4 z 1 000 místo 3 | kalibrovat (asi 3,5); 6 zůstává jen v testech kroku 6 |
| C | cíl kalibrace 5 z 1 800, nebo 3 z 1 800 (splnění rozpočtu všemi třemi asi 0,69, proti 0,91) | 5 z 1 800 |
| D | jak po drillech zrušit `19-monitor` (`terraform destroy` nemá postup) | neprogramovat, dokud to vlastník neschválí. Návrh pro Brief 16: ruční vstup v `terraform.yml` jen pro `19-monitor`, v prostředí `ds`, s uloženým destroy plánem a porovnáním jeho hashe |

## Cíl
Postavit monitor triážního modelu, který zvlášť sleduje vstupy (data drift), odpovědi (prediction drift) a chybovost na označených datech (accuracy regression), a změřit ho jako přístroj: míra falešných poplachů, pravděpodobnost detekce a zpoždění, každé s přesnou mezí. Rozpočet falešných poplachů (nejvýše 10 z 1 000 kontrolních dávek na monitor) se stanoví dřív, než se injektuje jakýkoli drift. Všechno se měří offline ze seedů; malý stack `19-monitor` pouští tytéž detektory podle rozvrhu a několik živých drillů jen potvrdí, že nasazený monitor hlásí tytéž poplachy.

Výsledek ukazuje náhradu za SageMaker Model Monitor (od 30. 7. 2026 uzavřený novým zákazníkům) složenou z Lambda, pravidla EventBridge, S3 a CloudWatch. Sledování výkonu a vstupů je „modelled on draft EU GMP Annex 22, section 10“, není to tvrzení o shodě. Žádné regulované použití, data jsou syntetická.

## Pro koho
- **Vlastník laboratoře** (uživatel): slučuje oprávnění, spouští sondu, schvaluje apply a ruší stack, taguje plán, spouští drilly, čte stav alarmů a rozhoduje Otevřené otázky.
- **Session Briefu 16**: přebírá CI skript, role a politiky, sondu, infrastrukturu, výsledky a claims.
- **Ostatní briefy**: používají zmrazenou sadu `stream-v1` pod `labsim-taskset/v1`.
- **Čtenář README a TALK.md**: chce vidět změřené míry s mezemi, ne tvrzení „monitor funguje“.

## Rozsah
### Součástí je
- Generátor rodiny `stream`, zmrazená sada `stream-v1` a malý vlastní stub.
- Náhradní scorer: multinomiální logistický model jako JSON koeficienty s hashem.
- Tři ručně psané monitory a dvě baseline (statický limit, pravidlo „PSI nad 0,2“).
- Kalibrace na `control_a`, kontrola rozpočtu na `control_b`, analytický plán s tagem `plan-b19-v1`.
- Skórování šesti typů driftu, dvě metodické tabulky stavěné v CI.
- Stack `19-monitor`, workflow `drift-drills.yml`, 8 živých drillů a devátý běh s vypnutým přepínačem.
- Role a části politik, sonda, úklid s kontrolou zbytků, závěrečné dokumenty.

### Součástí není
Retraining. Analýza příčin nad rámec pojmenování kanálu. Drift textu nebo embeddingů. Spravované monitory v MUST části. Jakákoli míra odvozená z živých dat. SHOULD a OPTIONAL nejsou podmínkou dokončení.

## Session A: proudy, detektory, rozpočet, plán (asi 5 h, offline)

### Krok 0: Sonda a oprávnění
- **Před krokem:** commitnout minimální `brief-19/ci/offline.sh`, protože job briefu v `ci.yml` ho od prvního souboru vyžaduje (X-20).
- **`brief-19/probe.yaml`** ve dvou vlnách (rozhodnutí 6); u každé položky služba, operace, parametry, co znamená „go“ a zda zapisuje nebo stojí peníze:
    - **vlna 1, jen čtení, před bootstrapem:** nastavení účtu Lambda (limit souběhu a paměti);
    - **vlna 2, vytvořit a smazat, pod `rl-ds-operator` po `16-base`:** pravidlo EventBridge s rozvrhem; jeden datový bod metriky v `RL/DS` (metrika se smazat nedá, sama vyprší a do té doby se počítá do 10 zdarma, B19-13); jeden alarm; funkce ze zipu s `numpy` a `scipy`, změřit paměť, dobu běhu a velikost zipu. Pravidlo, alarm i funkce se jmenují `rl-ds-monitor-probe` (**návrh**).
- **Zip pro sondu** musí mít nejvýš 50 MB, protože do `packages/` smí zapisovat jen `rl-ds-ci-apply`. Rozbalené `numpy` a `scipy` mají 164 MB, velikost zipu stack neuvádí. Když se pod 50 MB nevejde ani po ořezu, funkci ověří až první nasazení `19-monitor`.
- **`brief-19/bootstrap/roles.yaml`** (název, popis, kdo smí roli převzít):
    - `rl-ds-fn-monitor` pro funkci: čte dávky, labely a soupis pod `drill/`, zapisuje `monitor/`, čte parametr `/rl/ds/monitor/enabled`, zapisuje metriky jen do `RL/DS` a svůj log;
    - `rl-ds-ci-drill` jen pro `drift-drills.yml`, subjekt `ref:refs/heads/main` s prefixem číselných ID podle `docs/lab-settings.md` a s připnutým `job_workflow_ref`, relace nejvýš 3 600 s: zapisuje `drill/`, čte a vypisuje `monitor/`. Nic jiného, tedy ani alarmy.
- **`brief-19/bootstrap/policies/`:** šablona na každou novou roli a tři části `rl-ds-ci-apply.brief-19.json.tftpl`, `rl-ds-ci-plan.brief-19.json.tftpl`, `rl-ds-operator.brief-19.json.tftpl` (B19-05). Jen Allow, přesné názvy, nikdy `rl-ds-*`, žádný `iam:PassRole`, nejvýš 6 144 znaků na část.
- **Část operátora** pokrývá vlnu 2 sondy (jen zdroje `rl-ds-monitor-probe` a zápis metrik omezený na `RL/DS`), čtení čtyř alarmů a jejich historie, logu funkce a prefixů `drill/` a `monitor/` a zápis jediného parametru `/rl/ds/monitor/enabled`. Předat roli `rl-ds-fn-monitor` zkušební funkci operátor smí díky jedinému `iam:PassRole` v bootstrapu Briefu 16; část ho neobsahuje, jen přesným jménem povoluje tu jednu funkci. V testech politik se místo čísla účtu používá `<ACCT>`.

### Krok 1: Generátor `brief-19/b19_stream/`
- **Seed rule** podle interfaces §4, jeden generátor na cestu, žádný globální seed ani hodiny. Test kontrolní hodnoty: `seed_for(20270101, "triage", "triage-v1", "group", "0")` = 6206899187888021546, první standardní normála 0.623733. Obě čísla jsem 24. 12. 2026 přepočítal podle znění pravidla a sedí.
- **Řádky** mají pole řádku úlohy a labelu z interfaces §4 (`x_01` až `x_10` signál, `f_01` až `f_06` otisk skupiny, `service`, `ts`, `summary`). Floaty na 6 desetinných míst, seřazené klíče, LF.
- **Velikosti:** dávka 200 úloh.

    | Split | Proudů | Dávek v proudu | Řádků |
    |---|---|---|---|
    | `reference` | | | 20 000 |
    | `control_a` | 30 | 60 | 360 000 |
    | `control_b` | 30 | 60 | 360 000 |
    | `drift` | 6 typů × 20 | 60 (rozhodl vlastník 24. 12. 2026) | 1 440 000 |
    | celkem | 180 | | 2 180 000 |

- **Šest typů**, velikosti pevně v `dgp.yaml`: `covariate_shift` (jeden signální příznak o 0,5 SD), `gradual_ramp` (jeden příznak o 0,05 SD víc v každé dávce), `broken_feature` (jeden příznak je 0 ve 30 ze 100 řádků), `class_mix` (podíl největší třídy z 0,30 na 0,50), `concept_swap` (dvě třídy si vymění význam, vstupy mají stejné rozdělení), `unseen_class` (20 ze 100 úloh ze sedmého prototypu, `fault_class` = `unseen`).
- **Injekční manifest** je soubor s labely: proud, typ, počáteční dávka (seedovaná, 11 až 40), velikost a navíc `channel`, tedy zasažený příznak, bez kterého nejde vyhodnotit pojmenování kanálu (B19-17).
- **ID proudu** je neprůhledné, 16 hex znaků podle vzoru `task_id` (**návrh**: `sha256("stream-v1/stream/<index>")`).
- **Stub** `brief-19/fixtures/stub/` (**návrh**): několik krátkých proudů z téhož generátoru s vlastním `taskset_id`, mezi nimi jeden `covariate_shift`. Slouží testům a demu a do `stream-v1` nepatří.
- Když Brief 16 předá `labsim.core`, importuje se na připnutém commitu a ověří se, že se bajty nezměnily.

### Krok 2: Zmrazená sada `brief-19/fixtures/labsim/v1/stream-v1/`
- V Gitu je `manifest.json` (tvar `labsim-taskset/v1`, `synthetic` = true) s hashem každého souboru, `dgp.yaml`, injekční manifest a `SHA256SUMS`. `taskset_sha256` je SHA-256 souboru `SHA256SUMS`. Řádky do Gitu nikdy nejdou.
- Každý proud má vlastní soubor řádků a vlastní soubor labelů v `data/`; jinak by podmnožinu nešlo porovnat s hashi (**návrh** rozložení).
- Manifest chce `generator_commit`, generátor proto musí být commitnutý dřív než sada.
- `brief-19/ci/offline.sh` přestaví `reference` a jeden proud na split a typ a porovná hashe. Úplnou přestavbu dělá job mimo povinnou kontrolu. Bajty musí být stejné ve WSL i na `ubuntu-24.04` (B19-15).

### Krok 3: Scorer
- Multinomiální logistický model natrénovaný na `reference`, uložený jako JSON koeficienty s hashem. Žádný pickle.
- Ke každému řádku přidá `pred` a `p_max` a zapíše ho ve tvaru `inference-log-v1`:

    | Pole | Hodnota v Briefu 19 |
    |---|---|
    | `request_id` | 16 hex znaků, neprůhledné |
    | `occurred_at` | `ts` úlohy |
    | `source` | `drill` |
    | `model_id`, `executed_version` | **návrh** `b19-standin`, `"1"` |
    | `artefact_sha256` | hash JSON koeficientů |
    | `task_id` | ID úlohy, neprůhledné |
    | `x_01` až `x_10`, `f_01` až `f_06`, `service` | z řádku úlohy, po injekci |
    | `pred`, `p_max` | scorer |
    | `fallback` | `false`, scorer nemá záložní pravidla |
    | `latency_ms` | 0, offline se neměří |
    | `synthetic` | `true` |

- **Zpožděné labely** jsou podle interfaces §5 samostatné řádky s `request_id`, `label_observed` a `labelled_at`. Přicházejí o 3 dávky později: label dávky *b* smí monitor použít až při zpracování dávky *b* + 3. Soubor `labels.ndjson` ani pole `fault_class`, `difficulty`, `confuser_class`, `ambiguous` a `bayes_p` monitor nikdy nedostane. Tím je uzavřené rozhodnutí 26: labely jako vstup monitoru accuracy předepisuje samo zadání (kroky 3 a 5) a jejich tvar určuje interfaces §5, zákaz se týká `labels.ndjson`, `dgp.yaml` a injekčního manifestu.

### Krok 4: Rozpočet jako první
- Každý monitor smí hlásit nejvýš 10 z 1 000 kontrolních dávek; při jedné dávce denně je to jeden falešný poplach za 100 dní. Kalibrace míří na 3 z 1 000.
- **Poplach** je dávka, ve které aspoň jeden detektor monitoru překročí limit; po poplachu se CUSUM nuluje.
- **Kontrola na `control_b`** (B19-04). Jednotka je proud, protože dávky jednoho proudu nejsou u CUSUM nezávislé. Uvádí se obojí:
    - pravidlo ze zadání: nejvýš 10 poplachů z 1 800 dávek. Přesná jednostranná 95% horní mez je 9,4 z 1 000 a tiskne se s poznámkou, že platí při nezávislých dávkách;
    - míra po proudech: *k* z 30 proudů s aspoň jedním falešným poplachem a její přesná jednostranná 95% horní mez. Rozpočet 10 z 1 000 odpovídá podílu 0,453 proudů o 60 dávkách; nejvýš 8 z 30 dává mez 0,430.
- Rozpočet je splněný, jen když platí obě pravidla. Při skutečné míře 3 z 1 000 projde s pravděpodobností asi 0,95 (samotné pravidlo zadání 0,98), při 5 z 1 000 asi 0,60 (zadání 0,71). Překročený rozpočet zůstává v tabulce.

### Krok 5: Tři monitory v `brief-19/b19_monitor/`
Ručně psané, jen `numpy` a rozdělení ze `scipy`.
- **Data drift**, 12 pojmenovaných kanálů: 10 signálních příznaků, mix `service`, podíl nul nebo chybějících hodnot. Dvě rodiny detektorů:
    - testy na dávku: dvouvýběrový KS proti `reference` pro každý příznak a dva chí-kvadráty;
    - oboustranný CUSUM na standardizovaném průměru dávky každého příznaku (referenční hodnota 0,5). Nepřidává kanály, hlásí pod jménem svého příznaku.

    Hladina 0,003/12 = 0,00025 na test je výchozí hodnota zadání a platí pro ověření v kroku 6. Sama ale spotřebuje celý cíl 3 z 1 000 a CUSUM s limitem 5 na 10 příznacích by přidal asi 21 z 1 000. Kalibrace proto dělí cíl na půl; výchozí bod je 0,000125 na test a limit CUSUM asi 7,7 (B19-16). Monitor pojmenuje kanál s nejsilnějším signálem, tedy s největším podílem statistiky a jejího limitu (u testů podíl logaritmů p-hodnoty a hladiny).
- **Prediction drift:** chí-kvadrát na mix predikovaných tříd a KS test na `p_max`; cíl se dělí mezi oba.
- **Accuracy regression:** Bernoulliho CUSUM na označených chybách každé dávky (`pred` proti `label_observed`), v klidu na referenční chybovosti, laděný na nárůst 0,10, vyhodnocený na konci označené dávky.

### Krok 6: Co čekat, a otestovat to
Jeden kanál, nezávislé dávky:
- KS na 0,00025 při 200 proti 20 000 řádkům: síla 0,99 pro 0,5 SD, 0,44 pro 0,3 SD, 0,10 pro 0,2 SD.
- CUSUM s limitem 4: falešný poplach každých 335 dávek jednostranně, 168 oboustranně; posun o jednu standardní chybu za 8,4 dávky. Limit 5: 931, 465 a 10,4.
- Trvalý posun 0,25 SD je 3,5 standardní chyby průměru dávky: CUSUM s limitem 5,5 ho vidí asi za 2,4 dávky.
- Accuracy graf s limitem 6: falešný poplach v 0,02 kontrolních proudů; nárůst 0,20 → 0,30 do 3 označených dávek v 0,98 proudů, na 0,25 do 5 dávek jen v 0,46. Přepočtem vychází jen při vyhodnocení na konci dávky.

### Krok 7: Baseline na týchž proudech
Statický limit na průměr každé dávky (nejnižší a nejvyšší ze 100 průměrů referenčních dávek) a pravidlo „PSI nad 0,2“. Baseline se nekalibrují a jejich falešné poplachy se vykážou stejně jako u monitorů.

### Krok 8: Kalibrace jen na `control_a`
Každý limit tak, aby monitor hlásil asi 3 z 1 000 dávek. Výstup `brief-19/plan/thresholds-v1.json`.

### Krok 9: Analytický plán `brief-19/plan/analysis-plan-v1.yaml`
Obsahuje (B19-10):
- rozpočet z kroku 4, hash prahů, `taskset_sha256`, počet zkoušených konfigurací a matici očekávání;
- **estimandy:** podíl proudů s detekcí do H pro typ a monitor; falešné poplachy podle kroku 4; zpoždění v dávkách; podíl správně pojmenovaných kanálů;
- **jednotku:** proud, jeden pokus;
- **test a strany:** přesné jednostranné 95% meze (`cp_bound`), dolní pro detekci, horní pro falešné poplachy;
- **horizont H:** 5 dávek, 15 pro `gradual_ramp`. Počítají se zpracované dávky a dávka počátku má pořadí 1, i u accuracy. Do H = 5 se tam proto vejdou jen 2 označené dávky: nárůst 0,20 → 0,30 je v nich vidět v 0,87 proudů, 0,20 → 0,36 prakticky vždy (přepočet s limitem 6). Zpoždění accuracy se uvádí i v označených dávkách;
- **pravidlo zastavení:** pevný rozsah, všechny proudy se skórují jednou;
- **detekovatelný rozdíl:** injektované velikosti; 18 z 20 vylučuje pravděpodobnost detekce pod 0,72; menší posuny se netvrdí;
- **strop volání modelu:** 0.

`plan_sha256` je SHA-256 kanonického tvaru (seřazené klíče, LF). Vlastník taguje commit `plan-b19-v1`; teprve potom se skóruje `control_b` a `drift` a běží první drill. Tabulka odchylek je mimo hashovaný soubor, v `brief-19/plan/deviations.md` (**návrh**, stejně jako Brief 16). Pozdější změna je nová verze plánu a řádek v této tabulce.

| Typ | Data drift | Prediction drift | Accuracy |
|---|---|---|---|
| `covariate_shift` | očekáváno | měřeno | měřeno |
| `gradual_ramp` | očekáváno | měřeno | měřeno |
| `broken_feature` | očekáváno | měřeno | měřeno |
| `class_mix` | měřeno | očekáváno | měřeno |
| `concept_swap` | neočekáváno | neočekáváno | očekáváno |
| `unseen_class` | očekáváno | měřeno | očekáváno |

### Krok 10: Skeleton demo
`python -m b19_monitor.demo` přehraje jeden proud `covariate_shift` ze stubu a vypíše dávku poplachu a pojmenovaný kanál vedle řádku manifestu. Proudy ze splitu `drift` nečte, takže smí běžet před tagem (B19-07).

## Session B: stack, skórování, živé drilly (asi 5 h)

### Krok 11: Stack `brief-19/infra/19-monitor/`
- **Funkce** `rl-ds-monitor`, role `rl-ds-fn-monitor`, zip, Python 3.12, x86_64. **Návrh** paměť 1 024 MB (nejvýš 2 048 MB, dokud sonda neřekne víc) a timeout 300 s. Nikdy `reserved_concurrent_executions`.
- **Rozvrh** `rl-ds-monitor`: pravidlo EventBridge se `schedule_expression = "rate(15 minutes)"`, cíl funkce a `aws_lambda_permission` pro `events.amazonaws.com` omezené na ARN pravidla (B19-01). Prefix je parametr: `drill/` nyní, `inference-log/` později.
- **Přepínač** `/rl/ds/monitor/enabled`: čte se s cache nejvýš 10 s; jiná hodnota než `true` nebo nečitelný parametr znamená vypnuto. Terraform ho založí vypnutý a pozdější hodnotu ignoruje, mění ji vlastník.
- **Nejvýš 4 alarmy:** `rl-ds-monitor-data-drift`, `rl-ds-monitor-prediction-drift`, `rl-ds-monitor-accuracy`, `rl-ds-monitor-heartbeat`, nad 4 vlastními metrikami v `RL/DS` bez rozměrů. Heartbeat posílá jen zapnutý monitor, který doběhl; chybějící data alarm spustí.
- **Stav a log poplachů** v `monitor/` v bucketu `rl-ds-runs`, odděleně po `drill_run_id`. Žádný S3 event trigger. Log group spravuje Terraform s omezenou retencí.
- **Balíček:** `brief-19/tools/build_package.sh <out_dir>` postaví reprodukovatelný zip (kola cp312 manylinux x86_64, závislosti s hashi, ořez, rozbaleně nejvýš 250 MB). Nahrává ho `terraform.yml` rolí `rl-ds-ci-apply` do `packages/19-monitor/`.
- **Terraform** (B19-11): stav, verze a zámky podle interfaces §3 a stacku A4, klíč `project52/brief-19/19-monitor/terraform.tfstate`, commitnutý lock file, tagy `Project`, `Repo`, `ManagedBy`. Buckety se čtou jménem. Po každé změně `fmt -check -recursive`, `init -backend=false -lockfile=readonly`, `validate`, `test` s mock providerem. Testy hlídají nejvýš 4 alarmy, žádnou reserved concurrency, žádný Scheduler a omezení oprávnění na ARN pravidla.
- **Apply** jde přes `terraform.yml` (rozhodnutí 5). Vlastník před schválením dostane souhrn plánu (vytvořeno, změněno, zrušeno) a odhad měsíční ceny.

### Krok 12: Workflow `drift-drills.yml`
Spouští se ručně z `main`, bez prostředí GitHubu, role `rl-ds-ci-drill` přes `tools/oidc_env.sh`. Pro každý vybraný proud:
- zapíše dávky a řádky zpožděných labelů do vlastních podadresářů `drill/<drill_run_id>/` a jako poslední soupis s počtem dávek a hashi. Monitor zpracuje jen běh, který má soupis;
- čeká na výsledkový objekt v `monitor/` nejvýš 45 minut (tři spuštění pravidla), takže se vejde do relace role 3 600 s;
- porovná ho s offline logem poplachů a řádky výsledku zapíše do `drill/<drill_run_id>/result/`, kam role monitoru nesmí;
- artefakt jobu je jen kopie, protože vyprší. Do Gitu jdou řádky nástrojem Briefu 16 `pull_results.py` a pull requestem (B19-03, X-21).

Soubor je mimo `brief-19/`: před commitem zpráva session Briefu 16, souhlas vlastníka a brána (B19-14). Jako jediný smí převzít `rl-ds-ci-drill`.

### Krok 13: Skórování `brief-19/b19_score/`
Offline na `control_b` a `drift`, až po tagu. Nepotřebuje stack, může běžet, když se na apply čeká; musí být hotové před krokem 15.
- Pro každý typ a monitor: detekce do H jako k z 20 s přesnou jednostrannou dolní mezí (20 → 0,86; 19 → 0,78; 18 → 0,72); zpoždění jako medián a rozpětí, minutí cenzurovaná na H a nikdy nevypuštěná; pojmenovaný kanál k z n vedle náhodné úrovně 1 z 12. Poplach před počátkem je falešný a zůstává v tabulce; jmenovatel zůstává 20.
- **Řádky** `eval-result-v1` v `brief-19/results/<suite_id>.ndjson`:

    | Pole | `b19-control` | `b19-drift` | `b19-live` |
    |---|---|---|---|
    | `task_id` | ID proudu | ID proudu | `drill_run_id` |
    | `arm` | `data-drift`, `prediction-drift`, `accuracy`, `static-limit`, `psi` | totéž | typ drillu: `live-equals-offline`, `switch-off` |
    | `outcome`, `is_correct` | `correct` = proud bez falešného poplachu, jinak `wrong` | `correct` = detekce do H, jinak `wrong` | `correct` = shoda s offline, u `switch-off` žádný výsledkový objekt |
    | `violation` | aspoň jeden falešný poplach | falešný poplach před počátkem | `false` |

    Společně: `trial_no` 1, `source` `measured` (detektor na proudu opravdu běžel; význam podle návrhu Briefu 16, X-23), `run_id` `b19-<YYYYMMDDTHHMMSSZ>-<8 hex>`, `taskset_sha256`, `plan_sha256`, `config_hash` = hash prahů, tokeny 0, `cost_usd` nula, `latency_ms` null, `synthetic` `true`.
- **Vedlejší soubor** `brief-19/results/detail/stream-detail-v1.ndjson` (**návrh**) nese, co schéma neumí: dávku poplachu, zpoždění, cenzuru, pojmenovaný kanál a počet poplachů v proudu. Je v podadresáři, aby ho web Briefu 16 nečetl.
- **Evidence ID** podle interfaces §7: `ev:taskset:`, `ev:plan:`, `ev:run:`, `ev:drill:<drill_run_id>`.

### Krok 14: Dvě metodické tabulky, stavěné v CI
- CUSUM s limitem 5 na šumu s korelací lag-1 0,5 hlásí falešně každých 110 dávek, ne každých 931.
- Baseline odhadnutá z 2 000 řádků (10 dávek) dává falešný poplach v 0,23 kontrolních běhů o 30 dávkách proti 0,06 se známou baseline; s 20 000 řádky 0,06.

Každý podíl se tiskne i jako „k z n“ simulovaných běhů.

### Krok 15: Živé drilly
- **8 běhů:** jeden proud na typ a dva kontrolní. Dávka poplachu a kanál se musí rovnat offline výsledku. Potvrzují jen zapojení.
- **Devátý běh** až po nich, nikdy souběžně (B19-06): vlastník nastaví `/rl/ds/monitor/enabled` na jinou hodnotu než `true` a spustí jeden driftový proud. Job skončí po 45 minutách a úspěch je, že výsledkový objekt nevznikl. Historii alarmů přečte vlastník, protože `rl-ds-ci-drill` na alarmy nesmí: heartbeat přešel po vypnutí z OK do ALARM a žádný ze tří drift alarmů stav nezměnil.

### Krok 16: README
Pořadí podle pravidel: problem; decision; metric and plan before the score; baseline; counts with intervals; cost; failures; what it does not show; one run command; AI assistance. V něm:
- **tabulka 1:** typ driftu, monitor, očekáváno/měřeno, detekce do H jako k z 20 s dolní mezí, zpoždění (medián, rozpětí, cenzura), pojmenovaný kanál k z n, falešné poplachy na `control_b` jako x z 1 800 a k z 30 proudů s horní mezí. Baseline jsou řádky téže tabulky;
- **tabulka 2:** živě = offline, k z 8;
- **patička** v přesném znění ze zadání.

Žádný holý podíl; simulace „estimates“ nebo „shows“, nikdy „proves“; nikde „compliant“ ani „validated“. Každé číslo pochází z commitnutého skriptu.

### Krok 17: Závěrečné soubory
`brief-19/DECISIONS.md`, `brief-19/TALK.md`, `brief-19/validation/claims.yaml`, `brief-19/docs/adr/0001-budget-first-and-hand-written-detectors.md` (i druhé pravidlo rozpočtu a dělení cíle). Druhé ADR (**návrh** `0002-eventbridge-rule-and-drill-job.md`) zdůvodní pravidlo EventBridge a pojmenuje job s `id-token: write`.

### Úklid po drillech (B19-12)
`brief-19/tools/teardown.sh` ověří, že výsledky jsou v Gitu, a po destroy vypíše zbytky: log groups, objekty a jejich verze pod `drill/`, `monitor/` a `packages/19-monitor/`, zdroje sondy, případný anomaly model. Destroy i mazání zbytků dělá vlastník. `19-monitor` se ruší kdykoli po svých drillech, vždy před `16-base`.

## Pořadí, brány a kontroly

| Krok | Potřebuje | Hotovo, když |
|---|---|---|
| 0 **G** | agent brány v repozitáři | části projdou kontrolou Briefu 16; vlastník je dostal hned, aby se na ně v Session B nečekalo |
| 1, 2 **G** | 0 | kontrolní hodnota seedu; stejné bajty ve WSL i v CI; podmnožina odpovídá hashům |
| 3 | 1 | shoda se schématem `inference-log-v1`; hash modelu |
| 4 až 7 | 3 | detektory proti každému případu `stats-golden-v1` a proti `scipy`; čísla kroku 6 |
| 8, 9 | 4 až 7 | prahy a plán mají hash; `control_b` ani `drift` nikdo neskóroval |
| 10 | 5, stub | výpis vedle řádku manifestu |
| **Brána 1, vlastník** | 0 | bootstrap a `16-base` aplikované (B19-09), obě vlny sondy proběhly |
| **Brána 2, vlastník** | 9 | tag `plan-b19-v1` |
| 11 **G** | Brána 1 | testy Terraformu; po apply je opakovaný plan prázdný |
| 12 **G** | 11, souhlas vlastníka | přehrání uloženého logu poplachů v CI |
| 13 **G**, 14 | Brána 2 | řádky se schématem a `plan_sha256`; tabulky staví CI |
| 15 | 11, 12, 13 | 8 z 8 shod; důkaz devátého běhu |
| 16, 17 **G**, úklid | 15 | obě tabulky ze skriptů; kontrola zbytků |

**G** = před commitem běží brána `public-repo-security`; běží i před každým pushem. Důkazy z AWS se před uložením maskují (`<ACCT>`).

**Leak test** v `ci/offline.sh` (B19-25): kód ani zip monitoru neobsahují a nečtou injekční manifest, `dgp.yaml` ani `labels.ndjson`; klíče, názvy souborů, ID, soupis běhu a pole řádků pod `drill/` nejmenují typ driftu, počátek ani kanál; label se nepoužije dřív než po 3 dávkách. Každá část má i případ, který musí selhat.

## Kroky vlastníka
1. Rozhodnout zbylé Otevřené otázky, 6 až 8 před Session B. Session A žádná neblokuje.
2. Vlna 1 sondy; sloučit oprávnění; aplikovat bootstrap a `16-base` (okno vlastníka 1 v Briefu 16); vlna 2 sondy.
3. Tag `plan-b19-v1` před skórováním `control_b` a `drift`.
4. Přijmout ADR 0002 a dát souhlas s `drift-drills.yml`; schválit apply `19-monitor` v prostředí `ds`.
5. Nastavit `/rl/ds/monitor/enabled`, spustit `drift-drills.yml` pro 8 běhů, potom vypnout a spustit devátý. Uložit maskovanou historii alarmů jednoho drillu a devátého běhu.
6. Stáhnout živé řádky nástrojem `pull_results.py`.
7. Rozhodnout o pásmovém alarmu. Po drillech stack zrušit a projít kontrolu zbytků.

**Tvar příkazů pro vlastníka** (rozhodl vlastník 24. 12. 2026, převzato z `project50`, podrobně `review/nastaveni-z-project50-2026-12-24.md`, oddíl 1). Platí v plánu, README, runboocích, předávkách i v konverzaci:
- WSL bash, blok označený `bash`, víceřádkový příkaz pokračuje zpětným lomítkem; žádný PowerShell ani `cmd`;
- spouští se z kořene repozitáře (`cd /mnt/c/pokusy/project52`), cesty `/mnt/c/...`, nástroje z Windows s `.exe` (`aws.exe`, `terraform.exe`);
- profil jen na jeden příkaz, nikdy `export`: `WSLENV=AWS_PROFILE AWS_PROFILE=<profil> terraform.exe ...`;
- výstup, který se ukládá nebo předává, nenese číslo účtu, ani uvnitř ARN nebo chybové hlášky.

Profily a interpret Pythonu určuje `docs/lab-settings.md` (generátory Python ve WSL, nástroje volající AWS `python.exe` z `.venv` ve Windows).

## Omezení
- **Čas a cena:** dvě session po asi pěti hodinách. Plán asi 0,5 USD (odhad), strop 2 USD. Živá volání modelu: 0. Nic účtovaného po hodinách. Účet se zavírá 9. 5. 2027.
- **Prostředí:** Python 3.12 na x86_64, `ubuntu-24.04`, závislosti s hashi (`pip install --require-hashes --no-deps`), generátor a stavba zipu ve WSL. Příkazy pro vlastníka jen ve tvaru z [Kroků vlastníka](#kroky-vlastníka). Soubory repozitáře anglicky.
- **Nepoužívat:** Model Monitor ani data capture, EventBridge Scheduler, S3 event trigger, `GetMetricData` (vždy účtováno; čtou se objekty v `monitor/`).
- **Statistika:** délky běhu předpokládají nezávislé body, sledují se statistiky dávek nebo rezidua. Tabulka CUSUM z NIST (336 a 930) je jednostranná. Z 20 běhů se neuvádí 95. percentil zpoždění. Limity se neladí na proudech, na kterých se skóruje.
- Další pasti s čísly (PSI na malých oknech, mnoho kanálů, opakované testy, odhadnutá baseline) jsou v `BRIEF.md`, oddíl „Known pitfalls“.

## Záměrné odchylky od zadání

| Krok | Zadání | Plán | Důvod |
|---|---|---|---|
| 0, 11 | EventBridge Scheduler | pravidlo EventBridge s `aws_lambda_permission` | Scheduler potřebuje spouštěcí roli a `iam:PassRole` pro `scheduler.amazonaws.com`; interfaces §3 má jediný `iam:PassRole`, jen pro Lambdu (B19-01) |
| 0 | sonda bez pořadí, vše najednou | dvě vlny, zápisové testy po `16-base` pod `rl-ds-operator` | rozhodnutí 6 |
| 0 | vytvořit a smazat metriku | jeden datový bod | metriku smazat nelze (B19-13) |
| 0 | části jen pro `rl-ds-ci-apply` a `rl-ds-ci-plan` | navíc část pro `rl-ds-operator` | sonda, čtení alarmů a přepínač (interfaces §3, B19-05) |
| 1 | manifest: proud, typ, počátek, velikost | navíc `channel` | bez něj nejde vyhodnotit pojmenování (B19-17) |
| 4 | projde při nejvýš 10 z 1 800 | navíc nejvýš 8 z 30 proudů | jednotka je proud, ne dávka (pravidla, B19-04); je to přísnější |
| 5, 8 | 0,00025 na test vedle CUSUM | cíl rozdělený mezi testy a CUSUM | jinak monitor překročí 3 z 1 000 (B19-16); zadání zároveň chce každý limit kalibrovat |
| 9 | tag před skórováním | tag i před prvním drillem | interfaces §6 |
| 12 | řádky výsledku jako artefakt jobu | `drill/<drill_run_id>/result/` a `brief-19/results/` | artefakt vyprší (B19-03) |
| 13 | jen `results/*.ndjson` | navíc vedlejší soubor | `eval-result-v1` nemá pole pro zpoždění a kanál (B19-02) |
| cíl | „answers draft EU GMP Annex 22“ | „modelled on“ | formulace z pravidel (B19-20) |
| OPTIONAL | předpověď denních nákladů | jen se souhlasem vlastníka, `source` = `real` | skutečná data účtu ve veřejném repozitáři (B19-24) |

## SHOULD a OPTIONAL
Jen ze zbylého času, podle zadání.
- **SHOULD:** CloudWatch anomaly detection band na jedné metrice jako spravovaná baseline na týchž drillech (3 alarmové metriky, trénink dny, jen po rozhodnutí vlastníka); tatáž funkce na živém `inference-log/dt=<day>/` Briefu 17; pojmenování kanálu jako pořadí, top 1 a top 3 vedle náhodné úrovně; detektory `river` (ADWIN, Page-Hinkley) jako offline baseline.
- **OPTIONAL:** RCAEval RE1-OB (CC BY 4.0, 31 MB), připnutá verze a checksum, mimo Git i povinnou kontrolu, zpoždění proti `inject_time`, záznam v `DATA-LICENCES.md`; předpověď denních nákladů (sezónní naivní proti AutoETS, rolling origin, chyba škálovaná sezónní naivní, pokrytí jako k z n; při 21 až 42 bodech říct, že měsíční vzor vidět nejde).

## Rizika
- Kalibrace na 3 z 1 000 stojí na asi 5 poplaších z 1 800 dávek, limity budou nepřesné. Neúspěch na `control_b` je možný výsledek a prahy se po něm neladí.
- `16-base` nebo sonda se zpozdí: krok 11 čeká, kroky 13 a 14 běží.
- `labsim.core` nebo `stats-golden-v1` není včas: vlastní generátor a případ z interfaces §5, přepnutí později.

## Předávky
**Odevzdává Brief 19**
- Briefu 16: `brief-19/ci/offline.sh`, `brief-19/bootstrap/`, `brief-19/probe.yaml`, `brief-19/infra/19-monitor/`, `brief-19/tools/build_package.sh`, `brief-19/results/*.ndjson`, `brief-19/validation/claims.yaml` a zprávu o `drift-drills.yml`.
- Všem: zmrazenou sadu `stream-v1`.

**Potřebuje od Briefu 16**
1. Trust a role `rl-ds-ci-drill` a `rl-ds-fn-monitor` a tři části v bootstrapu; `16-base` před krokem 11.
2. Schémata v `brief-16/contracts/`, `stats-golden-v1.json`, `labsim.core` na připnutém commitu.
3. `terraform.yml` s krokem build a nahráním zipu, společný job s Terraform testy, `tools/oidc_env.sh`, maskovací nástroj.
4. `pull_results.py`; prefix `drill/` s ním plán Briefu 16 už počítá, řádky leží v `drill/<drill_run_id>/result/`.
5. Potvrzení mapování v kroku 13 (`arm` u drillu, `source` = `measured`) a rozložení `data/` v kroku 2.

**Potřebuje od Briefu 17**
- `brief-17/handover/inference-log-sample-v1.ndjson` pro kontrolu tvaru; MUST část neblokuje. Živý prefix jen pro SHOULD.

## Hotovo, když
- [ ] CI je zelené bez AWS: detektory proti golden případům a `scipy`, přestavěná podmnožina odpovídá hashům, leak test, přehrání commitnutého logu poplachů.
- [ ] Tag `plan-b19-v1` je starší než první skórování `control_b` a `drift` i než první drill; každý řádek výsledků nese `plan_sha256`.
- [ ] Každý monitor je uveden jako x z 1 800 kontrolních dávek a jako k z 30 proudů, obojí s přesnou horní mezí; překročený rozpočet zůstává v tabulce.
- [ ] Každý typ a monitor je uveden jako k z 20 s mezí, zpoždění jako medián a rozpětí, minutí cenzurovaná. Každá buňka „očekáváno“ pod 18 z 20 je vypsaná jako selhání.
- [ ] Řádek `concept_swap` ukazuje změřený počet vstupních monitorů vedle accuracy monitoru.
- [ ] Obě metodické tabulky staví CI.
- [ ] Živě: 8 z 8 běhů dává offline dávku poplachu i kanál; s vypnutým přepínačem není žádný drift alarm a heartbeat alarm se spustí.
- [ ] Stack má nejvýš 4 alarmy a nic účtovaného po hodinách; `rl-ds-budget` ukazuje 0 volání modelu.
- [ ] Navíc proti zadání: testy Terraformu prošly, stack je zrušený a každý zbytek je vypsaný s důvodem.
- [ ] Vlastník umí odpovědět na pět otázek z oddílu „Understanding check“.

## Otevřené otázky
Session A žádná neblokuje. Seřazené podle toho, co blokují. Výchozí volba není rozhodnutí. Čísla uzavřených otázek se znovu nepoužívají.

### Před Bránou 1 a Session B
6. **Souhlas s `drift-drills.yml`** jako změnou mimo `brief-19/` a přijetí ADR 0002. `docs/lab-settings.md` povoluje `id-token: write` jen v jobu, který jmenuje přijaté ADR. **Výchozí volba:** obojí ano. **Rozhodnuto 2026-12-26:** obojí ano.
8. **Názvy mimo interfaces:** `b19-standin` a jména souborů v `results/detail/`. `deviations.md`, `results/detail/`, tvar suite a `rl-ds-probe-<name>` už jsou v interfaces 1.2. **Výchozí volba:** schválit najednou.

### Může počkat
9. **Pásmový alarm** (rozhodnutí 22, B19-23). Pevných alarmů je 7, pásmo se počítá za 3, tedy přesně 10 zdarma. Trénink až 2 týdny se bije se zrušením stacku po drillech. **Výchozí volba:** nezavádět.

### Uzavřené
| Otázka | Odpověď |
|---|---|
| 7: tvar `drill_run_id` | `dr-<YYYYMMDDTHHMMSSZ>-<8 hex>`, interfaces 1.2 §6 |
| 10: řádky `stream-v1` mimo Git | zapsáno v interfaces 1.2 §4; přestavbu dělá `ci/heavy.sh` |
| 1: platnost `docs/lab-settings.md` | schválil vlastník 24. 12. 2026; u nastavení má přednost před plánem |
| 2: agent brány | `.claude/agents/public-repo-security.md` je v repozitáři od prvního commitu `200e0a6` |
| 3, rozhodnutí 24: délka drift proudů | 60 dávek, rozhodl vlastník 24. 12. 2026; celkem 2,18 milionu řádků, nejpozdější počátek 40 s H = 15 skončí v dávce 54 |
| 4: číselné ID repozitáře `project52` | zapsané v `docs/lab-settings.md` i s prefixem subjektu pro trust policy |
| 5: předání role v sondě | `iam:PassRole` mají `rl-ds-ci-apply` a `rl-ds-operator`, jen pro `rl-ds-fn-*` a Lambdu; rozhodl vlastník 24. 12. 2026, zapsáno v `brief-16/PLAN.md`, oddíl „Uzavřené“ |
| rozhodnutí 26: zpožděné labely jako vstup | uzavřeno zadáním a interfaces §5, viz krok 3 |

## Otevřené nálezy z kontrol 2026-12-26 (zapsané, neopravené)

Vlastník ukončil kontroly a přešel k nasazení. Opravené chyby jsou v Gitu, zbytek je zde. Stav některých bodů doplněn 27. 12. 2026.

- Sonda `p5-lambda-package` je **neověřená**: handler a skript vznikly (`87a4679`), ve vlně 2 skončila na `NoSuchKey`, protože zip nebyl nahraný. Roli `rl-ds-operator` teď vlastník nemůže převzít. Paměť a timeout funkce zůstávají neověřené.
- Stack `19-monitor` nejde zrušit přes `terraform.yml` (rozhodnutí D).
- CI job `heavy` potřebuje `fetch-depth: 0` a tagy, jinak `score --verify` selže (soubor Briefu 16).
- Devátý drill: běh zůstává zpracovatelný 3 hodiny, dřívější zapnutí přepínače ho zpracuje.
- Vypnutí nebo pád mezi metrikou a `result.json` může metriky poslat dvakrát. Prověřeno a ponecháno jako přijaté doručení „alespoň jednou“: výsledek drillu to změnit nemůže (`tools/drill.py` porovnává jen `result.json` a `alerts.ndjson`), ovlivnit to může jen časování nebo historii alarmů a oprava se zápisem předem by při pádu metriky ztratila. `b19_monitor/handler.py` se neměnil.
- Úplná kontrola zmrazené sady z `/mnt/c` trvá asi 1 615 s; data se čtou dvakrát. Podmnožina v CI nezachytí změnu generátoru, která se dotkne jen ostatních proudů (to pokrývá `ci/heavy.sh`).
- Vyřešeno: nejpomalejší testy zrychleny bez změny případů a kontrol (`test_scorer`, `test_detectors`, `test_demo`, `test_stream_set`, `test_leak`).
- Vyřešeno: `claims_check` u C19-05 žádá, aby řádky výsledků byly novější než tag v záznamu `validation/plan-tag-v1.json` a nesly hash plánu; záznam CI zapisuje `tools/ci_run.py`. Zelenost zaznamenaného běhu `claims_check` nekontroluje.
- Vyřešeno: `TALK.md` uvádí všechny tři obrázky z `b19_score/figures.py` a session Briefu 19 je 26. 12. 2026 prohlédla v prohlížeči (hlášení session, v Gitu o prohlídce záznam není). Kontrola vlastníka zapsaná není.
- Plán říká u `named_channel` bez meze, tabulka tiskne popisnou dolní mez.
- `check_clean_tree` nezahrnuje `contracts/` a `requirements.txt`.


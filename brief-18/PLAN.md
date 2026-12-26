# Brief 18: Selektivní automatizace s certifikovanou mezí chyby – plán realizace

Stav: hotovo (revizi srovnanou s originály a se schváleným `docs/lab-settings.md` schválil vlastník 24. 12. 2026 a rozhodl otázky 4 až 8, 14 a 16; otázky 9, 11, 12, 19 a 20 Session A neblokují a čekají na něj)

Podklady: zadání je `brief-18/BRIEF.md` (originál, nemění se). Pravidla jsou v `CLAUDE.md`, názvy a schémata v `ds-interfaces-v1.md` (dál „interfaces“), verze, limity a testy sondy v `reference-ds-stack.md` (dál „stack“). `docs/lab-settings.md` (dál „lab-settings“) schválil vlastník 24. 12. 2026: u nastavení má přednost před plánem, u jmen platí interfaces. Rozhodnutí vlastníka 1 až 8 a očíslované nerozhodnuté body jsou v `review/rozhodnuti-vlastnika-2026-12-24.md`. Nálezy B18-01 až B18-25 jsou z `review/konzistence-2026-12-24.md`; čísla řádků v ní platí pro starší znění plánu. Tvar příkazů pro vlastníka a porovnání nastavení s `project50` jsou v `review/nastaveni-z-project50-2026-12-24.md`.

## Stav realizace (25. 12. 2026)
Na slovo vlastníka v této session (25. 12. 2026) je offline část všech kroků napsaná v `brief-18/`. Nic neběželo v AWS ani na GitHubu, žádné živé volání, tag ani push. Výsledky (`results/`) neexistují a všechna tvrzení ve `validation/claims.yaml` jsou „not met“. Věta „Realizace: žádný kód“ v Rozsahu platí jen pro tento dokument jako plán.

**Zjištění z realizace proti plánu**
- Demo na stubu vypíše „nic certifikováno“: stub má 60 úloh, první cut-off jich pustí jen asi 10 z 36, ne aspoň 29 (krok 1 to chce na zlatých úlohách skutečné sady).
- Pátý řádek plánovací tabulky (200 úloh) vyšel 0,427 / 0,319, zadání má 0,45 / 0,29; příčina není známá. Naivní ladění se zlatými cut-offy poruší cíl v 0,24 (200 úloh) a 0,095 (800), ne 0,22 a 0,05.
- Falešný poplach CUSUM vyšel 0,0549 (krok D2 čeká 0,057 ± 0,01).
- Replay v kroku 16 se odhaduje na 80 až 100 minut proti 60; skript po 50 minutách nezačne další stream a stejným příkazem naváže.
- Všech 40 streamů sdílí tytéž úlohy, meze drillu proto neplatí pro nové úlohy.
- Labely splitu `test` sady `triage-llm-v1` čtou Briefy 16 a 17 už před tagem; ochrana tagem pro ně platí jen uvnitř Briefu 18.
- `terraform destroy` stacku `18-decide` dělá vlastník lokálně: základ `rl-ds-ci-apply` zakazuje `DeleteTable` a mazání holdout bucketu.
- Test odepřeného čtení pod operátorem sám neprokazuje bucket policy (Deny může hlásit jeho role). Test pod apply rolí tělo objektu zahodí a hlásí jen povoleno nebo odepřeno.

**Čeká na vlastníka**
- Před tagem `plan-b18-v1`: prompt a teplota 0,7, mez kouřového běhu 36 čitelných ze 40, tempo a dávky replaye.
- Otevřené otázky 9, 11, 12, 19 a 20.
- Nově: pád skórování po zápisu počítadla (návrh: neopakovat, „not met“); smí-li operátor mazat verze objektu s labely a zapisovat `/rl/ds/cascade/mode` (zatím ani jedno); zkopírování `handover/holdout-score.yml` do `.github/workflows/`; přijetí ADR 0001 a 0002.

**Čeká na jiné sessions**
- Brief 16: zmrazené `triage-v1` (se splitem holdout a `holdout_labels_sha256`) a `triage-llm-v1`, `tools/oidc_env.sh --claims-only`, `bootstrap/rules.py` s číslicemi ve jménu sondy, `PROBE_ARN` pro operátora.
- Brief 17: `golden-ids-v1.txt` a `predictions-v1.ndjson`.

## Stav k nasazení (26. 12. 2026)
Brief 16 mezitím commitnul sdílenou část. Zmrazená `triage-v1` ale nemá split holdout ani `holdout_labels_sha256`. Bez AWS je ověřeno: `ci/offline.sh` z čistého klonu (613 prošlo, 3 přeskočeny; na commitu bez dnešních změn plánu), stack `18-decide` proti `terraform.yml`, `evals/` proti `evals-live.yml`, rozhraní proti schématům.

**Před tagem plánu**
- Vlastník vygeneruje holdout sady `triage-v1`; potom se doplní `tasksets.main.*`. Musí to být i před předpověďmi Briefu 17.
- Plán: golden list (Brief 17) a dvě schválení: prompt (`llm.owner_approval`) a replay
  (`drill.replay.owner_approval`: dávka 10 úloh za 1 s a úvodní dávka). Teplotu 0,7 a mez kouřového běhu 36 ze 40
  vlastník schválil 26. 12. 2026, tempo replaye také; úvodní dávku zatím ne.

**Před kopií `holdout-score.yml` do `.github/workflows/`** (obojí Brief 16, poslána zpráva)
- `tools/oidc_env.sh` neumí `--claims-only`; bez něj výchozí režim `claims` skončí kódem 2.
- Guard `permissions` chce v ADR 0002 řádek `holdout-score.yml` / `score`; přijímá vlastník.

**K dohodě s Briefem 17**
- Jeho plán dovoluje později doplnit do `predictions-v1.ndjson` řádky LLM; Brief 18 připíná SHA-256 celého souboru, takže by certifikát selhal.
- Golden list commitnout už v jeho kroku 12; po nácviku `alias#live` musí mít `state` = `live`.
- Není určeno `model_id` ramene `majority`, `artefact_sha256` u `rules` a `majority` ani kdo předá predikce do `handover/`.

**Drobnosti, nic neblokují**
- V `brief-16/contracts/README.md` chybí mapování `b18-drill` a `b18-certificate`.
- Sonda zkouší pomocný bucket a jen `GetObject`, ne skutečnou bucket policy holdoutu. Čtení pod `rl-ds-ci-apply` nemá job (B18-C4).
- Obrázek k driftu neukazuje průběh CUSUM, protože `ops/replay.py` ho neukládá.

## Cíl
Rozplánovat realizaci Briefu 18 do dvou sessions tak, aby bylo předem dané pořadí kroků, kdo který krok dělá (session, nebo vlastník), na čem krok závisí a čím se ověří. Plán má také předem ukázat, kde se od zadání odchyluje a proč, a co zadání ani reference nerozhodují.

## Pro koho
- Session, která bude Brief 18 realizovat: potřebuje pořadí kroků, časový rozpočet a kontrolu u každého kroku.
- Vlastník: dělá kroky s oprávněními (apply, destroy, sonda, tag plánu, nahrání labelů holdoutu, spuštění workflow, schválení, replay, push) a potřebuje vědět, kdy na něj session čeká.
- Sessions Briefů 16 a 17: potřebují vědět, co od nich Brief 18 čeká a kdy.

## Rozsah
### Součástí je
- Kroky 0 až 18 ze zadání v pořadí, ve kterém se provedou, s odhadem času a ověřením.
- Doplněné kroky D1 až D5, které zadání nemá a pravidla série je chtějí.
- Podmínky živého běhu, kroky vlastníka, pořadí, které se nesmí otočit, a tabulka odchylek od zadání.
- Přiřazení akceptačních kontrol ke krokům, rizika a otevřené otázky.

### Součástí není
- Realizace: žádný kód, infrastruktura ani živá volání.
- Body SHOULD a OPTIONAL ze zadání (rozhodl vlastník 24. 12. 2026, otázka 4). Zadání jich má šest: druhý cíl X = 0,05, log-pravděpodobnosti jiného modelu v Regionu jako skóre, contextual grounding score, datové události CloudTrail na holdout bucketu, konformní množiny s MAPIE a Venn-Abersovy intervaly.
- Vše, co zadání samo vylučuje: certifikát pro LLM větev, záruky po úlohách nebo po třídách poruch, učený kombinátor skóre, UI pro lidskou frontu, přetrénování po drillu.

## Plán

### Číslování kroků
Kroky nesou čísla ze zadání: 0 až 9 je Session A, 10 až 18 Session B. Dřívější označení A0 až A9 a B0 až B8 už neplatí. Kroky, které zadání nemá, jsou D1 až D5.

| Krok plánu | Co to je | Dřívější označení |
|---|---|---|
| D1 | první den: referenční soubory, kostra, minimální `ci/offline.sh`, stub (v zadání „Day-one inputs“) | A0, A2 |
| 0 až 9 | kroky zadání pro Session A | A1, A3 až A6, A8 |
| D2 | CUSUM a generátor streamů offline; část kroku 16 přesunutá do Session A | A7 |
| D3 | `run_live.sh llm-samples`; část kroku 13 přesunutá do Session A | A7 |
| D4 | bezpečnostní brána před pushem a pull request Session A | A9 |
| 11, 12, 13, 10, 14 až 18 | kroky zadání pro Session B; krok 10 je záměrně až za krokem 13 | B0 až B7 |
| D5 | úklid stacku | B8 |

Časy jsou můj odhad. Session A vychází na 360 a Session B na 355 minut, tedy asi o hodinu víc než „zhruba pět hodin“ ze zadání. Vlastník to 24. 12. 2026 přijal (otázka 14).

**Bezpečnostní brána.** `public-repo-security` běží před každým pushem a před commitem cest, které vyjmenovává oddíl „Security gate“ v `CLAUDE.md` (platí jeho seznam). V tabulkách je to slovo „brána“; počítám asi 5 minut na běh. BLOCK zastaví commit, WARN chce souhlas vlastníka. Důkazy z AWS se před uložením maskují (`<ACCT>`).

### Před Session A
1. Rozhodnutí vlastníka k bodům 13 až 18 (otázky 4 až 8 a 14) a ke jménu pomocného bucketu sondy (otázka 16): hotovo 24. 12. 2026.
2. Session Briefu 16 zveřejnila kontrakt volání a náhradu modulu fronty bez AWS (vstupy prvního dne v jejím plánu, dřív krok A1); bez nich nejde napsat D3.

### Session A: offline (procedura, simulace, rozhodovací funkce, plán)

| Krok | Co vznikne | Čím se ověří | Min |
|---|---|---|---|
| D1 | Přečtené `CLAUDE.md`, `docs/lab-settings.md`, interfaces a stack. Kostra `brief-18/`, minimální `brief-18/ci/offline.sh` hned první den. Stub v `brief-18/fixtures/stub/`: 60 triage a 20 LLM případů podle seed rule a náhradní logistický model, který píše řádky `predictions-v1` | `offline.sh` běží z `brief-18/` na `ubuntu-24.04` s Pythonem 3.12, bez AWS, `boto3`, tajemství a proměnných `AWS_*`; validuje každou fixture proti schématu a kontroluje připnuté hashe sad. Kontrolní hodnota seed rule z interfaces sedí. Brána | 45 |
| 0 | `brief-18/probe.yaml` (oddíl Sonda). `bootstrap/roles.yaml` a `bootstrap/policies/`: šablony nových rolí `rl-ds-ci-holdout.json.tftpl`, `rl-ds-fn-decide.json.tftpl`, `rl-ds-fn-audit.json.tftpl` a části `rl-ds-ci-apply.brief-18.json.tftpl`, `rl-ds-ci-plan.brief-18.json.tftpl`, `rl-ds-operator.brief-18.json.tftpl` (nahrát jeden objekt s labely holdoutu, volat `rl-ds-decide`, práva pro test sondy jen na bucketu `rl-ds-probe-b18-<account>-eu-north-1`, jehož jméno se skládá z proměnných `account_id` a `region`). Jediný výrok `iam:PassRole` drží bootstrap Briefu 16 pro `rl-ds-ci-apply` a `rl-ds-operator` (jen role `rl-ds-fn-*`, jen pro Lambdu); část Briefu 18 povolí vytvoření funkcí `rl-ds-decide` a `rl-ds-audit` přesným jménem. Zpráva session Briefu 16: `holdout-score.yml` je workflow Briefu 18 a jediný soubor, který smí převzít `rl-ds-ci-holdout` | Golden soubor ke každé šabloně. Části mají jen Allow, přesná jména zdrojů, žádné `rl-ds-*` ani `iam:PassRole` a každá má nejvýš 6 144 znaků. Trust `rl-ds-ci-holdout`: jen `StringEquals`, jeden výrok na subjekt, `aud = sts.amazonaws.com`, subjekt `environment:ds-holdout` s číselnými ID, `job_workflow_ref` připnutý na `holdout-score.yml` na `refs/heads/main` a `ref = refs/heads/main`; relace nejvýš 3 600 s. `s3:GetObject` na holdout bucket nedává žádná role kromě `rl-ds-ci-holdout`. Zákaz čtení se tady netestuje: Deny je v bucket policy stacku (krok 10) a naživo se ověří v kroku 14. Brána | 50 |
| 1 | Skóre modelové větve: s = p_max + 1, když pravidla jmenují stejnou třídu jako model, jinak s = p_max. Pravidlo šesti cut-offů od přísného po volný, počítané jen ze skóre 200 zlatých úloh bez labelů tak, aby prošlo asi 0,20, 0,35, 0,50, 0,65, 0,80 a 0,95 z nich. Hodnoty vzniknou až v kroku 11 | Testy na stubu: výpočet nemá žádný vstup s labely a při opakování dá stejné hodnoty; první cut-off propustí aspoň 29 úloh | 10 |
| 2 | Definice chyby: automatizované rozhodnutí je chybné, když se třída liší od `label_observed` nebo je úloha `ambiguous`; s pokusy je úloha chybná, je-li chybný kterýkoli pokus | Jednotka je úloha: test selže na intervalu přes slité pokusy a na řádcích pokusů bez klíče úlohy | 10 |
| 3 | `brief-18/b18_certify/`: vlastní pomocné funkce `binom_cdf`, `cp_bound`, `cp_interval` a `mcnemar_exact_p` (asi 20 řádků, bez importu `evalstats`) a procedura: pro cut-off j v pořadí p_j = P(Bin(m_j, X) ≤ k_j), přijímat, dokud p_j ≤ delta, skončit u prvního neúspěchu. X = 0,10, delta = 0,05 | Případ `cp-0-30` z interfaces (`cp_interval`, 0 z 30 dává 0,0 až 0,1157) a fakta ze zadání: 29 (resp. 59) rozhodnutí bez chyby jako minimum pro 0,10 (resp. 0,05); při 200, 500 a 800 rozhodnutích certifikuje nejvýš 12, 38 a 65 chyb. Když neprojde první cut-off, výsledek je „nic certifikováno, eskalovat vše“ | 40 |
| 4 | `brief-18/sim/`: 10 000 simulovaných kalibrací na scénář s pevným seedem; skóre N(d,1) pro správné a N(0,1) pro chybné odpovědi, d = √2·z(AUROC) | Podíl běhů, kde má zvolený cut-off pravou chybu nad X, je nejvýš delta (při 200 úlohách kolem 0,005). Metoda, která musí selhat: naivní ladění poruší cíl asi v 0,22 běhů při 200 úlohách a v 0,05 při 800. Pozitivní kontrola: scénář 0,85 / 0,85 s 800 úlohami certifikovat musí. Scénář 0,70 / 0,73 s 200 úlohami necertifikuje nic asi v 0,98 běhů (očekávání kroku 13). Rozpor na holdoutu nastane v méně než 0,01 běhů (pravidlo kroku 15). Všech 10 000 běhů na scénář běží v povinném checku (rozhodnutí vlastníka z 24. 12. 2026: mimo něj je jen plná mřížka Briefu 16 a čtyři útoky Briefu 20), proto je simulace vektorizovaná a má zapsaný časový limit. Kdyby se do něj nevešla, počet běhů se nesnižuje a vzniká nová otázka pro vlastníka | 50 |
| 5 | Plánovací tabulka v `brief-18/README.md` před jakýmkoli výsledkem, generovaná commitnutým skriptem | Pět řádků ze zadání vyjde v zapsané toleranci; tabulka jmenuje zdroj `sim` | 10 |
| 6 | Kalibrační report na stubu, popis a ne brána: tabulka spolehlivosti s přesným intervalem na bin (`cp_interval`), Brierovo skóre s bootstrapem přes úlohy, křivka risk-coverage | U každého ECE je vytištěná hodnota dokonale kalibrovaného modelu: 0,022 při 1 000 úlohách, 0,050 při 200 a 0,070 při 100 | 20 |
| 7 | `brief-18/b18_decide/`: na vstupu řádek úlohy a její predikce, na výstupu `decision` (`automate` nebo `escalate`), odpověď, skóre a `policy_sha256`. `brief-18/policy/policy-v1.json`: cut-off, X, delta, `taskset_sha256`, `artefact_sha256` modelu a `plan_sha256`. Režim z `/rl/ds/cascade/mode` s cache nejvýš 10 sekund. Leak test v `ci/offline.sh` | Jiná hodnota než `certified`, nečitelný parametr nebo jiný digest modelu znamená „eskalovat vše“. Záznam rozhodnutí nese `policy_sha256`, `plan_sha256`, `taskset_sha256` a digest modelu. Leak test: funkce nedostane ani neotevře labely, `dgp.yaml`, manifest drillu ani holdout; žádný klíč, název souboru, ID ani prompt nejmenuje label nebo třídu; v Gitu není soubor s labely holdoutu. Pozitivní kontrola: podstrčený label test shodí. Brána | 40 |
| D2 | Bernoulliho CUSUM (v kontrole 0,10, laděný na 0,25, limit 6) a generátor 40 streamů jako offline moduly, zatím na stubu | Konvence S = max(0, S + ln LR), alarm při S ≥ 6; 20 000 běhů s pevným seedem: falešný poplach v 500 auditech 0,057 ± 0,01 při chybovosti 0,10 a nejvýš 0,005 při 0,07; medián zpoždění 51 ± 3 při 0,25 a 35 ± 3 při 0,30. README tiskne naše číslo vedle čísla ze zadání. Metoda, která musí selhat: graf v kontrole na 0,05 s limitem 4 hlásí poplach i při chybovosti 0,07 | 15 |
| D3 | `brief-18/evals/run_live.sh llm-samples [--resume <run_id>]`, suite `b18-llm-samples`: 4 vzorky na úlohu na splitech `calibration` a `test` sady `triage-llm-v1` (200 + 200 úloh, 1 600 volání). Skript dodá úlohy, prompt a vyhodnocení odpovědi; Bedrock volá jen sdílený modul fronty Briefu 16 | Ověřovací případy kontraktu volání projdou v `offline.sh` proti náhradě bez `boto3`: ztracený lease, volání nad strop, resume bez opakování, jiný `plan_sha256`, kód 75. Běh nasucho na stubu proti nahraným odpovědím; každý řádek nese `plan_sha256`. Brána | 20 |
| 8 | `brief-18/plan/analysis-plan-v1.yaml` s úplným obsahem (níže); `plan_sha256` je SHA-256 kanonického tvaru (seřazené klíče, LF) | Plán obsahuje každou položku ze seznamu „Obsah analytického plánu“; X a delta jsou zapsané čísly | 30 |
| 9 | Demo na kostře | `python -m b18_decide.demo brief-18/fixtures/stub/` vytiskne certifikát na stubu (automatizováno m z n, chyby k z m, mez, hash politiky) a tři rozhodnutí | 10 |
| D4 | Pull request Session A | CI zelené; brána před pushem bez nálezu; push jen na pokyn vlastníka | 10 |

### Obsah analytického plánu (krok 8)
Zadání chce v plánu estimand, jednotku, skóre, cut-offy, X, delta, definici chyby, auditní graf, drill a strop volání. `CLAUDE.md` přidává test a jeho strany, pravidlo zastavení a detekovatelný rozdíl. Vlastník plán taguje jako `plan-b18-v1` před prvním živým voláním, takže musí být úplný na konci Session A.

- **Estimand:** podíl chyb mezi automatizovanými rozhodnutími při zvolené politice, na úlohách zaměnitelných s kalibrační sadou.
- **Jednotka:** úloha, nikdy pokus ani vzorek.
- **Skóre a pravidlo cut-offů:** podle kroku 1, s definicí kvantilu a zacházení se shodami, aby byl výpočet mechanický.
- **Test a strany:** přesný binomický, jednostranný; H0: chybovost je aspoň X; cut-offy v pevném pořadí. X = 0,10, delta = 0,05. Uváděná mez je přesná jednostranná 95% horní mez (`cp_bound`).
- **Pravidlo zastavení:** první neúspěch postup ukončí a platí poslední přijatý cut-off. Na kalibrační data se hledí jednou. Živý běh má pevný rozsah 1 600 volání a podle výsledků se neprodlužuje ani nezkracuje.
- **Detekovatelný rozdíl (přepočet):** s pravděpodobností 0,80 se X = 0,10 certifikuje, když je pravá chybovost nejvýš 0,050, 0,068 a 0,074 při 200, 500 a 800 automatizovaných rozhodnutích. Rozpor na holdoutu se s pravděpodobností 0,80 pozná při pravé chybovosti 0,141 (400 rozhodnutí) a 0,129 (770 rozhodnutí).
- **Definice chyby:** podle kroku 2.
- **Co tag chrání:** 800 nezlatých kalibračních labelů `triage-v1` a labely splitů `calibration` a `test` sady `triage-llm-v1`. Brief 17 před tagem čte jen labely 200 zlatých úloh a písemně to potvrdí (rozhodnuto, otázka 8).
- **LLM větev:** skóre je počet vzorků shodných s prvním (0 až 3). Čtyři cut-offy v pevném pořadí: skóre 3, aspoň 2, aspoň 1, aspoň 0; stejné X a delta. Chyba podle kroku 2: úloha je chybná, je-li chybný kterýkoli ze čtyř vzorků (rozhodnuto, otázka 5). Větev je jen popis.
- **Holdout:** jedno čtení na artefakt; certifikát je vyvrácen, když je přesná jednostranná dolní mez nad X.
- **Auditní graf:** audit náhodné poloviny automatizovaných rozhodnutí se seedem; CUSUM podle D2. Že limit 6 je v jednotkách přirozeného logaritmu věrohodnostního poměru, je předpoklad.
- **Drill:** 20 drillových a 20 kontrolních streamů, každý 1 000 úloh splitu `test` sady `triage-v1` v seedovaném pořadí; v drillovém streamu se po úloze 500 zamění labely `error_burst` a `latency_regression`. Na začátku každého streamu `rl-ds-audit` sám vrátí režim na `certified` a vynuluje CUSUM; labely auditovaných rozhodnutí má jen ve svém balíku a `rl-ds-decide` je nedostane (rozhodnuto, otázka 6). Vyjde-li „nic certifikováno“, drill proběhne s nejpřísnějším cut-offem označeným jako necertifikovaná politika a README to řekne (rozhodnuto, otázka 7).
- **Baseline a kontroly:** ramena `rules` a `majority`, náhodný odklad při stejném automatizovaném podílu, naivní ladění jako metoda, která musí selhat, pozitivní kontroly z kroků 4 a 7.
- **Strop volání:** 2 000 včetně kouřových. **Tag:** `plan-b18-v1`.

### Sonda
Rozhodnutí vlastníka 6 a 7: vlna 1 jsou jen čtecí volání před bootstrapem, vlna 2 testy, které vytvářejí a mažou, pod `rl-ds-operator` po `16-base`; volání modelu jdou přes suite `b16-probe` ve frontě. Brief 18 do vlny 1 nic nepřidává. Každá položka v `brief-18/probe.yaml` má službu, operaci, parametry a význam „go“ a označení, když zapisuje nebo něco stojí. Sondu spouští jen vlastník nástrojem `brief-16/tools/probe_ds.py`. Jména zkušebních prostředků sondy patří do nové verze interfaces, jejíž návrh sepisuje session Briefu 16 (její otázka 4).

| Položka kroku 0 ze zadání | Test stacku A3 | Kdy a kdo |
|---|---|---|
| Bucket policy, která odpírá `GetObject` všem kromě jedné role (vytvořit, otestovat, smazat) | vlastní test Briefu 18 | Vlna 2. Zapisuje. „Go“: operátor objekt nahraje, ale nepřečte. Funkci nevytváří, takže `iam:PassRole` nepotřebuje. Pomocný bucket je `rl-ds-probe-b18-<account>-eu-north-1` a část operátora dává práva jen na něj: vytvořit, nastavit politiku, nahrát, zkusit přečíst, smazat (schválil vlastník 24. 12. 2026, otázka 16) |
| Podmíněný zápis do DynamoDB | test 4 | Vlna 2. Podle tabulky sondy v `brief-16/PLAN.md` ho vede Brief 16 a běží jednou; položka v mém `probe.yaml` na něj odkáže |
| Claims tokenu z prostředí `ds-holdout` | test 7 | Test 7 vede brief, kterému workflow patří, tedy Brief 18. Až je `holdout-score.yml` na `main` (krok 14): první spuštění jen vypíše claims nástrojem `tools/oidc_env.sh`, nepřebírá roli a nečte labely |
| Požadavek Nova Lite nemá pole pro log-pravděpodobnosti | test 6 | Běží v suite `b16-probe` Briefu 16, ne z `brief-18/probe.yaml`. Brief 18 v kroku 11 přečte uloženou fixture a výsledek zapíše |

### Podmínky živého běhu
Běh `b18-llm-samples` se nesmí spustit, dokud neplatí všechno:

1. Bootstrap je aplikovaný včetně částí Briefu 18 a stack `16-base` také; existuje fronta `evals-live.yml`, role `rl-ds-ci-eval` a tabulky `rl-ds-locks` a `rl-ds-budget`. Podle `brief-16/PLAN.md` vzniká stack (jeho krok 11) i fronta se sdíleným modulem (jeho krok 12) v Session A Briefu 16; v „Okně vlastníka 1“ vlastník aplikuje bootstrap a `16-base` a oznámí ostatním sessions, že role, `16-base` a fronta existují.
2. `triage-llm-v1` je zmrazená (Okno vlastníka 2 Briefu 16) a její hash je připnutý v commitu, ze kterého běh poběží. Zmrazí-li ji Brief 16 až po mé Session A, je připnutí krátký mezikrok session (commit, brána, pull request).
3. Sdílený modul fronty je k dispozici na připnutém commitu a `run_live.sh` s ním prošel nasucho.
4. Tag `plan-b18-v1` existuje a je starší než první živé volání včetně kouřového.
5. Role `rl-ds-ci-eval` má relaci 21 600 s (lab-settings, rozhodnutí vlastníka z 24. 12. 2026), takže běh na asi 200 minut projde jedním jobem s limitem 300 minut. Skutečnou délku relace přečte první běh `b16-probe`; `--resume` zůstává pro kód 75.
6. V daný čas běží jen jeden běh a nikdy vedle fronty `project51`. Začít smí brief s otagovaným plánem a suitou, která prošla nasucho; při shodě je pořadí 16, 17, 18, 20 (rozhodl vlastník 24. 12. 2026, otázka 15).

### Příkazy pro vlastníka
Vlastník 24. 12. 2026 rozhodl, že nastavení AWS, GitHubu a Terraformu se přebírá z `project50` a příkazy se píšou pro bash. Porovnání je v `review/nastaveni-z-project50-2026-12-24.md`. Nastavení z jeho oddílu 2 v `project52` už platí přes `CLAUDE.md`, lab-settings a `.claude/settings.json` a tento plán s nimi v rozporu není. Kde `project50` říká něco jiného než `CLAUDE.md`, platí `CLAUDE.md` (oddíl 4).

Každý příkaz, který má spustit vlastník, má tvar z oddílu 1 toho souboru. Platí to pro tento plán, `brief-18/README.md`, runbooky, předávky i pro příkazy napsané v konverzaci:

- Shell je WSL bash; žádná syntaxe PowerShellu ani `cmd`.
- Blok příkazů je označený `bash`; víceřádkový příkaz pokračuje zpětným lomítkem.
- Nástroje z Windows se volají s `.exe` (`aws.exe`, `terraform.exe`).
- Cesty jsou `/mnt/c/...` a příkazy se spouštějí z kořene repozitáře.
- Profil dostane nástroj jen na jeden příkaz, nikdy přes `export`.
- Uložený nebo předaný výstup nenese číslo účtu, ani uvnitř ARN nebo chybové hlášky.

Tvar, ne hotový příkaz:

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> aws.exe <služba> <operace> ...
```

Jméno profilu vlastníka (bod P5) a interpret Pythonu (bod P6) vlastník ještě nerozhodl; řeší je session Briefu 16 (otázka 20). Do té doby se píše `<profil>` a žádný konkrétní interpret se neslibuje.

Tento plán žádný konkrétní příkaz pro vlastníka neobsahuje, jeho kroky popisuje slovy. Příkazy vzniknou až při realizaci, v runboocích a předávkách, a tímto tvarem se řídí hlavně:

- nahrání objektu s labely do holdout bucketu a oba pokusy o čtení (krok 14); cesta k souboru s labely je v runbooku zástupná, protože soubor leží mimo checkout;
- replay nástrojem `brief-18/ops/replay.py` s profilem operátora (krok 16);
- vyprázdnění holdout bucketu při úklidu (krok D5);
- stažení řádků nástrojem `brief-16/tools/pull_results.py` a vlna 2 sondy;
- „one run command“ v `brief-18/README.md`. Příkaz dema z kroku 9 je znění ze zadání a spouští ho session a CI na Linuxu; do README se zapíše v tomto tvaru, až bude rozhodnutý bod P6.

### Mezi sessions: kroky vlastníka
1. Sloučit pull request Session A.
2. Založit prostředí `ds-holdout` (vlastník jako povinný reviewer, jen `main`, bez admin bypassu) dřív, než se `holdout-score.yml` dostane na `main`.
3. Aplikovat bootstrap lokálně, nejlépe jednou po odevzdání částí všech briefů (rozhodnutí 5).
4. Spustit vlnu 2 sondy pod `rl-ds-operator` po `16-base`.
5. Otagovat commit s plánem jako `plan-b18-v1`.
6. Po splnění podmínek spustit `evals-live.yml` (vstupy `brief`, `suite`, `resume_run_id`): nejdřív kouřový běh, potom `llm-samples`. Skončí-li job kódem 75 nebo vyprší relace, spustit znovu s `resume_run_id`.
7. Stáhnout řádky nástrojem `brief-16/tools/pull_results.py` do `brief-18/results/b18-llm-samples.ndjson`.

### Session B: přepnutí, certifikát, stack, holdout, drill

Session B začne, až platí všechno:

1. Brief 17 předal `brief-17/handover/predictions-v1.ndjson` (jeho krok 14a) a `brief-17/handover/golden-ids-v1.txt` (jeho krok 12).
2. Session Briefu 17 oznámila, že nácvik releasů (jeho krok 15) skončil. Nácvik položku registru `alias#live` dočasně mění a na konci ji vrací na vydaný model. Krok 11 ji proto čte až po tomto oznámení a session ji přečte znovu těsně před skórováním holdoutu (krok 14).
3. Živý běh `b18-llm-samples` skončil a jeho řádky jsou stažené.

| Krok | Co vznikne | Čím se ověří | Kroky vlastníka | Min |
|---|---|---|---|---|
| 11 | Přepnutí ze stubu na předávky a znovu připnuté hashe. Zapsané výsledky sondy včetně fixture z `b16-probe`. Pomocné funkce otestované proti každému případu `brief-16/contracts/stats-golden-v1.json`. Hodnoty šesti cut-offů podle otagovaného pravidla, zapsané do `policy/policy-v1.json` a commitnuté | Hashe sedí s manifesty. Po oznámení Briefu 17, že nácvik skončil, přečte session položku `alias#live` (identita `claude-ro`): `artefact_sha256` je stejný jako v `predictions-v1`, jinak se session zastaví. Živý běh má 1 600 řádků a `rl-ds-budget` nejvýš 2 000. Commit s hodnotami je starší než první čtení kalibračních labelů kódem Briefu 18. Plán se nemění; nejde-li to, vznikne `analysis-plan-v2.yaml`, řádek v tabulce odchylek a tag `plan-b18-v2` před čtením labelů. Brána | tag v2 jen při odchylce | 40 |
| 12 | Certifikát na 800 kalibračních úlohách, které nejsou zlaté: `brief-18/results/certificate-v1.json` a řádky `eval-result-v1` (výsledek `correct`, `wrong` nebo `escalated`). Konečná `policy-v1.json`. Baseline bez modelu: ramena `rules` a `majority` jako „automatizovat vše“ a náhodný odklad se stejným automatizovaným podílem. Cut-off, který by vybralo naivní ladění. Kalibrační report na skutečných datech | `plan_sha256` v každém řádku; počty „k z m“ s `cp_bound`; „nic certifikováno“ se vytiskne, pokud nastane. Brána | žádný | 45 |
| 13 | LLM větev jako popis: stejná procedura na skóre shody vzorků se čtyřmi cut-offy (skóre 3, aspoň 2, aspoň 1, aspoň 0); vedle ní rameno `rules` na stejných úlohách | Větev je označená „description“. Očekávaný výsledek „nic certifikováno“ je řečen výslovně a stojí vedle pozitivní kontroly z kroku 4 | žádný | 25 |
| 10 | `brief-18/infra/18-decide/` a `.github/workflows/holdout-score.yml` v jednom pull requestu. `rl-ds-decide` (role `rl-ds-fn-decide`; zapisuje `decisions/dt=<day>/` a položky `rl-ds-escalations`; politika je v zipu). `rl-ds-audit` (role `rl-ds-fn-audit`; rozvrh `rl-ds-audit`; zapisuje `audit/`; smí nastavit `/rl/ds/cascade/mode`). Holdout bucket s explicitním Deny v bucket policy, tabulky `rl-ds-holdout-reads` a `rl-ds-escalations`, parametr, alarm `rl-ds-decide-audit`. `brief-18/tools/build_package.sh`, teardown skript a kontrola zbytků. ADR, které jmenuje job s `id-token: write` | `fmt -check -recursive`, `init -backend=false -lockfile=readonly`, `validate`, `test` s mock providerem: bucket policy odpírá `s3:GetObject` všem principálům kromě `rl-ds-ci-holdout`, tedy i apply roli a operátorovi; nikde není `reserved_concurrent_executions`; role `rl-ds-fn-decide` nesmí číst balík funkce `rl-ds-audit` ani prefix `audit/`, protože v nich jsou labely auditovaných rozhodnutí. Dvojí stavba zipu dá stejný hash. Brána. Vlastník dostane souhrn plánu (vytvořeno, změněno, zrušeno) z `terraform plan -lock=false` a odhad měsíční ceny | schválit soubor mimo `brief-18/`; sloučit; apply přes `terraform.yml` | 70 |
| 14 | Správa holdoutu. `holdout-score.yml` (ručně, prostředí `ds-holdout`, role `rl-ds-ci-holdout`) bere `artefact_sha256` a `policy_sha256`, podmíněně zapíše položku do `rl-ds-holdout-reads` a skončí, když už existuje; labely čte do paměti, ověří `holdout_labels_sha256`, oskóruje řádky `holdout` z `predictions-v1` a zapíše počty do `holdout-scores/` a do artefaktu jobu | Claims prvního tokenu sedí s trust policy (test 7). Těsně před skórováním nese `alias#live` stejný `artefact_sha256` jako vstup workflow. Jedna položka v `rl-ds-holdout-reads`; druhé spuštění odmítnuto; čtení operátorem a apply rolí odepřeno teď, když objekt existuje; chyby uložené maskovaně. Leak test se skutečným `holdout_labels_sha256` nenajde label v Gitu, logách ani artefaktech | spuštění pro výpis claims; porovnat SHA-256 a nahrát labely; spustit a schválit; spustit podruhé a schválit; pokus o čtení operátorem; pokus o čtení apply rolí (otázka 12) | 40 |
| 15 | Čtení holdoutu: `brief-18/results/holdout-score-v1.json` commitnutý beze změny. Obsahuje dvě skóre (politika na holdoutu, prosté skóre vydaného modelu pro Brief 17) jen jako souhrnné počty; řádky po úlohách by s veřejnými vstupy prozradily labely | Chyby k z m s přesnou jednostrannou horní i dolní mezí. Pravidlo plánu: certifikát je vyvrácen, když je dolní mez nad X. Brána | žádný | 10 |
| 16 | Drill: 40 streamů nejdřív offline v CI, potom replay přes `rl-ds-decide` nástrojem `brief-18/ops/replay.py`. Na začátku každého streamu `rl-ds-audit` vrátí režim na `certified` a vynuluje CUSUM; při alarmu nastaví `escalate_all`. Vyjde-li v kroku 12 „nic certifikováno“, běží drill s nejpřísnějším cut-offem jako necertifikovaná politika a každý záznam i tabulka to říká | Živé pozice alarmů se rovnají offline ve 40 ze 40 streamů. Spočítaná rozhodnutí automatizovaná po alarmu (cache parametru). Jeden živý záznam „eskalovat vše“ při jiném digestu modelu. Brána | replay s profilem operátora | 60 |
| 17 | Tabulky v `brief-18/README.md`. Certifikát: větev, kalibrační úlohy, X a delta, zvolený cut-off, automatizováno m z n, chyby k z m, přesná horní mez, chyby na holdoutu k z m s oběma mezemi, cut-off naivního ladění. Drill: drillové streamy s alarmem k z 20 (dolní mez), kontrolní k z 20 (horní mez), auditovaná rozhodnutí od záměny po alarm (medián, rozpětí), rozhodnutí automatizovaná po alarmu. Patička doslova ze zadání | README v pořadí z `CLAUDE.md`; každá statistika pochází z commitnutého skriptu; každá tabulka jmenuje funkci a zdroj (`sim`, `measured`). Slovník: simulace „odhaduje“ nebo „ukazuje“; plán je „pre-specified, hashed and tagged“; mez je „certified under the stated assumptions on this data“; nikdy „compliant“ ani „validated“ | žádný | 25 |
| 18 | `brief-18/DECISIONS.md` (co napsal agent, co vlastník zkontroloval nebo změnil, zamítnuté alternativy, tabulka odchylek), `brief-18/TALK.md`, `brief-18/validation/claims.yaml` (požadavek, riziko, test, cesta k důkazu), `brief-18/docs/adr/0001-selective-risk-not-conformal-sets.md` a ADR ke jménům mimo interfaces. Předávky Briefům 16 a 17 | `rl-ds-budget` ukazuje nejvýš 2 000 volání. Akceptační kontrola bez důkazu je zapsaná jako „not met“. Brána před pushem | sloučit pull request | 20 |
| D5 | Úklid stacku `18-decide` | Důkazy jsou uložené a maskované; po destroy skript vypíše zbytky (log groups vytvořené Lambdou, verze objektů); `rl-ds-audit` už neběží podle rozvrhu; holdout bucket podle otázky 11 | vyprázdnit holdout bucket; destroy | 20 |

### Jména a náležitosti
Ověřeno proti interfaces §2, §3, §6 a §9, stacku A2 až A5, `CLAUDE.md` a schválenému `docs/lab-settings.md`.

| Co | Hodnota |
|---|---|
| Stack a stav | `brief-18/infra/18-decide/`; bucket `tfstate-<account>-eu-north-1`, klíč `project52/brief-18/18-decide/terraform.tfstate`, `use_lockfile = true`, `encrypt = true`; `backend "s3" {}` s hodnotami z `backend.hcl` mimo Git (commitnutý jen `backend.hcl.example`); commitnutý `.terraform.lock.hcl`. Jiný stack se čte jménem zdroje, nikdy přes remote state |
| Verze | Terraform 1.17.0 (`required_version = "~> 1.17"`); AWS provider `>= 6.75.0, < 7.0.0`, zamčený na 6.75.0; Python 3.12 na x86_64; runner `ubuntu-24.04`; závislosti s hashi (`pip install --require-hashes --no-deps`) |
| Značky | `Project = aws-reliability-lab`, `Repo = project52`, `ManagedBy = 18-decide` |
| Funkce | `rl-ds-decide`, `rl-ds-audit`; zip, Python 3.12, x86_64, `publish = true`, nikdy `reserved_concurrent_executions`. Paměť nejvýš 2 048 MB, dokud test 1 sondy neřekne víc; timeout nejvýš 1 800 s. Konkrétní hodnoty určí krok 10. `rl-ds-decide` model nevolá ani nenačítá |
| Balíčky | podle návrhu Briefu 16: `brief-18/tools/build_package.sh <out_dir>`, klíč `packages/18-decide/<sha256>.zip` v bucketu `rl-ds-registry`, nahrává jen `rl-ds-ci-apply` v `terraform.yml` |
| Rozvrh | pravidlo EventBridge `rl-ds-audit` se `schedule_expression` a `aws_lambda_permission` pro `events.amazonaws.com`. Ne EventBridge Scheduler, který není mezi službami MUST cest a chtěl by `iam:PassRole` pro jinou službu než Lambdu, který bootstrap nedává |
| Holdout | bucket `rl-ds-holdout-<account>-eu-north-1`, objekt `labsim/triage-v1/labels.holdout.ndjson`; nahrává vlastník, čte jen `rl-ds-ci-holdout`. Lab-settings: blokovaný veřejný přístup, `BucketOwnerEnforced`, `force_destroy = false` |
| Role CI | `rl-ds-ci-holdout`: workflow `holdout-score.yml`, subjekt `environment:ds-holdout`, smí jednou přečíst labely holdoutu; relace nejvýš 3 600 s |
| Prefixy v `rl-ds-runs` | `decisions/dt=<day>/` (zapisuje `rl-ds-fn-decide`), `audit/` (`rl-ds-fn-audit`), `holdout-scores/` (`rl-ds-ci-holdout`), `runs/brief-18/<run_id>/` (`rl-ds-ci-eval`) |
| Tabulky | `rl-ds-holdout-reads`, `rl-ds-escalations`, DynamoDB on demand. Klíč `rl-ds-holdout-reads` je `artefact_sha256` a položka nese `policy_sha256`: `CLAUDE.md` chce jedno čtení na artefakt, takže druhé spuštění pro stejný artefakt neprojde ani s jinou politikou |
| Parametr | `/rl/ds/cascade/mode`: `certified` nebo `escalate_all`; cokoli jiného nebo nečitelný parametr znamená „eskalovat vše“; cache nejvýš 10 sekund |
| Alarm a metrika | namespace `RL/DS`, alarm `rl-ds-decide-audit` (jediný alarm Briefu 18). Název a rozměry metriky reference neuvádí (otázka 9) |
| Živý běh | `evals-live.yml` se vstupy `brief`, `suite`, `resume_run_id`; `suite_id` `b18-llm-samples`; `run_id` ve tvaru `b18-<YYYYMMDDTHHMMSSZ>-<8 hex>`; nejvýš 8 volání za minutu; strop 2 000 v `rl-ds-budget`; job končí po 300 minutách nebo 2 400 voláních kódem 75; relace `rl-ds-ci-eval` 21 600 s |
| Povinný check | souhrnný job `ci` sdíleného `ci.yml` (Brief 16), bez filtru cest a bez matice. Spouští `brief-18/ci/offline.sh` včetně simulace 10 000 kalibrací na scénář; bez AWS, `id-token: write`, tajemství, proměnných `AWS_*` a `boto3` |
| Workflow | `.github/workflows/holdout-score.yml`. Lab-settings: `ubuntu-24.04`, `timeout-minutes` na každém jobu, `permissions: contents: read` nahoře, `persist-credentials: false`, akce připnuté na SHA uvedená v lab-settings, `concurrency` bez rušení běhu na `main`, `id-token: write` jen na jobu, který jmenuje přijaté ADR (otázka 19), role přes `tools/oidc_env.sh` |
| Plán | `brief-18/plan/analysis-plan-v1.yaml`, tag `plan-b18-v1`; pozdější změna je nová verze a řádek v tabulce odchylek |

### Pořadí, které se nesmí otočit
1. Úplný plán (krok 8), potom tag `plan-b18-v1`, teprve potom první živé volání včetně kouřového a první drill.
2. Hodnoty cut-offů ze skóre zlatých úloh bez labelů a jejich commit (krok 11), teprve potom první čtení kalibračních labelů (krok 12).
3. Prostředí `ds-holdout` musí existovat dřív, než se `holdout-score.yml` dostane na `main`.
4. Certifikát a konečná politika (krok 12), potom apply stacku (krok 10), potom holdout (14, 15) a drill (16).
5. Vlastník porovná SHA-256 souboru s labely holdoutu s manifestem a teprve potom ho nahraje.
6. `holdout-score.yml` čte labely jednou, s konečnou dvojicí `artefact_sha256` a `policy_sha256`.
7. Test odepřeného čtení až po nahrání labelů; na prázdném bucketu nic neukáže.
8. Drill běží nejdřív offline v CI, živý replay až potom.
9. Destroy až po uložení a zamaskování důkazů.
10. Oznámení Briefu 17, že nácvik releasů skončil, potom první čtení položky `alias#live` (krok 11).

### Odchylky od zadání
Záměrné; při realizaci se přepíšou do tabulky odchylek v `brief-18/DECISIONS.md`.

| # | Zadání | Plán | Důvod |
|---|---|---|---|
| 1 | Krok 10 (stack) je první v Session B | Krok 10 je až za kroky 11 až 13 | Konečná politika vzniká certifikátem a `rl-ds-decide` ji má v zipu, takže stačí jeden apply (B18-03) |
| 2 | Krok 1: cut-offy jsou „čísla v plánu“; krok 11: vlastník taguje plán | Plán nese pravidlo výpočtu a taguje se jednou, po kroku 8; hodnoty jdou v kroku 11 do politiky | Interfaces §6 a `CLAUDE.md`: tag před prvním živým voláním; skóre zlatých úloh jsou až v předávce Briefu 17 (B18-01) |
| 3 | `run_live.sh` je v kroku 13 a CUSUM v kroku 16, obojí v Session B | Skript vzniká v D3 a CUSUM s generátorem streamů v D2, v Session A | Zadání samo chce živý běh mezi sessions a auditní graf v plánu kroku 8 |
| 4 | Test log-pravděpodobností Nova Lite je v `brief-18/probe.yaml` | Běží v suite `b16-probe` Briefu 16 | Rozhodnutí vlastníka 7 |
| 5 | Část operátora smí jen nahrát objekt s labely a volat `rl-ds-decide` | Navíc práva pro test sondy s bucket policy | Rozhodnutí vlastníka 6: testy, které vytvářejí a mažou, běží pod `rl-ds-operator` |
| 6 | `run_live.sh` volá model | Bedrock volá sdílený modul fronty Briefu 16; skript dodá úlohy, prompt a vyhodnocení | Rozhodnutí vlastníka k bodu 11 |
| 7 | Položka v `rl-ds-holdout-reads` je „pro dvojici“ artefakt a politika | Klíč je artefakt, politika je atribut | `CLAUDE.md`: holdout se čte jednou na artefakt; zadání samo říká, že druhé skóre pro stejný artefakt nic neznamená |
| 8 | Vlastník spustí `holdout-score.yml` jednou | Spustí ho třikrát: výpis claims, skórování a druhý pokus, který musí být odmítnut | Test 7 sondy a akceptační kontrola „druhé spuštění odmítnuto“ |
| 9 | Falešný poplach CUSUM je 0,05 při chybovosti 0,10 | Test hlídá naši hodnotu 0,057 s tolerancí a README tiskne obě | Přepočet se od zadání liší (B18-18) |
| 10 | Zadání nemá bránu, leak test v Session A, baseline a pozitivní kontroly, náležitosti Terraformu ani úklid | Kroky D1 až D5 a doplněná ověření | Pravidla `CLAUDE.md`, interfaces §2 a stack A5 (B18-05 až B18-11) |
| 11 | Dvě sessions po zhruba pěti hodinách | 360 a 355 minut | Doplněné kroky; vlastník to 24. 12. 2026 přijal (otázka 14) |
| 12 | Kouřová volání bez určení úloh | Na splitu `development` sady `triage-llm-v1`, mimo tabulky | Kouřový běh se nesmí dotknout úloh, na kterých se měří (předpoklad) |
| 13 | Krok 13: „stejná procedura“ jako u modelové větve, která má šest cut-offů | LLM větev má čtyři cut-offy | Skóre shody má jen čtyři hodnoty; rozhodl vlastník 24. 12. 2026 (otázka 5) |
| 14 | Zadání neříká, co s drillem, když certifikát nevyjde, ani kdo mezi streamy vrací režim | Drill s nejpřísnějším cut-offem jako necertifikovaná politika; `rl-ds-audit` na začátku streamu vrací režim a nuluje CUSUM | Rozhodl vlastník 24. 12. 2026 (otázky 6 a 7) |

### Rizika a nesrovnalosti
1. **Sonda je rozložená v čase.** Test s bucket policy a podmíněný zápis jdou ve vlně 2, test log-pravděpodobností běží u Briefu 16 a claims z `ds-holdout` až v Session B. Kdyby claims neseděly s trust policy, znamená to nový apply bootstrapu těsně před skórováním.
2. **Skóre LLM větve nejde spočítat z `eval-result-v1`.** Řádek nese jen výsledek, ne předpovězenou třídu, a shoda vzorků ji potřebuje. Kontrakt volání Briefu 16 už dovoluje, aby pokus nesl vedle něj i řádek `predictions-v1` s názvem třídy; zapsané je to pro Brief 17. Potřebuji potvrzení pro `b18-llm-samples` a cestu těch řádků do Gitu (viz „Mezi sessions“).
3. **LLM větev.** Skóre má jen čtyři hodnoty, takže šest cut-offů nejde. Vzorky jsou v datech pokusy (`trial_no` 1 až 4), takže podle kroku 2 je každá úloha se skóre pod 3 chybná z definice a certifikovat jde nejvýš první cut-off. Mřížku čtyř cut-offů vlastník schválil (otázka 5).
4. **Síla posunu v drillu.** Priory tříd `error_burst` a `latency_regression` jsou podle interfaces §4 0,14 a 0,10. Mají-li automatizovaná rozhodnutí stejné složení tříd, vyjde chybovost po záměně asi 0,24 + 0,52 × chybovost před záměnou, tedy 0,27 až 0,29. Alarm pak přijde do 190 auditů (automatizovaný podíl 0,77) ve více než 99 % streamů a do 100 auditů (podíl 0,40) v 95 až 98 %. Riziko zůstává, pokud model tyto dvě třídy automatizuje méně často; ověří se offline dřív, než vlastník spustí replay.
5. **Výsledek „nic certifikováno“.** Je to platný výsledek, ale drill by pak neměl co auditovat. Vlastník rozhodl, že drill v tom případě proběhne s nejpřísnějším cut-offem jako necertifikovaná politika (otázka 7). Podle plánovací tabulky je to při 800 úlohách a X = 0,10 málo pravděpodobné (0,00 až 0,05).
6. **Shoda živých a offline pozic alarmů.** Vyžaduje seedovaný výběr auditů a zpracování v pořadí streamu, přestože `rl-ds-audit` běží podle rozvrhu. Režim vrací a CUSUM nuluje `rl-ds-audit` na začátku streamu a labely auditovaných rozhodnutí má ve svém balíku (rozhodnuto, otázka 6); balík proto nesmí být čitelný pro `rl-ds-fn-decide`.
7. **Fronta 3,3 hodiny.** Relace `rl-ds-ci-eval` je 21 600 s, takže běh projde jedním jobem. Po celou dobu ale drží lease a jiný brief volat nemůže. Jsou-li připravené i Briefy 16 a 17, jdou podle rozhodnutého pořadí přede mnou (otázka 15). Skutečnou délku relace ukáže až první běh `b16-probe`.
8. **Vlastník je v Session B potřeba nejméně dvanáctkrát** ve čtyřech blocích: schválení souboru, sloučení a apply (krok 10); výpis claims, nahrání labelů, dvě spuštění se schválením a dva pokusy o čtení (krok 14); replay (krok 16); sloučení, vyprázdnění bucketu a destroy (kroky 18 a D5). Mezi sessions je to dalších sedm kroků.
9. **Kalibrační labely.** Certifikát předpokládá, že model, pravidla ani skóre na 800 kalibračních labelech nezávisí. Brief 17 ve svém plánu (D3) slibuje, že před tagem čte jen labely 200 zlatých úloh; vlastník to tak 24. 12. 2026 rozhodl a Brief 17 to písemně potvrdí (otázka 8).
10. **Session B čeká na Brief 17.** Položku `alias#live` smím číst až po oznámení, že jeho nácvik releasů (krok 15, 16 běhů) skončil. Protáhne-li se nácvik, posouvá se celá Session B, protože kontrola v kroku 11 rozhoduje, zda předané predikce platí.
11. **Simulace v povinném checku.** 10 000 kalibrací na scénář poběží při každém pull requestu všech briefů. Dobu běhu jsem neměřil; krok 4 ji změří a zapíše limit. Kdyby byla příliš dlouhá, rozhoduje vlastník.

### Co vypustit, když dojde čas
Nejdřív ladění kalibračního reportu (krok 6, je to popis, ne brána), potom rozsah `TALK.md`. Nevypouští se nic z akceptačních kontrol, bezpečnostní brána ani úklid.

### Ověření čísel ze zadání
Nezávislým přepočtem sedí: minimum 29 a 59 rozhodnutí bez chyby; hranice 12, 38 a 65 chyb při 200, 500 a 800 rozhodnutích; medián zpoždění CUSUM 51 a 35 auditů. Falešný poplach CUSUM vyšel 0,057 při chybovosti 0,10 (zadání 0,05) a 0,002 při 0,07 (zadání 0,003). Údaj „0,79“ u grafu v kontrole na 0,05 s limitem 4 neumím ověřit, protože zadání neuvádí laděnou úroveň; v mé konvenci vyjde 0,79 při ladění na 0,20 a 0,86 při 0,25. Plánovací tabulku, podíly 0,22, 0,05 a 0,005 u ladění a 0,98 u LLM větve jsem nepřepočítával, reprodukuje je krok 4.

## Požadavky
Akceptační kontroly ze zadání a krok, který je plní:

1. CI je zelené bez AWS: certifikát proti zlatým případům, 10 000 simulovaných kalibrací na scénář s podílem porušení nejvýš delta, naivní kontrola selže (kroky 3, 4 a 11).
2. Tag plánu je starší než první použití kalibračních labelů a `plan_sha256` je v každém řádku výsledků (krok 8, tag mezi sessions, kroky 11 a 12).
3. Tabulka certifikátu ukazuje obě větve jako počty s přesnými mezemi, LLM větev je označená „description“ a „nic certifikováno“ se vytiskne, když nastane (kroky 12, 13 a 17).
4. `rl-ds-holdout-reads` ukazuje jedno čtení pro artefakt a politiku; druhé spuštění bylo odmítnuto a čtení jinou rolí odepřeno, obojí uložené maskovaně; leak test nenajde label holdoutu v Gitu, logách ani artefaktech (kroky 7 a 14).
5. Každý záznam rozhodnutí nese `policy_sha256`, `plan_sha256`, `taskset_sha256` a digest modelu (kroky 7 a 16).
6. Tabulka drillu má 20 drillových a 20 kontrolních streamů s přesnými mezemi a živé pozice alarmů se rovnají offline ve 40 ze 40 (kroky 16 a 17).
7. Při nečitelném parametru nebo změněném digestu `rl-ds-decide` eskaluje vše: test a jeden živý záznam (kroky 7 a 16).
8. `rl-ds-budget` ukazuje nejvýš 2 000 volání (kroky 11 a 18).

Předávky podle zadání: Briefu 16 `brief-18/ci/offline.sh`, role a části politik v `brief-18/bootstrap/`, `brief-18/probe.yaml`, `brief-18/infra/18-decide/`, `brief-18/evals/run_live.sh`, `brief-18/results/*.ndjson` a `brief-18/validation/claims.yaml`; Briefu 17 `brief-18/results/holdout-score-v1.json`.

## Omezení
- Čas: zadání počítá se dvěma sessions po zhruba pěti hodinách; odhad je 360 a 355 minut a vlastník ho přijal.
- Termín: účet se zavírá 9. 5. 2027 nebo dřív, když dojdou kredity.
- Živá volání: 1 600 plánovaných, nejvýš 150 kouřových, strop 2 000; jen přes `evals-live.yml`. Náklady asi 0,7 USD, strop 2 USD.
- MUST cesta používá jen S3, DynamoDB, SSM, Lambdu (zip), EventBridge a CloudWatch a Nova Lite v Regionu.
- CI musí projít bez AWS. `ci/offline.sh` běží v povinném checku `ci` včetně simulace 10 000 kalibrací na scénář. Identita session je `claude-ro`, jen pro čtecí kontroly a `terraform plan -lock=false`.
- Relace rolí je nejvýš 3 600 s, jen `rl-ds-ci-eval` má 21 600 s. Testy píšou číslo účtu jako `<ACCT>`.
- Holdout se čte jednou na artefakt, jen přes `holdout-score.yml` a roli `rl-ds-ci-holdout`. Labely a seed holdoutu nikdy nejsou v Gitu. Druhý seed má aspoň 128 náhodných bitů (rozhodl vlastník 24. 12. 2026 v session Briefu 16); `holdout_labels_sha256` ani postup nahrání a skórování se tím nemění.
- Jen vlastník: apply, destroy, sonda, nahrání a vyprázdnění bucketů, živá volání, živé drilly, skórování holdoutu, profily operátora, prostředí, schválení, ruční spuštění workflow, tag plánu, push.
- Příkazy pro vlastníka jsou pro WSL bash ve tvaru z oddílu „Příkazy pro vlastníka“: v plánu, README, runboocích, předávkách i v konverzaci.
- Session nečte přihlašovací údaje AWS ani cache SSO a CLI a netiskne proměnné `AWS_*`. Na `main` jdou změny pull requestem, který slučuje vlastník a jen rebase; commity nesou adresu noreply.
- Jedna role se přebírá z jednoho souboru workflow; změna mimo `brief-18/` chce předem souhlas vlastníka.
- Session commituje jen cesty pod `brief-18/`, vždy výslovnou cestou.
- Soubory v repozitáři jsou anglicky, plán smí být česky. Konce řádků LF; generátory a datové nástroje běží ve WSL.
- Syntetická data, žádné regulované použití.

## Výstupy
- Tento soubor.
- Realizace podle plánu vytvoří pod `brief-18/`: `ci/offline.sh`, `b18_certify/`, `b18_decide/`, `sim/`, `fixtures/stub/`, `bootstrap/` (`roles.yaml`, `policies/`), `probe.yaml`, `infra/18-decide/`, `tools/build_package.sh`, `plan/analysis-plan-v1.yaml`, `policy/policy-v1.json`, `evals/run_live.sh`, `ops/replay.py`, `results/` (`*.ndjson`, `certificate-v1.json`, `holdout-score-v1.json`), `validation/claims.yaml`, `docs/adr/`, `README.md`, `DECISIONS.md`, `TALK.md`; a workflow `.github/workflows/holdout-score.yml`.

## Hotovo, když
- [x] Vlastník potvrdil, že tento dokument má být plán realizace Briefu 18.
- [x] Kroky nesou čísla ze zadání a každý krok 0 až 18 je v plánu právě jednou.
- [x] Každá z osmi akceptačních kontrol má krok, který ji plní.
- [x] Každý krok vlastníka ze zadání je zařazený před krok, který na něm závisí.
- [x] Každá odchylka od zadání je v tabulce odchylek s důvodem.
- [x] Každý nález B18-01 až B18-25 je zapracovaný, nebo je v otevřených otázkách.
- [x] Vlastník rozhodl body 13 až 18 a otázku 16 (24. 12. 2026).
- [x] Vlastník tuto revizi odsouhlasil a řádek Stav je „hotovo“ (24. 12. 2026).

## Stav nálezů z kontroly konzistence

| ID | Stav | Kde |
|---|---|---|
| B18-01 | opraveno | krok 8, tag mezi sessions, krok 11, pořadí 1 a 2, odchylka 2 |
| B18-02 | rozhodl vlastník 24. 12. 2026 | otázky 5 až 7 (body 15 až 17); Obsah analytického plánu, kroky 13 a 16 |
| B18-03 | opraveno jinak, než kontrola navrhla | krok 10 až po certifikátu, odchylka 1 |
| B18-04 | opraveno | kroky vlastníka, riziko 8 |
| B18-05 | opraveno | brána v krocích D1, 0, 7, D3, D4, 11, 12, 10, 14 až 18 |
| B18-06 | opraveno a ověřeno proti originálům | krok 10, Jména a náležitosti |
| B18-07 | opraveno; holdout bucket čeká na vlastníka | kroky 10 a D5, otázka 11 |
| B18-08 | opraveno; spouštění pod apply rolí čeká | krok 14, otázka 12 |
| B18-09 | opraveno | kroky 0 a 10 |
| B18-10 | opraveno | kroky 7 a 14 |
| B18-11 | opraveno | kroky 4, 7, D2, 12 a 13 |
| B18-12 | opraveno | Obsah analytického plánu |
| B18-13 | rozhodl vlastník 24. 12. 2026 | otázka 8 (bod 18); Obsah analytického plánu |
| B18-14 | uzavřeno rozhodnutím vlastníka 2 | zadání je `brief-18/BRIEF.md`, plán `brief-18/PLAN.md` |
| B18-15 | opraveno | krok 0 |
| B18-16 | opraveno | Podmínky živého běhu |
| B18-17 | opraveno | kroky 3 a 11 |
| B18-18 | opraveno | krok D2, odchylka 9 |
| B18-19 | čeká na vlastníka | otázka 9 (bod 27) |
| B18-20 | opraveno; název metriky čeká | Jména a náležitosti, otázka 9 |
| B18-21 | opraveno | Výstupy |
| B18-22 | opraveno | krok 12 |
| B18-23 | opraveno | krok 15 |
| B18-24 | opraveno | řádek Stav, Hotovo, když |
| B18-25 | opraveno; priory ověřené v interfaces §4 | riziko 4, krok 17 |

## Mezi sessions

### Odpovědi pro session Briefu 17
- `rl-ds-decide` funkci `rl-ds-model` nevolá a model si nenačítá: podle kroku 7 zadání dostává řádek úlohy a její predikce. `17-serve` proto při replayi běžet nemusí a jeho zrušení na replay Briefu 18 čekat nemusí. Zůstat musí položka `alias#live` v tabulce `rl-ds-registry`, která patří stacku `16-base`.
- `predictions-v1` z kroku 14a Briefu 17 stačí, pokud `artefact_sha256` v nich odpovídá položce `alias#live` v době mého kroku 11 a skórování holdoutu.
- Ochranu kalibračních labelů vlastník 24. 12. 2026 rozhodl shodně s D3 Briefu 17: tag `plan-b18-v1` chrání 800 nezlatých labelů a Brief 17 před tagem čte jen labely 200 zlatých úloh (otázka 8).
- Požadavek Briefu 17 z 24. 12. 2026 přijímám: položku `alias#live` čtu až po oznámení, že nácvik v jeho kroku 15 skončil, a to v kroku 11 a znovu těsně před skórováním holdoutu v kroku 14.

### Co potřebuji od session Briefu 16
Čísla kroků Briefu 16 jsou podle jeho nového číslování 0 až 19.

1. Kontrakt volání a náhradu modulu fronty bez AWS před D3 (vstupy prvního dne v jeho plánu); skutečný modul na připnutém commitu před živým během (jeho krok 12).
2. Potvrzení, že řádky `predictions-v1` s názvem třídy, které kontrakt dovoluje pokusu Briefu 17, smí vydávat i `b18-llm-samples` (`trial_no` 1 až 4), a kam je `pull_results.py` uloží; `results/*.ndjson` smí být jen `eval-result-v1`.
3. Řádek `b18-llm-samples` v jeho tabulce mapování potvrzuji (rameno `llm`, `trial_no` 1 až 4, `measured`, jednotka úloha), stejně jako holdout jen jako souhrn. Chybí řádky pro certifikát, drill a kouřový běh.
4. Fixture obou volání testu 6 ze suite `b16-probe`. Rozdělení testů sondy už jeho tabulka uzavírá: test 4 vede Brief 16 a běží jednou, test 7 pro `holdout-score.yml` vede Brief 18.
5. Načtení mých tří rolí a tří částí do bootstrapu, registraci `holdout-score.yml` a krok build v `terraform.yml`, který zavolá `brief-18/tools/build_package.sh`.
6. Ručně spouštěný job v `terraform.yml` pro test odepřeného čtení pod `rl-ds-ci-apply` (otázka 12).
7. `stats-golden-v1.json` s případy pro `binom_cdf` a `cp_bound`; zmrazené `triage-v1` a `triage-llm-v1` s hashi a `holdout_labels_sha256` v manifestu.
8. Pořadí destroy v jeho plánu čeká na moje potvrzení, tady je: replay Briefu 18 model Briefu 17 nevolá, `18-decide` proto před `17-serve` být nemusí.
9. Zápis jména pomocného bucketu sondy `rl-ds-probe-b18-<account>-eu-north-1` do návrhu nové verze interfaces (jeho otázka 4); vlastník ho 24. 12. 2026 schválil (otázka 16).
10. Rozhodnutí vlastníka k bodům P5 a P6 (jméno profilu a interpret v příkazech vlastníka), až ho bude mít (otázka 20).

### Co potřebuji od session Briefu 17
1. `brief-17/handover/golden-ids-v1.txt` co nejdřív (jeho krok 12).
2. `brief-17/handover/predictions-v1.ndjson` z vydaného artefaktu: ramena `majority`, `rules` a `model` na splitech `calibration`, `test` a `holdout` sady `triage-v1`, rameno `llm` na `test` sady `triage-llm-v1`; ramena `rules` a `majority` i na `calibration` sady `triage-llm-v1`, jak slibuje jeho krok 14a.
3. Oznámení, že nácvik releasů (jeho krok 15) skončil a `alias#live` je zpět na vydaném artefaktu se stejným `artefact_sha256` jako v `predictions-v1`.
4. Test z jeho kroku 13, že kód Briefu 17 čte kalibrační labely jen pro ID z `golden-ids-v1.txt`, a písemné potvrzení v jeho `DECISIONS.md`, že model, pravidla, p0 ani práh kaskády nepoužily labely zbylých 800 kalibračních úloh.

## Otevřené otázky
Čísla 1 až 15 drží číslování z dřívější revize. „Bod“ je číslo v `review/rozhodnuti-vlastnika-2026-12-24.md`. Session A už žádná otázka neblokuje.

**Rozhodl vlastník 24. 12. 2026 v této session**

- **4. SHOULD a OPTIONAL (bod 14).** Do plánu nepatří, včetně druhého cíle X = 0,05 a testu 14 sondy.
- **5. LLM větev (bod 15).** Čtyři cut-offy podle skóre shody (3, aspoň 2, aspoň 1, aspoň 0), stejné X a delta. Chyba se počítá podle kroku 2 zadání, protože vzorky jsou pokusy.
- **6. Reset mezi streamy drillu a cesta auditních labelů (bod 16).** `rl-ds-audit` na začátku streamu sám vrátí režim na `certified` a vynuluje CUSUM; labely auditovaných rozhodnutí má jen ve svém balíku a `rl-ds-decide` je nedostane.
- **7. Drill při výsledku „nic certifikováno“ (bod 17).** Drill proběhne s nejpřísnějším cut-offem označeným jako necertifikovaná politika a README to řekne.
- **8. Kalibrační labely (bod 18).** Tag `plan-b18-v1` chrání 800 nezlatých kalibračních labelů; Brief 17 před tagem čte jen labely 200 zlatých úloh a písemně to potvrdí.
- **14. Schválení revize (bod 13).** Schválena včetně tabulky odchylek a sessions na 360 a 355 minut.
- **16. Pomocný bucket sondy.** Jméno je `rl-ds-probe-b18-<account>-eu-north-1`; část operátora dává práva jen na tento bucket (vytvořit, nastavit politiku, nahrát, zkusit přečíst, smazat). Do nové verze interfaces ho zapíše session Briefu 16.

**Uzavřené dřív**

- **1.** ~~Má být tento dokument plán realizace Briefu 18?~~ Ano (24. 12. 2026).
- **2.** ~~Uložení zadání a uspořádání.~~ Rozhodnutí vlastníka 2.
- **3.** ~~Stav Briefů 16 a 17.~~ Nahrazeno podmínkami živého běhu, podmínkami Session B a oddílem „Mezi sessions“.
- **10.** ~~Identita sondy a volání modelu ze sondy.~~ Rozhodnutí vlastníka 6 a 7; zapracováno v oddíle Sonda.
- **13.** ~~Chybějící hodnoty.~~ Namespace je `RL/DS` (interfaces §3), limity Lambdy dává stack A2 a A7, stavbu zipů navrhuje plán Briefu 16. Název metriky přešel do otázky 9.
- **15.** ~~Pořadí živých běhů (bod 21).~~ Jeden běh v daný čas; začít smí brief s otagovaným plánem a suitou, která prošla nasucho; při shodě 16, 17, 18, 20; nikdy vedle fronty `project51`. Rozhodl vlastník 24. 12. 2026 v session Briefu 16.
- **17.** ~~Délka relace role `rl-ds-ci-eval`.~~ 21 600 s jen pro tuto roli, ostatní role nejvýš 3 600 s. Rozhodl vlastník 24. 12. 2026, zapsáno v lab-settings.
- **18.** ~~Zástupná hodnota čísla účtu v testech.~~ `<ACCT>`; lab-settings jsou srovnané s `CLAUDE.md`.
- **Bez čísla.** Vlastník 24. 12. 2026 schválil `docs/lab-settings.md` a rozhodl, komu patří jediný `iam:PassRole` (bootstrap Briefu 16, pro `rl-ds-ci-apply` a `rl-ds-operator`) a co běží mimo povinný check (jen plná mřížka Briefu 16 a čtyři útoky Briefu 20). Zapracováno v krocích 0 a 4 a v oddíle Jména a náležitosti.

**Otevřené: před apply, živým během nebo úklidem**

- **9. Názvy mimo interfaces (bod 27).** `policy_sha256`, souhrnné `certificate-v1.json` a `holdout-score-v1.json`, hodnoty režimu `certified` a `escalate_all` jsou ze zadání, ale interfaces je nezná a podle `CLAUDE.md` je přepínač jen `true` nebo vypnuto. Patří k tomu i název a rozměry metriky pro alarm, schéma záznamu rozhodnutí včetně označení necertifikované politiky a suite pro certifikát, drill a kouřový běh. Návrh: jména ze zadání ponechat, zapsat ADR a navrhnout Briefu 16 doplnění interfaces.
- **11. Holdout bucket při úklidu (bod 30).** Lab-settings dávají `force_destroy = false`, takže bucket musí vlastník před destroy vyprázdnit. Návrh: po commitu skóre smazat objekt s labely ve všech verzích; položka o čtení se uloží maskovaně.
- **12. Test odepřeného čtení pod apply rolí (bod 29).** `rl-ds-ci-apply` se přebírá jen z `terraform.yml`. Návrh: jednorázový ručně spouštěný job, který zkusí objekt přečíst a očekává odepření.
- **19. ADR pro `id-token: write` (z lab-settings).** Lab-settings dovolují `id-token: write` jen na jobu, který jmenuje přijaté ADR. Plán píše ADR v kroku 10 spolu s workflow. Zbývá určit, kdo ADR přijímá a čím se přijetí zapíše. Návrh: přijímá ho vlastník před sloučením pull requestu kroku 10, tedy dřív, než se workflow dostane na `main`.
- **20. Jméno profilu a interpret v příkazech vlastníka (body P5 a P6 z `review/nastaveni-z-project50-2026-12-24.md`).** Vlastníkovi je předkládá session Briefu 16. Do rozhodnutí píšu `<profil>` a neslibuji interpret. Bod P6 určí, jak budou zapsané příkazy pro `brief-18/ops/replay.py`, pro `brief-16/tools/pull_results.py` a „one run command“ v README.

# Kontrola konzistence plánů Briefů 16 až 20

Stav k 24. 12. 2026. Nic se nespouštělo na AWS ani v GitHub Actions; je to kontrola textů.

- **Co se kontrolovalo:** `briefs/brief-16.md` až `briefs/brief-20.md`.
- **Proti čemu:** tři referenční texty vložené vlastníkem: „Reference for Briefs 16 to 20" (dál *stack*, oddíly A1 až A7), pravidla projektu „project52" (dál *pravidla*) a „Data-science interfaces, version 1" (dál *interfaces*, §1 až §10). Kde se plán liší, platí reference.
- **Jak:** šest subagentů jen pro čtení. Pět kontrolovalo po jednom plánu, šestý rozpory mezi plány, součty sdílených zdrojů a rozpory uvnitř reference.
- **Co je ověřené podruhé:** citace u blokujících nálezů, u pořadí kroků a u chybějících pojmů jsem porovnal se soubory a sedí. Ostatní nálezy a statistické přepočty jsou převzaté od subagentů bez druhé kontroly.
- **Závažnost:** BLOCKER = na Free plánu nepůjde, nebo porušuje MUST pravidlo, nebo rozbije jiný brief. MAJOR = rozpor s referencí, který chce rozhodnutí nebo úpravu. MINOR = drobný posun v názvu nebo formulaci.

## Závěr

1. **Free plán plány nevylučuje.** Žádný plán nemá v MUST cestě SageMaker, cross-Region inference, zdroj s hodinovou cenou ani reserved concurrency. Služby za sondou (Signer, CodeDeploy, Model Registry, AgentCore) jsou všude jen SHOULD.
2. **Nálezů je 152:** 5 blokujících (4 různé problémy), 72 větších, 75 drobných.
3. **Blokující nálezy nejsou limity AWS.** Jsou to porušení vlastních MUST pravidel a jdou opravit úpravou plánu.
4. **Největší riziko proveditelnosti je pořadí.** Briefy 17, 18 a 20 potřebují stack `16-base` a frontu `evals-live.yml` dřív, než je Brief 16 staví.
5. **Repozitář ještě není ve tvaru, který reference popisuje.** Chybí referenční soubory, zadání, `.gitignore`, bezpečnostní brána a postup prvního pushe.

## Blokující nálezy

| # | Nález | Kde | Rozpor | Oprava |
|---|---|---|---|---|
| 1 | B19-01, X-01 | `brief-19.md:60`, `:63`, `:69` | Monitor plánuje EventBridge Scheduler. Ten potřebuje vlastní spouštěcí roli a `iam:PassRole` pro `scheduler.amazonaws.com`. Interfaces §3 dovoluje jediný `iam:PassRole`, a to jen pro Lambdu (`brief-16.md:84-86`). Že Scheduler roli potřebuje, je znalost AWS, ne údaj z reference. | Pravidlo EventBridge `rl-ds-monitor` se `schedule_expression` a `aws_lambda_permission` pro `events.amazonaws.com`, jako náčrt (b) ve stacku A5. Upravit i sondu. |
| 2 | B17-01 | `brief-17.md:87` proti `:96-97` | Vlastník spouští `evals-live.yml` mezi sessions, ale release plán vzniká a taguje se až v kroku 12 v Session B. Řádky `b17-scoreboard` nemohou nést `plan_sha256`. | Napsat a otagovat `release-plan-v1.yaml` (`plan-b17-v1`) na konci Session A. |
| 3 | B18-01 | `brief-18.md:48` proti `:56`, `:72` | 1 600 živých volání běží mezi sessions, platný tag vzniká až po B2. | Do plánu v A8 dát pravidlo výpočtu cut-offů a definici LLM větve, otagovat `plan-b18-v1` před živým během. B2 jen dopočítá hodnoty, nebo je to verze 2 s řádkem odchylky. |
| 4 | B20-01 | `brief-20.md:125`, `:71`, `:103` | Program napsaný modelem se spouští znovu na backendu `local` v CI, při přegradování na 20 seedech a v relacích ověřovací vrstvy. `local` není hranice a živý job má roli `rl-ds-ci-eval`. Pravidla: kód od modelu běží jen v executoru, nikdy v jobu s AWS rolí. | Každé opakované spuštění agentova programu vést přes `rl-ds-analyst` a backend `lambda`. Replay v CI omezit na skriptované programy. |

## Témata, která se opakují ve více plánech

| Téma | Nálezy | Kdo opravuje |
|---|---|---|
| Tag plánu před prvním živým voláním, drillem nebo čtením chráněných labelů. Briefy 16 a 20 tagují předem, 17 a 18 ne; Brief 20 pouští hlavní měření před tagem, Brief 19 demo na drift proudu. | B17-01, B18-01, B19-07, B20-02, X-07 | 17, 18, 19, 20 |
| `16-base`, fronta a role `rl-ds-ci-eval` vznikají až v Session B Briefu 16 (`brief-16.md:305-306`). Briefy 17 a 20 aplikují stacky už v Session A, Briefy 17 a 18 pouštějí živé běhy mezi sessions, Brief 19 `16-base` v Bráně 1 nejmenuje. | B16-05, B17-04, B18-16, B19-09, X-02 | 16 přesune `16-base` za bootstrap; ostatní zapíšou podmínky |
| Sonda: kdo ji spouští a s jakými právy. Operátor je jen pro čtení, sondy zapisují a tvoří funkce, tabulky pro testy 3 a 4 ještě neexistují. Pořadí „probe, potom apply" je v Briefu 20 opačné než v 17, 18 a 19. | B16-10, B17-05, B19-05, B20-11, X-08, X-18 | vlastník rozhodne identitu; 16 vede tabulku test → `probe.yaml` |
| Volání modelu ze sondy jdou mimo frontu a rozpočet. Stack A3 je předepisuje (testy 6 a 14), pravidla je mimo `evals-live.yml` zakazují. Test na log-pravděpodobnosti, na který čeká `brief-18.md:54`, nemá žádný `probe.yaml`. | B16-02, B16-16, X-09 | vlastník (výjimka s pevným počtem, nebo suite `probe`) |
| Relace OIDC role. Job fronty běží až 300 minut, výchozí relace role je 1 hodina. Živé běhy Briefů 18 a 20 (200 až 225 minut) by skončily na vypršených údajích. Vychází ze znalosti AWS, ne z reference: ověřit sondou. | B16-04 | 16 (`max_session_duration` aspoň 5 hodin a délka v `tools/oidc_env.sh`) |
| Zipy funkcí. Nikdo je nestaví a nenahrává do `packages/<stack>/`; zapisovat smí jen `rl-ds-ci-apply`, `terraform.yml` má jen plan a apply. Brief 17 nemá bootstrap zip, Brief 18 nemá cestu, kterou se konečná politika dostane do nasazené funkce. | B17-09, B18-03, B20-09, B20-22, X-10 | 16 přidá krok sestavení a nahrání; 17, 19, 20 dodají skript |
| Rozhraní fronty pro `run_live.sh` (X-06). Interfaces §9 dává pravidla fronty (lease, 8 volání za minutu, strop, resume), ale ne způsob: žádný modul, proměnné prostředí ani tvar zápisu řádku pro resume. Sdílené balíky jsou jen `labsim` a `evalstats`. Briefy 17, 18 a 20 přitom píšou `evals/run_live.sh` dřív, než fronta vznikne. | X-06 | 16 zveřejní hned v prvním kroku kontrakt volání v `brief-16/contracts/`: jak skript bere lease, počítá volání do `rl-ds-budget`, brzdí a zapisuje řádek pro resume |
| Náležitosti Terraformu chybí: partial backend, klíč stavu, commitnutý lock file, verze 1.17.0 a provider 6.75.0, `init -backend=false -lockfile=readonly`, testy s mock providerem, souhrn plánu a měsíční cena před apply. | B16-09, B17-14, B18-06, B19-11, B20-12, X-24 | každý brief |
| Teardown a kontrola zbytků (log groups, verze objektů, anomaly model). Briefy 16 a 18 nemají destroy vůbec; `rl-ds-audit` by běžel podle rozvrhu do zavření účtu. | B18-07, B19-12, B20-13, X-27 | každý brief; 16 určí pořadí destroy |
| Bezpečnostní brána `public-repo-security` není v žádném kroku, ani tam, kde se commitují workflow, `bootstrap/`, `infra/`, `evals/`, fixtures a `probe.yaml`. Důkazy z AWS se ukládají bez maskování čísla účtu. | B16-14, B17-08, B17-16, B18-05, B19-14 | každý brief |
| `eval-result-v1` nemá mapování pro proud, drill, mutanta a holdout. Web Briefu 16 čte jen `results/*.ndjson`; Brief 18 píše `.json`, Brief 19 ukládá řádky jen jako artefakt jobu, který vyprší. | B19-02, B19-03, B20-06, B18-19, B18-23, X-13, X-21 | 16 sepíše tabulku po suite a jednu cestu z `runs/` do Gitu |
| Předávka 17 → 18. `predictions-v1` má nést tři ramena na kalibraci, testu a holdoutu; plán Briefu 17 skóruje jen test. Po nácviku se 16 releasy může `alias#live` ukazovat na jiný artefakt, než mají predikce, a `17-serve` se ruší dřív, než Brief 18 dokončí replay. | B17-06, B17-11, B17-21, X-04, X-05, X-26 | 17 |
| Kalibrační labely. Brief 17 z nich počítá p0 a práh kaskády (`brief-17.md:165`, `:117`), Brief 18 je chrání tagem (`brief-18.md:64`). | B17-25, B18-13, X-03 | 17 vezme p0 ze skupinové CV na train nebo z 200 golden úloh; jinak rozhodne vlastník |
| Leak test v `ci/offline.sh` chybí nebo je neúplný. | B17-07, B18-10, B19-25 | 17, 18, 19 |
| Obsah analytického plánu je neúplný: strany testu, pravidlo zastavení, detekovatelný rozdíl, strop volání, jméno tagu. | B17-02, B17-18, B18-12, B19-10, B20-18, B16-19 | každý brief |
| Jednotka měření. Interval přes slité dávky nebo pokusy místo přes proudy nebo úlohy; jednostranná mez míchaná s oboustranným intervalem. | B17-03, B19-04, B20-06, B20-07, X-22 | 17, 19, 20; 16 zapíše do kontraktů `cp_interval` proti `cp_bound` |
| Kontroly: baseline bez modelu a pozitivní kontrola pro každou nulu. | B16-11, B18-11, B20-24 | 16, 18, 20 |
| Povinný check. Stráž „žádný pickle" proti testu Briefu 17 s pickle artefaktem; drilly Briefu 20 (fork bomba, paměťová bomba) a 10 000 simulací Briefu 18 v jediném povinném jobu; stráž nepokrývá cross-Region, SageMaker training ani `id-token: write`. | B16-08, X-11, X-12, X-20 | 16 určí rozsah stráží; vlastník rozhodne Q5 Briefu 20 |
| Souběh. Brief 20 pouští živé nácviky sandboxu souběžně s měřeným během na téže funkci; účet má podle neověřeného údaje souběh 10 pro všech 7 funkcí. | B20-04, B17-20 | 20, 17 |
| Uspořádání. Plány leží v `briefs/brief-NN.md`, reference chce `brief-NN/BRIEF.md` (beze změny) a `brief-NN/PLAN.md`. Doslovná zadání Briefů 17 až 20 v repozitáři nejsou. | B16-12, B17-12, B18-14, B19-21, B20-08, X-14 | vlastník uloží zadání; sessions přesunou plány |

## Rozhodnutí, která čekají na vlastníka

1. **Identita sondy** a její práva (X-08): operátor s částmi od každého briefu, nebo jiná role; a zda sonda běží před `16-base`, nebo po něm.
2. **Volání modelu ze sondy** (X-09, R10 v Briefu 16): výjimka s pevným počtem zapsaná do `rl-ds-budget`, nebo suite `probe` ve frontě.
3. **Náhrada při neúspěchu testu 2** (X-30): stack A3 posílá Brief 20 na Code Interpreter, pravidla ho řadí jen mezi SHOULD. Buď Brief 20 končí u `local`, nebo se `agentcore` stává MUST.
4. **Pořadí živých běhů** v jedné frontě (X-17): návrh 16 → 17 → 18 → 20, nikdy vedle fronty `project51`.
5. **Kalibrační labely** (X-03): co přesně chrání tag `plan-b18-v1`, když je Brief 17 čte dřív.
6. **Pásmový alarm Briefu 19** (X-19, B19-23): pevných alarmů je 7 (2 + 1 + 4), pásmo se počítá za 3, tedy přesně 10 zdarma. S třetím alarmem Briefu 17 už 11. Trénink pásma až 2 týdny se bije se zrušením stacku po drillech.
7. **Git tag modelu** (B17-10): dělá ho vlastník po releasu, nebo job `train` s `contents: write`.
8. **Rozsah povinného checku** (X-12, Q5 Briefu 20): zda nácviky na `local` a replay patří do povinného jobu.
9. **Otevřené otázky Briefu 18 číslo 5 až 7** (B18-02): patří do plánu před tagem a do práv psaných v A1.
10. **Řádky `stream-v1` mimo Git** (B19-08): asi 2,2 milionu řádků; odchylka od složení sady v interfaces §4 chce ADR a řádek v interfaces.

## Rozpory uvnitř reference

| Místo | Rozpor |
|---|---|
| Stack A7 bod 8 proti interfaces §3 | „One role per file", ale `terraform.yml` a `model-release.yml` mají po dvou rolích. |
| Interfaces §3, alarmy | Brief 17 má „at most 3", jmenované jsou 2. Třetí je nejspíš alarm verze z poznámky k náčrtu (b), bez jména a mimo Terraform. |
| Stack A3 proti pravidlům | Sonda volá model (testy 6, 14); pravidla vedou každé živé volání přes `evals-live.yml` a počítají i kouřová volání. |
| Stack A3 test 2 proti pravidlům | Náhradou za VPC funkci je Code Interpreter, který je jinde jen SHOULD. |
| Pravidla, MUST seznam | „EventBridge" neříká, zda zahrnuje Scheduler. Step Functions je v seznamu i v cenách, žádný plán ho nepoužívá. |
| Pravidla, přepínače | „not `true` means off" nesedí na `/rl/ds/cascade/mode`, který není dvoustavový. |
| Interfaces §6 | `contract_sha256` v `sandbox-run/v1` neříká, který kontrakt hashuje; Brief 20 má dva. |
| Interfaces §3 | `rl-ds-registry` je bucket i tabulka DynamoDB. Nevadí to, ale mate. |
| Interfaces §4 | Tabulka `stream-v1` neuvádí délku drift proudů; Brief 19 předpokládá 60 dávek. |
| Interfaces §6 | Tvar `drill_run_id` a položky `alias#live` není definován. |

## Součty sdílených zdrojů

| Zdroj | V plánech | Limit nebo reference |
|---|---|---|
| Stropy volání | 2 000 + 1 800 + 2 000 + 0 + 3 600 = 9 400 | shodné se stackem A6 |
| Plánovaná volání | 1 160 + 600 až 1 800 + 1 750 + 1 800 = 5 310 až 6 510 | bez volání sond |
| Hodiny fronty | plán 11,1 až 13,6; na stropech 19,6 | job končí po 300 minutách nebo 2 400 voláních |
| USD plán | 1,5 + 0,6 + 0,7 + 0,5 + asi 5 = 8,3 | stack uvádí 5,1 u Briefu 20 |
| USD strop | 3 + 3 + 2 + 2 + 7 = 17; se sdílenými 3 a rezervou 5 je to 25 | sdílená část a rezerva nejsou v žádném plánu |
| Alarmy CloudWatch | 2 + 1 + 4 = 7; s pásmem 10 | 10 zdarma |
| Vlastní metriky | nejméně 5; rozměry plány neuvádějí | 10 zdarma |
| Souběh Lambdy | 7 funkcí, žádný plán neuvádí číslo | 10 podle neověřeného údaje; sonda 1 |
| Rezerva Briefu 20 | 1 800 + jedno opakování 1 800 = přesně 3 600 | na kouřová volání nezbývá nic (B20-19) |
| Termín | žádný plán neuvádí datum | účet se zavírá 9. 5. 2027, tedy za 136 dní |
| Apply bootstrapu | až pětkrát, jednou po každém odevzdání částí | lépe jednou po všech |

## Co chybí před prvním commitem a pushem

| Co | Kde to je |
|---|---|
| `CLAUDE.md`, `ds-interfaces-v1.md`, `reference-ds-stack.md` jako soubory | jen v konverzaci; vložený text ztratil tabulky, do repozitáře patří originály |
| `docs/lab-settings.md` | nikde |
| `brief-NN/BRIEF.md` a `brief-NN/PLAN.md` | žádný plán; doslovné zadání má jen `brief-16.md` v příloze |
| `.gitignore` (stav, `*.tfvars`, `backend.hcl`, labely holdoutu) | žádný plán |
| `.claude/settings.json`, `.claude/agents/public-repo-security.md`, `tools/` | Brief 16 krok A2, tedy až po commitu 0; bez souboru agenta brána neprošla |
| `DATA-LICENCES.md`, anglický kořenový `README.md` | žádný plán |
| Běh brány, kontrola maskování, první push, větve a worktree na brief, ruleset | žádný plán (X-15) |
| Prostředí `ds`, `ds-release`, `ds-holdout` | `brief-16.md:297`, `brief-17.md:48`, `brief-18.md:46` |
| Generování holdoutu mimo sdílený checkout | `brief-16.md:283`; bucket vzniká až v B1 Briefu 18 (X-16) |

## Nálezy po briefech

### Brief 16 (0 blokujících, 15 větších, 7 drobných)

| ID | Záv. | Řádek | Rozpor | Oprava |
|---|---|---|---|---|
| B16-01 | MAJOR | 124, 300 | Tabulka odchylek je uvnitř hashovaného plánu; zápis odchylky změní `plan_sha256`. | Odchylky vést mimo hashovaný soubor, změnu vydat jako verzi 2 s novým tagem. |
| B16-02 | MAJOR | 80, 299, 249 | Placené volání sondy jde mimo frontu, před tagem a před vznikem `rl-ds-budget`. | Vlastník rozhodne výjimku; volání se dopíše do rozpočtu. |
| B16-03 | MAJOR | 144, 306 | Chybí resume, obnova lease po minutě, `holder`, `expires_at` a uvolnění; B2 to netestuje. | Doplnit do požadavku 15 a testů B2. |
| B16-04 | MAJOR | 144 | Relace role 1 hodina proti jobu na 300 minut (znalost AWS, ověřit). | `max_session_duration` aspoň 5 hodin; přidat do sondy. |
| B16-05 | MAJOR | 266, 305 | `16-base` a fronta až v Session B, ostatní je potřebují dřív. | B1 a B2 na začátek, napsat to ostatním. |
| B16-06 | MAJOR | 306, 333 | Důkaz odmítnutého druhého startu fronty je živý krok, přiřazený session. | Přidat krok vlastníka během pilotu. |
| B16-07 | MAJOR | 261 | Chybí Python 3.12, zámek s hashi, WSL a LF, i když akceptace chce shodné bajty. | Doplnit do A3, A5, A6, A11. |
| B16-08 | MAJOR | 89 | Stráž nepokrývá cross-Region, SageMaker training, vyjmenované hodinové zdroje ani `id-token: write` v povinné úloze. | Rozšířit požadavek 4 a krok A4, každou stráž s testem, který selže. |
| B16-09 | MAJOR | 285, 305 | Bootstrap a `16-base` bez náležitostí Terraformu, souhrnu plánu a teardownu. | Doplnit do A7, B1 a Výstupů. |
| B16-10 | MAJOR | 84, 299 | Operátor jen pro čtení, sonda zapisuje a tabulky ještě nejsou. | Určit identitu sondy, nebo sondu dát za `16-base`. |
| B16-11 | MAJOR | 160, 412 | Živé srovnání A proti B nemá rameno bez modelu. | Baseline spočtený offline jako řádek tabulky. |
| B16-12 | MAJOR | 16, 348 | Zadání a plán v jednom souboru, příloha má doplněné nadpisy. | Rozdělit na `BRIEF.md` a `PLAN.md`. |
| B16-13 | MAJOR | 184, 178 | Ve Výstupech chybí kořenový README, `DATA-LICENCES.md`, `.gitignore`, soubory verzí. | Doplnit do Výstupů a A2. |
| B16-14 | MAJOR | 279–310 | Bezpečnostní brána v plánu není; A2 soubor agenta teprve přináší. | Uvést bránu u kroků a souhlas vlastníka u A2. |
| B16-15 | MAJOR | 111, 160 | README nezačíná problémem a rozhodnutím; chybí povinné oddíly. | Převzít pořadí z pravidel. |
| B16-16 | MINOR | 80 | Sonda nemá test log-pravděpodobností, společný seznam Day-0 ani testy pro SHOULD. | Doplnit do `brief-16/probe.yaml`. |
| B16-17 | MINOR | 141 | `16-base` neříká on-demand, klíče tabulky, write-once, verzování. | Doplnit do požadavku 14. |
| B16-18 | MINOR | 185, 71 | Chybí `CHANGELOG.md` a příjem nabízených schémat. | Doplnit. |
| B16-19 | MINOR | 192 | Chybí `plan-b16-v1`, tvary `suite_id` a `run_id`. | Doplnit. |
| B16-20 | MINOR | 266, 337 | „Ostatní čekají na první commit" odporuje startu ze stubů. | Přeformulovat. |
| B16-21 | MINOR | 219, 257 | Zastaralé: repozitář už existuje, briefy nejsou šablony. | Aktualizovat R1, R2. |
| B16-22 | MINOR | 359, 62 | Nadpis přílohy „What it proves"; pack bez plného názvu. | Rozhodne vlastník; v české části plný název. |

### Brief 17 (1 blokující, 11 větších, 13 drobných)

| ID | Záv. | Řádek | Rozpor | Oprava |
|---|---|---|---|---|
| B17-01 | BLOCKER | 87, 96 | Živá volání před tagem plánu. | Tag `plan-b17-v1` na konci Session A. |
| B17-02 | MAJOR | 95 | Release plán nemá měřicí část pro scoreboard. | Doplnit estimand, test, strany, detekovatelný rozdíl, strop 1 800. |
| B17-03 | MAJOR | 117 | Není řečeno, jak se 3 pokusy složí na úlohu; test chybí. | Určit agregaci (n = 200) a přidat test. |
| B17-04 | MAJOR | 48, 71, 79 | Session A potřebuje bootstrap a `16-base`, které ještě nejsou. | Session A offline s mocky, apply a demo za B1 Briefu 16. |
| B17-05 | MAJOR | 46, 71 | Sonda běží po apply, test 7 nemá workflow, na kterém by běžel. | Testy 1, 3, 4, 5 před apply; test 7 po kroku 8. |
| B17-06 | MAJOR | 145, 117 | `predictions-v1` na kalibraci a holdoutu nikdo nevyrobí. | Krok po kroku 14: tři ramena na třech splitech. |
| B17-07 | MAJOR | 152 | Chybí leak test. | Test, že payload, prompt a klíče nenesou pole labelů. |
| B17-08 | MAJOR | 105, 81 | Důkazy z S3 se ukládají bez maskování čísla účtu. | Maskovací nástroj s testem. |
| B17-09 | MAJOR | 69 | První balík funkcí nemá původ. | Krok s `packages/17-serve/`, ohlásit Briefu 16. |
| B17-10 | MAJOR | 62, 125 | Git tag modelu dělá job i vlastník. | Rozhodnout. |
| B17-11 | MAJOR | 62, 74 | Zápis do DynamoDB rolí `rl-ds-ci-train` a atributy `candidate`, `previous_version` nejsou v interfaces. | Navrhnout schéma položky a roli, která píše. |
| B17-12 | MAJOR | 5 | Zadání v repozitáři není, plán je jinde. | `brief-17/BRIEF.md` a `PLAN.md`. |
| B17-13 | MINOR | 17, 140 | Odkazy na konvence `project51`. | Nahradit odkazem na pravidla `project52`. |
| B17-14 | MINOR | 70 | Neúplné náležitosti Terraformu. | Doplnit do kroku 7. |
| B17-15 | MINOR | 73 | Chybí `attestations: write`, `tools/oidc_env.sh`, runner, kola cp312. | Doplnit do kroku 8. |
| B17-16 | MINOR | 40, 140 | Souhlas vlastníka a rozsah brány. | Doplnit. |
| B17-17 | MINOR | 48 | `ds-release` bez „main only, no admin bypass". | Doplnit. |
| B17-18 | MINOR | 96 | Chybí jméno tagu a způsob hashování. | Doplnit. |
| B17-19 | MINOR | 107, 13, 109 | Krok 15 nemá předání vlastníkovi; jedno schválení na 16 releasů proti „každý release". | Sjednotit. |
| B17-20 | MINOR | 109–111 | Běh spuštěný, dokud je alarm z minulého běhu v `ALARM`, nevyvolá událost. | Čekat na `OK`; určit statistiku alarmu trvání. |
| B17-21 | MINOR | 74, 103 | Kdo po rollbacku opraví `alias#live`. | Určit; položku psát před přesunem aliasu. |
| B17-22 | MINOR | 62, 72 | Manifest nemůže nést hash vlastní atestace. | Pořadí: atestace modelu, manifest, atestace manifestu, upload. |
| B17-23 | MINOR | 82, 88 | Vývoj promptu sdílí suite s finálním během. | Vlastní suite a `config_hash` na iteraci. |
| B17-24 | MINOR | 117 | Rameno `cascade` na 1 000 úlohách nemá odpovědi LLM ani rozpočet; není v enumu `arm`. | Hodnotit jen na 200 úlohách, nebo eskalace bez volání. |
| B17-25 | MINOR | různé | Krok 20 mimo „0–19"; „MLflow" má být „MLflow App"; Iceberg nemá sondu; živý prefix není SHOULD; p0 z kalibračních labelů. | Opravit jednotlivě. |

### Brief 18 (1 blokující, 13 větších, 11 drobných)

| ID | Záv. | Řádek | Rozpor | Oprava |
|---|---|---|---|---|
| B18-01 | BLOCKER | 48, 56, 72 | Živý běh před tagem plánu. | Tag `plan-b18-v1` před `evals-live.yml`. |
| B18-02 | MAJOR | 121 | Otázky 5 až 7 se rozhodují pozdě. | Rozhodnout před Session A. |
| B18-03 | MAJOR | 55, 57, 60 | Konečná politika se nedostane do nasazené funkce. | Říct, odkud ji `rl-ds-decide` čte, nebo přidat druhý apply. |
| B18-04 | MAJOR | 78 | Kroky vlastníka jsou podpočítané (merge na `main`, druhé spuštění). | Doplnit a přepočítat čekání. |
| B18-05 | MAJOR | celý plán | Chybí bezpečnostní brána a čas na ni. | Přidat ke krokům A1, A2, A7, B1, B5, B6, B7. |
| B18-06 | MAJOR | 55 | Terraform bez povinných náležitostí. | Doplnit do B1. |
| B18-07 | MAJOR | 55, 76 | Žádný úklid stacku. | Destroy, skript na zbytky, rozhodnutí o holdout bucketu. |
| B18-08 | MAJOR | 55 | Test odepřeného čtení v B1 session neprovede a bucket je prázdný. | Přesunout do B5, určit, kdo spouští. |
| B18-09 | MAJOR | 35 | Zákaz čtení holdoutu se má ověřit v částech politik, kde Deny být nesmí. | Deny v bucket policy stacku `18-decide`. |
| B18-10 | MAJOR | 59 | Leak test jen v B5. | Přidat do A6. |
| B18-11 | MAJOR | 57, 91 | Chybí baseline bez modelu a pozitivní kontrola. | Ramena `rules`, `majority` nebo náhodný odklad; podstrčený label. |
| B18-12 | MAJOR | 42 | Plán nemá strany testu, pravidlo zastavení, detekovatelný rozdíl; delta není číslem. | Doplnit (z čísel vychází 0,05). |
| B18-13 | MAJOR | 56, 90 | Kalibrační labely čte dřív Brief 17. | Přepsat kontrolu a nechat Brief 17 potvrdit. |
| B18-14 | MAJOR | 5, 123 | Zadání není uložené. | `brief-18/BRIEF.md` a `PLAN.md`. |
| B18-15 | MINOR | 61 | Brief 16 se o workflow dozví až v B7. | Přesunout do A1. |
| B18-16 | MINOR | 46–48 | Živý běh závisí na Session B Briefu 16. | Doplnit podmínku. |
| B18-17 | MINOR | 37, 47 | Zlaté případy v Session A ještě nejsou; chybí `cp_interval`. | A3 testuje případ z interfaces, B0 celý soubor. |
| B18-18 | MINOR | 41, 84 | Kontrola A7 odporuje vlastnímu přepočtu (0,057 proti 0,05). | Tolerance, horizont a chybovosti. |
| B18-19 | MINOR | 93, 40, 57, 59, 76 | Názvy mimo interfaces (`policy_sha256`, `.json` výsledky, hodnota `certified`). | ADR a návrh Briefu 16. |
| B18-20 | MINOR | — | Plán nejmenuje prefixy, namespace, tag, klíč stavu, cache 10 s, limity Lambdy. | Přidat tabulku jmen. |
| B18-21 | MINOR | 109 | Seznam výstupů bez `ci/offline.sh`, `BRIEF.md`, `PLAN.md`. | Doplnit. |
| B18-22 | MINOR | 39 | Kalibrační report na skutečných datech nemá krok. | Přidat do B3. |
| B18-23 | MINOR | 59 | Výsledky holdoutu po úlohách by prozradily labely. | Výslovně jen souhrnné počty. |
| B18-24 | MINOR | 115, 5 | Zaškrtnuté „otázky rozhodnuté" vedle otevřených; staré číslo `brief-03.md`. | Opravit. |
| B18-25 | MINOR | 74 | Riziko 4 jde dopočítat z priorů (0,14 a 0,10). | Dopočítat; formulaci o mezi dát do B7. |

### Brief 19 (1 blokující, 10 větších, 14 drobných)

| ID | Záv. | Řádek | Rozpor | Oprava |
|---|---|---|---|---|
| B19-01 | BLOCKER | 60, 63, 69 | EventBridge Scheduler proti jedinému `iam:PassRole`. | Pravidlo EventBridge se `schedule_expression`. |
| B19-02 | MAJOR | 58 | Plán nikde nejmenuje `eval-result-v1` ani převod proudu na jeho pole. | Doplnit převod; pro zpoždění navrhnout vedlejší soubor. |
| B19-03 | MAJOR | 61 | Živé výsledky jen jako artefakt jobu. | Zapsat do `drill/<drill_run_id>/` a pull requestem do `results/`. |
| B19-04 | MAJOR | 44 | Mez přes 1 800 slitých dávek, jednotka je proud. | Estimand po proudech, nebo odchylka v ADR. |
| B19-05 | MAJOR | 63 | Chybí část pro `rl-ds-operator`. | Přidat s přesnými názvy. |
| B19-06 | MAJOR | 62 | Devátý běh (vypnutý monitor) nemá konec ani důkaz; role nesmí číst alarmy. | Timeout; stav alarmů přečte vlastník. |
| B19-07 | MAJOR | 100 | Demo přehraje drift proud před tagem. | Vývojový proud mimo split `drift`, nebo až za Bránu 2. |
| B19-08 | MAJOR | 38 | Řádky sady nejsou v Gitu; odchylka není schválená. | ADR a řádek v interfaces §4. |
| B19-09 | MAJOR | 103 | Brána 1 nejmenuje `16-base`. | Doplnit. |
| B19-10 | MAJOR | 45 | Neúplný obsah plánu; H v dávkách, nebo v označených dávkách. | Rozšířit požadavek 10. |
| B19-11 | MAJOR | 109 | Terraform bez náležitostí, žádná akceptace stacku. | Doplnit. |
| B19-12 | MINOR | 113 | Chybí teardown a kontrola zbytků. | Přidat do B7. |
| B19-13 | MINOR | 63 | Vlastní metriku nelze smazat; sondová se počítá do limitu. | Přepsat na „zapíše jeden datový bod". |
| B19-14 | MINOR | 110 | Workflow bez souhlasu vlastníka, brány a `tools/oidc_env.sh`. | Doplnit do B4. |
| B19-15 | MINOR | 94 | Chybí test kontrolní hodnoty seedu, runner, WSL, hashe závislostí. | Doplnit do A3. |
| B19-16 | MINOR | 40 | Nejasné, zda CUSUM patří do 12 kanálů; pevná hladina proti kalibrovaným limitům. | Vyjasnit. |
| B19-17 | MINOR | 36 | Manifest nemá pole se zasaženým příznakem. | Pole `channel`, nebo pevně v `dgp.yaml`. |
| B19-18 | MINOR | 39 | Oddělené řádky labelů a plnění polí `inference-log-v1` plán neuvádí. | Tabulka plnění polí. |
| B19-19 | MINOR | 61 | Evidence ID se nepoužívají; tvar `drill_run_id` není definován. | Navrhnout Briefu 16. |
| B19-20 | MINOR | 59, 8 | Holé podíly bez „k z n"; „odpovídá na návrh Annex 22" zní jako shoda. | Formulace „modelled on draft…"; osnova README. |
| B19-21 | MINOR | 5 | Zadání v repozitáři není. | `brief-19/BRIEF.md` a `PLAN.md`. |
| B19-22 | MINOR | 137, 140, 142, 3 | Otázky, které reference už zodpovídá; „hotovo" vedle blokujících otázek. | Uzavřít. |
| B19-23 | MINOR | 141 | Pátý alarm bez schváleného názvu, nad limit, trénink 2 týdny. | Rozhodne vlastník. |
| B19-24 | MINOR | 117 | Cizí data bez „mimo Git, připnutý commit, checksum"; denní náklady jsou reálná data účtu. | Doplnit, nebo vypustit. |
| B19-25 | MINOR | 101 | Leak test nepokrývá `dgp.yaml`, obsah zipu ani pole řádků. | Rozšířit. |

### Brief 20 (1 blokující, 8 větších, 16 drobných)

| ID | Záv. | Řádek | Rozpor | Oprava |
|---|---|---|---|---|
| B20-01 | BLOCKER | 125, 71, 103 | Kód od modelu běží mimo hranici. | Vše přes `rl-ds-analyst` a `lambda`. |
| B20-02 | MAJOR | 106, 113 | Hlavní měření (krok 14) před plánem (krok 16). | Plán a tag před krok 14, doplnit estimand vrstvy. |
| B20-03 | MAJOR | 116, 120 | 1 800 volání je 225 minut fronty, v rozvrhu zbývá 110. | Vyhodnocovací fáze po živém běhu, počítat s `--resume`. |
| B20-04 | MAJOR | 120, 142 | Živé nácviky souběžně s měřeným během na téže funkci. | Spouštět jen mimo okno živého běhu. |
| B20-05 | MAJOR | 65, 92 | Dva kontrakty, jedno pole `contract_sha256`. | Rozhodnout před krokem 3; druhý hash navrhnout Briefu 16. |
| B20-06 | MAJOR | 94, 107 | 300 mutantů neodpovídá tvaru „řádek na úlohu, rameno, pokus". | Typ mutanta jako `arm`; jednotka shlukovaná po otázkách. |
| B20-07 | MAJOR | 129, 162 | 79 % je jednostranná mez, ostatní čísla oboustranná (75,3 %). | V tabulkách `cp_interval`; 79 % jen s popiskem. |
| B20-08 | MAJOR | 5 | Zadání v repozitáři není, plán je jinde. | `brief-20/BRIEF.md` a `PLAN.md`. |
| B20-09 | MAJOR | 65, 67, 76 | Stack se aplikuje dřív, než existuje obsah balíčku. | Apply až po kroku 9, nebo vyjmenovat každé nasazení. |
| B20-10 | MINOR | 136 | Náhradní cesta je v kroku „ze zbylého času". | Větev „probe no-go" s upravenou akceptací. |
| B20-11 | MINOR | 45 | Sonda užší než test 2 (čtyři pokusy zevnitř). | Doplnit; označit placené volání. |
| B20-12 | MINOR | 66 | Neúplné kontroly Terraformu. | Doplnit do kroku 6. |
| B20-13 | MINOR | 131 | Chybí teardown a kontrola zbytků. | Přidat. |
| B20-14 | MINOR | 112 | Přepínač testován jen jako „vypnuto". | Test nečitelného parametru a jiné hodnoty. |
| B20-15 | MINOR | 130 | `ci/offline.sh` bez validace fixtures, hashů sad a golden případů. | Doplnit. |
| B20-16 | MINOR | 49 | Seed rule bez kontrolní hodnoty. | Přidat test. |
| B20-17 | MINOR | 71, 111 | Chybí `outcome = escalated`. | Určit pro zablokovanou odpověď. |
| B20-18 | MINOR | 113 | Plán bez pravidla zastavení, stropu a jména tagu. | Doplnit. |
| B20-19 | MINOR | 116 | Strop nenechává místo na kouřová volání. | Opakování nejvýš 1 500 volání. |
| B20-20 | MINOR | 116 | Resume rozdělaného běhu není popsané. | Řádky psát po dokončení běhu; offline test. |
| B20-21 | MINOR | 146 | „Šest otázek na rodinu" platí jen pro rodiny pastí. | Upřesnit. |
| B20-22 | MINOR | 154 | Zpráva Briefu 16 bez stavby a nahrání zipů. | Přidat. |
| B20-23 | MINOR | 136 | Volitelná rodina na cizích datech bez podmínek. | Připsat podmínky. |
| B20-24 | MINOR | 129, 107 | Nuly bez pojmenované pozitivní kontroly. | Stejný útok na `local`; zablokovaní mutanti. |
| B20-25 | MINOR | 39, 149, 5 | Zastaralé předpoklady a staré číslo `brief-05.md`. | Přepsat na odkazy. |

### Průřezové nálezy (1 blokující, 15 větších, 14 drobných)

X-01 až X-16 jsou zapracované v oddílech „Blokující nálezy", „Témata" a „Rozhodnutí". Drobné:

| ID | Rozpor | Oprava |
|---|---|---|
| X-17 | Pořadí živých běhů mezi briefy není určené. | Vlastník zapíše do `docs/lab-settings.md`. |
| X-18 | Testy sondy 4 a 7 má Brief 16 i 17; testy 6b, 11, 14 nemá nikdo. | Brief 16 vede tabulku. |
| X-19 | Alarmy: 7 pevných, s pásmem 10, s třetím alarmem Briefu 17 už 11. | Rozhodne vlastník. |
| X-20 | `ci.yml` má pevný job na brief dřív, než ostatní mají `offline.sh`. | Každý brief commitne první den minimální `ci/offline.sh`. |
| X-21 | Cesta výsledků z `runs/` do Gitu není popsaná. | Brief 16 určí jednu. |
| X-22 | Jednostranná mez proti oboustrannému intervalu. | Každá tabulka jmenuje funkci. |
| X-23 | Význam `source` u měření bez modelu. | Brief 16 definuje `sim`, `measured`, `real`. |
| X-24 | Kde běží Terraform testy a golden testy politik. | Brief 16 určí jeden job. |
| X-25 | Vynucený tool u Nova Lite nemá sondu pro Brief 17. | Sonda uloží fixture pro všechny. |
| X-26 | Tvar položky `alias#live` není popsán. | Schéma v `brief-17/contracts/`. |
| X-27 | Úklid a závěrečná stavba webu. | Brief 16 přidá závěrečný krok. |
| X-28 | Staré číslování v `brief-18.md:5` a `brief-20.md:5`; český kořenový README. | Odstranit při přesunu. |
| X-29 | Rozpory uvnitř reference. | Viz oddíl výše. |
| X-30 | Náhrada za test 2 vede na službu, která je jen SHOULD. | Rozhodne vlastník. |

## Co je v pořádku

- **Služby:** MUST cesty všech pěti plánů používají jen povolené služby. Zipy se vejdou: 129 MB (Brief 17), 164 MB (Brief 19), 187 MB po ořezu (Brief 20), vše přes S3 nad 50 MB.
- **Názvy:** role, workflow, prostředí, stacky, parametry SSM, tabulky, funkce, alarmy, prefixy a jejich zapisovatelé souhlasí s interfaces §3.
- **Sady:** velikosti `triage-v1`, `triage-llm-v1`, `stream-v1` a `analysis-v1` souhlasí s interfaces §4. 200 golden a 800 zbylých kalibračních úloh je mezi Briefy 17 a 18 shodně.
- **Rozpočet:** stropy volání dávají 9 400, plánovaná volání se vejdou, plánované náklady jsou pod stropy.
- **Statistika:** subagenti přepočítali meze Clopper-Pearson, McNemar, CUSUM a sílu testů; až na dvě místa (B18-18, B20-07) sedí.
- **Kroky vlastníka:** apply, destroy, sonda, tagy, živé běhy a schválení jsou vlastníkovi přiřazené.
- **Závislosti:** Briefy 17 a 18 nejsou v kruhu. `rl-ds-analyst` model nevolá, Bedrock volá jen `rl-ds-ci-eval` a sonda.
- **Citlivé údaje:** v souborech není e-mail, číslo účtu ani cesta s uživatelským jménem.

## Co nešlo ověřit

- Shodu plánů 17 až 20 s původními zadáními a verze v `docs/lab-settings.md`: ty texty v repozitáři nejsou.
- Vše, co stack značí „check": funkce ve VPC na Free plánu, účinek `enable_dns_support = false`, souběh a paměť Lambdy, kvóty. Rozhodne sonda.
- Paměť, timeout a velikost zipů funkcí `rl-ds-model`, `rl-ds-decide`, `rl-ds-audit`, `rl-ds-monitor`, `rl-ds-analyst`: plány je neuvádějí.
- Počet a rozměry vlastních metrik proti limitu 10, a zda z limitů ubírají zdroje `project51`.
- Zda `rl-ds-decide` volá `rl-ds-model`, nebo si model načítá sám.
- Odkud je 40 drillových streamů Briefu 18 a na kterých úlohách běží jeho 1 600 volání.
- Zda stacky aplikuje `terraform.yml` rolí `rl-ds-ci-apply`, nebo vlastník lokálně.
- Dostupnost EventBridge Scheduler na Free plánu (stack ho neuvádí).

## Hodnoty z reference pro opravy

Opakují se ve více nálezech. Jsou opsané ze tří referenčních textů; kde tu hodnota chybí, nehádat a zapsat otevřenou otázku.

- **Stav Terraformu:** bucket `tfstate-<account>-eu-north-1`, klíč `project52/brief-NN/<root>/terraform.tfstate`, `use_lockfile = true`, partial backend, commitnutý lock file. Jiný stack se čte jménem zdroje, nikdy přes remote state.
- **Verze:** Terraform 1.17.0; AWS provider `>= 6.75.0, < 7.0.0`, zamčený na 6.75.0; Python 3.12 na x86_64; runner `ubuntu-24.04`; závislosti s hashi (`pip install --require-hashes --no-deps`), kola cp312 manylinux x86_64.
- **Po každé změně Terraformu:** `fmt -check -recursive`, `init -backend=false -lockfile=readonly`, `validate`, `test` s mock providerem. Před apply dostane vlastník souhrn plánu (vytvořeno, změněno, zrušeno) a odhad měsíční ceny. Apply a destroy dělá jen vlastník.
- **Lambda:** zip, Python 3.12, x86_64; paměť nejvýš 2 048 MB, dokud sonda 1 neřekne víc; nikdy `reserved_concurrent_executions`; zip nad 50 MB přes S3 v `packages/<stack>/` bucketu `rl-ds-registry`, kam zapisuje jen `rl-ds-ci-apply`; rozbalený balík nejvýš 250 MB.
- **Po destroy zůstává mimo stav:** log groups vytvořené Lambdou, verze objektů, anomaly model, verze modelů SageMaker. Každý stack má teardown skript a kontrolu zbytků.
- **Plán měření:** `brief-NN/plan/analysis-plan-v1.yaml` (Brief 17: `release-plan-v1.yaml`). Obsahuje estimand, jednotku, test a jeho strany, pravidlo zastavení, detekovatelný rozdíl a strop volání. `plan_sha256` je SHA-256 kanonického tvaru (seřazené klíče, LF). Vlastník taguje commit `plan-b<NN>-v1` před prvním živým voláním, drillem nebo použitím labelů, které plán chrání. Pozdější změna je nová verze a řádek v tabulce odchylek. Každý řádek výsledků nese `plan_sha256`.
- **Živá volání modelu:** jen přes `evals-live.yml` s rolí `rl-ds-ci-eval`, které volá `brief-NN/evals/run_live.sh <suite> [--resume <run_id>]`. Nejvýš 8 volání za minutu, jedno po druhém. Job končí po 300 minutách nebo 2 400 voláních s kódem 75 a spouští se znovu. Resume: jeden řádek na `suite_id`, `task_id`, `arm`, `trial_no`; volání s řádkem se neopakuje. Stropy včetně kouřových volání: 2 000, 1 800, 2 000, 0, 3 600. `suite_id` má tvar `b<NN>-<suite>`.
- **Role a workflow:** jedna role se přebírá z jednoho souboru workflow. Část, která rozšiřuje roli Briefu 16 (`<role>.brief-NN.json.tftpl`), má jen Allow, přesné názvy zdrojů, nikdy `rl-ds-*`, žádný `iam:PassRole`. Jediný `iam:PassRole` (role `rl-ds-fn-*`, jen pro Lambdu) je v bootstrapu Briefu 16. Vlastní workflow, nový název nebo krok nasazení je zpráva session Briefu 16; změna mimo `brief-NN/` chce předem souhlas vlastníka.
- **Prostředí GitHubu:** `ds`, `ds-release`, `ds-holdout`: vlastník je povinný reviewer, jen `main`, bez admin bypassu.
- **Bezpečnostní brána `public-repo-security`:** před commitem, který mění `.github/workflows/`, `.claude/`, `.gitignore`, nebo v briefu `bootstrap/`, `infra/`, `handover/`, `evals/`, `sandbox/`, politiky, záznamy, fixtures, výsledky, `tools/`, `ops/` nebo `probe.yaml`; a před každým pushem. Důkazy z AWS se před uložením maskují (`<ACCT>`).
- **`ci/offline.sh`:** bez AWS, `boto3`, tajemství a proměnných `AWS_*`; validuje každou fixture proti schématu; kontroluje připnuté hashe sad; testuje vlastní pomocnou funkci proti každému případu `stats-golden-v1`; obsahuje leak test.
- **Leak pravidlo:** žádný testovaný systém nečte labely, `dgp.yaml`, manifest drillu ani holdout. Nic, co čte (klíč, název souboru, ID, prompt), nejmenuje očekávaný label, třídu chyby ani past.
- **Měření:** jednotka je úloha, otázka, proud nebo běh drillu, nikdy pokus. Vedle každého modelu nebo agenta baseline bez modelu, metoda, která musí selhat, a pozitivní kontrola pro každou nulu. Výsledky `sim`, `measured` a `real` se neslévají. Počty jako „31 z 40" s přesným intervalem.
- **Výsledky:** `brief-NN/results/*.ndjson` ve tvaru `eval-result-v1`, jeden řádek na úlohu, rameno a pokus, zapsané nástrojem, který měřil; bez textu promptů a odpovědí.
- **Pořadí README:** problem; decision; metric and plan before the score; baseline; counts with intervals; cost; failures; what it does not show; one run command; AI assistance.
- **Formulace:** simulace „odhaduje" nebo „ukazuje", nikdy „dokazuje"; plán je „pre-specified, hashed and tagged"; mez je „certified under the stated assumptions on this data"; canary běží na „replayed requests"; nikdy „compliant" ani „validated".

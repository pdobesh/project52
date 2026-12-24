# Rozhodnutí vlastníka pro Briefy 16 až 20

Stav k 24. 12. 2026. Sloučeno z oddílů „Otevřené otázky" pěti opravených plánů (tehdy v `briefs/`, dnes `brief-NN/PLAN.md`). Stejná otázka z více plánů je tu jednou. Seřazeno podle toho, co blokuje start.

- **Návrh** je výchozí volba, kterou navrhla session daného briefu. Není to rozhodnutí.
- **Doporučení** je moje, jen tam, kde se návrhy sessions rozcházejí nebo kde na otázku odpovídá reference.
- **Zdroj** říká, kde otázka v plánech je (R = otázka Briefu 16, q = číslo otázky v plánu, B a X = nález kontroly).

Otázek je 36: 7 blokuje všechny briefy, 13 blokuje Session A jednoho briefu, 13 je potřeba před apply, živým během nebo úklidem a 3 mohou počkat.

## Rozhodnuto vlastníkem 24. 12. 2026

Body 1 až 8 z tabulek níže jsou rozhodnuté. Tabulky A a B je dál uvádějí v původním znění otázky; platí to, co stojí tady.

1. **Referenční soubory a zadání.** `CLAUDE.md`, `ds-interfaces-v1.md`, `reference-ds-stack.md` a `brief-NN/BRIEF.md` jsou v repozitáři jako originály. `docs/lab-settings.md` je návrh a platí až po schválení vlastníkem. Z textu vloženého do konverzací se nic nepřepisuje.
2. **Uspořádání.** Zadání zůstává jako `brief-NN/BRIEF.md` beze změny. Plány jsou přesunuté z `briefs/brief-NN.md` do `brief-NN/PLAN.md`, složka `briefs/` už neexistuje a odkazy v kořenovém `README.md` jsou opravené. Čísla řádků v `review/konzistence-2026-12-24.md` se vztahují ke znění plánů před opravami.
3. **Připnuté commity.** Brief 5 je `project45`, Brief 10 je `project50`. Připíná se dnešní HEAD:
   - `project45`: `52795ded204d1c1bb8aeec3abb54106c61156360`
   - `project51`: `19d80902dc57a49c93a1fffca4c9548121f98d4f` (plán Briefu 16 uváděl starší `5add832`; pracovní strom `project51` má navíc necommitnuté změny, které do připnutí nepatří)
   - `project50` se zatím nepřipíná, viz bod 8.
4. **Převzaté nástroje.** Berou se skutečné cesty v `project51` pod `brief-11/`. V `project52` budou nástroje v `tools/`.
5. **Kdo aplikuje co.** Bootstrap aplikuje vlastník lokálně, stacky jdou přes `terraform.yml`.
6. **Sonda.** Vlna 1: jen čtecí volání, před bootstrapem. Vlna 2: testy, které vytvářejí a mažou, pod `rl-ds-operator` po `16-base`. Výjimka: test Lambdy ve VPC bez rout (test 2) spustí vlastník ručně co nejdřív pod svým profilem a hned ho smaže, protože na něm stojí Brief 20.
7. **Volání modelu ze sondy.** Suite `b16-probe` ve frontě `evals-live.yml` s pevným počtem volání.
8. **Data Briefu 10.** Živá evaluace současné konfigurace Briefu 10 ještě neproběhla. Brief 16 začne jen s daty Briefu 5. Brief 10 se doplní později jako předávka a nesmí nic blokovat.

Dříve v session Briefu 16 rozhodnuto: bod 11, živá volání jdou přes sdílený modul (návrh názvu `brief-16/evalqueue/`), což chce nový řádek v `ds-interfaces-v1.md`.

### Rozhodnuto v sessions briefů (stav 24. 12. 2026 odpoledne)

Opsáno z plánů `brief-NN/PLAN.md`, oddíly „Uzavřené" a „Rozhodnuto". Při rozporu platí plán daného briefu.

| Bod | Rozhodnutí | Kde je zapsané |
|---|---|---|
| 12 | Mimo povinný check běží jen plná mřížka Briefu 16 a čtyři útoky na zdroje z Briefu 20, v nepovinném jobu téhož `ci.yml`. Všechno ostatní zůstává povinné, i 10 000 simulovaných kalibrací Briefu 18. | `brief-16/PLAN.md`, `brief-20/PLAN.md` |
| 19 (část) | Když funkci ve VPC nejde vytvořit, stane se backend `agentcore` MUST; výjimku z pravidel zapíše ADR. Případ „funkce běží, ale některý kanál projde ven" zůstává otevřený. | `brief-20/PLAN.md`, krok 4 |
| 20 | `contract_sha256` patří analytickému kontraktu, nové pole `executor_contract_sha256` kontraktu exekutoru. Zápis do interfaces ještě chybí. | `brief-20/PLAN.md` |
| 31 | Mutanti u 28 otázek bez pasti podle návrhu; stejně tak prosev těchto otázek. | `brief-20/PLAN.md`, kroky 8 a 12 |
| 32 | Pět hodin je čas práce; rodiny pastí smějí psát subagenti. | `brief-20/PLAN.md`, krok 5 |
| 33 | Offline nácviky na `local` už v Session A: ano, když zbude čas. | `brief-20/PLAN.md` |
| 34 | Číslování kroků ve všech pěti plánech je srovnané s `BRIEF.md`. | všech pět plánů |
| 36 | Nadpis „What it proves" zůstal jen v originálu zadání. | `brief-16/PLAN.md` |
| nové | `docs/lab-settings.md` schválen; testy používají `<ACCT>`; rozsah bezpečnostní brány jako v `CLAUDE.md`. | `docs/lab-settings.md` |
| nové | Relace rolí nejvýš 3 600 s, jen `rl-ds-ci-eval` 21 600 s. | `docs/lab-settings.md` |
| nové | `actions/attest` připnutý na SHA, jen pro `model-release.yml`; číselné ID repozitáře a prefix subjektu zapsané. | `docs/lab-settings.md` |
| nové | `iam:PassRole` mají `rl-ds-ci-apply` a `rl-ds-operator`, jen pro `rl-ds-fn-*` a Lambdu. | `brief-16/PLAN.md` |
| nové | Plány Briefů 16, 17, 19 a 20 ve znění porovnaném s originály schváleny. Plán Briefu 18 schválený není (bod 13). | záhlaví plánů |

Z tabulek níže tak zůstávají otevřené body 9, 10, 13 až 18, 19 (druhá část), 21 až 30 a 35.

## A. Blokuje všechny briefy

| # | Rozhodnutí | Návrh sessions | Zdroj |
|---|---|---|---|
| 1 | **Referenční soubory a zadání v repozitáři.** `CLAUDE.md`, `ds-interfaces-v1.md`, `reference-ds-stack.md`, `docs/lab-settings.md` a doslovná zadání pěti briefů. Bez nich žádná session nezačne první krok. | Originály dodá vlastník (vložený text ztratil tabulky). `docs/lab-settings.md` navrhne Brief 16 podle `project51` ke schválení. | 16 R2; 17 q1; 18 q2; 19; 20 q1 |
| 2 | **Uspořádání.** Zadání jako `brief-NN/BRIEF.md` beze změny, plán jako `brief-NN/PLAN.md`. | Ano, při commitu 0. Přesun udělá vlastník, nebo ho zadá sessions. | X-14; všech pět plánů |
| 3 | **Připnuté commity** pro `project51`, Brief 5 a Brief 10. Platí, že Brief 5 je `project45` a Brief 10 `project50`, a které commity se připínají? | Bez návrhu; plán Briefu 16 uvádí dnešní HEAD každého z nich. | 16 R3 |
| 4 | **Cesty převzatých nástrojů v `project51`.** Zadání jmenuje `tools/oidc_env.sh` a `tools/apply.py` v kořeni, skutečně leží pod `brief-11/`. | Vzít skutečné cesty vypsané v plánu Briefu 16. | 16 R4 |
| 5 | **Kdo aplikuje co.** | Bootstrap vlastník lokálně (role pro CI ještě neexistují), stacky přes `terraform.yml`. | 16 R13 |
| 6 | **Sonda: identita a načasování.** Návrhy se rozcházejí: Brief 16 chce `rl-ds-operator` s částmi od každého briefu a dvě vlny (před `16-base` a po něm); Brief 20 chce sondu před bootstrapem; Brief 19 bez rozhodnutí práva nepíše. | **Doporučení:** identitu už dává interfaces §3 (`rl-ds-operator` je „for the owner's probes and manual steps"). Vlna 1: čtecí volání Day-0 pod vlastním profilem vlastníka před bootstrapem. Vlna 2: testy, které vytvářejí a mažou, pod `rl-ds-operator` po bootstrapu a `16-base`. | X-08; 16 B16-10; 17 q2; 18 q10; 19; 20 q5 |
| 7 | **Volání modelu ze sondy.** Reference si odporuje: stack A3 je předepisuje, pravidla vedou každé živé volání přes `evals-live.yml`. Brief 16 navrhuje suite `b16-probe` ve frontě po `16-base`; Brief 20 jedno volání mimo frontu zapsané do `rl-ds-budget`. | **Doporučení:** suite `b16-probe` ve frontě s pevným počtem. Pravidlo jedné fronty zůstane bez výjimky a fronta teď vzniká už v Session A Briefu 16. Sonda není měření, podmínka tagu plánu se na ni nevztahuje. | X-09; 16 R10, B16-02; 18 q10; 20 q5 |

## B. Blokuje Session A jednoho briefu

| # | Brief | Rozhodnutí | Návrh sessions | Zdroj |
|---|---|---|---|---|
| 8 | 16 | **Data Briefu 10.** Existuje výsledek živé evaluace? Bez něj nejde scénář „fitted to Brief 10" ani jeho nová analýza. | Bez návrhu. | 16 R5 |
| 9 | 16 | **Prompty A a B.** Kdo je napíše a čím se liší; musí být v plánu před tagem, tedy před pilotem. | Bez návrhu. | 16 R6 |
| 10 | 16 | **Entropie druhého seedu.** Generátor a úlohy holdoutu jsou veřejné; krátký seed by šel uhodnout zkoušením. | Náhodný seed s aspoň 128 bity. | 16 R12 |
| 11 | 16 | **Rozhraní fronty pro `run_live.sh`.** Sdílený modul, nebo jen popsané rozhraní s ověřovacími případy? | Sdílený modul, aby strop a tempo hlídal jeden kód místo čtyř. Byl by to třetí sdílený balík, tedy nový řádek v interfaces. | X-06 |
| 12 | 16, 18, 20 | **Rozsah povinného checku.** | Povinný job drží deterministické testy, malé simulace a nácviky na `local` kromě čtyř útoků na zdroje (fork bomba, paměťová bomba, nekonečná smyčka, záplava výstupu). Ty a plná mřížka běží v nepovinném jobu. Návrhy Briefů 16 a 20 se shodují. | X-12; 20 q3 |
| 13 | 18 | **Schválení revize plánu Briefu 18.** Obsahuje odchylku od zadání (certifikát před stackem, aby stačil jeden apply) a sessions na 350 a 355 minut místo 300. | Přijmout delší sessions; jinak rozdělit Session B na stavbu a vyhodnocení. | 18 q14 |
| 14 | 18 | **SHOULD a OPTIONAL, druhý cíl X = 0,05.** Kdyby měl být, musí být v plánu před tagem. | Do plánu nepatří. | 18 q4 |
| 15 | 18 | **Definice LLM větve.** Při doslovném pravidle „chybný je kterýkoli pokus" jde certifikovat nejvýš první cut-off. | Čtyři cut-offy podle skóre shody; posuzuje se první vzorek, ostatní slouží jen ke skóre. | 18 q5 |
| 16 | 18 | **Reset mezi streamy drillu a cesta auditních labelů.** | `rl-ds-audit` na začátku streamu sám vrátí režim a vynuluje CUSUM; labely má jen ve svém balíku, `rl-ds-decide` je nedostane. | 18 q6 |
| 17 | 18 | **Drill při výsledku „nic certifikováno".** | Drill proběhne s nejpřísnějším cut-offem označeným jako necertifikovaná politika; README to řekne. | 18 q7 |
| 18 | 17, 18 | **Kalibrační labely.** Co chrání tag `plan-b18-v1`. | Tag chrání 800 nezlatých kalibračních labelů. Brief 17 před tagem čte jen labely 200 golden úloh a písemně potvrdí, že zbylých 800 nečetl. Návrhy obou briefů se shodují. | X-03; 18 q8; 17 D3 |
| 19 | 20 | **Náhrada, když test 2 sondy neprojde** (funkce ve VPC nejde vytvořit). Návrhy se rozcházejí: Brief 16 chce skončit u `local`; Brief 20 chce `agentcore` jako MUST. | **Doporučení:** návrh Briefu 20. Program agenta nesmí běžet na `local`, takže bez `lambda` i `agentcore` by část s agentem nešla změřit vůbec, a stack A3 tuto náhradu sám jmenuje. README pak musí říct, že Code Interpreter v režimu SANDBOX dosáhne na S3. | X-30; 20 q2 |
| 20 | 20 | **Hash kontraktu.** `sandbox-run/v1` má jedno pole `contract_sha256`, kontrakty jsou dva. Rozhodnout před krokem 3. | `contract_sha256` patří analytickému kontraktu; pro kontrakt exekutoru nové pole `executor_contract_sha256`, tedy změna interfaces. | 20 q4 |

## C. Před apply, živým během nebo úklidem

| # | Brief | Rozhodnutí | Návrh sessions | Zdroj |
|---|---|---|---|---|
| 21 | všechny | **Pořadí živých běhů v jedné frontě.** | 16 → 17 → 18 → 20, nikdy vedle fronty `project51`. Brief 16 upozorňuje, že jeho běhy přijdou až po kroku B3, takže přísné pořadí zdrží 17 a 18. **Doporučení:** jeden běh v daný čas; začít smí brief s otagovaným plánem a suitou, která prošla nasucho; při shodě rozhoduje pořadí 16, 17, 18, 20. | X-17 |
| 22 | 17, 19 | **Počet alarmů.** 7 pevných; s pásmovým alarmem Briefu 19 přesně 10 zdarma, s třetím alarmem Briefu 17 už 11. | Zůstat u 7 pevných, pásmo nezavádět. Briefy 16 a 19 se shodují. | X-19 |
| 23 | 19 | **Řádky `stream-v1` mimo Git** (asi 2,2 milionu řádků). | Mimo Git, přestavba ze seedu, ADR a nový řádek v interfaces §4. | B19-08 |
| 24 | 19 | **Délka drift proudů.** Reference ji neuvádí. | 60 dávek. | 19 |
| 25 | 19 | **Tvar `drill_run_id`.** Reference ho nedefinuje. | `dr-<UTC čas>-<8 hex>`, bez typu a čísla proudu. | B19-19 |
| 26 | 19 | **Zpožděné labely jako vstup monitoru.** Monitor přesnosti je číst musí, leak pravidlo labely zakazuje. | Zakázaný je injekční manifest; zpožděné labely úloh jsou povolený vstup. | 19 |
| 27 | 18 | **Názvy mimo interfaces:** `policy_sha256`, souhrnné `certificate-v1.json` a `holdout-score-v1.json`, hodnota režimu `certified`. | Ponechat názvy ze zadání, zapsat ADR, navrhnout doplnění interfaces. | 18 q9 |
| 28 | 17 | **Atributy položek registru** (`candidate`, `previous_version`) a role, která je píše. | Zanést do interfaces podle návrhu D5 v plánu Briefu 17. | B17-11 |
| 29 | 18 | **Test odepřeného čtení holdoutu pod apply rolí.** Chce ručně spouštěný job v `terraform.yml`, tedy změnu mimo `brief-18/`. | Jednorázový job, který zkusí objekt přečíst a očekává odepření. | 18 q12 |
| 30 | 18 | **Holdout bucket při úklidu.** | Po commitu skóre smazat objekt s labely ve všech verzích; bucket zanikne se stackem; položka o čtení se uloží maskovaně. | 18 q11 |
| 31 | 20 | **Mutanti u 28 otázek bez pojmenované pasti.** | Tři různé úpravy ze seznamu; vyřazeného mutanta nahradí další typ, jinak klesne jmenovatel a README to uvede. | 20 q6 |
| 32 | 20 | **Čas.** Je pět hodin čas práce, nebo čas na hodinách? Smí rodiny pastí psát souběžně subagenti? | Bez návrhu. | 20 q7 |
| 33 | 20 | **Offline nácviky na `local` už v Session A**, když zbude čas. | Bez návrhu. | 20 q9 |

## D. Může počkat

| # | Rozhodnutí | Návrh | Zdroj |
|---|---|---|---|
| 34 | **Číslování kroků** v plánech 16, 17 a 20 je odvozené, vložená zadání čísla ztratila. | Vyřeší se bodem 1: porovnat s originály. | 16 R8; 17 q4; 20 q1 |
| 35 | **Úrovně mřížky simulace.** Zadání dává jen rozsahy. | Brief 16 je navrhne v kartě ADEMP. | 16 R9 |
| 36 | **Nadpis „What it proves"** v doslovném zadání Briefu 16. | Ponechat jako citaci; vlastní texty slovo nepoužívají. | B16-22 |

## Co už rozhoduje reference

Tyto otázky v plánech stojí jako otevřené, ale referenční texty na ně odpovídají. Rozhodnutí vlastníka nepotřebují.

- **Prostředí pro `drift-drills.yml` (Brief 19):** žádné. Role `rl-ds-ci-drill` má v interfaces §3 subjekt `ref:refs/heads/main`. Prostředí mají jen apply v `terraform.yml` (`ds`), release v `model-release.yml` (`ds-release`) a `holdout-score.yml` (`ds-holdout`). Výchozí volba `ds` v plánu Briefu 19 tedy neplatí.
- **Znění testu 2 sondy (Brief 20 q12):** funkce Lambda ve VPC bez rout; zevnitř DNS dotaz, TCP spojení na veřejnou adresu, adresa metadat a volání S3. „Go" znamená, že invokace uspěje, 4 ze 4 pokusů selžou a řádek logu dorazí. Když funkci nejde vytvořit, nastupuje backend Code Interpreter.
- **Kontrolní hodnota seed rule (Briefy 19 a 20):** `seed_for(20270101, "triage", "triage-v1", "group", "0")` je 6206899187888021546; první standardní normála toho generátoru je 0.623733.
- **Limit invokace (Brief 20 q12):** data jdou v payloadu do 6 MB nebo ve vrstvě, protože funkce ve VPC nedosáhne na S3.
- **Tři pokusy ramene `llm` v `predictions-v1` (Brief 17):** jeden řádek na úlohu, rameno a pokus, s polem `trial_no`.
- **`cascade` jako rameno (Brief 17):** `arm` v `eval-result-v1` je řetězec bez výčtu, takže `cascade` tam být smí. Výčet `majority`, `rules`, `model`, `llm` má jen `predictions-v1`.
- **Chybějící texty (Brief 16 R11):** tabulka `rl-ds-registry` má klíč `model_id` a sort key `version#<artefact_sha256>` nebo `alias#<name>`; zápis bez přepisu je `If-None-Match`; `run_id` je `b<NN>-<YYYYMMDDTHHMMSSZ>-<8 hex>`; hodinové zdroje pro stráž jsou NAT gateway, interface VPC endpoint, SageMaker endpoint s instancemi, MLflow tracking server, OpenSearch, SnapStart, zákaznický KMS klíč a AppConfig experiment. Dobu platnosti lease reference neuvádí (jen obnovu každou minutu a pole `expires_at`); ta zůstává návrhem Briefu 16.
- **Namespace metrik (Brief 18 q13):** `RL/DS`; alarm `rl-ds-decide-audit`. Název a rozměry metriky reference neuvádí.
- **Termín `16-base` (Brief 20 q10):** podle opraveného plánu Briefu 16 vzniká `16-base` i fronta v jeho Session A hned za bootstrapem, ne v Session B.

## Otázky mezi sessions

Nejsou pro vlastníka; odpoví si je sessions navzájem.

- **17 → 18:** volá `rl-ds-decide` funkci `rl-ds-model`, nebo si model načítá sám? Podle toho musí `17-serve` při replayi běžet. Stačí `predictions-v1` z kroku 14a, tedy před nácvikem?
- **18 → 17:** `predictions-v1` na kalibraci, testu a holdoutu z vydaného artefaktu; `alias#live` na stejný `artefact_sha256`, položka zůstane i po zrušení `17-serve`.
- **17, 18, 19, 20 → 16:** krok sestavení a nahrání zipů do `packages/<stack>/`; mapování `eval-result-v1` po suite a cesta výsledků z `runs/` do Gitu; tabulka testů sondy; kde v CI běží Terraform testy; kontrakt volání fronty.

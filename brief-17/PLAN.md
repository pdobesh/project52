# Brief 17: Release cesta modelu s měřeným rollbackem – plán realizace

Stav: hotovo (znění porovnané s originály vlastník odsouhlasil 2026-12-24 a na jeho pokyn jsou doplněné odpovědi Briefů 16 a 18; rozhodnutí vlastníka z téhož dne zavřela otázky 1, 5, 6 a 8, k rozhodnutí zůstávají 2, 3, 4, 7 a 9 až 12)

Zadání je `brief-17/BRIEF.md` a nemění se. Tento dokument je plán, ne realizace. Přednost před ním mají `CLAUDE.md`, `ds-interfaces-v1.md` (dál *interfaces*) a `reference-ds-stack.md` (dál *stack*). `docs/lab-settings.md` (dál *lab-settings*) vlastník schválil 2026-12-24; u nastavení má také přednost před plánem, u názvů platí interfaces. Rozhodnutí vlastníka jsou v `review/rozhodnuti-vlastnika-2026-12-24.md` (dál *rozhodnutí 1 až 8*) a v oddílu Rozhodnuto (D1 až D9). Označení B17-xx a X-xx odkazuje na nálezy v `review/konzistence-2026-12-24.md`.

## Cíl
Malý klasifikátor pro simulované triage úlohy projde jednou release cestou od připnutého snapshotu dat po obsluhovanou verzi: trénink v GitHub Actions, ONNX artefakt s manifestem a atestací, registr, lidské schválení, brána na 200 golden požadavcích, vážený alias na přehraných požadavcích a automatický rollback. Cesta se nacvičí na 12 záměrně vadných a 4 dobrých releasech a každý nácvik se změří. Druhý v pořadí je scoreboard (majority, rules, model, Nova Lite, cascade).

Ukazuje to release engineering modelu na AWS s Terraformem a GitHub Actions přes OIDC bez uložených klíčů (OWASP LLM04 a LLM05, MITRE ATLAS AML.T0010, AWS Well-Architected: změny přes pipeline a záměrně spouštěný rollback).

## Pro koho
- **Vlastník labu:** schvaluje release plán, každý jednotlivý release a jednou celý nácvik v prostředí `ds-release`; jeho kroky jsou v oddílu [Kroky vlastníka](#kroky-vlastníka). Z README chce vyčíst, kde se vadný release zastavil a za kolik sekund.
- **Session, která bude Brief 17 realizovat:** potřebuje pořadí kroků, podmínky a kontroly.
- **Sessions Briefů 16, 18 a 19:** odebírají předávané soubory (viz Výstupy).

Role se řídí `CLAUDE.md` (B17-13): Claude jen čte a plánuje, vše s vyššími právy dělá vlastník.

## Rozsah
### Součástí je
- Session A (asi 5 h): celá cesta offline na vlastním stubu s mock providerem a release plán připravený k tagu (kroky 0–9 a 12).
- Brána mezi sessions: tag plánu, apply, sonda, skeleton demo (krok 10) a živá volání, až budou splněné podmínky.
- Session B (asi 5 h): zmrazená sada `triage-v1`, první release, předávka pro Brief 18, nácviky, scoreboard, README (kroky 11 a 13–19).
- Role a politiky `rl-ds-ci-train`, `rl-ds-ci-release`, `rl-ds-fn-model`, `rl-ds-fn-model-rollback` a části pro `rl-ds-ci-plan`, `rl-ds-ci-apply` a `rl-ds-operator`.
- Stack `brief-17/infra/17-serve/` a workflow `.github/workflows/model-release.yml`.
- Předávky pro Briefy 16, 18 a 19.

### Součástí není
- SageMaker trénink a endpointy s instancemi, fine-tuning, feature store.
- Detekce driftu (Brief 19). Pravidlo automate-or-escalate a holdout (Brief 18); labely holdoutu se tu nikdy nečtou.
- Reálná incidentní data, povýšení mezi účty.
- Výsledky Briefů 5 a 10: rameno rules je nový kód.
- SHOULD a OPTIONAL položky zadání, dokud nejsou splněné všechny akceptační kontroly.

## Podmínky a pořadí vůči ostatním briefům

Session A nepotřebuje AWS. Vše ostatní čeká na tyto brány (B17-04, B17-05). Kroky a okna vlastníka u Briefu 16 jsou značené podle `brief-16/PLAN.md`.

| Brána | Co za ní čeká | Podmínky |
|---|---|---|
| G0 | první commit | referenční soubory a zadání v repozitáři (splněno); schválené lab-settings (splněno); vlastník zkontroloval připravený `.claude/agents/public-repo-security.md`, bez něj bezpečnostní brána neprošla |
| G1 | tag `plan-b17-v1` | `triage-v1` a `triage-llm-v1` zmrazené (Brief 16: krok 4 a okno vlastníka 2); krok 12 hotový |
| G2 | apply `17-serve` | bootstrap s částmi Briefu 17 a `16-base` aplikované (Brief 16: okno vlastníka 1); testy sondy 1, 3, 4 a 5 z vlny 2 zapsané; `terraform.yml` umí sestavit a nahrát balíky (Brief 16: krok 1) |
| G3 | skeleton demo (krok 10) | G2; `model-release.yml` na `main`; prostředí `ds-release` existuje; test sondy 7 zapsaný; přepínač `/rl/ds/model/enabled` zapnutý |
| G4 | `evals-live.yml` pro Brief 17 | G1; fronta a modul fronty fungují (Brief 16: krok 12 a okno vlastníka 1); suite prošla nasucho; neběží fronta `project51` |
| G5 | Session B, první release | G1 a G3 |
| G6 | `terraform destroy` pro `17-serve` | důkazy uložené a výsledky stažené do Gitu; na replay Briefu 18 se nečeká, protože `rl-ds-decide` funkci `rl-ds-model` nevolá |

**Sonda (rozhodnutí 6).** Vlna 1 jsou jen čtecí volání před bootstrapem; Brief 17 z ní potřebuje limity Lambdy (`get-account-settings` a kvóty) a pro SHOULD položky výpisy Signeru, CodeDeploy a SageMakeru. Všechny jsou ve společném seznamu Day-0 ve stacku A3. Vlna 2 jsou testy, které vytvářejí a mažou, pod `rl-ds-operator` po `16-base`. Test 7 běží až po kroku 8, protože potřebuje token z `model-release.yml`.

## Požadavky

Čísla kroků 0–19 souhlasí s `BRIEF.md`. Krok 12 se proti zadání dělá už v Session A, krok 10 až mezi sessions; krok 14a a odrážky bez čísla jsou doplněné. Časy jsou odhad.

### Před Session A
- Přečíst `CLAUDE.md`, `docs/lab-settings.md`, interfaces a stack.
- Vyžádat souhlas vlastníka se souborem mimo `brief-17/`, tedy s `.github/workflows/model-release.yml`, a oznámit ho session Briefu 16 (B17-16).
- První den commitnout minimální `brief-17/ci/offline.sh`. `ci.yml` má pevný job na každý brief a chybějící skript je chyba, jakmile je ve složce něco víc než `BRIEF.md` a `PLAN.md` (X-20).
- **Bezpečnostní brána** `public-repo-security` běží před každým pushem a před každým commitem, který mění workflow, `bootstrap/`, `infra/`, `handover/`, `evals/`, politiky, záznamy, fixtures, výsledky, `tools/` nebo `probe.yaml` (B17-16). V tomto plánu to platí pro kroky 0, 4, 5, 6, 7, 8, 9, 10, 12, 14, 14a, 15, 16, 17 a 19.

### Session A: celá cesta offline

**Blok A1, asi 45 min. Oprávnění jdou první, protože na ně čeká vlastník.**

0. Sonda a oprávnění.
   - `brief-17/probe.yaml`: testy 1, 3, 4, 5 a 7, testy 8 až 10 pro SHOULD. U každého služba, operace, parametry, co znamená „go“, a označení volání, která zapisují nebo stojí peníze. Testy 4 a 7 má i Brief 16; spouští se jednou podle jeho tabulky, u testu 7 zůstává v Briefu 17 token a atestace z `model-release.yml`.

     | Test | Obsah podle stacku A3 | Proč ho Brief 17 potřebuje |
     |---|---|---|
     | 1 | funkce 2 048 MB, timeout 900 s, dvě verze, alias s vahami, 50 invokací | krok 7, krok 14 |
     | 3 | dvojí `put-object --if-none-match "*"` na jeden klíč | krok 5 |
     | 4 | dvojí podmíněný zápis do DynamoDB | kroky 5 a 14 |
     | 5 | `set-alarm-state` na alarmu zapojeném jako v náčrtu (b); uložit tvar události | krok 9 |
     | 7 | claims tokenu z workflow, `actions/attest`, `gh attestation verify` | krok 8 |

   - `bootstrap/roles.yaml` a jedna šablona na roli v `bootstrap/policies/`. Každá role se přebírá jen z `model-release.yml`; trust podle lab-settings: jen `StringEquals`, `aud = sts.amazonaws.com`, prefix subjektu s číselnými ID, `job_workflow_ref` na soubor v `refs/heads/main`, u prostředí navíc `ref = refs/heads/main`. Relace nejvýš 3 600 s.

     | Role | Subjekt | Smí |
     |---|---|---|
     | `rl-ds-ci-train` | `ref:refs/heads/main` | bucket `rl-ds-registry`: jednorázový zápis do `snapshots/` a `models/`; tabulka `rl-ds-registry`: položky verzí |
     | `rl-ds-ci-release` | `environment:ds-release` | bucket `rl-ds-registry`: číst `models/`, psát `releases/`; bucket `rl-ds-runs`: psát `labels/` a `release-log/`; publikovat, volat a přesouvat alias `rl-ds-model`; položky aliasu; stav alarmů |
     | `rl-ds-fn-model` | Lambda | logy, `inference-log/` v `rl-ds-runs`, parametr `/rl/ds/model/enabled` |
     | `rl-ds-fn-model-rollback` | Lambda | alias `live`, položka aliasu, logy |

   - Části `rl-ds-ci-plan.brief-17.json.tftpl`, `rl-ds-ci-apply.brief-17.json.tftpl` a `rl-ds-operator.brief-17.json.tftpl`: jen Allow, přesné názvy, nikdy `rl-ds-*`, žádný `iam:PassRole`, nejvýš 6 144 znaků. U `rl-ds-ci-plan` a `rl-ds-ci-apply` je část briefu samostatná managed policy. Třetí část zadání nejmenuje; vyplývá z rozhodnutí 6 a obsahuje práva pro testy 1, 3 a 5 a zápis přepínače `/rl/ds/model/enabled`. Zkušební prostředky se jmenují podle návrhu Briefu 16: `rl-ds-probe-<test>` a klíče pod `probe/` (otázka 7). Funkce v testech 1 a 5 dostanou roli `rl-ds-fn-*`, protože jen tu smí operátor předat; návrh je `rl-ds-fn-model-rollback`, jejíž práva na logy pak musí pokrýt i log group zkušební funkce (otázka 7). Role `rl-ds-ci-eval` část nepotřebuje.

   Kontrola: golden soubory politik projdou v CI; žádná politika nedává víc, než říká tabulka.
- Stub: `brief-17/tests/make_stub.py` vygeneruje `tests/fixtures/triage-stub/` (60 případů v 15 skupinách) a vedle něj 20 případů ve tvaru `triage-llm-v1` pro suchý běh živých volání.
   Kontrola: `seed_for(20270101, "triage", "triage-v1", "group", "0")` je 6206899187888021546 a první normála 0.623733; dvojí spuštění dá stejné bajty; fixtures projdou validací schémat.
- Statistická pomocná funkce `brief-17/b17_stats/` (asi 20 řádků): `cp_interval`, `cp_bound`, `mcnemar_exact_p`, `binom_cdf`. Interfaces §5 chce vlastní kód, ne import `evalstats`.
   Kontrola: případ `cp-0-30` z interfaces; po předávce každý případ `stats-golden-v1.json` (krok 11).

**Blok A2, asi 90 min.**

1. Snapshot. `b17_data/snapshot.py`: soubor na split a manifest `data-snapshot/v1` podle interfaces §6; `snapshot_id` je prvních 16 znaků `row_hash_sorted`. Ukládá se jednorázově do `snapshots/<snapshot_id>/`.
   Kontrola: test, že při `group_overlap` různém od 0 skončí chybou.
2. Baseliny. Majority class; pravidla v `b17_rules/` s pevnými prahy na `x_01`–`x_10`, mohou odpovědět `abstain`. Nastavení šumu je v `dgp.yaml`; pravidla ani model ho nečtou.
   Kontrola: commit pravidel je v historii před prvním commitem s tréninkem modelu; README uvádí, na kolika úlohách pravidla selžou.
3. Model. Scaler + logistická regrese, potom histogram gradient boosting; vstupy `x_01`–`x_10`, `f_01`–`f_06`, `service`; ladění vnořené ve skupinové 5-fold CV; trénink i hodnocení na `label_observed`. Uloží se i predikce mimo fold pro celý train (počítá se z nich p0 a práh kaskády, D3). Verze podle stacku A4: `scikit-learn` 1.10.0, `skl2onnx` 1.21.0, `onnx` 1.24.0.
   Kontrola: výpis obsahuje strop z `bayes_p`; test, že žádná skupina není ve dvou foldech.
4. Export a brány. `skl2onnx` → `model.onnx`. Parity gate: na každém testovacím řádku stejný label a rozdíl pravděpodobností nejvýš 1e-5. No-pickle gate: build spadne na jakémkoli pickle nebo joblib souboru. `canonical_sha256` ze zaokrouhlených parametrů v pevném pořadí.
   Kontrola: obě brány mají test, který je záměrně poruší.
5. Manifest a registr. Pořadí v jobu `train` (B17-22): atestace `model.onnx` → `model-manifest/v1` se všemi poli z interfaces §6, kde `attestation_sha256` je hash atestace modelu a `metrics` nese i počty mimo fold pro model a pravidla → atestace manifestu → upload obou souborů do `models/<model_id>/<artefact_sha256>/` s `If-None-Match` → položka `version#<artefact_sha256>` se stavem `candidate` (D5). `model_id` je `triage-clf` jako v příkladech interfaces. Registr tvoří soubory, položka a Git tag, který dělá vlastník po releasu (D4).
   - Schémata: `brief-17/contracts/model-manifest-v1.schema.json` a `brief-17/contracts/data-snapshot-v1.schema.json` (názvy z interfaces, nabídnou se Briefu 16) a schéma položek registru (X-26, název je návrh).
   Kontrola: manifest projde schématem; druhý upload na stejný klíč je odmítnut (výstup se uloží až v AWS, krok 14).
- Leak test v `ci/offline.sh` (B17-07): payload do funkce, prompt pro Nova Lite, klíče v S3, názvy souborů a ID nenesou žádné pole label line z interfaces §4 kromě `task_id`, hodnoty z `dgp.yaml`, manifest nácviku ani jméno vady. Názvy tříd smí být v promptu a v enumu toolu jen jako úplný seznam možností.
   Kontrola: test zachytí záměrně vložený label (kladná kontrola).

**Blok A3, asi 90 min. Obsluha a infrastruktura s mock providerem.**

6. Obslužná funkce `b17_serve/` (handler `b17_serve.handler.handler`): jen `onnxruntime` 1.32.0 a `numpy` 2.5.5, dávka task lines, jeden objekt `inference-log-v1` na invokaci pod `inference-log/dt=<day>/`, nikdy přepsaný. Pole `source` je `replay`, v nácviku `drill`. Když nesedí digest `model.onnx` s manifestem nebo `/rl/ds/model/enabled` není `true` či nejde přečíst (cache nejvýš 10 s), odpovídají pravidla a `fallback` je `true`. Neznámou hodnotu `service` zdravý model ignoruje.
   Kontrola: unit testy tří větví fallbacku a neznámé `service`; řádky projdou schématem `inference-log-v1`; balík bez tréninkového stacku, rozbalený pod 250 MB.
- Balíky funkcí (B17-09). `brief-17/tools/build_package.sh <out_dir>` (rozhraní podle návrhu Briefu 16) staví reprodukovatelné zipy z kol `cp312` manylinux x86_64. První balík `rl-ds-model` obsahuje kód, pravidla a **žádný model**: funkce tedy odpovídá pravidly s `fallback` `true`, `model_id` je pak jméno sady pravidel a `artefact_sha256` hash souboru pravidel, protože pole nesmí být prázdné. Verze 1 je tak bezpečný výchozí stav a první release má kam udělat rollback. Druhý balík je `rl-ds-model-rollback`. Do `packages/17-serve/<sha256>.zip` je nahraje job apply v `terraform.yml` rolí `rl-ds-ci-apply`.
   Kontrola: dvě sestavení dají stejný hash; offline test spustí balík bez modelu.
7. Stack `infra/17-serve/` (B17-14) podle náčrtů (a) a (b) ve stacku A5: `rl-ds-model` (`publish = true`, alias `live`), `rl-ds-model-rollback`, alarmy `rl-ds-model-errors` a `rl-ds-model-duration` na aliasu, jedno pravidlo EventBridge jen na přechod do stavu `ALARM` s cílem v rollback funkci a `aws_lambda_permission` pro `events.amazonaws.com`, parametr, log groups s retencí. Tagy podle lab-settings, `ManagedBy = 17-serve`.
   - `ignore_changes`: u funkce `s3_key` a `source_code_hash`, u aliasu `function_version` a `routing_config`.
   - Parametr `/rl/ds/model/enabled` Terraform založí vypnutý a jeho pozdější hodnotu ignoruje, protože ji mění vlastník (předpoklad, stejně jako v Briefu 19).
   - Terraform 1.17.0, provider `>= 6.75.0, < 7.0.0` zamčený na 6.75.0, commitnutý lock file, partial backend, klíč `project52/brief-17/17-serve/terraform.tfstate`, `use_lockfile = true`. Zdroje `16-base` se čtou jménem, nikdy přes remote state.
   - Bez `reserved_concurrent_executions`. Předpoklad: `rl-ds-model` 1 024 MB a timeout 10 s, `rl-ds-model-rollback` 256 MB a 30 s; potvrdí vlna 1 a test 1. Timeout musí být delší než 2 s, jinak by se vada „pomalý“ projevila jako chyba.
   - Alarm chyb: součet chyb za minutu aspoň 1, jako v náčrtu (b). Alarm trvání (B17-20): p95 za minutu nad 1 000 ms, 1 bod z 1. U obou `treat_missing_data = notBreaching`. Maximum se nepoužívá, protože by ho spustil jediný opožděný požadavek; průměr by vadu při váze 0,10 rozředil asi na 0,2 s.
   - Brief 17 má právě dva alarmy a žádnou vlastní metriku. Alarm jedné verze (`ExecutedVersion`) z poznámky k náčrtu (b) nezavádí (X-19).
   Kontrola: `fmt -check -recursive`, `init -backend=false -lockfile=readonly`, `validate`, `test` s mock providerem ve společném jobu Briefu 16. Vlastník dostane souhrn plánu (vytvořeno, změněno, zrušeno) a odhad měsíční ceny.
8. Workflow `model-release.yml`, spouštěný ručně, `ubuntu-24.04`, `timeout-minutes` na každém jobu, `concurrency` bez rušení běžícího jobu, nahoře `permissions: contents: read`, u checkoutu `persist-credentials: false`, role přes `tools/oidc_env.sh`, závislosti s hashi (B17-15). Jen akce se SHA ze seznamu v lab-settings; model si joby předávají přes `models/`, ne jako artefakt jobu.
   - Job `train`: role `rl-ds-ci-train`, kroky 1–5, `actions/attest` se SHA z lab-settings (v4.2.2, povolená jen v tomto workflow). Práva `id-token: write` a `attestations: write`; `contents` jen `read`.
   - Job `release`: prostředí `ds-release`, role `rl-ds-ci-release`, `gh attestation verify <soubor> -R <owner>/<repo>` s `--signer-workflow <owner>/<repo>/.github/workflows/model-release.yml` a `--source-ref refs/heads/main`, porovnání `artefact_sha256`, reprodukovatelný zip do `releases/<model_id>/<package_sha256>/`, publikace verze, golden brána (krok 13), canary a přesun aliasu (krok 14). Práva `id-token: write` a `attestations: read`. Záznam běhu jde do `release-log/<run_id>/`.
   - Číslo účtu se maskuje dřív, než job vypíše první výstup z AWS: logy veřejného repozitáře jsou veřejné.
   - `brief-17/docs/adr/0001-release-path.md` jmenuje oba joby s `id-token: write` a odchylky od zadání. Lab-settings takové právo dovolují jen jobu, který jmenuje přijaté ADR (otázka 4).
   Kontrola: test workflow souboru na připnuté akce a na práva po jobech.
9. Rollback funkce. Na událost `ALARM` smaže váhy aliasu `live`; když žádné nejsou, nasměruje `live` na `previous_version` z položky aliasu. Potom zapíše do položky aliasu výsledek a časy alarmu a přesunu (B17-21), aby je release job mohl změřit bez práva na logy, a zaloguje jeden řádek s časem.
   Pojistka: událost starší než poslední změna aliasu jen zaloguje. Bez ní by druhá událost téhož releasu (oba alarmy naráz nebo opakované doručení) našla alias už bez vah a vrátila by zdravou verzi o jednu zpět.
   Kontrola: unit testy obou větví a dvojí události; po testu sondy 5 se tvar události v testu nahradí uloženým.
- Maskování důkazů (B17-08). `brief-17/tools/mask_evidence.py` nahradí číslo účtu za `<ACCT>` v ARN, názvech bucketů a výstupech; do Gitu smí jen jeho výstup.
   Kontrola: test s ARN, názvem bucketu a chybovou hláškou. Dvanáctimístné číslo pro test se skládá až za běhu, v Gitu testy používají `<ACCT>`. `ci/offline.sh` spadne, když v `results/` nebo `handover/` najde nemaskované číslo.

**Blok A4, asi 60 min. Release plán a příprava živých volání.**

12. Release plán `plan/release-plan-v1.yaml` (B17-01, B17-02, B17-18). Vlastník ho taguje `plan-b17-v1` dřív než první živé volání, první nácvik a první použití golden labelů. `plan_sha256` je SHA-256 kanonického tvaru (seřazené klíče, LF) a nese ho každý řádek výsledků.
    - **Část release (ze zadání):** golden list a jeho hash (losuje se seed rule z ID kalibračních úloh, bez labelů), pravidlo brány, zdroj p0 a prahu kaskády (D3), váha 0,10, velikost replay 600 + 60, prahy a statistika alarmů, katalog nácviků.
    - **Část scoreboard (doplněná podle `CLAUDE.md`):**

      | Položka | Návrh |
      |---|---|
      | Jednotka | úloha, nikdy pokus |
      | Estimand | rozdíl podílu správných odpovědí proti ramenu rules na týchž úlohách |
      | Primární srovnání | jediné: model proti rules na 1 000 testovacích úlohách `triage-v1` |
      | Test | přesný McNemar, oboustranně 0,05 |
      | Ostatní srovnání | popisná, s intervalem a bez závěru o pořadí |
      | Pravidlo zastavení | pevný počet úloh, žádné průběžné vyhodnocení |
      | Detekovatelný rozdíl (síla 0,80, podíl neshod 0,2 / 0,3 / 0,4) | 1 000 úloh: 4,5 / 5,0 / 6,0 bodu; 200 úloh: 9,5 / 11,5 / 13,0 bodu |
      | `abstain` a neparsovatelná odpověď | `outcome` = `no_answer`, `is_correct` = false, počítá se zvlášť; neparsovatelná má navíc `violation` = true |
      | Strop volání | 1 800 včetně vývoje promptu, opakování a kouřových volání |

    - **Agregace tří pokusů Nova Lite (B17-03):** úloha je správně, když jsou správně aspoň 2 ze 3 pokusů; n = 200. Cena na 1 000 úloh se proto uvádí za tři volání a vedle toho za jedno. Průměr na úlohu se sign-flip testem je tabulka citlivosti.
    - **Výběr promptu:** vítězí iterace s nejvíc správnými z 60 vývojových úloh, při shodě dřívější. Pravidlo je v plánu, takže konečný prompt nepotřebuje novou verzi plánu.
    - Pozdější změna je `release-plan-v2.yaml` s novým tagem a řádek v tabulce odchylek mimo soubor plánu, aby zápis odchylky nezměnil hash.
    Kontrola: test, že dvě serializace téhož plánu dají stejný hash; test, že 600 řádků pokusů dá n = 200 a že interval přes řádky bez klíče úlohy skončí chybou. Řádek 200 úloh sedí s tabulkou v `brief-16/BRIEF.md`; řádek 1 000 je přepočítaný stejnou metodou 2026-12-24.
- Živá volání: `brief-17/evals/run_live.sh <suite> [--resume <run_id>]` se suites `scoreboard` a `prompt-dev-NN`, tedy `suite_id` `b17-scoreboard` a `b17-prompt-dev-NN` (tam je `arm` verze promptu a výsledek nikdy není skóre).
   - Lease, rozpočet, tempo, resume a zápis řádků dělá sdílený modul fronty Briefu 16 (návrh názvu `brief-16/evalqueue/`), na připnutém commitu. K pokusu uloží i řádek `predictions-v1` s názvem třídy, ze kterého v kroku 14a vznikne rameno `llm`. Brief 17 dodá jen úlohy, prompt a vyhodnocení odpovědi a Bedrock sám nevolá.
   - Prompt: jeden vynucený tool s enum argumentem, validace v kódu, počítání porušení. Tvar odpovědi se vezme z fixture sondy.
   - Každá iterace promptu má vlastní suite a `config_hash` (B17-23): klíč pro pokračování je `suite_id`, `task_id`, `arm`, `trial_no`, takže druhá iterace ve stejné suite by se přeskočila.
   Kontrola: ověřovací případy kontraktu z `brief-16/contracts/` proti náhradě modulu bez AWS; běh nasucho na stubu. Do vydání kontraktu (Brief 16, vstupy) se testuje jen prompt a parser.

Rezerva Session A: asi 15 min.

### Mezi sessions

10. Skeleton demo, za bránou G3. Jeden běh workflow na stubu: train, schválení, release, 10 přehraných požadavků přes `live`.
    Kontrola: uložený maskovaný výstup s `ev:model:triage-clf@<16 znaků>`, číslem verze a klíčem objektu inference logu.
- Živé běhy, za bránou G4: nejdřív `prompt-dev-NN`, potom `scoreboard`.

  | Část | Volání | Doba při 8 za minutu |
  |---|---|---|
  | `scoreboard`: 200 úloh × 3 pokusy | 600 | 75 min |
  | `prompt-dev-NN`: nejvýš 10 iterací po 60 | 600 | 75 min |
  | rezerva na opakování a kouřová volání | 600 | 75 min |

  I celý strop 1 800 volání (225 min) se vejde do limitu 300 minut na job. Výsledky stáhne vlastník nástrojem Briefu 16 (`pull_results.py`, návrh). Volání modelu ze sondy jdou přes suite `b16-probe` a do stropu Briefu 17 se nepočítají (rozhodnutí 7).

### Session B: první release, nácviky, scoreboard

**Blok B1, asi 40 min.**

11. Zmrazená data. Zapsat výsledky sondy a dema, přepnout na `brief-16/fixtures/labsim/v1/triage-v1/`, přepsat hashe v `brief-17/config/tasksets.lock.json`, postavit snapshot, natrénovat znovu. Přepnout i `b17_stats/` na celý `stats-golden-v1.json`.
    Kontrola: hashe sedí s manifesty Briefu 16; tag `plan-b17-v1` je starší než první živý řádek.

**Blok B2, asi 75 min.**

13. Golden brána. `handover/golden-ids-v1.txt`: 200 úloh z kalibrace z kroku 12. Release job je pošle přímo nové verzi dřív, než dostane váhu. Zamítnutí při jakékoli chybě invokace nebo při nejvýš k správných, kde k je největší číslo s P(Bin(200, p0) ≤ k) ≤ 0,01.
    - p0 je podíl správných predikcí mimo fold na train (D3). Brána ho počítá z počtů v `metrics` manifestu schváleného modelu, na který ukazuje `alias#live`, protože `rl-ds-ci-release` smí `models/` číst, ale do `release-log/` jen psát.
    - Při prvním releasu schválený model není, použije se p0 kandidáta. Job `train` ho vypíše vedle podílu pravidel, aby ho vlastník viděl před schválením. V nácviku ukazuje `alias#live` pořád na vydaný model, takže p0 i k jsou pro všech 16 běhů stejné.
    Kontrola: unit test na příkladu ze zadání. Přepočítáno 2026-12-24: pro p0 = 170/200 vychází k = 157 (P = 0,0087); pokles na 140/200 se zachytí s pravděpodobností 0,997, na 150/200 s 0,891; s 50 požadavky jen 0,553. Zdravý model brána zamítne asi v 1 releasu ze 100. Další test: kód Briefu 17 čte kalibrační labely jen pro ID z `golden-ids-v1.txt`.
14. Canary na přehraných požadavcích. Alias dá nové verzi váhu 0,10; `b17_release/replay.py` pošle 600 označených syntetických požadavků z testu po jednom a za sebou. Nová verze jich zodpoví asi 60 (48 až 72 v devíti z deseti běhů). Job zapíše zpožděné labely do `labels/dt=<day>/` jako samostatné řádky (`request_id`, `label_observed`, `labelled_at`) a počká tři minuty na alarmy. Pak podmíněně zapíše položku `alias#live` s novou `previous_version` a teprve potom přesune `live` (B17-21): kdyby job mezi oběma kroky skončil, při opačném pořadí by rollback vedl na špatnou verzi. Když váha zmizela, zaznamená rollback a skončí chybou.
    Kontrola: uložený maskovaný manifest, výstup ověření atestace, číslo verze, ID `ev:model`; výstup odmítnutého druhého uploadu a odmítnuté podmíněné aktualizace.
- Zkouška přepínače po prvním releasu: vlastník vypne `/rl/ds/model/enabled`, krátký replay změří čas do první odpovědi s `fallback` `true` a vlastník přepínač zase zapne.
   Kontrola: nejvýš 10 sekund, výstup je uložený.
14a. Předávka pro Brief 18 (B17-06). Job `release` vypíše vydaným artefaktem `predictions-v1` hned po prvním releasu, před nácvikem. Formát podle interfaces §5: jeden řádek na úlohu, rameno a pokus.

    | Rameno | Úlohy | Řádků |
    |---|---|---|
    | `majority`, `rules`, `model` | `triage-v1`: `calibration`, `test` a `holdout` po 1 000 (z holdoutu jen veřejné task lines); `triage-llm-v1`: `calibration` a `test` po 200 | 3 × 3 400 = 10 200 |
    | `llm` | `triage-llm-v1`: `test`, 200 úloh, `trial_no` 1 až 3 | 600 |

    Řádky ramene `llm` vznikají z živého běhu `scoreboard`. Když ještě neproběhl, soubor vyjde bez nich a doplní se novým předáním.
    Od předávky do skórování holdoutu v Briefu 18 se nevydává jiný model: Brief 18 podmiňuje použití predikcí tím, že jejich `artefact_sha256` odpovídá `alias#live`. Výjimka je nácvik v kroku 15, který alias dočasně mění a na konci vrátí; Brief 18 proto smí `alias#live` číst až po něm.
    Kontrola: `artefact_sha256` u ramene `model` se rovná položce `alias#live`; klíč `taskset_sha256`, `task_id`, `arm`, `trial_no` je jedinečný; `p` má šest čísel v pořadí `classes`, nebo null; skript nemá žádný vstup s labely a leak test projde. `DECISIONS.md` potvrdí, že model, pravidla, p0 ani práh kaskády nepoužily labely zbylých 800 kalibračních úloh.

**Blok B3, asi 60 min. Nácvik spustit hned, běží asi dvě hodiny; mezitím pokračovat kroky 16 a 17.**

15. Rollback drill. Režim `drill`: po jednom schválení 12 vadných a 4 dobré releasy v náhodném pořadí. Tři vady po čtyřech bězích: tiše horší (zamíchané labely, má skončit na bráně), pomalý (2 s na požadavek, alarm trvání), pád na neznámé hodnotě `service` (replay přidá 60 takových požadavků, takže aspoň jeden dostane nová verze v 998 z 1 000 běhů; alarm chyb). Předpoklad: dobré releasy mají stejné nastavení a jiný seed, protože nezměněný balík novou verzi nepublikuje.
    - Modely pro nácvik natrénuje, atestuje a uloží job `train` před tím jedním schválením, protože `rl-ds-ci-release` do `models/` psát nesmí. Tiše horší a dobré releasy se liší modelem, „pomalý“ a „pád“ jsou varianty balíku s obslužným kódem (upřesnění plánu, zadání to neurčuje).
    - Každý běh začíná stejně: `live` na vydaném modelu, žádné váhy, oba alarmy ve stavu `OK`. Alarm, který zůstal v `ALARM` z minulého běhu, by novou událost nevyvolal (B17-20).
    - Před každým během si job vezme nové OIDC údaje, protože celý nácvik je delší než relace role, která má podle lab-settings nejvýš 3 600 s.
    - ID běhu ani klíče nejmenují vadu; přiřazení běhu k vadě se zapíše do výsledků až po jeho konci. Návrh tvaru `drill_run_id`: `dr-<UTC čas>-<8 hex>` jako v Briefu 19, důkaz `ev:drill:<drill_run_id>`.
    - Výsledky jdou do `release-log/<run_id>/` a odtud nástrojem `pull_results.py` do `results/b17-drill.ndjson`: `task_id` je `drill_run_id`, `arm` druh vady, časy jsou ve vedlejším souboru.
    - Na konci job vrátí `live` a `alias#live` na vydaný model a ověří shodu s `predictions-v1` (B17-06).
    Kontrola: 16 uložených běhů, u každého kde se zastavil a sloupce tabulky z kroku 18; čas do alarmu a čas od alarmu po alias zvlášť; po nácviku je `artefact_sha256` stejný jako v kroku 14a.
    Odhad: asi 1 h 50 min bez čekání na návrat alarmů do `OK`. Pomalý běh trvá asi 16 min, z toho 7 min samotná brána (200 požadavků po 2 s).
16. Tamper a rebuild. Pět artefaktů (převrácený bajt, bez atestace, atestace z jiného workflow nebo větve, podstrčený soubor pod správným jménem, pickle) musí být odmítnuto před načtením; offline část v `ci/offline.sh` s uloženým bundlem. Pickle se vytváří až za běhu testu v dočasné složce, aby ho nezachytila stráž Briefu 16 (X-11). Rebuild: pět buildů z jednoho commitu a snapshotu.
    Kontrola: 5 z 5 odmítnuto v CI bez AWS a nepoškozený artefakt projde (kladná kontrola); uvedeno, v kolika buildech se `canonical_sha256` shoduje.

**Blok B4, asi 60 min.**

17. Scoreboard podle plánu z kroku 12. Leakage tabulka: jeden model s náhodnými foldy, skupinovými foldy a na čerstvých skupinách. Zadání čeká asi 0,90 s náhodnými a 0,71 se skupinovými foldy; do README jde naměřená hodnota.

    | Rameno | `triage-v1`, test (1 000) | `triage-llm-v1`, test (200) |
    |---|---|---|
    | majority, rules, model | ano | ano |
    | Nova Lite | ne | ano, 3 pokusy |
    | cascade | jen „Escalated“ a „Wrong among non-escalated“, bez volání | úplné hodnocení s uloženými odpověďmi Nova Lite |

    Kaskáda na 1 000 úlohách nemá odpovědi LLM ani rozpočet, proto tam „Correct k of n“ zůstane prázdné s vysvětlením (B17-24); eskalované úlohy mají `outcome` = `escalated`. Rameno `cascade` se do `eval-result-v1` zapisuje normálně, protože `arm` je tam řetězec bez výčtu; do `predictions-v1` nepatří. Srovnání s náhodným odkladem při stejné míře eskalace je na 200 úlohách. Práh kaskády se volí z predikcí mimo fold na train (D3).
    Kontrola: počty „k z n“ s exaktním intervalem, tabulka jmenuje zdroj a použitou funkci (`cp_interval`, nebo `cp_bound`); rozdíl pod detekovatelným rozdílem se neinterpretuje; rozpočtová položka ukazuje nejvýš 1 800 volání.

**Blok B5, asi 45 min.**

18. README. Pořadí oddílů z `CLAUDE.md`: problém; rozhodnutí; metrika a plán před skóre; baseline; počty s intervaly; cena; selhání; co výsledek neukazuje; jeden spouštěcí příkaz; podíl AI. Z tabulek je první release cesta, pak čtyři změřené řádky (čas od schválení po plnou váhu; shodné rebuildy; chybně zastavené dobré releasy; cena za release a za den nečinnosti), pak scoreboard. Sloupce a obě patičky doslova podle kroku 18 zadání.
19. Závěrečné soubory: `DECISIONS.md` (co napsal agent, co vlastník zkontroloval nebo změnil, zamítnuté možnosti, tabulka odchylek), `TALK.md` (název, abstrakt do 100 slov, tři obrázky, jedno selhání, místo, termín), `validation/claims.yaml` (požadavek, riziko, test, cesta k důkazu).
- Předávky zkontrolovat proti schématům a vypsat (viz Výstupy). Na pět otázek „Understanding check“ odpovídá vlastník; podklady jsou v README a `DECISIONS.md`.

Rezerva Session B: asi 20 min.

### Po Session B
- Skóre holdoutu z `brief-18/results/holdout-score-v1.json` doplnit do README, až bude (D9).
- `17-serve` se ruší za bránou G6, tedy hned po uložení důkazů. Položka `alias#live` musí v tabulce zůstat, dokud ji Brief 18 potřebuje. `brief-17/tools/check_leftovers.py` potom vypíše, co zůstalo: log groups, parametr, alarmy, verze objektů v `rl-ds-registry` (`snapshots/`, `models/`, `releases/`, `packages/17-serve/`) a v `rl-ds-runs` (`inference-log/`, `labels/`, `release-log/`), položky registru. Buckety a tabulka patří do `16-base` a ruší se podle pořadí Briefu 16 až po stackách ostatních briefů (X-27).
- **SHOULD**, jen ze zbylého času:
  - AWS Signer a code signing v režimu `Enforce`, po testu 8;
  - CodeDeploy s `LambdaCanary10Percent5Minutes`, po testu 9;
  - SageMaker Model Registry jako zrcadlo se stavem schválení, po testu 10;
  - selekční tabulka: nejlepší z 30 stejných modelů vypadá o 5,6 bodu lepší na 200 validačních řádcích, o 1,2 bodu na 5 000;
  - `brief-17/docs/model-card.md`: určené použití, akceptační kritéria pevná před testem, nezávislost dat, monitoring.
- **OPTIONAL:** SageMaker Serverless Inference (kvóty ověří test 10, zrušit týž den); MLflow App jako pohled na běhy (tuto část testu 10 vede Brief 16); snapshot jako Iceberg tag, který sondu nemá a potřebuje služby mimo seznam v `CLAUDE.md`, takže bez souhlasu vlastníka nezačne (B17-25).

## Kroky vlastníka

**Tvar příkazů.** Každý příkaz pro vlastníka je psaný pro WSL bash podle `CLAUDE.md` a oddílu 1 v `review/nastaveni-z-project50-2026-12-24.md`. Platí to v tomto plánu, README, runboocích, předávkách i v konverzaci:
- nástroje Windows s příponou `.exe` (`aws.exe`, `terraform.exe`), cesty `/mnt/c/...`, spouští se z kořene repozitáře;
- profil jen na jeden příkaz, `WSLENV=AWS_PROFILE AWS_PROFILE=<profil> terraform.exe ...`, nikdy přes `export`;
- blok označený `bash`, víceřádkový příkaz pokračuje zpětným lomítkem, žádná syntaxe PowerShellu ani `cmd`;
- výstup, který se ukládá nebo předává, je bez čísla účtu.

Jméno profilu a interpret Pythonu vlastník zatím neurčil (body P5 a P6 tamtéž, řeší je session Briefu 16). Do té doby se píše `<profil>` a interpret se neuvádí. Kroky v tabulce jsou popsané slovy; přesné příkazy dostane vlastník, až budou nástroje a názvy hotové.

| Pořadí | Krok | Kdy |
|---|---|---|
| 1 | Schválit `model-release.yml` mimo `brief-17/`, přijmout ADR 0001 | před Session A, ADR dřív, než se workflow dostane na `main` |
| 2 | Spustit vlnu 1 sondy | před bootstrapem |
| 3 | Založit prostředí `ds-release`: povinný reviewer, jen `main`, bez admin bypassu (B17-17) | dřív, než se workflow dostane na `main` |
| 4 | Sloučit předávku oprávnění a aplikovat bootstrap lokálně, nejlépe jednou s částmi všech briefů | okno vlastníka 1 Briefu 16 |
| 5 | Spustit vlnu 2 sondy pod `rl-ds-operator` | po `16-base` |
| 6 | Zkontrolovat pravidla, schválit release plán a otagovat commit `plan-b17-v1` | G1 |
| 7 | Aplikovat `17-serve` přes `terraform.yml` a prostředí `ds` | G2 |
| 8 | Spustit test sondy 7, zapnout `/rl/ds/model/enabled`, spustit a schválit demo | G3 |
| 9 | Spustit `evals-live.yml` pro `prompt-dev-NN` a `scoreboard`, stáhnout výsledky | G4 |
| 10 | Spustit a schválit první release; vypnout a zapnout přepínač | krok 14 |
| 11 | Spustit `drill` a jednou ho schválit (B17-19) | krok 15 |
| 12 | Otagovat vydaný model (D4) | po Session B |
| 13 | Zrušit `17-serve` | G6 |

## Odchylky od zadání

Všechny jsou záměrné a zapíšou se do `DECISIONS.md` a ADR 0001.

| Krok | Zadání | Plán | Důvod |
|---|---|---|---|
| 10 | Session A končí demem v AWS. | Session A je offline, demo je mezi sessions. | Role a `16-base` vznikají v Briefu 16 (B17-04). |
| 12 | Release plán se píše v Session B, tag před prvním nácvikem. | Píše se v Session A, tag před prvním živým voláním. | `CLAUDE.md`: plán se taguje před živým během (B17-01, D2). |
| 12 | Plán má jen část release. | Má i měřicí část pro scoreboard. | `CLAUDE.md` vyjmenovává povinný obsah plánu (B17-02). |
| 0, kroky vlastníka | Sonda se spouští až po apply `17-serve`. | Vlna 1 před bootstrapem, vlna 2 po `16-base` a před `17-serve`. | Rozhodnutí 6; test 1 rozhoduje o limitech, které stack nastavuje (B17-05). |
| 0 | Části jen pro `rl-ds-ci-plan` a `rl-ds-ci-apply`. | Navíc část pro `rl-ds-operator`. | Vlna 2 běží pod touto rolí (rozhodnutí 6). |
| 9 | Rollback funkce reaguje na každou událost alarmu. | Událost starší než poslední změna aliasu jen zaloguje. | Druhá událost by vrátila zdravou verzi. |
| 13, 17 | p0 z 800 zbylých kalibračních úloh, práh kaskády z kalibrace. | Obojí z predikcí mimo fold na train. | Labely chrání Brief 18 (X-03, D3). |
| 14 | Přesun `live`, potom položka aliasu. | Nejdřív položka, potom přesun. | Rollback po přerušeném jobu (B17-21, D2). |
| 15 | Zadání neříká, kde vzniknou modely pro nácvik. | Připraví je job `train` před schválením. | `rl-ds-ci-release` smí `models/` jen číst. |
| 14a, 15 | Předání `predictions-v1` nemá krok; stav aliasu po nácviku zadání neurčuje. | Předání hned po releasu, po nácviku návrat na vydaný model. | Brief 18 potřebuje stejný artefakt v predikcích i v registru (B17-06). |
| 17 | Kaskáda na celém testu `triage-v1`. | Na 1 000 úlohách jen dva sloupce, úplně na 200. | Pro 1 000 úloh nejsou odpovědi LLM ani rozpočet (B17-24, D2). |
| 18 | README začíná tabulkou release cesty. | Je první z tabulek, před ní jsou úvodní oddíly. | Pořadí README z `CLAUDE.md`. |
| Předávky | Živý prefix `inference-log/` je předávka pro Brief 19. | Je jen SHOULD. | Interfaces §8. |

## Omezení
- **Čas:** dvě sessions po asi pěti hodinách, k tomu brána mezi sessions, jejíž délku určuje Brief 16 a vlastník. Free plan končí nejpozději 9. 5. 2027.
- **Živá volání:** nejvýš 1 800 včetně vývoje promptu, opakování a kouřových volání, jen přes `evals-live.yml`. Plánovaná cena asi 0,6 USD, strop 3 USD.
- **Přístup:** OIDC bez uložených klíčů. `terraform apply` a `destroy`, sondu, ruční spuštění workflow, schválení, tagy plánu a živé běhy dělá jen vlastník.
- **Obslužná funkce:** jen `onnxruntime` a `numpy` (129 MB rozbalené, 42 MB zip); tréninkový stack (299 MB) se do zipu nevejde, každý krok s featurami proto žije v ONNX grafu. Paměť nejvýš 2 048 MB, dokud sonda neřekne víc.
- **Souběh:** účet má podle neověřeného údaje souběh 10 pro všechny funkce série. Replay, brána i nácvik proto posílají požadavky po jednom a neběží vedle živých běhů jiných briefů.
- **Alias:** nejvýš dvě publikované verze se stejnou rolí, nikdy `$LATEST`.
- **Alarmy:** vyhodnocují se jednou za minutu, detekce tedy trvá minutu a víc, přesun aliasu sekundy.
- **Data:** labely holdoutu se nečtou; labely 200 golden úloh už brána použila, Brief 18 je ze svého certifikátu vynechá.
- **Veřejný repozitář:** každý push je zveřejnění. Bez slova vlastníka se nepushuje; do Gitu ani do logu nesmí číslo účtu, stav Terraformu ani osobní e-mail. Soubory v repozitáři jsou anglicky, plán smí být česky.
- **Konvence:** Region `eu-north-1`, Python 3.12 na x86_64. Výsledky zapisuje nástroj, který měřil; ručně se neupravují.

## Výstupy
- **Sdílené soubory:** `brief-17/ci/offline.sh`, `bootstrap/roles.yaml`, `bootstrap/policies/`, `infra/17-serve/`, `probe.yaml`, `evals/run_live.sh`, `.github/workflows/model-release.yml`.
- **Kód:** `b17_data/`, `b17_rules/`, `b17_stats/`, `b17_serve/`, `b17_release/`, `tests/` se stubem, `tools/` (sestavení balíků, maskování, kontrola zbytků), `contracts/`, `config/tasksets.lock.json`, `plan/release-plan-v1.yaml`.
- **Pro Brief 18:** `handover/predictions-v1.ndjson` (krok 14a), `handover/golden-ids-v1.txt` (krok 12), položka registru `alias#live`. Položka leží v tabulce ze `16-base`, zrušení `17-serve` ji proto nesmaže.
- **Pro Brief 19:** `handover/inference-log-sample-v1.ndjson`; živý prefix `inference-log/` je podle interfaces §8 jen SHOULD.
- **Pro Brief 16:** `tools/build_package.sh`, `results/*.ndjson` (`eval-result-v1`), `validation/claims.yaml`, schémata obou manifestů.
- **Dokumenty:** `README.md`, `DECISIONS.md`, `TALK.md`, `docs/adr/0001-release-path.md`.

## Hotovo, když
Realizace Briefu 17 je hotová, když platí všech sedm akceptačních kontrol zadání a tři doplněné podle kontroly konzistence:
- [ ] CI je zelené bez AWS přihlašovacích údajů: unit testy, parita, no-pickle brána, test překryvu skupin, leak test, validace schémat fixtures a předávek, Terraform testy, offline tamper drill s 5 z 5 odmítnutými (kroky 1–9 a 16).
- [ ] Jeden release na `triage-v1` prošel tréninkem, schválením, bránou, vahou 0,10 a plnou vahou; uložený je manifest, výstup ověření, číslo verze a ID `ev:model` (krok 14).
- [ ] Tabulka nácviků stojí na 16 uložených bězích: 12 vadných a 4 dobré (krok 15).
- [ ] Druhý upload na stejný klíč artefaktu je odmítnut a položka aliasu se mění jen podmíněnou aktualizací; oba výstupy jsou uložené (krok 14).
- [ ] S vypnutým přepínačem funkce do 10 sekund odpovídá pravidly a `fallback` je `true` (zkouška přepínače po kroku 14).
- [ ] Scoreboard ukazuje každé rameno s počty, exaktními intervaly, leakage tabulkou a patičkou; počet shodných rebuildů je uveden (kroky 16–18).
- [ ] Rozpočtová položka ukazuje nejvýš 1 800 živých volání; po `terraform destroy` skript vypíše, co zůstalo (krok 17, po Session B).
- [ ] Tag `plan-b17-v1` je starší než první živé volání a první nácvik; každý řádek výsledků nese jeho `plan_sha256` (doplněno).
- [ ] Po nácviku `alias#live` ukazuje na artefakt, ze kterého vznikly `predictions-v1` (doplněno).
- [ ] V Gitu není nemaskované číslo účtu (doplněno).

Kontrola bez důkazu se počítá jako nesplněná, s uvedeným důvodem.

## Rozhodnuto
Rozhodnutí 1 až 8 pro celou sérii jsou v `review/rozhodnuti-vlastnika-2026-12-24.md`. Pro Brief 17 vlastník potvrdil 2026-12-24 navíc:

- **D1. Uspořádání (B17-12).** Hotovo: zadání je v `brief-17/BRIEF.md`, plán v `brief-17/PLAN.md`.
- **D2. Čtyři odchylky od zadání:** tag plánu v Session A, sonda před apply, položka aliasu před přesunem, kaskáda na 200 úlohách (viz tabulka odchylek).
- **D3. Zdroj p0 a prahu kaskády (X-03, B17-25).** Obojí z predikcí mimo fold ve skupinové CV na train; kalibrační labely čte Brief 17 jen u 200 golden úloh.
  - p0 a k se určí jednou, z prvního modelu, který vlastník schválí. Kdyby se p0 počítalo z každého kandidáta zvlášť, model natrénovaný na zamíchaných labelech by prošel proti vlastnímu p0.
  - Omezení, které patří do README: train má čtyři varianty na skupinu a kalibrace jednu, takže se p0 může od kalibrace mírně lišit.
- **D4. Git tag modelu (B17-10).** Dělá ho vlastník po releasu. Job `train` nemá `contents: write`.
- **D5. Schéma položek registru (B17-11, X-26).** Tabulka `rl-ds-registry` má podle interfaces §3 klíč `model_id` a sort key `version#<artefact_sha256>` nebo `alias#<name>`. Ostatní atributy interfaces neuvádějí:
  - `version#<artefact_sha256>` píše jen `rl-ds-ci-train`, jednou a podmíněně: `artefact_sha256`, `canonical_sha256`, `snapshot_id`, klíč manifestu, commit, `status` = `candidate`, čas. Položka se už nemění, protože `rl-ds-ci-release` má podle zadání právo jen na položky aliasu; další stav se čte z `release-log/`.
  - `alias#live` píše `rl-ds-ci-release` a `rl-ds-fn-model-rollback`: `artefact_sha256`, `version`, `previous_artefact_sha256`, `previous_version`, `state` (`canary`, `live`, `rolled_back`), ID běhu, čas, `revision` pro podmíněný zápis. Nově navrženo: `alarm_at` a `rolled_back_at` pro měření v kroku 15.
- **D6. Pořadí sondy.** Nahrazeno rozhodnutím 6: testy 1, 3, 4 a 5 běží ve vlně 2 po `16-base`, dřív se dají jen přečíst limity Lambdy.
- **D7. Volání.** 600 na scoreboard, 600 na vývoj promptu, 600 rezerva.
- **D8. Pět hodin na session** je čas na hodinách; nácvik běží souběžně s kroky 16 a 17.
- **D9. Skóre holdoutu z Briefu 18** se doplní do README později, Brief 17 na něj nečeká.

Originály zavřely tyto dřívější otázky: číslování kroků 0–19 sedí; tři pokusy ramene `llm` jsou v `predictions-v1` tři řádky s `trial_no`; `cascade` smí být v `eval-result-v1`; Terraform testy a golden testy politik běží ve společném jobu Briefu 16; balíky sestaví a nahraje `terraform.yml`.

Odpovědi z plánů ostatních briefů, zapsané 2026-12-24:
- **Brief 18:** `rl-ds-decide` funkci `rl-ds-model` nevolá ani si model nenačítá. `17-serve` se proto ruší podle zadání po uložení důkazů a odchylka „až po replayi“ odpadla.
- **Brief 18:** `predictions-v1` z kroku 14a mu stačí, pokud `artefact_sha256` odpovídá `alias#live` při jeho kroku 11 i při skórování holdoutu. S ochranou labelů podle D3 souhlasí; rozhodnutí je na vlastníkovi (otázka 10).
- **Brief 16:** `build_package.sh` smí vyrobit víc zipů; `pull_results.py` čte i `release-log/<run_id>/`; mapování má řádky `b17-prompt-dev-NN` a `b17-drill`; modul fronty smí uložit i řádek `predictions-v1`; `b16-probe` obsahuje vynucený nástroj s enum argumentem.
- **Brief 16, sonda:** test uvedený ve víc souborech běží jednou. Test 4 vede Brief 16, testy 1, 3, 5, 8, 9 a 10 (bez MLflow App) Brief 17, test 7 vlastník workflow, atestaci v něm Brief 17.

Rozhodnutí vlastníka z 2026-12-24, která zavřela otázky tohoto plánu (zapsaná v lab-settings a v `brief-16/PLAN.md`, oddíl „Uzavřené“):
- **Otázka 1:** lab-settings jsou schválené. V testech je i podle nich `<ACCT>`, rozpor s `CLAUDE.md` tím odpadl.
- **Otázka 5:** číselné ID repozitáře a prefix subjektu pro trust policy jsou v lab-settings.
- **Otázka 6:** `iam:PassRole` mají `rl-ds-ci-apply` a `rl-ds-operator`, jen pro `rl-ds-fn-*` a Lambdu.
- **Otázka 8:** `actions/attest` je v lab-settings připnutá na SHA, jen pro `model-release.yml`.

## Otevřené otázky

### Rozhodne vlastník
Seřazeno podle toho, co blokuje dřív. Návrh je výchozí volba, ne rozhodnutí. Čísla zůstávají původní; otázky 1, 5, 6 a 8 jsou uzavřené (viz Rozhodnuto).

| # | Otázka | Návrh | Blokuje |
|---|---|---|---|
| 2 | **Bezpečnostní brána.** `.claude/agents/public-repo-security.md` je připravený, ale necommitovaný a čeká na kontrolu vlastníka. | Zkontrolovat a dát do commitu 0 (otázka 5 v plánu Briefu 16). | Session A: první commit s `bootstrap/`, `probe.yaml` nebo fixtures |
| 3 | **Souhlas se souborem mimo `brief-17/`:** `.github/workflows/model-release.yml`. | Ano, vlastní ho Brief 17 podle zadání. | Session A: krok 8 |
| 4 | **Přijetí ADR 0001**, které jmenuje joby `train` a `release` s `id-token: write`. Lab-settings ho vyžadují. | Session ho napíše v kroku 8, vlastník ho přijme. | konec kroku 8: workflow nesmí na `main` dřív |
| 7 | **Názvy mimo interfaces:** zkušební prostředky sondy (Brief 16 navrhuje `rl-ds-probe-<test>` a klíče pod `probe/`) a role jejich funkcí, schéma položek registru, atributy z D5 (bod 28 v rozhodnutích). | Schválit s novou verzí interfaces, kterou zapíše Brief 16 (jeho otázka 4). | bootstrap a vlna 2 sondy |
| 9 | **Přepínač `/rl/ds/model/enabled` po prvním apply vypnutý.** | Ano, vlastník ho zapne před demem. | apply `17-serve` |
| 11 | **Pořadí živých běhů (bod 21).** | Jeden běh v daný čas; začít smí brief s otagovaným plánem a suitou, která prošla nasucho; při shodě 16, 17, 18, 20. | živé běhy |
| 10 | **Kalibrační labely (bod 18).** Co chrání tag `plan-b18-v1`. | 800 úloh mimo golden sadu; Brief 17 před tagem čte jen labely 200 golden úloh. | první release (krok 13) |
| 12 | **Tvar `drill_run_id` (bod 25)** a počet alarmů (bod 22). | `dr-<UTC čas>-<8 hex>`; dva alarmy Briefu 17. | nácvik (krok 15) |

### Potřebuji od Briefu 16
Na dotazy odpověděl jeho plán (viz Rozhodnuto). Zbývají dodávky:
- **Pro Session A:** agent bezpečnostní brány v commitu 0, `ci.yml` (krok 1), čtyři schémata a kontrakt živých volání s náhradou modulu bez AWS (vstupy).
- **Pro bránu mezi sessions:** oznámení po oknech vlastníka 1 a 2, připnutý commit `evalqueue` a fixture z `b16-probe`.
- **Pro krok 11:** `stats-golden-v1.json` (jeho krok 5).

### Potřebuji od Briefu 18
- Číst `alias#live` (jeho krok 11) až po oznámení, že nácvik v kroku 15 skončil.
- Oznámení, až proběhne skórování holdoutu. Do té doby Brief 17 nevydá jiný model.

Brief 18 naopak čeká na `golden-ids-v1.txt` co nejdřív po kroku 12, na `predictions-v1.ndjson` z kroku 14a, na stejný `artefact_sha256` v `alias#live` i po nácviku a na test z kroku 13, že se kalibrační labely čtou jen pro golden úlohy.

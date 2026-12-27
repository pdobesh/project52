# Brief 17: Release cesta modelu s měřeným rollbackem – plán realizace

Stav: hotovo (znění porovnané s originály vlastník odsouhlasil 2026-12-24 a na jeho pokyn jsou doplněné odpovědi Briefů 16 a 18; rozhodnutí vlastníka z téhož dne zavřela otázky 1, 2, 5 až 8, 10 a 11, k rozhodnutí zůstávají 3, 4, 9 a 12 a nově 13 až 15; všechny fáze jsou od téhož dne rozpracované do detailu)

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
- Session A (asi 5 h): celá cesta offline na vlastním stubu s mock providerem a release plán úplný nad stubem (kroky 0–9 a 12). Hashe zmrazených sad a golden list se doplní před tagem.
- Brána mezi sessions: tag plánu, apply, sonda, skeleton demo (krok 10) a živá volání, až budou splněné podmínky.
- Session B (asi 5 h): zmrazená sada `triage-v1`, první release, předávka pro Brief 18, nácviky, scoreboard, README (kroky 11 a 13–19).
- Role a politiky `rl-ds-ci-train`, `rl-ds-ci-release`, `rl-ds-fn-model`, `rl-ds-fn-model-rollback`, `rl-ds-fn-probe` a části pro `rl-ds-ci-plan`, `rl-ds-ci-apply` a `rl-ds-operator`.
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
| G0 | první commit | splněno 2026-12-24 commitem `200e0a6`: reference, zadání, lab-settings i `.claude/agents/public-repo-security.md`. Commit je od téhož dne i na GitHubu, tedy veřejný. Další push jen po bezpečnostní bráně a na slovo vlastníka |
| G1 | tag `plan-b17-v1` | `triage-v1` a `triage-llm-v1` zmrazené (Brief 16: krok 4 a okno vlastníka 2); krok 12 hotový včetně jejich hashů a golden listu |
| G2 | apply `17-serve` | bootstrap s částmi Briefu 17 a `16-base` aplikované (Brief 16: okno vlastníka 1); testy sondy 1, 3, 4 a 5 z vlny 2 zapsané; `terraform.yml` umí sestavit a nahrát balíky (Brief 16: krok 1) |
| G3 | skeleton demo (krok 10) | G2; `model-release.yml` na `main`; prostředí `ds-release` existuje; test sondy 7 (job `train` prvního běhu `demo`) zapsaný dřív, než vlastník týž běh schválí; přepínač `/rl/ds/model/enabled` zapnutý |
| G4 | `evals-live.yml` pro Brief 17 | G1; fronta a modul fronty fungují (Brief 16: krok 12 a okno vlastníka 1); suite prošla nasucho; neběží jiný živý běh ani fronta `project51`; při shodě mají přednost briefy v pořadí 16, 17, 18, 20. Suite `scoreboard` navíc čeká na tag `plan-b18-v1`, protože ten chrání i labely splitu `test` v `triage-llm-v1` |
| G5 | Session B, první release | G1 a G3 |
| G6 | `terraform destroy` pro `17-serve` | důkazy uložené a výsledky stažené do Gitu; na replay Briefu 18 se nečeká, protože `rl-ds-decide` funkci `rl-ds-model` nevolá |

**Sonda (rozhodnutí 6).** Vlna 1 jsou jen čtecí volání před bootstrapem; Brief 17 z ní potřebuje limity Lambdy (`get-account-settings` a kvóty) a pro SHOULD položky výpisy Signeru, CodeDeploy a SageMakeru. Všechny jsou ve společném seznamu Day-0 ve stacku A3. Vlna 2 jsou testy, které vytvářejí a mažou, pod `rl-ds-operator` po `16-base`. Test 7 běží až po kroku 8, protože potřebuje token z `model-release.yml`.

## Požadavky

Čísla kroků 0–19 souhlasí s `BRIEF.md`. Krok 12 se proti zadání dělá už v Session A, krok 10 až mezi sessions; krok 14a a odrážky bez čísla jsou doplněné. Časy jsou odhad.

### Před Session A
- Ověřit, že vlastník zrušil omezení „jen plány“ a že Brief 17 má vlastní větev a worktree. Když něco chybí, session nezačne a zeptá se ho.
- Přečíst `CLAUDE.md`, `docs/lab-settings.md`, interfaces a stack.
- Vyžádat souhlas vlastníka se souborem mimo `brief-17/`, tedy s `.github/workflows/model-release.yml`, a oznámit ho session Briefu 16 (B17-16).
- První den commitnout minimální `brief-17/ci/offline.sh`. `ci.yml` má pevný job na každý brief a chybějící skript je chyba, jakmile je ve složce něco víc než `BRIEF.md` a `PLAN.md` (X-20).
- **Bezpečnostní brána** `public-repo-security` běží před každým pushem a před každým commitem, který mění něco ze seznamu v `CLAUDE.md`, oddíl „Security gate“ (B17-16). Patří tam i dokumenty s příkazy, tedy také tento plán a README. V tomto plánu to platí pro kroky 0, 4 až 12 a 14 až 19 včetně 14a a pro odrážky bez čísla (stub, balíky, maskování, živá volání, zkouška přepínače, kontrola zbytků). Rozhoduje cesta souboru, ne číslo kroku.

### Session A: celá cesta offline

**Blok A1, asi 45 min. Oprávnění jdou první, protože na ně čeká vlastník.**

0. Sonda a oprávnění.
   - `brief-17/probe.yaml`: testy 1, 3, 4, 5 a 7, testy 8 až 10 pro SHOULD. U každého služba, operace, parametry, co znamená „go“, a označení volání, která zapisují nebo stojí peníze. Názvy polí v `probe.yaml` a `roles.yaml` určí Brief 16; do té doby jsou naše jen návrh. Každý test má úklid, který proběhne i po chybě; u testu 3 smaže všechny verze klíče, protože bucket má verzování. Testy 4 a 7 má i Brief 16; spouští se jednou podle jeho tabulky, u testu 7 zůstává v Briefu 17 token a atestace z `model-release.yml`.

     | Test | Obsah podle stacku A3 | Proč ho Brief 17 potřebuje |
     |---|---|---|
     | 1 | funkce 2 048 MB, timeout 900 s, dvě verze (druhá se změněným balíkem), alias s vahami 0,5 a 0,5, 50 invokací, odpověď na rezervovaný souběh 1 (odmítnutí není „no-go“) | krok 7, krok 14 |
     | 3 | dvojí `put-object --if-none-match "*"` na jeden klíč | krok 5 |
     | 4 | dvojí podmíněný zápis do DynamoDB | kroky 5 a 14 |
     | 5 | `set-alarm-state` na alarmu zapojeném jako v náčrtu (b); uložit tvar události s `<ACCT>`; pravidlo reaguje jen na přesný název `rl-ds-probe-alarm` | krok 9 |
     | 7 | claims tokenu z workflow, `actions/attest`, `gh attestation verify` | krok 8 |

   - `bootstrap/roles.yaml` a jedna šablona na roli v `bootstrap/policies/`. Role `rl-ds-ci-train` a `rl-ds-ci-release` se přebírají jen z `model-release.yml`; jejich trust podle lab-settings: jen `StringEquals`, `aud = sts.amazonaws.com`, prefix subjektu s číselnými ID, `job_workflow_ref` na soubor v `refs/heads/main`, u prostředí navíc `ref = refs/heads/main`. Relace nejvýš 3 600 s. Role `rl-ds-fn-*` důvěřují jen službě `lambda.amazonaws.com` a z GitHubu se převzít nedají.

     | Role | Subjekt | Smí |
     |---|---|---|
     | `rl-ds-ci-train` | `ref:refs/heads/main` | bucket `rl-ds-registry`: jednorázový zápis do `snapshots/` a `models/`, čtení `models/` pro opakování jobu (návrh, otázka 13); tabulka `rl-ds-registry`: položky verzí |
     | `rl-ds-ci-release` | `environment:ds-release` | bucket `rl-ds-registry`: číst `models/`, psát `releases/`; bucket `rl-ds-runs`: psát `labels/` a `release-log/`; u `rl-ds-model` nahrát kód, publikovat verzi, číst hash jejího kódu, volat ji přímo i přes alias, číst a přesouvat alias; číst a psát položku aliasu; jen číst stav a historii alarmů |
     | `rl-ds-fn-model` | Lambda | logy, `inference-log/` v `rl-ds-runs`, parametr `/rl/ds/model/enabled` |
     | `rl-ds-fn-model-rollback` | Lambda | číst a měnit alias funkce `rl-ds-model` (omezení na jeden alias hlídá kód, IAM ho nejspíš neumí); číst a měnit položku aliasu v `rl-ds-registry`, jen `model_id` = `triage-clf`; vlastní logy |
     | `rl-ds-fn-probe` | Lambda | jen zápis do log groups zkušebních funkcí `rl-ds-probe-lambda` a `rl-ds-probe-alarm` |

   - Části `rl-ds-ci-plan.brief-17.json.tftpl`, `rl-ds-ci-apply.brief-17.json.tftpl` a `rl-ds-operator.brief-17.json.tftpl`: jen Allow, přesné názvy, nikdy `rl-ds-*`, žádný `iam:PassRole`, nejvýš 6 144 znaků. U `rl-ds-ci-plan` a `rl-ds-ci-apply` je část briefu samostatná managed policy. Třetí část zadání nejmenuje; vyplývá z rozhodnutí 6 a obsahuje práva pro testy 1, 3 a 5 (vytvořit, spustit, přečíst log, smazat), zápis přepínače `/rl/ds/model/enabled` a volání aliasu `rl-ds-model:live` pro zkoušku přepínače (návrh, otázka 13). Práva pro testy 8 až 10 se odevzdají, až se začne se SHOULD. Část pro `rl-ds-ci-apply` dovolí vytvořit, změnit a zrušit jen prostředky z kroku 7 a zapsat do `packages/17-serve/`; část pro `rl-ds-ci-plan` totéž jen čte. Po kroku 7 se obě porovnají se skutečným stackem: chybějící právo mock provider neukáže. Zkušební prostředky se jmenují podle interfaces §3 `rl-ds-probe-<name>`: funkce testu 1 `rl-ds-probe-lambda`, funkce, alarm a pravidlo testu 5 `rl-ds-probe-alarm`, klíč testu 3 leží pod `probe/` v `rl-ds-registry`; po testu se smažou i s log groups. Role `rl-ds-ci-eval` část nepotřebuje.

   - Role zkušebních funkcí (schválil vlastník 2026-12-24): operátor smí předat jen `rl-ds-fn-*`, proto mají testy 1 a 5 vlastní roli `rl-ds-fn-probe`. Odevzdá se jako každá nová role, šablonou a záznamem v `roles.yaml`. Slouží oběma zkušebním funkcím, jak ji od verze 1.2 uvádí interfaces §3. Musí stihnout první apply bootstrapu (okno vlastníka 1), jinak ve vlně 2 nepůjdou testy 1 a 5. S rolí `rl-ds-fn-model-rollback` by zkušební funkce mohla přesunout ostrý alias `live`.
   Kontrola: golden soubory politik projdou v CI; test porovná akce a prostředky každé politiky s tabulkou a selže na záměrně přidaném právu, na `Deny`, `iam:PassRole`, `rl-ds-*` a na délce nad 6 144 znaků (položky verzí a aliasu IAM nerozliší, viz D5); test, že role `rl-ds-fn-*` nemají v trust policy GitHub; test, že `probe.yaml` předává zkušebním funkcím jen `rl-ds-fn-probe`.
- Stub: `brief-17/tests/make_stub.py` vygeneruje dvě sady se všemi soubory podle interfaces §4 kromě holdoutu. Čísla ze stubu nejsou výsledek.
   - `tests/fixtures/triage-stub/`: 60 případů v 15 skupinách po 4 variantách, `train` 9 skupin, `calibration` 3, `test` 3. Třídy se skupinám přidělují dokola, ne podle priorů, aby v `train` byla každá.
   - `tests/fixtures/triage-llm-stub/`: 20 případů, `development` 8, `calibration` 4, `test` 8. Nahrané odpovědi pokryjí správnou, špatnou, třídu mimo enum, chybějící tool a úlohu se 2 správnými ze 3.
   - `generator_commit` a `frozen_at` jsou argumenty, při přestavění se berou z uloženého manifestu.
   - `config/tasksets.lock.json` vznikne už tady: `taskset_id`, cesta, `taskset_sha256`.
   Kontrola: `seed_for(20270101, "triage", "triage-v1", "group", "0")` je 6206899187888021546 a první normála 0.623733; dvojí spuštění dá stejné bajty; fixtures projdou validací schémat.
- Statistická pomocná funkce `brief-17/b17_stats/` (jen standardní knihovna, přes `math.lgamma` kvůli n = 3 000): `cp_interval(k, n, conf)`, `cp_bound(k, n, conf, side)`, `mcnemar_exact_p(b, c)` oboustranně, `binom_cdf(k, n, p)`. Argumenty kromě `cp_interval` jsou návrh, který potvrdí Brief 16. Interfaces §5 chce vlastní kód, ne import `evalstats`.
   Kontrola: případ `cp-0-30` z interfaces; dolní `cp_bound` s `conf` 0,95 je 0,805 pro 28 z 30 a 0,761 pro 27 z 30; `mcnemar_exact_p(6, 0)` = 0,03125 a `(0, 0)` = 1; `binom_cdf` pro n = 200 a p = 0,85 je 0,0087 při k = 157 a 0,0140 při k = 158; po předávce každý případ `stats-golden-v1.json` (krok 11).

**Blok A2, asi 90 min.**

1. Snapshot. `b17_data/snapshot.py`: soubor na split a manifest `data-snapshot/v1` podle interfaces §6; `snapshot_id` je prvních 16 znaků `row_hash_sorted`. Vstup je sada z `tasksets.lock.json`; nesouhlas hashe je chyba.
   - Řádek je task line. `label_observed` se přidá jen u `train` a `test`, u `calibration` a `holdout` nikdy (D3); jiné pole label line v snapshotu není.
   - `row_hash_sorted`: SHA-256 každého kanonického řádku (seřazené klíče, 6 desetinných míst), hexy seřadit, spojit LF a znovu SHA-256. `schema_sha256`: totéž z kanonického JSON pole → typ. `group_overlap`: počet `group_id` ve více než jednom splitu včetně `holdout`. `source` je `files`.
   - Schéma `data-snapshot-v1.schema.json` vznikne už tady.
   - Ukládá se do `snapshots/<snapshot_id>/` s `If-None-Match`, manifest poslední. Odmítnutý zápis (412) znamená, že stejná data už leží: job to vypíše a pokračuje.
   Kontrola: chyba při `group_overlap` různém od 0 (i proti `holdout`) a při změněném vstupu; přeházené řádky dají stejné `snapshot_id`, změněná hodnota jiné; výstup pro `calibration` a `holdout` nemá `label_observed`.
2. Baseliny. Majority class je nejčastější `label_observed` v `train`, při shodě první v pořadí tříd z interfaces §4. Pravidla jsou v `b17_rules/rules-v1.json` (`model_id` `triage-rules-v1`): pevné prahy na `x_01`–`x_10`, psané z významu polí bez pohledu do labelů. Vyhrává třída s největším překročením prahu, bez překročení je odpověď `abstain`. Po vzniku `triage-v1` se na jejích labelech neladí. Hash souboru je v release plánu (krok 12) a job `train` ho ověří. Nastavení šumu je v `dgp.yaml`; pravidla ani model ho nečtou.
   Kontrola: commit pravidel je v historii před prvním commitem s tréninkem modelu; README uvádí, na kolika úlohách testu pravidla selžou (špatně nebo `abstain`), jako počet s intervalem.
3. Model. Scaler + logistická regrese, potom histogram gradient boosting; vstupy `x_01`–`x_10`, `f_01`–`f_06`, `service`; ladění vnořené ve skupinové 5-fold CV; trénink i hodnocení na `label_observed`. Zásady:
   - Volba mezi oběma modely i jejich parametry patří do vnitřní CV, při shodě vyhrává logistická regrese. Konečný model se stejným postupem natrénuje na celém `train`. Trénink ani výběr modelu labely testu nepoužijí.
   - Vstupy se před tréninkem převedou na float32. `service` se kóduje one-hot z hodnot v `train`, neznámá hodnota dá samé nuly.
   - Pořadí tříd je konstanta podle interfaces §4, ne abecední a ne z `dgp.yaml`. Třída, která ve foldu chybí, má pravděpodobnost 0.
   - Predikce vnějších foldů pro celý `train` jdou do `oof.ndjson` (`task_id`, `fold`, `pred`, `p`, `p_max`, bez labelů). Počítá se z nich p0 a práh kaskády (D3).
   - Verze podle stacku A4: `scikit-learn` 1.10.0, `skl2onnx` 1.21.0, `onnx` 1.24.0.
   Kontrola: výpis obsahuje strop z `bayes_p`; test, že žádná skupina není ve dvou foldech.
4. Export a brány. `skl2onnx` → `model.onnx`. Parity gate: na každém testovacím řádku stejný label a rozdíl pravděpodobností nejvýš 1e-5. No-pickle gate: build spadne na jakémkoli pickle nebo joblib souboru, poznaném podle obsahu, a na jejich importu v kódu Briefu 17. `canonical_sha256` se počítá z číselných parametrů ONNX grafu na 6 platných číslic, v pevném pořadí uzlů a atributů, bez metadat.
   Kontrola: obě brány mají test, který je záměrně poruší.
5. Manifest a registr. Pořadí v jobu `train` (B17-22): atestace `model.onnx` → `model-manifest/v1` se všemi poli z interfaces §6, kde `attestation_sha256` je hash atestace modelu a `metrics` nese i počty mimo fold pro model a pravidla → atestace manifestu → upload do `models/<model_id>/<artefact_sha256>/` s `If-None-Match` v pořadí `model.onnx`, `oof-<sha256>.ndjson`, oba bundly atestací, nakonec `manifest.json` → položka `version#<artefact_sha256>` se stavem `candidate` (D5).
   - `manifest.json` je značka úplného uploadu. `attestation_sha256` je hash souboru s bundlem modelu; `metrics` má `oof_correct`, `oof_n`, `rules_correct`, `rules_n`. Offline se místo atestace použije zástupný soubor; skutečný bundle vznikne až v demu (krok 10).
   - Opakování jobu: 412 u snapshotu, modelu a `oof` znamená stejný obsah a job pokračuje; bundly mají v názvu vlastní hash. Při 412 u `manifest.json` job načte uložený manifest, ověří jeho `artefact_sha256` a položku zapíše z něj. Existující položka je úspěch, jiná chyba job ukončí.
   - `model_id` je `triage-clf` jako v příkladech interfaces. Registr tvoří soubory, položka a Git tag, který dělá vlastník po releasu (D4).
   - Schémata: `brief-17/contracts/model-manifest-v1.schema.json`, `brief-17/contracts/data-snapshot-v1.schema.json` a `brief-17/contracts/registry-item-v1.schema.json` (X-26); všechny tři názvy jsou z interfaces §6 a schémata se nabídnou Briefu 16.
   Kontrola: manifest projde schématem; přerušení po každém uploadu a nové spuštění skončí úplnou sadou a jednou položkou; druhý upload na stejný klíč je odmítnut (výstup se uloží až v AWS, krok 14).
- Leak test v `ci/offline.sh` (B17-07): payload do funkce, prompt pro Nova Lite, klíče v S3, názvy souborů a ID nenesou žádné pole label line z interfaces §4 kromě `task_id`, parametry z `dgp.yaml` (hodnota `service` je povolená), manifest nácviku ani jméno vady. Zip funkce neobsahuje labely, `dgp.yaml` ani `oof`. Názvy tříd smí být v promptu a v enumu toolu jen jako úplný seznam možností.
   Kontrola: test zachytí záměrně vložený label, a to na každém z těchto míst zvlášť (kladná kontrola).

**Blok A3, asi 90 min. Obsluha a infrastruktura s mock providerem.**

6. Obslužná funkce `b17_serve/` (handler `b17_serve.handler.handler`): jen `onnxruntime` 1.32.0 a `numpy` 2.5.5, dávka task lines, jeden objekt `inference-log-v1` na invokaci pod `inference-log/dt=<day>/`, nikdy přepsaný. Pole `source` je `replay`, v nácviku `drill`. Když nesedí digest `model.onnx` s manifestem nebo `/rl/ds/model/enabled` není `true` či nejde přečíst (cache 5 s, aby se do limitu 10 s vešel i požadavek), odpovídají pravidla a `fallback` je `true`. Neznámou hodnotu `service` zdravý model ignoruje.
   - Požadavek: `source` a `tasks` (1 až 100 task lines). Chybějící vstup modelu nebo pole navíc je chyba invokace.
   - Odpověď: `executed_version`, `log_key` a `results`, tedy tytéž řádky `inference-log-v1`, které funkce zapsala. Role release jobu totiž `inference-log/` číst nesmí.
   - `request_id` je náhodný, nikdy odvozený z `task_id`, protože tatáž úloha se v nácviku opakuje. Klíč objektu končí ID invokace, zápis je s `If-None-Match`.
   - Model a manifest se čtou z balíku a digest se ověří jednou při startu. Chybějící model znamená pravidla; při každém fallbacku nesou `model_id` a `artefact_sha256` pravidla.
   - Klienti SSM a S3 mají timeout 1 s bez opakování, jinak by místo pravidel přišel timeout funkce. Vypršená hodnota přepínače se znovu nepoužije.
   - Výjimka při inferenci je chyba invokace, ne fallback; jinak by vada „pád“ nespustila alarm.
   - Když selže zápis logu, odpověď přijde s `log_key` null a volající takové případy spočítá a uvede.
   Kontrola: unit testy tří větví fallbacku (digest, hodnota jiná než `true`, nečitelný parametr včetně timeoutu), chybějícího modelu, vypršení cache, výjimky při inferenci a neznámé `service`; dvě volání se stejnou úlohou dají různá `request_id`; řádky projdou schématem `inference-log-v1`; balík bez tréninkového stacku, rozbalený pod 250 MB.
- Balíky funkcí (B17-09). `brief-17/tools/build_package.sh <out_dir>` (rozhraní podle interfaces §2) staví reprodukovatelné zipy z kol `cp312` manylinux x86_64. První balík `rl-ds-model` obsahuje kód, pravidla a **žádný model**: funkce tedy odpovídá pravidly s `fallback` `true`, `model_id` je pak jméno sady pravidel a `artefact_sha256` hash souboru pravidel, protože pole nesmí být prázdné. Verze 1 je tak bezpečný výchozí stav a první release má kam udělat rollback. Druhý balík je `rl-ds-model-rollback`. Balík pro release skládá job `release` nástrojem `b17_release/package.py`: k prvnímu balíku ze stejného commitu přidá ověřený model a manifest s pevným pořadím a časy souborů. Do `packages/17-serve/<sha256>.zip` je nahraje job apply v `terraform.yml` rolí `rl-ds-ci-apply`.
   Kontrola: dvě sestavení dají stejný hash, i s modelem; offline test spustí balík bez modelu (`fallback` `true`) a s modelem ze stubu (`fallback` `false`).
7. Stack `infra/17-serve/` (B17-14) podle náčrtů (a) a (b) ve stacku A5: `rl-ds-model` (`publish = true`, alias `live`), `rl-ds-model-rollback`, alarmy `rl-ds-model-errors` a `rl-ds-model-duration` na aliasu, jedno pravidlo EventBridge jen na přechod do stavu `ALARM` s cílem v rollback funkci a `aws_lambda_permission` pro `events.amazonaws.com` se `source_arn` jen tohoto pravidla, parametr, log groups s retencí. Tagy podle lab-settings, `ManagedBy = 17-serve`.
   - Retence log groups 30 dní (předpoklad). `ignore_changes`: jen u funkce `rl-ds-model` `s3_key` a `source_code_hash` (rollback funkci aktualizuje Terraform), u aliasu `function_version` a `routing_config`.
   - Parametr `/rl/ds/model/enabled` Terraform založí vypnutý a jeho pozdější hodnotu ignoruje, protože ji mění vlastník (předpoklad, stejně jako v Briefu 19).
   - Terraform 1.17.0, provider `>= 6.75.0, < 7.0.0` zamčený na 6.75.0, commitnutý lock file, partial backend, klíč `project52/brief-17/17-serve/terraform.tfstate`, `use_lockfile = true`. Zdroje `16-base` se čtou jménem, nikdy přes remote state.
   - Bez `reserved_concurrent_executions`. Předpoklad: `rl-ds-model` 1 024 MB a timeout 10 s, `rl-ds-model-rollback` 256 MB a 30 s; potvrdí vlna 1 a test 1. Timeout musí být delší než 2 s, jinak by se vada „pomalý“ projevila jako chyba.
   - Alarm chyb: součet chyb za minutu aspoň 1, jako v náčrtu (b). Alarm trvání (B17-20): p95 za minutu nad 1 000 ms, 1 bod z 1. U obou `treat_missing_data = notBreaching`. Maximum se nepoužívá, protože by ho spustil jediný opožděný požadavek; průměr by vadu při váze 0,10 rozředil asi na 0,2 s.
   - Brief 17 má právě dva alarmy a žádnou vlastní metriku. Alarm jedné verze (`ExecutedVersion`) z poznámky k náčrtu (b) nezavádí (X-19).
   Kontrola: `fmt -check -recursive`, `init -backend=false -lockfile=readonly`, `validate`, `test` s mock providerem ve společném jobu Briefu 16. Vlastník dostane souhrn plánu (vytvořeno, změněno, zrušeno) a odhad měsíční ceny.
8. Workflow `model-release.yml`, spouštěný ručně, `ubuntu-24.04`, `timeout-minutes` na každém jobu, `concurrency` bez rušení běžícího jobu, nahoře `permissions: contents: read`, u checkoutu `persist-credentials: false`, role přes `tools/oidc_env.sh`, závislosti s hashi (B17-15). Jen akce se SHA ze seznamu v lab-settings; model si joby předávají přes `models/`, ne jako artefakt jobu.
   - Vstup `mode` je výběr z pevného seznamu. Hash artefaktu vstupem není: `release` bere jen hashe z výstupu jobu `train` téhož běhu, jinak by šel vydat i vadný model z nácviku, který má platnou atestaci.

     | `mode` | Sada | `train` předá | `release` udělá | Timeout `release` |
     |---|---|---|---|---|
     | `demo` | stub | 1 hash | ověření, publikace, `live`, 10 požadavků; bez golden brány a canary | 45 min |
     | `release` | `triage-v1` | 1 hash | kroky 13, 14 a 14a | 45 min |
     | `drill` | `triage-v1` | 8 hashů (4 tiše horší, 4 dobré) | krok 15; „pomalý“ a „pád“ staví z vydaného modelu | 240 min |

   - Jen `drill` má nepovinné vstupy `drill_set` a `resume_from` pro pokračování po přerušení (krok 15). Všechny vstupy jdou do skriptu přes proměnné prostředí a kontroluje se jejich tvar.
   - `release` a `drill` skončí v jobu `train` chybou, když chybí tag `plan-b17-v1` nebo se hash plánu liší od plánu v tagu; checkout proto stahuje i tagy. `demo` má `plan_sha256` null.
   - Job `train` má timeout 60 min. Skupina `concurrency` je pevná, `model-release`; vlastník spouští běhy po jednom, protože další čekající běh by ten předchozí nahradil.
   - Job `train`: role `rl-ds-ci-train`, kroky 1–5, `actions/attest` se SHA z lab-settings (v4.2.2, povolená jen v tomto workflow). Práva `id-token: write` a `attestations: write`; `contents` jen `read`. Do souhrnu vypíše hashe, p0 a podíl pravidel. První běh `demo` je zároveň test sondy 7.
   - Job `release`: prostředí `ds-release`, role `rl-ds-ci-release`, `gh attestation verify <soubor> -R <owner>/<repo>` s `--signer-workflow <owner>/<repo>/.github/workflows/model-release.yml` a `--source-ref refs/heads/main`, porovnání `artefact_sha256`, reprodukovatelný zip do `releases/<model_id>/<package_sha256>/` a tentýž zip přímo do Lambdy (asi 42 MB, limit 50 MB; role `releases/` jen píše), publikace verze, golden brána (krok 13), canary a přesun aliasu (krok 14). Práva `id-token: write` a `attestations: read`. Ověřuje se model, manifest i `attestation_sha256`, vše před sestavením zipu. Záznam běhu jde do `release-log/<run_id>/` a `run_id` má tvar z interfaces §6. První krok zapíše čas startu; od něj se měří „čas od schválení“.
   - Úklid: poslední krok běží i po chybě nebo zrušení, vezme si nové údaje a při nedokončeném běhu smaže váhy a vrátí `live` i `alias#live` na stav před během, v `drill` na ověřenou vydanou verzi (krok 15). Ostatní kroky mají kratší timeout než job, aby na něj zbyl čas.
   - Číslo účtu se maskuje dřív, než job vypíše první výstup z AWS: logy veřejného repozitáře jsou veřejné.
   - `brief-17/docs/adr/0001-release-path.md` jmenuje oba joby s `id-token: write` a odchylky od zadání. Lab-settings takové právo dovolují jen jobu, který jmenuje přijaté ADR (otázka 4).
   Kontrola: test workflow souboru na připnuté akce, práva po jobech, timeouty, vstupy a krok úklidu; joby s `id-token: write` jsou právě ty z ADR 0001. Každá kontrola má záměrně vadný soubor, který musí odmítnout. Na `main` jde workflow až po přijatém ADR, založeném `ds-release` a po `tools/oidc_env.sh` a `tools/mask.py` z Briefu 16: chybějící prostředí by GitHub založil sám, bez schvalování.
9. Rollback funkce. Na událost `ALARM` přečte alias i položku `alias#live` a rozhodne podle nich; platí první řádek, který sedí:

   | Stav | Co udělá |
   |---|---|
   | `state` = `rolled_back`, položka chybí, nebo je událost starší než `updated_at` | jen zaloguje |
   | alias má váhy | smaže je |
   | bez vah, `state` = `live` | nasměruje `live` na `previous_version`; když tam už ukazuje, jen dopíše položku |
   | bez vah, `state` = `canary` | jen dopíše `rolled_back` |

   Alias mění s jeho `RevisionId`, položku podmíněně na `revision`; při konfliktu obojí přečte a rozhodne znovu, nejvýš třikrát. `version` a `artefact_sha256` v položce odpovídají verzi, na kterou alias opravdu ukazuje. Potom zapíše do položky aliasu výsledek a časy alarmu a přesunu (B17-21), aby je release job mohl změřit bez práva na logy, a zaloguje jeden řádek s časem.
   Pojistky jsou dvě, stav `rolled_back` a stáří události. Samotné stáří nestačí, protože druhý alarm může přijít až po rollbacku. Bez nich by druhá událost téhož releasu (oba alarmy naráz nebo opakované doručení) našla alias už bez vah a vrátila by zdravou verzi o jednu zpět.
   Kontrola: unit testy všech řádků tabulky, opakované události, druhého alarmu s novějším časem po rollbacku, dvou souběžných běhů, pádu mezi přesunem a zápisem položky a alarmu mezi zápisem položky jobem a přesunem; po testu sondy 5 se tvar události v testu nahradí uloženým.
- Maskování důkazů (B17-08). `brief-17/tools/mask_evidence.py` nahradí číslo účtu za `<ACCT>` v ARN, názvech bucketů a výstupech; do Gitu smí jen jeho výstup. Čte ze standardního vstupu, takže nemaskovaný výstup v repozitáři nikdy neleží. Hledá samostatnou skupinu 12 číslic, hashe a časy nechá být. Výpisy jobů maskuje společný `tools/mask.py`; ten ale nahrazuje celé ARN, takže by důkaz ztratil název prostředku.
   Kontrola: test s ARN, názvem bucketu a chybovou hláškou. Dvanáctimístné číslo pro test se skládá až za běhu, v Gitu testy používají `<ACCT>`. `ci/offline.sh` spadne, když kdekoli v `brief-17/` najde nemaskované číslo, tedy i v uložené události alarmu v `tests/`.

**Blok A4, asi 60 min. Release plán a příprava živých volání.**

12. Release plán `plan/release-plan-v1.yaml` (B17-01, B17-02, B17-18). V Session A vznikne úplný plán nad stubem. Po okně vlastníka 2 Briefu 16 session připne hashe obou zmrazených sad v `config/tasksets.lock.json` i v plánu a vylosuje golden list: seřazená kalibrační `task_id`, generátor `seed_for(20270101, "triage", "triage-v1", "golden", "0")`, `choice(1000, 200, replace=False)`. Teprve potom vlastník taguje `plan-b17-v1`, dřív než první živé volání, první nácvik a první použití golden labelů. `plan_sha256` je SHA-256 kanonického tvaru (seřazené klíče, LF) a nese ho každý řádek výsledků.
    - **Část release (ze zadání):** golden list a jeho hash (losuje se seed rule z ID kalibračních úloh, bez labelů), pravidlo brány, zdroj p0 (D3), pravidlo výběru modelu (krok 3), hash pravidel, práh kaskády (20% kvantil `p_max` z predikcí mimo fold; eskaluje se `p_max` pod prahem; schváleno 2026-12-27, otázka 14), náhodný odklad (1 000 losování seed rule, uvádí se průměr), váha 0,10, velikost replay 600 + 60, prahy a statistika alarmů, katalog nácviků.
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
    - **Volání Nova Lite:** plán pevně uvádí model, `temperature` 0 (schváleno 2026-12-27, otázka 14), `maxTokens` 200, schéma toolu a pořadí úloh. Neparsovatelná odpověď má v `predictions-v1` `pred` = `abstain` a `p` = null.
    - **Vyčerpaný strop:** chybějící pokus platí jako nesprávný, n zůstává 200 a počet chybějících se uvede.
    - **Výběr promptu:** ladí se jen na 60 úlohách splitu `development` z `triage-llm-v1`, jeden pokus na úlohu, a nevychází z výsledků Briefu 16 na splitu `test`. Vítězí iterace s nejvíc správnými, při shodě dřívější. Ladění končí po 10 iteracích nebo po dvou za sebou bez zlepšení. Pravidlo je v plánu, takže konečný prompt nepotřebuje novou verzi plánu.
    - Pozdější změna je `release-plan-v2.yaml` s novým tagem a řádek v `brief-17/plan/deviations.md`, tedy mimo hashovaný soubor, aby zápis odchylky nezměnil hash.
    Kontrola: test, že dvě serializace téhož plánu dají stejný hash; test, že 600 řádků pokusů dá n = 200 a že interval přes řádky bez klíče úlohy skončí chybou. Řádek 200 úloh sedí s tabulkou v `brief-16/BRIEF.md`; řádek 1 000 je přepočítaný stejnou metodou 2026-12-24.
- Živá volání: `brief-17/evals/run_live.sh <suite> [--resume <run_id>]` se suites `scoreboard` a `prompt-dev-NN`, tedy `suite_id` `b17-scoreboard` a `b17-prompt-dev-NN` (tam je `arm` verze promptu a výsledek nikdy není skóre). Kouřová volání jsou `prompt-dev-00`: 3 úlohy, do výběru promptu nevstupují. `scoreboard` bere jen split `test` a skončí chybou před prvním voláním, když `config_hash` nesedí s `evals/prompt-lock.json`.
   - Lease, rozpočet, tempo, resume a zápis řádků dělá sdílený modul fronty `evalqueue` Briefu 16 (interfaces §9), na připnutém commitu. K pokusu uloží i řádek `predictions-v1` s názvem třídy, ze kterého v kroku 14a vznikne rameno `llm`. Brief 17 dodá jen úlohy, prompt a vyhodnocení odpovědi a Bedrock sám nevolá.
   - Prompt: jeden vynucený tool s enum argumentem, validace v kódu, počítání porušení. Tvar odpovědi se vezme z fixture sondy.
   - Každá iterace promptu má vlastní suite a `config_hash` (B17-23): klíč pro pokračování je `suite_id`, `task_id`, `arm`, `trial_no`, takže druhá iterace ve stejné suite by se přeskočila.
   Kontrola: ověřovací případy kontraktu z `brief-16/contracts/` proti náhradě modulu bez AWS; běh obou suites nasucho na stubu (8 a 24 volání náhrady); suites nemají společné `task_id` ani `group_id`. Případ n = 200, strop a kód 75 testují syntetické řádky a případy kontraktu. Do vydání kontraktu (Brief 16, vstupy) se testuje jen prompt a parser.

Rezerva Session A: asi 15 min.

### Mezi sessions

10. Skeleton demo, za bránou G3. Jeden běh v režimu `demo`: train, schválení, release, 10 přehraných požadavků přes `live`. První zápis `alias#live` je podmíněný tím, že položka neexistuje, a `previous_version` je 1. Na konci job vrátí `live` i položku na verzi 1 (pravidla), aby první ostrý release neměl za cíl rollbacku model ze stubu. Změří se i doba jednoho požadavku pro odhad v kroku 15.
    Kontrola: uložený maskovaný výstup s `ev:model:triage-clf@<16 znaků>`, číslem verze a klíčem objektu inference logu.
- Živé běhy, za bránou G4: `prompt-dev-00`, potom `prompt-dev-01` až nejvýš `prompt-dev-10`, nakonec `scoreboard`. Každý prompt musí být před během na `main`; první tři se proto napíšou a sloučí najednou. Iterace začne, jen když po ní v rozpočtu zbude aspoň 600 volání. Vítěze vybere `evals/select_prompt.py` a zapíše ho s `config_hash` do `evals/prompt-lock.json`. Při kódu 75 vlastník spustí tutéž suite znovu s `resume_run_id`; do jejího konce se prompt ani plán nemění.

  | Část | Volání | Doba při 8 za minutu |
  |---|---|---|
  | `scoreboard`: 200 úloh × 3 pokusy | 600 | 75 min |
  | `prompt-dev-NN`: nejvýš 10 iterací po 60 | 600 | 75 min |
  | rezerva na opakování a kouřová volání | 600 | 75 min |

  I celý strop 1 800 volání (225 min) se vejde do limitu 300 minut na job. Výsledky stáhne vlastník nástrojem Briefu 16 (`pull_results.py`, návrh). Volání modelu ze sondy jdou přes suite `b16-probe` a do stropu Briefu 17 se nepočítají (rozhodnutí 7).

### Session B: první release, nácviky, scoreboard

**Blok B1, asi 40 min.**

11. Zmrazená data. Zapsat výsledky sondy a dema, přepnout na `brief-16/fixtures/labsim/v1/triage-v1/`, ověřit hashe připnuté před tagem, postavit snapshot, natrénovat znovu. Přepnout i `b17_stats/` na celý `stats-golden-v1.json`.
    Kontrola: hashe sedí s manifesty Briefu 16; tag `plan-b17-v1` je starší než první živý řádek.

**Blok B2, asi 75 min.**

13. Golden brána. `handover/golden-ids-v1.txt`: 200 úloh z kalibrace z kroku 12. Release job je pošle přímo nové verzi dřív, než dostane váhu. Labely čte z checkoutu jediná funkce, která vrátí jen řádky s ID z golden listu. Zamítnutí při jakékoli chybě invokace, při jediné odpovědi s `fallback` `true`, jinou verzí nebo jiným `artefact_sha256`, nebo při nejvýš k správných, kde k je největší číslo s P(Bin(200, p0) ≤ k) ≤ 0,01.
    - p0 je podíl správných predikcí mimo fold na train (D3). Brána ho počítá z počtů v `metrics` manifestu schváleného modelu, na který ukazuje `alias#live`, protože `rl-ds-ci-release` smí `models/` číst, ale do `release-log/` jen psát.
    - Schválený model se počítá, jen když má v manifestu stejný `taskset_sha256` jako kandidát. Pravidla ani model ze stubu to nesplní, proto první release na `triage-v1` použije p0 kandidáta. Job `train` ho vypíše vedle podílu pravidel, aby ho vlastník viděl před schválením. V nácviku ukazuje `alias#live` pořád na vydaný model, takže p0 i k jsou pro všech 16 běhů stejné.
    Kontrola: unit testy na příkladu ze zadání a na každém důvodu zamítnutí zvlášť. Přepočítáno 2026-12-24: pro p0 = 170/200 vychází k = 157 (P = 0,0087); pokles na 140/200 se zachytí s pravděpodobností 0,997, na 150/200 s 0,891; s 50 požadavky jen 0,553. Zdravý model brána zamítne asi v 1 releasu ze 100. Další test: kód Briefu 17 čte kalibrační labely jen pro ID z `golden-ids-v1.txt`.
14. Canary na přehraných požadavcích. Nejdřív job ověří, že oba alarmy jsou `OK` a alias nemá váhy, a do `alias#live` zapíše `state` = `canary`, `run_id` a prázdné `alarm_at` a `rolled_back_at`; verze a artefakt zůstanou schválené. Alias dá nové verzi váhu 0,10; `b17_release/replay.py` pošle 600 označených syntetických požadavků z testu po jednom a za sebou. Nová verze jich zodpoví asi 60 (48 až 72 v devíti z deseti běhů). Job zapíše zpožděné labely do `labels/dt=<day>/` jako samostatné řádky (`request_id`, `label_observed`, `labelled_at`) a počká tři minuty na alarmy.
    - Potom přečte historii obou alarmů od začátku canary, ne jen jejich stav, protože alarm už může být zpět v `OK`. Po alarmu nepovyšuje: do 60 s čeká na `rolled_back`, jinak váhy smaže a stav zapíše sám.
    - Nepovýší ani tehdy, když nová verze neodpověděla ani jednou nebo odpověděla s `fallback` `true`.
    - Jinak přečte `RevisionId` aliasu, podmíněně zapíše položku `alias#live` s novou `previous_version` a teprve potom s tímto `RevisionId` přesune `live` a smaže váhy. Odmítnutý přesun znamená, že mezitím proběhl rollback. Za 60 s historii přečte znovu a po alarmu bez `rolled_back` vrátí `live` na `previous_version` sám.
    - Po provozní chybě se opakuje jen job `release`. Model zamítnutý počtem správných se znovu nepouští; nový kandidát potřebuje řádek v `plan/deviations.md`.
    - Důvod pořadí (B17-21): kdyby job mezi oběma kroky skončil, při opačném pořadí by rollback vedl na špatnou verzi. Když váha zmizela, zaznamená rollback a skončí chybou.
    Kontrola: uložený maskovaný manifest, výstup ověření atestace, číslo verze, ID `ev:model`; výstup odmítnutého druhého uploadu a odmítnuté podmíněné aktualizace.
- Zkouška přepínače po prvním releasu: před nácvikem spustí vlastník `brief-17/tools/switch_drill.py` pod `rl-ds-operator`. Nástroj ověří `fallback` `false`, vypne `/rl/ds/model/enabled`, volá `live` jednou za sekundu nejvýš 30 s, zapíše čas do první odpovědi s `fallback` `true` do `results/detail/b17-switch.json` a přepínač vždy zase zapne, i po chybě.
   Kontrola: nejvýš 10 sekund, výstup je uložený.
- Vzorek pro Brief 19: job `release` uloží řádky `inference-log-v1` z replaye prvního releasu do `release-log/<run_id>/`. Po stažení z nich vznikne `handover/inference-log-sample-v1.ndjson`, bez labelů.
14a. Předávka pro Brief 18 (B17-06). Job `release` vypíše vydaným artefaktem `predictions-v1` hned po prvním releasu, před nácvikem. Formát podle interfaces §5: jeden řádek na úlohu, rameno a pokus.

    | Rameno | Úlohy | Řádků |
    |---|---|---|
    | `majority`, `rules`, `model` | `triage-v1`: `calibration`, `test` a `holdout` po 1 000 (z holdoutu jen veřejné task lines); `triage-llm-v1`: `calibration` a `test` po 200 | 3 × 3 400 = 10 200 |
    | `llm` | `triage-llm-v1`: `test`, 200 úloh, `trial_no` 1 až 3 | 600 |

    Řádky ramene `llm` vznikají z živého běhu `scoreboard`. Připojují se jen před prvním commitem předávaného souboru. Když do té doby běh není stažený, soubor zůstane natrvalo bez nich (Brief 18 připíná hash celého souboru).
    Od předávky do skórování holdoutu v Briefu 18 se nevydává jiný model: Brief 18 podmiňuje použití predikcí tím, že jejich `artefact_sha256` odpovídá `alias#live`. Výjimka je nácvik v kroku 15, který alias dočasně mění a na konci vrátí; Brief 18 proto smí `alias#live` číst až po něm.
    Kontrola: `artefact_sha256` u ramene `model` se rovná položce `alias#live`; klíč `taskset_sha256`, `task_id`, `arm`, `trial_no` je jedinečný; u ramene `model` má `p` vždy šest čísel v pořadí tříd z interfaces §4 a třída s největším `p` se rovná `pred`, u ostatních ramen je `p` null; soubor vznikne jen při `state` = `live` a do Gitu jde přes `release-log/<run_id>/`; skript nemá žádný vstup s labely a leak test projde. `DECISIONS.md` potvrdí, že model, pravidla, p0 ani práh kaskády nepoužily labely zbylých 800 kalibračních úloh.

**Blok B3, asi 60 min. Nácvik spustit hned, běží asi dvě a půl hodiny; mezitím pokračovat kroky 16 a 17.**

15. Rollback drill. Režim `drill`: po jednom schválení 12 vadných a 4 dobré releasy v náhodném pořadí. Tři vady po čtyřech bězích: tiše horší (zamíchané labely, má skončit na bráně), pomalý (2 s na požadavek, alarm trvání), pád na neznámé hodnotě `service` (replay přidá 60 takových požadavků, takže aspoň jeden dostane nová verze v 998 z 1 000 běhů; alarm chyb). Dobré releasy mají stejné nastavení, ale každý se trénuje na jiných 95 % skupin z `train`; samotný jiný seed by u těchto modelů nejspíš dal stejný artefakt. Každý balík nese soubor s `drill_run_id`, takže i opakovaná vada publikuje novou verzi.
    - Modely pro nácvik natrénuje, atestuje a uloží job `train` před tím jedním schválením, protože `rl-ds-ci-release` do `models/` psát nesmí. Tiše horší a dobré releasy se liší modelem, „pomalý“ a „pád“ jsou varianty balíku s obslužným kódem (upřesnění plánu, zadání to neurčuje).
    - Každý běh začíná stejně: `live` na vydaném modelu, žádné váhy, oba alarmy ve stavu `OK`. Alarm, který zůstal v `ALARM` z minulého běhu, by novou událost nevyvolal (B17-20). Job na `OK` čeká nejvýš 10 minut, jinak nácvik přeruší. Reset vrátí v `alias#live` i původní `previous_version` a `previous_artefact_sha256`, jinak by pozdní alarm nasměroval `live` na verzi z nácviku.
    - Vydaná verze není vstup. Číslo verze, `package_sha256`, `artefact_sha256` a předchozí verzi bere job z `results/detail/b17-release.json`, který po prvním releasu vznikne z `release-log/<run_id>/` a je commitnutý na `main`. Bez něj `drill` nezačne. Před každým resetem a na konci nácviku porovná `package_sha256` s hashem kódu té verze v Lambdě a při neshodě skončí chybou a alias na ni nepřesune. Samotný `artefact_sha256` nestačí: varianty „pomalý“ a „pád“ mají stejný model.
    - Zamítnutí bránou a rollback jsou tu výsledek běhu, ne chyba jobu.
    - Před každým během si job vezme nové OIDC údaje a založí nové klienty AWS, protože celý nácvik je delší než relace role, která má podle lab-settings nejvýš 3 600 s.
    - ID běhu ani klíče nejmenují vadu; přiřazení běhu k vadě se zapíše do výsledků až po jeho konci a log ho dřív nevypíše. Pořadí se losuje z `seed_for(20270101, "release", "drill", <drill_set>, "order")`, kde `drill_set` je `run_id` prvního spuštění. `drill_run_id` má podle interfaces §6 tvar `dr-<YYYYMMDDTHHMMSSZ>-<8 hex>`, důkaz `ev:drill:<drill_run_id>`.
    - Výsledky jdou do `release-log/<run_id>/` a odtud nástrojem `pull_results.py` do `results/b17-drill.ndjson`: `task_id` je `drill_run_id`, `arm` druh vady nebo `good`. `outcome` je `correct`, když se vadný release zastavil nebo dobrý prošel, jinak `wrong`. Do `results/detail/` jde místo zastavení, jméno alarmu a časy.
    - Čas do alarmu běží od nastavení váhy do `alarm_at`. Tabulka uvádí skutečné místo zastavení, i když se čekalo jiné. Propuštěná vada je „Not stopped“ a do mediánu nevstupuje; planý poplach patří do řádku „chybně zastavené dobré releasy“.
    - Přerušený nácvik: vlastník spustí `drill` znovu s `drill_set` a `resume_from` (první nedokončený běh) a znovu ho schválí. Job nejdřív provede reset. Přerušený běh se opakuje s novým ID a uvede se zvlášť; běh s výsledkem se neopakuje nikdy.
    - Na konci job vrátí `live` a `alias#live` na vydaný model a ověří hash balíku i shodu s `predictions-v1` (B17-06).
    Kontrola: 16 různých `package_sha256` a 8 různých `artefact_sha256` u tiše horších a dobrých; 16 uložených běhů, u každého kde se zastavil a sloupce tabulky z kroku 18; čas do alarmu a čas od alarmu po alias zvlášť; po nácviku je `artefact_sha256` stejný jako v kroku 14a a `package_sha256` stejný jako u prvního releasu. Negativní test: verze se stejným `artefact_sha256`, ale jiným balíkem, je odmítnuta.
    Odhad: asi 2 h 20 min při 0,3 s na požadavek, k tomu trénink před schválením a až 20 min na návrat alarmů do `OK`. Tiše horší běh trvá asi 2 min, pád 8,5 min, dobrý 9 min. Pomalý běh trvá asi 16 min, z toho 7 min samotná brána (200 požadavků po 2 s).
16. Tamper a rebuild. Pět artefaktů (převrácený bajt, bez atestace, atestace z jiného workflow nebo větve, podstrčený soubor pod správným jménem, pickle) musí být odmítnuto před načtením; offline část v `ci/offline.sh` s uloženým bundlem a kořenem důvěry z dema (krok 10) v `tests/fixtures/attestation/`. „Atestace z jiné větve“ je platný bundle ověřovaný proti jinému `--source-ref` (návrh, otázka 15). U každého artefaktu test kontroluje, která kontrola ho odmítla; chyba nástroje `gh` se jako odmítnutí nepočítá. Pickle se vytváří až za běhu testu v dočasné složce, aby ho nezachytila stráž Briefu 16 (X-11). Rebuild: pět buildů z jednoho commitu a snapshotu, v režimu `drill` jako pět samostatných jobů bez role AWS; hashe a typ procesoru předají jobu `release`, který je zapíše do `release-log/<run_id>/`.
    Kontrola: 5 z 5 odmítnuto v CI bez AWS a nepoškozený artefakt projde (kladná kontrola); uvedeno, v kolika buildech se `canonical_sha256` shoduje.

**Blok B4, asi 60 min.**

17. Scoreboard podle plánu z kroku 12. Leakage tabulka: jeden model s náhodnými foldy, skupinovými foldy a na čerstvých skupinách. Zadání čeká asi 0,90 s náhodnými a 0,71 se skupinovými foldy; do README jde naměřená hodnota.

    | Rameno | `triage-v1`, test (1 000) | `triage-llm-v1`, test (200) |
    |---|---|---|
    | majority, rules, model | ano | ano |
    | Nova Lite | ne | ano, 3 pokusy |
    | cascade | jen „Escalated“ a „Wrong among non-escalated“, bez volání | úplné hodnocení s uloženými odpověďmi Nova Lite |

    Kaskáda na 1 000 úlohách nemá odpovědi LLM ani rozpočet, proto tam „Correct k of n“ zůstane prázdné s vysvětlením (B17-24); eskalované úlohy mají `outcome` = `escalated`. Rameno `cascade` se do `eval-result-v1` zapisuje normálně, protože `arm` je tam řetězec bez výčtu; do `predictions-v1` nepatří. Srovnání s náhodným odkladem při stejné míře eskalace je na 200 úlohách. Práh kaskády se počítá z `oof.ndjson` pravidlem z release plánu (D3).
    Kontrola: počty „k z n“ s exaktním intervalem, tabulka jmenuje zdroj a použitou funkci (`cp_interval`, nebo `cp_bound`); rozdíl pod detekovatelným rozdílem se neinterpretuje; rozpočtová položka ukazuje nejvýš 1 800 volání a její výpis je v `results/detail/b17-budget.json`.

**Blok B5, asi 45 min.**

18. README. Pořadí oddílů z `CLAUDE.md`: problém; rozhodnutí; metrika a plán před skóre; baseline; počty s intervaly; cena; selhání; co výsledek neukazuje; jeden spouštěcí příkaz; podíl AI. Z tabulek je první release cesta, pak čtyři změřené řádky (čas od schválení po plnou váhu; shodné rebuildy; chybně zastavené dobré releasy; cena za release a za den nečinnosti), pak scoreboard. Sloupce a obě patičky doslova podle kroku 18 zadání.
    - Tabulky i čtyři řádky generuje `brief-17/tools/build_readme.py` ze souborů v `results/`. Ramena bez LLM jsou v `results/b17-scoreboard-offline.ndjson`, aby je `pull_results.py` nepřepsal.
    - p95 ramen majority, rules a model se měří po jedné úloze na runneru, bez sítě; README to řekne. Kaskáda přičítá uloženou latenci Nova Lite u eskalovaných úloh.
    - Cena je odhad: naměřený čas, paměť, požadavky a tokeny krát ceny ze stacku. Den nečinnosti počítá alarmy, logy a úložiště.
    Kontrola: opakované sestavení dá stejné README; test spadne na čísle bez zdroje.
19. Závěrečné soubory: `DECISIONS.md` (co napsal agent, co vlastník zkontroloval nebo změnil, zamítnuté možnosti, tabulka odchylek), `TALK.md` (název, abstrakt do 100 slov, tři obrázky, jedno selhání, místo, termín), `validation/claims.yaml` (požadavek, riziko, test, cesta k důkazu).
    Kontrola: každý z deseti bodů „Hotovo, když“ má řádek v `claims.yaml` a cesta k důkazu existuje, jinak je bod nesplněný.
- Předávky zkontrolovat proti schématům a vypsat (viz Výstupy). Na pět otázek „Understanding check“ odpovídá vlastník; podklady jsou v README a `DECISIONS.md`.

Rezerva Session B: asi 20 min.

### Po Session B
- Skóre holdoutu z `brief-18/results/holdout-score-v1.json` doplnit do README, až bude (D9).
- `17-serve` se ruší za bránou G6, tedy hned po uložení důkazů. Signer a CodeDeploy potřebují běžící stack: udělají se před zrušením, nebo se zapíšou jako neudělané. Položka `alias#live` musí v tabulce zůstat, dokud ji Brief 18 potřebuje. `brief-17/tools/check_leftovers.py` potom vypíše, co zůstalo: log groups, parametr, alarmy, verze objektů v `rl-ds-registry` (`snapshots/`, `models/`, `releases/`, `packages/17-serve/`) a v `rl-ds-runs` (`inference-log/`, `labels/`, `release-log/`), položky registru. Buckety a tabulka patří do `16-base` a ruší se podle pořadí Briefu 16 až po stackách ostatních briefů (X-27).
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

Profily a interpret určují lab-settings: `tf-admin` pro bootstrap a vlnu 1 sondy, `rl-ds-operator` pro vlnu 2 a ruční kroky. Nástroje, které volají AWS, běží přes `.venv/Scripts/python.exe`, nástroje zapisující hashované soubory přes Python ve WSL. Kroky v tabulce jsou popsané slovy; přesné příkazy dostane vlastník, až budou nástroje a názvy hotové.

| Pořadí | Krok | Kdy |
|---|---|---|
| 1 | Schválit `model-release.yml` mimo `brief-17/`, přijmout ADR 0001 | před Session A, ADR dřív, než se workflow dostane na `main` |
| 2 | Spustit vlnu 1 sondy | před bootstrapem |
| 3 | Založit prostředí `ds-release`: povinný reviewer, jen `main`, bez admin bypassu, „Prevent self-review“ vypnuté, protože vlastník schvaluje vlastní běhy (B17-17) | dřív, než se workflow dostane na `main` |
| 4 | Sloučit předávku oprávnění a aplikovat bootstrap lokálně, nejlépe jednou s částmi všech briefů | okno vlastníka 1 Briefu 16 |
| 5 | Spustit vlnu 2 sondy pod `rl-ds-operator` | po `16-base` |
| 6 | Zkontrolovat pravidla, schválit release plán a otagovat commit `plan-b17-v1` | G1 |
| 7 | Aplikovat `17-serve` přes `terraform.yml` a prostředí `ds` | G2 |
| 8 | Zapnout `/rl/ds/model/enabled`, spustit `demo`, zapsat test sondy 7 z jeho jobu `train`, schválit demo | G3 |
| 9 | Spustit `evals-live.yml` pro `prompt-dev-NN`, stáhnout výsledky; sloučit vítězný prompt na `main`; spustit `scoreboard` a stáhnout výsledky | G4 |
| 10 | Sloučit krok 11; spustit a schválit první release; stáhnout `release-log/<run_id>/` (předávky pro Briefy 18 a 19) a sloučit výsledky na `main`, protože je potřebuje nácvik; spustit `switch_drill.py` | G5, krok 14 |
| 11 | Spustit `drill` a jednou ho schválit (B17-19); stáhnout výsledky; session pak oznámí Briefu 18 konec nácviku | krok 15 |
| 12 | Otagovat commit vydaného modelu `model-triage-clf-<16 znaků artefact_sha256>` (D4) | po kroku 15 |
| 13 | Zrušit `17-serve`, spustit `check_leftovers.py` a uložit maskovaný výpis | G6 |

## Odchylky od zadání

Všechny jsou záměrné a zapíšou se do `DECISIONS.md` a ADR 0001.

| Krok | Zadání | Plán | Důvod |
|---|---|---|---|
| 10 | Session A končí demem v AWS. | Session A je offline, demo je mezi sessions. | Role a `16-base` vznikají v Briefu 16 (B17-04). |
| 12 | Release plán se píše v Session B, tag před prvním nácvikem. | Píše se v Session A, tag před prvním živým voláním. | `CLAUDE.md`: plán se taguje před živým během (B17-01, D2). |
| 12 | Plán má jen část release. | Má i měřicí část pro scoreboard. | `CLAUDE.md` vyjmenovává povinný obsah plánu (B17-02). |
| 0, kroky vlastníka | Sonda se spouští až po apply `17-serve`. | Vlna 1 před bootstrapem, vlna 2 po `16-base` a před `17-serve`. | Rozhodnutí 6; test 1 rozhoduje o limitech, které stack nastavuje (B17-05). |
| 0 | Části jen pro `rl-ds-ci-plan` a `rl-ds-ci-apply`. | Navíc část pro `rl-ds-operator`. | Vlna 2 běží pod touto rolí (rozhodnutí 6). |
| 0 | Čtyři nové role. | Navíc `rl-ds-fn-probe` jen pro zkušební funkce. | Test nesmí mít práva ostré funkce (otázka 7, schválil vlastník). |
| 9 | Rollback funkce reaguje na každou událost alarmu. | Událost starší než poslední změna aliasu jen zaloguje. | Druhá událost by vrátila zdravou verzi. |
| 13, 17 | p0 z 800 zbylých kalibračních úloh, práh kaskády z kalibrace. | Obojí z predikcí mimo fold na train. | Labely chrání Brief 18 (X-03, D3). |
| 13 | Brána zamítá při chybě invokace a při malém počtu správných. | Zamítá i odpověď záložních pravidel nebo jiné verze. | Jinak by prošla, aniž by model odpověděl. |
| 0 | `rl-ds-ci-train` jen zapisuje; operátor funkci nevolá. | Čtení `models/` a volání aliasu `live` (návrh, otázka 13). | Opakování přerušeného jobu a zkouška přepínače. |
| 16 | Artefakt atestovaný z jiného workflow nebo větve. | Platný bundle ověřovaný proti jiné větvi (návrh, otázka 15). | `actions/attest` je povolená jen v `model-release.yml`. |
| 14 | Přesun `live`, potom položka aliasu. | Nejdřív položka, potom přesun. | Rollback po přerušeném jobu (B17-21, D2). |
| 15 | Zadání neříká, kde vzniknou modely pro nácvik. | Připraví je job `train` před schválením. | `rl-ds-ci-release` smí `models/` jen číst. |
| 14a, 15 | Předání `predictions-v1` nemá krok; stav aliasu po nácviku zadání neurčuje. | Předání hned po releasu, po nácviku návrat na vydaný model. | Brief 18 potřebuje stejný artefakt v predikcích i v registru (B17-06). |
| 17 | Kaskáda na celém testu `triage-v1`. | Na 1 000 úlohách jen dva sloupce, úplně na 200. | Pro 1 000 úloh nejsou odpovědi LLM ani rozpočet (B17-24, D2). |
| 18 | README začíná tabulkou release cesty. | Je první z tabulek, před ní jsou úvodní oddíly. | Pořadí README z `CLAUDE.md`. |
| Předávky | Živý prefix `inference-log/` je předávka pro Brief 19. | Je jen SHOULD. | Interfaces §8. |

## Omezení
- **Čas:** dvě sessions po asi pěti hodinách, k tomu brána mezi sessions, jejíž délku určuje Brief 16 a vlastník. Časy bloků jsou odhad z doby před podrobným rozpracováním a nejspíš jsou nízké. Když se Session A nevejde do pěti hodin, odsune se příprava živých volání za blok A4. Free plan končí nejpozději 9. 5. 2027.
- **Živá volání:** nejvýš 1 800 včetně vývoje promptu, opakování a kouřových volání, jen přes `evals-live.yml`. Plánovaná cena asi 0,6 USD, strop 3 USD.
- **Přístup:** OIDC bez uložených klíčů. `terraform apply` a `destroy`, sondu, ruční spuštění workflow, schválení, tagy plánu a živé běhy dělá jen vlastník.
- **Obslužná funkce:** jen `onnxruntime` a `numpy` (129 MB rozbalené, 42 MB zip); tréninkový stack (299 MB) se do zipu nevejde, každý krok s featurami proto žije v ONNX grafu. Paměť nejvýš 2 048 MB, dokud sonda neřekne víc.
- **Souběh:** účet má podle neověřeného údaje souběh 10 pro všechny funkce série. Replay, brána i nácvik proto posílají požadavky po jednom a neběží vedle živých běhů jiných briefů.
- **Neověřené chování AWS a GitHubu:** `RevisionId` aliasu, práva na alias, historie alarmů, offline ověření atestace a úklid po zrušeném jobu jsou v plánu podle znalosti, ne podle testu. Ověří je sonda a demo; do té doby jsou to předpoklady.
- **Alias:** nejvýš dvě publikované verze se stejnou rolí, nikdy `$LATEST`.
- **Alarmy:** vyhodnocují se jednou za minutu, detekce tedy trvá minutu a víc, přesun aliasu sekundy.
- **Data:** labely holdoutu se nečtou; labely 200 golden úloh už brána použila, Brief 18 je ze svého certifikátu vynechá.
- **Veřejný repozitář:** každý push je zveřejnění. Bez slova vlastníka se nepushuje; do Gitu ani do logu nesmí číslo účtu, stav Terraformu ani osobní e-mail. Soubory v repozitáři jsou anglicky, plán smí být česky.
- **Konvence:** Region `eu-north-1`, Python 3.12 na x86_64. Výsledky zapisuje nástroj, který měřil; ručně se neupravují.

## Výstupy
- **Sdílené soubory:** `brief-17/ci/offline.sh`, `bootstrap/roles.yaml`, `bootstrap/policies/`, `infra/17-serve/`, `probe.yaml`, `evals/run_live.sh`, `.github/workflows/model-release.yml`.
- **Kód:** `b17_data/`, `b17_rules/`, `b17_stats/`, `b17_serve/`, `b17_release/`, `tests/` se stubem, `tools/` (sestavení balíků, maskování, zkouška přepínače, sestavení README, kontrola zbytků), `evals/` (prompt, výběr promptu, `prompt-lock.json`), `contracts/`, `config/tasksets.lock.json`, `plan/release-plan-v1.yaml`, `plan/deviations.md`.
- **Pro Brief 18:** `handover/predictions-v1.ndjson` (krok 14a), `handover/golden-ids-v1.txt` (krok 12), položka registru `alias#live`. Položka leží v tabulce ze `16-base`, zrušení `17-serve` ji proto nesmaže.
- **Pro Brief 19:** `handover/inference-log-sample-v1.ndjson`; živý prefix `inference-log/` je podle interfaces §8 jen SHOULD.
- **Pro Brief 16:** `tools/build_package.sh`, `results/*.ndjson` (`eval-result-v1`), vedlejší soubory v `results/detail/`, `validation/claims.yaml`, schémata obou manifestů a položek registru.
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
- **D5. Schéma položek registru (B17-11, X-26).** Tabulka `rl-ds-registry` má podle interfaces §3 klíč `model_id` a sort key `version#<artefact_sha256>` nebo `alias#<name>`. Atributy z tohoto rozhodnutí jsou od verze 1.1 v interfaces §6 jako `registry-item/v1`; platí názvy odtamtud:
  - `version#<artefact_sha256>` píše jen `rl-ds-ci-train`, jednou a podmíněně: `artefact_sha256`, `canonical_sha256`, `model_id`, `snapshot_id`, `manifest_key`, `git_commit`, `status` = `candidate`, `created_at`. Položka se už nemění; další stav se čte z `release-log/`. Drží to kód a podmíněný zápis: podle Briefu 16 to IAM neuhlídá, protože obě položky mají stejný partition key `model_id`.
  - `alias#live` píše `rl-ds-ci-release` a `rl-ds-fn-model-rollback`: `artefact_sha256`, `version`, `previous_artefact_sha256`, `previous_version`, `state` (`canary`, `live`, `rolled_back`), `model_id`, `run_id`, `updated_at`, `revision` pro podmíněný zápis, `alarm_at` a `rolled_back_at` pro měření v kroku 15.
- **D6. Pořadí sondy.** Nahrazeno rozhodnutím 6: testy 1, 3, 4 a 5 běží ve vlně 2 po `16-base`, dřív se dají jen přečíst limity Lambdy.
- **D7. Volání.** 600 na scoreboard, 600 na vývoj promptu, 600 rezerva.
- **D8. Pět hodin na session** je čas na hodinách; nácvik běží souběžně s kroky 16 a 17.
- **D9. Skóre holdoutu z Briefu 18** se doplní do README později, Brief 17 na něj nečeká.

Originály zavřely tyto dřívější otázky: číslování kroků 0–19 sedí; tři pokusy ramene `llm` jsou v `predictions-v1` tři řádky s `trial_no`; `cascade` smí být v `eval-result-v1`; Terraform testy a golden testy politik běží ve společném jobu Briefu 16; balíky sestaví a nahraje `terraform.yml`.

Odpovědi z plánů ostatních briefů, zapsané 2026-12-24:
- **Brief 18:** `rl-ds-decide` funkci `rl-ds-model` nevolá ani si model nenačítá. `17-serve` se proto ruší podle zadání po uložení důkazů a odchylka „až po replayi“ odpadla.
- **Brief 18:** `predictions-v1` z kroku 14a mu stačí, pokud `artefact_sha256` odpovídá `alias#live` při jeho kroku 11 i při skórování holdoutu. S ochranou labelů podle D3 souhlasí; vlastník ji tak rozhodl (otázka 10).
- **Brief 16:** `build_package.sh` smí vyrobit víc zipů; `pull_results.py` čte i `release-log/<run_id>/`; mapování má řádky `b17-prompt-dev-NN` a `b17-drill`; modul fronty smí uložit i řádek `predictions-v1`; `b16-probe` obsahuje vynucený nástroj s enum argumentem.
- **Brief 16, sonda:** test uvedený ve víc souborech běží jednou. Test 4 vede Brief 16, testy 1, 3, 5, 8, 9 a 10 (bez MLflow App) Brief 17, test 7 vlastník workflow, atestaci v něm Brief 17.

Rozhodnutí vlastníka z 2026-12-24, která zavřela otázky tohoto plánu (zapsaná v lab-settings a v `brief-16/PLAN.md`, oddíl „Uzavřené“; otázku 7 rozhodl v session Briefu 17):
- **Otázka 1:** lab-settings jsou schválené. V testech je i podle nich `<ACCT>`, rozpor s `CLAUDE.md` tím odpadl.
- **Otázka 2:** agent bezpečnostní brány je v repozitáři od commitu `200e0a6`; commit i první push povolil vlastník a obojí je hotové.
- **Otázka 5:** číselné ID repozitáře a prefix subjektu pro trust policy jsou v lab-settings.
- **Otázka 6:** `iam:PassRole` mají `rl-ds-ci-apply` a `rl-ds-operator`, jen pro `rl-ds-fn-*` a Lambdu.
- **Otázka 7:** zkušební funkce sondy mají vlastní roli `rl-ds-fn-probe`, která smí jen zapisovat jejich logy. Roli uvádí interfaces §3 od verze 1.2, názvy zkušebních prostředků a položky registru od verze 1.1.
- **Otázka 8:** `actions/attest` je v lab-settings připnutá na SHA, jen pro `model-release.yml`.
- **Otázka 10 (bod 18):** tag `plan-b18-v1` chrání 800 nezlatých kalibračních labelů a Brief 17 před ním čte jen labely 200 golden úloh; zapsáno v `brief-18/PLAN.md` jako jeho otázka 8.
- **Otázka 11 (bod 21):** jeden živý běh v daný čas; začít smí brief s otagovaným plánem a suitou, která prošla nasucho; při shodě 16, 17, 18, 20; nikdy vedle fronty `project51`.

## Otevřené otázky

### Rozhodne vlastník
Seřazeno podle toho, co blokuje dřív. Návrh je výchozí volba, ne rozhodnutí. Čísla zůstávají původní; otázky 1, 2, 5 až 8, 10 a 11 jsou uzavřené (viz Rozhodnuto).

| # | Otázka | Návrh | Blokuje |
|---|---|---|---|
| 3 | **Souhlas se souborem mimo `brief-17/`:** `.github/workflows/model-release.yml`. | Ano, vlastní ho Brief 17 podle zadání. | Session A: krok 8 |
| 4 | **Přijetí ADR 0001**, které jmenuje joby `train` a `release` s `id-token: write`. Lab-settings ho vyžadují. | Session ho napíše v kroku 8, vlastník ho přijme. | konec kroku 8: workflow nesmí na `main` dřív |
| 13 | **Dvě práva navíc:** `rl-ds-ci-train` čte `models/`; `rl-ds-operator` volá alias `rl-ds-model:live`. | Ano, nic víc. První potřebuje i změnu interfaces §3. | první apply bootstrapu (okno vlastníka 1) |
| 14 | **Měřicí volby v release plánu:** práh kaskády 20% kvantil, `temperature` 0. | Ano. Eskaluje se tak asi pětina úloh; tři pokusy Nova Lite budou nejspíš skoro stejné. | tag `plan-b17-v1` |
| 9 | **Přepínač `/rl/ds/model/enabled` po prvním apply vypnutý.** | Ano, vlastník ho zapne před demem. | apply `17-serve` |
| 12 | **Počet alarmů (bod 22).** Tvar `drill_run_id` už určují interfaces 1.1. | Dva alarmy Briefu 17; interfaces dovolují nejvýš tři. | apply `17-serve` |
| 15 | **Atestace „z jiné větve“ v kroku 16.** | Bez zvláštního běhu z dočasné větve; README uvede, že jde o platný bundle ověřený proti jiné větvi. | krok 16 |

### Potřebuji od Briefu 16
Na dotazy odpověděl jeho plán (viz Rozhodnuto). Zbývají dodávky:
- **Pro Session A:** `ci.yml` (krok 1), čtyři schémata a kontrakt živých volání s náhradou modulu bez AWS (vstupy).
- **Pro bránu mezi sessions:** oznámení po oknech vlastníka 1 a 2, připnutý commit `evalqueue` a fixtures z `brief-16/handover/b16-probe/`.
- **Pro krok 11:** `stats-golden-v1.json` (jeho krok 5).
- **Pro krok 0:** názvy polí v `roles.yaml` a `probe.yaml`.
- **Pro krok 2:** význam polí `x_07` až `x_10`; interfaces §4 jmenují jen šest veličin. Do té doby je pravidla nepoužijí a README to řekne.
- **Pro krok 7:** jak se stack dozví, který zip z `packages/17-serve/` patří které funkci.
- **Pro kroky 14 až 17:** potvrzení, že `pull_results.py` stáhne z `release-log/<run_id>/` i soubory mimo `eval-result-v1` (predikce, vzorek logu, `oof`, časy, hashe rebuildů). Job `release` tam `oof` zkopíruje.
- **Před oknem vlastníka 1:** načtení role `rl-ds-fn-probe` do bootstrapu. V interfaces §3 už je; šablonu a záznam v `roles.yaml` odevzdá Brief 17 v kroku 0.

### Potřebuji od Briefu 18
- Číst `alias#live` (jeho krok 11) až po oznámení, že nácvik v kroku 15 skončil.
- Oznámení, až proběhne skórování holdoutu. Do té doby Brief 17 nevydá jiný model.

Brief 18 naopak čeká na `golden-ids-v1.txt` co nejdřív po kroku 12, na `predictions-v1.ndjson` z kroku 14a, na stejný `artefact_sha256` v `alias#live` i po nácviku a na test z kroku 13, že se kalibrační labely čtou jen pro golden úlohy.

## Nedokončeno po zastavení dalších kol (2026-12-25)

Vlastník zastavil další kola. Tohle zbývá, nic z toho není ověřené během v AWS ani na GitHubu.

**Z bezpečnostní revize**
- Obnovení nácviku je vypnuté: job odmítne `drill_set` i `resume_from`, dokud se `resume_from` neověřuje proti uloženým výsledkům. Po přerušení se spouští nový nácvik a přerušený se uvede v README. Vstupy ve workflow zůstávají; odchylka od kroku 15 plánu.

**Z revize měření (před generováním README s čísly)**
- `tools/build_readme.py`: párové rozdíly bez intervalu; počty „Rebuilds equal“, „Good releases wrongly stopped“ a „Wrong among non-escalated“ bez přesného intervalu; tabulka release a řádky „measured“ nejmenují zdroj; baseline nekontroluje hash plánu a zdroj.
- `README.md`: detekovatelné rozdíly jsou psané ručně; má je generovat committed funkce.

**Z revize úniků (drobnost)**
- Chybová hláška ve veřejném logu maskuje číslo účtu, ne celé ARN.

**Kontroly, které se přerušily a nedaly výsledek**
- Připnutí sad `triage-v1` a `triage-llm-v1`, golden seznam a hashe v plánu (nejdřív ověřit, že je Brief 16 prohlásil za zmrazené).
- Zkouška režimů `release` a `drill` nanečisto.
- Testy živých volání proti `evalqueue`, sladění předávaných částí s Briefem 16, stack `17-serve` proti `16-base`, průchod `owner-runbook.md`.

**Z brány (2026-12-26)**
- Přerušený nácvik nemá řádky výsledků (writer odmítá neúplnou sadu) a do README se dostane jen ručně, ačkoli `CLAUDE.md` chce neúspěšný běh v tabulce. Před prvním nácvikem doplnit záznam, nebo to vlastník schválí jako odchylku.
- Workflow dál nabízí `drill_set` a `resume_from`; job je odmítne až po `train` a schválení.

## Rozhodnutí vlastníka 2026-12-26

- **Otázka 13:** ano. Obě práva jsou v politikách; `ds-interfaces-v1.md` §3 upravuje Brief 16.
- **Otázka 9:** ano, přepínač modelu je po prvním apply vypnutý.
- **Otázka 12:** ano, dva alarmy Briefu 17.

**Dodělané 2026-12-26**
- Zastavený nácvik se zapisuje přes `write_drill_results.py --stopped` a README ho jmenuje.
- Párové rozdíly mají 95% t interval po úlohách, počty přesný interval, tabulky jmenují zdroj, baseline kontroluje hash plánu; detekovatelné rozdíly počítá `evalstats` a musí se shodovat s plánem.

## Rozhodnutí vlastníka 2026-12-27

Otázky 14 (20% kvantil kaskády, `temperature` 0) a 15 (bez běhu z dočasné větve) jsou schválené podle doporučení. Kde plán výše píše „návrh“ nebo je vede jako otevřené, platí tento zápis. Plán `release-plan-v1.yaml` zůstává draft do tagu.

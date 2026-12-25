# Brief 16: Evaluation science for agents and models – plán

Stav: hotovo

Znění porovnané s originály v repozitáři schválil vlastník 2026-12-24 a týž den rozhodl i otázky 1 až
4 a 6 až 14; jsou zapracované. Omezení na plány vlastník zrušil 2026-12-24, tím padá i otázka 5. Co je
od té doby postavené a co zbývá, je v oddílu [Stav stavby](#stav-stavby-2026-12-25).

Zadání je [BRIEF.md](BRIEF.md) a nemění se. Tento dokument je plán. Kroky 0
až 19 mají stejná čísla jako v zadání; co přibylo navíc, má jméno místo čísla. Dřívější ID (A1 až
A12, B1 až B12) převádí [tabulka čísel](#čísla-kroků).

Při rozporu platí `CLAUDE.md` (dál *pravidla*), `ds-interfaces-v1.md` (dál *interfaces*) a
`reference-ds-stack.md` (dál *stack*), potom zadání, potom tento plán. `docs/lab-settings.md`
schválil vlastník 2026-12-24; u nastavení má před plánem přednost. Rozhodnutí vlastníka 1 až 8 a 11
jsou v `review/rozhodnuti-vlastnika-2026-12-24.md` a jsou zapracovaná. ID nálezů (B16-xx, X-xx) jsou z
`review/konzistence-2026-12-24.md`. Názvy, které navrhuje až tento plán, jsou označené „návrh“ a podle
interfaces čekají na schválení vlastníka.

Plán je česky, soubory repozitáře budou anglicky. „Brief 5“ je `project45`, „Brief 10“ je `project50`
(rozhodnutí 3).

## Stav stavby (2026-12-25)

Offline části kroků 0 až 19 jsou napsané a necommitnuté. Nic není nasazené, žádné živé volání neproběhlo.

**Ověřeno ve WSL na čisté kopii:** `ci/offline.sh` celé, 1 128 testů, všechny stráže bez nálezu. `terraform test`
ve verzi 1.17.0 prošel dřív (bootstrap 16 z 16, `16-base` 3 z 3); po posledních úpravách pravidel už neběžel.
Bezpečnostní brána: WARN bez BLOCK, na nepushnuté commity i na soubory Briefu 16; dvě výtky k pravidlům práv a
jedna ke stahování výsledků jsou zapracované a po nich brána znovu neběžela.

**Neprošlo nebo neověřeno:**
- Zkušební plná mřížka (ne výsledek): `t_interval` nesplnil 0,93 v 19 buňkách (30 úloh, úspěšnost 0,85).
  Plánované živé porovnání na něm nestojí.
- Workflow na GitHubu nikdy neběžela, bootstrap ani `16-base` nebyly nasazené, `terraform plan` pod `claude-ro`
  na tomto stroji nedoběhl.
- Testy Briefu 19 po změnách v `ops/` neběžely.

**Postup nasazení a otevřená rozhodnutí:** `docs/runbook-first-push.md` a `DECISIONS.md`.

## Cíl
Lab dostane jeden způsob, jak měřit agenty a modely, a ten způsob je sám změřený: simulátor `labsim`
vyrábí výsledky úloh se známou pravděpodobností úspěchu a známou korelací mezi pokusy, balíček
`evalstats` drží intervaly, párové testy, detekovatelný rozdíl a pravidlo zastavení a simulační
studie v CI odhaduje pokrytí, podíl falešně pozitivních a sílu každé metody na velikostech vzorků
labu (dvě záměrně chybné metody v ní musí propadnout). Tím způsobem se pak naživo porovnají dvě
konfigurace Nova Lite podle plánu, který je předem daný, zahashovaný a otagovaný před prvním
měřeným voláním, znovu se vyhodnotí výsledky Briefu 5 (Brief 10 později) a vše ukáže statický web.

Proč: ukázat návrh evaluace jako inženýrskou práci (jednotkou je úloha, detekovatelný rozdíl je
řečený před během, místo průběžného nakukování je pravidlo zastavení, metody jsou před použitím
prověřené simulací) a společnou platformní práci (jeden bootstrap, jedna role na soubor workflow,
fronta s lease a rozpočtem volání). Vychází z NIST AI 800-3 (únor 2026) a z myšlenky „plán před
testem“ v návrhu EU GMP Annex 22, oddíly 4 a 7; není to tvrzení o shodě s nimi.

## Pro koho
- **Vlastník labu.** Dnes nemá jednotné pravidlo, kolik úloh a pokusů je potřeba, aby rozdíl mezi
  dvěma konfiguracemi něco znamenal; výsledky Briefu 5 jsou vyhodnocené bez intervalu na úrovni
  úlohy a bez detekovatelného rozdílu.
- **Sessions Briefů 17 až 20.** Offline práci začínají ze stubů podle interfaces. Od Briefu 16 pak
  potřebují bootstrap rolí, stack `16-base`, frontu `evals-live.yml`, schémata, `labsim.core` a
  `stats-golden-v1.json`; Briefy 17 a 18 navíc sady `triage-v1` a `triage-llm-v1`.
- **Čtenář webu.** U každé tabulky vidí, odkud číslo je (`sim`, `measured`, `real`).

## Rozsah
### Součástí je
- [ ] Společné soubory série: schémata, `probe_ds.py`, bootstrap se čtyřmi rolemi, workflow
      `ci.yml`, `terraform.yml` a `evals-live.yml`, stavba a nahrání balíčků funkcí.
- [ ] Stack `16-base`, fronta s lease a rozpočtem a sdílený modul `evalqueue`, hned za bootstrapem.
- [ ] Simulátor `labsim` (jádro, rodiny `evalruns` a `triage`) a zmrazené sady `evalruns-v1`,
      `triage-v1`, `triage-llm-v1`.
- [ ] Balíček `evalstats` se zlatými případy a tabulka detekovatelného rozdílu.
- [ ] Analytický plán `analysis-plan-v1.yaml` s pravidlem zastavení, hash a tag `plan-b16-v1`.
- [ ] Simulační studie s kartou ADEMP: malá mřížka v povinném checku, plná mřížka mimo něj.
- [ ] Živé běhy `pilot`, `ab`, `aa` a offline baseline bez modelu.
- [ ] Analýza podle plánu, nová analýza Briefu 5, statický web, tabulky v README, závěrečné soubory.
- [ ] Příjem podkladů od Briefů 17 až 20: části bootstrapu, `probe.yaml`, `ci/offline.sh`, skripty
      na balíčky, výsledky, claims a návrhy schémat (`model-manifest-v1`, `data-snapshot-v1`,
      `sandbox-run-v1`).
- [ ] Předávka dat Briefu 10, až budou; nic na ni nečeká (rozhodnutí 8).
- [ ] Pořadí úklidu všech stacků a závěrečná stavba webu.
- [ ] SHOULD a OPTIONAL až po povinné části, viz [oddíl níže](#should-a-optional).

### Součástí není
- [ ] Pořadí více než dvou konfigurací.
- [ ] Smíšený model nebo soudcovský model jako brána.
- [ ] Spravované služby pro experimenty a evaluační joby Bedrocku.
- [ ] Jakékoli tvrzení o uživatelích, provozu nebo produkci.
- [ ] Obsah Briefů 17 až 20: jejich modely, stacky, plány a labely holdoutu. Brief 16 jen přebírá
      podklady vyjmenované výše.

## Požadavky
Čísla jsou kroky zadání. Text říká, co se kontroluje; úplné znění a vzorce jsou v
[BRIEF.md](BRIEF.md).

### Vstupy prvního dne
**Schémata a kontrakty.** `brief-16/contracts/` vzniká jako první, podle interfaces §4 a §5:
- `labsim-taskset-v1`, `eval-result-v1`, `predictions-v1` a `inference-log-v1`, každé jako
  `<name>.schema.json`. Příklady z interfaces jsou jejich první fixtures.
- `README.md` s [mapováním po suite](#mapování-eval-result-v1-po-suite) (X-13), významem
  `source` (X-23) a pravidlem pro intervaly (X-22): oboustranný interval je `cp_interval`,
  jednostranná mez `cp_bound` a každá tabulka jmenuje funkci, kterou použila.
- `live-call-contract-v1.md`, [kontrakt volání](#kontrakt-volání-pro-run_livesh) s
  ověřovacími případy (X-06).
- `CHANGELOG.md`. Změna tvaru znamená novou verzi, řádek v changelogu a souhlas vlastníka. Schéma
  nabídnuté jiným briefem se ověří proti jeho fixture a zapíše stejně (B16-18).

**Převzaté nástroje** z `project51`, commit `19d80902dc57a49c93a1fffca4c9548121f98d4f`
(rozhodnutí 3 a 4). Všechny cesty na tom commitu existují:

| Zdroj v `project51` | Cíl v `project52` | Co se mění |
|---|---|---|
| `brief-11/docs/drafts/root/tools/oidc_env.sh` | `tools/oidc_env.sh` | role `rl-ds-ci-*`, cesta `/rl/ds/`, délka relace jako parametr místo pevných 3 600 s |
| `brief-11/docs/drafts/root/tools/mask.py` | `tools/mask.py` | nic; `oidc_env.sh` ho volá ze své složky, bez něj skončí chybou |
| `brief-11/tools/apply.py` | `tools/apply.py` | kořen repozitáře, seznam modulů, klíč stavu `project52/…`; importuje `rules.py` a `probe_safety.py`, takže se berou i ony |
| `brief-11/bootstrap/golden.py`, `brief-11/bootstrap/rules.py`, `brief-11/tools/probe_safety.py`, `brief-11/tools/check_golden.py`, `brief-11/tests/test_check_golden.py` | `brief-16/bootstrap/`, `brief-16/tools/`, `brief-16/tests/` | názvy rolí a pravidla pro části; číslo účtu v testech bude `<ACCT>`, v `project51` je smyšlené dvanáctimístné číslo; golden soubory politik se vygenerují nové, 30 souborů `rl-data-*` se nekopíruje |
| `.claude/settings.json`, `.claude/agents/public-repo-security.md` | stejné cesty | upraveno 2026-12-24: názvy, role, prostředí a cesty série `project52`; výjimka délky relace pro `rl-ds-ci-eval`; osm vzorů pro výpis proměnných prostředí, které v `project51` nic nezachytí, je opravených |

**Skutečná data** v `brief-16/fixtures/real/` s repozitářem, commitem, cestou a SHA-256. Teď jen
Brief 5: `project45`, commit `52795ded204d1c1bb8aeec3abb54106c61156360`,
`results/agent/2026-12-15.json`. Soubor má řádky po pokusech: 15 úloh, režimy `tool` a `single-shot`
po 3 pokusech, pravidla po jednom.

### Krok 0: sonda a oprávnění
**Sonda.** `brief-16/probe.yaml` a `brief-16/tools/probe_ds.py`, který spouští `probe.yaml` každého
briefu a zapisuje výsledky. Testy, vlny a kdo je spouští, jsou v oddílu
[Sonda](#sonda-kdo-má-který-test). Test, který uvádí víc briefů, běží jednou.

**Bootstrap.** `brief-16/bootstrap/` s `policies/` a `roles.yaml`, jediný pro role pod `/rl/ds/`:
- vytváří `rl-ds-ci-plan`, `rl-ds-ci-apply`, `rl-ds-ci-eval` a `rl-ds-operator` (jen čtení, dokud
  část některého briefu nepřidá právo; i Brief 16 si práva pro sondu přidá vlastní částí);
- drží jediný výrok `iam:PassRole` (role `rl-ds-fn-*`, jen pro Lambdu) v jedné managed policy,
  připojené k `rl-ds-ci-apply` a `rl-ds-operator` a k žádné jiné roli. Rozhodl vlastník 2026-12-24:
  bez něj by operátor nevytvořil zkušební funkce sondy. Vytvořit smí jen ty, které přesným jménem
  povolí část některého briefu;
- pro zkušební funkce testů 1 a 5 založí roli `rl-ds-fn-probe`, která smí jen zapisovat do jejich dvou
  log groups. Roli schválil vlastník 2026-12-24 v session Briefu 17; šablonu a záznam v `roles.yaml`
  odevzdá Brief 17. S rolí ostré funkce by zkušební funkce mohla přesunout alias `live`. Ve výčtu
  v interfaces §3 je od verze 1.2;
- načítá části `<role>.brief-NN.json.tftpl` od ostatních. Každá je samostatná managed policy,
  nejvýš 6 144 znaků. Kontrola odmítne Deny, `iam:PassRole` a název `rl-ds-*`;
- trust: jen `StringEquals`, `aud = sts.amazonaws.com`, subjekt s číselnými ID, `job_workflow_ref`
  připnutý na soubor v `refs/heads/main`; výrok pro pull request připíná `workflow`. Subjekty rolí
  určuje interfaces §3: `rl-ds-ci-eval` má `ref:refs/heads/main`, prostředí `ds` má jen apply;
- trust se píše až podle skutečných claims z prvního tokenu (krok 1);
- `rl-ds-ci-eval` má `max_session_duration` 21 600 s, tedy 6 hodin: job fronty běží až 300 minut a
  zbytek je rezerva na start a úklid. Ostatní role mají 1 hodinu (B16-04). Rozhodl vlastník
  2026-12-24, výjimka je zapsaná v `docs/lab-settings.md`.

### Krok 1: společné workflow
**`ci.yml`.** Jeden pevný job na brief spouští `brief-NN/ci/offline.sh`; souhrnný job `ci` je jediný
povinný check, bez filtru cest, bez AWS. Job briefu, jehož složka obsahuje jen `BRIEF.md` a
`PLAN.md`, projde s hlášením „not started“. Jakmile je ve složce cokoli dalšího, chybějící
`ci/offline.sh` je chyba. Každý brief proto první den commitne minimální `ci/offline.sh` (X-20).

**Rozsah povinného checku** (X-12, rozhodl vlastník 2026-12-24). Drží deterministické testy, malé
simulace a nácviky na `local`. Mimo něj běží plná mřížka z kroku 9 a čtyři útoky na zdroje z Briefu 20
(fork bomba, paměťová bomba, nekonečná smyčka, záplava výstupu); plnou přestavbu `stream-v1` tam dává
už zadání Briefu 19. Spouští je nepovinný job v `ci.yml`, na kterém souhrn `ci` nezávisí (job
`heavy` a skript `brief-NN/ci/heavy.sh`); plná mřížka smí běžet i ve WSL. Ani tenhle job nemá AWS,
tajemství ani `id-token: write`. Výsledek se commituje i s hashem commitu, na kterém vznikl, a neúspěch
v něm zůstává.

**Stráže** v povinném checku, každá s testem, který na podstrčené chybě selže (B16-08, X-11):
- **pickle:** v Gitu není žádný soubor ve formátu pickle (přípona i úvodní bajty) a žádný kód ho
  nenačítá. Test odmítnutí v Briefu 17 si pickle vyrobí za běhu v dočasné složce;
- **zdroje podle stacku A5:** NAT gateway, interface VPC endpoint, SageMaker endpoint s instancemi,
  MLflow tracking server, OpenSearch, SnapStart, zákaznický KMS klíč, AppConfig experiment; k tomu
  podle pravidel žádný SageMaker training;
- **modely:** žádná cross-Region inference, tedy ID modelu ani profilu s regionálním nebo globálním
  prefixem;
- **oprávnění:** povinné joby nemají `id-token: write`, tajemství, proměnné `AWS_*` ani `boto3`;
- **data:** platné fixtures, shodné hashe sad úloh, test úniku.

**`terraform.yml`.** Plan rolí `rl-ds-ci-plan` (pull request a `main`), apply rolí `rl-ds-ci-apply`
přes prostředí `ds`, z uloženého plánu po porovnání jeho SHA-256. Staví i
[balíčky funkcí](#průřezové). Jeho první běhy z `main`, z pull requestu a z prostředí `ds` vypíší
claims nástrojem `tools/oidc_env.sh`, ještě než role existují; job pak skončí chybou u převzetí role
a to je v tu chvíli správně. Zvláštní workflow na výpis claims, které měl plán dřív, není potřeba.

**ADR s joby, které smějí mít `id-token: write`:** `brief-16/docs/adr/0002-oidc-jobs.md` (návrh).
Lab-settings ho vyžadují.

### Krok 2: `labsim.core`
Pravidlo seedu z interfaces §4 (kontrolní hodnota `6206899187888021546`, první standardní normála
`0.623733`), zapisovač a validátor `labsim-taskset/v1`, neprůhledná ID. Stejný seed dává stejné
bajty: Python 3.12 na x86_64, závislosti zamčené s hashi, 6 desetinných míst, seřazené klíče, LF,
lokálně ve WSL, v CI na `ubuntu-24.04` (B16-07). Shoda se ověřuje na obou místech.

### Krok 3: rodina `evalruns`
Model s latentní normální veličinou (vzorec v zadání), pravděpodobnost úspěchu přesně `p_c`. Testy:
při `p=0.6` je binární vnitrotřídní korelace 0,33, 0,49 a 0,71 pro `rho_T+rho_I` 0,5, 0,7 a 0,9; dvě
stejné konfigurace se při `rho_T=0.5` liší na 0,32 úloh. Navíc logisticko-normální model NIST AI
800-3 a směs s úlohami „vždy projde“ a „vždy selže“. Zmrazená sada `evalruns-v1`: řádky
`eval-result-v1` se zdrojem `sim` ve složce `data/`.

Scénář nafitovaný na Brief 10 v `evalruns-v1` nebude, protože data nejsou (rozhodnutí 8). Přidat ho
později by změnilo hash zmrazené sady; přijde proto jako nová sada se svým ID (rozhodl vlastník
2026-12-24).

### Krok 4: rodina `triage`
Řádky úloh a labelů podle interfaces §4. `dgp.yaml` zveřejňuje každé nastavení šumu; sada pravidel
selže na uvedeném podílu úloh. `triage-v1`: `train` 3 000 (750 skupin po 4 variantách),
`calibration`, `test` a `holdout` po 1 000 (jedna úloha na skupinu). `triage-llm-v1`: `development`
60, `calibration` 200, `test` 200. Holdout vzniká z druhého seedu, který má aspoň 128 náhodných bitů a
nikdy nevstoupí do Gitu; v repozitáři je `tasks.holdout.ndjson` a z labelů jen `holdout_labels_sha256`.
Pole `seed` v manifestu nese jen veřejný seed. Postup je v oddílu
[Holdout](#holdout-jen-vlastník-mimo-sdílený-checkout) (X-16).

### Krok 5: `evalstats`
- Jedna míra: Clopper-Pearson (interval a mez), t-interval na průměrech úloh, beta-binomický
  posterior na mřížce pro míry nad 0,85, design effect.
- Brána: nejmenší počet, jehož jednostranná 95% dolní mez dosáhne cíle (pro 0,80: 28 z 30, 54 z 60,
  87 ze 100, 170 z 200).
- Pár: přesný McNemar pro jeden pokus na úlohu, párový t-test a sign-flip test na rozdílech úloh,
  mez non-inferiority.
- Detekovatelný rozdíl přesným výčtem; pravidlo zastavení z kroku 8.
- `stats-golden-v1.json`: soubor se `schema` a `cases`, nejméně 40 případů pro `cp_interval`,
  `cp_bound`, `mcnemar_exact_p` a `binom_cdf`. Ostatní briefy na něm testují vlastní pomocnou
  funkci a `evalstats` neimportují.

Každá funkce je testovaná proti `scipy` nebo `statsmodels` a proti zlatým případům. Funkce, která
dostane řádky pokusů bez klíče úlohy, vyhodí chybu.

### Krok 6: detekovatelný rozdíl před výsledky
V `brief-16/README.md` je tato tabulka první, v oddílu „metric and plan“, tedy před jakýmkoli skóre
(přesný McNemar, oboustranně 0,05, síla 0,80, v bodech):

| Úloh | podíl neshod 0,2 | 0,3 | 0,4 |
|---|---|---|---|
| 30 | žádný | 27,5 | 32,5 |
| 60 | 16,5 | 20,5 | 23,5 |
| 100 | 13,0 | 16,0 | 18,5 |
| 200 | 9,5 | 11,5 | 13,0 |
| 300 | 7,5 | 9,5 | 10,5 |

Pod ní věta ze zadání: tři pokusy na úlohu zvednou sílu pro zisk 10 bodů při 100 úlohách z 0,44 na
0,64 až 0,90 podle rozdělení rozptylu, které změří pilot v kroku 13.

### Krok 7: analytický plán
`brief-16/plan/analysis-plan-v1.yaml`: estimand (rozdíl v míře úspěchu přes úlohy), jednotka, jediné
primární srovnání, test a strany, pravidlo zastavení, detekovatelný rozdíl, pořadí úloh, strop
volání, strážní metriky (neparsovatelné odpovědi, cena na úlohu), hashe promptů A a B a definice
baseline. `plan_sha256` je SHA-256 kanonického tvaru (seřazené klíče, LF). Vlastník taguje commit na
`main` jako `plan-b16-v1`. Tabulka odchylek je mimo hashovaný soubor, v `brief-16/plan/deviations.md`.
Změna po tagu je `analysis-plan-v2.yaml` s novým hashem, tagem a řádkem v té tabulce
(B16-01).

Prompty A a B (rozhodl vlastník 2026-12-24) se liší jedinou věcí:
- **A:** řádek úlohy, úplný seznam tříd a tvar odpovědi.
- **B:** totéž a navíc jeden blok, který vysvětlí význam polí `x_01` až `x_10` a jak se která třída
  obvykle projeví.

Oba napíše session v tomto kroku, bez pohledu do labelů a `dgp.yaml`, bez příkladů s řešením a bez
ladění na úlohách. Vlastník je schválí před tagem, potom se nemění. Návrhový bod (A 0,60, B 0,75,
neshoda 0,35) je předpoklad zadání, ne měření.

### Krok 8: pravidlo zastavení
A i B odpoví na každou úlohu jednou; `b` = jen B správně, `c` = jen A. `E = 2^(b+c+1) * I`, kde `I`
je integrál `t^b*(1-t)^c` od 0,5 do 1. Stop pro B při `E >= 20`, k čemuž je potřeba nejméně 7
jednostranných neshod. Stop „žádný rozdíl“ při `(0,714/0,5)^b * (0,286/0,5)^c <= 0,105`. Kontrola po
každých 10 úlohách; při 200 úlohách „bez rozhodnutí“. V návrhovém bodě (A 0,60, B 0,75, neshoda 0,35)
simulace odhaduje podíl falešně pozitivních 0,018, sílu 0,82 a průměrně 104 úloh, když je B lepší,
74, když není; pro zisk 10 bodů je síla 0,47.

### Krok 9: simulační studie
`brief-16/sim/` s kartou ADEMP. Úrovně v rozsazích ze zadání schválil vlastník 2026-12-24:

| Veličina | Úrovně |
|---|---|
| úlohy | 30, 60, 100, 200 |
| pokusy na úlohu | 1, 3, 5 |
| míra úspěchu A | 0,3, 0,6, 0,85, 0,9, 0,95 |
| `rho_T` | 0,3, 0,5, 0,7 |
| `rho_I` | 0, 0,2 |
| rozdíl B − A | 0, 5, 10, 15, 20 bodů, jen když míra B nepřesáhne 0,95 |

- **Plná mřížka:** všechny kombinace, tedy 1 152 buněk, z toho 360 s rozdílem 0; 10 000 běhů na buňku
  (chyba Monte Carlo 0,22 bodu), mimo povinný check, výsledný soubor je commitnutý.
- **Druhé dva modely** z kroku 3, logisticko-normální a směs: každý na 4 buňkách (30 a 100 úloh, míra
  0,6 a 0,9, 3 pokusy), také po 10 000 bězích.
- **Malá mřížka** v `brief-16/ci/offline.sh`: pevná, 2 000 běhů (chyba 0,49 bodu), 3 pokusy, `rho_T`
  0,5, `rho_I` 0, 30 a 100 úloh. Míra 0,6, 0,9 a 0,95 s rozdílem 0 a míra 0,6 s rozdílem 15, tedy
  8 buněk.
- **Doba běhu** není známá, změří se napřed na malé mřížce. Když odhad plné přesáhne 6 hodin, session
  navrhne vlastníkovi méně úrovní, ne méně běhů na buňku.
- **Pravidlo:** metoda, která tvrdí 0,95, musí ve svém uvedeném rozsahu dosáhnout 0,93. Očekává se:
  t-interval asi 0,95, od míry 0,90 ale jen 0,88 až 0,92; tam ho nahradí beta-binomický interval
  (0,96 až 0,97).
- **Dvě negativní kontroly musí propadnout:** Wilsonův interval přes sloučené pokusy (0,83 až 0,87) a
  test opakovaný při každém nahlédnutí (falešně pozitivní 0,14 až 0,22).

### Krok 10: kostra reportu
`python -m evalstats.report brief-16/fixtures/real/` vytiskne pro Brief 5: „rules 15 of 15, agent 7
of 15 (0.21 to 0.73); 8 tasks differ, all one way; exact McNemar p=0.0078“.

Přepočet z připnutého souboru: těch 7 z 15 je režim `single-shot` (úloha platí za správnou, když
aspoň 2 ze 3 pokusů určily příčinu). Režim `tool`, tedy skutečný agent s nástroji, má 6 z 15, liší se
na 9 úlohách a p = 0,0039. Report proto vytiskne řádek ze zadání a pod ním jmenuje režim a uvede i
druhý režim, aby „agent“ neznamenal ten lepší ze dvou.

### Krok 11: stack `16-base`
`brief-16/infra/16-base/`: buckety `rl-ds-registry-<account>-eu-north-1` a
`rl-ds-runs-<account>-eu-north-1`, tabulky `rl-ds-registry` (klíč `model_id`, sort key
`version#<artefact_sha256>` nebo `alias#<name>`), `rl-ds-locks` a `rl-ds-budget`, všechny on-demand,
a parametr `/rl/ds/bedrock/rpm_cap` s hodnotou 8. Buckety mají verzování, blokovaný veřejný přístup a
jednoho zapisujícího na prefix podle interfaces §3; `snapshots/` a `models/` se píší jednou
(`If-None-Match`) (B16-17).

### Krok 12: fronta
`evals-live.yml` podle interfaces §9: spouští ho vlastník ručně se vstupy `brief`, `suite` a
`resume_run_id`, role `rl-ds-ci-eval`, volá `brief-NN/evals/run_live.sh <suite> [--resume <run_id>]`
(B16-03). Kdo co dělá, určuje [kontrakt volání](#kontrakt-volání-pro-run_livesh).
- **Lease** `bedrock-queue` v `rl-ds-locks` podmíněným zápisem, s poli `holder` a `expires_at`,
  obnova každou minutu, uvolnění na konci i po chybě. Obnovit a uvolnit ho smí jen držitel; prošlý
  smí převzít další běh. Platí 5 minut. Když se obnova
  nepodaří, job přestane volat model.
- **Tempo a rozpočet:** nejvýš 8 volání za minutu, jedno po druhém, počítaných po briefech v
  `rl-ds-budget` včetně kouřových. Volání nad strop je odmítnuto.
- **Konec** po 300 minutách nebo 2 400 voláních s kódem 75, pak se spouští znovu.
- **Resume:** jeden řádek na `suite_id`, `task_id`, `arm`, `trial_no`; volání, které už řádek má, se
  neopakuje.
- **Relace:** `tools/oidc_env.sh` žádá o stejnou délku, jakou má role.
- **Souběh na GitHubu:** skupina `concurrency` obsahuje ID běhu. Společná skupina by druhý start
  zařadila do fronty GitHubu a odmítnutí na lease by nikdy nenastalo.
- **`brief-16/evalqueue/`**, sdílený modul podle rozhodnutí 11.

### Kroky 13 a 14: pilot a srovnání
Suity `b16-pilot`, `b16-ab` a `b16-aa`. `run_live.sh pilot`: dva jednovolací triage prompty A a B na 60
úlohách `development` z `triage-llm-v1`, 3 pokusy, 360 volání; odhadne podíl neshod a korelaci pokusů
a nikdy nemění pravidlo zastavení. `run_live.sh ab`: 200 úloh `test` v plánovaném pořadí, nejvýš 400
volání. `run_live.sh aa`: A proti druhému běhu A, nejvýš 400 volání.

### Krok 15: analýza podle plánu
Uvádí použité úlohy, `b`, `c`, `E`, rozhodnutí a strážní metriky. Interval po předčasném zastavení je
označen „descriptive“. Neparsovatelná odpověď je špatně a počítá se. Vedle A a B je baseline bez
modelu: pevná sada pravidel spočtená offline na stejných úlohách, 0 volání, jako popisný řádek mimo
primární srovnání (B16-11).

### Krok 16: nová analýza
Zdroj `real`: prošlo k z n úloh, interval na úrovni úlohy, design effect, detekovatelný rozdíl a
interval přes sloučené pokusy označený jako chybná metoda. Teď pro Brief 5, oba režimy a pravidla.
Brief 10 se doplní stejným skriptem, až přijde předávka; když v ní budou chybět řádky po pokusech,
řekne se to a použijí se počty po úlohách.

### Krok 17: web
`brief-16/site/build.py` čte `brief-NN/results/*.ndjson` a zapisuje `docs/site/`, slučuje se pull
requestem. Každá tabulka jmenuje svůj zdroj a funkci intervalu.

### Krok 18: tabulky v README
Pořadí oddílů podle pravidel (B16-15): problem; decision; metric and plan before the score; baseline;
counts with intervals; cost; failures; what it does not show; one run command; AI assistance. V nich
tři tabulky se sloupci podle zadání (Simulation, Live comparison, Real sets) a patička v přesném
znění ze zadání. Čísla vypisuje commitnutý skript.

### Krok 19: závěrečné soubory
`brief-16/DECISIONS.md`, `brief-16/TALK.md`, `brief-16/validation/claims.yaml` a
`brief-16/docs/adr/0001-unit-and-primary-analysis.md`.

### SHOULD a OPTIONAL
Jen ze zbylého času, v pořadí ze zadání. SHOULD:
1. Validace soudce: Nova Lite hodnotí doložení důkazy na 100 nahraných odpovědích, které olabeloval
   vlastník; shoda k ze 100 s přesným intervalem. Meze: jeden hodnotitel, soudce hodnotí vlastní
   model. Nikdy v bráně. Je to živé volání, takže potřebuje vlastní otagovaný plán.
2. Pack z každého `claims.yaml`: „validation-style evidence pack modelled on draft EU GMP Annex 22
   and the FDA draft framework; no regulated use; synthetic data“.
3. Jeden kódový (Lambda) evaluátor v AgentCore Evaluations, za testem 13 sondy.
4. Smíšený model (konfigurace pevná, úloha náhodná) jako tabulka citlivosti mimo povinný check.
5. Nasazení Pages nebo Quarto s ADR. Výsledky Briefů 12, 14 a 15, až budou.

OPTIONAL: MLflow App jako pohled jen pro čtení, za testem 10 sondy.

### Průřezové
**Balíčky funkcí** (X-10). Brief s funkcí dodá `brief-NN/tools/build_package.sh <out_dir>`
(Python 3.12, kola cp312 manylinux x86_64, závislosti s hashi). Smí vyrobit víc zipů; každý se
zpracuje zvlášť. `terraform.yml` má tři kroky:
- **build** bez AWS: postaví zipy, zkontroluje rozbalenou velikost nejvýš 250 MB, spočte SHA-256;
- **plan**: klíč objektu je `packages/<stack>/<sha256>.zip`, takže plán jde spočítat před nahráním;
- **apply** v prostředí `ds`: rolí `rl-ds-ci-apply` nahraje tentýž zip, ověří SHA-256 a použije
  uložený plán.

Do `packages/` nezapisuje nikdo jiný. Dvojí stavba ze stejného commitu má dát stejný hash.

**Jedna cesta výsledků do Gitu** (X-21), pro všechny briefy:
- měřicí nástroj píše do bucketu `rl-ds-runs` pod prefix, který mu dává interfaces §3: živé běhy pod
  `runs/brief-NN/<run_id>/`, release job pod `release-log/<run_id>/`, drilly pod `drill/` a
  `sandbox-drills/`;
- vlastník spustí `brief-16/tools/pull_results.py` (návrh) s jedním z těchto prefixů pod profilem
  `rl-ds-operator`, přes `python.exe` z Windows;
- nástroj zkontroluje schéma, `plan_sha256`, duplicity klíče a číslo účtu; při nálezu skončí chybou.
  Bajty nemění, konce řádků zůstanou LF a hash zapsaného souboru musí sedět se zdrojem;
- zapíše `brief-NN/results/<suite_id>.ndjson` a vedle něj `run_id` a SHA-256 zdroje; řádky
  `predictions-v1` uloží zvlášť, viz kontrakt volání;
- session briefu projde branou a otevře pull request.

Artefakt jobu není úložiště výsledků. Offline výsledky píše nástroj rovnou do `results/`.

**Terraform** (B16-09, X-24). Každý root: Terraform 1.17.0, provider `>= 6.75.0, < 7.0.0` zamčený na
6.75.0, commitnutý lock file, partial backend s klíčem `project52/brief-NN/<root>/terraform.tfstate` a
`use_lockfile = true`; cizí stack se čte jménem zdroje. Tagy `Project`, `Repo` a `ManagedBy` podle
interfaces §3. Všechny kontroly běží v jediném společném jobu
v `ci.yml` (návrh názvu `terraform-checks`), bez AWS: `fmt -check -recursive`,
`init -backend=false -lockfile=readonly`, `validate`, `test` s mock providerem a golden testy politik.
Před apply dostane vlastník souhrn plánu (vytvořeno, změněno, zrušeno) a odhad měsíční ceny.

**Bezpečnostní brána** (B16-14, X-15). Agent `public-repo-security` běží před každým pushem a před
každým commitem na cestách, které vyjmenovávají pravidla (workflow, `.claude/`, `.gitignore`,
`CLAUDE.md`, dokumenty s příkazy; v briefu `bootstrap/`, `infra/`, `handover/`, `evals/`, `sandbox/`,
politiky, nahrávky, fixtures, výsledky; `tools/`, `ops/`, `probe.yaml`), a po změně nastavení
repozitáře. Důkazy z AWS se před uložením maskují (`<ACCT>`) nástrojem s testem.

**Úklid** (X-27, B16-09). Každý stack má teardown skript a kontrolu zbytků (log groups, verze
objektů). Pořadí je v oddílu [Úklid](#úklid-a-závěrečná-stavba).

### Mapování `eval-result-v1` po suite
Návrh Briefu 16 (X-13), doplněný o suity, které uvádějí současné plány ostatních. Pole a hodnoty jsou
podle interfaces §5: `arm` je volný řetězec, `outcome` je `correct`, `wrong`, `trap`, `no_answer` nebo
`escalated`. Pevný seznam ramen (`majority`, `rules`, `model`, `llm`) má jen `predictions-v1`. Řádky
cizích briefů potvrdí jejich session.

| Suite | `task_id` | `arm` | `trial_no` | `source` | Jednotka |
|---|---|---|---|---|---|
| sada `evalruns-v1` | simulovaná úloha | konfigurace | 1 až 5 | `sim` | úloha |
| `b16-pilot` | úloha `development` z `triage-llm-v1` | `A`, `B` | 1 až 3 | `measured` | úloha |
| `b16-ab` | úloha `test` z `triage-llm-v1` | `A`, `B`, `rules` | 1 | `measured` | úloha |
| `b16-aa` | úloha `test` z `triage-llm-v1` | `A` | 1, 2 (první a druhý běh) | `measured` | úloha |
| `b16-real-b05` (návrh) | úloha Briefu 5 | `rules`, `single-shot`, `tool` | 1, nebo 1 až 3 | `real` | úloha |
| `b17-scoreboard` | úloha triage | `majority`, `rules`, `model`, `llm`, `cascade` | 1, u `llm` 1 až 3 | `measured` | úloha |
| `b17-prompt-dev-NN` | vývojová úloha | verze promptu | podle plánu 17 | `measured` | úloha; jen ladění, nikdy ne skóre |
| `b17-drill` | `drill_run_id` | druh vady | 1 | `measured` | běh nácviku; časy ve vedlejším souboru |
| `b18-llm-samples` | úloha `triage-llm-v1` | `llm` | 1 až 4 | `measured` | úloha |
| Brief 18, holdout | — | — | — | — | jen souhrnné počty v samostatném souboru; řádky po úlohách by prozradily labely |
| `b19-control`, `b19-drift` | proud | monitor nebo baseline | 1 | `measured` | proud; zpoždění a kanál ve vedlejším souboru |
| `b19-live` | `drill_run_id` | typ drillu | 1 | `measured` | běh drillu |
| `b20-verifier` | otázka | typ mutanta nebo `reference`; samotné obecné kontroly s příponou `_generic` | pořadí mutanta v otázce | `measured` | shluk po otázkách |
| `b20-agent-smoke`, `b20-agent-contrast` | otázka | `agent_first`, `agent_verified` | 1 až 3 | `measured` | otázka |

Suite `b16-probe` řádky `eval-result-v1` nevydává: je to sonda, ne měření.

- **`source`** (návrh, X-23): `sim` = výsledek úlohy vylosoval simulátor `evalruns`; `measured` =
  testovaný systém (model, pravidla, funkce, monitor) na úloze opravdu běžel, i když je úloha
  syntetická a systém žádný model nevolá; `real` = převzaté výsledky dřívějšího briefu na jeho
  vlastní sadě. Tři zdroje se nikdy neslučují.
- **`violation`** (návrh): systém porušil pravidlo, které mu suite dává, a README suity to pravidlo
  jmenuje. U `b16-*` a `b17-*` je to odpověď mimo předepsaný tvar, u `b20-*` chybná odpověď
  doručená bez varování.
- **`outcome` u zablokované odpovědi** (dotaz Briefu 20): `escalated`. Co by odpověď byla bez
  blokace, nese druhé rameno, ne další hodnota ve stejném řádku.

### Kontrakt volání pro `run_live.sh`
Návrh Briefu 16 (X-06), v souladu s interfaces §9. Ten dává pravidla fronty a hlavní rozdělení rolí,
podrobnosti jsou tady. Briefy 17, 18 a 20 píšou svůj `run_live.sh` dřív, než fronta vznikne.
Kontrakt proto vychází s prvními schématy jako `brief-16/contracts/live-call-contract-v1.md`.

| Věc | Workflow `evals-live.yml` | `brief-NN/evals/run_live.sh` se sdíleným modulem |
|---|---|---|
| Lease | Vezme `bedrock-queue` před spuštěním skriptu, obnovuje ho každou minutu a uvolní na konci i po chybě. | Sám ho nebere ani neobnovuje. Před každým voláním ověří, že ho běh stále drží; když ne, model už nevolá a skončí. |
| Vstupy | Předá proměnnými prostředí `run_id`, číslo briefu, držitele lease, strop volání, prefix v `runs/` a čas, do kdy smí volat. Jména proměnných určí kontrakt. | Bere jen `<suite>` a `--resume <run_id>`. `suite_id` je `b<NN>-<suite>`, `run_id` je `b<NN>-<YYYYMMDDTHHMMSSZ>-<8 hex>`. |
| Rozpočet | Nastaví strop briefu. | Každé volání napřed podmíněně připočte do `rl-ds-budget` a teprve potom ho pošle. Nad strop zápis neprojde a volání se neodešle. Neúspěšné volání zůstává započtené. |
| Tempo | Přečte `/rl/ds/bedrock/rpm_cap`. | Volá po jednom, s rozestupem podle `rpm_cap` (při 8 za minutu aspoň 7,5 s). Automatické opakování v SDK je vypnuté; každé opakování je nové, započtené volání. |
| Zápis | Role smí psát jen pod `runs/brief-NN/<run_id>/`. | Po každém dokončeném pokusu hned zapíše jeden objekt se všemi řádky toho pokusu, podmíněně a bez přepisu. Jméno objektu je hash klíče pokusu, takže nic neprozrazuje. |
| Resume | Předá původní `run_id`. | Načte hotové pokusy a přeskočí je. Když nesedí `plan_sha256` nebo `config_hash`, odmítne pokračovat. |
| Konec | Kód 75 ukáže jako „spustit znovu s `--resume`“. | 0 = hotovo; 75 = došel čas nebo 2 400 volání; jiný kód = chyba, nepokračovat bez kontroly. |

Pravidla navíc:

- **Pokus** je nejmenší jednotka, kterou resume opakuje. Obvykle dá jeden řádek; u Briefu 20 dva
  (`agent_first` a `agent_verified`). Klíč pokusu je `suite_id`, `task_id`, `trial_no` a seznam ramen,
  která pokus vydá. Řádky se zapíší všechny najednou, nebo žádný, a pravidlo §9 „jeden řádek na
  `suite_id`, `task_id`, `arm`, `trial_no`“ platí dál: duplicitu modul odmítne.
- **Pokus s více voláními** (Brief 20 jich má až šest) smí být rozhovor s nástroji. Skript předem řekne
  nejvyšší počet volání na pokus a modul další odmítne. Nedokončený pokus se po resume opakuje od
  začátku a jeho dřívější volání zůstávají v rozpočtu. Před začátkem modul ověří, že se celý pokus
  vejde do limitu jobu i do stropu.
- **Řádky `predictions-v1`** (Brief 17): pokus smí vedle `eval-result-v1` nést i řádek
  `predictions-v1`, tedy název třídy, nikdy text promptu nebo odpovědi.
- **Neparsovatelná odpověď** je řádek s chybným výsledkem, ne chybějící řádek. Resume ji neopakuje.
- **Ověření bez AWS:** ke kontraktu patří případy, které každý brief spustí v `ci/offline.sh` proti
  náhradě bez `boto3`: ztracený lease, volání nad strop, volání nad strop pokusu, resume bez
  opakování, nedokončený pokus, pokus se dvěma řádky, jiný `plan_sha256`, kód 75.

**Rozhodnuto vlastníkem 2026-12-24: sdílený modul** (rozhodnutí 11). `brief-16/evalqueue/` dělá za
`run_live.sh` všechno, co je v pravém sloupci, takže strop a tempo hlídá jeden kód místo čtyř. Skript
briefu dodá jen úlohy, prompt a vyhodnocení odpovědi a Bedrock sám nevolá. Kontrakt, ověřovací
případy a náhrada bez AWS se stejným rozhraním vyjdou se schématy; skutečný modul dodá krok 12 a
ostatní briefy ho berou na připnutém commitu.

### Sonda: kdo má který test
Podle stacku A3 a rozhodnutí 6 a 7. Sondu spouští vlastník.

| Kdy | Pod čím | Co |
|---|---|---|
| co nejdřív, ručně | profil vlastníka `tf-admin` | test 2; postup je v `brief-20/PLAN.md`; hned smazat |
| vlna 1, před bootstrapem | profil vlastníka `tf-admin`, jen čtení | 19 příkazů Day-0 ze stacku A3 a kvóty Bedrocku |
| první běh každého workflow | GitHub Actions | test 7 |
| vlna 2, po `16-base` | `rl-ds-operator` | testy 1, 3, 4, 5 a vlastní testy briefů; testy 8 až 13 jen pro SHOULD |
| suite `b16-probe`, po `16-base` | `rl-ds-ci-eval` přes `evals-live.yml` | test 6 a dvě volání s nástrojem |

| Test | Obsah podle stacku A3 | `probe.yaml` |
|---|---|---|
| 1 | limity Lambdy: 2 048 MB a 900 s, dvě verze, vážený alias, 50 volání | 17; výsledek čtou 19 a 20 |
| 2 | funkce ve VPC bez rout; čtyři pokusy zevnitř musí selhat | 20 |
| 3 | S3 `if-none-match` dvakrát na jeden klíč | 17 |
| 4 | podmíněný zápis do DynamoDB dvakrát na jeden klíč | 16; uvádějí ho i 17 a 18, běží jednou |
| 5 | `set-alarm-state` na zkušebním alarmu, uložit tvar události | 17 |
| 6 | jedno volání `Converse` a jedno, které žádá log-pravděpodobnosti; obě uložit jako fixtures | 16; čeká na ně 18 |
| 7 | claims prvního tokenu z `tools/oidc_env.sh`; `actions/attest` a `gh attestation verify` | brief, kterému patří workflow; atestace 17 |
| 8, 9 | AWS Signer; CodeDeploy (SHOULD) | 17 |
| 10 | SageMaker Model Registry a kvóty serverless (SHOULD); MLflow App (OPTIONAL) | 17; MLflow App 16 |
| 11 | ECR a AppConfig | žádný brief je nepotřebuje, neběží |
| 12 | Code Interpreter (SHOULD, nebo náhrada za test 2) | 20 |
| 13 | AgentCore Evaluations s kódovým evaluátorem (SHOULD) | 16 |
| 14 | jiné modely v Regionu a Cost Explorer (SHOULD) | 18; volá jiný model než Nova Lite, takže chce rozšířit `rl-ds-ci-eval` a slovo vlastníka |

- **`b16-probe` má pevný počet 4 volání** (návrh): odpověď, žádost o log-pravděpodobnosti, vynucený
  nástroj s enum argumentem (X-25, Brief 17) a volné použití nástroje (Brief 20). Počítají se do
  stropu 2 000 Briefu 16. Fixtures odpovědí přijdou do
  `brief-16/handover/b16-probe/`.
- **Délka relace** `rl-ds-ci-eval`: první běh `b16-probe` přečte čas vypršení vydaných údajů (B16-04).
- **Zkušební prostředky** vlny 2 potřebují přesná jména, aby je šlo povolit. Podle interfaces §3 je to
  `rl-ds-probe-<name>`, klíče v S3 pod `probe/` v `rl-ds-registry` a položka `probe` v `rl-ds-locks`.
  Brief 19 má v plánu ještě `rl-ds-monitor-probe`.
- **Testy 1 a 5 a test funkce Briefu 19** vytvářejí funkci, a tedy předávají roli. Operátor to smí,
  viz [krok 0](#krok-0-sonda-a-oprávnění).

## Omezení
- **Čas.** Podle zadání dvě sessions po asi pěti hodinách. Rozdělení kroků je změněné, viz
  [Odchylky od zadání](#odchylky-od-zadání). Free plan končí 9. 5. 2027, nebo dřív, když dojdou
  kredity; potom se účet zavře.
- **Volání a cena.** Plán 1 160 živých volání (360 + 400 + 400) a 4 volání sondy, strop 2 000 včetně
  kouřových volání, tedy nejvýš 4,2 hodiny fronty. Plánovaná cena asi 1,5 USD, strop 3 USD; odhad je
  podle zadání z cen tokenů třetí strany, neověřený.
- **Model a rychlost.** `amazon.nova-lite-v1:0`, nejvýš 8 volání za minutu. Kvótu 10 požadavků za
  minutu sdílí fronta `project51` a lease ji nevidí. Nova Lite nemá strukturovaný výstup.
- **Prostředí.** Python 3.12 na x86_64, `ubuntu-24.04`, lokálně WSL, konce řádků LF, závislosti s
  hashi (`pip install --require-hashes --no-deps`). Terraform 1.17.0, provider 6.75.0.
- **CI.** Povinný check běží bez AWS. Žádný pickle, žádný zdroj účtovaný po hodinách.
- **Bezpečnost.** Seed a labely holdoutu nikdy do Gitu ani do logu; holdout generuje vlastník mimo
  jakoukoli session a mimo sdílený checkout. Žádné ID, název souboru ani souhrn nesmí prozradit
  třídu. Repozitář je veřejný: žádné číslo účtu, osobní e-mail ani cesta s uživatelským jménem.
- **Statistika.** Jednotkou je úloha. Strany testu jsou pevné předem. Jedno primární srovnání.
  Čísla `sim`, `measured` a `real` se nikdy neslučují. Rozdíl pod detekovatelným rozdílem se
  neinterpretuje. Simulace „odhaduje“ nebo „ukazuje“, nikdy „dokazuje“. Platí i všechny body
  „Known pitfalls“ ze zadání.
- **Práce ve sdíleném checkoutu.** Session commituje jen vlastní složku a po konkrétních cestách.
  Každý soubor mimo `brief-16/` má předem souhlas vlastníka. Bez jeho slova se nepushuje.
- **Příkazy pro vlastníka** jsou vždy pro WSL bash: v tomto plánu, v README, runboocích, předávkách i v
  konverzaci. Blok je označený `bash`, cesty jsou `/mnt/c/...`, nástroje Windows mají `.exe` a profil platí
  jen pro jeden příkaz (`WSLENV=AWS_PROFILE AWS_PROFILE=<profil> aws.exe ...`), nikdy přes `export`. Žádný
  PowerShell. Tvar je v `docs/lab-settings.md`, oddíl „Commands for the owner“. Plán sám kroky
  vlastníka popisuje slovy; 19 příkazů Day-0 ze stacku A3 dostane vlastník přepsaných do tohoto tvaru.
- **Kroky jen pro vlastníka.** Commit 0 a první push, nastavení repozitáře, prostředí, apply a destroy
  (i přes `tools/apply.py`), sonda, holdout, zmrazení labsim v1, tag plánu, spuštění workflow,
  stažení výsledků z `runs/`, vyprázdnění bucketů, merge.

### Odchylky od zadání
Záměrné odchylky. Zadání zůstává, jak je; tady je důvod, proč plán dělá něco jinak.

| Krok | Zadání | Tento plán | Proč |
|---|---|---|---|
| vstupy | Nástroje v `project51` leží v `tools/` a stačí je zkopírovat. | Berou se z cest pod `brief-11/`; navíc `mask.py`, `rules.py` a `probe_safety.py`. | rozhodnutí 4; soubory se navzájem volají |
| vstupy, 3, 16 | Výsledky Briefu 10, scénář na něj nafitovaný a jeho nová analýza. | Začíná se jen Briefem 5; Brief 10 je pozdější předávka a scénář nová sada. | rozhodnutí 8; data nejsou |
| 0 | Sonda je jeden krok. | Dvě vlny, test 2 ručně zvlášť. | rozhodnutí 6 |
| 0 | Placené volání Nova Lite je v sondě. | Suite `b16-probe` ve frontě, po `16-base` a před tagem plánu. Není to měření: nevydává řádky výsledků a tag se na ni nevztahuje. | rozhodnutí 7 |
| 0, 1 | Bootstrap je před workflow. | Napřed sonda, pak workflow, pak bootstrap. | zadání samo chce claims přečíst dřív, než se napíše trust |
| 0 | Relaci rolí zadání neřeší. | `rl-ds-ci-eval` 6 hodin. | job fronty běží až 300 minut (B16-04) |
| 1 | `ci.yml` má jeden job na brief a souhrn. | Navíc společný job pro stráže a Terraform; job nezačatého briefu projde jako „not started“. | jedno místo pro kontroly všech rootů (X-24, X-20) |
| 1 | Čtyři stráže. | Navíc cross-Region, SageMaker training a oprávnění povinných jobů. | pravidla je zakazují (B16-08) |
| 3, 4 | `evalruns` před `triage`. | `triage` napřed. | čekají na ni Briefy 17 a 18 |
| 6 | README začíná tabulkou detekovatelného rozdílu. | Před ní je krátce problém a rozhodnutí; je to první tabulka a stojí před každým skóre. | pořadí oddílů z pravidel (B16-15) |
| 7 | Tabulka odchylek je v `analysis-plan-v1.yaml`. | Je v `brief-16/plan/deviations.md`, plán na ni odkazuje. | zápis odchylky by změnil `plan_sha256` (B16-01) |
| 7 až 10 | Session A. | Začátek Session B. | uvolňují místo krokům 11 a 12 |
| 10 | Jeden řádek pro „agent“. | K řádku ze zadání jméno režimu a druhý režim. | 7 z 15 je `single-shot`; agent s nástroji má 6 z 15 |
| 11, 12 | Session B. | Session A, hned za bootstrapem. | čekají na ně Briefy 17 až 20 (B16-05, X-02) |
| 12 | Fronta volá skript briefu. | Mezi nimi je sdílený modul `evalqueue` a kontrakt volání. | rozhodnutí 11 (X-06) |
| 13, 14 | Živé běhy jsou mezi sessions. | Session B je rozdělená na stavbu a vyhodnocení, živé běhy jsou mezi nimi. | `run_live.sh` vzniká až v Session B |
| 14, 15 | A proti B. | Navíc baseline bez modelu, offline, mimo primární srovnání. | pravidla chtějí baseline vedle každého modelu (B16-11) |
| po 19 | Úklid zadání nemá. | Krok Úklid a závěrečná stavba webu. | X-27, B16-09 |

## Výstupy
- Kořen repozitáře (vše se souhlasem vlastníka): anglický `README.md`, `DATA-LICENCES.md`,
  `.gitignore`, `.gitattributes`, `.gitleaks.toml`, `.pre-commit-config.yaml`, soubory verzí
  (`.python-version`, `.terraform-version`),
  `tools/oidc_env.sh`, `tools/apply.py`, `tools/mask.py`, `.claude/settings.json`,
  `.claude/agents/public-repo-security.md` (B16-13)
- `brief-16/contracts/` (čtyři schémata, `stats-golden-v1.json`, `live-call-contract-v1.md` s
  ověřovacími případy, `README.md`, `CHANGELOG.md`)
- `brief-16/probe.yaml`, `brief-16/tools/` (`probe_ds.py`, `pull_results.py`, `probe_safety.py`,
  `check_golden.py`)
- `brief-16/bootstrap/` (`policies/`, `roles.yaml`, golden testy, lock file, teardown)
- `.github/workflows/ci.yml`, `terraform.yml`, `evals-live.yml`
- `brief-16/infra/16-base/` (lock file, testy, teardown skript, kontrola zbytků)
- `brief-16/labsim/` a `brief-16/fixtures/labsim/v1/` (`evalruns-v1`, `triage-v1`, `triage-llm-v1`)
- `brief-16/fixtures/real/` (výsledky Briefu 5 s původem; Brief 10 později)
- `brief-16/evalstats/` včetně `evalstats.report`
- `brief-16/evalqueue/`, sdílený modul pro živá volání, a jeho náhrada bez AWS
- `brief-16/plan/analysis-plan-v1.yaml`, `brief-16/plan/deviations.md`, tag `plan-b16-v1`
- `brief-16/sim/` (karta ADEMP, malá mřížka, soubor s výsledky plné mřížky)
- `brief-16/ci/offline.sh`, `brief-16/ci/heavy.sh`, `brief-16/handover/b16-probe/`, zámky závislostí s hashi
- `brief-16/evals/run_live.sh` a `brief-16/results/*.ndjson`
- `brief-16/site/build.py` a `docs/site/`
- `brief-16/README.md`, `DECISIONS.md`, `TALK.md`, `validation/claims.yaml`,
  `docs/adr/0001-unit-and-primary-analysis.md`, `docs/adr/0002-oidc-jobs.md`

**Předávky podle zadání.** Všem: schémata, `stats-golden-v1.json`, `labsim.core` na připnutém commitu,
role, buckety, tabulky a fronta; k tomu kontrakt volání a `evalqueue`. Briefům 17 a 18: `triage-v1` a
`triage-llm-v1`, hash si připnou znovu; Briefu 18 i `holdout_labels_sha256`. Od ostatních: výsledky a
claims pro web.

## Hotovo, když
Prvních sedm bodů je ze zadání.

- [ ] CI je zelené bez AWS: zlaté případy, kontroly schémat a hashů, test úniku, malá mřížka. Test
      selže, když se žádá interval přes sloučené pokusy.
- [ ] Soubor plné mřížky ukazuje každou metodu a buňku jako počet z 10 000 s chybou Monte Carlo.
      CI selže, když negativní kontrola projde.
- [ ] Přestavění `triage-v1`, `triage-llm-v1` a `evalruns-v1` z veřejného seedu dá commitnuté
      hashe ve WSL i na `ubuntu-24.04`; `tasks.holdout.ndjson` se kontroluje jen hashem.
- [ ] Každý živý řádek nese `plan_sha256` tagu `plan-b16-v1` a tag je starší než první živé volání
      měření. Volání suity `b16-probe` tagu předcházejí a řádky výsledků nemají (rozhodnutí 7).
- [ ] Srovnání skončilo pravidlem plánu, s `b`, `c`, počtem použitých úloh a `E`. Běh A/A a
      baseline bez modelu jsou vykázané. `rl-ds-budget` ukazuje nejvýš 2 000 volání.
- [ ] Druhé spuštění fronty při drženém lease bylo odmítnuto; vlastník ho spustil během pilotu a
      maskovaný důkaz je uložený.
- [ ] Novou analýzu (Brief 5) a web staví CI ze souborů výsledků; každá tabulka jmenuje zdroj
      (`sim`, `measured`, `real`).

Navíc podle pravidel, nálezů a rozhodnutí:

- [ ] Každá stráž z kroku 1 má test, který na podstrčené chybě selže; test úniku najde podstrčený
      label.
- [ ] Každý brief s živými běhy (16, 17, 18, 20) projde ověřovacími případy kontraktu volání ve svém
      `ci/offline.sh`, bez AWS.
- [ ] Vydané údaje role `rl-ds-ci-eval` platí 6 hodin; doklad je ve výsledku sondy.
- [ ] Každý commit na hlídaných cestách a každý push má záznam o běhu bezpečnostní brány.
- [ ] Po úklidu kontrola zbytků nic nenajde, nebo vypíše, co zůstalo a proč.
- [ ] Vlastník umí odpovědět na pět otázek „Understanding check“ ze zadání.

## Otevřené otázky
### Rozhodne vlastník
Seřazeno podle toho, co blokuje dřív. Návrh je výchozí volba, ne rozhodnutí. Číslo v závorce je bod z
`review/rozhodnuti-vlastnika-2026-12-24.md`, R je dřívější číslo otázky v tomto plánu.
Otázky 1 až 4 a 6 až 14 jsou uzavřené.

| # | Otázka | Návrh | Blokuje |
|---|---|---|---|
| 5 | **Další soubory mimo `brief-16/`:** `tools/` a `.github/workflows/`. Commit 0 i první push povolil vlastník 2026-12-24 a obojí je hotové. | Až vlastník zruší omezení na plány, viz [Fáze 0](#fáze-0-před-session-a-x-15). | krok 1 |

Tyto body Brief 16 neblokují a čekají na ně jiné briefy: co dál, když funkce v testu 2 běží, ale
některý kanál projde ven (zbytek bodu 19; Brief 20), a počet alarmů (22; Briefy 17 a 19, návrh zůstat u 7).

### Uzavřené

| Otázka | Odpověď |
|---|---|
| 1: schválení tohoto znění plánu | schváleno vlastníkem 2026-12-24 |
| 2 (a), B16-04: relace `rl-ds-ci-eval` | 6 hodin (21 600 s) jen pro tuto roli, ostatní 1 hodina; rozhodl vlastník 2026-12-24, zapsáno v `docs/lab-settings.md` |
| 2 (b) a (c): číslo účtu v testech, rozsah brány | `docs/lab-settings.md` je srovnaný podle pravidel na pokyn vlastníka 2026-12-24 |
| 2 (d): `actions/attest` pro Brief 17 | připnuto na v4.2.2 v `docs/lab-settings.md` |
| 3: číselné ID repozitáře `project52` | `1509984513`, zapsáno v `docs/lab-settings.md`; prefix subjektu je `repo:pdobesh@354404008/project52@1509984513:` |
| 4: nová verze interfaces (body 20, 23, 24, 25, 27, 28) | verze 1.1 podle [návrhu](docs/interfaces-1.1-navrh.md); schválil vlastník 2026-12-24, zapsáno v `ds-interfaces-v1.md` a v `brief-16/contracts/CHANGELOG.md` |
| 6: komu patří jediný `iam:PassRole` | `rl-ds-ci-apply` a `rl-ds-operator`, jen pro `rl-ds-fn-*` a Lambdu; rozhodl vlastník 2026-12-24 |
| 7, X-12: rozsah povinného checku (12) | plná mřížka a čtyři útoky na zdroje běží mimo něj; rozhodl vlastník 2026-12-24. Plnou přestavbu `stream-v1` tam dává zadání Briefu 19. Ostatní testy jsou povinné |
| 8, R12: entropie druhého seedu (10) | náhodný seed s aspoň 128 bity, protože generátor, `dgp.yaml` i úlohy holdoutu jsou veřejné a krátký by šel uhodnout zkoušením; pravidlo `seed_for` se nemění, odvozené seedy mají dál 64 bitů; rozhodl vlastník 2026-12-24 |
| 9: `evalruns-v1` bez scénáře Briefu 10 | zmrazit po kroku 3 bez něj; scénář přijde později jako nová sada se svým ID, tedy novým řádkem v interfaces §4, který schválí vlastník; rozhodl vlastník 2026-12-24 |
| 10, R6: prompty A a B (9) | liší se jen blokem v B, který vysvětluje pole a třídy; píše je session, schvaluje vlastník před tagem, viz krok 7; rozhodl vlastník 2026-12-24 |
| 11, R9: úrovně mřížky (35) | 1 152 buněk plné mřížky a 8 buněk malé, viz krok 9; schválil vlastník 2026-12-24 |
| 12: pořadí živých běhů (21) | jeden běh v daný čas; začít smí brief s otagovaným plánem a suitou, která prošla nasucho; při shodě 16, 17, 18, 20; nikdy vedle fronty `project51`; rozhodl vlastník 2026-12-24 |
| 13, P5, P6 a N1: profily, Python a číslo účtu v testech | `tf-admin` pro bootstrap, vlnu 1 a ruční test 2, `rl-ds-operator` pro vlnu 2 a ruční kroky; Python ve WSL pro hashované soubory, `python.exe` pro nástroje s profilem vlastníka; v testech `<ACCT>`, a jen když ho Terraform odmítne, ukázkové číslo z dokumentace AWS; rozhodl vlastník 2026-12-24 podle [návrhu](docs/nastaveni-z-project50-navrh.md) |
| 13, P1 až P4: nastavení z `project50` | příkazy pro WSL bash, gitleaks a `pre-commit`, kontrola e-mailů po sloučení, `sts get-caller-identity`; schválil vlastník 2026-12-24, zapsáno v `docs/lab-settings.md`, `.gitleaks.toml` a `.pre-commit-config.yaml` |
| 14: role `rl-ds-fn-probe` | interfaces 1.2, jen tato role; schválil vlastník 2026-12-24 jako výjimku z omezení na plány, zapsáno v `ds-interfaces-v1.md` a v `brief-16/contracts/CHANGELOG.md` |
| R1, B16-21: repozitář | `pdobesh/project52`, veřejný; commit 0 (`200e0a6`) je od 2026-12-24 na `main` |
| R2, B16-12, X-14: reference a uspořádání | originály, `BRIEF.md` a `PLAN.md` jsou na místě (rozhodnutí 1 a 2); `docs/lab-settings.md` schválil vlastník 2026-12-24 |
| R3, P4: připnuté commity | `project45` a `project51` (rozhodnutí 3); Brief 10 se zatím nepřipíná |
| R4: cesty nástrojů | tabulka ve [Vstupech](#vstupy-prvního-dne), ověřeno na připnutém commitu (rozhodnutí 4) |
| R5: data Briefu 10 | začíná se bez nich (rozhodnutí 8) |
| R7: rozdělení sessions | schváleno s předchozím plánem |
| R8: číslování | kroky 0 až 19 ze zadání; „step 8“ je pravidlo zastavení, „step 13“ pilot |
| R10, B16-02, X-09: volání modelu ze sondy | suite `b16-probe` (rozhodnutí 7), počítá se do 2 000 |
| R11: chybějící texty | doplněné z originálů; doba platnosti lease (5 minut) je v interfaces od verze 1.1 |
| R13, P7: kdo aplikuje co | bootstrap vlastník lokálně, stacky přes `terraform.yml` (rozhodnutí 5) |
| B16-10, X-08: identita sondy | dvě vlny a ruční test 2 (rozhodnutí 6) |
| B16-22: nadpis „What it proves“ | zůstal jen v originálu zadání; plán ani README to slovo nepoužívají |
| X-06: modul, nebo rozhraní | sdílený modul (rozhodnutí 11) |

## Plán realizace
### Co jsem ověřil (2026-12-24)
Jen čtením a přepočtem; nic neběželo na AWS.

| Zjištění | Důsledek |
|---|---|
| `project52` byl před commitem 0 git repozitář bez commitu, `origin` je veřejný a prázdný, noreply adresa je nastavená. Na GitHubu nebylo žádné prostředí ani ruleset. `tools/` ještě neexistuje, `.claude/` je součást commitu 0. | Pořadí prvního pushe je ve Fázi 0. |
| Soubory z tabulky ve [Vstupech](#vstupy-prvního-dne) jsou v `project51` na připnutém commitu. `oidc_env.sh` volá `mask.py`; `apply.py` a `check_golden.py` importují `rules.py` a `probe_safety.py`. | Kopírovat jen dva soubory ze zadání by nestačilo. |
| Na tom commitu je délka relace napevno 3 600 s: `brief-11/bootstrap/roles.tf:232` a `oidc_env.sh:88`. | Pouhá kopie by živý job po hodině připravila o přístup (B16-04). |
| `oidc_env.sh` vypíše claims dřív, než žádá o roli. | Claims jdou přečíst z prvního běhu `terraform.yml`, zvláštní workflow není potřeba. |
| Brief 5, připnutý soubor, příčina správně aspoň ve 2 ze 3 pokusů: pravidla 15 z 15, `single-shot` 7 z 15, `tool` 6 z 15. Všechny neshody jdou jedním směrem: 8:0 dává p = 0,0078, 9:0 dává 0,0039. | Řádek ze zadání sedí na `single-shot`. Krok 10 uvede oba režimy. |
| Lokální Python nemá scipy. | Práce běží ve WSL ve virtuálním prostředí s připnutými verzemi. |
| Čísla ze zadání, která jsem přepočítal a sedí: Clopper-Pearson 0/30, 7/15 a 90/100; brány 28/30, 54/60, 87/100, 170/200 pro cíl 0,80; `E` pro b=6, c=0 je 18,1 a pro b=7 je 31,9; 0,714 = 0,25/0,35 a 0,105 = 0,10/0,95; chyba Monte Carlo 0,22 a 0,49 bodu; 360 + 400 + 400 = 1 160 volání. | Tabulku detekovatelného rozdílu, sílu pravidla zastavení a korelace 0,33, 0,49 a 0,71 jsem nepřepočítával; ověří je kód v krocích 3, 5, 6, 8 a 9. |
| 1 160 volání při 8 za minutu je nejméně 145 minut čistého běhu. | Živé běhy se do stavby nevejdou. |

### Čísla kroků
Plány ostatních briefů ještě uvádějí dřívější ID. Okna vlastníka 1 až 3 se nemění.

| Krok zadání | Dřívější ID | Kde je v tomto plánu |
|---|---|---|
| vstupy prvního dne | A1 (schémata, kontrakt), A2 (nástroje) | Session A |
| 0 sonda a oprávnění | A7 bez `terraform.yml` | Session A |
| 1 společné workflow | A4 a `terraform.yml` z A7 | Session A |
| 2 `labsim.core` | A3 | Session A |
| 3 `evalruns` | A6 | Session A |
| 4 `triage` | A5 | Session A |
| 5 `evalstats` | A8 | Session A |
| 6 detekovatelný rozdíl | A9 | Session A |
| 7 analytický plán, 8 pravidlo zastavení | A10 | Session B, stavba |
| 9 simulační studie | A11 | Session B, stavba |
| 10 kostra reportu | A12 | Session B, stavba |
| 11 `16-base` | B1 | Session A |
| 12 fronta | B2 | Session A |
| 13 pilot, 14 srovnání | B3 (skripty) | skripty Session B, běhy okno vlastníka 3 |
| 15 analýza podle plánu | B4 (kód), B7 (výsledek) | Session B, obě části |
| 16 nová analýza | B5 | Session B, stavba |
| 17 web | B6 (stavba), B10 (pull request) | Session B, obě části |
| 18 tabulky v README | B8 | Session B, vyhodnocení |
| 19 závěrečné soubory | B9 | Session B, vyhodnocení |
| SHOULD a OPTIONAL | B11 | Session B, vyhodnocení |
| Úklid (v zadání není) | B12 | po všech briefech |

### Pořadí a závislosti
Ostatní čtyři sessions začínají offline ze stubů podle interfaces a na žádný živý systém nečekají
(B16-20). Na těchto pět věcí ale čeká jejich nasazení nebo měření, a proto jdou napřed:

| Co | Krok | Kdo čeká |
|---|---|---|
| Schémata a kontrakt volání | vstupy | 17, 18, 20 před psaním `run_live.sh` |
| `terraform.yml` a bootstrap rolí | 1, 0 a okno vlastníka 1 | 17, 18, 19, 20 před prvním apply |
| Stack `16-base` | 11 a okno vlastníka 1 | 17, 18, 19 a 20 před svým stackem |
| Fronta a `evalqueue` | 12 a okno vlastníka 1 | 17, 18 a 20 před živým během |
| `triage-v1`, `triage-llm-v1` | 4 a okno vlastníka 2 | 17, 18 |

### Fáze 0: před Session A (X-15)
Session může připravit návrhy souborů; schvaluje, commituje a pushuje jen na pokyn vlastníka. Nezávisle
na tom může vlastník hned spustit ruční test 2 a vlnu 1 sondy (příkazy Day-0 jsou ve stacku A3).

**Omezení z 2026-12-24** (jen plány) vlastník týž den zrušil; viz [Stav stavby](#stav-stavby-2026-12-25).
Mimo plán zůstalo toto:

- Commit 0 (`200e0a6`) je na GitHubu; brána nad ním skončila WARN bez BLOCK. Zůstává, jak je.
- Nastavení GitHubu z bodu 5 není opravené, `pre-commit install` se nespouštěl. Větve a worktree
  (bod 6), ruleset (bod 7) ani prostředí `ds` (bod 8) nejsou založené.
- `tools/`, `.github/workflows/`, `brief-16/bootstrap/` ani žádný kód nejsou začaté.
- V `CLAUDE.md` chybí balíček `evalqueue` mezi balíčky Briefu 16 a věta o přepínači nezná režim
  `certified`. Opravuje vlastník.

Další krok, až vlastník omezení zruší: body 5 až 8 níže a potom krok 1.

1. **Rozhodnutí:** otázka 5.
2. **Obsah commitu 0:** čtyři referenční soubory, zadání a plány, které v repozitáři už leží, i s
   návrhem a changelogem interfaces 1.1; anglický kořenový `README.md` bez starých čísel briefů
   (X-28); `DATA-LICENCES.md`; `.gitignore` (stav a plány Terraformu, `*.tfvars` kromě příkladů,
   `backend.hcl`, labely a seed holdoutu, stažené balíčky);
   `.gitattributes` s LF; `.python-version`, `.terraform-version`; `.gitleaks.toml` a
   `.pre-commit-config.yaml` (hook se zatím neinstaluje, protože by odmítal commity přes `git.exe`);
   `.claude/settings.json` a agent `public-repo-security`. Agent musí být hotový před commitem, jinak
   brána nemá podle čeho běžet.
   Tyto soubory jsou commit 0. Celá brána, i s dotazy na AWS pod
   `claude-ro`, na nich ten den skončila WARN bez BLOCK. Nálezy: politika logů v ručním testu 2
   (`brief-20/PLAN.md`, předáno Briefu 20) a nastavení GitHubu z bodu 5. Soubory změněné po bráně se
   kontrolovaly znovu před commitem.
3. **Brána** nad celým obsahem: číslo účtu, ARN, osobní e-mail, cesta s uživatelským jménem, tajemství,
   adresa autora. BLOCK zastaví push, WARN chce souhlas vlastníka.
4. **Commit 0 a první push** na `main`, na slovo vlastníka.
5. **Nastavení repozitáře** podle schválených lab-settings, zatím bez rulesetu; tajemství `ACCOUNT_ID`.
   Odchylky k 2026-12-24: povolený je i squash a merge commit, smějí běžet všechny akce i bez připnutí
   na SHA a běhy z forků schvaluje jen u nových přispěvatelů. Upozornění Dependabotu na zranitelné
   závislosti jsou vypnutá; brána je doporučuje zapnout. Opravit před prvním workflow.
6. **Větev a worktree na brief,** založené z commitu 0.
7. **Ruleset** na `main`, zatím bez povinného checku; `ci` se do něj přidá po kroku 1. Pravidla chtějí
   worktree dřív než ruleset, protože po něm se na `main` jde jen pull requestem.
8. **Prostředí `ds`:** vlastník jako povinný schvalovatel, jen `main`, bez obejití adminem. Musí být
   dřív, než ho jmenuje první workflow; totéž později platí pro `ds-release` a `ds-holdout`.

### Session A: kontrakty, platforma, data, statistika
Pořadí určuje tabulka. Brána `public-repo-security` běží před commitem u kroků označených **G** a
před každým pushem.

| Krok | Co vznikne | Hotovo, když | Odebírá |
|---|---|---|---|
| Vstupy: schémata | Čtyři schémata, kontrakt volání s ověřovacími případy a náhradou modulu bez AWS, tabulka mapování po suite, význam `source`, pravidlo pro intervaly, `CHANGELOG.md` | schémata validují příklady z interfaces; kontrakt a mapování poslané ostatním sessions k potvrzení | Briefy 17 až 20 |
| Vstupy: nástroje **G** | `tools/`, `bootstrap/rules.py` a golden testy převzaté z `project51`, délka relace jako parametr; zámky závislostí s hashi; `fixtures/real/` pro Brief 5 | testy běží lokálně ve WSL; `rl-data`, `/rl/data/` ani napevno 3 600 s nezbylo; SHA-256 souborů sedí | všichni |
| 0, sonda **G** | `probe.yaml`, `probe_ds.py`, tabulka testů | načte `probe.yaml` všech briefů, test uvedený víckrát spustí jednou; bez slova vlastníka nespustí nic, co zapisuje nebo stojí peníze | vlastník |
| 1 **G** | `ci.yml` s joby po briefech, společným jobem a souhrnem `ci`; `brief-16/ci/offline.sh`; stráže; `terraform.yml` se stavbou balíčků; ADR 0002 | CI zelené bez AWS; každá stráž má test, který selže; zkušební balíček má při dvojí stavbě stejný hash | všichni |
| → | **Mezikrok vlastníka:** sloučit krok 1, přidat `ci` do rulesetu, přijmout ADR 0002, spustit `terraform.yml` z `main`, z pull requestu a s prostředím `ds` | claims ze tří běhů jsou uložené jako fixture; job končí chybou, protože role ještě není | krok 0 |
| 0, bootstrap **G** | Čtyři role, `policies/`, `roles.yaml`, kontrola částí, trust podle přečtených claims | golden testy čtyř rolí; výrok `iam:PassRole` je v bootstrapu právě jeden a mají ho jen `rl-ds-ci-apply` a `rl-ds-operator`; relace `rl-ds-ci-eval` 6 hodin, ostatních 1 hodina | všichni |
| 2 **G** | `labsim.core`: seed, zapisovač, validátor, neprůhledná ID | test kontrolní hodnoty; stejné bajty z WSL i z `ubuntu-24.04` | Briefy 19 a 20 |
| 11 **G** | Stack `16-base`: dva buckety, tři tabulky, `rpm_cap` = 8, teardown skript | kontroly Terraformu; testy s mock providerem; souhrn plánu a měsíční cena pro vlastníka | Briefy 17 až 20 |
| 12 **G** | `evals-live.yml`, modul `evalqueue`, suite `b16-probe`, `pull_results.py` | ověřovací případy kontraktu projdou; offline testy: druhý držitel odmítnut, obnova po minutě, uvolnění po chybě, převzetí prošlého lease, zastavení po ztrátě lease, odmítnutí nad strop, resume neopakuje volání, kód 75; každý záporný test má kladný protějšek; `pull_results.py` pod Windows zapíše soubor se stejným hashem, jaký má zdroj | Briefy 17, 18, 20 |
| → | **Okno vlastníka 1** (níže) | role, `16-base` a fronta existují | Briefy 17 až 20 |
| 4 **G** | Rodina `triage`, `dgp.yaml`, generátor pro veřejný i druhý seed | veřejné části se přestaví na stejné hashe; test úniku třídy z ID, názvů a souhrnů; generátor odmítne zapsat labely holdoutu do git stromu a odmítne druhý seed kratší než 32 hexadecimálních číslic | Briefy 17 a 18 |
| → | **Okno vlastníka 2** (níže) | holdout, zmrazení labsim v1 | Briefy 17 a 18 |
| 3 **G** | Rodina `evalruns` (tři modely) a `evalruns-v1` | testy korelací 0,33, 0,49, 0,71 a neshody 0,32 z dvourozměrné normály | kroky 5 až 9 |
| 5 | `evalstats` a `stats-golden-v1.json` | shoda se scipy nebo statsmodels; chyba při řádcích bez klíče úlohy | všichni |
| 6 | Kostra `brief-16/README.md` v pořadí z pravidel a tabulka detekovatelného rozdílu | přesný výčet dá hodnoty ze zadání; neshoda se zapíše do `DECISIONS.md` | čtenář |

Když čas nevyjde, přesunou se do Session B kroky 6 a 3. Pořadí po krok 4 se nemění, protože na něm
závisí ostatní. Zmrazení labsim v1 v okně 2 pokrývá `triage`; `evalruns-v1` se zmrazí po kroku 3.

### Okno vlastníka 1: role, `16-base`, fronta
1. Vlna 1 sondy, pokud ještě neproběhla.
2. Sloučit pull requesty kroků 0, 11 a 12 spolu s částmi bootstrapu, které už ostatní briefy odevzdaly.
   Lepší je jeden apply po všech než pět apply po jednom; kdo části nestihne, jde do dalšího. Role
   `rl-ds-fn-probe` od Briefu 17 ale musí být už v prvním, bez ní nejdou ve vlně 2 testy 1 a 5.
3. Přečíst souhrn plánu a cenu, aplikovat bootstrap lokálně, potom `16-base` přes `terraform.yml`.
4. Vlna 2 sondy pod `rl-ds-operator`.
5. Spustit suitu `b16-probe`: 4 volání, claims `evals-live.yml` a délka relace.
6. Uložit maskované výsledky sondy a oznámit ostatním sessions, že role, `16-base` a fronta existují.

### Okno vlastníka 2: holdout a zmrazení
#### Holdout: jen vlastník, mimo sdílený checkout
Postup k X-16:

1. Vlastník si naklonuje repozitář do samostatné složky mimo `C:\pokusy\project52`, mimo všechny
   worktree a mimo složky, ke kterým má přístup kterákoli session.
2. Vytvoří seed: 16 náhodných bajtů z kryptografického generátoru systému, zapsaných jako 32
   hexadecimálních číslic. Generátor ho čte ze souboru nebo skrytého dotazu, nikdy z argumentu nebo
   proměnné prostředí, kratší zápis odmítne a vypisuje jen počty a hashe. Napřed vše vyzkouší na
   zkušebním seedu.
3. Do pull requestu jdou jen `tasks.holdout.ndjson` a `holdout_labels_sha256` v manifestu.
4. Seed a labely zůstávají u vlastníka. Bucket `rl-ds-holdout` vzniká až ve stacku `18-decide`; teprve
   potom vlastník porovná SHA-256 s manifestem a labely nahraje.
5. Zmrazí labsim v1 a oznámí Briefům 17 a 18 připnutý commit a hashe.

### Session B: stavba
| Krok | Co vznikne | Hotovo, když |
|---|---|---|
| 7 a 8 **G** | `analysis-plan-v1.yaml` včetně hashů promptů a definice baseline, `deviations.md`, pravidlo zastavení, `plan_sha256` | simulace v návrhovém bodě dá hodnoty blízké 0,018, 0,82, 104 a 74; zápis odchylky hash nezmění |
| 9 **G** | Simulační studie: karta ADEMP, malá mřížka v `offline.sh`, plná mřížka spuštěná na pozadí | pravidlo 0,93 platí ve stanoveném rozsahu; obě negativní kontroly propadnou |
| 10 **G** | `evalstats.report` nad `brief-16/fixtures/real/` | vytiskne řádek pro Brief 5 ze zadání a pod ním oba režimy |
| 13 a 14, skripty **G** | `run_live.sh` pro `pilot`, `ab`, `aa`; přísný parser; baseline z pravidel na stejných úlohách | ověřovací případy kontraktu projdou; běh nasucho proti nahraným odpovědím; každý řádek nese `plan_sha256`; `ab` po přerušení a `--resume` dopočítá stejné `b`, `c` a `E` jako bez přerušení |
| 15, kód | Analýza podle plánu, napsaná a otestovaná na `evalruns-v1` | na simulovaných datech vydá `b`, `c`, `E`, rozhodnutí a strážní metriky |
| 16 **G** | Nová analýza Briefu 5 | tabulka „Real sets“ se staví z `fixtures/real/`; druhý soubor stejného tvaru přidá Brief 10 bez změny kódu |
| 17, stavba | `site/build.py` a `docs/site/` | CI postaví web ze souborů výsledků; každá tabulka má zdroj |

### Okno vlastníka 3: tag a živé běhy
1. Po sloučení kroků 7 až 9 a skriptů 13 a 14 otagovat commit na `main` jako `plan-b16-v1`. Metody
   musí projít simulací dřív, než se použijí. Od té chvíle se `analysis-plan-v1.yaml` nemění.
2. `pilot`: 360 volání, asi 45 minut. **Během něj spustit `evals-live.yml` podruhé;** odmítnutí na
   drženém lease je akceptační důkaz, uloží se maskovaný (B16-06).
3. `ab` (nejvýš 400), potom `aa` (nejvýš 400). Při kódu 75 spustit znovu s `resume_run_id`.
4. Běží vždy jen jeden živý běh a nikdy vedle fronty `project51`. Začít smí brief, který má otagovaný
   plán a suitu, která prošla nasucho; když je jich připravených víc, platí pořadí 16, 17, 18, 20.
5. Stáhnout řádky nástrojem `pull_results.py`.

### Session B: vyhodnocení (krátké, po živých bězích)
| Krok | Co vznikne | Hotovo, když |
|---|---|---|
| 15, výsledek **G** | Výsledky v `brief-16/results/` a analýza podle plánu | srovnání skončilo pravidlem plánu; A/A a baseline vykázané; `rl-ds-budget` nejvýš 2 000 |
| 18 | Tři tabulky README a patička | čísla se generují ze souborů, ne ručně; každá tabulka jmenuje zdroj a funkci intervalu |
| 19 | `DECISIONS.md`, `TALK.md`, `claims.yaml`, ADR 0001 | ADR vysvětluje průměry po úlohách, přesné testy a jedno srovnání místo pořadí |
| 17, pull request | Web s výsledky Briefu 16 | merge provede vlastník |
| SHOULD a OPTIONAL | Podle zbylého času, v pořadí ze zadání | každý bod má záznam, zda je hotový, nebo ne |

### Úklid a závěrečná stavba
Až ostatní briefy dokončí měření a předají výsledky (X-27, B16-09). Destroy dělá jen vlastník.

1. Všechny výsledky z bucketu `rl-ds-runs` jsou v Gitu a jejich SHA-256 sedí.
2. Závěrečná stavba webu ze všech `brief-NN/results/*.ndjson` a `claims.yaml`, merge.
3. Destroy v tomto pořadí: `19-monitor` a `20-sandbox` kdykoli po svých drillech; `18-decide` před
   `17-serve`, dokud Brief 18 nepotvrdí, že replay model Briefu 17 nevolá; potom `16-base`; bootstrap
   poslední, protože Lambda ještě při mazání síťových rozhraní Briefu 20 potřebuje roli.
4. Před zrušením `16-base` vlastník potvrdí smazání obsahu bucketů včetně verzí; je nevratné.
5. Skript na zbytky projde log groups, verze objektů, alarmy, parametry a anomaly model a vypíše, co
   zůstalo. Vše před zavřením účtu 9. 5. 2027.

### Akceptační body a kde se splní
| Akceptační bod | Krok |
|---|---|
| CI zelené bez AWS, test na sloučené pokusy, stráže | 1, 5, 9 |
| Soubor plné mřížky, negativní kontroly | 9 |
| Přestavění sad na commitnuté hashe | 2, 3, 4 |
| `plan_sha256` v každém živém řádku, tag starší než první měřené volání | 7, 13 a 14, okno vlastníka 3 |
| Srovnání ukončené pravidlem, A/A, baseline, rozpočet | 15 |
| Odmítnutý druhý start fronty | 12 offline, okno vlastníka 3 živě |
| Nová analýza a web z CI | 16, 17 |
| Kontrakt volání u briefů s živými běhy | vstupy, 12 |
| Délka relace role | 0, okno vlastníka 1 |
| Brána a maskování | Fáze 0, kroky **G** |
| Úklid a zbytky | Úklid |

### Rizika
- **Blokující vstupy.** Bez commitu 0 a agenta brány nejde commitnout téměř nic. Ostatní sessions
  mohou pracovat offline ze stubů, ale bez okna vlastníka 1 nic nenasadí ani nezměří.
- **Vypršení údajů v živém jobu.** Že role smí mít delší relaci, je znalost AWS, ne údaj z reference;
  ověří ji `b16-probe`. Když delší relace nepůjde, job si před vypršením
  vyžádá nový OIDC token a údaje obnoví.
- **`<ACCT>` v testech Terraformu.** Převzaté testy předávají dvanáctimístné číslo. Jestli Terraform s
  mock providerem přijme v ARN text `<ACCT>`, není ověřené; ukáže to první golden test. Když ne,
  použije se v testech Terraformu ukázkové číslo z dokumentace AWS a nic jiného; vlastník to schválil
  předem 2026-12-24. Potom se upraví i `CLAUDE.md`, `docs/lab-settings.md` a agent brány.
- **Síla srovnání.** Pro zisk 10 bodů má pravidlo zastavení sílu 0,47. Výsledek „bez rozhodnutí“
  nebo „žádný rozdíl“ je platný výsledek, ne selhání briefu.
- **Brief 5 je malý.** 15 úloh stačí na kostru reportu, ne na obecný závěr; README to řekne.
- **Sdílená kvóta.** Lease nevidí frontu `project51`.
- **Nova Lite bez strukturovaného výstupu.** Vysoký podíl neparsovatelných odpovědí sníží obě
  míry; hlídá ho strážní metrika.
- **Čas Session A.** Dvanáct položek, mezikrok a dvě okna vlastníka jsou na pět hodin těsné; pořadí
  je zvolené tak, aby při skluzu ostatní sessions už měly, co potřebují.
- **Shoda bajtů.** Různé prostředí nebo verze numpy může změnit poslední číslice; proto zámek s
  hashi a kontrola ve WSL i v CI.

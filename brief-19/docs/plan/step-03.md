# Fáze 3: podrobný plán kroku 3
Navazuje na `brief-19/PLAN.md`, krok 3. Názvy, které nejsou v interfaces 1.2 ani ve společném zadání, jsou **návrh** (seznam je na konci kroku). Přepočítáno jen to, co je označené „přepočet“; ostatní čísla jsou převzatá z PLAN.
### Krok 3: Scorer, řádky `inference-log-v1`, zpožděné labely
#### Vstupy a závislosti
- Krok 1: řádky úloh a labelů pro `reference`, jeden proud každého splitu a stub. Trénink se poprvé pustí ještě před zmrazením v kroku 2 (viz 3.4), konečné soubory vzniknou až ze zmrazené sady.
- `brief-16/contracts/inference-log-v1.schema.json` (v pracovní kopii už je; má dvě varianty řádku, `request` a `label`, obě zakazují pole navíc). Zamčené `numpy` 2.5.5 (stack A4). Trénink nepotřebuje `scipy` ani `scikit-learn`.
#### Soubory

| Cesta | Obsah |
|---|---|
| `brief-19/b19_monitor/constants.py` | šest tříd v pořadí tabulky z interfaces §4, jména příznaků, velikost dávky 200, zpoždění 3. Pořadí tříd se nečte z `dgp.yaml` |
| `brief-19/b19_monitor/canonical.py`, `reference.py` | kanonický zápis JSON a NDJSON a SHA-256; načtení referenčního souhrnu s kontrolou hashe |
| `brief-19/b19_monitor/scorer.py` | načtení modelu s kontrolou hashe, výpočet `pred` a `p_max`, složení řádku `inference-log-v1`. Netrénuje a nezná labely |
| `brief-19/b19_score/train_standin.py` | trénink; čte labely `reference`, proto nesmí být v `b19_monitor` |
| `brief-19/b19_score/build_reference.py` | stavba referenčního souhrnu |
| `brief-19/b19_score/delayed_labels.py` | převod řádků labelů na zpožděné labely; jediné místo, kde se label mění na vstup monitoru |
| `brief-19/plan/standin-model-v1.json`, `reference-summary-v1.json` | model; referenční souhrn, asi 2 MB (odhad) |
| `brief-19/tests/test_scorer.py`, `test_inference_log.py`, `test_delayed_labels.py`, `test_leak_input.py` | testy níže |

#### Postup
- 3.1 `constants.py` a `canonical.py`. Ověření: na řádcích stubu dá stejné bajty jako zapisovač generátoru.
- 3.2 Rozdělení `reference` na část `fit` a část `monitor`. Ověření: disjunktní, sjednocení je 20 000 řádků, žádná skupina v obou.
- 3.3 Trénink na `fit`, zápis modelu, dva běhy po sobě dají stejné bajty.
- 3.4 Kontrola použitelnosti na části `monitor`, před zmrazením sady: chybovost musí být od 0,17 do 0,23 (**návrh** pásma), protože čísla kroku 6 a volba H v kroku 9 stojí na 0,20. Mimo pásmo se upraví `dgp.yaml` a krok 1 se opakuje; `control_*` a `drift` se při tom neskórují. Zkušební běh nic do `plan/` nezapisuje.
- 3.5 Scorer s kontrolou hashe a řádky `inference-log-v1`; 3.6 zpožděné labely. Obojí se kontroluje proti schématu. 3.7 Referenční souhrn ze zmrazené sady, zápis hashů.
- 3.8 Leak test a test tolerance zapojit do `brief-19/ci/offline.sh`.
#### Podrobnosti: rozdělení `reference`
- Řádek patří do `fit`, když `int(group_id, 16) mod 5 = 0`, jinak do `monitor`. Asi 4 000 a 16 000 řádků; skutečné počty nese souhrn. Hash skupiny funguje, ať má skupina jednu variantu, nebo víc, a nezávisí na pořadí řádků. Z `monitor` se počítá jen to, co závisí na modelu: rozdělení `p_max`, mix `pred`, chybovost. Model tyto řádky neviděl, takže čísla nejsou zkreslená tréninkem. Ze všech 20 000 řádků se počítá to, co na modelu nezávisí: KS proti příznakům, průměry a odchylky, `service`, nuly, průměry 100 referenčních dávek. Čísla kroku 6 (200 proti 20 000) proto platí dál.
- Cena: standardní chyba referenční chybovosti je 0,0032 místo 0,0028, proti 0,028 u jedné dávky (přepočet, chybovost 0,20). Zamítnuto: trénink i reference na týchž řádcích (chybovost vyjde nízká); křížové skóry z pěti modelů (jejich `p_max` patří jiným modelům než tomu nasazenému).
#### Podrobnosti: trénink
1. Vstupy modelu jsou jen `x_01` až `x_10`. `f_01` až `f_06` signál třídy nemají a `service` je samostatný kanál data driftu. Cíl je `label_observed`; `fault_class` a další pole labelu čtečka zahodí hned při čtení.
2. Standardizace `z = (x - m) / s`. Průměr `m` a odchylka `s` (dělí se *n*) jsou z `fit`, počítají se `math.fsum`, zaokrouhlí na 6 desetinných míst a trénuje se už se zaokrouhlenými. `s` rovné 0 je chyba.
3. Minimalizuje se `J(W) = -(1/n) · součet log p(y|z) + (λ/2) · součet W²`, `λ` = 0,0001, `W` má 6 řádků (třídy) a 11 sloupců (10 příznaků a konstanta). Penalizuje se i konstanta: `J` je pak ostře konvexní, má jediné minimum a sloupce `W` mají součet 0 bez volby referenční třídy. `λ` se neladí.
4. Newtonova metoda z nulové matice, celý hessian 66 × 66, float64. Krok se půlí (nejvýš 20krát), jen když `J` vzroste o víc než 1e-12. Konec: největší absolutní složka gradientu nejvýš 1e-12. Nejvýš 50 iterací, potom chyba a žádný soubor. Žádná náhoda, tedy ani seed.
5. Řádky jdou do výpočtu v pořadí souboru, BLAS s jedním vláknem (`OPENBLAS_NUM_THREADS=1` v `offline.sh`). Koeficienty se zaokrouhlí na 6 míst, `-0.0` se změní na `0.0`. Skóruje se vždy zaokrouhleným modelem ze souboru, nikdy maticí z paměti.
- Přepočet jen standardní knihovnou na vymyšlených datech (1 500 řádků, 6 tříd, stejné `λ`): 6 kroků, gradient 2e-14; opačné pořadí řádků změnilo koeficienty nejvýš o 4e-14; součet sloupců nejvýš 1e-13. Zaokrouhlení na 1e-6 má tedy velkou rezervu. Chybovost na trénovacích řádcích vyšla 0,345, na 20 000 nových 0,390, což ukazuje směr zkreslení. Na skutečné `stream-v1` ani s `numpy` to neběželo.
#### Podrobnosti: JSON modelu a hash
- Pole: `schema` (`b19-standin/v1`), `model_id` (`b19-standin`), `executed_version` (`"1"`), `classes` (6), `features` (10), `mean` (10), `scale` (10), `coef` (6 × 10), `intercept` (6), `l2`, `n_fit`, `split_rule` (text pravidla), `taskset_sha256`, `synthetic` (`true`). Verze `numpy`, čas ani cesta v souboru nejsou. Bajty: UTF-8, seřazené klíče, bez mezer, floaty na 6 desetinných míst, celá čísla bez tečky, jeden LF na konci. NaN a nekonečno jsou chyba zápisu.
- `artefact_sha256` = SHA-256 bajtů souboru. V souboru modelu není; očekávanou hodnotu nese referenční souhrn, který tu slouží jako manifest. Řetěz: plán → hash prahů → `reference_summary_sha256` v prahách → `artefact_sha256` v souhrnu → soubor modelu.
#### Podrobnosti: načtení a neshoda
- Scorer dostane cestu a očekávaný hash. Přečte bajty jednou, spočítá hash, porovná a teprve potom parsuje **tytéž** bajty. Následuje kontrola rozměrů, pořadí tříd a příznaků, konečnosti čísel a `scale` > 0. Neshoda nebo vadný tvar: výjimka, nenulový konec, žádný výstupní řádek (zapisuje se do dočasného souboru a přejmenuje až na konci). Hláška uvede očekávaný a skutečný hash, žádnou cestu. Přepnutí na náhradní pravidla neexistuje, `fallback` je proto vždy `false`.
- Funkce monitoru zkontroluje, že `artefact_sha256` každého řádku dávky je ten ze souhrnu. Jinak běh odmítne jako chybu, ne jako poplach: `p_max` a chybovost patří jinému modelu.
#### Podrobnosti: `pred`, `p_max`, pole řádku
- `p` = softmax z `W·z` po odečtení největší hodnoty. `pred` je třída s největším nezaokrouhleným `p`, při přesné shodě ta s nižším pořadím. `p_max` se zaokrouhlí na 6 míst. Chybějící pole, `null` nebo NaN na vstupu je chyba.

| Pole | Přesné pravidlo |
|---|---|
| `request_id` | prvních 16 hex z `sha256("<taskset_id>/request/<task_id>")` (**návrh**). Nezávisí na `drill_run_id`, takže offline a živý běh mají stejné bajty |
| `occurred_at` | kopie `ts` beze změny |
| `source`, `model_id`, `executed_version` | `drill`, `b19-standin` (**návrh**), `"1"` |
| `artefact_sha256` | skutečný hash načtených bajtů, ne opsaná konstanta |
| `task_id`, `x_*`, `f_*`, `service` | kopie z řádku úlohy po injekci, bez standardizace; `task_id` monitor nepoužívá |
| `pred`, `p_max` | jak výše |
| `fallback`, `latency_ms`, `synthetic` | `false`, celé číslo `0`, `true` |

- Nepřenášejí se `group_id`, `variant_no`, `split`, `summary`: schéma je zakazuje a `split` by prozradil druh proudu. Číslo dávky nese jméno objektu, ne řádek. Pořadí řádků je pořadí úloh. Čas nesmí nic prozradit: `ts` smí záviset jen na čísle dávky a pořadí v ní, stejně pro všechny proudy. Skórované řádky (řádově 1 GB, odhad) se neukládají ani nehashují, počítají se po proudech; ukládá se jen stub a objekty pod `drill/`.
#### Podrobnosti: zpožděné labely
- Řádek má právě tři pole: `request_id`, `label_observed`, `labelled_at`. Tvar už hlídá varianta `label` schématu Briefu 16, vlastní schéma není potřeba. Jedna dávka = jeden UTC den. `labelled_at` je půlnoc začátku dne dávky *b* + 3, pro všech 200 řádků stejná. Je později než každý `occurred_at` dávky *b* + 2 a nejvýš roven prvnímu z dávky *b* + 3. Počítá se jako den z `occurred_at` plus 3 dny, bez hodin počítače.
- Soubor `labels/<NN>.ndjson` nese labely dávky `NN`, tedy totéž číslo jako `batches/<NN>.ndjson` (dvě číslice). Při zpracování dávky *t* dostane funkce monitoru jen labely dávky *t* − 3; pro *t* = 0, 1, 2 prázdný seznam. Funkce to nezávisle ověří: každý `labelled_at` musí být nejvýš největší `occurred_at` dávky *t* a zároveň větší než největší `occurred_at` dávky *t* − 1. Porušení je chyba běhu.
- Spojení: stav monitoru drží `request_id` a `pred` posledních tří dávek (600 dvojic). Label bez predikce, chybějící nebo dvojitý label je chyba. Chyba klasifikace je `pred` různé od `label_observed`. `unseen` je platný label a vždy chyba, protože scorer tuto třídu nezná. **Konec proudu:** použijí se labely dávek 0 až 56 při zpracování 3 až 59. Labely dávek 57 až 59 by přišly v 60 až 62, proto se nezapisují ani do `drill/`, ani do vstupu offline běhu. Proud má 57 souborů labelů (11 400 řádků). Accuracy tak vyhodnotí 57 dávek a v dávkách 0 až 2 poplach mít nemůže.
#### Podrobnosti: referenční souhrn (`schema` = `b19-reference-summary/v1`, stejný kanonický zápis)

| Pole | Obsah | Z řádků |
|---|---|---|
| `taskset_sha256`, `artefact_sha256`, `model_id`, `synthetic`; `n_all`, `n_fit`, `n_monitor`, `batch_size` | vazby; počty řádků a 200 | |
| `x_sorted` | pro každý z 10 příznaků všech 20 000 hodnot vzestupně: přesný dvouvýběrový KS, z týchž hodnot se odvodí meze PSI | všechny |
| `x_mean`, `x_sd` | pro CUSUM, `math.fsum`, dělí se *n* − 1, 6 míst; standardní chyba průměru dávky je `x_sd`/√200 | všechny |
| `batch_mean_min`, `batch_mean_max` | nejnižší a nejvyšší ze 100 průměrů po 200 po sobě jdoucích řádcích, pro každý příznak | všechny |
| `service_counts` | služba → počet, abecedně, bez čtení `dgp.yaml` | všechny |
| `zero_or_missing`, `n_cells` | počet přesných nul mezi `x_*` a počet buněk 200 000 | všechny |
| `p_max_sorted`; `pred_counts` | seřazené `p_max`; šest počtů v pořadí tříd | `monitor` |
| `errors`, `n_labelled` | referenční chybovost jako dvojice počtů, nikdy jen podíl | `monitor` |

- Souhrn neobsahuje labely po řádcích, ID ani čísla z `control_*`. Jsou to seřazené sloupce zvlášť, řádky z nich složit nejde, takže pravidlo „řádky do Gitu nejdou“ zůstává. Stejný soubor jde do zipu monitoru. Hash souboru se kontroluje před parsováním stejně jako u modelu; neshoda běh zastaví.
#### Podrobnosti: tolerance mezi platformami

| Co | Kontrola v CI (`ubuntu-24.04`) proti souboru z WSL |
|---|---|
| hash commitnutého modelu a souhrnu; pole souhrnu ze všech řádků, `pred_counts`, `errors`; `mean`, `scale` (`math.fsum`); `pred` stubu | přesně |
| přetrénované `coef`, `intercept` | každé nejvýš 0,0000015 od commitnutého (jeden krok zaokrouhlení); rozdíl bajtů se jen vypíše |
| `p_max` stubu a `p_max_sorted` | nejvýš 0,0000015 |

- Commitnutý model je závazný; přetrénování je kontrola, nikdy ho nepřepíše. Živý monitor neskóruje, čte hotové bajty z `drill/`, takže shoda „živě = offline“ na `exp` jiného procesoru nezávisí.
#### Testy
- Trénink: gradient v uloženém řešení malý; součty sloupců 0; opačné pořadí řádků dá stejné zaokrouhlené koeficienty. Musí selhat: strop jedné iterace, `s` = 0. Hash: jeden změněný bajt modelu nebo souhrnu skončí chybou a žádný výstup nevznikne; prohozené třídy se správně přepočteným hashem zachytí kontrola tvaru. Žádný pickle soubor ani import v `brief-19/`. Rozdělení: řádek z `fit` podstrčený do výpočtu `errors` test shodí.
- Schéma: každý řádek stubu projde. Musí selhat: pole `split` navíc, `p_max` 1,2, `request_id` s 15 znaky, `source` = `sim`. Unikátní `request_id` ve stubu a v přestavěné podmnožině; v `heavy.sh` ve všech 2,18 milionu (očekávané kolize asi 1e-7, přepočet). Labely: ručně sestavený proud s 5 dávkami použije jen labely dávek 0 a 1. Musí selhat: label o dávku dřív, chybějící label, dvojitý label, `labels/57.ndjson` u proudu o 60 dávkách.
- **Leak test vstupu monitoru:** (a) povolený seznam polí, vše ostatní chyba; (b) klíče odpovídají jen `batches/NN.ndjson`, `labels/NN.ndjson`, `index.json`; (c) v bajtech pod `drill/` není žádný ze šesti úplných názvů typů, `control_a`, `control_b`, `onset`, `channel` ani ID proudu; (d) posloupnost `occurred_at` a `labelled_at` je u kontrolního a driftového proudu totožná, stejně počet souborů a řádků;
  (e) syntaktický rozbor `b19_monitor` i obsah zipu: žádný import `b19_stream` ani `b19_score`, žádný odkaz na `labels.ndjson`, `dgp.yaml` a injekční manifest (výjimka je jen modul demo z kroku 10, který do zipu nejde); (f) změna `fault_class`, `difficulty`, `confuser_class`, `ambiguous` a `bayes_p` ve zdroji nezmění jediný bajt vstupu monitoru. Každá část má podstrčený případ, který musí selhat. Hodnota `unseen` v `label_observed` není únik, test hledá celé `unseen_class`.
#### Hotovo, když
- všechny testy projdou ve WSL i na `ubuntu-24.04`; dva běhy tréninku ve WSL dají stejný `artefact_sha256`;
- chybovost na části `monitor` je v pásmu a je uvedená jako počet z počtu; model i souhrn mají hash; `control_a`, `control_b` ani `drift` nikdo k volbě modelu nepoužil.
#### Commity (jen cesty pod `brief-19/`)
1. `constants.py`, `canonical.py`, `scorer.py`, `reference.py` a testy.
2. `train_standin.py`, `build_reference.py`, `delayed_labels.py` a testy.
3. Model a souhrn, vygenerované ve WSL z commitu 2. Před tímto commitem brána `public-repo-security`: jsou to data pro monitor a skončí v nasazeném zipu.
4. Skórovaný stub v `brief-19/fixtures/stub/` a doplněný `ci/offline.sh`. Před ním také brána (fixtures).
#### Návrhy ke schválení: `b19-standin`, `standin-model-v1.json`, `reference-summary-v1.json`, obě hodnoty `schema`, vzorec `request_id`, pravidlo „mod 5“, `λ` = 0,0001, pásmo 0,17 až 0,23.
## Rozpory a chyby
1. **Nuly v kontrolních datech.** PLAN krok 5 dělá chí-kvadrát na podíl nul. Reference jich má prakticky 0 z 200 000 buněk, takže jediná náhodná nula (hodnota zaokrouhlená na 0,000000) dá statistiku asi 100, tedy jistý poplach. U příznaku s rozdělením blízkým N(0, 1) k tomu dojde asi v 0,8 z 1 000 dávek, asi 1,4krát na 1 800 (přepočet). To je čtvrtina cíle 3 z 1 000. Návrh pro krok 5: přesný binomický test nebo nejméně 3 nuly v dávce.
2. **Neshoda hashe modelu.** `CLAUDE.md` říká „otherwise the rules answer“, PLAN krok 3 říká, že scorer pravidla nemá. Návrh: scorer skončí chybou a nic nezapíše, což je přísnější; zapsat do ADR 0001 a dát vlastníkovi na vědomí.
3. **Jmenovatel u accuracy.** PLAN krok 4 a 16 uvádí x z 1 800 dávek, ale accuracy vyhodnotí jen 57 × 30 = 1 710. Při 10 poplaších je mez 9,9 z 1 000 místo 9,4 (přepočet), rozpočet pořád splní. Návrh: nechat 1 800 podle zadání a vedle vypsat 1 710 a jeho mez.
4. **Demo a leak test.** Krok 10 chce, aby `b19_monitor.demo` vypsalo řádek injekčního manifestu; leak test zakazuje, aby ho kód monitoru četl. Návrh: demo je jmenovaná výjimka testu a do zipu nejde.
5. **Trénink v `b19_monitor`.** Společné zadání řadí scorer do `b19_monitor`. Trénink čte labely, proto je v `b19_score`; v `b19_monitor` zůstává jen skórování.
6. **Chybovost 0,20 není ničím zajištěná.** PLAN krok 6 a 9 s ní počítá, `dgp.yaml` ji ale nikde nepředepisuje. Proto kontrola 3.4 před zmrazením sady; krok 2 tak má závislost na kroku 3, kterou tabulka pořadí v PLAN nemá.
7. **Chybějící hodnoty.** PLAN mluví o „nulách nebo chybějících“, schéma ale u `x_*` povoluje jen číslo. V MUST části jde tedy jen o nuly.
## Potřebuji od jiných fází
- **Krok 1:** `ts` = pevný začátek + číslo dávky ve dnech + pořadí × 432 s, začátek o půlnoci UTC, stejný pro všechny proudy; `group_id` v každém řádku; zapisovač bez `-0.000000`; pořadí řádků v dávce nesouvisí se zásahem; `label_observed` je u neviděné třídy `unseen` a u `concept_swap` už po prohození.
- **Krok 2:** zmrazit až po kontrole 3.4; samostatné soubory řádků a labelů pro `reference` a každý proud.
- **Krok 5:** funkce monitoru drží ve stavu `request_id` a `pred` tří dávek, dělá kontroly `labelled_at` a `artefact_sha256`; KS bere `x_sorted` a `p_max_sorted`, CUSUM accuracy `errors`/`n_labelled`. **Krok 7:** PSI si meze odvodí z `x_sorted`; statický limit bere `batch_mean_min` a `batch_mean_max`. **Krok 8 a 9:** `thresholds-v1.json` nese `reference_summary_sha256`; plán nese hash prahů.
- **Krok 11 a 12:** zip obsahuje souhrn a prahy, ne model, trénink ani demo; job zapisuje 60 dávek a 57 souborů labelů, soupis jako poslední.

# Fáze 02: generátor `b19_stream`, stub a zmrazená sada `stream-v1`
Doplňuje `brief-19/PLAN.md`, kroky 1 a 2. Vše, co není v interfaces ani v PLAN, je **návrh**. Stav k 24. 12. 2026. Přepočítal jsem (stdlib, `f02/calc.py`, `calc2.py`, `size.py`): kontrolní seed, chybovost podle šumu, posuny typů, vzdálenost KS, délku řádků, jedinečnost ID. Převzal jsem: prototypy, priory a záměny z necommitnutého `brief-16/labsim/triage.py`. Nespouštěl jsem nic s `numpy`; doby běhu s `numpy` jsou odhad.
### Krok 1: Generátor `b19_stream` a stub
- **Vstupy:** interfaces §4 (v1.2); krok 0 (`ci/offline.sh`, zámek závislostí s `numpy` 2.5.5, `scipy` 1.18.1, `PyYAML` 6.0.5, `jsonschema`, `pytest`, stejné verze jako Brief 16); trénink scoreru z kroku 3 pro bod 1.7.
- **Soubory** (`brief-19/`): `b19_stream/core.py`: jediné místo pro seed, ID, zápis řádku, manifest a validátor. První den vlastní kód, později jen přesměrování na `labsim.core` (1.9). `b19_stream/dgp.py`: konstanty a stavba `dgp.yaml`. `layout.py`: indexy proudů a dávek, injekční manifest. `generate.py`: řádky jedné dávky a jednoho proudu. `cli.py`: příkazy `build` (umí i jediný split nebo jediný proud, bez manifestu a se stejnými bajty jako celá stavba), `check`, `stamp`, `noise-table`, `stub`. `fixtures/stub/`: malá sada `stream-stub-v1`, celá v Gitu. `tests/test_stream_*.py`.
- **Postup**
  - 1.1 `core.py`: seed rule, ID, zapisovač. Projde kontrolní hodnota seedu a normály. 1.2 `layout.py`: indexy a injekční manifest, zatím bez řádků. 1.3 `dgp.py`: konstanty a odvozené `feature_sd`. 1.4 Základní řádky bez injekce; 1.5 labely a `bayes_p`; 1.6 šest injekcí.
  - 1.7 Volba šumu na odkládací sadě (níže), dřív než vznikne `stream-v1`. 1.8 Stub a jeho test. 1.9 Přechod na `labsim.core`, až bude commitnuté a předané.
- **Podrobnosti: indexy.** Kořenový seed 20270101 (veřejný), rodina `stream`. Proud `s` od 0 do 179: `control_a` 0–29, `control_b` 30–59, `drift` 60 + 20·t + k, kde t je pořadí typu ze zadání (0–5) a k 0–19. Globální dávka `B`: `reference` 0–99, dávka b proudu s = 100 + 60·s + b; celkem 10 900. Řádek n = 200·B + i. `task_id` a `group_id` z n podle interfaces, `variant_no` vždy 1 (každá úloha je vlastní skupina, jinak by řádky v dávce nebyly nezávislé). `stream_id` = prvních 16 hex z `sha256("<taskset_id>/stream/<s>")`.
- **Podrobnosti: proudy čísel.** Cesta `seed_for(20270101, "stream", taskset_id, účel, index)`, jeden generátor PCG64 na cestu, volá se jednou a vrací celé pole. Smí se použít jen `random` a `standard_normal`; celé číslo z 0..m−1 je min(floor(u·m), m−1).

| Účel | Index | Tvar | Použití po sloupcích |
|---|---|---|---|
| `truth` | B | u (200, 6) | třída; confuser; tři hodnoty pro difficulty; ambiguous |
| `signal` | B | z (200, 10) | šum `x_01` až `x_10` |
| `fingerprint` | B | z (200, 6) | `f_01` až `f_06` |
| `context` | B | u (200, 2) | `service`; minuty v textu |
| `label` | B | u (200, 2) | zda šum; která z pěti ostatních tříd |
| `inject_rows` | B | u (200, 2) | pořadí řádků k zásahu; confuser sedmého prototypu |
| `onset` | s | u (1) | počátek = 11 + floor(30·u) |
| `channel` | t | u (20) | příznaky pro 20 proudů typu |

  - Základní proudy se nikdy nemění podle typu. Injekce je úprava téhož základu, takže řádky před počátkem jsou stejné s injekcí i bez ní.
  - `channel`: stabilní seřazení 20 čísel dá permutaci p; proud k dostane příznak `x_` číslo (p[k] mod 10) + 1. Každý příznak je tedy v typu právě dvakrát. Platí pro `covariate_shift`, `gradual_ramp`, `broken_feature`.
- **Podrobnosti: model dat.** Třídy, priory, 8 služeb, 6 prototypů a pravděpodobnosti záměny jsou opsané z `triage` Briefu 16 (ne importované). Výběr třídy a confusera: kumulativní součty zaokrouhlené na 6 míst, poslední 1, hledání zprava, takže confuser s nulovou pravděpodobností nikdy nevyjde.
  - `difficulty` = medián tří rovnoměrných čísel. To je přesně Beta(2,2) a nepotřebuje `log` ani `pow`. Zaokrouhlí se na 6 míst před použitím. `ambiguous` = u < 0,05. Váha confusera w = 0,5 u ambiguous, jinak 0,5·difficulty.
  - x = (1−w)·prototyp třídy + w·prototyp confusera + S·z, **S = 0,80** (jeden šum místo dvojice skupina a varianta). f = z. Vše zaokrouhlit na 6 míst; zápis nikdy nedá zápornou nulu.
  - `label_observed`: s pravděpodobností 0,05 jedna z pěti ostatních tříd rovnoměrně, jinak `fault_class`. `service` = rovnoměrně z osmi. `summary` = stejná šablona jako `triage` (nejvýš dva signály s |x| ≥ 1, minuty 3 až 60), z hodnot x **po** injekci; slova nesmějí jmenovat třídu.
  - `ts`: jedna dávka je jeden den. Začátek 2027-01-04T00:00:00Z + b dní + i·432 s; `reference` je 100 dní předtím (od 2026-09-26). Všechny proudy mají stejné časy, takže čas nic neprozradí. Pořadí řádků v souboru je podle n a dávka b je řádek 200·b až 200·b + 199.
  - `feature_sd`: směrodatná odchylka každého příznaku přes celou směs, uzavřeným vzorcem z prvních dvou momentů. E[w] = 0,2625, E[w²] = 0,08375. Uloží se do `dgp.yaml` na 6 míst a z této hodnoty se počítá velikost posunu. Při S = 0,80 vychází zhruba 1,238; 1,117; 1,242; 1,136; 1,035; 1,009; 1,180; 1,187; 1,115; 0,852.
  - `bayes_p` = největší aposteriorní pravděpodobnost `label_observed` při znalosti x a injekce platné v dávce (orákulum). Vzorec z `observed_posterior` Briefu 16, mřížka difficulty 200 bodů, rozptyl S². Zaokrouhlí se na **4 místa** a zapíše na 6, viz shoda bajtů.
- **Podrobnosti: šest typů.** d = b − počátek; injekce platí pro d ≥ 0 až do dávky 59, nikdy se nevrací. „SD“ je `feature_sd` zasaženého příznaku. Kde se počet uvádí, je v každé dávce přesný, ne náhodný.

| Typ | Úprava v dávce s d ≥ 0 | Labely | `bayes_p` |
|---|---|---|---|
| `covariate_shift` | všem 200 řádkům x + 0,5·SD, stejně ve všech dávkách | beze změny | z x před posunem |
| `gradual_ramp` | všem řádkům x + 0,05·(d+1)·SD, bez stropu; v dávce počátku 0,05 SD, při d = 14 je to 0,75 SD | beze změny | z x před posunem |
| `broken_feature` | příznak = 0 přesně v 60 z 200 řádků, každá dávka vybírá znovu | beze změny | u zasažených řádků bez tohoto příznaku |
| `class_mix` | tatáž u, jiné priory: největší třída 0,50, ostatní krát 0,5/0,7 | vzniknou z nové třídy | s novými priory |
| `concept_swap` | x, `service`, text beze změny | `error_burst` a `latency_regression` se prohodí ve `fault_class`, `confuser_class` i `label_observed`, až po šumu | beze změny |
| `unseen_class` | přesně 40 z 200 řádků má místo prototypu třídy sedmý; w a z zůstávají, confuser nově rovnoměrně z šesti | `fault_class` i `label_observed` = `unseen`, bez šumu | sedm tříd, `unseen` s podílem 0,20 |

  - Výběr řádků (60 nebo 40): nejnižší hodnoty prvního sloupce `inject_rows`, stabilní řazení. Predikovat `unseen` scorer neumí, všech 40 řádků je tedy chybných.
  - Sedmý prototyp (`x_01` až `x_10`): −2,0; 0,2; 0,0; 1,0; 2,0; 0,2; 0,0; 0,0; −1,5; −3,5 (výpadek provozu: málo CPU, logů a průtoku). V `dgp.yaml` má jméno `unseen`. Posun průměru dávky vychází nejvíc na `x_10` (−6,6 standardní chyby), `x_01` (−5,2) a `x_09` (−4,4), CUSUM ho tedy stihne do H.
  - Dvojice u `concept_swap` je pevná pro všech 20 proudů a stejná jako v drillu Briefu 18. Podíl zasažených úloh je 0,24.
- **Podrobnosti: referenční chybovost 0,20.** Drží ji S. Se šumem `triage-v1` (1,2 a 0,25, dohromady 1,226) vychází 0,32, a čísla PLAN pro accuracy by neplatila. Lineární diskriminant jako náhrada scoreru (trénink 20 000, test 40 000 řádků, u `unseen_class` a `class_mix` 20 000) dává v pořadí v klidu, `concept_swap`, `unseen_class`, `class_mix`:
  - S = 0,75: 0,186; 0,343; 0,349; 0,173. **S = 0,80: 0,198; 0,356; 0,364; 0,180.** S = 0,85: 0,214; 0,366; 0,387; 0,186.
  - 1.7: příkaz `noise-table` vygeneruje odkládací sadu `stream-noise-choice` (2 × 20 000 řádků bez injekce), natrénuje skutečný scorer kroku 3 a vypíše chyby jako počet pro S = 0,70 až 0,90 po 0,05. S = 0,80 platí, když je chyb 3 800 až 4 200 z 20 000; jinak se vezme hodnota mřížky nejblíž 0,20. Rozhodne se jednou, před zmrazením, bez pohledu na `control_b` a `drift`; tabulka jde do `DECISIONS.md`.
- **Podrobnosti: stub.** `stream-stub-v1`, týž kód, splity `reference` (2 000 řádků, B 0–9) a `demo`: dva proudy po 12 dávkách, `covariate_shift` na `x_03` a `concept_swap`, oba s pevným počátkem 5. Dávky před počátkem slouží jako kontrola. Celkem 6 800 řádků, asi 4,5 MB, rozložení souborů jako ve `stream-v1` včetně `data/`. Demo proti němu použije prahy a referenční souhrn ze `stream-v1`, protože model dat je stejný. Na stubu se nic nekalibruje ani nevykazuje.
- **Podrobnosti: přechod na `labsim.core`.** Kód už leží v checkoutu, ale není commitnutý. Dokud ho Brief 16 necommitne a neoznámí hash, platí vlastní `core.py`. Pak: `offline.sh` přidá `../brief-16` do cesty, `core.py` jen přesměruje jména `seed_for`, `rng_for`, `task_id`, `group_id`, `dumps_line`, `write_manifest`, `validate_taskset`; hash připnutého commitu se zapíše do `DECISIONS.md`. Podmínka: podmnožina i stub dají stejné hashe. Když ne, zůstane vlastní kód a rozdíl dostane Brief 16; sada se kvůli tomu nepřestavuje.
- **Testy** (vše na stubu nebo na odkládací sadě `stream-selftest`, ne na `drift`)
  - Seed: kontrolní hodnota, normála 0,623733 (tolerance 1e−6). Musí selhat: jiný účel nebo index. Rychlý zapisovač celé dávky dá stejné bajty jako řádkový `dumps_line`, i pro zápornou nulu. Musí selhat: CRLF, neseřazený klíč, NaN. Pole řádků přesně podle interfaces; ID jedinečná; `splits` souhlasí s počty řádků.
  - Každý typ: řádky před počátkem mají stejné bajty jako bez injekce; po počátku se změní jen pole z tabulky; přesné počty 60 a 40; rampa při d = 0 a d = 14; `concept_swap` nemění soubor úloh vůbec. Musí selhat: injekce o dávku dřív, prohození jen v jednom poli. Rozložení: 20 proudů na typ, počátky 11 až 40, každý příznak dvakrát.
  - Leak: ID, názvy souborů a text nejmenují třídu, typ, split ani počátek; `ts` je u všech proudů stejné. Musí selhat: název souboru s typem.
- **Hotovo, když** testy projdou ve WSL i na `ubuntu-24.04`, stub se přestaví na commitnuté hashe a S je potvrzené bodem 1.7.
- **Commity:** (a) `b19_stream/` a testy; (b) stub, před ním brána (fixtures). Pravidla ji u (a) nevyžadují, PLAN u kroku 1 ano, běží tedy před oběma.
### Krok 2: Zmrazená sada `stream-v1`
- **Vstupy:** commitnutý krok 1 s potvrzeným S, tedy i trénink scoreru z kroku 3.
- **Soubory:** `fixtures/labsim/v1/stream-v1/`: `manifest.json`, `dgp.yaml`, `injections.ndjson`, `SHA256SUMS`. Mimo Git v `brief-19/build/stream-v1/data/` (kořenový `.gitignore` ignoruje `build/` i `stream-v1/data/`): `reference.tasks.ndjson`, `reference.labels.ndjson` a pro každý proud `<stream_id>.tasks.ndjson` a `<stream_id>.labels.ndjson`. To je 362 souborů; s `dgp.yaml` a injekčním manifestem 364 položek v `SHA256SUMS`. `ci/heavy.sh`: úplná přestavba. `results/detail/rebuild-v1.ndjson` (**návrh** jména): co změřila.
- **Postup**
  - 2.1 Commit generátoru, čistý strom v `b19_stream/`; jeho hash je `generator_commit`. `build` odmítne běžet, když se `b19_stream/` od tohoto commitu liší.
  - 2.2 `build` ve WSL do prázdné složky mimo sadu. `generator_commit` a `frozen_at` (UTC, končí `Z`) jsou parametry, hodiny se v kódu nečtou. Proudy smějí běžet paralelně, každý soubor závisí jen na své cestě.
  - 2.3 Druhá stavba do jiné složky, s jiným počtem procesů; `SHA256SUMS` musí být stejný. 2.4 Zkopírovat čtyři soubory do sady, validátor se smí obejít bez `data/*`. Brána, commit. 2.5 Podmnožina v `offline.sh`, úplná přestavba v `heavy.sh`. 2.6 Po první CI zapsat výsledek `heavy.sh` s hashem commitu, i neúspěch.
- **Podrobnosti: manifest.** `family` `stream`, `seed` 20270101, `labsim_version` z použitého jádra (vlastní kód: `b19-local-1`), `n_tasks` 2 180 000, `splits`: `reference` 20 000, `control_a` 360 000, `control_b` 360 000, `drift` 1 440 000. `rows` u `dgp.yaml` 0. `taskset_sha256` je hash `SHA256SUMS`, takže na `generator_commit` ani `frozen_at` nezávisí.
- **Podrobnosti: `injections.ndjson`**, 120 řádků jen pro `drift`, seřazené podle s. Všechny řádky mají všechna pole, nehodící se je null:

| Pole | Obsah |
|---|---|
| `stream_id`, `stream_index` | ID a s |
| `type`, `onset_batch` | jeden ze šesti; 11 až 40, číslováno od 0 |
| `size`, `size_unit` | 0,5 `sd`; 0,05 `sd_per_batch`; 0,3 `share_zero`; 0,5 `share_largest_class`; 0,24 `share_swapped`; 0,2 `share_unseen` |
| `channel` | zasažený příznak `x_NN`, jinak null |
| `expected_channels` | seznam jmen, která se počítají jako správně pojmenovaná: `[channel]`; u `broken_feature` viz Rozpory 2; jinak prázdný a proud se do pojmenování nepočítá |
| `classes` | dvojice u `concept_swap`, `["cpu_saturation"]` u `class_mix`, jinak prázdný seznam |

- **Podrobnosti: `dgp.yaml`.** Vše z modelu dat: priory, prototypy včetně sedmého, záměny, S, `feature_sd`, šum labelů, čas, šablona textu, šest typů s velikostmi, rozložení indexů, definice `bayes_p`. První řádek je komentář, že ho nesmí číst žádný testovaný systém. Bajty souboru závisí na verzi `PyYAML`, proto je připnutá.
- **Podrobnosti: generator_commit a rebase.** Dokud se commituje přímo do `main`, hash platí. Po zavedení pull requestů sloučení rebasem hash změní. Pak nejdřív sloučit generátor a sadu stavět z hashe na `main`; při pozdní změně `stamp` přepíše jen `manifest.json`. `taskset_sha256` zůstane, plán ani prahy se tím nemění. Test: `generator_commit` je předek `HEAD` (vyžaduje plnou historii v checkoutu, jinak se hlásí jako přeskočený).
- **Podrobnosti: přestavba.** Podmnožina: `reference`, proudy 0, 30, 60, 80, 100, 120, 140, 160, tedy 116 000 řádků a 18 souborů, navíc celé `dgp.yaml` a `injections.ndjson`: 20 hashů. Úplná: 364 hashů a rovnost `SHA256SUMS`. Přestavba `control_b` a `drift` před tagem není skórování: výstup jde do dočasné složky, porovná se jen hash a složka se smaže; žádný detektor ani scorer nad ní neběží.
- **Podrobnosti: velikost a čas.** Změřená šablona: 485 B na řádek úlohy, 178 B na label, celkem asi 1,45 GB. Odhad na jedno jádro: úplná stavba 5 až 10 minut, podmnožina do 40 s, z toho nejvíc `bayes_p` a zápis textu. Změří se v bodě 2.2; když podmnožina přesáhne 90 s, sníží se mřížka `bayes_p` na 50 bodů, ale jen před zmrazením. `heavy` potřebuje asi 2 GB disku, timeout návrh 30 minut.
- **Podrobnosti: shoda bajtů WSL a `ubuntu-24.04`**

| Riziko | Opatření |
|---|---|
| BLAS (`@`, `dot`, `einsum`): vlákna a FMA mění poslední bity | v `b19_stream` zakázané, test projde zdroj; jen operace po prvcích a výslovné pořadí sčítání |
| `exp` v `numpy` se liší podle AVX-512 a AVX2, `exp` a `log1p` v glibc podle verze a FMA | `exp` je jen v `bayes_p`, zaokrouhleném na 4 místa: čekaných převrácení v celé sadě řádově 0,001 i méně. `beta` se nepoužívá |
| `standard_normal` volá `exp` a `log1p` jen vzácně na okraji ziggurat | zbytkové riziko zanedbatelné, ale nenulové; hlídá ho `heavy.sh` |
| Jiná verze `numpy` smí změnit proud `Generator` | připnuté 2.5.5 s hashem; změna verze znamená novou sadu |
| Konce řádků, locale, pořadí souborů | zápis binárně s LF, řazení podle cesty v bajtech, nikdy podle výpisu adresáře |

  - Druhá stavba v bodě 2.3 se zopakuje s vypnutou nejvyšší sadou instrukcí `numpy` (proměnná `NPY_DISABLE_CPU_FEATURES`; platná jména pro 2.5.5 zjistit z chybové hlášky nebo konfigurace, neověřeno).
  - Při neshodě v CI: `check` vypíše soubor, první odlišný řádek a pole, verzi glibc, `numpy` a rysy procesoru. Sada se nepřegeneruje „na zelenou“; najde se příčina a oprava znamená nový commit generátoru a novou sadu. Po tagu `plan-b19-v1` je to nová verze plánu a řádek v `plan/deviations.md`.
- **Testy:** podmnožina sedí; validátor projde s chybějícími `data/*` a selže s chybějícím `injections.ndjson`; `git ls-files` nenajde nic pod `stream-v1/data/`; `synthetic` je `true`. Musí selhat: změněný jeden znak v řádku, jiný seed, prohozené dva proudy, ručně upravený počátek v injekčním manifestu.
- **Hotovo, když** dvě stavby ve WSL i podmnožina na `ubuntu-24.04` dají stejné hashe a jeden běh `heavy.sh` má 364 z 364. Do prvního pushe CI neběží, shoda s `ubuntu-24.04` je do té doby „neověřeno“.
- **Commity:** (c) čtyři soubory sady, (d) `offline.sh` a `heavy.sh`, (e) `rebuild-v1.ndjson` po prvním běhu. Brána před (c) a (e), kvůli PLAN i před (d).
## Rozpory a chyby
1. **Chybovost 0,20** (BRIEF kroky 5 a 6, PLAN kroky 5 až 9) se šumem `triage-v1` nevychází, je asi 0,32. Návrh: vlastní S = 0,80. Důsledek: scorer a souhrn ze `stream-v1` nejdou použít na živý `inference-log/` Briefu 17 (SHOULD), ten potřebuje vlastní referenci.
2. **`broken_feature` a pojmenování** (PLAN kroky 1, 5, 13): `channel` je `x_NN`, ale nejsilněji nejspíš ohlásí kanál podílu nul, takže by pojmenování vycházelo skoro 0 z 20. Návrh: u tohoto typu uznat příznak i kanál nul v `expected_channels`; náhodná úroveň je pak 2 z 12, ne 1 z 12, a uvede se. Rozhodnout před tagem.
3. **Chí-kvadrát na podíl nul** (PLAN krok 5): v `reference` se čeká asi 0,05 nuly z 200 000 hodnot, tedy téměř jistě žádná. Očekávaný počet 0 test rozbije a jediná náhodná nula by dala poplach. Fáze detektorů musí určit přesný test nebo nejmenší očekávaný počet.
4. **Pořadí kroků** (PLAN, tabulka pořadí: krok 3 po 1 a 2): volba S potřebuje trénink scoreru před zmrazením. Návrh pořadí: 1, trénink z 3, 1.7, 2, zbytek 3.
5. **PLAN zastaral proti interfaces 1.2:** otázky 7 a 10 jsou uzavřené a „job mimo povinnou kontrolu“ je `ci/heavy.sh`. Opravit v PLAN.
6. **`generator_commit` a rebase** (lab-settings, „rebase only“): sloučení změní hash. Řeší 2.1 a `stamp`.
7. **Rozložení sady:** obecný popis v interfaces §4 chce `tasks.ndjson` a `labels.ndjson`, řádek `stream-v1` je nemá. Dělení na soubory v `data/` je návrh a čeká na potvrzení Briefu 16 (PLAN, Předávky, bod 5).
8. **`class_mix` chybovost snižuje** (0,198 na 0,180). Horní CUSUM accuracy ho neuvidí; buňka je „měřeno“, takže to není selhání, ale README to má říct.
## Potřebuji od jiných fází
- **Krok 0:** `offline.sh`, který volá `python -m b19_stream.cli check`, a zámek závislostí s verzemi Briefu 16. `heavy.sh` píše tato fáze.
- **Krok 3:** trénink jako funkce nad řádky úloh a `label_observed`, volatelná na odkládací sadě; stejný výsledek pro stejný vstup.
- **Krok 5:** jména 12 kanálů. Předpokládám `x_01` až `x_10`, `service`, `zero_share`. Dále řešení Rozporu 3 a to, že label `unseen` je platná hodnota a vždy chyba.
- **Kroky 8 až 13:** dávka = 200 po sobě jdoucích řádků souboru; split a typ se berou z `b19_stream.layout` nebo `injections.ndjson`, nikdy z názvu souboru.
- **Krok 12:** do `drill/` jen řádky `inference-log-v1` a zpožděné labely, ne `split`, `stream_id` ani soubory z `data/`: `stream_id` jde z veřejného seedu dopočítat na typ.
- **Brief 16:** commit a hash `labsim.core`; `allow_missing` ve validátoru; potvrzení rozložení `data/`. Jeho kontrola polí řádků platí jen pro rodinu `triage`, pole `stream` tedy kontroluje vlastní test.

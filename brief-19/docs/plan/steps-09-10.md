# Fáze 6: kroky 9 a 10, Brána 2
Doplňuje PLAN. „Pořadí“ *r* = dávka poplachu − dávka počátku + 1. Názvy, které nejsou v PLAN, interfaces 1.2 ani ZADANI, jsou **návrh**.
### Krok 9: Analytický plán
**Vstupy:** kroky 1 až 8, tedy manifest `stream-v1`, `standin-model-v1.json`, `reference-summary-v1.json`, `thresholds-v1.json` a počet zkoušených konfigurací. Bez nich jde napsat text plánu, ne ho uzavřít.

| Soubor | Obsah |
|---|---|
| `brief-19/plan/analysis-plan-v1.yaml` | plán; komentář v hlavičce jen odkazuje na příkaz, který hash vypíše |
| `brief-19/plan/deviations.md`, `brief-19/plan/README.md` | odchylky mimo hash; stav plánu a kroky před tagem (stav nesmí být v hashovaném plánu) |
| `brief-19/b19_score/planfile.py` | načtení, kanonický tvar, příkazy `sha256` a `check`, pojistka „bez tagu se neskóruje“ |
| `brief-19/plan/plan-tag-v1.json` | až po tagu: `schema`, `tag`, `tag_object`, `commit`, `plan_sha256`, `tagged_at` |

**Postup**
- 9.1 Z `reference` spočítat chybovost `e0` proti `label_observed` a očekávanou chybovost po změně: u `concept_swap` prohozením dvou tříd v labelech `reference`, u `unseen_class` jako 0,8·`e0` + 0,2. Split `drift` se k tomu nečte.
- 9.2 Napsat plán podle tabulky polí, neznámé hodnoty jako `TO_FILL` (stejně jako Brief 16).
- 9.3 Příkaz `sha256` vypíše hash; `check` vypíše prázdná pole a neshody se soubory a při nálezu skončí kódem 1.
- 9.4 Pojistka a její testy. Musí být hotové před tagem, skórování samo až po něm. 9.5 Prázdná `deviations.md`, `plan/README.md` a kontrola tagu v `ci/offline.sh`.
- 9.6 Doplnit hashe, `check` bez nálezu, commit, sloučení do `main`, zelené CI. Pak Brána 2.

**Pole plánu.** Čísla desetinně (`0.00025`, ne `2.5e-4`), počty celočíselně, hashe v uvozovkách.

| Pole | Hodnota nebo zdroj |
|---|---|
| `schema`, `plan_id`, `brief`, `question`, `scope` | `analysis-plan/v1`, `plan-b19-v1`, 19 (tvar jako Brief 16); jak často a jak rychle monitor pozná šest typů driftu při daném rozpočtu; simulované proudy, nezávislé dávky, injektované velikosti |
| `unit`, `trials_per_unit`, `source`, `call_cap`, `deviations` | `stream`, 1, `measured`, 0, `plan/deviations.md` |
| `taskset` | `taskset_id` `stream-v1`, `path`, `taskset_sha256`, `dgp_sha256`, `batch_rows` 200, `batches` 60, `n_control_b` 30, `n_drift_per_type` 20 |
| `scorer`, `reference_sha256`, `thresholds_sha256` | `model_id` `b19-standin` a `artefact_sha256`; hashe JSON z kroku 8, hash prahů je i `config_hash` řádků |
| `detector_code` (`files`, `sha256`) | soubory scoreru, detektorů a společné funkce; SHA-256 řádků „hash, dvě mezery, cesta“ seřazených podle cesty; bez handleru a `demo.py` |
| `monitors`, `baselines`, `correct_channels` | tři a dva názvy ze ZADANI, u každého počet kanálů, které umí pojmenovat; správné kanály po typech, viz „Kanál“ |
| `calibration` | `split` `control_a`, `target_per_1000` 3, `configurations_tried` po monitorech z deníku kalibrace |
| `budget` | `max_alarm_batches` 10, `of_batches` 1800, `max_alarm_streams` 8, `of_streams` 30, `rule`: platí obojí, každý monitor zvlášť, baseline se jen vykazují |
| `label_delay_batches`, `horizon` | 3; `default` 5, `gradual_ramp` 15, `onset_rank` 1 |
| `estimands`, `censoring` | pět položek z tabulky níže (čitatel, jmenovatel, strana meze); minutí = H s příznakem, nikdy nevypuštěné |
| `interval` | `method` `cp_bound`, `conf` 0.95, `detection_side` `lower`, `false_alarm_side` `upper`; meze platí pro jednu buňku, bez korekce na jejich počet |
| `expectation`, `cell_failure` | matice z PLAN jako 18 položek `expected`, `measured`, `not_expected`; `min_detected` 18 z `of` 20, jen pro `expected` |
| `design`, `detectable_difference` | `reference_error`, `error_after_concept_swap`, `error_after_unseen_class` z 9.1; `sizes` shodně s `dgp.yaml`, `excluded_below` 0.717 při 18 z 20, menší posuny se netvrdí |
| `stopping_rule`, `live_drills` | pevný rozsah, `control_b` a `drift` se skórují jednou, bez průběžného pohledu; 8 drillů + 1 vypnutý, jen shoda, žádná míra |

| Estimand | Čitatel | Jmenovatel |
|---|---|---|
| detekce (typ × monitor) | proudy s aspoň jedním platným poplachem v okně | 20, vždy |
| falešné poplachy, dávky | dávky `control_b` s poplachem; víc kanálů v dávce je jeden poplach | 1 800 zpracovaných dávek |
| falešné poplachy, proudy | proudy `control_b` s aspoň jedním poplachem | 30 |
| zpoždění | medián a rozpětí *r* prvního platného poplachu, minutí = H | 20 hodnot |
| pojmenovaný kanál | proudy, kde kanál prvního platného poplachu patří do `correct_channels` | detekované proudy *n*, ne 20 |

**Podrobnosti**
- **Okno:** zpracované dávky *o* až *o* + H − 1, kde *o* je počátek. Nejpozdější *o* = 40 s H = 15 končí dávkou 54. Vstupní monitory a baseline: platný je poplach s *r* 1 až H.
- **Accuracy:** při zpracování dávky *t* se použijí labely dávky *t* − 3. Poplach s *r* 1 až 3 stojí jen na datech před počátkem, je proto falešný (**návrh**, rozpor 1). Platný je *r* 4 až H: při H = 5 dvě označené dávky, při H = 15 dvanáct. Uvádí se *r* i *r* − 3. V dávkách 0 až 2 hlásit nemůže a labely dávek 57 až 59 nepoužije; jmenovatel zůstává 1 800 s poznámkou, že označených je 1 710.
- **Poplach před počátkem** je falešný (`violation` = true), proud se nevyřazuje. Detekci neruší ani nenahrazuje: rozhoduje existence platného poplachu v okně, ne první poplach v proudu, takže `is_correct` i `violation` smějí být true zároveň. CUSUM se po něm nuluje, na počátku se stav neupravuje. Tyto poplachy se vykážou zvlášť, nesčítají se s `control_b`. Poplachy po okně jen do vedlejšího souboru.
- **Náhodná detekce:** při 3 z 1 000 na dávku padne poplach do okna 5 dávek v 0,015 proudů a do 15 dávek v 0,044; při 10 z 1 000 v 0,049 a 0,140. Tiskne se pod tabulkou.
- **Cenzura:** minutí se řadí za detekci s *r* = H. Medián z 20 je průměr 10. a 11. hodnoty; je-li jedna z nich minutí, tiskne se „≥ H“, stejně jako horní konec rozpětí. Vedle je počet minutí.
- **Kanál** se hodnotí jen u `data-drift` a baseline. `covariate_shift` a `gradual_ramp`: příznak z `channel` v manifestu. `broken_feature`: příznak nebo kanál podílu nul, vedle i přísný počet jen pro příznak. Ostatní tři typy se nehodnotí („–“). Náhodná úroveň: 1 z 12, u `broken_feature` 2 z 12, u baseline podle jejich počtu kanálů.
- **Buňky:** `expected` (sedm) pod 18 z 20 je selhání, zůstane v tabulce a vypíše se v README mezi failures. `measured` nemá práh. `not_expected` není zkouška: *k* z 20 vedle náhodné úrovně, od 4 z 20 s větou „víc, než odpovídá rozpočtu“ (při 10 z 1 000 náhodou v 0,015 případů). Baseline očekávání nemají.
- **`plan_sha256`:** tvar převzít z `brief-16/plan/planfile.py`: načtený YAML znovu zapsaný bezpečným zapisovačem PyYAML, seřazené klíče, blokový styl, bez zalamování, Unicode bez escapů, UTF-8, LF; z toho SHA-256. Komentáře hash nemění, hodnoty ano. Duplicitní klíč je chyba (PyYAML ho tiše přepíše). PyYAML připnout jako Brief 16 (6.0.5).
- **Kde se hash drží:** v plánu ne. Před tagem ho jen vypisuje nástroj, potom je ve zprávě anotovaného tagu, v `plan-tag-v1.json`, v každém řádku výsledků a ve výsledku monitoru. Kopie se vždy porovnávají s přepočtem.
- **Pojistka:** skórování je každé spuštění scoreru, monitoru nebo baseline na `control_b` nebo `drift`; stavba a hashování bajtů není. Před otevřením splitu se ověří: tag je anotovaný a jeho commit je předek HEAD, plán v tagu má stejný hash jako na disku, `check` je bez nálezu, soubor výsledků neexistuje. Jinak chyba. Opakovat jde jen v režimu ověření, který porovná a nezapisuje.
- **`deviations.md`:** šest sloupců jako Brief 16: Date (UTC), Plan, What changed, Why, Known results at that time (`none`, `control_b`, `drift`, `live`), plan_sha256 after the change. Řádky se jen přidávají; bez změny plánu zůstává dosavadní hash. Nová verze je `analysis-plan-v2.yaml` s tagem `plan-b19-v2`, výsledky v1 zůstanou. Byl-li už `control_b` nebo `drift` skórovaný, jsou výsledky v2 „post hoc“ a splnění rozpočtu neukazují.

| Kontrola v CI: stav repozitáře | Výsledek |
|---|---|
| bez tagu i bez výsledků `b19-*` | projde, vypíše „před tagem“ |
| výsledky nebo `plan-tag-v1.json`, ale tag chybí (i kvůli mělkému checkoutu) | selže, nikdy se nepřeskočí |
| tag existuje | plán v tagu = plán v HEAD = hash ve zprávě tagu; model, souhrn, prahy a kód detektorů sedí s plánem; objekt tagu i commit sedí s `plan-tag-v1.json`, tag se tedy nepřesunul |
| tag a výsledky | strom tagu výsledky neobsahuje; commit, který je přidal, je potomek tagu; každý řádek má správný `plan_sha256` a `occurred_at` po čase tagu |

Mez důkazu: časy píše autor a proudy jdou postavit z veřejného seedu. CI ukáže pořadí v Gitu, nevyloučí dřívější skórování na lokálním stroji. README to řekne.

**Přepočteno** (přesné binomické součty; accuracy na mřížce stavů po 0,02; KS a CUSUM z kroku 6 jen převzaté):
- Meze sedí: 20, 19, 18 z 20 dává 0,861, 0,784, 0,717; 10 z 1 800 dává 9,41 z 1 000; podíl 0,4528; 8 z 30 dává 0,4299. Obě pravidla rozpočtu projdou při 3 a 5 z 1 000 v 0,949 a 0,601, samotné zadání v 0,978 a 0,706. Všechny tři monitory při 3 z 1 000 asi v 0,86 (jako nezávislé).
- Accuracy s limitem 6 sedí: falešně 0,021 proudů; na 0,30 do 3 dávek 0,976 a do 2 dávek 0,867; na 0,25 do 5 dávek 0,465; na 0,36 do 2 dávek 0,9998. Platí jen při aktualizaci **jednou za dávku** součtem logaritmů věrohodnosti (0,20 proti 0,30), oříznutém na 0. Po řádcích (simulace) vyjde 0,11 falešně a 0,62 na 0,25.
- Při detekci 0,87 vyjde aspoň 18 z 20 jen v 0,51 případů. Kalibrovaný limit bude asi 3,5 (hrubý odhad); detekce do 2 dávek je pak asi 0,96 pro 0,30 a 0,995 pro 0,32. Aby prošlo všech sedm buněk s pravděpodobností 0,95, potřebuje každá detekci asi 0,98.

**Testy**
- Hash nemění pořadí klíčů ani komentář, mění ho každá hodnota; shoda s tvarem Briefu 16 na uloženém příkladu, bez importu. `check` musí selhat na `TO_FILL`, duplicitním klíči, cizím hashi, chybějící buňce matice a velikosti jiné než v `dgp.yaml`.
- Pojistka a kontrola v CI proti dočasnému repozitáři musí selhat: bez tagu, lehký tag, přesunutý tag, výsledky už ve stromu tagu, řádek starší než tag.
- Okno na ručně psaných záznamech poplachů: *r* = 0, 1, H, H + 1; accuracy *r* = 3 a 4; poplach před počátkem i v okně; vše minuto; medián na hraně cenzury. Meze proti `stats-golden-v1`.

**Hotovo, když** `check` nic nehlásí, hash z WSL a z CI je stejný, CI je zelené ve stavu „před tagem“ a není žádný řádek výsledků `b19-*`. **Commity:** (1) `planfile.py`, kontrola a testy; (2) plán, `deviations.md` a `plan/README.md`, předem brána (příkazy v README); (3) po tagu samotný `plan-tag-v1.json`. Brána i před každým pushem.
### Brána 2: tag `plan-b19-v1` (jen vlastník)
1. Commit je sloučený a pushnutý na `main`, CI je na něm zelené. Tag před sloučením by po rebase ukazoval mimo `main`.
2. `check` je bez nálezu; vlastník přečetl rozpočet, H, matici, `correct_channels` a pravidlo pro accuracy *r* 1 až 3.
3. `taskset_sha256` sedí se zmrazenou sadou a úplná přestavba (`ci/heavy.sh`) skončila shodou. Prahy vznikly jen z `control_a`, počet konfigurací odpovídá deníku.
4. `error_after_concept_swap` je aspoň 0,34 (detekce 0,997 i s limitem 6); jinak vlastník rozhodne ještě před tagem.
5. Session potvrdí, že `control_b` ani `drift` nikdo neskóroval a žádný drill neběžel. E-mail v lokálním nastavení Gitu je adresa GitHub noreply, protože anotovaný tag ho zveřejní. Session ho nevypisuje.
6. Tag je anotovaný, zpráva nese `plan_sha256=` a 64 znaků. Vlastník ho pushne, session pak zapíše `plan-tag-v1.json`.

**Po tagu se nesmí měnit:** plán v1, tři JSON (prahy, souhrn, model), soubory v `detector_code`, `stream-v1` (generátor jen se stejnými bajty) a tag sám (nemaže se ani nepřesouvá). **Smí se:** `b19_score` podle definic plánu, handler, stack, workflow, texty a testy. Chyba v zakázané části znamená verzi v2 a řádek odchylky.
### Krok 10: Skeleton demo
**Vstupy:** stub z kroku 1, scorer, společná funkce monitoru, tři JSON z kroku 8. Tag nepotřebuje. **Soubory:** `brief-19/b19_monitor/demo.py`, `brief-19/tests/golden/demo-output.txt`, test.
- 10.1 Ověřit `taskset_id` a hashe souborů stubu. Cesta je pevná, přepínač na jinou sadu není.
- 10.2 Po dávkách: scorer, labely dávky *b* až při *b* + 3, společná funkce, sběr poplachů.
- 10.3 Teprve po poslední dávce otevřít injekční manifest stubu a vypsat obojí vedle sebe. 10.4 Uložit golden výstup prvního běhu s konečnými prahy. Prahy se podle dema neladí, ani když nic nenajde.

**Výstup** (stdout, anglicky, bez času a cest): hlavička (`synthetic`, sada, ID proudu, počet dávek, začátek hashe prahů); na monitor první platný poplach, kanál a počet poplachů před počátkem, nebo `no alarm`; řádek manifestu (typ, počátek, velikost, kanál); *r* a zda kanál sedí; nakonec `One stub stream. Not a rate.` Kód 0 i bez poplachu, 1 při neshodě hashe nebo chybějícím souboru.
**Doba běhu:** odhad do 10 s, limit testu 60 s; změřenou hodnotu zapíše session do README. Spouští se ve WSL z `brief-19/`, interpret se doplní, až bude prostředí WSL určené.
**Testy:** výstup se rovná golden souboru, dva běhy dají totéž. **Důkaz, že nečte `drift`:** (a) běží v dočasné kopii jen s `b19_monitor/`, stubem a `plan/`; (b) auditní háček Pythonu zapíše otevřené soubory a test je porovná s povoleným seznamem; (c) `b19_stream` ani `b19_score` nejsou načtené; (d) ID úloh stubu a přestavěné podmnožiny `stream-v1` se neprotínají.
**Musí selhat:** stub s `taskset_id` `stream-v1`, řádek se `split` `drift`, otevření cizího souboru, otevření injekčního manifestu před poslední dávkou, změněný bajt stubu. **Hotovo, když** se poplach a kanál vypíšou vedle řádku manifestu a testy běží v `ci/offline.sh` bez tagu. **Commit:** jeden, předem brána (golden výstup je fixture).
## Rozpory a chyby
1. **PLAN krok 9, accuracy:** *r* se počítá od 1, ale poplach s *r* 1 až 3 stojí na datech před počátkem a doslova by se počítal jako detekce. Návrh: falešný.
2. **PLAN, leak test proti kroku 10:** kód monitoru nesmí číst injekční manifest, demo v tomtéž balíčku musí. Návrh: výjimka jen pro `demo.py`, který není v zipu a nikdo ho neimportuje.
3. **PLAN kroky 1 a 13, `broken_feature`:** pravdou je příznak, ale nejsilnější bude pravděpodobně kanál podílu nul a správné pojmenování by vyšlo jako chyba. Návrh: uznat oba, přísný počet vedle.
4. **PLAN krok 9, `concept_swap`:** nárůst závisí na prohozené dvojici; při 0,30 a limitu 6 buňka projde jen v 0,51 případů. Návrh: dvojici zvolit před zmrazením `dgp.yaml` tak, aby chybovost byla aspoň 0,34.
5. **PLAN kroky 6 a 9, znění:** „vyhodnocení na konci dávky“ doplnit o „aktualizuje se jednou za dávku“; „pod 0,72“ je přesně 0,717.
6. **PLAN, sloupec G a Otevřené otázky:** kroky 9 a 10 potřebují bránu (README s příkazy, fixture); otázky 7, 10 a část 8 už uzavřely interfaces 1.2.
## Potřebuji od jiných fází
- **Kroky 1 a 2:** řádky stubu v Gitu, vlastní `taskset_id` (předpoklad `stream-stub-v1`) a název splitu jiný než ve `stream-v1`; proud `covariate_shift` s aspoň 3 dávkami před počátkem a 5 od něj; první posun `gradual_ramp` už v dávce počátku; `ci/heavy.sh`.
- **Kroky 3, 5 a 7:** scorer, detektory a společná funkce v souborech oddělených od handleru; řádek poplachu má monitor, dávku a kanál; počet kanálů `static-limit` a `psi`. **Krok 8:** tři JSON s hashem, deník kalibrace s počtem konfigurací po monitorech.
- **Kroky 11 a 13:** plán ani `demo.py` nejsou v zipu, jen `plan_sha256`; vedlejší soubor má *r*, cenzuru, kanál a poplachy před počátkem a po okně; `occurred_at` je skutečný čas skórování.
- **Brief 16, `ci.yml`:** checkout s celou historií a tagy, jinak kontrola tagu po Bráně 2 selže.

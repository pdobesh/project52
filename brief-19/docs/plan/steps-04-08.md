# Fáze 04: kroky 4 a 8 (rozpočet falešných poplachů, kalibrace jen na `control_a`)
Navazuje na `brief-19/PLAN.md`, kroky 4, 5, 8 a 9. Nové názvy a volby jsou **návrh**, pokud není uvedeno jinak.

### Krok 4: Rozpočet jako první
- **Vstupy:** nic z proudů. Krok závisí jen na `brief-16/contracts/stats-golden-v1.json` (54 případů, čtyři funkce). Musí být hotový a commitnutý před první kalibrací.
- **Soubory:** `brief-19/b19_score/bounds.py`: `binom_cdf`, `cp_interval`, `cp_bound`, `mcnemar_exact_p`. Bez importu `evalstats`; argumenty stejné jako v golden souboru (`cp_bound` má `side`).
- `brief-19/b19_score/budget.py`: konstanty rozpočtu, počítání poplachů, verdikt obou pravidel, pravděpodobnost splnění. Testy: `brief-19/tests/test_bounds.py`, `brief-19/tests/test_budget.py`.
- **Postup:** 4.1 Napsat `bounds.py` a projít všech 54 golden případů s jejich `tol`. 4.2 Zapsat konstanty podle Podrobností; jinde v kódu se neopakují, plán kroku 9 je přebírá.
- 4.3 Napsat počítání z řádků poplachů podle definic níže a verdikt. 4.4 Napsat přesný výpočet pravděpodobnosti splnění obou pravidel a reprodukovat tabulku splnění.
- **Definice.** **Poplach detektoru:** statistika je ostře větší než limit. U testů je statistika −ln(p), u CUSUM větší z obou stran, u accuracy hodnota CUSUM na konci označené dávky. Rovnost poplach není. Hodnota p pod 1e-300 se počítá jako 1e-300.
- **Dávka s poplachem** (monitor, proud, dávka *b*): aspoň jeden detektor monitoru hlásí při zpracování *b*. Víc kanálů nebo obě rodiny v jedné dávce je pořád jeden poplach. Počítá se každá taková dávka, i když jdou po sobě.
- **Reset:** po dávce s poplachem se před další dávkou nulují všechny CUSUM téhož monitoru, i když poplach vyvolal test. Stav jiných monitorů se nemění. Každý proud začíná nulovým stavem.
- **Dávka dat:** nejnovější dávka, z níž statistika čerpá: *b* u `data-drift` a `prediction-drift`, *b* − 3 u `accuracy`. Pole `data_batch` v řádku poplachu.
- **Falešný poplach:** na `control_a` a `control_b` každý poplach. Na `drift` poplach s `data_batch` menší než počátek. U accuracy je tedy falešný i poplach při zpracování počátku a dvou dalších dávek, protože tam ještě nejsou labely po driftu.
- **Jmenovatel** je vždy 1 800 zpracovaných dávek a 30 proudů. Accuracy má v proudu jen 57 dávek s labely (3 až 59), tedy 1 710; číslo se tiskne v poznámce, pravidlo se nemění.
- **Konstanty** v `budget.py`: `budget_rate` 10 z 1 000; `target_rate` 3 z 1 000; `target_count` 5 z 1 800 (dolní celá část 5,4); `max_alarms` 10 z 1 800; `max_streams` 8 z 30.
- **Meze, přepočteno** (jednostranné 95% Clopper-Pearson): 10 z 1 800 → 0,009405, 11 → 0,010095, proto je hranice 10. 8 z 30 → 0,42993, 9 z 30 → 0,46507 proti 0,45284 = 1 − 0,99^60, proto je hranice 8.
- **Verdikt:** `rule_alarms` = x ≤ 10, `rule_streams` = k ≤ 8, `budget_met` = obě. Verdikt je zvlášť pro každý monitor, souhrnný se nehlásí. Vždy k ≤ x. Baseline dostanou stejná čísla, ale nekalibrují se.
- **Výpočet splnění:** při nezávislých dávkách s mírou *p* se po proudech skládá rozdělení dvojice (x, k): přírůstek poplachů proudu je Binom(60, p), k roste o 1 při nenulovém přírůstku. Součet pravděpodobností pro x ≤ 10 a k ≤ 8.
- **Splnění při známé skutečné míře (přepočteno)**

| Míra z 1 000 | Pravidlo 1 | Pravidlo 2 | Obě |
|---|---|---|---|
| 2 | 0,999 | 0,995 | 0,995 |
| 3 | 0,978 | 0,952 | 0,949 |
| 4 | 0,887 | 0,826 | 0,813 |
| 5 | 0,706 | 0,627 | 0,601 |
| 10 | 0,030 | 0,029 | 0,019 |

- **Testy:** golden případy; čtyři meze a tabulka splnění na 3 místa; umělý proud, kde dva kanály v téže dávce dají 1 poplach; 9 proudů po 1 poplachu: pravidlo 1 projde, pravidlo 2 selže; 11 poplachů v 1 proudu: naopak. **Musí selhat:** interval nad řádky bez ID proudu a verdikt při jiném počtu než 30 proudů po 60 dávkách.
- **Hotovo, když** testy projdou a konstanty jsou v Gitu dřív než první záznam kalibrace.
- **Commity:** jeden (`bounds.py`, `budget.py`, testy). Bránu nevyžaduje, před pushem běží vždy.

### Krok 8: Kalibrace jen na `control_a`
- **Vstupy:** kroky 3 až 7 hotové a commitnuté; `reference-summary-v1.json`, `standin-model-v1.json`; řádky a zpožděné labely `control_a`, postavené generátorem a ověřené proti hashům v `manifest.json`.
- **Soubory:** `brief-19/b19_score/calibrate.py`: spouští monitor na `control_a` a píše tři soubory níže.
- `brief-19/plan/thresholds-v1.json`: limity, tvar níže. `brief-19/plan/calibration-v1.json`: počty, nejistota, commit kódu; `brief-19/plan/calibration-log.ndjson`: řádky každého spuštění nad `control_a`, jen se připisuje. Testy: `brief-19/tests/test_calibrate.py`.
- **Postup:** 8.1 Vyzkoušet celý postup jen na stubu a na šumu z vlastního seedu. Do počtu konfigurací se nepočítá. 8.2 Commitnout kód. Nástroj odmítne běžet, když je v `brief-19/` necommitnutá změna (kromě tří výstupů z `plan/`) nebo nesedí hash sady, modelu či souhrnu.
- 8.3 Postavit `reference` a `control_a` do dočasného adresáře. `control_b` ani `drift` na disku nevznikne.
- 8.4 Ve WSL jednou spustit kalibraci všech tří monitorů v pořadí `data-drift`, `prediction-drift`, `accuracy`. Pořadí výsledek neovlivňuje. 8.5 Spustit podruhé v režimu kontroly: bajty prahů musí být stejné; nic se nepřepisuje, do logu se zapíše řádek `check`. 8.6 Commitnout prahy, zprávu a log. Hash prahů převezme krok 9.
- **Jeden parametr na monitor.** Limity se neladí jednotlivě; na 5 poplaších by to nešlo. Každý monitor má mřížku od přísné k volné a všechny jeho limity se posouvají společně.

| Monitor | Mřížka | Limity v bodě mřížky |
|---|---|---|
| `data-drift` | u_j = 0,003 · 2^(j/8), j = −32 až 32 (65 bodů) | každý z 12 testů −ln(u/24); všech 10 CUSUM společné h(u/2) |
| `prediction-drift` | stejná | oba testy −ln(u/2) |
| `accuracy` | h_j = 12,00 až 1,00 po 0,05 (221 bodů) | přímo h |

- **Dělení cíle:** u/2 na testy a u/2 na CUSUM je nominální, podle teorie. Při u = 0,003 vyjde 0,000125 na test jako v PLAN. Skutečné podíly rodin na `control_a` se jen vykážou, nevyrovnávají se.
- **Funkce h(r):** limit, při kterém 20 jednostranných CUSUM (10 příznaků, 2 strany, k = 0,5) dá na šumu N(0, 1) v proudu 60 dávek s nulovým začátkem a resetem průměrně r poplachů na dávku. Markovův řetěz se 160 stavy na stranu, h půlením intervalu 3 až 12 na 1e-6, potom zaokrouhlení na 4 místa. Kontrolní hodnota h(0,0015) = 7,46 ± 0,02.
- **Zaokrouhlení:** limity testů na 6 míst, h na 4, accuracy na 2. Kalibruje se už se zaokrouhlenými hodnotami, takže offline i Lambda porovnávají totéž číslo.
- **Výběr bodu.** A(j) je počet dávek s poplachem na `control_a`; spočítá se pro všechny body mřížky.
1. Když existují body s A = 5, tvoří souvislý úsek. Vybere se prostřední; při sudém počtu ten přísnější z obou prostředních.
2. Když A hodnotu 5 přeskočí (třeba 4 → 6), vybere se nejvolnější bod s A < 5 a `selection` = `jump`. Nikdy se nevybírá A > 5.
3. Když je A > 5 už v nejpřísnějším bodě, nebo A < 5 ještě i v nejvolnějším, nástroj skončí chybou a prahy nezapíše. Mřížka se nerozšiřuje; hledá se chyba v generátoru, scoreru nebo detektoru a nový běh je nová konfigurace.
4. Když úsek s A = 5 sahá na okraj mřížky, vybere se podle bodu 1 a zapíše `edge` = true.
- **Proč úsek:** A(j) při uvolňování neklesá. Mezi dvěma poplachy přísnějšího nastavení startuje přísnější CUSUM z nuly a volnější z nuly nebo výš, takže volnější hlásí nejpozději zároveň. Platí i pro testy, reset celého monitoru a počet proudů k. Nástroj monotonii kontroluje a při porušení skončí chybou.
- **Proč střed:** skutečná míra pak vychází kolem 5,5 z 1 800, tedy 3,06 z 1 000, a žádná statistika neleží těsně u limitu. U accuracy je skok běžný: chyby jsou celá čísla a jedna chyba posune statistiku o 0,54. V simulaci nastal v 506 z 1 000 kalibrací, u `data-drift` v 39 z 233.
- **Accuracy.** Po každé označené dávce s E chybami z 200: S = max(0; S + E·ln(p1/p0) + (200 − E)·ln((1 − p1)/(1 − p0))), p0 = chybovost na `reference` ze souhrnu, p1 = p0 + 0,10. Přičítá se součet dávky najednou; přičítání po labelech s nulováním uvnitř dávky dá jiná čísla (0,11 proudů místo 0,02 při limitu 6). Při p0 = 0,20 (přepočteno):

| Limit | Poplachů z 1 000 | Proudů s poplachem | 0,20 → 0,30 do 2 označených dávek |
|---|---|---|---|
| 3,0 | 4,40 | 0,230 | 0,97 |
| 3,5 | 2,78 | 0,153 | 0,96 |
| 4,0 | 2,62 | 0,144 | 0,95 |
| 6,0 | 0,36 | 0,021 | 0,87 |

- Limit 6 tedy není kalibrace na 3 z 1 000, ale asi osmkrát přísnější bod. Slouží jen testům kroku 6; do prahů jde kalibrovaný limit (asi 3 až 4,6).
- **Tvar `thresholds-v1.json`:** kanonický JSON (seřazené klíče, LF); `thresholds_sha256` je hash bajtů souboru a uvnitř není. Horní úroveň: `schema` = `b19-thresholds/v1`; `taskset_sha256`, `reference_summary_sha256`, `model_sha256` (64 hex); `calibration_split` = `control_a`; `target_count` = 5; `n_batches` = 1800; `n_streams` = 30; `label_delay_batches` = 3; `monitors`.
- **`monitors`:** `data-drift` má `grid_index`, `test_limit` (−ln p), `cusum_limit`, `cusum_k` = 0,5; `prediction-drift` má `grid_index`, `test_limit`; `accuracy` má `grid_index`, `cusum_limit`, `p0`, `p1`. Čas ani commit v něm nejsou, aby se opakovaný běh shodoval na bajt. Baseline tu nejsou: jejich limity určuje souhrn a pravidlo kroku 7.
- **`calibration-v1.json`:** `thresholds_sha256`, `git_commit`, `configs_tried`, `grid_points`, a pro monitor `alarms`, `streams_with_alarm`, `alarms_by_family`, `selection`, `edge`, celá křivka A(j) a tři údaje nejistoty níže.
- **Nejistota kalibrace** se jen hlásí, výběr nemění. (a) Přesný oboustranný 95% `cp_interval` počtu na `control_a`; pro 5 z 1 800 je to 0,90 až 6,47 z 1 000. Poznámka: platí při nezávislých dávkách a limit byl zvolen z týchž dat, není to kontrola rozpočtu.
- (b) Bootstrap po proudech: 2 000 výběrů 30 proudů s vracením, seed pravidlem s účelem `calibration-bootstrap`, znovu výběr bodu; tiskne se 5., 50. a 95. percentil limitu a počet výběrů bez platného bodu. Stačí matice počtů proud × bod mřížky. (c) Očekávané splnění z tabulky níže, zapsané před otevřením `control_b`.
- **Očekávané splnění včetně kalibrační nejistoty** (míra · 1 800 má rozdělení Gamma s tvarem počet + 0,5)

| Cíl na `control_a` | Střední míra z 1 000 | Pravidlo 1 | Obě | Tři monitory, nezávisle |
|---|---|---|---|---|
| 5 (platí) | 3,06 | 0,920 | **0,883** | **0,69** |
| 4 | 2,50 | 0,958 | 0,935 | 0,82 |
| 3 | 1,94 | 0,982 | 0,969 | 0,91 |

- Simulace celého postupu souhlasí: `data-drift` 207 z 233 (nezávislé kanály, chyba reference 0,1 standardní chyby dávky), `accuracy` 910 z 1 000. **Aspoň jeden monitor tedy rozpočet nesplní asi ve 3 případech z 10, i když je všechno správně.**
- **Počet zkoušených konfigurací:** konfigurace je jedinečná dvojice (monitor, `config_sha256`), kde hash kryje kód `b19_monitor` a `calibrate.py`, mřížku, cíl, model, souhrn a sadu. Očekávaná hodnota je 3, jedna na monitor. Body mřížky se uvádějí zvlášť (65, 65, 221). Řádek logu: `started_at`, `git_commit`, `monitor`, `config_sha256`, `mode` (`calibrate`, `check`), `status`, `reason`. Zapíše se před prvním čtením `control_a` a druhý na konci, takže zůstane i spadlý běh.
- **Překročení na `control_b`** (krok 13):
1. Prahy, plán ani cíl se nemění a `control_b` se nepouští znovu. Skóruje se `control_b` i `drift` jedním během, výsledek jednoho nezastaví druhý. Řádky `b19-control` nesou `violation` = true u proudů s poplachem. Tabulka ukáže x, k, obě meze, které pravidlo selhalo, a text „budget not met“.
2. Detekce tohoto monitoru zůstávají v tabulce s poznámkou, že platí mimo rozpočet. Netvrdí se, že monitor rozpočet drží, ani že ho překračuje skutečná míra. Oddíl „failures“ v README uvede i předem spočtenou pravděpodobnost neúspěchu. Živé drilly běží se stejnými prahy.
3. Nová kalibrace by potřebovala nový kontrolní split s jiným seedem, plán v2 a řádek v `deviations.md`. To je rozhodnutí vlastníka mimo tento brief. Chyba kódu nalezená po skórování: oprava, nový běh, řádek v `deviations.md` a obě verze výsledku zůstanou vidět.
- **Ochrana před čtením `control_b` a `drift`:** `calibrate.py` nemá argument splitu ani cesty. Čte přes jednu funkci, která povolí jen `reference` a `control_a`; jiný split je chyba dřív, než se otevře soubor. `calibrate.py` neimportuje skórování ani čtečku injekčního manifestu. Čte jen `labels` ve tvaru zpožděných řádků, ne `labels.ndjson`.
- Skórování odmítne `control_b` a `drift`, když neexistuje tag `plan-b19-v1`, nebo hash prahů nesedí s plánem. `ci/offline.sh` a `ci/heavy.sh` u `control_b` a `drift` jen porovnávají hashe. Monitor, souhrny ani grafy se na nich před tagem nepouštějí a kontroly generátoru používají `reference`, stub nebo `control_a` jen bez poplachů.
- **Testy:** Kontrolní hodnoty h; dvě spuštění dají stejné bajty; přehození pořadí proudů nezmění prahy.
- Výběr na umělých křivkách A: úsek lichý, sudý, skok 4 → 6, oba okraje, obě chyby. Monotonie na 200 náhodných proudech šumu, i s resetem od testu.
- Přepsání souborů `control_b` a `drift` nesmyslem nezmění prahy. Křivka z matice proud × bod se rovná přímému spuštění monitoru. **Musí selhat:** požadavek na `control_b`; špinavý strom; změněný bajt `control_a`; nemonotónní křivka; skórování bez tagu.
- **Hotovo, když** prahy, zpráva a log jsou v Gitu, kontrolní běh dal stejné bajty, `configs_tried` souhlasí s logem a `control_b` ani `drift` nikdo neskóroval.
- **Commity:** (1) `calibrate.py` a testy; (2) po běhu tři soubory z `plan/` beze změny kódu. Bránu podle pravidel nevyžadují; před pushem běží vždy.
- **Přepočteno a převzato.** Přepočteno: meze, tabulky splnění, h, tabulka accuracy, simulace kalibrace. Bez `numpy`, proto KS a chí-kvadrát v simulaci zastupují rovnoměrné p-hodnoty a kanály jsou nezávislé. Prediction drift simulovaný není, platí pro něj obecná tabulka. Nic z toho neběželo na `stream-v1`.

## Rozpory a chyby
1. **PLAN krok 4, „projde s pravděpodobností asi 0,95“** platí jen při skutečné míře přesně 3 z 1 000. S nejistotou kalibrace je to asi 0,88 na monitor a 0,69 pro všechny tři. Oprava: doplnit obě čísla. Volba vlastníka před tagem: nechat cíl 5 (výchozí, podle zadání), nebo mířit na 3 z 1 800 (0,97 a 0,91) za cenu přísnějších limitů a odchylky.
2. **Accuracy, limit 6 (zadání krok 6, PLAN kroky 6 a 9) proti kalibraci na 3 z 1 000 (krok 8).** Limit 6 dává 0,36 z 1 000. Držím krok 8. Číslo 0,87 v kroku 9 pak neplatí, s kalibrovaným limitem je asi 0,96. Alternativa pro vlastníka: nechat 6, rozpočet by prošel téměř jistě a nárůst 0,20 → 0,36 je podle PLAN do 2 označených dávek vidět i tak.
3. **PLAN krok 5, „limit CUSUM asi 7,7“** odpovídá ustálenému stavu. V proudech o 60 dávkách od nuly je to 7,46. Chyba průměru `reference` ale poplachy zvyšuje, takže kalibrace v simulaci končí nejčastěji kolem 8,0 (5. až 95. percentil 7,2 až 9,0). Oprava: uvést 7,7 jen jako orientační.
4. **PLAN krok 4, „po poplachu se CUSUM nuluje“** neříká které. Volím všechny CUSUM téhož monitoru.
5. **PLAN krok 13, „poplach před počátkem je falešný“** nechává otevřený poplach accuracy v prvních třech dávkách od počátku, který drift vidět nemůže. Řeší pole `data_batch`; jinak by se náhodný poplach počítal jako detekce.
6. **Zadání i PLAN: 1 800 dávek u accuracy.** Označených je jen 1 710. Jmenovatel nechávám, README to uvede.

## Potřebuji od jiných fází
- **Kroky 1 a 2:** stavba jediného splitu do zadaného adresáře; soubory po proudech; hashe v `manifest.json`. **Krok 3:** zpožděné labely i pro `control_a`; labely dávek 57 až 59 se v proudu nikdy nezpracují.
- **Krok 5:** monitor bere limity jako parametr, vrací řádek poplachu s `batch`, `data_batch`, `channel`, rodinou, statistikou a limitem; reset podle kroku 4; −ln(p) oříznuté na 1e-300; accuracy přičítá součet dávky; souhrn nese `p0`. Statistiky testů a průměry dávek jdou spočítat jednou a pro 65 bodů mřížky opakovat jen porovnání a CUSUM; výsledek musí být shodný s plným během monitoru. **Krok 7:** baseline nepotřebují nic z `thresholds-v1.json`.
- **Krok 9:** plán převezme konstanty, `thresholds_sha256`, `configs_tried`, body mřížky, očekávané splnění 0,88 a 0,69 a postup při překročení.
- **Krok 13:** `config_hash` = `thresholds_sha256`; skórování obou splitů jedním během; kontrola tagu; falešný poplach podle `data_batch`.

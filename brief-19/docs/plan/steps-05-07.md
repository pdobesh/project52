# Fáze 5: kroky 5, 6 a 7 (tři monitory, očekávaná čísla, baseline)
Nové názvy jsou **návrh**, pokud nejsou v interfaces 1.2. „Přepočteno“ = můj výpočet standardní knihovnou, bez `numpy` a `scipy`. Časy v CI jsou odhady.
### Krok 5: Tři monitory v `b19_monitor/`
- **Vstupy:** řádky `inference-log-v1` z kroku 3, řádky `reference` s `pred`, `p_max` a `label_observed`, koeficienty modelu. Závisí na krocích 1 až 3. Prahy před krokem 8 jsou výchozí (tabulka níže) a slouží jen testům a demu.
- **Soubory**

| Cesta v `brief-19/` | Obsah |
|---|---|
| `b19_monitor/detectors.py` | čisté funkce: KS, chí-kvadrát, dva CUSUM; žádné soubory, hodiny ani náhoda |
| `b19_monitor/monitor.py` | společná funkce `process_batch` pro offline i Lambdu |
| `b19_monitor/baselines.py` | krok 7, jen offline |
| `b19_score/build_reference.py` | z `reference` postaví `plan/reference-summary-v1.json`; v `b19_score`, protože monitor nesmí číst sadu |
| `contracts/monitor-state-v1.schema.json`, `contracts/monitor-alarm-v1.schema.json` | schémata stavu a řádku poplachu |
| `tests/test_detectors.py`, `test_monitor.py`, `test_expected_numbers.py`, `test_baselines.py` | testy kroků 5, 5, 6 a 7 |
- **Postup** 5.1 Schémata stavu a řádku poplachu; ukázka každého projde, ukázka s polem navíc selže. 5.2 `detectors.py` a shoda se `scipy`. 5.3 `build_reference.py`; dvě stavby dají stejný hash ve WSL i v CI. 5.4 `process_batch` ve dvou oddělených částech: (a) statistiky dávky, které na prazích nezávisejí, (b) součty CUSUM, limity, poplach, nulování. Kalibrace (krok 8) spočítá (a) jednou a opakuje jen (b). 5.5 Testy stavu, obnovy a hraničních případů.
- **Kanály** (pořadí v tabulce je i pořadí pro shody)

| Monitor | Kanály | Detektory (`detector`) | Výchozí limit |
|---|---|---|---|
| `data-drift` | 1 až 10: `x_01` až `x_10` | `ks`, `cusum` | hladina 0,000125; *h* = 7,7; *k* = 0,5 |
| | 11: `service` | `chi2` | 0,000125 |
| | 12: `zero_or_missing` | `chi2` | 0,000125 |
| `prediction-drift` | 1: `pred_mix`; 2: `p_max` | `chi2`; `ks` | 0,0015 každý |
| `accuracy` | 1: `error_rate` | `bernoulli-cusum` | *h* = 6 |
- Příznaky `f_01` až `f_06` monitor nesleduje. Prahy mají pole `alpha_test`, `cusum_h`, `cusum_k`, `alpha_pred_mix`, `alpha_p_max`, `acc_h`, `acc_rise` (0,10), `psi_limit` (0,2).
- **Vzorce** (*n* = počet platných hodnot v dávce, *N* = v `reference`). **KS:** *D* = největší |*F_n*(x) − *F_N*(x)| přes všechny hodnoty obou výběrů, obě funkce zprava spojité, takže shodné hodnoty (nuly) nevadí. Počítá se celočíselně jako max |*i·N* − *j·n*| / (*n·N*), výsledek proto nezávisí na procesoru. *p* = `kstwo.sf(D, round(nN/(n+N)))`; pro 200 a 20 000 je druhý argument 198. Poplach: *p* < hladina. Kritické *D* (přepočteno): 0,1495 pro 0,00025 a 0,1552 pro 0,000125.
- **Chí-kvadrát na mix** (`service`, `pred_mix`): homogenita 2 × *K* (dávka, `reference`) bez korekce, *χ²* = Σ(*O* − *E*)²/*E*, *E* = součet řádku × součet sloupce / celkem, *K* − 1 stupňů volnosti, *p* = `chi2.sf`.
- **Sloučení malých buněk:** jen podle `reference` a *n*, nikdy podle obsahu dávky. Kategorie s očekáváním *n* × podíl v `reference` < 5 jdou do buňky `__other__`, kam patří i neznámé a chybějící kategorie. Je-li `__other__` neprázdná v dávce nebo v `reference` a její očekávání je < 5, přibere nejmenší zbylou kategorii (shoda: abecedně první), dokud nedosáhne 5. Zůstane-li jedna buňka, *p* = 1.
- **`zero_or_missing`:** *O* = počet hodnot `x_01` až `x_10`, které jsou 0 nebo chybí, z *M* = 10 × počet řádků. Jednovýběrový test proti *p₀* = max(podíl v `reference`, 5/*M*): *χ²* = (*O* − *Mp₀*)²/(*Mp₀*) + (*O* − *Mp₀*)²/(*M*(1 − *p₀*)), 1 stupeň volnosti. Spodní mez *p₀* je nutná, viz Rozpory 1. Pro *M* = 2 000 poplach na 0,000125 začíná u 14 hodnot; *O* = 0 dá *p* = 0,025, tedy nikdy poplach.
- **Oboustranný CUSUM:** *z* = (průměr dávky − *μ*)·√*n*/*σ*; *μ*, *σ* (dělitel *N* − 1) z `reference`. *S⁺* ← max(0, *S⁺* + *z* − *k*), *S⁻* ← max(0, *S⁻* − *z* − *k*), start 0. Statistika max(*S⁺*, *S⁻*), poplach při > *h*. Součty přes `math.fsum`, aby nezávisely na instrukční sadě.
- **Bernoulliho CUSUM:** *p₀* = chyby/řádky v `reference`, *p₁* = *p₀* + 0,10. Přírůstek za chybu *a* = ln(*p₁*/*p₀*), za správnou odpověď *b* = ln((1 − *p₁*)/(1 − *p₀*)); pro 0,20 je *a* = 0,405465 a *b* = −0,133531. Za označenou dávku s *e* chybami z *m* jednou: *S* ← max(0, *S* + *e·a* + (*m* − *e*)·*b*), poplach při *S* > *h*. Uvnitř dávky se nenuluje ani neporovnává. Chyba = `pred` ≠ `label_observed`; label `unseen` je tedy vždy chyba.
- **Nejsilnější kanál:** síla = ln *p* / ln(hladina) u testů, statistika/*h* u CUSUM; *p* se zdola omezí na 1e-300. Síla kanálu je největší síla jeho detektorů, u shody KS před CUSUM. Kanály se srovnají podle síly zaokrouhlené na 9 desetinných míst, shoda podle pořadí v tabulce. O poplachu rozhoduje vždy přímé porovnání s limitem, ne síla. U `zero_or_missing` se navíc zapíše `detail_feature`: příznak s nejvíc nulami a chybějícími hodnotami, při shodě nižší číslo.
- **Rozhraní `process_batch`** Vstup: číslo dávky, řádky dávky, řádky labelů (jen labely dávky *b* − 3, jinak prázdné), stav nebo nic, prahy, referenční souhrn. Výstup: nový stav a 0 až 3 řádky poplachů, nejvýš jeden na monitor. Vstupní stav se nemění na místě. Pořadí: kontrola vstupu → statistiky → součty → porovnání → řádky → nulování → stav. Funkce nezná ID proudu, `drill_run_id` ani čas. Doplní je volající, aby offline a živý výstup byly shodné.
- **Stav** (`schema` = `b19-monitor-state/v1`)

| Pole | Obsah |
|---|---|
| `next_batch` | další očekávaná dávka, na začátku 0 |
| `thresholds_sha256`, `reference_sha256` | neshoda se vstupem = chyba, stav se nepoužije |
| `cusum` | `x_01` až `x_10` → dvojice *S⁺*, *S⁻* |
| `accuracy_sum`, `labelled_batches` | *S* a počet vyhodnocených označených dávek |
| `pending` | nejvýš 3 poslední dávky: číslo a mapa `request_id` → `pred`; labely se tak spojí bez nového čtení dávky (asi 25 kB) |
| `counters` | `partial`, `skipped`, `missing_values`, `unknown_category`, `labels_unmatched`, `labels_missing` |
- Čísla se ukládají v plné přesnosti (nejkratší zápis, který se přečte beze změny), klíče seřazené, nekonečno a NaN zakázané. Na 6 míst se nezaokrouhluje.
- **Opakování téže dávky** (*b* < `next_batch`): beze změny stavu a bez řádků. **Mezera** (*b* > `next_batch`): chyba. Volající musí uložit stav a poplachy jedním zápisem, jinak by se po pádu poplach ztratil.
- **Nulování:** po poplachu monitoru `data-drift` z kteréhokoli detektoru se vynuluje všech 20 součtů; po poplachu `accuracy` jen *S*. Monitory se navzájem neovlivňují. `prediction-drift` součty nemá.
- **Řádek poplachu** (`schema` = `b19-alarm/v1`)

| Pole | Obsah |
|---|---|
| `batch`, `monitor`, `channel`, `detector` | dávka, při jejímž zpracování poplach vznikl, a nejsilnější kanál |
| `labelled_batch` | u `accuracy` *b* − 3, jinak null |
| `statistic`, `p_value`, `limit`, `strength` | `p_value` null u CUSUM a baseline; `limit` je hladina nebo *h* |
| `direction` | `up`, `down` nebo null (chí-kvadrát); při shodě `up` |
| `channels_over` | všechny kanály nad limitem v pořadí síly |
| `detail_feature`, `n_rows`, `thresholds_sha256` | příznak u `zero_or_missing`, jinak null; počet řádků; hash prahů |
- **Hraniční případy** Chybějící číslo = pole není, je null nebo není konečné. Vypadne z KS, CUSUM i průměru a započte se do `zero_or_missing`. Text místo čísla, dvojí `request_id` nebo dvojí label = chyba. Dávka s 1 až 199 řádky: počítá se se skutečným *n*, `partial` + 1. Méně než 50 platných hodnot kanálu: kanál se vynechá a jeho součty zůstanou. Méně než 50 řádků (i prázdná): vstupní a predikční monitor se přeskočí, `skipped` + 1, `next_batch` se posune, labely se zpracují normálně. Více než 200 řádků se počítá stejně.
- Label s neznámým ID se ignoruje a započte. Label patřící dávce novější než *b* − 3 = chyba (součást leak testu). Label, který ve své dávce nepřišel, se už nepoužije, započte se do `labels_missing`. Při *m* = 0 se *S* nemění. Labely dávek 57 až 59 v proudu nikdy nepřijdou: `accuracy` hodnotí 57 označených dávek, první při zpracování dávky 3.
- **Referenční souhrn:** `schema`, `taskset_sha256`, `artefact_sha256`, *N*; pro každý příznak a `p_max` setříděné hodnoty, průměr a *σ*; počty `service` a `pred`; počet nul a chybějících; chyby a řádky; části `static` a `psi` z kroku 7. Asi 220 000 čísel, 2 až 2,5 MB (odhad). Kratší souhrn by změnil KS proti `scipy`. Jsou to sloupce bez vazby mezi sebou, ne řádky sady.
- **Testy** KS: *D* a *p* proti `scipy.stats.ks_2samp` s metodou `asymp` na 200 dvojicích, i se shodami a s *n* 50 a 137; relativní odchylka *p* nejvýš 1e-9. Že `scipy` používá právě tento vzorec, uvádím z paměti; test to potvrdí. Mix proti `chi2_contingency` bez korekce, `zero_or_missing` proti `chisquare` se dvěma buňkami, tolerance 1e-9. CUSUM proti ručně spočtené desetikrokové tabulce a proti druhé, naivní implementaci na 1 000 náhodných řadách.
- Stav: 60 dávek vcelku = stav po každé dávce převedený do JSON a zpět, bajt po bajtu; přerušení po 7, 20 a 41 dávkách; táž dávka dvakrát. Každý hraniční případ výše. Pořadí řádků v dávce nic nemění.
- **Musí selhat:** KS s funkcí zleva spojitou na dávce s nulami; CUSUM bez nulování; label o dávku dřív; mezera v číslech; stav s cizím hashem prahů; import `b19_stream` nebo `b19_score` z `b19_monitor`.
- **Hotovo, když** testy projdou v CI bez AWS, dvě stavby souhrnu mají stejný hash a demo ze stubu vypíše poplach se správným kanálem.
- **Commity:** (a) schémata a `detectors.py` s testy; (b) `monitor.py` s testy; (c) `build_reference.py` a souhrn. U (c) spustit **bránu**: soubor v `plan/` je odvozený z dat a jde do nasazeného balíčku.
### Krok 6: Očekávaná čísla jako testy
- **Vstupy:** `detectors.py`. Test nečte žádný proud, používá vlastní normální a binomická data. **Soubor:** `tests/test_expected_numbers.py`; přesný výpočet je jen v testech.
- **Postup:** 6.1 přesné výpočty; 6.2 simulace, které volají skutečné funkce monitoru; 6.3 výpis tabulky „zadání, přesně, simulace *k* z *n*“ do logu CI; 6.4 změřit dobu. Přesný výpočet ověřuje číslo, simulace ověřuje náš kód; potřeba je obojí.
- **Přesně:** délka běhu CUSUM = integrální rovnice na Gauss-Legendreově síti s 60 uzly, oboustranně polovina. Accuracy = úplný rozvoj stavů (dávky a chyby od posledního nulového součtu) s binomickými pravděpodobnostmi; stavů je málo, trvá zlomek sekundy.
- **Seedy:** `seed_for(20270101, "stream", "b19-tests", <účel>, <index>)`, účel je ve sloupci. Seed se po neúspěchu nemění.

| Tvrzení ze zadání | Přepočteno | Simulace v testu (účel) | Tolerance simulace | Doba |
|---|---|---|---|---|
| KS, posun 0,5; 0,3; 0,2 SD: 0,99; 0,44; 0,10 | 0,991; 0,451; 0,089 | 60 referencí × 200 dávek na posun (`ks-power`) | ± 0,01; ± 0,03; ± 0,02 | 6 s |
| CUSUM *h* 4: 335 a 168 | 335,4 a 167,7 | 2 000 běhů (`arl-4`) | ± 30 a ± 15 | 2 s |
| CUSUM *h* 4, posun 1 chyba: 8,4 | 8,38 | 20 000 běhů (`delay-4`) | ± 0,2 | 1 s |
| CUSUM *h* 5: 931 a 465 | 930,9 a 465,4 | 2 000 běhů (`arl-5`) | ± 85 a ± 42 | 5 s |
| CUSUM *h* 5, posun 1 chyba: 10,4 | 10,38 | 20 000 běhů (`delay-5`) | ± 0,2 | 1 s |
| Posun 0,25 SD = 3,5 chyby, *h* 5,5: 2,4 | 3,54 chyby; 2,36 | 20 000 běhů (`delay-55`) | ± 0,05 | 1 s |
| Accuracy *h* 6, klid: 0,02 proudů | 0,021 (57 označených dávek; 0,022 při 60) | 10 000 proudů (`acc-0`) | ± 0,006 | 2 s |
| Accuracy 0,20 → 0,30 do 3 dávek: 0,98 | 0,976 | 10 000 (`acc-30`) | ± 0,007 | 1 s |
| Accuracy 0,20 → 0,25 do 5 dávek: 0,46 | 0,465 | 10 000 (`acc-25`) | ± 0,02 | 1 s |
| PLAN, krok 9: 0,30 do 2 dávek 0,87; 0,36 „prakticky vždy“ | 0,867; 1,000 | 10 000 (`acc-2`) | ± 0,014 | 1 s |
- Tolerance jsou asi 4 směrodatné chyby simulace, u KS i s kolísáním reference; střed je přepočtená hodnota. Přesný výpočet se porovnává s tolerancí 0,1 % a navíc musí po zaokrouhlení dát číslo ze zadání. Výjimka je KS, kde je i můj přepočet simulace (12 000 dávek na posun): tam se test drží jen intervalu. KS: síla kolísá podle vylosované reference, proto 60 referencí po 200 dávkách, ne jedna. Při kalibrované hladině 0,000125 vychází 0,984, 0,380 a 0,064. Čísla platí pro normální kanál. Příznaky proudu jsou směs tříd, jejich síla se bude lišit; test kroku 6 se na proudu nedělá.
- **Musí selhat:** Bernoulliho CUSUM vyhodnocený po každém řádku; jednostranná délka běhu vydávaná za oboustrannou; *k* = 0 místo 0,5.
- **Hotovo, když** všech 10 řádků projde ve WSL i v CI a soubor trvá do 60 s; jinak se simulace přesunou do `ci/heavy.sh` a přesné výpočty zůstanou. **Commit:** jeden, bez brány.
### Krok 7: Baseline
- **Vstupy:** tytéž řádky a referenční souhrn. **Soubor:** `b19_monitor/baselines.py`. Do balíčku Lambdy nepatří.
- **Postup:** 7.1 doplnit do `build_reference.py` části `static` a `psi`; 7.2 funkce `process_baselines` se stejným řádkem poplachu, bez stavu a labelů; 7.3 testy.
- **Podrobnosti, `static-limit`:** kanály `x_01` až `x_10` a `p_max`. Prvních 20 000 řádků `reference` v pořadí souboru = 100 bloků po 200; limity jsou nejnižší a nejvyšší průměr bloku. Poplach: průměr dávky < minimum nebo > maximum. Síla = vzdálenost od středu limitů / polovina jejich rozpětí. `limit` v řádku je překročená mez.
- **`psi`:** kanály `x_01` až `x_10`, `service`, `pred_mix`, `p_max`. U čísel 10 binů, hranice jsou decily `reference` (hodnota s pořadím ⌈*jN*/10⌉), biny zprava uzavřené, krajní otevřené; shodné hranice se sloučí. U kategorií jeden bin na kategorii. PSI = Σ(*q* − *r*)·ln(*q*/*r*), *q* podíl v dávce, *r* v `reference`. Nulový počet se nahradí 0,5, ostatní biny se nepřepočítají. Chybějící hodnoty a neznámé kategorie mají vlastní bin, jen když je dávka obsahuje. Poplach: PSI > 0,2 přesně; síla = PSI/0,2.
- Poplach je dávka s aspoň jedním kanálem nad limitem, jeden řádek na baseline. Nic se nekalibruje ani neslučuje do rozpočtu.
- **Co čekat (přepočteno):** statický limit hlásí v kontrolní dávce s pravděpodobností asi 0,20, tedy asi 200 z 1 000 (1 − (1 − 2/101)^11 při nezávislých kanálech), a „detekci“ do 5 dávek dá čirou náhodou asi v 0,67 proudů. PSI > 0,2 na jednom kanálu: bez driftu 0 z 6 000 dávek po 200 řádcích, při posunu 0,5 SD 0,90 dávek, při 30 % nul nejméně 0,35 z 500 dávek, tedy vždy poplach.
- Do README patří u detekcí statického limitu i jeho falešné poplachy ve stejném řádku. Jinak by vysoké *k* z 20 vypadalo jako úspěch.
- **Testy:** PSI proti ručně spočtené tabulce s nulovým binem; PSI totožných podílů = 0; hodnota přesně na hranici decilu patří do nižšího binu; 100 bloků `reference` nedá žádný poplach statického limitu. **Musí selhat:** PSI bez náhrady nuly (nekonečno); hranice počítané z dávky místo z `reference`; limity ze 100 bloků po 100 řádcích.
- **Hotovo, když** obě baseline projdou testy a dávají řádky podle téhož schématu. **Commity:** jeden s kódem; změna souhrnu má nový hash, proto dokončit před krokem 8, **brána** jako u 5(c).
## Rozpory a chyby
1. **BRIEF, krok 5, a PLAN, krok 5: chí-kvadrát na podíl nul** nejde použít doslova. `reference` nemá skoro žádné nuly. Test 2 × 2 by hlásil poplach už při jediné nule (*χ²* ≈ 100) a hodnota se na 0,000000 zaokrouhlí asi v 0,8 z 1 000 kontrolních dávek (při normálních příznacích), což je víc než polovina podílu testů. Oprava: spodní mez *p₀* z kroku 5, zapsat do Záměrných odchylek a ADR 0001.
2. **PLAN, krok 1, `channel` u `broken_feature`** je zasažený příznak, ale nejsilnější bude skoro vždy `zero_or_missing` (60 nul dává *p* ≈ 1e-133). Doslovné skóre by bylo asi 0 z 20. Návrh: správně je `channel` = příznak, nebo `zero_or_missing` s `detail_feature` = příznak. Musí být v plánu před tagem.
3. **PLAN, krok 9, limit accuracy 6** není kalibrovaný na 3 z 1 000: dává asi 0,4 z 1 000 (0,021 na proud). Pro cíl vychází *h* asi 3,5 (přepočteno 2,8 z 1 000), nárůst 0,20 → 0,30 je pak ve 2 dávkách vidět v 0,96 místo 0,87. Oprava: čísla kroku 9 přepočítat po kroku 8.
4. **PLAN, krok 5, limit CUSUM 7,7** odpovídá ustálenému stavu (1,42 z 1 000 na 10 příznaků). Proud začíná od nuly, v prvních 60 dávkách vychází asi 1,16. Kalibrace dá spíš 7,4 až 7,5; není to chyba kalibrace.
5. **PLAN, Pořadí, řádek 4 až 7:** „detektory proti každému případu `stats-golden-v1`“. Soubor má 54 případů jen pro `cp_interval`, `cp_bound`, `mcnemar_exact_p` a `binom_cdf`, žádný detektor. Oprava: golden případy testují pomocnou funkci mezí (kroky 4 a 13), detektory jen `scipy`. Totéž v „Hotovo, když“.
6. **BRIEF, Known pitfalls, PSI:** nad 0,1 v 0,04 dávek po 200 řádcích. S deseti decily mi vychází 0,021 (6 000 dávek), pro 100 řádků 0,405 proti 0,42. Zadání biny neuvádí. Do README jen číslo z vlastního skriptu.
7. **Chybovost v `reference`** je měřená na trénovacích datech modelu, takže *p₀* i `p_max` budou mírně optimistické. Při asi 100 parametrech a 20 000 řádcích čekám malý vliv; ověří ho `control_a`. Kdyby byl větší než 0,01, učit na polovině a měřit na druhé.
8. **Chí-kvadrát v chvostu** je při 200 řádcích jen přibližný: na hladině 0,0015 vychází 184 ze 100 000, na 0,000125 22 ze 100 000. Srovná to kalibrace, v ADR to uvést.
## Potřebuji od jiných fází
- **Kroky 1 a 2:** každý řádek proudu nezávislý, tedy jedna varianta na skupinu (`variant_no` = 1); jinak žádné číslo kroku 6 neplatí. Pořadí řádků `reference` nesouvisí s třídou. `channel` v manifestu je název `x_NN`, u typů bez jednoho kanálu null.
- **Krok 3:** `reference` se skóre a `label_observed`; `pred` je jedna ze 6 tříd; label nese `request_id`.
- **Krok 8:** kalibruje část 5.4 (b), píše pole prahů pod názvy z kroku 5 a volí *h* accuracy na mřížce, míra se mezi limity mění skokem.
- **Krok 10 a 11:** volají `process_batch` beze změny; stav i poplachy ukládají jedním zápisem; shodu živě a offline měří na `batch`, `monitor` a `channel`. `pending` drží `pred`, labely se tedy čtou jen jednou.
- **Krok 13:** pravidlo pro kanál z Rozporu 2; typy s `channel` null se do *k* z *n* nepočítají; pomocná funkce mezí a její golden testy.

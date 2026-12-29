# wroclaw-calib

Cele z KBR 2024, ocena runów MATSim względem celów, kalibracja stałych środków transportu (ASC)
i raport SimWrapper o jednym runie. Polecenia uruchamiamy z katalogu `calibration/`.

## Dane

Pliki KBR i wszystko, co z nich policzone, **nie trafiają do gita**. Mikrodane zawierają adresy
respondentów, a źródło nie podaje licencji. W repozytorium i w PR zapisujemy tylko liczby opublikowane
w raporcie, z podanym źródłem.

| Plik w `data/raw/kbr24/` | Do czego |
|---|---|
| `kbrwr_2024_baza_danych_gospodarstwa_domowe.xlsx` | udziały środków transportu (mikrodane) |
| `zal_3.3_wyniki_pomiarow_ruchu_drogowego.xlsx` | pomiary ruchu |

Kod czyta z mikrodanych tylko kolumny z białej listy (bez adresów) i ukrywa komórki z mniej niż 10
podróżami. Wynik trafia do `data/derived/kbr24/targets_v1/`.

## Polecenia

```bash
uv sync
uv run pytest                               # testy nie potrzebują danych ani Javy
uv run wroclaw-calib targets                # zbuduj cele i tabele porównawcze (aux/)
uv run wroclaw-calib calibrate              # kalibracja ASC od początku do końca; wymaga zbudowanego jara
uv run wroclaw-calib study                  # tabela trialów bieżącej sesji
uv run wroclaw-calib evaluate --workdir runs/ocena --seeds 3001 3002 3003 3004 \
    a=runs/asc-calibration/constants_run_config-s1001.yaml
uv run wroclaw-calib validate <katalog_runu>...   # odległości i czasy podróży względem KBR
uv run wroclaw-calib score <katalog_runu>   # udziały mieszkańców i błąd względem celów
uv run wroclaw-calib baseline --out <plik.md> nazwa=<katalog_runu> ...
uv run wroclaw-calib report <katalog_runu> [--low-run <katalog_runu>]  # raport SimWrapper o jednym runie
uv run wroclaw-calib network-fix --osm <drogi.osm> --out runs/network-fixed/legal/network.xml.gz [--osm-out <drogi_poprawione.osm>] [--capacity-rule]  # pasy i limity; przepustowości eksperymentalnie
uv run wroclaw-calib network                # potem zmierzone prędkości; oba kroki wymagane przed calibrate i evaluate
uv run wroclaw-calib volumes <katalog_runu>... [--out <katalog>]      # model / pomiar dla obszarów i godzin
uv run wroclaw-calib background <katalog_runu> --out <katalog>        # auta tła dopasowane do pomiarów (eksperymentalne)
uv run wroclaw-calib ring2                  # tymczasowa granica Ringu 2, potrzebna przed sumo-export
uv run wroclaw-calib sumo-export <katalog_runu> --out <nowy_katalog>  # przejazdy aut w Ringu 2, 10-13, dla SUMO
```

Ustawienia są w `configs/calibration.yaml`, parametry scoringu podawane do jara w `configs/base_params.yaml`.
Inny plik ustawień: `wroclaw-calib --config <plik.yaml> calibrate`. Ścieżki w poleceniach `score`, `validate`
i `report` są względem bieżącego katalogu, a w YAML i w `evaluate --workdir` względem katalogu repozytorium.

## Sieć i opłata w centrum

`calibrate` i `evaluate` używają domyślnie sieci z **poprawionymi pasami i limitami** oraz **zmierzonymi prędkościami**
(`calibration.network` w YAML), a nie tej z configu XML. Trzeba ją raz zrobić poleceniami `network-fix` i `network`, w tej
kolejności, a po wymianie sieci lub celów powtórzyć. Bez pliku polecenia kończą się błędem, który o tym mówi.
Stałe i tło sprzed 2026-12-29 powstały na sieci bez poprawek (`runs/network-measured-speeds`) i trzeba je wyznaczyć od nowa. Puste `calibration.network` przywraca sieć z configu. Stałe skalibrowane na jednej
sieci nie są ważne na drugiej, więc nie mieszaj ich.

**Opłata za wjazd do centrum jest wyłączona.** Kto jej potrzebuje, podaje w `evaluate --args` komplet
`--config:centreParking.*` i razem z nim stałe skalibrowane przy tej opłacie. Stałe z opłatą i bez niej nie są wymienne.
Wartość opłaty i te stałe pochodzą z danych KBR, więc są tylko lokalnie.

## Poprawki pasów i przepustowości

`network-fix` poprawia kopię sieci. Uruchamiaj go **przed** `network`, bo zmierzone prędkości wynikają z limitów:

1. pasy, których w OSM brakuje albo są błędne, bierze z [`configs/network_lanes.yaml`](configs/network_lanes.yaml), po identyfikatorze drogi OSM i kierunku.
   Przy każdym wpisie jest zapisane, co widać na ortofotomapie. Gdy OSM się zmieni, polecenie się zatrzymuje;
2. pasów tylko dla autobusów nie liczy jako pasów dla aut, ale tylko tam, gdzie tagi opisują każdy pas. Samo `lanes:bus=1` niczego nie zamyka;
3. ulicom klasy `tertiary` bez limitu daje 50 km/h albo tyle, ile wynika z tagów (`PL:rural`: 90). `netconvert` daje im 80. Przepustowość idzie za limitem;
4. tylko z opcją `--capacity-rule`: przepustowość pasa zależy od tego, co jest na końcu odcinka, a nie od limitu prędkości (`network_fix` w
   `configs/calibration.yaml`). Reguła jest eksperymentalna: usuwa większość wąskich gardeł, ale nie spełniła jednego z kryteriów i tworzy kilka nowych.

Obok sieci zapisuje `network_fix.csv` ze wszystkimi zmianami. Pomiary ruchu nie są tu używane.

**Dla SUMO:** `--osm-out` zapisuje ten sam plik OSM z tagami pasów i limitów, który jest wejściem dla `netconvert`. Pasy autobusowe zamyka
dopiero opcja `--osm.lane-access`. Punkt 4 dotyczy tylko MATSima. Bez `--out` powstaje sam plik OSM i sieć MATSim nie jest potrzebna.
Całość dla autora sieci SUMO: [`docs/sumo-network-handover.md`](../docs/sumo-network-handover.md).

Nowy wpis: `way`, `direction`, `lanes` i dowód z mapy w `evidence`; sam pomiar ruchu nim nie jest. Gdy droga dostanie w OSM tag `lanes`, polecenie zatrzyma się
i wpis trzeba usunąć. Plik OSM przygotowuje `osmium tags-filter <wyciąg>.pbf w/highway -o drogi.osm`, a potem przycięcie do obszaru sieci.

## Jak działa `calibrate`

Łańcuch to jeden punkt startowy i jeden seed. Każdy trial to pełny run (100 iteracji) od planów wejściowych,
a `asc_rule.StepRule` wyznacza z jego udziałów stałe na następny trial. Reguła steruje rowerem i jazdą jako
pasażer łącznie (różnica i średnia stałych), bo przy obecnych parametrach są niemal idealnymi substytutami.
Gdy jeden z tych dwóch środków prawie znika (poniżej 10% celu) i ma niższą stałą, dostaje od razu stałą
drugiego: jego udział wynika wtedy tylko z losowych zmian środka i nie reaguje na małe kroki.

Trial w tolerancji (każdy środek w granicach min(1 pp, 10% celu)) jest sprawdzany runami z innymi seedami
(`validation_seeds`). Łańcuch przechodzi, gdy wszystkie są w tolerancji, a jeśli nie, liczy dalej z połączonych
liczb podróży. Po `max_trials` trialach się poddaje.

W `calibration.workdir` powstają:

| Plik | Co zawiera |
|---|---|
| `session.json` | wejścia sesji: cele, starty, seedy, tolerancja oraz hashe configu, planów, jara i reguły |
| `results.jsonl` | każdy zakończony run: stałe, seed, liczby podróży |
| `trajectory.csv`, `chains.json` | tabela trialów i stan łańcuchów |
| `constants_<łańcuch>.yaml` | stałe łańcucha, który przeszedł; do podania przez `--yaml` |
| `runs/<run>/manifest.json` | wejścia i polecenie jednego runu, hash kodu pakietu |

Ctrl-C, `SIGTERM` i zamknięcie terminala kończą też uruchomione symulacje (`kill -9` nie).
Przerwaną sesję wznawia to samo polecenie: ukończone runy nie są powtarzane. Jeśli zmieniło się cokolwiek, co
wpływa na wynik, sesja odmówi wznowienia i trzeba podać nowy `workdir`.

Run przechodzi walidację także dzięki szczęśliwemu seedowi, dlatego stałe ocenia się osobno poleceniem
`evaluate`, na seedach, których kalibracja nie używała. `calibrate` sprawdza tylko udziały środków transportu.
Odległości i czasy porównuje `validate`. Gdy któryś run się nie uda, `evaluate` kończy się kodem różnym od 0,
a ponowne wywołanie powtarza tylko nieudane runy.

Stałe skalibrowane na próbie 1% przy `flowCapacityFactor` 0.01 nie przenoszą się na 10%: w małej próbie auta jadą
wolniej. Domyślne ustawienie to nadal 0.01.

## Raport o jednym runie

```bash
uv run wroclaw-calib report <katalog_runu> [--sample 0.1] [--low-run <katalog_runu>] [--out <katalog>]
cd <katalog_runu> && simwrapper here        # adres wypisze polecenie, domyślnie http://localhost:8050
```

Jeśli run ma auta tła, zakładka „Popyt dla SUMO” pokazuje ich skład w każdej godzinie (wewnątrz, wjazd, wyjazd, przejazd)
i największy skok udziału między godzinami.

Raport porównuje jeden run z KBR i ma siedem zakładek: Werdykt, Udziały, Godziny, Punkty pomiarowe,
Odległości i czasy, Popyt dla SUMO, Mapa. Pliki trafiają do katalogu runu (`dashboard-calib-*.yaml`,
`analysis/calib-report/`), a kolejne wywołanie je zastępuje.

> **Uwaga: raport zawiera niepublikowane dane pochodne z KBR**, więc nie trafia do gita ani poza projekt.
> `simwrapper here` udostępnia katalog, w którym działa, **całej sieci lokalnej**, a nie tylko temu komputerowi.
> SimWrapper 4.9 nie ma opcji ograniczenia do localhost. Uruchamiaj go w zaufanej sieci albo z portem
> zablokowanym w zaporze, i zatrzymaj po obejrzeniu (Ctrl-C).

- **Werdykty** wynikają z reguł w sekcji `report` pliku `configs/calibration.yaml`. Granice dla godzin odjazdów
  (5% i 10%) są przyjęte umownie.
- **Gotowość dla SUMO** wynika z oceny każdego obszaru w każdej godzinie 6-20, według reguł z sekcji S
  [opisu eksperymentu](../docs/experiments/2026-12-28-car-volumes.md). Suma doby nie ma znaczenia, więc nie ukryje złego szczytu.
  Godzina *nadaje się*, gdy model / pomiar jest w zakresie 0,8-1,25 w obu scenariuszach tła, *zależy od tła*, gdy tylko w jednym
  albo zakres leży między nimi, *nie nadaje się*, gdy oba są poza zakresem po tej samej stronie. Popyt nie jest gotowy, gdy choć jedna godzina
  się nie nadaje albo udziały są poza tolerancją. Ocena dotyczy sum obszarów, nie ulic.
- **Scenariusze tła w szczycie**: `szczyt-niski` (żadnych aut tła wewnątrz miasta) i `szczyt-wysoki` (tło jak w runie). Bez `--low-run`
  pierwszy to ten sam run po odjęciu tła, więc jest zaniżony. `--low-run` bierze go z osobnego runu, który nie ma tła
  wewnątrz miasta w szczycie; tak liczy sekcja S. Poza szczytem (`report.anchor_hours`) i na kordonie oba są równe.
- **Okno 10-13** (`report.handoff_hours`) służy do budowy przekazania popytu do SUMO, tylko jako sumy obszarów.
- **Przeliczenie na populację** bierze próbę z nazwy pliku planów (`plans_10pct`) albo z `--sample`. Nie bierze jej
  z `flowCapacityFactor`, bo ten bywa dostrajany osobno.
- **Natężenia godzinowe** w punktach pomiarowych liczy MATSim, jeśli run zapisał linkstats. Bez nich, i zawsze na mapie, są
  odtworzone z tras i czasów przejazdu, bo runy kalibracyjne nie zapisują zdarzeń. Sumy dobowe zgadzają się z `output_links`.
- **Punkty pomiarowe** są przypisane do odcinków automatycznie, po odległości i kierunku. Nikt nie sprawdził tego
  ręcznie, a wątpliwe dopasowania są oznaczone.

Do porównywania runów i seedów służą `evaluate`, `study` i pliki CSV sesji.

Starsza metoda, `ASCCalibrator` z matsim-tools (osobna poprawka dla każdego środka), jest dostępna przez
`calibration.method: matsim_tools`.

## Natężenia aut i auta tła

Plany i sieć są tymczasowe, więc po każdej ich wymianie trzeba powtórzyć całość:

1. `network` zapisuje kopię sieci (domyślnie tam, gdzie szuka jej `calibrate`), w której ulice z limitem do 70 km/h dostają prędkość z przejazdów KBR (zał. 3.11),
   zależnie od odległości od centrum. Pomiary natężeń nie są tu używane. Plik wejściowy się nie zmienia.
2. Run 10% na tej sieci z opłatą parkingową w centrum (`centreParking`, zob.
   [`docs/matsim-uruchomienie.md`](../docs/matsim-uruchomienie.md)) i zapisem linkstats:
   `--config:linkStats.writeLinkStatsInterval=100 --config:linkStats.averageLinkStatsOverIterations=1`,
   w YAML `keep_iterations: true`.
3. `background <run> --out <katalog>` porównuje ten run z pomiarami i zapisuje `background_plans.xml.gz` oraz tabele
   dopasowania. Kolejny run bierze ten plik przez `--config:backgroundDemand.plansFile=<ścieżka>`.
4. Auta tła spowalniają ruch, więc krok 3 powtarza się na nowym runie (jego dotychczasowe auta tła są zastępowane),
   a stałe środków transportu sprawdza ponownie. Ocena: `volumes` na seedach, których nie użyto w dopasowaniu.

**Auta tła są eksperymentalne i domyślnie wyłączone.** Żadna wersja nie została przyjęta; dalej rozwijana jest ta, którą robi
polecenie `background`. Nie kalibruj stałych pod żaden ze scenariuszy szczytu.

**Auta tła to statystyczne dopasowanie do pomiarów**, a nie popyt z badania: nie mówią, kto i po co jedzie. Punkty z ruchem
bliskim przepustowości mierzą przepustowość, a nie popyt, więc są tylko dolną granicą. Ring 3 jest odłożony do
walidacji i polecenie odmawia użycia go w dopasowaniu.

Wielkość i skład tła mają zmieniać się w ciągu dnia wiarygodnie, dlatego:

- poziom i rozkład w przestrzeni wynikają tylko z godzin, w których mieszkańcy i przyjezdni to mniej niż połowa zliczonych aut
  (`anchor_share`);
- przebieg w ciągu dnia mieści się między zliczonymi samochodami dostawczymi a osobowymi, a wjazdów jest tyle co wyjazdów;
- udział przejazdów przez miasto (`through_share`) to **założenie**: pomiary nie pozwalają go ustalić.

Jeśli sami mieszkańcy dają w szczycie tyle aut, ile zliczono, suma z tłem **przekroczy** pomiar. Ile z tego nadmiaru to wina
planów, zależy od założenia: samochody dostawcze słabo mówią o tym, ile brakujących aut jeździ rano. Podawaj więc zakres, od
samych mieszkańców i przyjezdnych do sumy z tłem, i pewny nadmiar stwierdzaj tylko z dolnej wartości.

Pliki wynikowe pochodzą z danych KBR i nie trafiają do gita.

## Eksport popytu dla SUMO

`sumo-export` zapisuje przejazdy aut w Ringu 2 w oknie `report.handoff_hours` z jednego runu. Format, gwarancje i ograniczenia są w
[kontrakcie](../docs/sumo-demand-contract.md). Najlepiej użyć runu z linkstats: wtedy czasy przejazdu wzdłuż trasy pochodzą z symulacji, a nie
z prędkości swobodnej, i raport ma porównanie z liczbą aut policzoną przez MATSim. Polecenie przerywa pracę, gdy liczby aut z eksportu różnią się od tras z runu
na którymkolwiek odcinku w którejkolwiek godzinie.

Granicę robi `ring2` i jest ona **tymczasowa** ([D14](../docs/decisions.md#d14-provisional-ring-2-boundary)). Inny poligon: `--boundary <plik.geojson>`.
Eksport i granica pochodzą z danych KBR i nie trafiają do gita.

## Pochodzenie

Układ sterownika i filtrów wzorowany na `src/main/python/calibrate.py` z matsim-berlin (GPL v2), bez
kopiowania kodu. Liczby przejęte z Berlina (parametry scoringu, startowe ASC, harmonogram `lr`) są
oznaczone w plikach YAML.

## Eksperymenty

Opisy metody i wyników, bez liczb pochodzących z mikrodanych KBR:

- [2026-12-14, wybór planu i wygaszanie innowacji](../docs/experiments/2026-12-14-anneal-sweep.md): skąd ustawienia
  `config_1pct_calib.xml`;
- [2026-12-14, pierwsza kalibracja](../docs/experiments/2026-12-14-asc-calibration.md): skąd reguła kroku;
- [2026-12-22, niezawodność reguły](../docs/experiments/2026-12-22-asc-rule-reliability.md): zbieżność z nowych punktów
  startowych, przenoszenie stałych z 1% na 10%, zróżnicowanie preferencji;
- [2026-12-28, natężenia aut](../docs/experiments/2026-12-28-car-volumes.md): skąd różnica względem pomiarów i ile z niej
  da się usunąć;
- [2026-12-29, baza ludności](../docs/experiments/2026-12-29-population-base.md): czy liczba mieszkańców wyjaśnia nadmiar aut
  w szczycie (nie);
- [2026-12-29, pasy i przepustowości](../docs/experiments/2026-12-29-network-capacity.md): błędy sieci i ich wpływ na ruch.

# MATSim Wrocław: uruchomienie symulacji 1%

Polecenia uruchamiamy z katalogu głównego repozytorium.

> Wynik symulacji **nie jest wynikiem modelu**: stałe środków transportu i parametry kosztu w
> `config/config_1pct_run.xml` są przejęte z matsim-berlin i nieskalibrowane dla Wrocławia, a transport
> publiczny, rower, pieszo i jazda jako pasażer są teleportowane. Plany nie są ostateczne.

## 1. Czego potrzebujesz

- Java 21 (`java -version`). Mavena nie trzeba instalować.
- Pliki w `data/matsim/` (poza gitem, od zespołu): `network.xml.gz`, `plans_1pct.xml.gz`,
  `households_1pct.xml.gz`.

## 2. Budowanie

```bash
./mvnw -q package
```

Przy pierwszym uruchomieniu pobiera Mavena i MATSim `2025.0-PR3653` (kilka minut). Powstaje
`target/wroclaw-matsim.jar` i biblioteki w `target/lib/`. Jar działa tylko razem z katalogiem `lib/` obok.
Ostrzeżenie `JAVA_HOME environment variable is not set` można zignorować.

## 3. Uruchomienie

```bash
java -Xmx6g -jar target/wroclaw-matsim.jar config/config_1pct_run.xml
```

Iteracje 0–3, około pół minuty. Wyniki trafiają do `output/run-1pct-modeparams/` i przy każdym
uruchomieniu są nadpisywane.

Pełna składnia (parametry z YAML, własny katalog wyników, nadpisanie ustawień):

```bash
java -Xmx6g -jar target/wroclaw-matsim.jar run --config config/config_1pct_run.xml \
  --yaml calibration/configs/base_params.yaml --output output/moj-run --runId moj-run \
  --config:controller.lastIteration=10
```

Przy próbce 1% najszybciej jest na jednym wątku: `--config:qsim.numberOfThreads=1`. Domyślnie MATSim w każdej
sekundzie symulacji przekazuje sieć i zdarzenia wątkom pomocniczym, co trwa dłużej niż sama praca.
`WroclawScenario` to przy jednym wątku pomija. Wynik jest taki sam jak w silniku domyślnym na jednym wątku. Kilka
runów jednocześnie, każdy na jednym wątku, wykorzystuje procesor lepiej niż jeden run na wielu.

Zróżnicowanie preferencji: `--config:tasteVariation.sigma=1.0` daje każdemu mieszkańcowi własne odchylenie
N(0, sigma) od stałych środków transportu. Domyślnie wyłączone (`sigma` 0).

Dodatki do modelu, wszystkie domyślnie wyłączone:

| Moduł | Co robi |
|---|---|
| `centreParking` | opłata za każdy przyjazd autem do koła w centrum, poza domem (`cost`, `centreX`, `centreY`, `radius`) |
| `backgroundDemand` | **eksperymentalne:** dokłada auta tła z pliku `plansFile` jako osobną subpopulację `background`; plik robi `wroclaw-calib background` |
| `extraTravelTime` | stały dodatek minut do podróży teleportowanych, np. `--config:extraTravelTime.minutes=pt:20,ride:10` |

## 4. Sprawdzenie wyniku

```bash
grep "shutdown completed" output/run-1pct-modeparams/logfile.log   # zakończył się poprawnie
column -s ';' -t output/run-1pct-modeparams/scorestats.csv          # score w kolejnych iteracjach
column -s ';' -t output/run-1pct-modeparams/modestats.csv           # udziały środków transportu
grep ERROR output/run-1pct-modeparams/logfileWarningsErrors.log
```

## 5. Parametry aktywności

Plany nazywają aktywności `typ_sekundy` (np. `work_28800`). Wpisy `activityParams` dla nich (8 typów,
co 10 minut do 24 h) generuje `WroclawScenario.prepareConfig`, dlatego nie ma ich w XML. Nowy typ
aktywności w planach trzeba dopisać do listy w tej klasie.

## 6. Kalibracja

Do kalibracji służy `config/config_1pct_calib.xml` (100 iteracji, wybór planu `ChangeExpBeta`, wygaszana
innowacja). Uruchamia go `wroclaw-calib calibrate`, zob. `calibration/README.md`.
`calibrate` podmienia w nim sieć na tę ze zmierzonymi prędkościami; samo uruchomienie jara z tym configiem używa sieci z limitami.
Config ustawia jeden wątek, tak jak `calibrate`. Nie zmieniaj tego przy porównaniach: inna liczba wątków
(`global.numberOfThreads`) zmienia losowanie przy zmianie planów, a więc i wynik.

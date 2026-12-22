# wroclaw-calib

Cele z KBR 2024, ocena runów MATSim względem celów, kalibracja stałych środków transportu (ASC)
i raport SimWrapper. Polecenia uruchamiamy z katalogu `calibration/`.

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
uv run pytest                               # testy nie potrzebują danych
uv run wroclaw-calib targets                # zbuduj cele
uv run wroclaw-calib score <katalog_runu>   # udziały mieszkańców i błąd względem celów
uv run wroclaw-calib baseline --out <plik.md> nazwa=<katalog_runu> ...
uv run wroclaw-calib calibrate --trials 2   # pętla ASC (matsim-tools); wymaga zbudowanego jara
uv run wroclaw-calib study                  # tabela trialów
uv run wroclaw-calib report <katalog>...    # dashboardy SimWrapper; podgląd: simwrapper here
```

Ustawienia są w `configs/calibration.yaml`, parametry scoringu podawane do jara w `configs/base_params.yaml`.
`iterations: 3` i `trials: 2` to tylko sprawdzenie, że pętla działa, a nie kalibracja.

## Dwie reguły aktualizacji ASC

- `calibrate` używa `ASCCalibrator` z matsim-tools (osobna poprawka dla każdego środka).
- `wroclaw_calib.asc_rule.StepRule` steruje rowerem i jazdą jako pasażer łącznie (różnica i średnia
  stałych), bo przy obecnych parametrach są niemal idealnymi substytutami. To sama reguła, bez
  uruchamiania symulacji. Nie jest jeszcze podpięta pod `calibrate`.

```python
rule = StepRule()                                  # jedna na łańcuch trialów, stały seed
res = rule.step(constants, trip_counts, target)    # res.constants: stałe na kolejny run
```

## Pochodzenie

Układ sterownika i filtrów wzorowany na `src/main/python/calibrate.py` z matsim-berlin (GPL v2), bez
kopiowania kodu. Liczby przejęte z Berlina (parametry scoringu, startowe ASC, harmonogram `lr`) są
oznaczone w plikach YAML.

## Eksperymenty

Niezawodność reguły kroku, przenoszenie stałych z 1% na 10% i porównanie z KBR poza udziałami:
[`docs/experiments/2026-12-22-asc-rule-reliability.md`](../docs/experiments/2026-12-22-asc-rule-reliability.md).

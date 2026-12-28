# wroclaw-twin

Cyfrowy bliźniak ruchu we Wrocławiu. Repozytorium zawiera dwie rzeczy:

- **model MATSim** (próba 1% i kalibracja do KBR 2024): stan prac w [`docs/matsim.md`](docs/matsim.md), uruchomienie
  w [`docs/matsim-uruchomienie.md`](docs/matsim-uruchomienie.md), kalibracja w [`calibration/README.md`](calibration/README.md);
- **rozpoznanie danych** KBR na potrzeby modelu sieci drogowej w SUMO: **czym dysponujemy, co to właściwie
  zawiera i czego w tym nie ma** (opisane niżej).

## Co jest produktem tej fazy

Nie notebooki. Produktem są pliki w **`docs/dane/`** — po jednym na zbiór, wg `docs/dane/_SZABLON.md`.
Notebook jest drogą do nich i wolno go później wyrzucić. Opis zbioru zostaje i to on będzie
podstawą rozmowy z ZDiUM oraz rozdziału o danych w pracach dyplomowych.

## Start

```bash
git clone https://github.com/wust-terrain/wroclaw-twin.git
cd wroclaw-twin
```

**Po sklonowaniu, raz** (wymaga [uv](https://docs.astral.sh/uv/)):

```bash
uv tool install pre-commit && pre-commit install
```

Dopiero wtedy działa blokada, która nie wpuszcza plików z danymi do commita. Repo jest publiczne, więc nie pomijaj tego kroku.

Model MATSim wymaga Javy 21. Mavena nie trzeba instalować (`./mvnw`). Pakiet kalibracji ma własne
środowisko w `calibration/`.

## Gdzie leżą dane

**Nie w repozytorium.** Surowe dane są na wspólnym dysku, ścieżkę podajesz raz w `.env`.
Powody: rozmiar plików oraz nieustalony status prawny części zbiorów (patrz issue o licencjach).

Struktura na dysku:

| Katalog | Znaczenie |
|---|---|
| `raw/` | dokładnie to, co dostaliśmy — **tylko do odczytu, nigdy nie nadpisujemy** |
| `interim/` | etapy pośrednie, wolno kasować i odtworzyć z `raw/` |
| `processed/` | zbiory gotowe dla reszty zespołu (parquet / geoparquet) |

## Struktura repo

```
.github/ISSUE_TEMPLATE/   szablony zadań
config/                   konfiguracja uruchomienia MATSim
src/main/java/            punkt wejścia scenariusza MATSim
calibration/              pakiet wroclaw-calib (cele KBR, ocena runów, kalibracja), testy
docs/                     instrukcje, opisy danych (docs/dane/), decyzje (docs/decyzje/)
data/                     tylko lokalnie, poza gitem (patrz data/README.md)
```

## Zasady, które faktycznie egzekwujemy

1. **Jedno issue = jeden zbiór = jeden właściciel + jeden reviewer.**
2. **Surowe dane nie wchodzą do gita.** `check-added-large-files` w pre-commit tego pilnuje.
3. **Notebooki commitujemy bez outputów** — `nbstripout` robi to automatycznie.
4. **Każde twierdzenie w `docs/dane/*.md` ma odsyłacz** (plik + kolumna albo strona raportu).
   Reviewer, który nie znajduje odsyłacza, zwraca zadanie.
5. **Model językowy do kodu, nie do rozumienia danych.** Wykresy, konwersje, debugowanie — proszę bardzo.
   Ustalanie, co znaczy kolumna i jak liczono wagi ekspansji — czytamy raport sami.

Szczegóły: [`CONTRIBUTING.md`](CONTRIBUTING.md).

# Jak pracujemy

## Rytm

- Blok pracy = 2 tygodnie, odpowiada milestone na GitHubie.
- Jedno spotkanie na blok, 30 minut, status pisemny w issue **przed** spotkaniem.
- Na spotkaniu każdy właściciel mówi jedno z trzech:
  *zrobione* / *w toku, brakuje mi X* / *nie tknąłem, oddaję zadanie*.
  Trzecia opcja jest w pełni w porządku. Milczenie przez dwa tygodnie nie jest.

## Deklaracja dostępności

Na początku każdego bloku każdy deklaruje: `0 h` / `~2 h/tydz` / `~5 h+/tydz`.
Zadań nie przypisujemy osobom, które zadeklarowały 0. Deklaracja 0 nie wymaga tłumaczenia się.

## Tablica

Kolumny: `Backlog` → `Do zrobienia` → `W toku` → `Zablokowane` → `Review` → `Zrobione`.

- Limit WIP: **maks. 5 kart** w `W toku` naraz.
- `Zablokowane` zawsze z komentarzem: na co dokładnie czekasz i od kogo.
- Karta bez właściciela nie opuszcza `Backlog`.

## Branches and PRs

```
dane/<short-name>     e.g. dane/ankiety-gospodarstwa
infra/<short-name>    e.g. infra/asc-calibrate
docs/<short-name>
```

Nearly all code here is written with AI, so a reviewer gets the code and the evidence for it, and reviews both.
The [PR template](.github/pull_request_template.md) asks for what they need:

- **what and why**, with `Closes #N` if there is an issue;
- **where to look**: what to read first, what is risky, what can be skipped;
- **verification**: what was actually run and what came out, and what was not checked;
- **left out**: what the PR deliberately does not do.

The author answers for the description as well as for the code: do not list a check that nobody ran.
A review is about 20 minutes of reading; the reviewer does not add code.

## Brief MATSim

[`docs/matsim.md`](docs/matsim.md) opisuje aktualny stan części MATSim: decyzje, ustalenia i ich pewność, ryzyka, następne kroki.
PR, który zmienia którąś z tych rzeczy, poprawia brief **w tym samym PR** razem z datą na górze. Pozostałe PR go nie ruszają.
Zasady wpisów są na końcu briefu.

## Notebooks

There are none on `main` now. For new ones:

- name: `NN_topic_initials.ipynb`, e.g. `03_gps_predkosci_dk.ipynb`; `NN` is a sequence number, not the order of execution,
- the notebook runs top to bottom on a clean kernel,
- no absolute paths,
- outputs stay out of git (`nbstripout` in pre-commit strips them),
- the first markdown cell says why the notebook exists and which `docs/dane/*.md` file comes out of it.

## Opisy zbiorów

Kopiujesz `docs/dane/_SZABLON.md` jako `docs/dane/<zbior>.md`.
Sekcja **„Czego w tych danych NIE ma"** jest obowiązkowa — to z niej powstanie lista pytań do ZDiUM.

## Decisions

A choice that will have to be defended before the supervisor or a reviewer gets an issue from the template
"Decyzja do podjęcia", for example: do we calibrate demand to KBR 2018 or 2024?
Decisions about the MATSim part are recorded in the table in [`docs/matsim.md`](docs/matsim.md#decisions).
Other decisions stay in their issue; there is no separate directory for them yet.

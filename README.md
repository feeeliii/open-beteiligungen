# open-beteiligungen

Offene Daten zu öffentlichen Unternehmen in Deutschland: Wer gehört wem, und wer sitzt in welchem Gremium?

Länder und Kommunen besitzen Tausende Unternehmen, von Stadtwerken über Kliniken bis zu Wohnungsgesellschaften. Die Angaben dazu stehen verstreut in Beteiligungsberichten, meist als PDF. Dieses Projekt führt sie in einer offenen, quellengenauen Datenbank zusammen.

**Stand:** Aufbau. Erfasst sind das Land Berlin (direkte Beteiligungen) und die Landeshauptstadt München (Berichte 2023–2025, Zeitreihe der Gremien).

## Grundsätze

- Jede Angabe verweist auf ihre Quelle und, bei PDFs, auf die Seite.
- Erfasst werden nur Funktionsdaten aus amtlichen Veröffentlichungen (Name, Funktion, Zeitraum).
- Die Daten liegen als CSV im Repository; die Datenbank entsteht daraus bei jedem Build.

## Schnellstart

Voraussetzung: Python 3.11 oder neuer.

```bash
pip install -r requirements.txt
python -m pipeline.fetch berlin          # lädt die Originaldatei
python -m pipeline.extract.berlin_csv    # schreibt data/<tabelle>/*.csv
python -m pipeline.build_db              # baut data/open_beteiligungen.db
datasette data/open_beteiligungen.db     # optional: lokal im Browser ansehen
```

Erste Auswertung: `queries/mehrfachmandate.sql`.

Tests: `python -m unittest`

## Aufbau

```
sources/            eine Konfiguration pro Quelle (URL, Lizenz, Stand)
pipeline/
  fetch.py          lädt Originale, speichert Prüfsumme und Abrufdatum
  extract/          ein Extraktor pro Quellformat
  ids.py            Register für stabile IDs
  build_db.py       baut SQLite aus den CSV-Dateien
ids/                ID-Register für Unternehmen und Personen
schema/schema.sql   Datenmodell
data/<tabelle>/     die Daten als CSV, eine Datei pro Quelle
queries/            Beispielabfragen
review/             Prüfberichte je Quelle (was beim Auslesen auffiel)
tests/              Tests mit einem Auszug der Berliner Daten
```

## Datenmodell

| Tabelle | Inhalt |
| --- | --- |
| `koerperschaft` | Land, Kreis, Stadt (mit Gemeindeschlüssel) |
| `unternehmen` | Unternehmen und Einrichtungen |
| `beteiligung` | Wer hält welchen Anteil an wem, je Berichtsjahr |
| `person` | Personen in Geschäftsführung und Gremien |
| `gremiensitz` | Funktion einer Person in einem Unternehmen, je Berichtsjahr |
| `ratsmandat` | Mandate im Rat einer Körperschaft (geplant) |
| `kennzahl` | Umsatz, Ergebnis, Beschäftigte, Zuschüsse je Jahr |
| `quelle` | Herkunft jeder Angabe: URL, Stand, Prüfsumme, Lizenz |

### IDs

Unternehmen und Personen haben stabile, zufällige IDs (`u-3fa9c2b1`, `p-8e41d07a`), die sich nie ändern. Das Register in `ids/` ordnet jeder Schreibweise eine ID zu:

- `ids/unternehmen.csv`: `id, schluessel, name`
- `ids/person.csv`: `id, koerperschaft, schluessel, name`

Der Schlüssel ist der vereinheitlichte Name (Kleinschreibung, Umlaute, bei Personen ohne Titel). Unbekannte Namen bekommen beim Auslesen eine neue ID; die Pipeline meldet, wie viele, und sie erscheinen im Diff.

Von Hand gepflegt werden:

- **Umfirmierung oder andere Schreibweise:** eine weitere Zeile mit der vorhandenen ID und dem neuen Schlüssel.
- **Dieselbe Person in mehreren Körperschaften:** eine weitere Zeile mit der vorhandenen ID und der anderen Körperschaft. Automatisch werden Personen nur innerhalb einer Körperschaft zusammengeführt.
- **Zwei Personen mit gleichem Namen in einer Körperschaft:** werden derzeit zusammengeführt; solche Fälle bitte als Issue melden.

## Quellen

| Körperschaft | Quelle | Lizenz |
| --- | --- | --- |
| Land Berlin | [Beteiligungsdaten des Landes Berlin](https://daten.berlin.de/ckanid/e8fa1d67-0bc9-4991-80f8-864a89d0b7a9), Senatsverwaltung für Finanzen | CC BY |
| Landeshauptstadt München | [Finanzdaten- und Beteiligungsberichte 2023–2025](https://stadt.muenchen.de/infos/finanzdaten-beteiligungsbericht.html), Stadtkämmerei (PDF) | ungeklärt |

## Lizenzen

- Code: MIT, siehe `LICENSE`
- Aufbereitete Daten: CC BY 4.0, siehe `LICENSE-DATA.md`. Die Lizenzen der Originalquellen gelten zusätzlich.

## Korrekturen

Fehler in den Daten bitte als Issue melden, mit Quelle und Seite. Wer als Person erfasst ist und einen Eintrag für falsch hält, kann sich ebenfalls über ein Issue oder per E-Mail melden.

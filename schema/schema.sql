-- open-beteiligungen: Datenbankschema
-- Jede Faktentabelle verweist auf eine Quelle und gilt für ein Berichtsjahr.
-- Geldbeträge in Euro, Anteile in Prozent.

CREATE TABLE koerperschaft (
    id          TEXT PRIMARY KEY,       -- z. B. "berlin", "muenchen"
    ags         TEXT,                   -- Amtlicher Gemeindeschlüssel
    name        TEXT NOT NULL,
    typ         TEXT NOT NULL,          -- Land, Stadtstaat, Kreis, Stadt, Gemeinde
    parent_id   TEXT REFERENCES koerperschaft(id)
);

CREATE TABLE quelle (
    id          TEXT PRIMARY KEY,       -- z. B. "berlin-beteiligungen-2026-09-30"
    titel       TEXT NOT NULL,
    herausgeber TEXT,
    url         TEXT NOT NULL,
    stand       TEXT,                   -- Stand laut Quelle (ISO-Datum)
    abgerufen   TEXT,                   -- Abrufdatum (ISO-Datum)
    sha256      TEXT,                   -- Prüfsumme der abgerufenen Datei
    lizenz      TEXT,
    kennzahlen_anteilig INTEGER         -- 1: Kennzahlen in der Quelle nur anteilig (entsprechend dem Anteil der Körperschaft)
);

CREATE TABLE unternehmen (
    id              TEXT PRIMARY KEY,   -- eigene, stabile ID
    name            TEXT NOT NULL,
    rechtsform      TEXT,
    registergericht TEXT,
    register_nr     TEXT,               -- z. B. "HRB 12345"
    lei             TEXT,
    sitz            TEXT,
    website         TEXT
);

CREATE TABLE beteiligung (
    id                           TEXT PRIMARY KEY,
    eigentuemer_koerperschaft_id TEXT REFERENCES koerperschaft(id),
    eigentuemer_unternehmen_id   TEXT REFERENCES unternehmen(id),
    unternehmen_id               TEXT NOT NULL REFERENCES unternehmen(id),
    anteil_prozent               REAL,
    berichtsjahr                 INTEGER NOT NULL,
    quelle_id                    TEXT NOT NULL REFERENCES quelle(id),
    seite                        TEXT,
    CHECK ((eigentuemer_koerperschaft_id IS NULL) != (eigentuemer_unternehmen_id IS NULL))
);

CREATE TABLE person (
    id          TEXT PRIMARY KEY,       -- eigene, stabile ID
    name        TEXT NOT NULL,          -- "Vorname Nachname", ohne Titel
    titel       TEXT,                   -- z. B. "Prof. Dr."
    wikidata_id TEXT
);

CREATE TABLE gremiensitz (
    id             TEXT PRIMARY KEY,
    person_id      TEXT NOT NULL REFERENCES person(id),
    unternehmen_id TEXT NOT NULL REFERENCES unternehmen(id),
    gremium        TEXT NOT NULL,       -- Aufsichtsrat, Verwaltungsrat, Beirat, Kontrollgremium, Geschäftsführung
    rolle          TEXT NOT NULL,       -- Vorsitz, Stellv. Vorsitz, Mitglied, Geschäftsführung
    von            TEXT,                -- nur wenn die Quelle ein Datum nennt
    bis            TEXT,
    berichtsjahr   INTEGER NOT NULL,
    quelle_id      TEXT NOT NULL REFERENCES quelle(id),
    seite          TEXT
);

-- Politische Mandate und Ämter: Stadtrat, Abgeordnetenhaus, Senat, Oberbürgermeister, Referent:innen …
CREATE TABLE ratsmandat (
    id               TEXT PRIMARY KEY,
    person_id        TEXT NOT NULL REFERENCES person(id),
    koerperschaft_id TEXT NOT NULL REFERENCES koerperschaft(id),
    funktion         TEXT NOT NULL,     -- z. B. "Stadtrat", "Abgeordnetenhaus", "Senat", "Referent"
    fraktion         TEXT,
    von              TEXT,
    bis              TEXT,
    quelle_id        TEXT NOT NULL REFERENCES quelle(id)
);

CREATE TABLE kennzahl (
    id               TEXT PRIMARY KEY,
    unternehmen_id   TEXT NOT NULL REFERENCES unternehmen(id),
    jahr             INTEGER NOT NULL,
    umsatz           REAL,
    jahresergebnis   REAL,
    bilanzsumme      REAL,
    eigenkapital     REAL,
    investitionen    REAL,
    zuschuss         REAL,              -- Zuführungen der Körperschaft
    beschaeftigte    REAL,              -- Vollzeitäquivalente
    verguetung_gf    REAL,
    quelle_id        TEXT NOT NULL REFERENCES quelle(id),
    seite            TEXT
);

CREATE INDEX idx_beteiligung_unternehmen ON beteiligung(unternehmen_id);
CREATE INDEX idx_gremiensitz_person ON gremiensitz(person_id);
CREATE INDEX idx_gremiensitz_unternehmen ON gremiensitz(unternehmen_id);
CREATE INDEX idx_kennzahl_unternehmen ON kennzahl(unternehmen_id);
CREATE INDEX idx_ratsmandat_person ON ratsmandat(person_id);

-- Sitze, die zum Stand ihres Berichts bestehen. Berichte nennen auch Personen, die im Berichtszeitraum
-- ausgeschieden sind ("bis 23.07.2024") oder später dazukommen; die zählen hier nicht.
CREATE VIEW gremiensitz_aktuell AS
SELECT g.*
FROM gremiensitz g
JOIN quelle q ON q.id = g.quelle_id
WHERE (g.bis IS NULL OR q.stand IS NULL OR g.bis >= q.stand)
  AND (g.von IS NULL OR q.stand IS NULL OR g.von <= q.stand);

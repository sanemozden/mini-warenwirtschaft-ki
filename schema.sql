-- Datenmodell: Mini-Warenwirtschaft (SQLite)

CREATE TABLE lieferanten (
    id                INTEGER PRIMARY KEY,
    name              TEXT NOT NULL,
    land              TEXT NOT NULL,
    lieferzeit_tage   INTEGER NOT NULL,      -- vereinbarte Lieferzeit
    zuverlaessigkeit  REAL NOT NULL          -- 0..1, nur zur Simulation
);

CREATE TABLE artikel (
    id               INTEGER PRIMARY KEY,
    artikelnr        TEXT NOT NULL UNIQUE,
    bezeichnung      TEXT NOT NULL,
    kategorie        TEXT NOT NULL,
    lieferant_id     INTEGER NOT NULL REFERENCES lieferanten(id),
    einkaufspreis    REAL NOT NULL,
    verkaufspreis    REAL NOT NULL,
    mindestbestand   INTEGER NOT NULL
);

CREATE TABLE lagerbestand (
    artikel_id       INTEGER PRIMARY KEY REFERENCES artikel(id),
    bestand          INTEGER NOT NULL,
    aktualisiert_am  TEXT NOT NULL
);

CREATE TABLE kunden (
    id               INTEGER PRIMARY KEY,
    firma            TEXT NOT NULL,
    ansprechpartner  TEXT NOT NULL,          -- personenbezogen (DSGVO)
    email            TEXT NOT NULL,          -- personenbezogen (DSGVO)
    stadt            TEXT NOT NULL,
    segment          TEXT NOT NULL           -- Grosskunde / Mittelstand / Kleinkunde
);

CREATE TABLE verkaeufe (
    id         INTEGER PRIMARY KEY,
    kunden_id  INTEGER NOT NULL REFERENCES kunden(id),
    datum      TEXT NOT NULL,
    status     TEXT NOT NULL                 -- geliefert / storniert
);

CREATE TABLE verkaufspositionen (
    id           INTEGER PRIMARY KEY,
    verkauf_id   INTEGER NOT NULL REFERENCES verkaeufe(id),
    artikel_id   INTEGER NOT NULL REFERENCES artikel(id),
    menge        INTEGER NOT NULL,
    einzelpreis  REAL NOT NULL
);

CREATE TABLE einkaufsbestellungen (
    id             INTEGER PRIMARY KEY,
    lieferant_id   INTEGER NOT NULL REFERENCES lieferanten(id),
    bestelldatum   TEXT NOT NULL,
    erwartet_am    TEXT NOT NULL,
    geliefert_am   TEXT                      -- NULL = noch offen
);

CREATE TABLE einkaufspositionen (
    id             INTEGER PRIMARY KEY,
    bestellung_id  INTEGER NOT NULL REFERENCES einkaufsbestellungen(id),
    artikel_id     INTEGER NOT NULL REFERENCES artikel(id),
    menge          INTEGER NOT NULL,
    einkaufspreis  REAL NOT NULL
);

CREATE INDEX idx_vp_artikel ON verkaufspositionen(artikel_id);
CREATE INDEX idx_vp_verkauf ON verkaufspositionen(verkauf_id);
CREATE INDEX idx_verkaeufe_datum ON verkaeufe(datum);

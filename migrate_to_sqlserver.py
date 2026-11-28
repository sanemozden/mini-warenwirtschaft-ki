"""Kopiert die SQLite-Datenbank nach Microsoft SQL Server (Express).

Voraussetzungen:
    pip install pyodbc
    ODBC Driver 18 for SQL Server (siehe Anleitung)

Aufruf:
    python migrate_to_sqlserver.py
"""
import sqlite3
from datetime import date
from pathlib import Path

import pyodbc

# ------------------------------------------------------------------ Einstellungen
SERVER = r"SANEM\SQLEXPRESS"      # <- dein Servername aus SSMS
DATABASE = "Warenwirtschaft"
SQLITE_PATH = Path(__file__).parent / "data" / "warenwirtschaft.db"

# ------------------------------------------------------------------ T-SQL Schema
# Reihenfolge ist wichtig wegen der Fremdschlüssel.
TABLES = {
    "lieferanten": """
        CREATE TABLE lieferanten (
            id                INT PRIMARY KEY,
            name              NVARCHAR(100) NOT NULL,
            land              NVARCHAR(50)  NOT NULL,
            lieferzeit_tage   INT NOT NULL,
            zuverlaessigkeit  DECIMAL(4,2) NOT NULL
        )""",
    "artikel": """
        CREATE TABLE artikel (
            id              INT PRIMARY KEY,
            artikelnr       NVARCHAR(20)  NOT NULL UNIQUE,
            bezeichnung     NVARCHAR(100) NOT NULL,
            kategorie       NVARCHAR(50)  NOT NULL,
            lieferant_id    INT NOT NULL REFERENCES lieferanten(id),
            einkaufspreis   DECIMAL(10,2) NOT NULL,
            verkaufspreis   DECIMAL(10,2) NOT NULL,
            mindestbestand  INT NOT NULL
        )""",
    "kunden": """
        CREATE TABLE kunden (
            id               INT PRIMARY KEY,
            firma            NVARCHAR(100) NOT NULL,
            ansprechpartner  NVARCHAR(100) NOT NULL,
            email            NVARCHAR(150) NOT NULL,
            stadt            NVARCHAR(50)  NOT NULL,
            segment          NVARCHAR(30)  NOT NULL
        )""",
    "lagerbestand": """
        CREATE TABLE lagerbestand (
            artikel_id       INT PRIMARY KEY REFERENCES artikel(id),
            bestand          INT NOT NULL,
            aktualisiert_am  DATE NOT NULL
        )""",
    "verkaeufe": """
        CREATE TABLE verkaeufe (
            id         INT PRIMARY KEY,
            kunden_id  INT NOT NULL REFERENCES kunden(id),
            datum      DATE NOT NULL,
            status     NVARCHAR(20) NOT NULL
        )""",
    "verkaufspositionen": """
        CREATE TABLE verkaufspositionen (
            id           INT PRIMARY KEY,
            verkauf_id   INT NOT NULL REFERENCES verkaeufe(id),
            artikel_id   INT NOT NULL REFERENCES artikel(id),
            menge        INT NOT NULL,
            einzelpreis  DECIMAL(10,2) NOT NULL
        )""",
    "einkaufsbestellungen": """
        CREATE TABLE einkaufsbestellungen (
            id            INT PRIMARY KEY,
            lieferant_id  INT NOT NULL REFERENCES lieferanten(id),
            bestelldatum  DATE NOT NULL,
            erwartet_am   DATE NOT NULL,
            geliefert_am  DATE NULL
        )""",
    "einkaufspositionen": """
        CREATE TABLE einkaufspositionen (
            id             INT PRIMARY KEY,
            bestellung_id  INT NOT NULL REFERENCES einkaufsbestellungen(id),
            artikel_id     INT NOT NULL REFERENCES artikel(id),
            menge          INT NOT NULL,
            einkaufspreis  DECIMAL(10,2) NOT NULL
        )""",
}

DATE_COLUMNS = {"aktualisiert_am", "datum", "bestelldatum", "erwartet_am", "geliefert_am"}


def find_driver() -> str:
    """Nimmt den neuesten installierten ODBC-Treiber (18 oder 17)."""
    for name in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"):
        if name in pyodbc.drivers():
            return name
    print("Gefundene ODBC-Treiber:", pyodbc.drivers())
    raise SystemExit("Kein ODBC Driver 17/18 for SQL Server gefunden. Bitte installieren.")


DRIVER = find_driver()


def connection_string(database: str) -> str:
    return (
        f"DRIVER={{{DRIVER}}};"
        f"SERVER={SERVER};DATABASE={database};"
        "Trusted_Connection=yes;TrustServerCertificate=yes;"
    )


def main() -> None:
    if not SQLITE_PATH.exists():
        raise SystemExit(f"SQLite-Datei nicht gefunden: {SQLITE_PATH}\nErst generate_data.py ausführen.")

    print(f"Verwende Treiber: {DRIVER}")

    # 1) Datenbank anlegen (falls nicht vorhanden). CREATE DATABASE braucht autocommit.
    master = pyodbc.connect(connection_string("master"), autocommit=True)
    master.execute(f"IF DB_ID('{DATABASE}') IS NULL CREATE DATABASE [{DATABASE}]")
    master.close()
    print(f"Datenbank '{DATABASE}' ist bereit.")

    # 2) Tabellen neu anlegen (alte zuerst löschen, in umgekehrter Reihenfolge)
    ms = pyodbc.connect(connection_string(DATABASE))
    cur = ms.cursor()
    for name in reversed(list(TABLES)):
        cur.execute(f"DROP TABLE IF EXISTS {name}")
    for ddl in TABLES.values():
        cur.execute(ddl)
    ms.commit()

    # 3) Daten kopieren
    lite = sqlite3.connect(SQLITE_PATH)
    cur.fast_executemany = True
    for name in TABLES:
        src = lite.execute(f"SELECT * FROM {name}")
        spalten = [c[0] for c in src.description]
        zeilen = []
        for row in src.fetchall():
            neu = []
            for col, val in zip(spalten, row):
                if col in DATE_COLUMNS and val is not None:
                    val = date.fromisoformat(val)
                neu.append(val)
            zeilen.append(tuple(neu))
        platzhalter = ",".join("?" * len(spalten))
        cur.executemany(
            f"INSERT INTO {name} ({','.join(spalten)}) VALUES ({platzhalter})", zeilen)
        ms.commit()
        print(f"{name:22s} {len(zeilen):6d} Zeilen kopiert")

    lite.close()
    ms.close()
    print("\nFertig. In SSMS: Datenbanken -> Warenwirtschaft (ggf. F5 zum Aktualisieren).")


if __name__ == "__main__":
    main()

"""Datenbankverbindung. Standard: SQL Server Express. Alternative: SQLite.

Umschalten ohne Code zu ändern (in cmd, vor dem Start):
    set DB_BACKEND=sqlite
"""
import os
import sqlite3
from decimal import Decimal
from pathlib import Path

import pandas as pd

BACKEND = os.getenv("DB_BACKEND", "sqlserver")           # "sqlserver" oder "sqlite"
SERVER = os.getenv("DB_SERVER", r"SANEM\SQLEXPRESS")
DATABASE = os.getenv("DB_NAME", "Warenwirtschaft")
SQLITE_PATH = Path(__file__).parent / "data" / "warenwirtschaft.db"


def _sqlserver_connection():
    import pyodbc

    treiber = next(
        (n for n in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server")
         if n in pyodbc.drivers()),
        None,
    )
    if treiber is None:
        raise RuntimeError("Kein ODBC Driver 17/18 for SQL Server gefunden.")
    return pyodbc.connect(
        f"DRIVER={{{treiber}}};SERVER={SERVER};DATABASE={DATABASE};"
        "Trusted_Connection=yes;TrustServerCertificate=yes;"
    )


def get_connection():
    if BACKEND == "sqlite":
        return sqlite3.connect(SQLITE_PATH)
    return _sqlserver_connection()


def abfrage(sql: str, params: tuple = ()) -> pd.DataFrame:
    """Führt eine SELECT-Abfrage aus und gibt ein DataFrame zurück.

    Parameter werden immer über '?' übergeben (nie per String-Formatierung),
    das schützt vor SQL-Injection.
    """
    con = get_connection()
    try:
        cur = con.cursor()
        if params:
            cur.execute(sql, params)
        else:
            cur.execute(sql)
        spalten = [c[0] for c in cur.description]
        zeilen = [
            tuple(float(v) if isinstance(v, Decimal) else v for v in zeile)
            for zeile in cur.fetchall()
        ]
        return pd.DataFrame(zeilen, columns=spalten)
    finally:
        con.close()

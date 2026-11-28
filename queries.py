"""Fachliche Abfragen: Vertrieb, Einkauf, Lager.

Aufbau: SQL holt die Rohdaten (Joins, Summen), Pandas rechnet danach
(Reichweite, Bestellvorschlag, Verspätungen). So bleibt das SQL einfach und
läuft auf SQL Server UND SQLite.
"""
from datetime import date, timedelta

import numpy as np
import pandas as pd

from db import abfrage

# ----------------------------------------------------------------- Annahmen
VERBRAUCHS_TAGE = 90        # Zeitraum zur Berechnung des durchschnittlichen Verbrauchs
ZIEL_REICHWEITE_TAGE = 28   # so viele Tage Vorrat wollen wir nach der Lieferung haben
PUFFER_TAGE = 7             # Sicherheitspuffer bei der Bestellauslösung


def stichtag() -> date:
    """Letztes Verkaufsdatum in der Datenbank (ersetzt 'heute', damit die Demo immer funktioniert)."""
    df = abfrage("SELECT MAX(datum) AS d FROM verkaeufe")
    return pd.to_datetime(df.loc[0, "d"]).date()


# ============================================================ VERTRIEB
def umsatz_pro_tag(von: date, bis: date) -> pd.DataFrame:
    sql = """
        SELECT v.datum,
               COUNT(DISTINCT v.id)                              AS auftraege,
               SUM(vp.menge * vp.einzelpreis)                    AS umsatz,
               SUM(vp.menge * (vp.einzelpreis - a.einkaufspreis)) AS rohertrag
        FROM verkaeufe v
        JOIN verkaufspositionen vp ON vp.verkauf_id = v.id
        JOIN artikel a             ON a.id = vp.artikel_id
        WHERE v.status = 'geliefert' AND v.datum >= ? AND v.datum <= ?
        GROUP BY v.datum
    """
    df = abfrage(sql, (von.isoformat(), bis.isoformat()))
    df["datum"] = pd.to_datetime(df["datum"])
    return df.sort_values("datum").reset_index(drop=True)


def kpis(von: date, bis: date) -> dict:
    df = umsatz_pro_tag(von, bis)
    umsatz = float(df["umsatz"].sum())
    rohertrag = float(df["rohertrag"].sum())
    auftraege = int(df["auftraege"].sum())
    return {
        "umsatz": umsatz,
        "rohertrag": rohertrag,
        "auftraege": auftraege,
        "warenkorb": umsatz / auftraege if auftraege else 0.0,
        "marge": rohertrag / umsatz if umsatz else 0.0,
    }


def umsatz_pro_monat(von: date, bis: date) -> pd.DataFrame:
    df = umsatz_pro_tag(von, bis)
    df["monat"] = df["datum"].dt.to_period("M").dt.to_timestamp()
    return df.groupby("monat", as_index=False)[["umsatz", "rohertrag", "auftraege"]].sum()


def umsatz_pro_kategorie(von: date, bis: date) -> pd.DataFrame:
    sql = """
        SELECT a.kategorie, SUM(vp.menge * vp.einzelpreis) AS umsatz
        FROM verkaeufe v
        JOIN verkaufspositionen vp ON vp.verkauf_id = v.id
        JOIN artikel a             ON a.id = vp.artikel_id
        WHERE v.status = 'geliefert' AND v.datum >= ? AND v.datum <= ?
        GROUP BY a.kategorie
    """
    df = abfrage(sql, (von.isoformat(), bis.isoformat()))
    return df.sort_values("umsatz", ascending=False).reset_index(drop=True)


def top_kunden(von: date, bis: date, n: int = 10) -> pd.DataFrame:
    sql = """
        SELECT k.firma, k.segment, k.stadt,
               COUNT(DISTINCT v.id)           AS auftraege,
               SUM(vp.menge * vp.einzelpreis) AS umsatz
        FROM kunden k
        JOIN verkaeufe v           ON v.kunden_id = k.id
        JOIN verkaufspositionen vp ON vp.verkauf_id = v.id
        WHERE v.status = 'geliefert' AND v.datum >= ? AND v.datum <= ?
        GROUP BY k.id, k.firma, k.segment, k.stadt
    """
    df = abfrage(sql, (von.isoformat(), bis.isoformat()))
    return df.sort_values("umsatz", ascending=False).head(n).reset_index(drop=True)


# ============================================================ EINKAUF / LAGER
_SQL_BASIS = """
    SELECT a.id AS artikel_id, a.artikelnr, a.bezeichnung, a.kategorie,
           a.einkaufspreis, a.mindestbestand, l.bestand,
           li.name AS lieferant, li.lieferzeit_tage
    FROM artikel a
    JOIN lagerbestand l ON l.artikel_id = a.id
    JOIN lieferanten li ON li.id = a.lieferant_id
"""

_SQL_VERBRAUCH = """
    SELECT vp.artikel_id, SUM(vp.menge) AS menge_90d
    FROM verkaufspositionen vp
    JOIN verkaeufe v ON v.id = vp.verkauf_id
    WHERE v.status = 'geliefert' AND v.datum >= ?
    GROUP BY vp.artikel_id
"""

_SQL_OFFEN = """
    SELECT ep.artikel_id, SUM(ep.menge) AS offen
    FROM einkaufspositionen ep
    JOIN einkaufsbestellungen b ON b.id = ep.bestellung_id
    WHERE b.geliefert_am IS NULL
    GROUP BY ep.artikel_id
"""

_SQL_LETZTER_VERKAUF = """
    SELECT vp.artikel_id, MAX(v.datum) AS letzter_verkauf
    FROM verkaufspositionen vp
    JOIN verkaeufe v ON v.id = vp.verkauf_id
    WHERE v.status = 'geliefert'
    GROUP BY vp.artikel_id
"""


def lagerstatus() -> pd.DataFrame:
    """Alle Artikel mit Bestand, Verbrauch, Reichweite, Ampelstatus und Bestellvorschlag."""
    ab = (stichtag() - timedelta(days=VERBRAUCHS_TAGE)).isoformat()

    df = (
        abfrage(_SQL_BASIS)
        .merge(abfrage(_SQL_VERBRAUCH, (ab,)), on="artikel_id", how="left")
        .merge(abfrage(_SQL_OFFEN), on="artikel_id", how="left")
    )
    df[["menge_90d", "offen"]] = df[["menge_90d", "offen"]].fillna(0).astype(int)

    df["verbrauch_pro_tag"] = df["menge_90d"] / VERBRAUCHS_TAGE
    df["reichweite_tage"] = np.where(
        df["verbrauch_pro_tag"] > 0, df["bestand"] / df["verbrauch_pro_tag"], np.nan
    )

    # Ampel
    df["status"] = "OK"
    bald = df["reichweite_tage"] < (df["lieferzeit_tage"] + PUFFER_TAGE)
    df.loc[bald, "status"] = "Bald bestellen"
    df.loc[df["bestand"] < df["mindestbestand"], "status"] = "Kritisch"

    # Bestellvorschlag: Zielbestand = Verbrauch während Lieferzeit + Wunsch-Reichweite
    ziel = df["verbrauch_pro_tag"] * (df["lieferzeit_tage"] + ZIEL_REICHWEITE_TAGE)
    vorschlag = np.ceil((ziel - df["bestand"] - df["offen"]).clip(lower=0))
    df["bestellvorschlag"] = np.where(df["status"] == "OK", 0, vorschlag).astype(int)
    df["geschaetzte_kosten"] = df["bestellvorschlag"] * df["einkaufspreis"]
    return df


def bestellvorschlag() -> pd.DataFrame:
    df = lagerstatus()
    df = df[(df["status"] != "OK") & (df["bestellvorschlag"] > 0)]
    spalten = ["status", "artikelnr", "bezeichnung", "lieferant", "bestand", "mindestbestand",
               "reichweite_tage", "offen", "lieferzeit_tage", "bestellvorschlag", "geschaetzte_kosten"]
    # "Kritisch" zuerst, dann kürzeste Reichweite
    df = df.assign(_rang=df["status"].map({"Kritisch": 0, "Bald bestellen": 1}))
    return df.sort_values(["_rang", "reichweite_tage"])[spalten].reset_index(drop=True)


def ladenhueter(tage: int = 150) -> pd.DataFrame:
    """Artikel mit Bestand, die seit 'tage' Tagen nicht verkauft wurden."""
    grenze = pd.Timestamp(stichtag() - timedelta(days=tage))
    df = abfrage(_SQL_BASIS).merge(abfrage(_SQL_LETZTER_VERKAUF), on="artikel_id", how="left")
    df["letzter_verkauf"] = pd.to_datetime(df["letzter_verkauf"])
    df = df[(df["bestand"] > 0) & (df["letzter_verkauf"].isna() | (df["letzter_verkauf"] <= grenze))].copy()
    df["tage_ohne_verkauf"] = (pd.Timestamp(stichtag()) - df["letzter_verkauf"]).dt.days
    df["lagerwert"] = df["bestand"] * df["einkaufspreis"]
    spalten = ["artikelnr", "bezeichnung", "kategorie", "bestand", "letzter_verkauf",
               "tage_ohne_verkauf", "lagerwert"]
    return df.sort_values("lagerwert", ascending=False)[spalten].reset_index(drop=True)


def lieferanten_performance() -> pd.DataFrame:
    sql = """
        SELECT li.name AS lieferant, li.land, li.lieferzeit_tage,
               b.erwartet_am, b.geliefert_am
        FROM einkaufsbestellungen b
        JOIN lieferanten li ON li.id = b.lieferant_id
        WHERE b.geliefert_am IS NOT NULL
    """
    df = abfrage(sql)
    df["verspaetung"] = (pd.to_datetime(df["geliefert_am"]) - pd.to_datetime(df["erwartet_am"])).dt.days
    df["puenktlich"] = df["verspaetung"] <= 0
    df["verspaetung"] = df["verspaetung"].clip(lower=0)

    out = df.groupby(["lieferant", "land", "lieferzeit_tage"], as_index=False).agg(
        bestellungen=("puenktlich", "size"),
        puenktlich_pct=("puenktlich", lambda s: round(100 * s.mean(), 1)),
        verspaetung_schnitt=("verspaetung", lambda s: round(s.mean(), 1)),
        verspaetung_max=("verspaetung", "max"),
    )
    return out.sort_values("puenktlich_pct").reset_index(drop=True)


if __name__ == "__main__":
    # Schnelltest:  python queries.py
    heute = stichtag()
    von = heute - timedelta(days=364)
    print("Stichtag:", heute)
    print("\nKPIs:", kpis(von, heute))
    print("\nBestellvorschlag:\n", bestellvorschlag().to_string())
    print("\nLadenhüter:\n", ladenhueter().to_string())
    print("\nLieferanten:\n", lieferanten_performance().to_string())

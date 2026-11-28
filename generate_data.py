"""Erzeugt eine SQLite-Datenbank mit realistisch wirkenden Fake-Daten.

Aufruf:  python generate_data.py
Ergebnis: data/warenwirtschaft.db
"""
import math
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

random.seed(42)

ROOT = Path(__file__).parent
DB_PATH = ROOT / "data" / "warenwirtschaft.db"
HEUTE = date(2026, 11, 28)
START = HEUTE - timedelta(days=365)
TOT_AB = HEUTE - timedelta(days=150)  # "Ladenhüter" wurden seitdem nicht mehr verkauft

# ---------------------------------------------------------------- Stammdaten
LIEFERANTEN = [
    # name, land, lieferzeit_tage, zuverlaessigkeit
    ("TechSupply GmbH", "Deutschland", 3, 0.95),
    ("Nordkabel AG", "Deutschland", 5, 0.90),
    ("Shenzhen Components Ltd.", "China", 28, 0.70),
    ("EuroOffice B.V.", "Niederlande", 7, 0.85),
    ("PowerParts S.r.l.", "Italien", 10, 0.75),
    ("Büroland Großhandel", "Deutschland", 2, 0.97),
]

# kategorie: (lieferant_index, [(bezeichnung, einkaufspreis), ...])
KATALOG = {
    "Kabel": (1, [("HDMI-Kabel 2m", 3.2), ("USB-C Kabel 1m", 2.5), ("Netzwerkkabel Cat6 5m", 2.9),
                  ("DisplayPort Kabel 2m", 4.1), ("Verlängerungskabel 3m", 5.5), ("USB-A Kabel 2m", 1.8)]),
    "Netzteile & Akkus": (2, [("USB-C Ladegerät 65W", 11.0), ("Powerbank 10000mAh", 9.5),
                              ("Universal-Netzteil 90W", 14.0), ("Ersatzakku Laptop Typ A", 24.0),
                              ("Kfz-Ladegerät 30W", 4.5), ("Steckdosenleiste 6-fach", 6.0)]),
    "Peripherie": (0, [("Kabellose Maus", 7.5), ("Tastatur DE-Layout", 12.0), ("Webcam Full-HD", 18.0),
                       ("Headset USB", 16.0), ("Monitorständer", 13.0), ("Laptop-Dockingstation", 48.0)]),
    "Speicher": (4, [("USB-Stick 64GB", 4.8), ("SD-Karte 128GB", 7.9), ("Externe SSD 1TB", 58.0),
                     ("Externe HDD 2TB", 49.0), ("microSD 256GB", 15.5), ("USB-Stick 256GB", 14.0)]),
    "Büroausstattung": (5, [("Ordner A4 breit", 1.2), ("Kopierpapier 500 Blatt", 3.4), ("Notizblock A5", 0.9),
                            ("Whiteboard-Marker 4er", 2.8), ("Schreibtischunterlage", 8.5), ("Locher", 4.9)]),
    "Zubehör Mobil": (3, [("Smartphone-Hülle Typ B", 2.2), ("Displayschutzfolie", 1.4), ("Tablet-Ständer", 9.0),
                          ("Bluetooth-Lautsprecher", 17.0), ("Kabellose Ohrhörer", 21.0), ("Handyhalterung Auto", 5.2)]),
}

VORNAMEN = ["Anna", "Lukas", "Sabine", "Michael", "Julia", "Stefan", "Katrin", "Thomas", "Laura", "Jens",
            "Petra", "Markus", "Nicole", "Daniel", "Sandra", "Florian", "Melanie", "Tobias"]
NACHNAMEN = ["Müller", "Schmidt", "Schneider", "Fischer", "Weber", "Meyer", "Wagner", "Becker", "Hoffmann",
             "Schulz", "Koch", "Richter", "Klein", "Wolf", "Neumann", "Schwarz", "Zimmermann", "Braun"]
STAEDTE = ["Duisburg", "Essen", "Düsseldorf", "Köln", "Dortmund", "Bochum", "Oberhausen", "Münster",
           "Hamburg", "Berlin", "München", "Frankfurt", "Stuttgart", "Hannover"]
FIRMEN_TYP = ["Handels GmbH", "Systemhaus", "Ingenieurbüro", "Kanzlei", "Werkstatt", "Logistik GmbH",
              "Agentur", "Praxis", "Bauunternehmen", "Schule", "Stadtwerke", "Zentrum"]
FIRMEN_NAME = ["Rhein", "Ruhr", "Nord", "Süd", "Alpha", "Delta", "Merkur", "Atlas", "Phoenix", "Vita",
               "Konsul", "Hansa", "Krupp-nah", "Eisen", "Kraft", "Klar"]

SEGMENT_MENGE = {"Grosskunde": (10, 60), "Mittelstand": (3, 20), "Kleinkunde": (1, 6)}


def d(x: date) -> str:
    return x.isoformat()


def main() -> None:
    DB_PATH.parent.mkdir(exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    con.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
    cur = con.cursor()

    # --- Lieferanten
    cur.executemany(
        "INSERT INTO lieferanten (name, land, lieferzeit_tage, zuverlaessigkeit) VALUES (?,?,?,?)",
        LIEFERANTEN)

    # --- Artikel
    artikel = []  # dict je Artikel
    nr = 1000
    for kategorie, (lief_idx, produkte) in KATALOG.items():
        for bez, ek in produkte:
            nr += 1
            artikel.append({
                "id": len(artikel) + 1,
                "artikelnr": f"A-{nr}",
                "bezeichnung": bez,
                "kategorie": kategorie,
                "lieferant_id": lief_idx + 1,
                "ek": ek,
                "vk": round(ek * random.uniform(1.35, 1.9), 2),
                "beliebtheit": random.choice([0.3, 0.6, 1, 1, 1.5, 2, 3]),
                "tot": False,
            })
    # ~8 Ladenhüter: seit 150 Tagen keine Verkäufe mehr
    for a in random.sample(artikel, 8):
        a["tot"] = True

    # --- Kunden
    kunden = []
    for i in range(1, 81):
        seg = random.choices(["Grosskunde", "Mittelstand", "Kleinkunde"], [0.1, 0.35, 0.55])[0]
        vn, nn = random.choice(VORNAMEN), random.choice(NACHNAMEN)
        firma = f"{random.choice(FIRMEN_NAME)} {random.choice(FIRMEN_TYP)}"
        kunden.append({"id": i, "firma": firma, "ansprechpartner": f"{vn} {nn}",
                       "email": f"{vn.lower()}.{nn.lower().replace('ü','ue').replace('ö','oe')}@"
                                f"{firma.split()[0].lower().replace('ü','ue')}-{i}.de",
                       "stadt": random.choice(STAEDTE), "segment": seg})
    cur.executemany(
        "INSERT INTO kunden VALUES (?,?,?,?,?,?)",
        [(k["id"], k["firma"], k["ansprechpartner"], k["email"], k["stadt"], k["segment"]) for k in kunden])

    # --- Verkäufe (365 Tage, Saison: Q4 stärker)
    kunden_gewicht = [{"Grosskunde": 6, "Mittelstand": 3, "Kleinkunde": 1}[k["segment"]] for k in kunden]
    verkauf_id = pos_id = 0
    verkaeufe, positionen = [], []
    verkauft_90d = {a["id"]: 0 for a in artikel}
    tag = START
    while tag <= HEUTE:
        saison = 1.4 if tag.month in (10, 11, 12) else 1.0
        wochentag = 0.2 if tag.weekday() >= 5 else 1.0
        anzahl = max(0, round(random.gauss(6, 2) * saison * wochentag))
        for _ in range(anzahl):
            verkauf_id += 1
            k = random.choices(kunden, kunden_gewicht)[0]
            status = "storniert" if random.random() < 0.03 else "geliefert"
            verkaeufe.append((verkauf_id, k["id"], d(tag), status))
            verfuegbar = [a for a in artikel if not (a["tot"] and tag > TOT_AB)]
            gewaehlt = random.sample(verfuegbar, random.randint(1, 4))
            for a in gewaehlt:
                if random.random() > min(1, a["beliebtheit"] / 1.5):
                    continue
                lo, hi = SEGMENT_MENGE[k["segment"]]
                menge = random.randint(lo, hi)
                pos_id += 1
                positionen.append((pos_id, verkauf_id, a["id"], menge, a["vk"]))
                if status == "geliefert" and (HEUTE - tag).days <= 90:
                    verkauft_90d[a["id"]] += menge
        tag += timedelta(days=1)
    cur.executemany("INSERT INTO verkaeufe VALUES (?,?,?,?)", verkaeufe)
    cur.executemany("INSERT INTO verkaufspositionen VALUES (?,?,?,?,?)", positionen)

    # --- Artikel einfügen (Mindestbestand = Verbrauch in Lieferzeit + Puffer)
    for a in artikel:
        wochenverbrauch = verkauft_90d[a["id"]] / (90 / 7)
        lz = LIEFERANTEN[a["lieferant_id"] - 1][2]
        a["wochenverbrauch"] = wochenverbrauch
        a["minbest"] = max(5, math.ceil(wochenverbrauch * lz / 7 * 1.5))
    cur.executemany(
        "INSERT INTO artikel VALUES (?,?,?,?,?,?,?,?)",
        [(a["id"], a["artikelnr"], a["bezeichnung"], a["kategorie"], a["lieferant_id"],
          a["ek"], a["vk"], a["minbest"]) for a in artikel])

    # --- Lagerbestand: meist ok, einige kritisch, Ladenhüter sehr hoch
    aktive = [a for a in artikel if not a["tot"]]
    kritisch = set(a["id"] for a in random.sample(aktive, 7))
    lager = []
    for a in artikel:
        if a["tot"]:
            bestand = random.randint(60, 250)
        elif a["id"] in kritisch:
            bestand = random.randint(0, max(1, a["minbest"] - 1))
        else:
            bestand = math.ceil(a["wochenverbrauch"] * random.uniform(1.5, 5)) + a["minbest"]
        lager.append((a["id"], bestand, d(HEUTE)))
    cur.executemany("INSERT INTO lagerbestand VALUES (?,?,?)", lager)

    # --- Einkaufsbestellungen (je Lieferant alle 3-6 Wochen)
    bestell_id = epos_id = 0
    for li, (name, land, lz, zuv) in enumerate(LIEFERANTEN, start=1):
        arts = [a for a in artikel if a["lieferant_id"] == li]
        if len(arts) < 2:
            continue
        tag = START + timedelta(days=random.randint(0, 20))
        while tag <= HEUTE - timedelta(days=2):
            erwartet = tag + timedelta(days=lz)
            verspaetung = 0 if random.random() < zuv else random.randint(2, 14)
            geliefert = erwartet + timedelta(days=verspaetung)
            geliefert_str = d(geliefert) if geliefert <= HEUTE else None
            bestell_id += 1
            cur.execute("INSERT INTO einkaufsbestellungen VALUES (?,?,?,?,?)",
                        (bestell_id, li, d(tag), d(erwartet), geliefert_str))
            for a in random.sample(arts, random.randint(2, len(arts))):
                if a["tot"] and tag > TOT_AB:
                    continue
                epos_id += 1
                menge = max(10, round(a["wochenverbrauch"] * random.uniform(3, 6)))
                cur.execute("INSERT INTO einkaufspositionen VALUES (?,?,?,?,?)",
                            (epos_id, bestell_id, a["id"], menge, a["ek"]))
            tag += timedelta(days=random.randint(21, 42))

    con.commit()

    # --- Kurzer Check
    for t in ["lieferanten", "artikel", "kunden", "verkaeufe", "verkaufspositionen",
              "einkaufsbestellungen", "einkaufspositionen", "lagerbestand"]:
        n = cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"{t:22s} {n:6d} Zeilen")
    con.close()
    print(f"\nFertig: {DB_PATH}")


if __name__ == "__main__":
    main()

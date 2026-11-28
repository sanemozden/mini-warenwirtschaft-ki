"""E-Mail-Auswertung: macht aus einer Kunden-E-Mail einen Auftragsentwurf.

Ablauf:
  1. MASKIEREN   E-Mail-Adressen, Telefonnummern und bekannte Kontaktpersonen werden ersetzt,
                 BEVOR der Text an die KI geht (Datenschutz / DSGVO).
  2. EXTRAHIEREN Die KI liest den freien Text und liefert strukturierte Daten (JSON):
                 Firma, Wunschtermin, Positionen mit Artikelnummer und Menge.
  3. PRÜFEN      Unser Code gleicht alles mit der Datenbank ab: Gibt es den Artikel? Reicht der
                 Bestand? Welcher Kunde ist gemeint? Was kostet es? Die KI wird NICHT blind geglaubt.
  4. ENTWURF     Ergebnis ist nur ein ENTWURF. Ein Mensch muss ihn prüfen und freigeben.

Test im Terminal:
    python email_agent.py
"""
import json
import os
import re
from datetime import date
from difflib import get_close_matches
from pathlib import Path

import pandas as pd

import agent
import db
import queries as q

LOG_DATEI = Path(__file__).parent / "logs" / "email_log.jsonl"


# ============================================================ 1) MASKIEREN
_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_RE_TELEFON = re.compile(r"(?:\+|\b0)\d[\d /()-]{6,}\d")


def maskiere(text: str) -> str:
    """Ersetzt personenbezogene Daten durch Platzhalter."""
    text = _RE_EMAIL.sub("[E-MAIL]", text)
    text = _RE_TELEFON.sub("[TELEFON]", text)
    # Bekannte Ansprechpartner aus unserer Kundenliste (nur intern gelesen, geht NICHT an die KI)
    namen = db.abfrage("SELECT ansprechpartner FROM kunden")["ansprechpartner"].dropna().unique()
    for name in sorted(namen, key=len, reverse=True):
        text = re.sub(re.escape(name), "[PERSON]", text, flags=re.IGNORECASE)
    return text


# ============================================================ 2) EXTRAHIEREN (KI)
def _system_prompt(katalog: pd.DataFrame) -> str:
    heute = q.stichtag()
    wochentage = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    artikel = "\n".join(f"{r.artikelnr} | {r.bezeichnung}" for r in katalog.itertuples())
    return f"""Du liest Kunden-E-Mails eines Handelsunternehmens und extrahierst Bestelldaten.
Heute ist {wochentage[heute.weekday()]}, der {heute.isoformat()}.

Antworte AUSSCHLIESSLICH mit einem JSON-Objekt, ohne Erklärung und ohne Markdown, in genau dieser Form:
{{
  "ist_bestellung": true oder false,
  "firma": "Firmenname aus der Signatur oder null",
  "wunschtermin": "YYYY-MM-DD oder null",
  "wunschtermin_text": "Originalformulierung zum Termin oder null",
  "positionen": [
    {{"text": "Formulierung des Kunden", "artikelnr": "Nummer aus dem Katalog oder null", "menge": ganze Zahl}}
  ],
  "hinweise": ["Rückfragen, Sonderwünsche, Angebotsanfragen o. Ä. als kurze Sätze"]
}}

Regeln:
- ist_bestellung ist true, wenn der Kunde Waren bestellen oder ein Angebot dafür möchte; sonst false (dann positionen = []).
- Ordne jede gewünschte Ware NUR einer Artikelnummer aus dem Katalog zu. Passt nichts sicher, setze artikelnr auf null. Erfinde keine Nummern.
- Platzhalter wie [PERSON], [E-MAIL], [TELEFON] sind bewusst anonymisiert. Ignoriere sie.
- Relative Termine ("bis Freitag", "nächste Woche") rechne anhand des heutigen Datums in ein konkretes Datum um. Bei "nächste Woche" ohne Tag: null und Originaltext in wunschtermin_text.
- menge ist immer eine positive ganze Zahl. Fehlt sie, nimm 1 und schreibe einen Hinweis.

Artikelkatalog (Nummer | Bezeichnung):
{artikel}"""


def _llm_json(system: str, text: str) -> dict:
    """Schickt den (maskierten) Text an die KI und gibt das JSON als dict zurück."""
    if agent.PROVIDER == "claude":
        import anthropic

        if not os.getenv("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY ist nicht gesetzt.")
        with anthropic.Anthropic() as client:
            r = client.messages.create(
                model=agent.CLAUDE_MODEL,
                max_tokens=1500,
                system=system,
                messages=[{"role": "user", "content": text}],
            )
        roh = "".join(b.text for b in r.content if b.type == "text")
    else:
        from google import genai
        from google.genai import types

        if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            raise RuntimeError("GEMINI_API_KEY ist nicht gesetzt.")

        kandidaten = [
            getattr(agent, "GEMINI_MODEL", None),
            "gemini-2.5-flash",
            "gemini-2.5-flash-lite",
            "gemini-2.0-flash",
        ]
        modelle = []
        for m in kandidaten:
            if m and m not in modelle:
                modelle.append(m)

        r = None
        letzter_fehler = None
        with genai.Client() as client:
            for modell_adi in modelle:
                try:
                    r = client.models.generate_content(
                        model=modell_adi,
                        contents=text,
                        config=types.GenerateContentConfig(
                            system_instruction=system,
                            response_mime_type="application/json",
                        ),
                    )
                    break
                except Exception as e:
                    letzter_fehler = e
                    err_str = str(e)
                    if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                        raise RuntimeError(
                            "Das kostenlose Anfragelimit ist erreicht. Bitte etwa eine Minute warten."
                        ) from e
                    if "503" in err_str or "UNAVAILABLE" in err_str:
                        continue
                    raise

        if r is None:
            raise RuntimeError(
                f"Alle getesteten Gemini-Modelle waren vorübergehend nicht verfügbar: {letzter_fehler}"
            ) from letzter_fehler

        roh = r.text or ""

    roh = re.sub(r"^```(?:json)?\s*|\s*```$", "", roh.strip())
    try:
        return json.loads(roh)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Die KI hat kein gültiges JSON geliefert: {roh[:200]}") from e

# ============================================================ 3) PRÜFEN
def _kunde_finden(firma: str | None) -> tuple[dict | None, list[str]]:
    if not firma:
        return None, ["Keine Firma in der E-Mail erkannt."]
    kunden = db.abfrage("SELECT id, firma, segment, stadt FROM kunden")   # bewusst ohne personenbezogene Spalten
    namen = kunden["firma"].str.lower().tolist()
    treffer = get_close_matches(firma.lower(), namen, n=1, cutoff=0.75)
    if not treffer:
        return None, [f"Firma „{firma}“ ist nicht in der Kundenliste (Neukunde?)."]
    gefunden = kunden[kunden["firma"].str.lower() == treffer[0]]
    if len(gefunden) > 1:
        orte = ", ".join(sorted(gefunden["stadt"]))
        return None, [f"Firma „{gefunden.iloc[0]['firma']}“ ist mehrdeutig ({len(gefunden)} Kunden: {orte}). Bitte Kunde manuell wählen."]
    return gefunden.iloc[0].to_dict(), []


def _positionen_pruefen(roh_positionen: list) -> tuple[pd.DataFrame, list[str]]:
    artikel = db.abfrage("""
        SELECT a.artikelnr, a.bezeichnung, a.verkaufspreis, l.bestand
        FROM artikel a JOIN lagerbestand l ON l.artikel_id = a.id""")
    nach_nr = artikel.set_index("artikelnr")
    bez_klein = {b.lower(): nr for nr, b in zip(artikel["artikelnr"], artikel["bezeichnung"])}
    warnungen, zeilen = [], []

    for p in roh_positionen:
        text = str(p.get("text", "")).strip()
        try:
            menge = int(p.get("menge", 0))
        except (TypeError, ValueError):
            menge = 0
        nr, status = p.get("artikelnr"), "OK"

        if menge <= 0:
            menge, status = 1, "Bitte prüfen (Menge unklar, 1 angenommen)"

        if nr is not None and nr not in nach_nr.index:   # KI hat eine ERFUNDENE Nummer geliefert
            nr = None
            ahnlich = get_close_matches(text.lower(), list(bez_klein), n=1, cutoff=0.6)
            if ahnlich:                                  # Rettungsversuch, aber immer mit Prüfhinweis
                nr, status = bez_klein[ahnlich[0]], "Bitte prüfen (ähnlicher Artikel vermutet)"
        # Hat die KI ehrlich "null" geliefert (nicht im Katalog), raten wir NICHT weiter: Mensch entscheidet.

        if nr is None:
            zeilen.append({"kundentext": text, "artikelnr": None, "bezeichnung": None, "menge": menge,
                           "bestand": None, "einzelpreis": None, "summe": None, "status": "Nicht erkannt"})
            continue

        a = nach_nr.loc[nr]
        if status == "OK" and menge > a["bestand"]:
            status = f"Bestand reicht nicht (nur {int(a['bestand'])} Stück)"
        zeilen.append({"kundentext": text, "artikelnr": nr, "bezeichnung": a["bezeichnung"], "menge": menge,
                       "bestand": int(a["bestand"]), "einzelpreis": float(a["verkaufspreis"]),
                       "summe": round(menge * float(a["verkaufspreis"]), 2), "status": status})

    df = pd.DataFrame(zeilen, columns=["kundentext", "artikelnr", "bezeichnung", "menge", "bestand",
                                       "einzelpreis", "summe", "status"])
    if not df.empty and (df["status"] != "OK").any():
        warnungen.append(f"{int((df['status'] != 'OK').sum())} Position(en) brauchen eine manuelle Prüfung.")
    return df, warnungen


def verarbeite(daten: dict, maskierter_text: str = "") -> dict:
    """Wandelt das JSON der KI in einen geprüften Auftragsentwurf um."""
    ist_bestellung = bool(daten.get("ist_bestellung"))
    kunde, warn_kunde = _kunde_finden(daten.get("firma")) if ist_bestellung else (None, [])
    df, warn_pos = _positionen_pruefen(daten.get("positionen") or []) if ist_bestellung else (pd.DataFrame(), [])

    termin = None
    if daten.get("wunschtermin"):
        try:
            termin = date.fromisoformat(str(daten["wunschtermin"]))
        except ValueError:
            pass
    if termin and termin < q.stichtag():
        warn_pos.append(f"Wunschtermin {termin.strftime('%d.%m.%Y')} liegt in der Vergangenheit.")

    return {
        "ist_bestellung": ist_bestellung,
        "firma_erkannt": daten.get("firma"),
        "kunde": kunde,
        "wunschtermin": termin,
        "wunschtermin_text": daten.get("wunschtermin_text"),
        "positionen": df,
        "summe": float(df["summe"].sum()) if not df.empty else 0.0,
        "hinweise": [str(h) for h in (daten.get("hinweise") or [])],
        "warnungen": warn_kunde + warn_pos,
        "maskierter_text": maskierter_text,
    }


# ============================================================ GESAMTABLAUF
def extrahiere(email_text: str, llm=None) -> dict:
    """Komplettablauf. 'llm' kann für Tests durch eine eigene Funktion ersetzt werden."""
    katalog = db.abfrage("SELECT artikelnr, bezeichnung FROM artikel ORDER BY artikelnr")
    maskiert = maskiere(email_text)
    daten = (llm or _llm_json)(_system_prompt(katalog), maskiert)
    ergebnis = verarbeite(daten, maskiert)
    _protokolliere(ergebnis)
    return ergebnis


def _protokolliere(erg: dict) -> None:
    """Protokoll OHNE Originaltext: nur der maskierte Text wird gespeichert."""
    LOG_DATEI.parent.mkdir(exist_ok=True)
    eintrag = {"zeit": pd.Timestamp.now().isoformat(timespec="seconds"),
               "maskierter_text": erg["maskierter_text"], "ist_bestellung": erg["ist_bestellung"],
               "firma_erkannt": erg["firma_erkannt"], "positionen": len(erg["positionen"]),
               "warnungen": erg["warnungen"]}
    with LOG_DATEI.open("a", encoding="utf-8") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    from beispiel_emails import BEISPIELE

    for titel, mail in BEISPIELE.items():
        print("=" * 70, f"\n{titel}\n" + "-" * 70)
        e = extrahiere(mail)
        print("Bestellung:", e["ist_bestellung"], "| Firma:", e["firma_erkannt"], "| Kunde:", e["kunde"])
        print("Wunschtermin:", e["wunschtermin"] or e["wunschtermin_text"])
        if not e["positionen"].empty:
            print(e["positionen"].to_string(index=False))
            print(f"Summe: {e['summe']:.2f} EUR")
        for w in e["warnungen"]:
            print("WARNUNG:", w)
        for h in e["hinweise"]:
            print("Hinweis:", h)

"""KI-Assistent: beantwortet Fragen zur Warenwirtschaft in natürlicher Sprache.

So funktioniert es:
  1. Die Frage geht an Claude, zusammen mit dem Datenmodell und zwei "Werkzeugen" (Tools).
  2. Claude entscheidet selbst, welches Werkzeug es braucht, und schreibt z. B. eine SQL-Abfrage.
  3. WIR prüfen die Abfrage (nur lesen, keine personenbezogenen Daten) und führen sie aus.
  4. Das Ergebnis geht zurück an Claude, das daraus eine Antwort auf Deutsch formuliert.

Wichtig: Das Sprachmodell greift NIE direkt auf die Datenbank zu. Alles läuft über unseren Code.
Das Modell ist austauschbar: Gemini (kostenlos, Standard) oder Claude (LLM_PROVIDER=claude).

Test im Terminal:
    python agent.py "Welche Artikel sind in 2 Wochen ausverkauft?"
"""
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import db
import queries as q

PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()      # "gemini" (kostenlos) oder "claude"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
CLAUDE_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
MAX_SCHRITTE = 6          # Sicherheitsgrenze für die Tool-Schleife
MAX_ZEILEN = 50           # so viele Ergebniszeilen sieht Claude höchstens
LOG_DATEI = Path(__file__).parent / "logs" / "agent_log.jsonl"
SCHEMA = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")


# ============================================================ SICHERHEIT
class UnsichereAbfrage(ValueError):
    """Die SQL-Abfrage verstößt gegen unsere Regeln."""


_VERBOTEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|merge|exec|execute|grant|revoke|"
    r"attach|detach|pragma|into|openrowset|openquery|xp_\w+|sp_\w+|waitfor|shutdown)\b",
    re.IGNORECASE,
)
_PERSOENLICH = re.compile(r"\b(ansprechpartner|email)\b", re.IGNORECASE)
_SELECT_STERN = re.compile(r"(select|distinct|,)\s*(top\s*\(?\d+\)?\s+)?(\w+\.)?\*\s*(,|from\b)", re.IGNORECASE)


def pruefe_sql(sql: str) -> str:
    """Lässt nur harmlose, lesende Abfragen durch. Gibt die bereinigte Abfrage zurück."""
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsichereAbfrage("Leere Abfrage.")
    if ";" in sql:
        raise UnsichereAbfrage("Nur eine einzelne Abfrage erlaubt (kein Semikolon).")
    if "--" in sql or "/*" in sql:
        raise UnsichereAbfrage("Kommentare sind nicht erlaubt.")
    if not re.match(r"^(select|with)\b", sql, re.IGNORECASE):
        raise UnsichereAbfrage("Nur SELECT-Abfragen sind erlaubt.")
    if _VERBOTEN.search(sql):
        raise UnsichereAbfrage("Die Abfrage enthält nicht erlaubte Schlüsselwörter (nur lesen!).")
    if _PERSOENLICH.search(sql):
        raise UnsichereAbfrage("Personenbezogene Spalten (Ansprechpartner, E-Mail) sind aus Datenschutzgründen gesperrt.")
    if _SELECT_STERN.search(sql):
        raise UnsichereAbfrage("Bitte Spalten einzeln nennen, kein SELECT * (Datenschutz).")
    return sql


# ============================================================ WERKZEUGE
def tool_sql_abfrage(sql: str) -> str:
    sauber = pruefe_sql(sql)
    df = db.abfrage(sauber)
    hinweis = f"\n(Nur die ersten {MAX_ZEILEN} von {len(df)} Zeilen gezeigt)" if len(df) > MAX_ZEILEN else ""
    if df.empty:
        return "Die Abfrage lieferte keine Zeilen."
    return df.head(MAX_ZEILEN).round(2).to_csv(index=False) + hinweis


def tool_reichweite(max_tage: int) -> str:
    df = q.lagerstatus()
    df = df[df["reichweite_tage"].notna() & (df["reichweite_tage"] <= max_tage)]
    if df.empty:
        return f"Kein Artikel hat eine Reichweite von höchstens {max_tage} Tagen."
    spalten = ["artikelnr", "bezeichnung", "lieferant", "bestand", "reichweite_tage",
               "offen", "lieferzeit_tage", "status"]
    return df.sort_values("reichweite_tage")[spalten].round(1).to_csv(index=False)


TOOLS = [
    {
        "name": "sql_abfrage",
        "description": (
            "Führt eine lesende SQL-Abfrage (nur SELECT) auf der Warenwirtschafts-Datenbank aus "
            "und gibt das Ergebnis als CSV zurück. Für freie Auswertungen zu Umsatz, Kunden, "
            "Artikeln, Einkauf, Lieferanten. Personenbezogene Spalten sind gesperrt."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"sql": {"type": "string", "description": "Eine einzelne SELECT-Abfrage."}},
            "required": ["sql"],
        },
    },
    {
        "name": "reichweite_abfragen",
        "description": (
            "Liefert alle Artikel, deren Lagerbestand voraussichtlich in höchstens 'max_tage' Tagen "
            "aufgebraucht ist (Basis: Durchschnittsverbrauch der letzten 90 Tage), inkl. Lieferzeit "
            "und offener Bestellmenge. Nutze das für Fragen wie 'Was ist bald ausverkauft?'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"max_tage": {"type": "integer", "description": "Maximale Reichweite in Tagen."}},
            "required": ["max_tage"],
        },
    },
]


def fuehre_tool_aus(name: str, args: dict) -> str:
    if name == "sql_abfrage":
        return tool_sql_abfrage(args["sql"])
    if name == "reichweite_abfragen":
        return tool_reichweite(int(args["max_tage"]))
    raise ValueError(f"Unbekanntes Werkzeug: {name}")


# ============================================================ SYSTEM-PROMPT
def baue_system_prompt() -> str:
    heute = q.stichtag().isoformat()
    if db.BACKEND == "sqlite":
        dialekt = "SQLite (Zeilen begrenzen mit LIMIT n; Datumsrechnung z. B. date('%s','-30 days'))" % heute
    else:
        dialekt = ("Microsoft SQL Server / T-SQL (Zeilen begrenzen mit TOP n, NICHT LIMIT; "
                   "Datumsrechnung z. B. DATEADD(day, -30, '%s'))" % heute)
    return f"""Du bist der interne Daten-Assistent eines Handelsunternehmens für Büro- und Elektronikzubehör.
Deine Kollegen aus Einkauf, Lager und Vertrieb stellen dir Fragen zu Umsatz, Bestand und Lieferanten.

Regeln:
- Antworte immer auf Deutsch, kurz und konkret, ohne Fachjargon. Nenne bei Zahlen die Einheit (Stück, €, Tage).
- Nutze für jede Frage zu Daten zuerst ein Werkzeug. Erfinde niemals Zahlen.
- Das heutige Datum im System ist der Stichtag {heute}. Verwende dieses Datum, nicht das Kalenderdatum.
- SQL-Dialekt: {dialekt}.
- Umsatz = SUM(menge * einzelpreis) aus verkaufspositionen, nur Verkäufe mit status = 'geliefert'.
- Personenbezogene Daten (Ansprechpartner, E-Mail) darfst du weder abfragen noch ausgeben. Frage stattdessen nach Firma, Stadt oder Segment.
- Wenn eine Abfrage einen Fehler meldet, korrigiere sie und versuche es erneut.
- Wenn die Daten eine Frage nicht beantworten können, sage das offen.

Datenmodell:
{SCHEMA}"""


# ============================================================ PROTOKOLL
def protokolliere(frage: str, aufrufe: list, antwort: str) -> None:
    """Jede Anfrage wird mit den ausgeführten Abfragen protokolliert (Nachvollziehbarkeit)."""
    LOG_DATEI.parent.mkdir(exist_ok=True)
    eintrag = {"zeit": datetime.now().isoformat(timespec="seconds"), "frage": frage,
               "tool_aufrufe": aufrufe, "antwort": antwort}
    with LOG_DATEI.open("a", encoding="utf-8") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")


# ============================================================ AGENT
def _tool_sicher(name: str, args: dict, aufrufe: list) -> tuple[str, bool]:
    """Führt ein Werkzeug aus. Fehler gehen als Text ans Modell zurück, damit es korrigieren kann."""
    try:
        ergebnis, fehler = fuehre_tool_aus(name, args), False
    except Exception as e:
        ergebnis, fehler = f"Fehler: {e}", True
    aufrufe.append({"tool": name, "eingabe": args, "ergebnis": ergebnis[:2000], "fehler": fehler})
    return ergebnis, fehler


def _lauf_gemini(frage, verlauf, system, aufrufe, client=None) -> str:
    from google.genai import types

    if client is None:
        from google import genai
        if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            raise RuntimeError("GEMINI_API_KEY ist nicht gesetzt (siehe Anleitung).")
        client = genai.Client()

    deklarationen = [{"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}
                     for t in TOOLS]
    config = types.GenerateContentConfig(
        system_instruction=system,
        tools=[types.Tool(function_declarations=deklarationen)],
        # Wir steuern die Tool-Schleife selbst, damit unsere Sicherheitsprüfung immer greift.
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    inhalte = [
        types.Content(role="model" if m["role"] == "assistant" else "user",
                      parts=[types.Part(text=m["content"])])
        for m in (verlauf or [])
    ]
    inhalte.append(types.Content(role="user", parts=[types.Part(text=frage)]))

    antwort = ""
    for _ in range(MAX_SCHRITTE):
        resp = client.models.generate_content(model=GEMINI_MODEL, contents=inhalte, config=config)
        antwort_inhalt = resp.candidates[0].content
        inhalte.append(antwort_inhalt)          # unverändert anhängen (enthält ggf. interne Denk-Signaturen)
        teile = antwort_inhalt.parts or []
        antwort = "".join(p.text for p in teile if p.text and not getattr(p, "thought", False)).strip()

        aufrufe_des_modells = [p.function_call for p in teile if p.function_call]
        if not aufrufe_des_modells:
            return antwort

        rueckgaben = []
        for fc in aufrufe_des_modells:
            ergebnis, fehler = _tool_sicher(fc.name, dict(fc.args or {}), aufrufe)
            rueckgaben.append(types.Part.from_function_response(
                name=fc.name, response={"error": ergebnis} if fehler else {"result": ergebnis}))
        inhalte.append(types.Content(role="user", parts=rueckgaben))
    return antwort or "Die Frage war zu komplex, bitte formuliere sie genauer."


def _lauf_claude(frage, verlauf, system, aufrufe, client=None) -> str:
    if client is None:
        import anthropic
        if not os.getenv("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY ist nicht gesetzt.")
        client = anthropic.Anthropic()

    nachrichten = list(verlauf or []) + [{"role": "user", "content": frage}]
    antwort = ""
    for _ in range(MAX_SCHRITTE):
        resp = client.messages.create(
            model=CLAUDE_MODEL, max_tokens=1500, system=system, tools=TOOLS, messages=nachrichten
        )
        nachrichten.append({"role": "assistant", "content": resp.content})
        antwort = "".join(b.text for b in resp.content if b.type == "text").strip()
        if resp.stop_reason != "tool_use":
            return antwort

        ergebnisse = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            ergebnis, fehler = _tool_sicher(block.name, block.input, aufrufe)
            ergebnisse.append({"type": "tool_result", "tool_use_id": block.id,
                               "content": ergebnis, "is_error": fehler})
        nachrichten.append({"role": "user", "content": ergebnisse})
    return antwort or "Die Frage war zu komplex, bitte formuliere sie genauer."


def frage_stellen(frage: str, verlauf: list | None = None, client=None) -> dict:
    """Beantwortet eine Frage. 'verlauf' = frühere Nachrichten als [{"role":..., "content": "text"}].

    Rückgabe: {"antwort": str, "aufrufe": [{"tool":..., "eingabe":..., "ergebnis":..., "fehler":bool}]}
    """
    system = baue_system_prompt()
    aufrufe: list = []
    lauf = _lauf_claude if PROVIDER == "claude" else _lauf_gemini
    try:
        antwort = lauf(frage, verlauf, system, aufrufe, client)
    except RuntimeError:
        raise
    except Exception as e:
        if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
            raise RuntimeError("Das kostenlose Anfragelimit ist erreicht. Bitte etwa eine Minute warten.") from e
        raise

    protokolliere(frage, aufrufe, antwort)
    return {"antwort": antwort, "aufrufe": aufrufe}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit('Aufruf: python agent.py "Deine Frage"')
    print(f"(Modell-Anbieter: {PROVIDER})")
    ergebnis = frage_stellen(" ".join(sys.argv[1:]))
    for a in ergebnis["aufrufe"]:
        print(f"[Werkzeug: {a['tool']}] {a['eingabe']}")
    print("\n" + ergebnis["antwort"])

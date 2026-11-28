"""Streamlit-Dashboard: Vertrieb, Einkauf & Lager, Lieferanten.

Start:  streamlit run app.py
"""
from datetime import timedelta

import plotly.express as px
import streamlit as st

import agent
import email_agent
import queries as q
from beispiel_emails import BEISPIELE

st.set_page_config(page_title="Warenwirtschaft Dashboard", layout="wide")


# ----------------------------------------------------------------- Hilfsfunktionen
@st.cache_data(ttl=300)
def laden(funktion: str, *args):
    """Ruft eine Funktion aus queries.py auf und merkt sich das Ergebnis 5 Minuten."""
    return getattr(q, funktion)(*args)


def eur(x: float) -> str:
    return f"{x:,.0f} €".replace(",", ".")


def csv_download(df, dateiname: str, label: str = "Als CSV herunterladen"):
    # Semikolon + BOM, damit Excel in Deutschland die Datei direkt richtig öffnet
    csv = df.to_csv(index=False, sep=";", decimal=",", encoding="utf-8-sig")
    st.download_button(label, csv, file_name=dateiname, mime="text/csv")


SPALTEN = {
    "status": "Status", "artikelnr": "Artikelnr.", "bezeichnung": "Bezeichnung", "lieferant": "Lieferant",
    "bestand": "Bestand", "mindestbestand": "Mindestbestand", "reichweite_tage": "Reichweite (Tage)",
    "offen": "Offen bestellt", "lieferzeit_tage": "Lieferzeit (Tage)", "bestellvorschlag": "Bestellvorschlag (Stk.)",
    "geschaetzte_kosten": "Gesch. Kosten (€)", "kategorie": "Kategorie", "letzter_verkauf": "Letzter Verkauf",
    "tage_ohne_verkauf": "Tage ohne Verkauf", "lagerwert": "Lagerwert (€)", "firma": "Firma",
    "segment": "Segment", "stadt": "Stadt", "auftraege": "Aufträge", "umsatz": "Umsatz (€)",
    "land": "Land", "bestellungen": "Bestellungen", "puenktlich_pct": "Pünktlich (%)",
    "verspaetung_schnitt": "Ø Verspätung (Tage)", "verspaetung_max": "Max. Verspätung (Tage)",
}


def tabelle(df):
    st.dataframe(df.rename(columns=SPALTEN), use_container_width=True, hide_index=True)


# ----------------------------------------------------------------- Sidebar
heute = laden("stichtag")
st.sidebar.title("Filter")
zeitraum = st.sidebar.date_input(
    "Zeitraum", value=(heute - timedelta(days=364), heute), max_value=heute
)
if len(zeitraum) != 2:
    st.info("Bitte Start- und Enddatum wählen.")
    st.stop()
von, bis = zeitraum
st.sidebar.caption(f"Datenstand: {heute.strftime('%d.%m.%Y')}")

st.title("Warenwirtschaft Dashboard")
tab_vertrieb, tab_lager, tab_lieferanten, tab_ki, tab_mail = st.tabs(
    ["Vertrieb", "Einkauf & Lager", "Lieferanten", "KI-Assistent", "E-Mail → Auftrag"]
)

# ----------------------------------------------------------------- Vertrieb
with tab_vertrieb:
    k = laden("kpis", von, bis)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Umsatz", eur(k["umsatz"]))
    c2.metric("Aufträge", f"{k['auftraege']:,}".replace(",", "."))
    c3.metric("Ø Warenkorb", eur(k["warenkorb"]))
    c4.metric("Rohertragsmarge", f"{k['marge'] * 100:.1f} %".replace(".", ","))

    monat = laden("umsatz_pro_monat", von, bis)
    fig = px.bar(monat, x="monat", y="umsatz", title="Umsatz pro Monat",
                 labels={"monat": "Monat", "umsatz": "Umsatz (€)"})
    st.plotly_chart(fig, use_container_width=True)

    links, rechts = st.columns(2)
    with links:
        kat = laden("umsatz_pro_kategorie", von, bis)
        fig = px.bar(kat, x="umsatz", y="kategorie", orientation="h", title="Umsatz nach Kategorie",
                     labels={"umsatz": "Umsatz (€)", "kategorie": ""})
        fig.update_yaxes(autorange="reversed")
        st.plotly_chart(fig, use_container_width=True)
    with rechts:
        st.subheader("Top 10 Kunden")
        tabelle(laden("top_kunden", von, bis, 10).round({"umsatz": 0}))

# ----------------------------------------------------------------- Einkauf & Lager
with tab_lager:
    status = laden("lagerstatus")
    tage = st.slider("Ladenhüter: Tage ohne Verkauf", 60, 365, 150, step=10)
    lh = laden("ladenhueter", tage)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Kritisch (unter Mindestbestand)", int((status["status"] == "Kritisch").sum()))
    c2.metric("Bald bestellen", int((status["status"] == "Bald bestellen").sum()))
    c3.metric("Ladenhüter", len(lh))
    c4.metric("Gebundenes Kapital (Ladenhüter)", eur(lh["lagerwert"].sum()))

    st.subheader("Bestellvorschlag")
    st.caption(
        f"Basis: Ø Verbrauch der letzten {q.VERBRAUCHS_TAGE} Tage. Zielbestand = Verbrauch während der Lieferzeit "
        f"+ {q.ZIEL_REICHWEITE_TAGE} Tage Reichweite, abzüglich Bestand und bereits offener Bestellungen."
    )
    bv = laden("bestellvorschlag")
    if bv.empty:
        st.success("Aktuell ist keine Bestellung nötig.")
    else:
        tabelle(bv.round({"reichweite_tage": 1, "geschaetzte_kosten": 2}))
        st.write(f"**Geschätztes Bestellvolumen:** {eur(bv['geschaetzte_kosten'].sum())}")
        csv_download(bv.rename(columns=SPALTEN), "bestellvorschlag.csv")

    st.subheader("Ladenhüter")
    if lh.empty:
        st.success("Keine Ladenhüter in diesem Zeitraum.")
    else:
        tabelle(lh.assign(letzter_verkauf=lh["letzter_verkauf"].dt.strftime("%d.%m.%Y")).round({"lagerwert": 0}))
        csv_download(lh.rename(columns=SPALTEN), "ladenhueter.csv")

# ----------------------------------------------------------------- Lieferanten
with tab_lieferanten:
    lp = laden("lieferanten_performance")
    fig = px.bar(lp, x="puenktlich_pct", y="lieferant", orientation="h",
                 title="Liefertreue: Anteil pünktlicher Lieferungen",
                 labels={"puenktlich_pct": "Pünktlich (%)", "lieferant": ""}, range_x=[0, 100])
    st.plotly_chart(fig, use_container_width=True)
    tabelle(lp)
    schlechtester = lp.iloc[0]
    st.warning(
        f"Auffällig: {schlechtester['lieferant']} liefert nur zu {schlechtester['puenktlich_pct']:.0f} % pünktlich "
        f"(Ø Verspätung {schlechtester['verspaetung_schnitt']:.1f} Tage)."
    )

# ----------------------------------------------------------------- KI-Assistent
with tab_ki:
    st.caption(
        "Frage in normaler Sprache, z. B. „Welche Artikel sind in 2 Wochen ausverkauft?“ oder "
        "„Welche 5 Kunden haben im Oktober den meisten Umsatz gebracht?“. "
        "Personenbezogene Daten (Ansprechpartner, E-Mail) sind für den Assistenten gesperrt."
    )
    if "chat" not in st.session_state:
        st.session_state.chat = []

    for m in st.session_state.chat:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m.get("aufrufe"):
                with st.expander("Ausgeführte Abfragen"):
                    for a in m["aufrufe"]:
                        st.code(a["eingabe"].get("sql", str(a["eingabe"])), language="sql")
                        if a["fehler"]:
                            st.caption(f"Abgelehnt: {a['ergebnis']}")

    frage = st.chat_input("Frage stellen ...")
    if frage:
        with st.chat_message("user"):
            st.markdown(frage)
        verlauf = [{"role": m["role"], "content": m["content"]} for m in st.session_state.chat[-6:]]
        with st.chat_message("assistant"):
            try:
                with st.spinner("Ich schaue in den Daten nach ..."):
                    erg = agent.frage_stellen(frage, verlauf)
                st.markdown(erg["antwort"])
                st.session_state.chat += [
                    {"role": "user", "content": frage},
                    {"role": "assistant", "content": erg["antwort"], "aufrufe": erg["aufrufe"]},
                ]
            except Exception as e:
                st.error(f"Der Assistent ist gerade nicht erreichbar: {e}")

# ----------------------------------------------------------------- E-Mail → Auftrag
with tab_mail:
    st.caption(
        "Kunden-E-Mail einfügen: Die KI erstellt daraus einen Auftragsentwurf. Vorher werden E-Mail-Adressen, "
        "Telefonnummern und bekannte Ansprechpartner maskiert. Das Ergebnis ist nur ein Entwurf und "
        "muss von einem Mitarbeiter geprüft werden."
    )
    wahl = st.selectbox("Beispiel laden", ["(eigene E-Mail einfügen)"] + list(BEISPIELE))
    mail_text = st.text_area("E-Mail-Text", value=BEISPIELE.get(wahl, ""), height=260)

    if st.button("E-Mail auswerten", type="primary", disabled=not mail_text.strip()):
        try:
            with st.spinner("Ich lese die E-Mail ..."):
                st.session_state["mail_ergebnis"] = email_agent.extrahiere(mail_text)
        except Exception as e:
            st.session_state.pop("mail_ergebnis", None)
            st.error(f"Auswertung nicht möglich: {e}")

    erg = st.session_state.get("mail_ergebnis")
    if erg:
        if not erg["ist_bestellung"]:
            st.info("Das ist keine Bestellung oder Anfrage. Es wurde kein Auftragsentwurf erstellt.")
        else:
            c1, c2, c3 = st.columns(3)
            k = erg["kunde"]
            c1.metric("Kunde", k["firma"] if k else "nicht eindeutig")
            c2.metric("Wunschtermin",
                      erg["wunschtermin"].strftime("%d.%m.%Y") if erg["wunschtermin"]
                      else (erg["wunschtermin_text"] or "–"))
            c3.metric("Summe (netto)", eur(erg["summe"]))

            for w in erg["warnungen"]:
                st.warning(w)
            for h in erg["hinweise"]:
                st.info(f"Hinweis des Kunden: {h}")

            if not erg["positionen"].empty:
                anzeige = erg["positionen"].rename(columns={
                    "kundentext": "Kundentext", "artikelnr": "Artikelnr.", "bezeichnung": "Artikel",
                    "menge": "Menge", "bestand": "Bestand", "einzelpreis": "Einzelpreis (€)",
                    "summe": "Summe (€)", "status": "Status"})
                st.dataframe(anzeige, use_container_width=True, hide_index=True)
                csv_download(anzeige, "auftragsentwurf.csv", "Entwurf als CSV herunterladen")

        with st.expander("Maskierter Text, der an die KI gesendet wurde"):
            st.text(erg["maskierter_text"])

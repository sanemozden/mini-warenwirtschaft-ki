"""Beispiel-E-Mails (erfunden) zum Testen der E-Mail-Auswertung.

Die Firmen- und Personennamen stammen aus den Fake-Daten (generate_data.py).
"""

BEISPIELE = {
    "1) Normale Bestellung": """Betreff: Bestellung Büromaterial

Guten Tag,

wir möchten gern nachbestellen:
- 20x USB-C Ladegerät 65W
- 10 Stück Ordner A4 breit
- 2x Webcam Full-HD

Lieferung bitte bis zum 10.12.2026.

Freundliche Grüße
Thomas Koch
Ruhr Kanzlei
thomas.koch@ruhr-kanzlei.de
Tel. 0203 / 555 1234""",

    "2) Umgangssprache, Bestand knapp": """Betreff: brauchen dringend Zeug

Hi zusammen,

bei uns ist alles leer. Schickt uns bitte 40 HDMI Kabel (die 2 Meter), dazu noch 12 Notizblöcke
und eine externe SSD mit 1 TB. Muss nächste Woche da sein!

Danke und Gruß,
Petra Wagner (Klar Agentur)
p.wagner@klar-agentur.de""",

    "3) Mehrdeutige Firma + unbekannter Artikel": """Betreff: Anfrage

Hallo,

für das Phoenix Systemhaus bräuchten wir 15 USB-C Kabel 1m sowie 3 Beamer (Full-HD, möglichst lichtstark).
Könnt ihr uns dafür ein Angebot machen? Bitte auch die Lieferzeit nennen.

Viele Grüße
Petra Klein
0171 9876543""",

    "4) Keine Bestellung": """Betreff: Rechnung 2026-1187

Guten Tag,

können Sie mir bitte eine Kopie der Rechnung vom letzten Monat schicken? Wir finden sie leider nicht mehr.

Danke!
Daniel Klein, Hansa Kanzlei""",
}

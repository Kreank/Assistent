#!/usr/bin/env python3
"""Prueft die Paketerkennung (sarvis/werkzeuge/pakete.py) mit erfundenen Mails.

Alle Mails hier sind ausgedacht: Haendler, Waren und Sendungsnummern
sind Platzhalter mit gueltiger FORM, keine echten Sendungen. Die
Gegenbeispiele (Gutschein-Newsletter, Apotheke "zur Abholung bereit",
Hosting-"Paket", Jobmail mit "Amazon", App-Beleg) sind den Fehlgriffen
nachgebaut, die in echten Postfaechern vorkommen -- anonymisiert.

Geprueft wird:
  1. Erkennung je Mail (Dienst, Stand, Haendler, Ware, Tag, Zeitfenster)
  2. Gegenbeispiele werden NICHT als Paket erkannt
  3. Haendlermail + Dienstmail mit derselben Nummer = ein Paket
  4. Meldungen: erster Lauf still, danach je Paket und Ereignis genau einmal
  5. ueberblick_zeilen() und das Werkzeug: Klartext, keine Nummern,
     keine Bezeichner mit Unterstrich

Kein Netz, keine Postfaecher, kein Push. Aufruf im Container:
    docker exec -i -u 1000 -w <arbeitskopie> sarvis python einsatz/pakete_pruefen.py
"""
import asyncio
import re
import shutil
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sarvis.werkzeuge import pakete  # noqa: E402

FEHLER: list[str] = []


def pruefe(bedingung: bool, was: str) -> None:
    print(("  ok    " if bedingung else "  FEHLT ") + was)
    if not bedingung:
        FEHLER.append(was)


JETZT = time.time()
HEUTE = date.today()


def vor(stunden: float) -> float:
    return JETZT - stunden * 3600


def tag_text(d: date) -> str:
    return f"{pakete.WOCHENTAGE[d.weekday()]}, {d.day}. {pakete.MONATE[d.month - 1]}"


IN_ZWEI = HEUTE + timedelta(days=2)
IN_VIER = HEUTE + timedelta(days=4)

# --- Erfundene Versandmails ---------------------------------------------------

HAENDLER_VERSANDT = {
    "kennung": "t:1", "konto": "outlook", "zeit": vor(30),
    "absender": "Musterladen <versand@musterladen.example>",
    "betreff": "Ihre Bestellung wurde versandt",
    "text": "<html><head><style>p{}</style></head><body><p>Hallo,</p>"
            "<p>gute Nachrichten: Ihre Bestellung ist auf dem Weg zu Ihnen.</p>"
            "<table><tr><td>Artikel:</td><td>Akkuschrauber 18V Set, grün</td></tr></table>"
            "<p>Versand mit DHL. Sendungsnummer: 00340434161234567890</p>"
            "<p>Bestellnummer: MU-4711</p></body></html>",
    "html": True,
}
DHL_HEUTE = {
    "kennung": "t:2", "konto": "gmail", "zeit": vor(1),
    "absender": "DHL Paket <noreply@dhl.de>",
    "betreff": "Ihre DHL Sendung kommt heute",
    "text": "Hallo, Ihre Sendung von Musterladen ist heute in der Zustellung.\n"
            "Voraussichtliches Zeitfenster: zwischen 10:00 und 13:00 Uhr.\n"
            "Sendungsnummer: 00340434161234567890\n"
            "Falls Sie nicht zu Hause sind, bringen wir Ihr Paket in eine Filiale.\n"
            "Packstation finden | Filiale finden | Hilfe",
    "links": ["https://www.dhl.de/de/privatkunden/pakete-empfangen/verfolgen.html"
              "?piececode=00340434161234567890"],
}
AMAZON = {
    "kennung": "t:3", "konto": "gmail", "zeit": vor(5),
    "absender": "Amazon.de <versandbestaetigung@amazon.de>",
    "betreff": "Versandt: „Testkabel USB-C 2 m schwarz…“ und 1 weiterer Artikel",
    "text": f"Ihr Paket ist unterwegs.\nZustellung: {tag_text(IN_ZWEI)}\n"
            "Bestellnummer 305-1234567-7654321\nSendung verfolgen",
}
HERMES_NACHBAR = {
    "kennung": "t:4", "konto": "outlook", "zeit": vor(2),
    "absender": "Hermes <noreply@paket.hermesworld.com>",
    "betreff": "Ihre Hermes Sendung wurde zugestellt",
    "text": "Ihre Sendung von Beispiel Mode wurde beim Nachbarn abgegeben.\n"
            "Sendungsnummer: H1002345678901234567",
}
DPD_SHOP = {
    "kennung": "t:5", "konto": "gmail", "zeit": vor(3),
    "absender": "DPD <noreply@dpd.de>",
    "betreff": "Ihr Paket wartet auf Sie",
    "text": "Ihr Paket von Fantasieshop liegt ab sofort zur Abholung bereit "
            "im DPD Pickup Paketshop.\nPaketnummer: 01234567891234",
}
GLS_DATUM = {
    "kennung": "t:6", "konto": "outlook", "zeit": vor(20),
    "absender": "GLS <noreply@gls-pakete.de>",
    "betreff": "Ihr GLS Paket ist unterwegs",
    "text": f"Ihr Paket ist unterwegs.\nVoraussichtliche Zustellung: "
            f"{IN_VIER:%d.%m.%Y}\nPaketnummer 12345678901",
}
UPS_HEUTE = {
    "kennung": "t:7", "konto": "gmail", "zeit": vor(0.5),
    "absender": "UPS <mcinfo@ups.com>",
    "betreff": "UPS Update: Paket wird heute zugestellt",
    "text": "Geplante Zustellung: Heute\nSendungsnummer 1Z999AA10123456784\n"
            "Versender: Werkzeug Beispiel GmbH",
}

# --- Gegenbeispiele (nachgebaut, anonymisiert) --------------------------------

NEIN = [
    {"kennung": "n:1", "absender": "Essensdienst <newsletter@update.essen.example>",
     "betreff": "Nicht verpassen: Dein 10-€-Gutschein läuft ab*",
     "text": "Deine Lieferung ist nur einen Klick entfernt. Jetzt bestellen!"},
    {"kennung": "n:2", "absender": "Apotheke Muster <no-reply@apotheke.example>",
     "betreff": "Ihre Bestellung #AB-123456 ist zur Abholung bereit",
     "text": "Ihre Bestellung liegt zur Abholung bereit. Bitte bringen Sie Ihr Rezept mit."},
    {"kennung": "n:3", "absender": "Hosting Service <service@hosting.example>",
     "betreff": "Kündigung für Ihr Hosting Paket (Auftrag: 1234567)",
     "text": "Ihr Paket wird zum Monatsende beendet."},
    {"kennung": "n:4", "absender": "Jobportal <jobalerts-noreply@jobs.example>",
     "betreff": "Job bei Amazon Web Services als Entwickler und 4 weitere Jobs",
     "text": "Neue Jobs für dich. Amazon sucht Entwickler."},
    {"kennung": "n:5", "absender": "App-Laden <noreply@apps.example>",
     "betreff": "Beleg für deine Bestellung vom 01.12.2026",
     "text": "Danke für deinen Kauf. Bestellnummer: GPA.1234-5678-9012-34567"},
    {"kennung": "n:6", "absender": "DHL Paket <noreply@dhl.de>",
     "betreff": "Ihre Retoure ist auf dem Weg",
     "text": "Ihre Rücksendung an Musterladen ist unterwegs. Sendungsnummer: 00340434169999999999"},
    {"kennung": "n:7", "absender": "Pizzadienst <info@pizza.example>",
     "betreff": "Deine Bestellung ist unterwegs",
     "text": "Dein Fahrer ist unterwegs und in 20 Minuten bei dir."},
]


def auswerten(mail: dict) -> dict | None:
    m = dict(mail)
    if m.pop("html", False):
        m["text"], m["links"] = pakete.html_zu_text(m["text"])
    m.setdefault("zeit", JETZT)
    m.setdefault("konto", "gmail")
    return pakete.mail_auswerten(m)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="pakete-pruefen-"))
    pakete.DATEI = tmp / "pakete.json"

    print("1. Erkennung je Mail")
    e = auswerten(HAENDLER_VERSANDT)
    pruefe(e is not None and e["stand"] == "unterwegs", "Händlermail: unterwegs")
    pruefe(bool(e) and e["dienst"] == "dhl", "Händlermail: Dienst DHL")
    pruefe(bool(e) and e["haendler"] == "Musterladen", "Händlermail: Händler aus dem Absender")
    pruefe(bool(e) and e["ware"] == "Akkuschrauber 18V Set", "Händlermail: Ware aus der Artikelzeile")
    pruefe(bool(e) and e["nummer"] == "00340434161234567890", "Händlermail: Sendungsnummer")

    e = auswerten(DHL_HEUTE)
    pruefe(e is not None and e["stand"] == "heute", "DHL: heute in Zustellung")
    pruefe(bool(e) and e["haendler"] == "Musterladen", "DHL: Händler aus 'Sendung von …'")
    pruefe(bool(e) and e["zeitfenster"] == "zwischen 10 und 13 Uhr", "DHL: Zeitfenster")
    pruefe(bool(e) and e["erwartet"] == date.fromtimestamp(DHL_HEUTE["zeit"]).isoformat(),
           "DHL: erwartet = Tag der Mail")

    e = auswerten(AMAZON)
    pruefe(e is not None and e["stand"] == "unterwegs", "Amazon: unterwegs")
    pruefe(bool(e) and e["haendler"] == "Amazon", "Amazon: Händler")
    pruefe(bool(e) and e["ware"] == "Testkabel USB-C 2 m schwarz", "Amazon: Ware aus dem Betreff")
    pruefe(bool(e) and e["erwartet"] == IN_ZWEI.isoformat(), "Amazon: Liefertag mit Monatsnamen")
    pruefe(bool(e) and e["bestellnummer"] == "305-1234567-7654321", "Amazon: Bestellnummer")

    e = auswerten(HERMES_NACHBAR)
    pruefe(e is not None and e["stand"] == "zugestellt", "Hermes: zugestellt")
    pruefe(bool(e) and e["dienst"] == "hermes", "Hermes: Dienst")
    pruefe(bool(e) and e["haendler"] == "Beispiel Mode", "Hermes: Händler")

    e = auswerten(DPD_SHOP)
    pruefe(e is not None and e["stand"] == "abholbereit", "DPD: abholbereit")
    pruefe(bool(e) and e["ort"] == "Paketshop", "DPD: Ort Paketshop")
    pruefe(bool(e) and e["nummer"] == "01234567891234", "DPD: Paketnummer mit Stichwort")

    e = auswerten(GLS_DATUM)
    pruefe(e is not None and e["stand"] == "unterwegs", "GLS: unterwegs")
    pruefe(bool(e) and e["erwartet"] == IN_VIER.isoformat(), "GLS: Liefertag als Datum")

    e = auswerten(UPS_HEUTE)
    pruefe(e is not None and e["stand"] == "heute", "UPS: heute")
    pruefe(bool(e) and e["nummer"] == "1Z999AA10123456784", "UPS: 1Z-Nummer")
    pruefe(bool(e) and e["haendler"] == "Werkzeug Beispiel GmbH", "UPS: Versender")

    print("2. Gegenbeispiele")
    for mail in NEIN:
        pruefe(auswerten(mail) is None, f"kein Paket: {mail['betreff'][:50]}")

    print("3. Zusammenführen")
    alle = [HAENDLER_VERSANDT, DHL_HEUTE, AMAZON, HERMES_NACHBAR, DPD_SHOP,
            GLS_DATUM, UPS_HEUTE] + NEIN
    meldungen = [m for m in (auswerten(x) for x in alle) if m]
    z = pakete.laden()
    pakete.zusammenfuehren(z["pakete"], meldungen)
    pruefe(len(z["pakete"]) == 6, f"6 Pakete aus 7 Versandmails (sind {len(z['pakete'])})")
    p = z["pakete"].get("n:00340434161234567890")
    pruefe(bool(p) and p["stand"] == "heute" and p["haendler"] == "Musterladen"
           and p["ware"] == "Akkuschrauber 18V Set",
           "Händler- und DHL-Mail sind ein Paket: Ware vom Händler, Stand von DHL")

    print("4. Meldungen")
    erste = pakete.faellige_meldungen(z, JETZT, erster_lauf=True)
    pruefe(erste == [], "erster Lauf meldet nichts (nur still vermerkt)")
    for q in z["pakete"].values():
        q["gemeldet"] = []
    neu = pakete.faellige_meldungen(z, JETZT)
    titel = sorted(t for t, _ in neu)
    pruefe(titel == sorted(["Paket kommt heute", "Paket kommt heute",
                            "Paket ist da", "Paket zum Abholen"]),
           f"je Ereignis eine Meldung ({titel})")
    pruefe(pakete.faellige_meldungen(z, JETZT) == [], "zweiter Durchgang meldet nichts doppelt")
    # spaeter: DHL meldet zugestellt -> genau eine neue Meldung
    zugestellt = dict(DHL_HEUTE, kennung="t:8", zeit=JETZT + 60,
                      betreff="Ihre DHL Sendung wurde zugestellt",
                      text="Ihre Sendung wurde erfolgreich zugestellt. "
                           "Sendungsnummer: 00340434161234567890")
    pakete.zusammenfuehren(z["pakete"], [auswerten(zugestellt)])
    neu = pakete.faellige_meldungen(z, JETZT + 120)
    pruefe([t for t, _ in neu] == ["Paket ist da"], "Zustellung danach: eine neue Meldung")
    # ein spaeterer "unterwegs"-Satz holt ein zugestelltes Paket nicht zurueck
    pakete.zusammenfuehren(z["pakete"], [dict(auswerten(HAENDLER_VERSANDT), zeit=JETZT + 300)])
    pruefe(z["pakete"]["n:00340434161234567890"]["stand"] == "zugestellt",
           "zugestellt bleibt zugestellt")
    for t, text in neu:
        pruefe("00340" not in text, "Meldungstext ohne Sendungsnummer")

    print("5. Überblick und Werkzeug")
    z = pakete.laden()
    pakete.zusammenfuehren(z["pakete"], [m for m in (auswerten(x) for x in alle) if m])
    z["letzter_abruf"] = time.time()          # Werkzeug soll nicht ins Netz
    pakete.speichern(z)
    zeilen = pakete.ueberblick_zeilen()
    print("     " + "\n     ".join(zeilen))
    pruefe(any(s.startswith("Heute kommt: Akkuschrauber 18V Set von Musterladen (DHL)")
               for s in zeilen), "Überblick: 'Heute kommt: Akkuschrauber … (DHL)'")
    pruefe(any(s.startswith("Zum Abholen:") for s in zeilen), "Überblick: Abholen")
    pruefe(not any("Testkabel" in s for s in zeilen), "Überblick: übermorgen gehört nicht in heute")
    morgen = pakete.ueberblick_zeilen(morgen=True)
    pruefe(not any("Heute" in s for s in morgen), "Abend-Überblick ohne 'Heute kommt'")
    leer_alt = pakete.DATEI
    pakete.DATEI = tmp / "leer.json"
    pruefe(pakete.ueberblick_zeilen() == [], "nichts unterwegs -> leere Liste")
    pakete.DATEI = leer_alt

    werkzeug = pakete.werkzeuge()[0]
    antwort = asyncio.run(werkzeug.handler({}))["content"][0]["text"]
    print("     " + antwort.replace("\n", "\n     "))
    pruefe("Kommt heute" in antwort and "Schon da" in antwort, "Werkzeug: Klartext je Paket")
    pruefe(not re.search(r"\d{10,}|1Z[0-9A-Z]{6}", antwort), "Werkzeug: keine Sendungsnummern ungefragt")
    pruefe(not re.search(r"\b[a-z]+_[a-z_]+\b", antwort), "Werkzeug: keine Bezeichner mit Unterstrich")
    mit = asyncio.run(werkzeug.handler({"nummern": True}))["content"][0]["text"]
    pruefe("1Z999AA10123456784" in mit, "Werkzeug: Nummern auf Nachfrage")
    blatt = pakete._blatt(sorted(z["pakete"].values(), key=pakete._ordnung), HEUTE)
    pruefe("piececode=00340434161234567890" in blatt, "Blatt: Link zur Verfolgungsseite")

    shutil.rmtree(tmp, ignore_errors=True)
    print()
    if FEHLER:
        print(f"{len(FEHLER)} Prüfung(en) fehlgeschlagen.")
        return 1
    print("Alles grün.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

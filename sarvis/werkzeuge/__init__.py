"""Sarvis' Werkzeuge.

Alles laeuft als In-Process-Server: kein Unterprozess, keine Startzeit.
Die 2,4 Sekunden, die externe MCP-Server gekostet haben, entstehen hier
nicht.

Erlaubnisstufen stehen in config.WERKZEUG_STUFEN:
  "still"   laeuft ohne Nachfrage durch
  "umkehrbar"  laeuft ohne Nachfrage, wenn Sascha da ist (hirn.umkehrbar_stufe)
  "fragen"  Sarvis fragt laut nach und wartet auf ja oder nein
  alles Uebrige wird abgelehnt -- nicht aufgezaehlt zu sein heisst nein.
"""
from claude_agent_sdk import create_sdk_mcp_server

from .. import config

from . import (vorschau, auftrag, bericht, dokument, eingang, versand, erinnern, fachdaten,
               finanzen, google, microsoft, lesen, musik, programme,
               projekte, rechnen, rechner, system, telegram, unterwegs, verlauf,
               werkraum, wetter, zeit)

SERVER = "sarvis"

# Alle gebauten Werkzeuge nach Kurzname (seit 07.12.2026). Fuer Wege, die
# dieselbe Wirkung wie per Sprache brauchen, aber ohne das Modell: die
# Handschrift-Karte (sarvis/handschrift.py) traegt Termine, Erinnerungen
# und Aufgaben genau ueber diese Werkzeuge ein -- ein Weg, nicht zwei.
GEBAUT: dict = {}


class Protokoll:
    """Was in diesem Zug schon wirklich passiert ist.

    Hintergrund: Ein Abbruch stoppt nur das Reden. Werkzeuge, die vorher
    gelaufen sind, haben ihre Wirkung schon getan -- und Sarvis wusste
    danach nichts mehr davon. In der Praxis hiess das: Wecker auf 10:13
    gestellt, unterbrochen, "doch auf 10:14" gesagt -- und es klingelte
    zweimal, weil der erste nie erwaehnt wurde.

    Nur Werkzeuge mit bleibender Wirkung landen hier. Ein Blick in die
    Timerliste veraendert nichts und muss nicht nachgetragen werden.
    """

    def __init__(self):
        self.eintraege: list[str] = []

    def merken(self, zusammenfassung: str) -> None:
        self.eintraege.append(zusammenfassung)

    def leeren(self) -> None:
        self.eintraege = []

    def nachtrag(self) -> str:
        """Der Hinweis, der nach einem Abbruch mitgeschickt wird."""
        if not self.eintraege:
            return ""
        liste = "\n".join(f"- {e}" for e in self.eintraege)
        return (
            "[Hinweis: Deine vorige Antwort wurde vom Nutzer unterbrochen. "
            "Folgendes war zu dem Zeitpunkt aber schon ausgeführt und wirkt "
            f"weiter:\n{liste}\n"
            "Berücksichtige das. Wenn der Nutzer seine Anweisung jetzt "
            "korrigiert, ändere oder lösche das Bestehende, statt zusätzlich "
            "etwas Neues anzulegen. Erwähne diesen Hinweis nicht.]"
        )


def bauen(sagen, leuchten=None, melden=None, ohren=None):
    """Baut den Werkzeugserver.

    sagen(text)          -- Sarvis spricht von sich aus (Timer abgelaufen)
    leuchten(name)       -- Werkzeug im Anzeigenkranz aufleuchten lassen
    melden(titel, text)  -- Windows-Benachrichtigung
    ohren                -- das schon geladene Whisper, zum Verschriften
                            fremder Sprachnachrichten. Bewusst
                            durchgereicht und nicht neu geladen: Ein
                            zweites Modell auf derselben Karte waere
                            zwei Gigabyte fuer dieselbe Arbeit.
    """
    protokoll = Protokoll()
    wecker = zeit.Wecker(sagen=sagen, leuchten=leuchten, melden=melden)
    werkstatt = auftrag.Werkstatt(sagen=sagen, melden=melden, leuchten=leuchten)
    alle = (zeit.werkzeuge(wecker, protokoll)
            + erinnern.werkzeuge(protokoll, leuchten)
            + eingang.werkzeuge(protokoll, leuchten)
            + rechnen.werkzeuge(protokoll, leuchten)
            + verlauf.werkzeuge(protokoll, leuchten))
    alle += bericht.werkzeuge(protokoll, leuchten)
    # Blaetter und Dateien -- dieselbe Familie wie die Seite,
    # nur im Gespraech beziehungsweise zum Behalten.
    alle += dokument.werkzeuge(protokoll, leuchten)
    # Der Werkraum (25.11.2026): alles, wofuer Code geschrieben wird, baut der
    # Werkmeister in seiner abgesperrten Box. Sarvis gibt nur Auftraege.
    alle += werkraum.werkzeuge(protokoll, leuchten, sagen, melden)
    # Raumscan (29.11.2026): Grundriss aus der ARCore-Aufnahme, 3D im Werkraum.
    from . import raum as raum_werkzeuge
    alle += raum_werkzeuge.werkzeuge(protokoll, leuchten, sagen, melden)
    # Dateien aufs Handy -- Erzeugtes UND was auf dem Server liegt.
    alle += versand.werkzeuge(protokoll, leuchten)
    alle += projekte.werkzeuge(protokoll, leuchten)
    # Webseiten aus Projekten unter test.tech-artist.de zeigen (13.11.2026).
    alle += vorschau.werkzeuge(protokoll, leuchten)
    alle += programme.werkzeuge(protokoll, leuchten)
    # Die vier Nachschlagewerke. Alle lesen nur, keines braucht einen
    # Zugang -- ausser den zwei Tank-Werkzeugen, die sich in
    # unterwegs.werkzeuge() selbst wegbauen, wenn der Schluessel fehlt.
    alle += wetter.werkzeuge(protokoll, leuchten)
    alle += unterwegs.werkzeuge(protokoll, leuchten)
    alle += lesen.werkzeuge(protokoll, leuchten)
    alle += fachdaten.werkzeuge(protokoll, leuchten)
    # Was auf dem SERVER installiert ist (19.11.2026) -- Bash im
    # Container sieht nur das Image. Liest die Host-Bestandsaufnahme.
    alle += system.werkzeuge(protokoll, leuchten)
    # Was auf dem Rechner des Nutzers geschehen soll, nicht hier.
    alle += rechner.werkzeuge(protokoll, leuchten)
    if config.finanz_schluessel():
        # Ohne Schluessel gaebe es acht Werkzeuge, die nur "kein
        # Zugang" sagen koennen -- das verwirrt mehr, als es nuetzt.
        alle += finanzen.werkzeuge(protokoll, leuchten)
    if config.archiv_schluessel():
        # Archiv (Paperless) seit 03.12.2026: ablegen, suchen, zeigen,
        # Fristen. Nur ansehen + hinzufuegen, nichts aendern/loeschen.
        from . import archiv
        alle += archiv.werkzeuge(protokoll, leuchten)
    # Standort und Kamera (06.12.2026, Fahrplan Etappen 3 und 4).
    from . import kamera as kamera_werkzeuge, standort as standort_werkzeuge
    from .. import standort as standort_kern
    standort_kern.einrichten(sagen=sagen, melden=melden)
    alle += standort_werkzeuge.werkzeuge(protokoll, leuchten)
    alle += kamera_werkzeuge.werkzeuge(protokoll, leuchten)
    # Handy steuern (06.12.2026, Etappe 7): ein Werkzeug, feste Befehle.
    from . import handy_steuern
    alle += handy_steuern.werkzeuge(protokoll, leuchten)
    # Mitteilungen vom Handy (06.12.2026, Etappe 5): lesen, beantworten,
    # Wichtig-Regeln. Haengt auch "Verpasst über Nacht" in den Ueberblick.
    from . import mitteilungen as mitteilungen_werkzeuge
    from .. import mitteilungen as mitteilungen_kern
    mitteilungen_kern.einrichten(sagen=sagen, melden=melden)
    alle += mitteilungen_werkzeuge.werkzeuge(protokoll, leuchten)
    # Live-Dolmetscher (06.12.2026, Etappe 9): an/aus; die Arbeit macht
    # sarvis/dolmetscher.py, am Kopf vorbei.
    from . import dolmetscher as dolmetscher_werkzeug
    alle += dolmetscher_werkzeug.werkzeuge(protokoll, leuchten)
    # Anrufbeantworter (05.12.2026): nur die Notizen lesen.
    from . import telefon as telefon_werkzeuge
    alle += telefon_werkzeuge.werkzeuge(protokoll, leuchten)
    # Kontakte, Anrufen, SMS, Geburtstage (06.12.2026, Etappe 6). Haengt
    # beim Import auch den Abschnitt "Geburtstage" in den Ueberblick.
    from . import kontakte as kontakte_werkzeuge
    alle += kontakte_werkzeuge.werkzeuge(protokoll, leuchten)
    # Gesundheit und Schlaf (06.12.2026, Etappe 11). Haengt beim Import den
    # Schlaf-Satz in den Morgen-Ueberblick; meldet die Bewegungs-Erinnerung.
    from . import gesundheit as gesundheit_werkzeuge
    from .. import gesundheit as gesundheit_kern
    gesundheit_kern.einrichten(sagen=sagen, melden=melden)
    alle += gesundheit_werkzeuge.werkzeuge(protokoll, leuchten)
    # Fotos durchsuchen (06.12.2026, Etappe 10). einrichten() startet den
    # Takt, der nachts (oder bei freier Grafikkarte) die Fotos beschreibt.
    from . import fotos as fotos_werkzeuge
    from .. import fotos as fotos_kern
    fotos_kern.einrichten()
    alle += fotos_werkzeuge.werkzeuge(protokoll, leuchten)
    # Ablage mit Ordnern und Notizen (07.12.2026): "notier dir …" wird eine
    # lesbare Notiz; Suchen, Hinfuehren, Verschieben, Ordner. Den Takt des
    # Einsortierers startet main.laufen() (ablage.starten).
    from . import notizen
    alle += notizen.werkzeuge(protokoll, leuchten)
    alle += auftrag.werkzeuge(werkstatt, protokoll, leuchten)
    # Morgen- und Abend-Ueberblick (06.12.2026): sofort und Zeitplan.
    # Den Takt selbst startet main.laufen() (ueberblick.zeitplan).
    from . import ueberblick
    alle += ueberblick.werkzeuge(protokoll, leuchten, werkstatt)
    # Musik: Ohne Spotify-Zugang baut musik.werkzeuge() nur musik_laeuft und
    # musik_steuern -- die bedienen seit 06.12.2026 (Etappe 8) auch das
    # Handy (jede App ueber die Media Session). Die Spotify-eigenen
    # (abspielen, suchen, Geraete) gibt es weiter nur mit Zugang.
    alle += musik.werkzeuge(protokoll, leuchten)
    if google.bereit():
        alle += google.werkzeuge(protokoll, leuchten)
    if microsoft.bereit():
        # Outlook, Kalender, OneDrive -- nur mit Anmeldung (19.11.2026).
        alle += microsoft.werkzeuge(protokoll, leuchten)
    if google.bereit() or microsoft.bereit():
        # Pakete (06.12.2026): aus den Versandmails beider Postfaecher.
        from . import pakete
        alle += pakete.werkzeuge(protokoll, leuchten)
    if config.telegram_bereit():
        alle += telegram.werkzeuge(protokoll, leuchten, ohren=ohren)
    GEBAUT.clear()
    GEBAUT.update({w.name: w for w in alle})
    server = create_sdk_mcp_server(name=SERVER, version="1.0.0", tools=alle)
    namen = [f"mcp__{SERVER}__{w.name}" for w in alle]
    return server, namen, wecker, protokoll, werkstatt


def unterbrochen_zeile(werkstatt) -> str:
    """Auftraege, die ein Neustart mittendrin erwischt hat.

    Gehoert ins Arbeitsgedaechtnis und nicht in eine Erinnerung: Sarvis
    kann nicht wissen, dass er neu gestartet wurde -- der Arbeiter ist
    einfach weg. Ohne diese Zeile fragt er den Nutzer, was zu tun sei,
    waehrend halbfertige Arbeit auf einem Zweig liegt.
    """
    if werkstatt is None:
        return ""
    offen = werkstatt.unterbrochene()
    if not offen:
        return ""
    teile = []
    for a in offen:
        stand = f" -- {a.stand_text}" if getattr(a, "stand_text", "") else ""
        teile.append(f"Auftrag {a.nummer} ({a.projekt}){stand}")
    return ("[Von einem Neustart unterbrochen und NICHT fertig geworden: "
            + "; ".join(teile)
            + ". Biete an, ihn mit auftrag_fortsetzen dort weiterlaufen zu "
              "lassen, wo er war -- oder den Zweig zu verwerfen. Entscheide "
              "das NICHT selbst.]")


def zustand_zeile(wecker) -> str:
    """Was gerade laeuft, als eine Zeile fuer den Vorspann.

    Arbeitsgedaechtnis statt Erinnerung: Sarvis muss nicht wissen, dass er
    vor drei Zuegen einen Wecker gestellt hat -- er sieht die laufenden bei
    jedem Zuruf. Erinnerung kann truegen, besonders nach einem Abbruch;
    eine Zustandszeile kann es nicht.
    """
    # Ein frisches Foto aus der Handykamera (06.12.2026) -- sonst wuesste
    # Sarvis bei "was ist das?" nicht, dass es eines gibt.
    from .. import kamera
    foto = kamera.zeile()
    offen = wecker.alle()
    if not offen:
        return foto
    from datetime import datetime, timedelta
    jetzt = datetime.now()
    teile = []
    for t in offen:
        faellig = (jetzt + timedelta(seconds=t["rest"])).strftime("%H:%M")
        if t.get("sorte") == "aufgabe":
            # Geplante Aufgaben nur kurz -- der volle Auftragstext gehoert
            # nicht in jeden Vorspann.
            teile.append(f"Geplant {t['nummer']} ({t['was'][:50]}) um {faellig}"
                         + (" pausiert" if t.get("pausiert") else ""))
            continue
        teile.append(
            f"Timer {t['nummer']}"
            + (f" ({t['was']})" if t["was"] else "")
            + f" um {faellig}"
        )
    return "[Läuft gerade: " + "; ".join(teile) + "]" + (" " + foto if foto else "")


def voller_name(kurz: str) -> str:
    return f"mcp__{SERVER}__{kurz}"


def kurzer_name(voll: str) -> str:
    marke = f"mcp__{SERVER}__"
    return voll[len(marke):] if voll.startswith(marke) else voll

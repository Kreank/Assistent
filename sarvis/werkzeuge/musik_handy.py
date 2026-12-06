# -*- coding: utf-8 -*-
"""Musik am Handy -- jede App ueber die Media Session (seit 06.12.2026, Etappe 8).

WARUM KEIN EIGENES WERKZEUG

Fuer den Kopf ist "Pause" ein Wort, kein Ziel. Haette er neben
musik_steuern (Spotify) und musik_am_rechner noch ein drittes Werkzeug
"musik_handy", muesste er bei jedem "Pause" raten, wo gerade Ton laeuft --
und genau das weiss er nicht. Deshalb nehmen musik_steuern und
musik_laeuft (werkzeuge/musik.py) das Handy als Ziel dazu, und die
Entscheidung faellt HIER, nach dem, was wirklich laeuft:

    1. Handy mit kann_medien verbunden und dort laeuft etwas -> Handy
       (egal welche App: YouTube Music, Spotify, Podcasts, Audible ...)
    2. sonst Spotify Connect wie bisher (unveraendert)
    3. musik_am_rechner bleibt eigenes Werkzeug (Medientasten am PC)

Ist kein Handy verbunden, laeuft der Spotify-Weg Zeichen fuer Zeichen wie
vorher.

DRAHT (Vertrag: einsatz/AENDERUNG-APP-MUSIK-2026-12-06.md)

    Server -> Handy  {"art": "medien_befehl", "nummer", "befehl", "gesendet",
                      ["nur_wenn_laeuft"], ["versatz_s"], ["app"]}
    Handy -> Server  {"art": "antwort", "nummer", "inhalt": {"ergebnis", "stand"}}
    Handy -> Server  {"art": "medien_stand", "stand": {...} | null}
                     (von sich aus, nur bei Titel- oder Play/Pause-Wechsel)

"nur_wenn_laeuft": Das Handy fuehrt den Befehl nur aus, wenn dort gerade
etwas spielt, sonst antwortet es "laeuft_nicht" -- dann ist Spotify dran.
So entscheidet EIN Rundweg, wo "Pause" hingehoert, und ein pausiertes
YouTube Music am Handy schluckt kein "Pause", das der Musik am PC galt.

KEIN MITSCHNITT

Gemerkt wird je Geraet nur der LETZTE gemeldete Stand, nur im Speicher,
und nur solange das Geraet verbunden ist. Kein Verlauf, keine Datei, kein
Protokolleintrag mit Titeln.
"""
from __future__ import annotations

import time

FAEHIGKEIT = "kann_medien"

# Befehle am Draht. Reihenfolge egal; was nicht hier steht, geht nie raus.
BEFEHLE = ("stand", "abspielen", "pause", "naechster", "vorheriger",
           "spulen", "lauter", "leiser")

# musik_steuern-Wort -> Draht-Befehl. zufall/wiederholen fehlen bewusst:
# Die Media Session von Android kennt sie nicht verlaesslich (nur ueber
# app-eigene Sonderaktionen), sie bleiben bei Spotify.
AUS_STEUERN = {"pause": "pause", "weiter": "abspielen", "naechster": "naechster",
               "vorheriger": "vorheriger", "spulen": "spulen",
               "lauter": "lauter", "leiser": "leiser"}

# Die App antwortet sofort (sie wartet hoechstens ~1 s auf den neuen Stand).
ANTWORT_S = 5.0

# Spulen: Grenzen, damit ein verhoerter Wert nicht ans Ende springt.
SPULEN_MAX_S = 3600

# Gemeldeter Stand je Geraetename: (oberflaeche, stand | None, empfangen)
_staende: dict[str, tuple[object, dict | None, float]] = {}


# --- Der gemeldete Stand (medien_stand) -----------------------------------

def _sauber(stand) -> dict | None:
    """Nur bekannte Felder, Texte gekuerzt. None = nichts laeuft."""
    if not isinstance(stand, dict):
        return None
    raus: dict = {}
    for f in ("app", "app_name", "zustand", "titel", "interpret", "album"):
        w = stand.get(f)
        if isinstance(w, str) and w.strip():
            raus[f] = w.strip()[:200]
    for f in ("dauer_ms", "position_ms", "position_zeit", "lautstaerke_prozent"):
        w = stand.get(f)
        if isinstance(w, (int, float)) and not isinstance(w, bool) and w >= 0:
            raus[f] = int(w)
    w = stand.get("tempo")
    if isinstance(w, (int, float)) and not isinstance(w, bool) and 0 < w <= 4:
        raus["tempo"] = float(w)
    for f in ("fern", "unterbrochen"):
        if isinstance(stand.get(f), bool):
            raus[f] = stand[f]
    w = stand.get("ausgabe")
    if isinstance(w, str) and w.strip():
        raus["ausgabe"] = w.strip()[:80]
    return raus or None


def stand_merken(oberflaeche, stand) -> None:
    """Vom Server aufgerufen, wenn die App `medien_stand` schickt.

    Nur von Geraeten mit kann_medien. Ersetzt den vorigen Stand -- es gibt
    nie mehr als einen je Geraet.
    """
    if FAEHIGKEIT not in getattr(oberflaeche, "faehigkeiten", ()):
        return
    _staende[oberflaeche.name] = (oberflaeche, _sauber(stand), time.time())


def _verbunden(o) -> bool:
    try:
        from .. import anzeige
        traeger = anzeige.aktuelle().draht()
    except Exception:
        return False
    return o in (getattr(traeger, "oberflaechen", None) or ())


def gemerkter_stand(o) -> tuple[bool, dict | None]:
    """(vorhanden, stand) fuer diese Oberflaeche aus dem gemeldeten Stand.

    vorhanden False heisst: nichts Verwertbares, also fragen. Das gilt auch,
    wenn die Uhr den Stand Luegen strafen wuerde (laufender Titel, der laut
    Hochrechnung schon lange zu Ende ist -- dann hat die App einen Wechsel
    nicht gemeldet).
    """
    for name, (obj, stand, _zeit) in list(_staende.items()):
        if not _verbunden(obj):
            _staende.pop(name, None)       # Verbindung weg -> Stand weg
    eintrag = _staende.get(o.name)
    if eintrag is None or eintrag[0] is not o:
        return False, None
    stand = eintrag[1]
    if stand and laeuft(stand) and stand.get("dauer_ms"):
        if position_jetzt(stand, begrenzt=False) > stand["dauer_ms"] + 5000:
            return False, None
    return True, stand


def vergessen() -> None:
    """Alles Gemerkte weg (Pruefung, Abmelden)."""
    _staende.clear()


# --- Lesen eines Stands ---------------------------------------------------

def laeuft(stand: dict | None) -> bool:
    return bool(stand) and stand.get("zustand") in ("laeuft", "puffert")


def position_jetzt(stand: dict, begrenzt: bool = True) -> int:
    """Position in ms, bei laufender Wiedergabe von der Meldung hochgerechnet."""
    p = int(stand.get("position_ms") or 0)
    if laeuft(stand) and stand.get("position_zeit"):
        vergangen = time.time() * 1000 - stand["position_zeit"]
        if vergangen > 0:
            p += int(vergangen * float(stand.get("tempo") or 1.0))
    if begrenzt and stand.get("dauer_ms"):
        p = min(p, stand["dauer_ms"])
    return max(0, p)


def _dauer(ms) -> str:
    try:
        s = int(ms) // 1000
    except (TypeError, ValueError):
        return ""
    h, s = divmod(s, 3600)
    return f"{h}:{s // 60:02d}:{s % 60:02d}" if h else f"{s // 60}:{s % 60:02d}"


def titelzeile(stand: dict) -> str:
    titel = stand.get("titel") or ""
    wer = stand.get("interpret") or ""
    if titel and wer:
        return f"„{titel}“ von {wer}"
    if titel:
        return f"„{titel}“"
    return "etwas ohne Titelangabe"


def ort_text(o) -> str:
    """'am Handy', oder welches Geraet, wenn Sascha woanders spricht."""
    try:
        from .. import anzeige
        ziel = anzeige.ziel()
    except Exception:
        ziel = None
    return "am Handy" if (not ziel or ziel == o.name) else f"am Gerät „{o.name}“"


def wo_text(stand: dict, o) -> str:
    app = stand.get("app_name") or ""
    t = (f"in {app} " if app else "") + ort_text(o)
    if stand.get("fern") and stand.get("ausgabe"):
        t += f", abgespielt auf {stand['ausgabe']}"
    return t


def laeuft_text(stand: dict, o) -> str:
    """Antwort auf 'was laeuft gerade?' -- nur was die App gemeldet hat."""
    t = titelzeile(stand)
    if stand.get("album"):
        t += f", aus {stand['album']}"
    zustand = "Läuft" if laeuft(stand) else "Pausiert"
    t += f". {zustand} {wo_text(stand, o)}"
    wo, ganz = _dauer(position_jetzt(stand)), _dauer(stand.get("dauer_ms"))
    if stand.get("dauer_ms") and wo and ganz:
        t += f", bei {wo} von {ganz}"
    return t + "."


# --- Fragen ---------------------------------------------------------------

def geraet():
    """Das Handy, das gefragt wuerde -- oder None (wie handy_steuern)."""
    from ..netz import handy as draht
    return draht.geraet_mit(FAEHIGKEIT, ausweichen=True)


async def schicken(befehl: str, **felder) -> tuple[dict | None, object]:
    """Ein Medienbefehl ans Handy. (inhalt | None, oberflaeche | None).

    inhalt None mit Oberflaeche: keine Antwort in der Zeit.
    Oberflaeche None: kein Handy mit kann_medien verbunden.
    """
    from ..netz import handy as draht
    o = geraet()
    if o is None:
        return None, None
    # "sekunden" heisst am Draht "versatz_s" -- fragen() hat selbst ein
    # Argument dieses Namens (die Wartezeit).
    if "sekunden" in felder:
        felder["versatz_s"] = felder.pop("sekunden")
    inhalt, _ = await draht.fragen("medien_befehl", FAEHIGKEIT, ANTWORT_S,
                                   ausweichen=True, befehl=befehl,
                                   gesendet=int(time.time()), **felder)
    alt = _staende.get(o.name)
    if isinstance(inhalt, dict) and "stand" in inhalt and alt and alt[0] is o:
        # Was die App beim Antworten mitschickt, ist der frischeste Stand.
        # Nur fuer Geraete, die von sich aus melden -- sonst wuerde eine
        # einmalige Antwort spaeter fuer den Stand gehalten, obwohl Sascha
        # inzwischen am Handy selbst pausiert hat.
        _staende[o.name] = (o, _sauber(inhalt.get("stand")), time.time())
    return inhalt, o


async def stand_holen() -> tuple[str, dict | None, object]:
    """Was laeuft am Handy? (ergebnis, stand, oberflaeche).

    ergebnis: kein_geraet · keine_antwort · ok · keine_wiedergabe ·
              freigabe_fehlt · aus · fehler
    Erst der gemeldete Stand (kein Rundweg), sonst fragen.
    """
    o = geraet()
    if o is None:
        return "kein_geraet", None, None
    da, stand = gemerkter_stand(o)
    if da:
        return ("ok" if stand else "keine_wiedergabe"), stand, o
    inhalt, o = await schicken("stand")
    if inhalt is None:
        return "keine_antwort", None, o
    erg = str(inhalt.get("ergebnis") or "")
    stand = _sauber(inhalt.get("stand"))
    if erg == "ok" and not stand:
        erg = "keine_wiedergabe"
    return (erg or "fehler"), stand, o


# --- Antworten in Klartext -----------------------------------------------

FREIGABE_TEXT = ("Am Handy fehlt der Zugriff auf Benachrichtigungen – darüber sieht die "
                 "App, was in anderen Apps spielt.")


def hindernis_text(inhalt: dict) -> str:
    """Texte fuer aus / freigabe_fehlt / kann_nicht / fehler."""
    erg = str(inhalt.get("ergebnis") or "")
    grund = str(inhalt.get("grund") or "").strip()
    if erg == "aus":
        return "In der App ist „Musik steuern“ ausgeschaltet."
    if erg == "freigabe_fehlt":
        t = FREIGABE_TEXT
        if inhalt.get("gefragt"):
            t += (" Die App hat die Einstellung dafür gerade geöffnet; wenn Sascha den "
                  "Zugriff erteilt hat, kann er es nochmal sagen.")
        else:
            t += " Sascha kann ihn in der App unter „Musik steuern“ erteilen."
        return t
    if erg == "kann_nicht":
        return "Die App am Handy kann das nicht" + (f": {grund}" if grund else "") + "."
    return "Am Handy hat es nicht geklappt" + (f": {grund}" if grund else "") + "."


def ergebnis_text(befehl: str, felder: dict, stand: dict | None, o) -> str:
    """Text fuer ein 'ok' auf einen Steuerbefehl."""
    s = stand or {}
    wo = wo_text(s, o) if s else ort_text(o)
    if befehl == "pause":
        return (f"Pausiert: {titelzeile(s)} ({wo})." if s.get("titel")
                else f"Pausiert ({wo}).")
    if befehl == "abspielen":
        return (f"Läuft wieder: {titelzeile(s)} ({wo})." if s.get("titel")
                else f"Läuft wieder ({wo}).")
    if befehl in ("naechster", "vorheriger"):
        if s.get("titel"):
            return f"Jetzt läuft {titelzeile(s)} ({wo})."
        return ("Nächster Titel" if befehl == "naechster" else "Vorheriger Titel") + f" ({wo})."
    if befehl == "spulen":
        sek = int(felder.get("sekunden") or 0)
        t = (f"{abs(sek)} Sekunden " + ("vor" if sek > 0 else "zurück") + f"gespult ({wo})")
        if s.get("dauer_ms"):
            t += f", jetzt bei {_dauer(position_jetzt(s))} von {_dauer(s['dauer_ms'])}"
        return t + "."
    if befehl in ("lauter", "leiser"):
        t = ("Lauter" if befehl == "lauter" else "Leiser") + f" ({wo})"
        if isinstance(s.get("lautstaerke_prozent"), int):
            t += f", jetzt {s['lautstaerke_prozent']} Prozent"
        return t + "."
    return f"Erledigt ({wo})."

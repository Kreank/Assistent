"""Leitstand: der Server auf einen Blick, fuer die App (seit 05.12.2026).

Vertrag: einsatz/AENDERUNG-LEITSTAND-2026-12-05.md

    GET /leitstand          -> Ampel, Satz, Lage, Kacheln
    GET /leitstand/<id>     -> Detailansicht aus Abschnitten (text, werte,
                               liste, verlauf)

Saschas Wunsch: ein Ort zum Nachsehen, NICHT zum Schalten. Hier gibt es
deshalb nur GET -- nichts in diesem Modul loest am Server etwas aus.

Woher die Werte kommen (alles lesend):
- /srv/data/waechter/zustand.json -- der Waechter-Sammler laeuft auf dem
  Host (Cron, alle 2 Min.) und kennt System, Tools, Sicherungen, Tuersteher.
  Der Container hat keinen Docker-Socket und soll keinen bekommen.
- Ollama /api/ps (Host-Netz, 127.0.0.1:11434) -- welche Modelle auf der GPU.
- Vaykor /gesund (127.0.0.1:9700) -- Spieler online.

Den 24-h-Verlauf von Arbeitsspeicher, CPU-Last und GPU hat der Waechter
nicht; den schreibt die Hintergrundschleife hier selbst mit, je neuem
Waechter-Stand ein Punkt (/srv/data/sarvis/leitstand/verlauf.json). Dieselbe
Schleife schickt den Push, wenn die Gesamtampel auf Rot springt -- einmal je
Vorfall, nicht bei jedem Abfragen.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from aiohttp import web

log = logging.getLogger("sarvis.leitstand")

WAECHTER = Path("/srv/data/waechter/zustand.json")
ABLAGE = Path("/srv/data/sarvis/leitstand")
VERLAUF = ABLAGE / "verlauf.json"
OLLAMA = "http://127.0.0.1:11434/api/ps"
VAYKOR = "http://127.0.0.1:9700/gesund"

ALT_S = 600            # aelter -> Ampel grau (Vertrag)
TAKT_S = 60            # so oft schaut die Schleife nach neuem Waechter-Stand
FENSTER_S = 24 * 3600  # Verlauf: letzte 24 h
RANG = {"grau": 0, "gruen": 1, "gelb": 2, "rot": 3}

# Tools, die eine eigene Kachel haben (und deshalb nicht noch einmal
# unter "Dienste" zaehlen). Vaykor heisst intern tiefraum -- nach aussen
# nur "Vaykor".
EIGENE = {"sarvis": "Sarvis", "werkraum": "Werkraum", "tiefraum": "Vaykor"}
NAMEN = {"tiefraum": "Vaykor", "erde": "Orbitum", "bitwarden": "Vaultwarden",
         "lfs-ablage": "LFS-Ablage", "finanzdashboard": "Finanz-Dienst",
         "sarvis-quest": "Sarvis auf der Quest", "shk-controlling": "SHK-Controlling",
         "erpnext": "ERPNext", "n8n": "n8n", "mitra": "Terminbuchung",
         "tiefraum-git-vor-lfs": "Vaykor (alte Git-Sicherung)",
         "sarvis-telefon": "Sarvis am Telefon"}

_START = time.time()   # Sarvis' eigene Laufzeit (dieser Prozess ist Sarvis)


# --- kleine Helfer --------------------------------------------------------

def _zahl(x, stellen: int = 0) -> str:
    """Deutsch formatiert: 1.234,5"""
    try:
        s = f"{float(x):,.{stellen}f}"
    except (TypeError, ValueError):
        return "?"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _dauer(sek) -> str:
    try:
        s = float(sek)
    except (TypeError, ValueError):
        return "?"
    if s < 90:
        return "gerade eben"
    if s < 3600:
        return f"{round(s / 60)} min"
    if s < 2 * 86400:
        return f"{round(s / 3600)} h"
    return f"{round(s / 86400)} Tagen"


def _schlimmste(ampeln) -> str:
    a = [x for x in ampeln if x in RANG]
    return max(a, key=RANG.get) if a else "grau"


def _stufe(wert, gelb, rot) -> str:
    try:
        w = float(wert)
    except (TypeError, ValueError):
        return "grau"
    return "rot" if w >= rot else "gelb" if w >= gelb else "gruen"


def _name(tool: str) -> str:
    if tool in NAMEN:
        return NAMEN[tool]
    return tool[:1].upper() + tool[1:]


def _kurz(text: str, n: int = 80) -> str:
    text = " ".join((text or "").split())
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(",;:–-") + " …"


def _holen(url: str, warte: float = 2.0):
    try:
        with urllib.request.urlopen(url, timeout=warte) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _waechter() -> tuple[dict, float]:
    """Zustand und Alter in Sekunden; ({}, inf) wenn nicht lesbar."""
    try:
        d = json.loads(WAECHTER.read_text())
        stand = datetime.fromisoformat(d["erzeugt"])
        return d, (datetime.now(stand.tzinfo) - stand).total_seconds()
    except (OSError, ValueError, KeyError, TypeError):
        return {}, float("inf")


def _laeuft(t: dict) -> bool:
    """online=None heisst: der Waechter kann nicht per Web pruefen (kein
    Webauftritt, z. B. Quest-App oder Cron-Dienst). Dann zaehlt seine Ampel."""
    if t.get("online") is None:
        return t.get("status") != "ruht" and t.get("ampel") in ("gruen", "gelb")
    return bool(t.get("online"))


def _zustand(t: dict) -> str:
    if t.get("status") == "ruht":
        return "ruht"
    if t.get("online") is None:
        return "in Ordnung" if _laeuft(t) else "unklar"
    return "läuft" if t.get("online") else "steht"


def _sicherungen(d: dict) -> tuple[list, list]:
    """(zaehlen, alt): Sicherungen ruhender Tools und einmalige Altstaende
    (laenger als 14 Tage nicht mehr gelaufen) faerben die Ampel nicht."""
    ruht = {t.get("name") for t in d.get("tools") or [] if t.get("status") == "ruht"}
    zaehlen, alt = [], []
    for x in d.get("sicherungen") or []:
        if not x.get("ausser_haus") and (x.get("name") in ruht
                                         or (x.get("alter_stunden") or 0) > 14 * 24):
            alt.append(x)
        else:
            zaehlen.append(x)
    return zaehlen, alt


def _tool(d: dict, name: str) -> dict:
    for t in d.get("tools") or []:
        if t.get("name") == name:
            return t
    return {}


def _ollama() -> list[dict]:
    p = _holen(OLLAMA) or {}
    return p.get("models") or []


def _vaykor():
    return _holen(VAYKOR)


# --- Verlauf (eigene Aufzeichnung) ----------------------------------------

def _verlauf_laden() -> dict:
    try:
        return json.loads(VERLAUF.read_text())
    except (OSError, ValueError):
        return {"punkte": [], "letzter_stand": None, "ampel_gemeldet": None}


def _verlauf_speichern(v: dict) -> None:
    ABLAGE.mkdir(parents=True, exist_ok=True)
    neu = VERLAUF.with_suffix(".neu")
    neu.write_text(json.dumps(v, ensure_ascii=False))
    os.replace(neu, VERLAUF)


def _punkt(d: dict) -> dict | None:
    s = d.get("system") or {}
    try:
        t = int(datetime.fromisoformat(d["erzeugt"]).timestamp())
    except (KeyError, ValueError, TypeError):
        return None
    ram = (s.get("ram") or {}).get("prozent")
    last = (s.get("last") or {}).get("5")
    kerne = s.get("cpu_kerne") or 0
    g = s.get("gpu") or {}
    gpu_mem = None
    if g.get("speicher_gesamt_mb"):
        gpu_mem = round(100 * g.get("speicher_belegt_mb", 0) / g["speicher_gesamt_mb"])
    return {"t": t, "ram": ram,
            "cpu": round(100 * last / kerne) if last is not None and kerne else None,
            "gpu_mem": gpu_mem, "gpu_last": g.get("auslastung_prozent"),
            "gpu_temp": g.get("temperatur_c")}


def _reihe(schluessel: str) -> list:
    v = _verlauf_laden()
    grenze = time.time() - FENSTER_S
    return [[p["t"], p.get(schluessel)] for p in v.get("punkte", []) if p["t"] >= grenze]


def schritt(senden=None) -> tuple[str, str] | None:
    """Ein Durchgang der Hintergrundschleife (auch einzeln pruefbar).

    Gibt (titel, text) zurueck, wenn die Ampel gerade auf Rot gesprungen
    ist -- dann meldet die Schleife das zusaetzlich ueber den Draht."""
    d, alter = _waechter()
    if not d:
        return None
    rot = None
    v = _verlauf_laden()
    if d.get("erzeugt") != v.get("letzter_stand"):
        p = _punkt(d)
        if p:
            grenze = time.time() - FENSTER_S
            v["punkte"] = [x for x in v.get("punkte", []) if x["t"] >= grenze] + [p]
        v["letzter_stand"] = d.get("erzeugt")
    # Push nur beim Wechsel AUF rot; zurueck auf gruen/gelb setzt den Merker.
    ue = uebersicht(d, alter)
    ampel = ue["ampel"]
    if ampel == "rot" and v.get("ampel_gemeldet") != "rot":
        text = (ue["lage"][0] if ue["lage"] else ue["satz"])
        if senden:
            senden("Server: Achtung", text, "leitstand")
        v["ampel_gemeldet"] = "rot"
        rot = ("Server: Achtung", text)
    elif ampel in ("gruen", "gelb"):
        v["ampel_gemeldet"] = ampel
    _verlauf_speichern(v)
    return rot


def _draht_melden(titel: str, text: str) -> None:
    """Die App empfaengt KEIN Web Push, sondern Meldungen am Draht
    (Rueckmeldung des App-Agenten 05.12.: geraet/Meldungen.kt). Also
    zusaetzlich ein Verlaufseintrag sarvis/meldung mit daten.art =
    "leitstand" -- Antippen oeffnet in der App den Leitstand. Laeuft in der
    Ereignisschleife, wie main._eintragen."""
    from .. import anzeige as anzeige_modul
    from .. import gespraeche
    e = gespraeche.eintragen(gespraeche.aktiv(), "sarvis", "meldung",
                             f"{titel}: {text}",
                             {"art": "leitstand", "titel": titel}, "")
    e.pop("erster_zuruf", None)
    anzeige_modul.aktuelle().eintrag(e)


BANK_TAKT_S = 600   # so oft nach der Bankfreigabe sehen (abgerufen wird 2x am Tag)
BANK_TITEL = "Bankfreigabe abgebrochen"


def bank_meldung(status: dict | None, senden=None) -> tuple[str, str] | None:
    """Meldet einmal je Freigabe, wenn N26 die Verbindung beendet hat.

    Anlass 12.12.2026: Die Freigabe starb zweimal nach ein bis zwei Tagen
    statt nach 180 -- fuenf Tage lang gab es keine neuen Buchungen, und
    gesagt wurde nur, der letzte Abruf habe nicht geklappt. Das klang nach
    "wird schon wieder", half aber nichts: Es braucht eine neue Freigabe.
    Merker ist der Zeitpunkt der Freigabe; eine neue meldet also wieder."""
    if not status or not status.get("freigabe_abgebrochen"):
        return None
    freigabe = str(status.get("freigabe_seit") or "?")
    v = _verlauf_laden()
    if v.get("bank_gemeldet") == freigabe:
        return None
    stand = max((k.get("stand") or "" for k in status.get("konten") or []), default="")
    try:
        seit = f"{datetime.fromisoformat(stand).astimezone():%d.%m. um %H:%M Uhr}"
    except ValueError:
        seit = "dem letzten Abruf"
    text = (f"N26 liefert keine neuen Daten mehr, der Kontostand ist vom {seit}. "
            "Von allein geht das nicht wieder an: Du musst den Zugriff einmal neu "
            "freigeben. Den Link dafür bekommst du in Claude Code.")
    if seit == "dem letzten Abruf":
        text = text.replace("ist vom dem letzten Abruf", "ist vom letzten Abruf")
    if senden:
        senden(BANK_TITEL, text, "meldung")
    v["bank_gemeldet"] = freigabe
    _verlauf_speichern(v)
    return BANK_TITEL, text


def _draht_bank(titel: str, text: str) -> None:
    """Wie _draht_melden, aber daten.art = "finanzen": der Leitstand waere
    beim Antippen der falsche Ort."""
    from .. import anzeige as anzeige_modul
    from .. import gespraeche
    e = gespraeche.eintragen(gespraeche.aktiv(), "sarvis", "meldung",
                             f"{titel}: {text}",
                             {"art": "finanzen", "titel": titel}, "")
    e.pop("erster_zuruf", None)
    anzeige_modul.aktuelle().eintrag(e)


WERKRAUM_FRISCH_S = 24 * 3600   # aeltere Fehler beim ersten Lauf nicht mehr melden
WERKRAUM_ENDE = ("fertig", "wartet", "fehler")


def werkraum_meldungen(senden=None) -> list[tuple[str, str, str]]:
    """Meldet, wenn ein Werkstueck fertig wird, eine Frage hat oder scheitert.

    Anlass 05.12.2026: Der Werkmeister scheiterte am gesperrten Claude-Zugang,
    der Auftrag kam von der Werkraum-Startseite -- Sarvis bewachte ihn nicht,
    niemand erfuhr davon. Seit 06.12. legt auch die native App Werkstuecke an;
    die bewacht ebenfalls niemand. Also hier fuer alle: gemeldet wird der
    WECHSEL von neu/baut auf fertig/wartet/fehler. Ein Fehler, den die
    Schleife noch nie gesehen hat, zaehlt auch (lief sie gerade nicht), wenn
    er frisch ist. Werkstuecke, die Sarvis selbst bewacht, meldet schon
    werkzeuge/werkraum.bewachen -- die werden uebersprungen. Selbst
    angehaltene oder geloeschte melden wir nicht.
    Gibt [(sid, kopf, text)] der neu gemeldeten zurueck."""
    from ..werkzeuge import werkraum
    try:
        liste = werkraum._rufen("GET", "/api/stuecke", zeit=10) or []
    except Exception:
        return []   # Werkraum nicht erreichbar -- das zeigt die Ampel
    v = _verlauf_laden()
    alt_map = v.get("werkraum_zustand") or {}
    neu_map: dict[str, str] = {}
    raus = []
    for s in liste:
        sid = str(s.get("id") or "")
        if not sid or s.get("geloescht"):
            continue
        z = str(s.get("zustand") or "")
        neu_map[sid] = z
        alt = alt_map.get(sid)
        if z not in WERKRAUM_ENDE or alt == z or sid in werkraum._bewacht:
            continue
        frisch = time.time() - float(s.get("geaendert") or 0) <= WERKRAUM_FRISCH_S
        # Wechsel aus der Arbeit -- oder eine frische Stoerung, die die
        # Schleife noch nie gesehen hat (entstand, waehrend sie nicht lief).
        if not (alt in ("neu", "baut") or (alt is None and z == "fehler" and frisch)):
            continue
        try:
            d = werkraum._rufen("GET", f"/api/stueck/{sid}", zeit=10) or {}
        except Exception:
            d = {}
        if d.get("geloescht") or (z == "fehler" and d.get("grund") == "abbruch"):
            continue
        letzte = next((n.get("text", "") for n in reversed(d.get("verlauf") or [])
                       if n.get("wer") == "werkmeister"), "")
        titel = str(s.get("titel") or "Werkstück")
        if z == "fertig":
            kopf, text = f"Fertig: {titel}", f"„{titel}“ ist fertig. {_kurz(letzte, 140)}".strip()
        elif z == "wartet":
            kopf, text = f"Frage: {titel}", f"Der Werkmeister hat eine Frage zu „{titel}“: {_kurz(letzte, 140)}"
        elif "revoked" in letzte or "authenticate" in letzte:
            kopf, text = "Werkraum: Problem", (
                f"„{titel}“ steht still: Der Werkmeister kommt nicht an Claude "
                "(Zugang gesperrt). Zugang erneuern, dann im Werkstück „mach weiter“.")
        else:
            kopf, text = "Werkraum: Problem", (
                f"„{titel}“ steht still: {_kurz(letzte, 160) or 'Fehler beim Bauen.'}")
        if senden:
            senden(kopf, text, "werkraum")
        raus.append((sid, kopf, text))
    v = _verlauf_laden()                     # frisch, falls schritt() dazwischen schrieb
    v["werkraum_zustand"] = neu_map
    v.pop("werkraum_gemeldet", None)
    _verlauf_speichern(v)
    return raus


def _draht_werkraum(sid: str, kopf: str, text: str) -> None:
    """Wie _draht_melden, aber daten.art = "werkraum" mit der Kennung,
    damit die App das Werkstueck oeffnen kann."""
    from .. import anzeige as anzeige_modul
    from .. import gespraeche
    e = gespraeche.eintragen(gespraeche.aktiv(), "sarvis", "meldung",
                             f"{kopf}: {text}" if not text.startswith("„") else text,
                             {"art": "werkraum", "titel": kopf, "stueck": sid}, "")
    e.pop("erster_zuruf", None)
    anzeige_modul.aktuelle().eintrag(e)


async def _schleife(app: web.Application) -> None:
    from . import push
    bank_zuletzt = 0.0
    while True:
        try:
            if time.monotonic() - bank_zuletzt >= BANK_TAKT_S or not bank_zuletzt:
                bank_zuletzt = time.monotonic()
                from ..werkzeuge import finanzen
                status, _ = await finanzen._holen("/bank/status")
                tot = await asyncio.to_thread(bank_meldung, status, push.benachrichtigen)
                if tot:
                    _draht_bank(*tot)
        except Exception as e:
            log.warning("Bank-Pruefung ging nicht: %s", e)
        try:
            rot = await asyncio.to_thread(schritt, push.benachrichtigen)
            if rot:
                _draht_melden(*rot)
        except Exception as e:  # die Schleife darf nie sterben
            log.warning("Leitstand-Schritt ging nicht: %s", e)
        try:
            for sid, kopf, text in await asyncio.to_thread(
                    werkraum_meldungen, push.benachrichtigen):
                _draht_werkraum(sid, kopf, text)
        except Exception as e:
            log.warning("Werkraum-Pruefung ging nicht: %s", e)
        try:
            # Pakete (06.12.2026): stoesst nur an -- gesucht wird alle
            # 30 min als eigene Aufgabe, die Schleife wartet nicht darauf.
            from ..werkzeuge import pakete
            pakete.takt_anstossen(push.benachrichtigen)
        except Exception as e:
            log.warning("Pakete-Abruf ging nicht: %s", e)
        await asyncio.sleep(TAKT_S)


# --- Kacheln --------------------------------------------------------------

def _k_server(d):
    s = d.get("system") or {}
    ram = s.get("ram") or {}
    platten = s.get("platten") or []
    voll = max((p.get("prozent") or 0 for p in platten), default=0)
    ampel = _schlimmste([_stufe(ram.get("prozent"), 85, 95), _stufe(voll, 85, 95),
                         "gelb" if s.get("neustart_noetig") else "gruen"])
    last = (s.get("last") or {}).get("5")
    return {"id": "server", "titel": "Server", "symbol": "server", "ampel": ampel,
            "wert": f"{ram.get('prozent', '?')} %",
            "unter": f"Arbeitsspeicher · CPU-Last {_zahl(last, 1)} · Platte {voll} %"}


def _k_gpu(d):
    g = (d.get("system") or {}).get("gpu") or {}
    if not g:
        return {"id": "gpu", "titel": "Grafikkarte", "symbol": "gpu", "ampel": "grau",
                "wert": "?", "unter": "keine Angabe"}
    belegt, gesamt = g.get("speicher_belegt_mb") or 0, g.get("speicher_gesamt_mb") or 0
    ampel = _stufe(g.get("temperatur_c"), 80, 90)
    return {"id": "gpu", "titel": "Grafikkarte", "symbol": "gpu", "ampel": ampel,
            "wert": f"{_zahl(belegt / 1024, 1)} GB",
            "unter": f"von {_zahl(gesamt / 1024)} GB belegt · {g.get('temperatur_c', '?')} °C"}


def _k_tool(d, name, symbol, titel):
    t = _tool(d, name)
    if not t:
        return {"id": name if name != "tiefraum" else "vaykor", "titel": titel,
                "symbol": symbol, "ampel": "grau", "wert": "?", "unter": "keine Angabe"}
    return {"id": "vaykor" if name == "tiefraum" else name, "titel": titel,
            "symbol": symbol, "ampel": t.get("ampel") or "grau",
            "wert": _zustand(t),
            "unter": f"Verfügbarkeit 24 h: {_zahl(t.get('verfuegbarkeit_24h'), 1)} %"
            if t.get("verfuegbarkeit_24h") is not None else None}


def _k_sarvis(d):
    k = _k_tool(d, "sarvis", "sarvis", "Sarvis")
    k["wert"] = "läuft"   # wer hier antwortet, laeuft
    k["unter"] = f"seit {_dauer(time.time() - _START)}"
    return k


def _k_vaykor(d, v):
    k = _k_tool(d, "tiefraum", "spiel", "Vaykor")
    if v and v.get("ok"):
        n = v.get("online") or 0
        k["wert"] = f"{n} online"
        k["unter"] = "Spieler · Spielserver läuft"
    elif v is not None or k["ampel"] != "grau":
        k["unter"] = "Spielserver antwortet nicht"
        k["ampel"] = _schlimmste([k["ampel"], "gelb"])
    return k


def _dienste(d):
    return [t for t in d.get("tools") or []
            if t.get("name") not in EIGENE and t.get("status") != "ruht"]


def _k_dienste(d):
    ds = _dienste(d)
    laufen = sum(1 for t in ds if _laeuft(t))
    hinweise = sum(1 for t in ds if t.get("ampel") in ("gelb", "rot"))
    return {"id": "dienste", "titel": "Dienste", "symbol": "dienste",
            "ampel": _schlimmste([t.get("ampel") for t in ds]),
            "wert": f"{laufen} / {len(ds)}",
            "unter": "laufen" + (f" · {hinweise} Hinweis{'e' if hinweise > 1 else ''}"
                                 if hinweise else "")}


def _k_sicherung(d):
    si, _ = _sicherungen(d)
    aussen = next((x for x in si if x.get("ausser_haus")), None)
    if aussen and aussen.get("letzte"):
        wert, unter = f"vor {_dauer((aussen.get('alter_stunden') or 0) * 3600)}", "außer Haus auf dem PC"
    else:
        wert, unter = "?", "außer Haus: keine Angabe"
    return {"id": "sicherung", "titel": "Sicherung", "symbol": "sicherung",
            "ampel": _schlimmste([x.get("ampel") for x in si]), "wert": wert, "unter": unter}


def _k_sicherheit(d):
    t = d.get("tuersteher") or {}
    if not t:
        ampel = "grau"
    elif not t.get("aktiv"):
        ampel = "rot"
    else:
        ampel = "gelb" if t.get("probebetrieb") else "gruen"
    return {"id": "sicherheit", "titel": "Sicherheit", "symbol": "sicherheit",
            "ampel": ampel, "wert": _zahl(t.get("erkennungen_24h") or 0),
            "unter": "Angriffe abgewehrt (24 h)"}


def _kacheln(d):
    v = _vaykor()
    return [_k_server(d), _k_gpu(d), _k_sarvis(d),
            _k_tool(d, "werkraum", "werkraum", "Werkraum"),
            _k_dienste(d), _k_sicherung(d), _k_sicherheit(d), _k_vaykor(d, v)]


def uebersicht(d: dict | None = None, alter: float | None = None) -> dict:
    if d is None:
        d, alter = _waechter()
    if not d:
        return {"version": 1, "stand": None, "alter_s": None, "ampel": "grau",
                "satz": "Keine Daten vom Wächter – der Sammler läuft offenbar nicht.",
                "lage": [], "kacheln": []}
    kacheln = [{k: v for k, v in x.items() if v is not None} for x in _kacheln(d)]
    lage = list(d.get("lage") or [])[:5]
    if alter > ALT_S:
        ampel = "grau"
        satz = f"Keine frischen Daten seit {_dauer(alter)} – der Sammler hängt."
    else:
        ampel = _schlimmste([d.get("ampel")] + [k["ampel"] for k in kacheln])
        hinweise = len(lage)
        satz = {"gruen": "Alles läuft.",
                "gelb": "Läuft – " + ("eine Sache braucht Aufmerksamkeit."
                                      if hinweise <= 1 else f"{hinweise} Hinweise."),
                "rot": "Achtung – etwas braucht dich.",
                }.get(ampel, "Keine Angabe.")
    return {"version": 1, "stand": d.get("erzeugt"), "alter_s": round(alter),
            "ampel": ampel, "satz": satz, "lage": lage, "kacheln": kacheln}


# --- Detailansichten ------------------------------------------------------

def _werte(titel, zeilen):
    return {"sorte": "werte", "titel": titel,
            "zeilen": [{k: v for k, v in z.items() if v is not None} for z in zeilen]}


def _liste(titel, zeilen):
    return {"sorte": "liste", "titel": titel,
            "zeilen": [{k: v for k, v in z.items() if v is not None} for z in zeilen]}


def _verlauf(titel, einheit, punkte, mn=None, mx=None):
    a = {"sorte": "verlauf", "titel": titel, "einheit": einheit, "punkte": punkte}
    if mn is not None:
        a["min"] = mn
    if mx is not None:
        a["max"] = mx
    return a


def _tool_verlauf(t):
    """Waechter: 48 Halbstunden-Werte (True/False/None) -> Verlauf 0/100."""
    v = t.get("verlauf_24h") or []
    if not v:
        return None
    ende = int(time.time() // 1800 * 1800)
    start = ende - (len(v) - 1) * 1800
    return _verlauf("Erreichbar, letzte 24 h", "%",
                    [[start + i * 1800, (100 if x else 0) if x is not None else None]
                     for i, x in enumerate(v)], 0, 100)


def _d_tool_abschnitte(t):
    a = []
    if t.get("zweck"):
        a.append({"sorte": "text", "text": t["zweck"]})
    a.append(_werte("Zustand", [
        {"name": "Status", "wert": _zustand(t), "ampel": t.get("ampel")},
        {"name": "Antwortzeit", "wert": f"{t['antwort_ms']} ms" if t.get("antwort_ms") is not None else None},
        {"name": "Verfügbarkeit 24 h", "wert": f"{_zahl(t.get('verfuegbarkeit_24h'), 1)} %"
         if t.get("verfuegbarkeit_24h") is not None else None},
        {"name": "Verfügbarkeit 7 Tage", "wert": f"{_zahl(t.get('verfuegbarkeit_7d'), 1)} %"
         if t.get("verfuegbarkeit_7d") is not None else None},
        {"name": "Zertifikat gültig", "wert": f"{t['zertifikat_tage']} Tage"
         if t.get("zertifikat_tage") is not None else None},
    ]))
    a[-1]["zeilen"] = [z for z in a[-1]["zeilen"] if "wert" in z]
    vl = _tool_verlauf(t)
    if vl:
        a.append(vl)
    if t.get("container"):
        a.append(_liste("Bausteine", [
            {"name": c.get("name"),
             "text": "läuft" if c.get("laeuft") else "steht",
             "ampel": ("gruen" if c.get("gesund") is not False else "gelb")
             if c.get("laeuft") else "rot"} for c in t["container"]]))
    if t.get("befunde"):
        a.append(_liste("Hinweise", [{"name": b} for b in t["befunde"]]))
    return a


def _detail_server(d):
    s = d.get("system") or {}
    ram = s.get("ram") or {}
    last = s.get("last") or {}
    text = f"Läuft seit {_dauer(s.get('uptime_s'))}."
    if s.get("updates_offen"):
        text += f" {s['updates_offen']} Updates offen"
        text += ", Neustart nötig." if s.get("neustart_noetig") else ", kein Neustart nötig."
    zeilen = [
        {"name": "Arbeitsspeicher",
         "wert": f"{_zahl((ram.get('belegt_mb') or 0) / 1024, 1)} von {_zahl((ram.get('gesamt_mb') or 0) / 1024)} GB",
         "ampel": _stufe(ram.get("prozent"), 85, 95)},
        {"name": "CPU-Last (5 min)", "wert": f"{_zahl(last.get('5'), 2)} ({s.get('cpu_kerne', '?')} Kerne)",
         "ampel": _stufe((last.get("5") or 0) / max(s.get("cpu_kerne") or 1, 1) * 100, 80, 100)},
    ]
    for p in s.get("platten") or []:
        zeilen.append({"name": f"Platte {p.get('ort')}",
                       "wert": f"{_zahl(p.get('belegt_gb'))} von {_zahl(p.get('groesse_gb'))} GB",
                       "ampel": _stufe(p.get("prozent"), 85, 95)})
    a = [{"sorte": "text", "text": text}, _werte("Jetzt", zeilen),
         _verlauf("Arbeitsspeicher, letzte 24 h", "%", _reihe("ram"), 0, 100),
         _verlauf("CPU-Last, letzte 24 h", "%", _reihe("cpu"), 0, 100)]
    if s.get("dienste"):
        a.append(_liste("Dienste auf dem Server", [
            {"name": x.get("klartext") or x.get("name"), "text": x.get("name"),
             "ampel": "gruen" if x.get("aktiv") else "rot"} for x in s["dienste"]]))
    return a


def _detail_gpu(d):
    g = (d.get("system") or {}).get("gpu") or {}
    modelle = _ollama()
    belegt = g.get("speicher_belegt_mb") or 0
    ollama_mb = sum((m.get("size_vram") or 0) for m in modelle) / 1024 / 1024
    a = [_werte("Jetzt", [
        {"name": "Karte", "wert": g.get("name", "?")},
        {"name": "Speicher", "wert": f"{_zahl(belegt / 1024, 1)} von {_zahl((g.get('speicher_gesamt_mb') or 0) / 1024)} GB"},
        {"name": "Auslastung", "wert": f"{g.get('auslastung_prozent', '?')} %"},
        {"name": "Temperatur", "wert": f"{g.get('temperatur_c', '?')} °C",
         "ampel": _stufe(g.get("temperatur_c"), 80, 90)},
    ])]
    zeilen = [{"name": m.get("name"),
               "text": f"{_zahl((m.get('size_vram') or 0) / 1024 ** 3, 1)} GB auf der Grafikkarte",
               "ampel": "gruen"} for m in modelle]
    rest = belegt - ollama_mb
    if rest > 200:
        zeilen.append({"name": "Weitere Programme (u. a. Sarvis' Ohren)",
                       "text": f"{_zahl(rest / 1024, 1)} GB"})
    a.append(_liste("Was gerade auf der Grafikkarte liegt", zeilen) if zeilen else
             {"sorte": "text", "text": "Gerade ist kein KI-Modell geladen."})
    a.append(_verlauf("Speicher belegt, letzte 24 h", "%", _reihe("gpu_mem"), 0, 100))
    a.append(_verlauf("Temperatur, letzte 24 h", "°C", _reihe("gpu_temp"), 20, 100))
    return a


def _detail_dienste(d):
    ds = sorted(_dienste(d), key=lambda t: (-RANG.get(t.get("ampel"), 0), _name(t["name"])))
    ruhend = [t for t in d.get("tools") or [] if t.get("status") == "ruht"]
    a = [_liste("Laufende Dienste", [
        {"name": _name(t["name"]), "text": (t.get("befunde") or [None])[0]
         if t.get("ampel") in ("gelb", "rot") else _kurz(t.get("zweck")),
         "ampel": t.get("ampel"), "kachel": f"dienst-{t['name']}"} for t in ds])]
    if ruhend:
        a.append(_liste("Ruhen (absichtlich angehalten)", [
            {"name": _name(t["name"]), "ampel": "grau", "kachel": f"dienst-{t['name']}"}
            for t in ruhend]))
    if d.get("unbekannte_container"):
        a.append(_liste("Laufen ohne Steckbrief", [
            {"name": c.get("name"), "ampel": "gruen" if c.get("laeuft") else "grau"}
            for c in d["unbekannte_container"]]))
    return a


def _detail_sicherung(d):
    si, alt = _sicherungen(d)
    si = sorted(si, key=lambda x: not x.get("ausser_haus"))

    def zeile(x, ampel):
        return {"name": _name(x.get("name") or "?"),
                "text": f"vor {_dauer((x.get('alter_stunden') or 0) * 3600)}"
                if x.get("letzte") else "noch nie", "ampel": ampel}
    a = [{"sorte": "text", "text": "Außer Haus heißt: verschlüsselt auf deinem PC. "
          "Sie läuft alle 30 Minuten, sobald der PC an ist."},
         _liste("Sicherungen", [zeile(x, x.get("ampel")) for x in si])]
    if alt:
        a.append(_liste("Alt oder stillgelegt (zählt nicht)", [zeile(x, "grau") for x in alt]))
    return a


def _detail_sicherheit(d):
    t = d.get("tuersteher") or {}
    z = d.get("zugriffe") or {}
    a = [_werte("Türsteher", [
        {"name": "Zustand", "wert": "scharf" if t.get("aktiv") and not t.get("probebetrieb")
         else ("Probebetrieb" if t.get("aktiv") else "aus"),
         "ampel": "gruen" if t.get("aktiv") else "rot"},
        {"name": "Gesperrte Adressen", "wert": _zahl(t.get("gesperrt_aktuell") or 0)},
        {"name": "Erkannt (24 h)", "wert": _zahl(t.get("erkennungen_24h") or 0)},
        {"name": "Erkannt (7 Tage)", "wert": _zahl(t.get("erkennungen_7d") or 0)},
    ])]
    if t.get("erkennungen_arten"):
        a.append(_liste("Was versucht wurde (24 h)", [
            {"name": x.get("klartext") or x.get("szenario"), "text": _zahl(x.get("anzahl"))}
            for x in t["erkennungen_arten"][:8]]))
    if z:
        a.append(_werte("Zugriffe (24 h)", [
            {"name": "Anfragen", "wert": _zahl(z.get("gesamt_24h"))},
            {"name": "Echte Besucher", "wert": _zahl(z.get("besucher_24h"))},
            {"name": "Verdächtig", "wert": _zahl(z.get("verdaechtig_24h"))},
            {"name": "Abgewiesen", "wert": _zahl(z.get("abgewiesen_24h"))},
            {"name": "Serverfehler", "wert": _zahl(z.get("fehler_24h")),
             "ampel": "gruen" if not z.get("fehler_24h") else "gelb"},
        ]))
        pkt = []
        for s in z.get("stunden") or []:
            try:
                pkt.append([int(datetime.fromisoformat(s["stunde"]).timestamp()), s.get("verdaechtig")])
            except (KeyError, ValueError, TypeError):
                pass
        if pkt:
            a.append(_verlauf("Verdächtige Anfragen je Stunde", "", pkt, 0))
    dns = d.get("dns") or {}
    if dns:
        a.append(_werte("Erreichbarkeit", [
            {"name": "Adresse (DNS)", "wert": dns.get("klartext") or dns.get("status"),
             "ampel": "gruen" if dns.get("status") == "OK" else "gelb"}]))
    return a


def _detail_sarvis(d):
    t = _tool(d, "sarvis")
    a = [{"sorte": "text", "text": f"Sarvis läuft seit {_dauer(time.time() - _START)}."}]
    return a + (_d_tool_abschnitte(t) if t else [])


def _detail_vaykor(d):
    t = _tool(d, "tiefraum")
    v = _vaykor()
    a = []
    if v and v.get("ok"):
        a.append(_werte("Spielserver", [
            {"name": "Spieler online", "wert": str(v.get("online", 0))},
            {"name": "Schiffe im All", "wert": _zahl(v.get("schiffe_im_all"))},
            {"name": "Takt", "wert": f"{_zahl(v.get('tick_ms'), 1)} ms",
             "ampel": _stufe(v.get("tick_ms"), 50, 100)},
            {"name": "Fassung", "wert": v.get("version")},
        ]))
    else:
        a.append({"sorte": "text", "text": "Der Spielserver antwortet gerade nicht."})
    if t:
        t = dict(t, zweck=None)   # interner Name/Zweck bleibt draussen
        a += _d_tool_abschnitte(t)
    return a


def detail(kennung: str) -> dict | None:
    d, alter = _waechter()
    ue = {k["id"]: k for k in uebersicht(d, alter)["kacheln"]} if d else {}
    if kennung.startswith("dienst-"):
        t = _tool(d, kennung[7:]) if d else {}
        if not t:
            return None
        return {"id": kennung, "titel": _name(t["name"]), "ampel": t.get("ampel") or "grau",
                "stand": d.get("erzeugt"), "abschnitte": _d_tool_abschnitte(t)}
    bauer = {"server": _detail_server, "gpu": _detail_gpu, "sarvis": _detail_sarvis,
             "werkraum": lambda d: _d_tool_abschnitte(_tool(d, "werkraum")),
             "dienste": _detail_dienste, "sicherung": _detail_sicherung,
             "sicherheit": _detail_sicherheit, "vaykor": _detail_vaykor}.get(kennung)
    if bauer is None or kennung not in ue:
        return None
    k = ue[kennung]
    return {"id": kennung, "titel": k["titel"], "ampel": k["ampel"],
            "stand": d.get("erzeugt"), "abschnitte": bauer(d)}


# --- Anbindung ------------------------------------------------------------

def anmelden(app: web.Application, wer) -> None:
    def _json(daten, status=200):
        return web.json_response(daten, status=status, headers={"Cache-Control": "no-store"})

    async def _uebersicht(anfrage):
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        return _json(await asyncio.to_thread(uebersicht))

    async def _detail(anfrage):
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        kennung = anfrage.match_info["kennung"]
        d = await asyncio.to_thread(detail, kennung)
        if d is None:
            return _json({"fehler": "gibt es nicht"}, 404)
        return _json(d)

    async def _start(app):
        app["leitstand_schleife"] = asyncio.create_task(_schleife(app))

    async def _ende(app):
        aufgabe = app.get("leitstand_schleife")
        if aufgabe:
            aufgabe.cancel()

    app.router.add_get("/leitstand", _uebersicht)
    app.router.add_get(r"/leitstand/{kennung:[a-z0-9-]{1,40}}", _detail)
    app.on_startup.append(_start)
    app.on_cleanup.append(_ende)

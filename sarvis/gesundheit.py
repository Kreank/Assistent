"""Gesundheit und Schlaf: Tageswerte von der Uhr (seit 06.12.2026).

Fahrplan Etappe 11. Vertrag mit der App: einsatz/AENDERUNG-APP-GESUNDHEIT-2026-12-06.md.

WOHER

Die App liest ueber Health Connect (dort liefert Samsung Health die Daten der
Galaxy Watch) nur lesend und schickt TAGESWERTE, keine Rohdaten im
Sekundentakt:

    schritte   je Tag die Summe
    schlaf     je Sitzung Beginn, Ende, Dauer, Phasen-Summen (tief/leicht/rem/wach)
    puls       je Tag Ruhepuls, min/max/Mittel am Tag und in der Nacht davor
    gewicht    je Messung

Jede Art ist in der App einzeln freigegeben. Was nicht kommt, bleibt, wie es ist.

WO

Eine sqlite-Datei unter /srv/data/sarvis/gesundheit/ (Ordner 700, Datei 600,
lesen kann nur der Sarvis-Benutzer). Keine Verknuepfung nach aussen, kein
Dienst Dritter. Im Laufprotokoll stehen nur Anzahlen, nie Werte.

WIE SARVIS DAMIT UMGEHT

Nur auf Frage. Ungefragt einzig: ein Satz zum Schlaf im Morgen-Ueberblick
(abschaltbar) und -- nur wenn Sascha sie einschaltet -- die sanfte
Bewegungs-Erinnerung. Keine Bewertungen, keine Diagnosen: Die Texte
beschreiben, was gemessen ist. Liegt etwas weit draussen, steht hoechstens
der Satz "sprich das ggf. mit deinem Arzt ab" dabei.

ABGLEICH: ERSETZEN STATT ANHAENGEN

Schickt die App einen Zeitraum (von/bis) und eine Art (auch als leere Liste),
ersetzt der Server ALLES dieser Art in diesem Zeitraum. So verschwindet auch,
was in Health Connect geloescht oder von der Uhr nachtraeglich korrigiert
wurde -- und ein doppelter Abgleich zaehlt nichts doppelt.
"""
from __future__ import annotations

import json
import logging
import math
import os
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config

log = logging.getLogger("sarvis.gesundheit")

ORDNER: Path = config.DATEN / "gesundheit"
ZONE = ZoneInfo("Europe/Berlin")

ARTEN = ("schritte", "schlaf", "puls", "gewicht")
ARTEN_TEXT = {"schritte": "Schritte", "schlaf": "Schlaf", "puls": "Puls",
              "gewicht": "Gewicht"}
EINTRAEGE_MAX = 2000           # je Art und Anfrage
RUECKWIRKEND_MAX = 400         # Tage
TAKT_S = 60

VORGABE = {"ueberblick": True, "erinnerung": False, "schwelle": 2000, "tage": 3,
           "uhrzeit": "10:00"}

# Grenzen, ausserhalb derer "sprich das ggf. mit deinem Arzt ab" dabeisteht.
# Keine Diagnose -- nur: das liegt weit draussen.
RUHEPULS_UNTEN, RUHEPULS_OBEN = 40, 100
NACHTPULS_OBEN = 120
SCHLAF_WENIG_MIN = 5 * 60
GEWICHT_SPRUNG = 0.05          # 5 % in hoechstens 30 Tagen

ARZT = "Falls dir das ungewöhnlich vorkommt, sprich das ggf. mit deinem Arzt ab."

_sperre = threading.RLock()
_ruf: dict = {"sagen": None, "melden": None}

TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
TAGE_KURZ = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
          "August", "September", "Oktober", "November", "Dezember"]


def heute() -> date:
    return datetime.now(ZONE).date()


# --- Speicher -----------------------------------------------------------------

def _db_pfad() -> Path:
    return ORDNER / "gesundheit.sqlite"


def _ordner() -> None:
    ORDNER.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(ORDNER, 0o700)
    except OSError:
        pass


def _verbinden() -> sqlite3.Connection:
    _ordner()
    pfad = _db_pfad()
    if not pfad.exists():
        # Erst mit 600 anlegen, dann oeffnen -- nie ein Augenblick mit 644.
        # sqlite legt sein Journal mit denselben Rechten an wie die Datei.
        os.close(os.open(pfad, os.O_WRONLY | os.O_CREAT, 0o600))
    os.chmod(pfad, 0o600)
    db = sqlite3.connect(pfad, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS schritte (
            datum TEXT PRIMARY KEY, anzahl INTEGER NOT NULL,
            geraet TEXT, zeit REAL);
        CREATE TABLE IF NOT EXISTS schlaf (
            beginn TEXT PRIMARY KEY, ende TEXT NOT NULL, nacht TEXT NOT NULL,
            dauer_min INTEGER NOT NULL, tief_min INTEGER, leicht_min INTEGER,
            rem_min INTEGER, wach_min INTEGER, nickerchen INTEGER NOT NULL,
            geraet TEXT, zeit REAL);
        CREATE INDEX IF NOT EXISTS schlaf_nacht ON schlaf(nacht);
        CREATE TABLE IF NOT EXISTS puls (
            datum TEXT PRIMARY KEY, ruhe INTEGER,
            tag_min INTEGER, tag_max INTEGER, tag_mittel INTEGER,
            nacht_min INTEGER, nacht_max INTEGER, nacht_mittel INTEGER,
            geraet TEXT, zeit REAL);
        CREATE TABLE IF NOT EXISTS gewicht (
            zeit_mess TEXT PRIMARY KEY, datum TEXT NOT NULL, kg REAL NOT NULL,
            geraet TEXT, zeit REAL);
        CREATE INDEX IF NOT EXISTS gewicht_datum ON gewicht(datum);
        CREATE TABLE IF NOT EXISTS meta (schluessel TEXT PRIMARY KEY, wert TEXT);
    """)
    return db


def _json_lesen(datei: str, vorgabe):
    try:
        return json.loads((ORDNER / datei).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vorgabe


def _json_schreiben(datei: str, daten) -> None:
    _ordner()
    ziel = ORDNER / datei
    tmp = ziel.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    tmp.replace(ziel)


# --- Einstellungen ------------------------------------------------------------

def einstellungen() -> dict:
    e = dict(VORGABE)
    e.update({k: v for k, v in _json_lesen("einstellungen.json", {}).items()})
    return e


def einstellungen_setzen(**felder) -> dict:
    with _sperre:
        e = einstellungen()
        if felder.get("ueberblick") is not None:
            e["ueberblick"] = bool(felder["ueberblick"])
        if felder.get("erinnerung") is not None:
            e["erinnerung"] = bool(felder["erinnerung"])
        if felder.get("schwelle") is not None:
            e["schwelle"] = max(100, min(30000, int(float(felder["schwelle"]))))
        if felder.get("tage") is not None:
            e["tage"] = max(1, min(14, int(float(felder["tage"]))))
        if felder.get("uhrzeit"):
            hm = _uhrzeit(felder["uhrzeit"])
            if hm is None:
                raise ValueError("Uhrzeit unverständlich")
            e["uhrzeit"] = f"{hm[0]:02d}:{hm[1]:02d}"
        for k in ("letzte_erinnerung", "letzte_pruefung"):
            if k in felder:
                e[k] = felder[k]
        _json_schreiben("einstellungen.json", e)
    return e


def _uhrzeit(text) -> tuple[int, int] | None:
    t = str(text or "").strip().lower().replace("uhr", "").replace(".", ":").strip()
    try:
        if ":" in t:
            h, m = (int(x) for x in t.split(":", 1))
        else:
            h, m = int(t), 0
    except ValueError:
        return None
    if 0 <= h <= 23 and 0 <= m <= 59:
        return h, m
    return None


# --- Eingang pruefen ------------------------------------------------------------

def _datum(roh) -> date | None:
    try:
        return date.fromisoformat(str(roh or "")[:10])
    except ValueError:
        return None


def _zeitpunkt(roh) -> datetime | None:
    """ISO mit oder ohne Versatz -> Wanduhr Berlin ohne Zeitzone."""
    s = str(roh or "").strip()
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is not None:
        d = d.astimezone(ZONE).replace(tzinfo=None)
    return d.replace(microsecond=0)


def _ganz(roh, unten: float, oben: float) -> int | None:
    try:
        w = float(roh)
    except (TypeError, ValueError):
        return None
    if math.isnan(w) or not (unten <= w <= oben):
        return None
    return int(round(w))


def _schlaf_sauber(s) -> dict | None:
    if not isinstance(s, dict):
        return None
    b, e = _zeitpunkt(s.get("beginn")), _zeitpunkt(s.get("ende"))
    if b is None or e is None or e <= b or (e - b) > timedelta(hours=24):
        return None
    spanne = int((e - b).total_seconds() // 60)
    ph = s.get("phasen") if isinstance(s.get("phasen"), dict) else {}
    phasen = {k: _ganz(ph.get(k), 0, 1440) for k in ("tief", "leicht", "rem", "wach")}
    dauer = _ganz(s.get("dauer_min"), 0, 1440)
    if dauer is None:
        dauer = spanne - (phasen["wach"] or 0)
    dauer = max(0, min(dauer, spanne))
    # Nickerchen: kurz und am hellen Tag begonnen. Zaehlt nicht als Nacht.
    nickerchen = dauer < 180 and 9 <= b.hour < 20
    return {"beginn": b.isoformat(), "ende": e.isoformat(), "nacht": e.date().isoformat(),
            "dauer_min": dauer, "tief_min": phasen["tief"], "leicht_min": phasen["leicht"],
            "rem_min": phasen["rem"], "wach_min": phasen["wach"],
            "nickerchen": int(nickerchen)}


def _puls_sauber(p) -> dict | None:
    if not isinstance(p, dict):
        return None
    d = _datum(p.get("datum"))
    if d is None:
        return None
    zeile = {"datum": d.isoformat(), "ruhe": _ganz(p.get("ruhe"), 20, 230)}
    for teil in ("tag", "nacht"):
        x = p.get(teil) if isinstance(p.get(teil), dict) else {}
        for k in ("min", "max", "mittel"):
            zeile[f"{teil}_{k}"] = _ganz(x.get(k), 20, 250)
    if all(v is None for k, v in zeile.items() if k != "datum"):
        return None
    return zeile


# --- Abgleich vom Handy ---------------------------------------------------------

def abgleich(geraet: str, k: dict, jetzt_tag: date | None = None) -> dict:
    """Tageswerte uebernehmen. Mit von/bis wird je geschickter Art ersetzt."""
    if not isinstance(k, dict):
        raise ValueError("Körper muss ein Objekt sein")
    jetzt_tag = jetzt_tag or heute()
    von, bis = _datum(k.get("von")), _datum(k.get("bis"))
    if (k.get("von") or k.get("bis")) and (von is None or bis is None or von > bis):
        raise ValueError("von/bis müssen Daten JJJJ-MM-TT sein, von ≤ bis")
    if von is not None:
        von = max(von, jetzt_tag - timedelta(days=RUECKWIRKEND_MAX))
        bis = min(bis, jetzt_tag + timedelta(days=1))
    for art in ARTEN:
        if art in k and not isinstance(k[art], list):
            raise ValueError(f"{art} muss eine Liste sein")
        if len(k.get(art) or []) > EINTRAEGE_MAX:
            raise ValueError(f"{art}: höchstens {EINTRAEGE_MAX} Einträge je Anfrage")

    def im_rahmen(tag: date | None) -> bool:
        if tag is None:
            return False
        if von is not None:
            return von <= tag <= bis
        return jetzt_tag - timedelta(days=RUECKWIRKEND_MAX) <= tag <= jetzt_tag + timedelta(days=1)

    zeit = time.time()
    angenommen = {}
    verworfen = 0
    with _sperre:
        db = _verbinden()
        try:
            with db:
                if "schritte" in k:
                    if von is not None:
                        db.execute("DELETE FROM schritte WHERE datum BETWEEN ? AND ?",
                                   (von.isoformat(), bis.isoformat()))
                    n = 0
                    for s in k["schritte"]:
                        d = _datum(s.get("datum")) if isinstance(s, dict) else None
                        a = _ganz(s.get("anzahl"), 0, 150000) if isinstance(s, dict) else None
                        if not im_rahmen(d) or a is None:
                            verworfen += 1
                            continue
                        db.execute("INSERT OR REPLACE INTO schritte VALUES (?,?,?,?)",
                                   (d.isoformat(), a, geraet, zeit))
                        n += 1
                    angenommen["schritte"] = n
                if "schlaf" in k:
                    if von is not None:
                        db.execute("DELETE FROM schlaf WHERE nacht BETWEEN ? AND ?",
                                   (von.isoformat(), bis.isoformat()))
                    n = 0
                    for roh in k["schlaf"]:
                        s = _schlaf_sauber(roh)
                        if s is None or not im_rahmen(date.fromisoformat(s["nacht"])):
                            verworfen += 1
                            continue
                        db.execute("INSERT OR REPLACE INTO schlaf VALUES "
                                   "(?,?,?,?,?,?,?,?,?,?,?)",
                                   (s["beginn"], s["ende"], s["nacht"], s["dauer_min"],
                                    s["tief_min"], s["leicht_min"], s["rem_min"],
                                    s["wach_min"], s["nickerchen"], geraet, zeit))
                        n += 1
                    angenommen["schlaf"] = n
                if "puls" in k:
                    if von is not None:
                        db.execute("DELETE FROM puls WHERE datum BETWEEN ? AND ?",
                                   (von.isoformat(), bis.isoformat()))
                    n = 0
                    for roh in k["puls"]:
                        p = _puls_sauber(roh)
                        if p is None or not im_rahmen(date.fromisoformat(p["datum"])):
                            verworfen += 1
                            continue
                        db.execute("INSERT OR REPLACE INTO puls VALUES (?,?,?,?,?,?,?,?,?,?)",
                                   (p["datum"], p["ruhe"], p["tag_min"], p["tag_max"],
                                    p["tag_mittel"], p["nacht_min"], p["nacht_max"],
                                    p["nacht_mittel"], geraet, zeit))
                        n += 1
                    angenommen["puls"] = n
                if "gewicht" in k:
                    if von is not None:
                        db.execute("DELETE FROM gewicht WHERE datum BETWEEN ? AND ?",
                                   (von.isoformat(), bis.isoformat()))
                    n = 0
                    for roh in k["gewicht"]:
                        z = _zeitpunkt(roh.get("zeit")) if isinstance(roh, dict) else None
                        try:
                            kg = float(roh.get("kg"))
                        except (TypeError, ValueError, AttributeError):
                            kg = float("nan")
                        if z is None or not im_rahmen(z.date()) or not (20 <= kg <= 350):
                            verworfen += 1
                            continue
                        db.execute("INSERT OR REPLACE INTO gewicht VALUES (?,?,?,?,?)",
                                   (z.isoformat(), z.date().isoformat(), round(kg, 2),
                                    geraet, zeit))
                        n += 1
                    angenommen["gewicht"] = n
                db.execute("INSERT OR REPLACE INTO meta VALUES ('zuletzt', ?)", (str(zeit),))
        finally:
            db.close()
    log.info("Gesundheit von %s: %s angenommen, %d verworfen%s", geraet,
             ", ".join(f"{a} {n}" for a, n in angenommen.items()) or "nichts", verworfen,
             f" (Zeitraum {von}–{bis})" if von else "")
    return {"gut": True, "angenommen": angenommen, "verworfen": verworfen, "stand": zeit}


def stand() -> dict:
    if not _db_pfad().exists():
        return {"zuletzt": None, "voll_noetig": True, "arten": {}}
    with _sperre:
        db = _verbinden()
        try:
            z = db.execute("SELECT wert FROM meta WHERE schluessel='zuletzt'").fetchone()
            arten = {}
            for art, spalte in (("schritte", "datum"), ("schlaf", "nacht"),
                                ("puls", "datum"), ("gewicht", "datum")):
                r = db.execute(f"SELECT COUNT(*), MIN({spalte}), MAX({spalte}) FROM {art}").fetchone()
                if r[0]:
                    arten[art] = {"anzahl": r[0], "erster": r[1], "letzter": r[2]}
        finally:
            db.close()
    zuletzt = float(z[0]) if z else None
    return {"zuletzt": zuletzt, "voll_noetig": zuletzt is None, "arten": arten}


def loeschen(arten: list | None = None) -> dict:
    """Alles (arten None) oder einzelne Arten vom Server loeschen."""
    with _sperre:
        if not _db_pfad().exists():
            return {}
        if not arten:
            db = _verbinden()
            try:
                zahlen = {a: db.execute(f"SELECT COUNT(*) FROM {a}").fetchone()[0] for a in ARTEN}
            finally:
                db.close()
            for endung in ("", "-journal", "-wal", "-shm"):
                try:
                    Path(str(_db_pfad()) + endung).unlink()
                except FileNotFoundError:
                    pass
            e = einstellungen()
            e.pop("letzte_erinnerung", None)
            _json_schreiben("einstellungen.json", e)
            return zahlen
        zahlen = {}
        db = _verbinden()
        try:
            with db:
                for a in arten:
                    if a in ARTEN:
                        zahlen[a] = db.execute(f"DELETE FROM {a}").rowcount
            db.execute("VACUUM")
        finally:
            db.close()
        return zahlen


# --- Lesen ------------------------------------------------------------------------

def _zeilen(sql: str, *werte) -> list[dict]:
    if not _db_pfad().exists():
        return []
    with _sperre:
        db = _verbinden()
        try:
            return [dict(r) for r in db.execute(sql, werte).fetchall()]
        finally:
            db.close()


def naechte(von: date, bis: date) -> list[dict]:
    """Je Nacht (Datum des Aufwachens) eine Zeile; Nickerchen getrennt gezaehlt."""
    roh = _zeilen("SELECT * FROM schlaf WHERE nacht BETWEEN ? AND ? ORDER BY beginn",
                  von.isoformat(), bis.isoformat())
    je = {}
    for s in roh:
        n = je.setdefault(s["nacht"], {"nacht": date.fromisoformat(s["nacht"]), "dauer_min": 0,
                                       "beginn": None, "ende": None, "tief_min": None,
                                       "leicht_min": None, "rem_min": None, "wach_min": None,
                                       "nickerchen_min": 0, "teile": 0})
        if s["nickerchen"]:
            n["nickerchen_min"] += s["dauer_min"]
            continue
        n["dauer_min"] += s["dauer_min"]
        n["teile"] += 1
        b, e = datetime.fromisoformat(s["beginn"]), datetime.fromisoformat(s["ende"])
        n["beginn"] = b if n["beginn"] is None else min(n["beginn"], b)
        n["ende"] = e if n["ende"] is None else max(n["ende"], e)
        for k in ("tief_min", "leicht_min", "rem_min", "wach_min"):
            if s[k] is not None:
                n[k] = (n[k] or 0) + s[k]
    return [n for n in sorted(je.values(), key=lambda x: x["nacht"]) if n["teile"]]


def schritte_tage(von: date, bis: date) -> list[dict]:
    return [{"datum": date.fromisoformat(r["datum"]), "anzahl": r["anzahl"]}
            for r in _zeilen("SELECT datum, anzahl FROM schritte WHERE datum BETWEEN ? AND ? "
                             "ORDER BY datum", von.isoformat(), bis.isoformat())]


def puls_tage(von: date, bis: date) -> list[dict]:
    raus = []
    for r in _zeilen("SELECT * FROM puls WHERE datum BETWEEN ? AND ? ORDER BY datum",
                     von.isoformat(), bis.isoformat()):
        r["datum"] = date.fromisoformat(r["datum"])
        raus.append(r)
    return raus


def gewichte(von: date, bis: date) -> list[dict]:
    return [{"zeit": datetime.fromisoformat(r["zeit_mess"]), "datum": date.fromisoformat(r["datum"]),
             "kg": r["kg"]}
            for r in _zeilen("SELECT zeit_mess, datum, kg FROM gewicht WHERE datum BETWEEN ? AND ? "
                             "ORDER BY zeit_mess", von.isoformat(), bis.isoformat())]


def letztes_datum(art: str, bis: date) -> date | None:
    spalte = "nacht" if art == "schlaf" else "datum"
    bedingung = " AND nickerchen = 0" if art == "schlaf" else ""
    r = _zeilen(f"SELECT MAX({spalte}) AS m FROM {art} WHERE {spalte} <= ?{bedingung}",
                bis.isoformat())
    return date.fromisoformat(r[0]["m"]) if r and r[0]["m"] else None


# --- Woerter ------------------------------------------------------------------------

def dauer_text(minuten: float) -> str:
    """'7 Stunden 5 Minuten' -- ausgeschrieben, weil es vorgelesen wird."""
    m = int(round(abs(minuten)))
    h, m = divmod(m, 60)
    teile = []
    if h:
        teile.append(f"{h} Stunde{'n' if h != 1 else ''}")
    if m or not h:
        teile.append(f"{m} Minute{'n' if m != 1 else ''}")
    return " ".join(teile)


def dauer_kurz(minuten: float) -> str:
    m = int(round(minuten))
    return f"{m // 60}:{m % 60:02d} h"


def zahl(n: float, stellen: int = 0) -> str:
    if stellen:
        return f"{n:,.{stellen}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{int(round(n)):,}".replace(",", ".")


def uhr(d: datetime) -> str:
    return f"{d.hour}:{d.minute:02d}"


def gross(s: str) -> str:
    """Erster Buchstabe gross -- anders als str.capitalize() bleibt der Rest."""
    return s[:1].upper() + s[1:]


def nacht_in(d: date, bezug: date | None = None) -> str:
    """'Letzte Nacht' / 'In der Nacht auf Montag, 1. Dezember' -- als Satzanfang."""
    t = nacht_text(d, bezug)
    return gross(t) if t.endswith("Nacht") else "In der " + t[4:]


def tag_text(d: date, bezug: date | None = None) -> str:
    bezug = bezug or heute()
    if d == bezug:
        return "heute"
    if d == bezug - timedelta(days=1):
        return "gestern"
    return f"{TAGE[d.weekday()]}, {d.day}. {MONATE[d.month - 1]}"


def nacht_text(d: date, bezug: date | None = None) -> str:
    """Nacht, die am Morgen von d endet."""
    bezug = bezug or heute()
    if d == bezug:
        return "letzte Nacht"
    if d == bezug - timedelta(days=1):
        return "vorletzte Nacht"
    return f"die Nacht auf {TAGE[d.weekday()]}, {d.day}. {MONATE[d.month - 1]}"


def _mehr_weniger(diff: float, einheit_text) -> str:
    if abs(diff) < 1e-9:
        return "genauso viel wie"
    return f"{einheit_text(abs(diff))} {'mehr' if diff > 0 else 'weniger'} als"


def _unterschied(diff: float, einheit_text) -> str:
    if abs(diff) < 1e-9:
        return "genauso viel"
    return f"{einheit_text(abs(diff))} {'mehr' if diff > 0 else 'weniger'}"


def _steigung(werte: list[tuple[float, float]]) -> float | None:
    """Kleinste Quadrate: Aenderung je Tag. werte: (tag_index, wert)."""
    if len(werte) < 4:
        return None
    n = len(werte)
    mx = sum(x for x, _ in werte) / n
    my = sum(y for _, y in werte) / n
    nenner = sum((x - mx) ** 2 for x, _ in werte)
    if not nenner:
        return None
    return sum((x - mx) * (y - my) for x, y in werte) / nenner


def _tendenz(werte: list[tuple[date, float]], schwelle: float, einheit_text, wort: str) -> str:
    """Satz zur Richtung ueber den Zeitraum -- oder "" bei zu wenig Werten."""
    if len(werte) < 10:          # unter zehn Werten ist eine Richtung nur Rauschen
        return ""
    x0 = werte[0][0]
    s = _steigung([((d - x0).days, w) for d, w in werte])
    if s is None:
        return ""
    gesamt = s * (werte[-1][0] - x0).days
    if abs(gesamt) < schwelle:
        return f"Tendenz: {wort} bleibt etwa gleich."
    return (f"Tendenz: {wort} {'steigt' if gesamt > 0 else 'sinkt'} über den Zeitraum "
            f"um etwa {einheit_text(abs(gesamt))}.")


# --- Zeitraeume --------------------------------------------------------------------

ZEITRAEUME = ["letzte_nacht", "heute", "gestern", "diese_woche", "letzte_woche",
              "dieser_monat", "letzter_monat", "7_tage", "14_tage", "30_tage", "90_tage",
              "365_tage"]


def zeitraum(name: str = "", von=None, bis=None, bezug: date | None = None) -> tuple[date, date, str]:
    """(von, bis, Bezeichnung). Einzelne Tage haben von == bis."""
    t = bezug or heute()
    v, b = _datum(von), _datum(bis)
    if v or b:
        v = v or b
        b = b or t
        if v > b:
            v, b = b, v
        if v == b:
            return v, b, tag_text(v, t)
        return v, b, f"{v.day}.{v.month}. bis {b.day}.{b.month}.{b.year}"
    name = (name or "").strip()
    if name in ("letzte_nacht", "heute"):
        return t, t, "letzte Nacht" if name == "letzte_nacht" else "heute"
    if name == "gestern":
        return t - timedelta(days=1), t - timedelta(days=1), "gestern"
    if name == "diese_woche":
        return t - timedelta(days=t.weekday()), t, "diese Woche"
    if name == "letzte_woche":
        mo = t - timedelta(days=t.weekday() + 7)
        return mo, mo + timedelta(days=6), "letzte Woche"
    if name == "dieser_monat":
        return t.replace(day=1), t, f"im {MONATE[t.month - 1]}"
    if name == "letzter_monat":
        ende = t.replace(day=1) - timedelta(days=1)
        return ende.replace(day=1), ende, f"im {MONATE[ende.month - 1]}"
    if name.endswith("_tage"):
        try:
            n = max(1, min(400, int(name.split("_")[0])))
        except ValueError:
            n = 7
        return t - timedelta(days=n - 1), t, f"in den letzten {n} Tagen"
    return t, t, "heute"


# --- Antworten je Art --------------------------------------------------------------

def schlaf_antwort(von: date, bis: date, name: str, bezug: date | None = None) -> dict:
    """Text + Werte fuers Diagramm. Einzeltag: die Nacht, die an dem Morgen endet."""
    t = bezug or heute()
    if von == bis:
        liste = naechte(von, bis)
        hinweis = ""
        if not liste:
            letzte = letztes_datum("schlaf", bis)
            if letzte is None:
                return {"text": "Ich habe noch keine Schlafdaten von der Uhr.", "punkte": []}
            hinweis = f"Für {nacht_text(von, t)} liegen noch keine Schlafdaten vor. "
            liste = naechte(letzte, letzte)
        n = liste[0]
        teile = [f"{hinweis}{gross(nacht_text(n['nacht'], t))}: {dauer_text(n['dauer_min'])} "
                 f"geschlafen, von {uhr(n['beginn'])} bis {uhr(n['ende'])} Uhr."]
        phasen = [(k, w) for k, w in (("Tiefschlaf", n["tief_min"]), ("REM", n["rem_min"]),
                                     ("leichter Schlaf", n["leicht_min"]), ("wach", n["wach_min"]))
                  if w is not None]
        if phasen:
            teile.append("Phasen: " + ", ".join(f"{k} {dauer_text(w)}" for k, w in phasen) + ".")
        if n["teile"] > 1:
            teile.append(f"Der Schlaf war in {n['teile']} Abschnitte unterbrochen.")
        if n["nickerchen_min"]:
            teile.append(f"Dazu ein Nickerchen von {dauer_text(n['nickerchen_min'])}.")
        davor = naechte(n["nacht"] - timedelta(days=7), n["nacht"] - timedelta(days=1))
        if davor:
            schnitt = sum(x["dauer_min"] for x in davor) / len(davor)
            teile.append(f"Das ist {_mehr_weniger(n['dauer_min'] - schnitt, dauer_text)} dein "
                         f"Schnitt der {len(davor)} Nächte davor ({dauer_text(schnitt)}).")
        return {"text": " ".join(teile), "punkte": [], "werte": n}
    liste = naechte(von, bis)
    if not liste:
        return {"text": f"Für {name} habe ich keine Schlafdaten.", "punkte": []}
    schnitt = sum(n["dauer_min"] for n in liste) / len(liste)
    kurz = min(liste, key=lambda n: n["dauer_min"])
    lang = max(liste, key=lambda n: n["dauer_min"])
    teile = [f"Schlaf {name}: {len(liste)} Nächte erfasst, im Schnitt {dauer_text(schnitt)}. "
             f"Am kürzesten {nacht_text(kurz['nacht'], t)} mit {dauer_text(kurz['dauer_min'])}, "
             f"am längsten {nacht_text(lang['nacht'], t)} mit {dauer_text(lang['dauer_min'])}."]
    beginne = [n["beginn"] for n in liste]
    # Einschlafzeit im Mittel -- um Mitternacht herum gerechnet.
    mitte = sum(((b.hour * 60 + b.minute + 720) % 1440) for b in beginne) / len(beginne)
    m = int(round(mitte - 720)) % 1440
    teile.append(f"Eingeschlafen im Mittel um {m // 60}:{m % 60:02d} Uhr.")
    tief = [n["tief_min"] for n in liste if n["tief_min"] is not None]
    if tief:
        teile.append(f"Tiefschlaf im Schnitt {dauer_text(sum(tief) / len(tief))} je Nacht.")
    tend = _tendenz([(n["nacht"], n["dauer_min"]) for n in liste], 15, dauer_text, "die Schlafdauer")
    if tend:
        teile.append(tend)
    arzt = len(liste) >= 5 and schnitt < SCHLAF_WENIG_MIN
    return {"text": " ".join(teile), "schnitt": schnitt, "arzt": arzt,
            "punkte": [{"name": f"{TAGE_KURZ[n['nacht'].weekday()]} {n['nacht'].day}.{n['nacht'].month}.",
                        "datum": n["nacht"], "wert": round(n["dauer_min"] / 60, 2),
                        "wert2": round(n["tief_min"] / 60, 2) if n["tief_min"] is not None else None}
                       for n in liste]}


def schritte_antwort(von: date, bis: date, name: str, bezug: date | None = None) -> dict:
    t = bezug or heute()
    liste = schritte_tage(von, bis)
    if von == bis:
        if not liste:
            letzte = letztes_datum("schritte", bis)
            if letzte is None:
                return {"text": "Ich habe noch keine Schrittzahlen von der Uhr.", "punkte": []}
            return {"text": f"Für {tag_text(von, t)} liegen noch keine Schritte vor; zuletzt "
                            f"erfasst ist {tag_text(letzte, t)}.", "punkte": []}
        a = liste[0]["anzahl"]
        teile = [f"{gross(tag_text(von, t))}: {zahl(a)} Schritte"
                 + (" (bis zum letzten Abgleich)." if von == t else ".")]
        davor = schritte_tage(von - timedelta(days=7), von - timedelta(days=1))
        if davor and von != t:
            schnitt = sum(x["anzahl"] for x in davor) / len(davor)
            teile.append(f"Das ist {_mehr_weniger(a - schnitt, zahl)} dein Schnitt der "
                         f"{len(davor)} Tage davor ({zahl(schnitt)}).")
        return {"text": " ".join(teile), "punkte": []}
    if not liste:
        return {"text": f"Für {name} habe ich keine Schrittzahlen.", "punkte": []}
    summe = sum(x["anzahl"] for x in liste)
    # Der laufende Tag zaehlt in die Summe, nicht in den Schnitt.
    voll = [x for x in liste if x["datum"] != t] or liste
    schnitt = sum(x["anzahl"] for x in voll) / len(voll)
    best = max(liste, key=lambda x: x["anzahl"])
    wenig = min(voll, key=lambda x: x["anzahl"])
    teile = [f"Schritte {name}: zusammen {zahl(summe)} an {len(liste)} Tagen, im Schnitt "
             f"{zahl(schnitt)} am Tag. Am meisten {tag_text(best['datum'], t)} mit "
             f"{zahl(best['anzahl'])}, am wenigsten {tag_text(wenig['datum'], t)} mit "
             f"{zahl(wenig['anzahl'])}."]
    zehn = sum(1 for x in liste if x["anzahl"] >= 10000)
    if zehn:
        teile.append(f"An {zehn} {'Tag' if zehn == 1 else 'Tagen'} waren es 10.000 oder mehr.")
    tend = _tendenz([(x["datum"], x["anzahl"]) for x in voll], max(500, schnitt * 0.1),
                    zahl, "die Schrittzahl je Tag")
    if tend:
        teile.append(tend)
    return {"text": " ".join(teile), "schnitt": schnitt, "summe": summe,
            "punkte": [{"name": f"{TAGE_KURZ[x['datum'].weekday()]} {x['datum'].day}.{x['datum'].month}.",
                        "datum": x["datum"], "wert": x["anzahl"]} for x in liste]}


def puls_antwort(von: date, bis: date, name: str, bezug: date | None = None) -> dict:
    t = bezug or heute()
    liste = puls_tage(von, bis)
    if von == bis:
        hinweis = ""
        if not liste:
            letzte = letztes_datum("puls", bis)
            if letzte is None:
                return {"text": "Ich habe noch keine Pulswerte von der Uhr.", "punkte": []}
            hinweis = f"Für {tag_text(von, t)} liegen noch keine Pulswerte vor. "
            liste = puls_tage(letzte, letzte)
        p = liste[0]
        teile = [hinweis.strip()] if hinweis else []
        if p["nacht_mittel"] is not None:
            teile.append(f"{nacht_in(p['datum'], t)} lag dein Puls im Mittel bei "
                         f"{p['nacht_mittel']}, zwischen {p['nacht_min']} und {p['nacht_max']} "
                         "Schlägen pro Minute.")
        if p["ruhe"] is not None:
            teile.append(f"Ruhepuls {tag_text(p['datum'], t)}: {p['ruhe']}.")
        if p["tag_mittel"] is not None:
            teile.append(f"Tagsüber im Mittel {p['tag_mittel']}, von {p['tag_min']} bis {p['tag_max']}.")
        davor = [x["ruhe"] for x in puls_tage(p["datum"] - timedelta(days=7),
                                              p["datum"] - timedelta(days=1)) if x["ruhe"]]
        if davor and p["ruhe"] is not None:
            s = sum(davor) / len(davor)
            teile.append(f"Der Ruhepuls der {len(davor)} Tage davor lag im Schnitt bei {zahl(s)}.")
        arzt = ((p["ruhe"] is not None and not RUHEPULS_UNTEN <= p["ruhe"] <= RUHEPULS_OBEN)
                or (p["nacht_max"] or 0) > NACHTPULS_OBEN)
        return {"text": " ".join(teile), "punkte": [], "arzt": arzt}
    if not liste:
        return {"text": f"Für {name} habe ich keine Pulswerte.", "punkte": []}
    ruhe = [x["ruhe"] for x in liste if x["ruhe"] is not None]
    nacht = [x["nacht_mittel"] for x in liste if x["nacht_mittel"] is not None]
    teile = [f"Puls {name}:"]
    if ruhe:
        teile.append(f"Ruhepuls im Schnitt {zahl(sum(ruhe) / len(ruhe))}, zwischen {min(ruhe)} "
                     f"und {max(ruhe)}.")
    if nacht:
        teile.append(f"Nachts im Mittel {zahl(sum(nacht) / len(nacht))} Schläge pro Minute.")
    tend = _tendenz([(x["datum"], x["ruhe"]) for x in liste if x["ruhe"] is not None], 2.5,
                    lambda w: f"{zahl(w)} Schläge", "der Ruhepuls")
    if tend:
        teile.append(tend)
    arzt = bool(ruhe) and (sum(ruhe) / len(ruhe) > RUHEPULS_OBEN or sum(ruhe) / len(ruhe) < RUHEPULS_UNTEN)
    return {"text": " ".join(teile), "arzt": arzt,
            "punkte": [{"name": f"{TAGE_KURZ[x['datum'].weekday()]} {x['datum'].day}.{x['datum'].month}.",
                        "datum": x["datum"], "wert": x["ruhe"], "wert2": x["nacht_mittel"]}
                       for x in liste if x["ruhe"] is not None or x["nacht_mittel"] is not None]}


def gewicht_antwort(von: date, bis: date, name: str, bezug: date | None = None) -> dict:
    t = bezug or heute()
    liste = gewichte(von, bis)
    if von == bis or len(liste) < 2:
        if not liste:
            alle = gewichte(t - timedelta(days=RUECKWIRKEND_MAX), bis)
            if not alle:
                return {"text": "Ich habe noch keine Gewichtsmessungen.", "punkte": []}
            g = alle[-1]
            return {"text": f"Für {name} gibt es keine Messung. Zuletzt gewogen "
                            f"{tag_text(g['datum'], t)}: {zahl(g['kg'], 1)} kg.", "punkte": []}
        g = liste[-1]
        return {"text": f"Gewicht {tag_text(g['datum'], t)}: {zahl(g['kg'], 1)} kg.", "punkte": []}
    erste, letzte = liste[0], liste[-1]
    diff = letzte["kg"] - erste["kg"]
    teile = [f"Gewicht {name}: {len(liste)} Messungen, von {zahl(erste['kg'], 1)} kg "
             f"({tag_text(erste['datum'], t)}) auf {zahl(letzte['kg'], 1)} kg "
             f"({tag_text(letzte['datum'], t)})"
             + (", also unverändert." if abs(diff) < 0.05 else
                f", das sind {zahl(abs(diff), 1)} kg {'mehr' if diff > 0 else 'weniger'}.")]
    kgs = [g["kg"] for g in liste]
    teile.append(f"Niedrigster Wert {zahl(min(kgs), 1)} kg, höchster {zahl(max(kgs), 1)} kg.")
    tend = _tendenz([(g["datum"], g["kg"]) for g in liste], 0.5,
                    lambda w: f"{zahl(w, 1)} kg", "das Gewicht")
    if tend:
        teile.append(tend)
    tage = max(1, (letzte["datum"] - erste["datum"]).days)
    arzt = tage <= 30 and abs(diff) / erste["kg"] > GEWICHT_SPRUNG
    # Je Tag die letzte Messung -- fuers Diagramm.
    je_tag = {}
    for g in liste:
        je_tag[g["datum"]] = g["kg"]
    return {"text": " ".join(teile), "arzt": arzt,
            "punkte": [{"name": f"{d.day}.{d.month}.", "datum": d, "wert": kg}
                       for d, kg in sorted(je_tag.items())]}


def vergleich_text(art: str, von: date, bis: date, bezug: date | None = None) -> str:
    """Gleich langer Zeitraum direkt davor."""
    laenge = (bis - von).days + 1
    v2, b2 = von - timedelta(days=laenge), von - timedelta(days=1)
    if art == "schlaf":
        a, b = naechte(von, bis), naechte(v2, b2)
        if not a or not b:
            return ""
        sa = sum(n["dauer_min"] for n in a) / len(a)
        sb = sum(n["dauer_min"] for n in b) / len(b)
        return (f"Im Vergleich zu den {laenge} Tagen davor ({dauer_text(sb)} im Schnitt) "
                f"schläfst du {_unterschied(sa - sb, dauer_text)} je Nacht.")
    if art == "schritte":
        t = bezug or heute()
        a = [x for x in schritte_tage(von, bis) if x["datum"] != t]
        b = schritte_tage(v2, b2)
        if not a or not b:
            return ""
        sa = sum(x["anzahl"] for x in a) / len(a)
        sb = sum(x["anzahl"] for x in b) / len(b)
        return (f"In den {laenge} Tagen davor waren es im Schnitt {zahl(sb)} am Tag, jetzt "
                f"{_unterschied(sa - sb, zahl)}.")
    if art == "puls":
        a = [x["ruhe"] for x in puls_tage(von, bis) if x["ruhe"]]
        b = [x["ruhe"] for x in puls_tage(v2, b2) if x["ruhe"]]
        if not a or not b:
            return ""
        return (f"Ruhepuls in den {laenge} Tagen davor im Schnitt {zahl(sum(b) / len(b))}, "
                f"jetzt {zahl(sum(a) / len(a))}.")
    if art == "gewicht":
        a, b = gewichte(von, bis), gewichte(v2, b2)
        if not a or not b:
            return ""
        ma = sum(g["kg"] for g in a) / len(a)
        mb = sum(g["kg"] for g in b) / len(b)
        return (f"Im Mittel {zahl(ma, 1)} kg, in den {laenge} Tagen davor {zahl(mb, 1)} kg.")
    return ""


ANTWORTEN = {"schlaf": schlaf_antwort, "schritte": schritte_antwort,
             "puls": puls_antwort, "gewicht": gewicht_antwort}


# --- Morgen-Ueberblick ---------------------------------------------------------------

def ueberblick_schlaf(tag: date) -> dict | None:
    """Ein Satz zur Nacht auf `tag` -- oder None (aus, keine Daten)."""
    if not einstellungen().get("ueberblick"):
        return None
    liste = naechte(tag, tag)
    if not liste:
        return None
    n = liste[0]
    davor = naechte(tag - timedelta(days=7), tag - timedelta(days=1))
    satz = f"Du hast {dauer_text(n['dauer_min'])} geschlafen"
    dazu = ""
    if davor:
        schnitt = sum(x["dauer_min"] for x in davor) / len(davor)
        diff = n["dauer_min"] - schnitt
        if abs(diff) < 10:
            satz += ", etwa so lang wie im Schnitt der letzten Nächte"
            dazu = "wie im Schnitt"
        else:
            satz += (f", {dauer_text(abs(diff))} "
                     f"{'mehr' if diff > 0 else 'weniger'} als im Schnitt der letzten "
                     f"{len(davor)} Nächte")
            dazu = f"{'+' if diff > 0 else '−'}{int(round(abs(diff)))} min zum Schnitt"
    return {"satz": satz + ".", "zeile": f"{dauer_text(n['dauer_min'])}, {uhr(n['beginn'])}–{uhr(n['ende'])} Uhr",
            "kennzahl": (dauer_kurz(n["dauer_min"]), "Schlaf", dazu)}


# --- Bewegungs-Erinnerung --------------------------------------------------------------

def erinnerung_faellig(t: date | None = None) -> dict | None:
    """Alle der letzten N vollen Tage unter der Schwelle -> Meldung, sonst None.

    Fehlt ein Tag ganz, wird nicht erinnert: keine Daten heisst nicht
    "nicht bewegt" (Uhr nicht getragen, App nicht gelaufen).
    """
    t = t or heute()
    e = einstellungen()
    if not e.get("erinnerung"):
        return None
    n, schwelle = int(e["tage"]), int(e["schwelle"])
    letzte = _datum(e.get("letzte_erinnerung"))
    if letzte and (t - letzte).days < n:
        return None
    tage = schritte_tage(t - timedelta(days=n), t - timedelta(days=1))
    if len(tage) < n or any(x["anzahl"] >= schwelle for x in tage):
        return None
    zeitraum_ = "gestern" if n == 1 else f"seit {n} Tagen"
    return {"titel": "Kleiner Anstupser",
            "text": f"{gross(zeitraum_)} jeweils unter {zahl(schwelle)} Schritten. "
                    "Vielleicht heute eine kleine Runde an die frische Luft?",
            "tage": n}


async def erinnerung_durchgang(jetzt: datetime | None = None) -> dict | None:
    """Einmal am Tag ab der eingestellten Uhrzeit pruefen und ggf. melden."""
    import asyncio
    jetzt = jetzt or datetime.now(ZONE).replace(tzinfo=None)
    e = einstellungen()
    if not e.get("erinnerung"):
        return None
    hm = _uhrzeit(e.get("uhrzeit")) or (10, 0)
    if (jetzt.hour, jetzt.minute) < hm or e.get("letzte_pruefung") == jetzt.date().isoformat():
        return None
    m = await asyncio.to_thread(erinnerung_faellig, jetzt.date())
    felder = {"letzte_pruefung": jetzt.date().isoformat()}
    if m is not None:
        felder["letzte_erinnerung"] = jetzt.date().isoformat()
    await asyncio.to_thread(lambda: einstellungen_setzen(**felder))
    if m is None:
        return None
    if _ruf["melden"] is not None:
        try:
            _ruf["melden"](m["titel"], m["text"])
        except Exception as fehler:
            log.warning("Bewegungs-Erinnerung nicht verschickt: %s", fehler)
    log.info("Bewegungs-Erinnerung verschickt (%d Tage)", m["tage"])
    return m


def einrichten(sagen=None, melden=None) -> None:
    """Aus werkzeuge/__init__.bauen: wie Sarvis von selbst meldet."""
    _ruf["sagen"] = sagen
    _ruf["melden"] = melden


async def wache() -> None:
    import asyncio
    while True:
        try:
            await erinnerung_durchgang()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("Bewegungs-Erinnerung: %s: %s", type(e).__name__, e)
        await asyncio.sleep(TAKT_S)

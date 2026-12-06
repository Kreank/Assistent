"""Fotos durchsuchen (seit 06.12.2026, Fahrplan Etappe 10).

Vertrag mit der App: einsatz/AENDERUNG-APP-FOTOS-2026-12-06.md.

"Zeig mir das Foto vom Zaehlerstand letzten Winter", "das Bild mit dem roten
Auto", "Fotos von letzter Woche in Potsdam".

DAS ORIGINAL BLEIBT AUF DEM HANDY

Die App schickt je Foto nur: ihre Kennung (MediaStore), Aufnahmezeit, den
Ort auf rund 100 m gerundet (falls das Foto einen hat), Groesse, Album --
und eine Vorschau mit hoechstens 512 px. Kein Dateiname, kein Pfad, kein
Original. Antippen im Ergebnis oeffnet das Original auf dem Handy.

WAS HIER LIEGT -- /srv/data/sarvis/fotos/ (Ordner 700, Dateien 600)

    index.db              sqlite: je Foto Daten, Beschreibung, Text, Vektor
    vorschau/<g>/<id>.jpg die 512-px-Vorschau, neu kodiert (ohne EXIF)
    blaetter/*.html       Ergebnisblaetter, nach einem Tag weg

Alles davon ist aus dem Handy wiederherstellbar (ein neuer voller Abgleich
plus ein paar Naechte Rechenzeit).

DIE VORSCHAUBILDER GEHEN NIRGENDWOHIN

Beschrieben wird lokal: minicpm-v4.5 (ein Satz + Stichwoerter), glm-ocr
(Text auf dem Bild, nur wenn minicpm Text sieht), bge-m3 (Einbettung).
Alles ueber Ollama auf 127.0.0.1, also auf der eigenen Grafikkarte. An den
Kopf (Claude) geht ein Vorschaubild NUR ueber foto_ansehen, und das ist
fuer die eine ausdrueckliche Frage "was ist auf dem Foto?" gedacht. Die
Koordinaten eines Fotos gehen nie an einen Ortsdienst: Ein Ortsname
("Potsdam") wird aus Saschas FRAGE aufgeloest, nicht aus den Fotos.

VORRANG AUF DER GRAFIKKARTE

Die Beschreibung laeuft nur, wenn Sarvis die Karte nicht braucht
(sarvis/vorrang.py): nachts nach RUHE_NACHT_S Stille, tagsueber erst nach
RUHE_TAG_S. Dazu muss genug Grafikspeicher frei sein und kein fremdes
Ollama-Modell geladen. Gearbeitet wird in Haeppchen; vor jedem Bild wird
neu geprueft, und waehrend ein Bild laeuft, bricht ein Gespraechsbeginn
die Anfrage sofort ab und entlaedt die Modelle.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import httpx
import numpy as np

from . import config, vorrang

log = logging.getLogger("sarvis.fotos")

ORDNER: Path = config.DATEN / "fotos"

OLLAMA = "http://127.0.0.1:11434"
BILD_MODELL = "minicpm-v4.5"
OCR_MODELL = "glm-ocr"
EINBETT_MODELL = "bge-m3"
UNSERE_MODELLE = (BILD_MODELL, OCR_MODELL, EINBETT_MODELL)

# Grenzen fuer die App
FOTOS_MAX = 100_000            # je Geraet
JE_ANFRAGE_MAX = 2000          # Eintraege je POST /fotos/abgleich
VORSCHAU_MAX = 600 * 1024      # Bytes, die die App je Vorschau schicken darf
KANTE = 512                    # laengste Kante der Vorschau
BLATT_KANTE = 300              # Vorschau im Ergebnisblatt
BLATT_TAGE = 1.0

# Arbeitstakt
NACHT = (0, 7)                 # Stunden [von, bis)
RUHE_NACHT_S = 120.0           # so lange still, dann nachts los
RUHE_TAG_S = 15 * 60.0         # tagsueber erst nach einer Viertelstunde Ruhe
TAKT_S = 30.0
HAEPPCHEN = 12                 # Bilder je Haeppchen, dann neu pruefen
VRAM_NOETIG_MB = 5900          # minicpm-v4.5 belegt geladen rund 5,5 GB
GPU_ANTEIL_MIN = 0.70          # darunter rechnet das Bildmodell zu viel auf der CPU
FEHLER_MAX = 3
HALTEN = "30s"                 # Ollama keep_alive waehrend der Arbeit
ZEIT_BILD = 180.0
ZEIT_EINBETTEN = 120.0

# Suche
TREFFER_MAX = 24
MIN_WERT = 0.42                # darunter ist es kein Treffer
SPANNE = 0.12                  # was mehr als das hinter dem besten liegt, faellt weg
WORT_BONUS = 0.20

_sperre = threading.RLock()
_arbeiter: "Arbeiter | None" = None
_letzte: list[dict] = []        # letzte Suche, fuer "oeffne das dritte"


class Abgebrochen(Exception):
    """Sarvis braucht die Grafikkarte -- die laufende Anfrage ist abgebrochen."""


class KeinPlatz(Abgebrochen):
    """Zu wenig vom Bildmodell passt gerade auf die Grafikkarte.

    Neben Sarvis' Whisper legt Ollama minicpm-v4.5 nie ganz auf die Karte,
    sondern 29 von 37 Schichten (75 %, gemessen 06.12.2026) -- das ergibt
    4-5 s je Bild und ist gut. Lief ein zweites Whisper, waren es nur 55 %,
    und ein Bild dauerte 100 s, fast alles auf der knappen CPU. Dann lieber
    warten.
    """


# --- Speicher -----------------------------------------------------------------

def _ordner_anlegen(pfad: Path) -> Path:
    pfad.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(pfad, 0o700)
    except OSError:
        pass
    return pfad


def _datei_schreiben(ziel: Path, daten: bytes) -> None:
    _ordner_anlegen(ziel.parent)
    tmp = ziel.with_suffix(ziel.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(daten)
    os.chmod(tmp, 0o600)
    tmp.replace(ziel)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS fotos (
    geraet TEXT NOT NULL, id TEXT NOT NULL,
    datum REAL, lat REAL, lon REAL, bytes INTEGER, breite INTEGER, hoehe INTEGER,
    album TEXT DEFAULT '', stempel TEXT DEFAULT '', lauf TEXT DEFAULT '',
    vorschau INTEGER DEFAULT 0,
    satz TEXT, stichwoerter TEXT DEFAULT '', text TEXT DEFAULT '',
    ocr_offen INTEGER DEFAULT 0, vektor BLOB, fehler INTEGER DEFAULT 0,
    eingang REAL, beschrieben REAL,
    PRIMARY KEY (geraet, id));
CREATE INDEX IF NOT EXISTS fotos_datum ON fotos (datum);
CREATE TABLE IF NOT EXISTS geraete (geraet TEXT PRIMARY KEY, zuletzt REAL, voll REAL);
CREATE TABLE IF NOT EXISTS zahlen (schluessel TEXT PRIMARY KEY, wert REAL);
"""


def _oeffnen() -> sqlite3.Connection:
    _ordner_anlegen(ORDNER)
    pfad = ORDNER / "index.db"
    if not pfad.exists():
        # Erst mit 600 anlegen -- nie ein Augenblick mit 644. Die -wal- und
        # -shm-Dateien uebernimmt sqlite von der Datenbankdatei.
        os.close(os.open(pfad, os.O_WRONLY | os.O_CREAT, 0o600))
    v = sqlite3.connect(pfad, timeout=30)
    v.row_factory = sqlite3.Row
    v.execute("PRAGMA journal_mode=WAL")
    v.executescript(_SCHEMA)
    return v


@contextmanager
def _db():
    """Verbindung fuer einen Block: am Ende bestaetigt (oder zurueckgerollt) und zu."""
    v = _oeffnen()
    try:
        with v:
            yield v
    finally:
        v.close()


def _geraet_ordner(geraet: str) -> str:
    return hashlib.sha1(geraet.encode("utf-8")).hexdigest()[:12]


def _vorschau_pfad(geraet: str, kennung: str) -> Path:
    return ORDNER / "vorschau" / _geraet_ordner(geraet) / f"{kennung}.jpg"


def _zahl_setzen(v, schluessel: str, wert: float) -> None:
    v.execute("INSERT INTO zahlen VALUES (?, ?) ON CONFLICT(schluessel) DO UPDATE "
              "SET wert = excluded.wert", (schluessel, float(wert)))


def _zahl(v, schluessel: str, vorgabe: float = 0.0) -> float:
    z = v.execute("SELECT wert FROM zahlen WHERE schluessel = ?", (schluessel,)).fetchone()
    return float(z[0]) if z else vorgabe


def _mitteln(v, schluessel: str, neu: float) -> None:
    """Gleitender Mittelwert der Sekunden je Bild (fuer den Fortschritt)."""
    alt = _zahl(v, schluessel, 0.0)
    _zahl_setzen(v, schluessel, neu if alt <= 0 else alt * 0.8 + neu * 0.2)


# --- Abgleich vom Handy -------------------------------------------------------

_KENNUNG = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _zeit(roh) -> float | None:
    """Unix-Millisekunden (MediaStore DATE_TAKEN), Sekunden oder ISO -> Sekunden."""
    if roh in (None, ""):
        return None
    if isinstance(roh, (int, float)) and not isinstance(roh, bool):
        z = float(roh)
        z = z / 1000.0 if z > 1e11 else z
        return z if 315532800 <= z <= time.time() + 2 * 86400 else None   # 1980 .. jetzt
    try:
        z = datetime.fromisoformat(str(roh).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    return _zeit(z)


def _koordinate(roh, grenze: float) -> float | None:
    try:
        z = float(roh)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(z) or abs(z) > grenze:
        return None
    return round(z, 3)            # ~100 m, wie beim Standort


def _foto_sauber(f) -> dict | None:
    """Nur, was gebraucht wird -- Dateiname, Pfad, Kamera usw. fallen weg."""
    if not isinstance(f, dict):
        return None
    kennung = str(f.get("id") or "").strip()
    if not _KENNUNG.match(kennung):
        return None
    lat, lon = _koordinate(f.get("lat"), 90), _koordinate(f.get("lon"), 180)
    if lat is None or lon is None or (lat == 0 and lon == 0):
        lat = lon = None

    def ganz(x):
        try:
            return max(0, int(x))
        except (TypeError, ValueError):
            return None
    return {"id": kennung, "datum": _zeit(f.get("aufgenommen")), "lat": lat, "lon": lon,
            "bytes": ganz(f.get("bytes")), "breite": ganz(f.get("breite")),
            "hoehe": ganz(f.get("hoehe")),
            "album": " ".join(str(f.get("album") or "").split())[:80],
            "stempel": str(f.get("geaendert") or "")[:40]}


def abgleich(geraet: str, fotos: list, geloescht: list | None = None, voll: bool = False,
             lauf: str = "", ende: bool = False) -> dict:
    """Fotos eines Geraets uebernehmen.

    voll=True: ein voller Abgleich, auch in mehreren Teilen. Jeder Teil
    traegt dieselbe Laufkennung; der letzte ende=True. Erst dann faellt weg,
    was in diesem Lauf nicht vorkam -- ein abgebrochener Lauf loescht nichts.
    """
    if not isinstance(fotos, list) or not isinstance(geloescht or [], list):
        raise ValueError("fotos und geloescht müssen Listen sein")
    if len(fotos) + len(geloescht or []) > JE_ANFRAGE_MAX:
        raise ValueError(f"höchstens {JE_ANFRAGE_MAX} Einträge je Anfrage")
    lauf = re.sub(r"[^A-Za-z0-9_-]", "", str(lauf or ""))[:40]
    if voll and not lauf:
        raise ValueError("voll braucht eine Laufkennung (lauf)")
    jetzt = time.time()
    neu = geaendert = verworfen = weg = 0
    weg_dateien: list[Path] = []
    with _sperre, _db() as v:
        bekannt = v.execute("SELECT 1 FROM geraete WHERE geraet = ?", (geraet,)).fetchone()
        if not voll and not bekannt:
            return {"gut": False, "voll_noetig": True,
                    "fehler": "Erst einmal vollständig abgleichen (voll: true)."}
        for roh in fotos:
            f = _foto_sauber(roh)
            if f is None:
                verworfen += 1
                continue
            alt = v.execute("SELECT stempel, datum, lat, lon, album FROM fotos "
                            "WHERE geraet = ? AND id = ?", (geraet, f["id"])).fetchone()
            if alt is None:
                v.execute("INSERT INTO fotos (geraet, id, datum, lat, lon, bytes, breite, hoehe,"
                          " album, stempel, lauf, eingang) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                          (geraet, f["id"], f["datum"], f["lat"], f["lon"], f["bytes"],
                           f["breite"], f["hoehe"], f["album"], f["stempel"], lauf, jetzt))
                neu += 1
                continue
            bild_neu = bool(f["stempel"]) and f["stempel"] != alt["stempel"]
            daten_neu = (f["datum"], f["lat"], f["lon"], f["album"]) != (
                alt["datum"], alt["lat"], alt["lon"], alt["album"])
            if bild_neu:
                # Das Bild selbst hat sich geaendert (bearbeitet, gedreht):
                # Vorschau und Beschreibung gelten nicht mehr.
                v.execute("UPDATE fotos SET vorschau = 0, satz = NULL, stichwoerter = '',"
                          " text = '', ocr_offen = 0, vektor = NULL, fehler = 0,"
                          " beschrieben = NULL WHERE geraet = ? AND id = ?", (geraet, f["id"]))
                weg_dateien.append(_vorschau_pfad(geraet, f["id"]))
            if bild_neu or daten_neu:
                geaendert += 1
            v.execute("UPDATE fotos SET datum = ?, lat = ?, lon = ?, bytes = ?, breite = ?,"
                      " hoehe = ?, album = ?, stempel = ?,"
                      " lauf = CASE WHEN ? != '' THEN ? ELSE lauf END WHERE geraet = ? AND id = ?",
                      (f["datum"], f["lat"], f["lon"], f["bytes"], f["breite"], f["hoehe"],
                       f["album"], f["stempel"] or alt["stempel"], lauf, lauf, geraet, f["id"]))
        for kennung in (geloescht or []):
            kennung = str(kennung)
            if v.execute("DELETE FROM fotos WHERE geraet = ? AND id = ?",
                         (geraet, kennung)).rowcount:
                weg += 1
                weg_dateien.append(_vorschau_pfad(geraet, kennung))
        if voll and ende:
            alte = [z[0] for z in v.execute(
                "SELECT id FROM fotos WHERE geraet = ? AND lauf != ?", (geraet, lauf))]
            v.execute("DELETE FROM fotos WHERE geraet = ? AND lauf != ?", (geraet, lauf))
            weg += len(alte)
            weg_dateien += [_vorschau_pfad(geraet, k) for k in alte]
        anzahl = v.execute("SELECT COUNT(*) FROM fotos WHERE geraet = ?", (geraet,)).fetchone()[0]
        if anzahl > FOTOS_MAX:
            v.rollback()
            return {"gut": False, "fehler": f"Mehr als {FOTOS_MAX} Fotos."}
        v.execute("INSERT INTO geraete VALUES (?, ?, ?) ON CONFLICT(geraet) DO UPDATE SET "
                  "zuletzt = excluded.zuletzt, voll = COALESCE(excluded.voll, voll)",
                  (geraet, jetzt, jetzt if (voll and ende) else None))
        fehlt = [z[0] for z in v.execute(
            "SELECT id FROM fotos WHERE geraet = ? AND vorschau = 0 ORDER BY datum DESC",
            (geraet,))]
    for p in weg_dateien:
        try:
            p.unlink()
        except FileNotFoundError:
            pass
    log.info("Fotos von %s: %d gesamt (%s), %d neu, %d geändert, %d gelöscht",
             geraet, anzahl, "voll" if voll else "Änderungen", neu, geaendert, weg)
    if neu or geaendert:
        wecken()
    return {"gut": True, "anzahl": anzahl, "neu": neu, "geaendert": geaendert,
            "geloescht": weg, "verworfen": verworfen, "vorschau_noetig": fehlt,
            "stand": jetzt}


def _art(roh: bytes) -> str | None:
    if roh[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if roh[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if roh[:4] == b"RIFF" and roh[8:12] == b"WEBP":
        return "webp"
    return None


def _neu_kodieren(roh: bytes, kante: int, guete: int = 82) -> bytes:
    """Verkleinern und neu kodieren -- dabei faellt jedes EXIF (GPS!) weg."""
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(roh)) as bild:
        bild = ImageOps.exif_transpose(bild).convert("RGB")
        if max(bild.size) > kante:
            bild.thumbnail((kante, kante))
        aus = io.BytesIO()
        bild.save(aus, "JPEG", quality=guete, optimize=True)
    return aus.getvalue()


def vorschau_annehmen(geraet: str, kennung: str, roh: bytes) -> tuple[dict | None, str]:
    """Eine Vorschau aus der App. (ergebnis, fehler)."""
    kennung = str(kennung or "").strip()
    if not _KENNUNG.match(kennung):
        return None, "id fehlt oder ist ungültig"
    if not roh:
        return None, "leer"
    if len(roh) > VORSCHAU_MAX:
        return None, "zu gross"
    if _art(roh) is None:
        return None, "kein Bild (JPEG, PNG oder WebP)"
    with _sperre, _db() as v:
        if v.execute("SELECT 1 FROM fotos WHERE geraet = ? AND id = ?",
                     (geraet, kennung)).fetchone() is None:
            return None, "unbekannt"
    try:
        jpeg = _neu_kodieren(roh, KANTE)
    except Exception as e:
        log.warning("Vorschau nicht lesbar: %s", type(e).__name__)
        return None, "das Bild lässt sich nicht öffnen"
    _datei_schreiben(_vorschau_pfad(geraet, kennung), jpeg)
    with _sperre, _db() as v:
        v.execute("UPDATE fotos SET vorschau = 1 WHERE geraet = ? AND id = ?", (geraet, kennung))
        offen = v.execute("SELECT COUNT(*) FROM fotos WHERE geraet = ? AND vorschau = 0",
                          (geraet,)).fetchone()[0]
    wecken()
    return {"gut": True, "bytes": len(jpeg), "vorschau_offen": offen}, ""


def loeschen(geraet: str | None = None) -> int:
    """Alles zu einem Geraet (oder allen) vom Server -- Index und Vorschauen."""
    with _sperre, _db() as v:
        if geraet:
            n = v.execute("DELETE FROM fotos WHERE geraet = ?", (geraet,)).rowcount
            v.execute("DELETE FROM geraete WHERE geraet = ?", (geraet,))
        else:
            n = v.execute("DELETE FROM fotos").rowcount
            v.execute("DELETE FROM geraete")
    ziel = ORDNER / "vorschau" / (_geraet_ordner(geraet) if geraet else "")
    if ziel.exists():
        import shutil
        shutil.rmtree(ziel, ignore_errors=True)
    if not geraet:
        for p in (ORDNER / "blaetter").glob("*.html"):
            p.unlink(missing_ok=True)
    # Geloeschtes soll auch aus der Datei verschwinden, nicht nur aus dem Index.
    v = _oeffnen()
    try:
        v.execute("VACUUM")
    finally:
        v.close()
    _letzte.clear()
    return n


# --- Stand ----------------------------------------------------------------------

def stand(geraet: str | None = None) -> dict:
    if not (ORDNER / "index.db").exists():
        aus = {"gesamt": 0, "mit_vorschau": 0, "beschrieben": 0, "offen": 0,
               "uebersprungen": 0, "vorschau_fehlt": 0, "sekunden_je_bild": None,
               "rest_stunden": None, "zuletzt_gearbeitet": None,
               "arbeiter": _arbeiter.zustand if _arbeiter else "aus"}
        if geraet:
            aus.update({"voll_noetig": True, "zuletzt": None})
        return aus
    wo, w = ("WHERE geraet = ?", (geraet,)) if geraet else ("", ())
    with _db() as v:
        z = v.execute(
            "SELECT COUNT(*) AS gesamt, SUM(vorschau) AS mit_vorschau,"
            " SUM(vektor IS NOT NULL) AS fertig,"
            " SUM(vorschau = 1 AND vektor IS NULL AND fehler >= ?) AS uebersprungen"
            f" FROM fotos {wo}", (FEHLER_MAX, *w)).fetchone()
        g = (v.execute("SELECT zuletzt, voll FROM geraete WHERE geraet = ?", (geraet,)).fetchone()
             if geraet else None)
        sek = _zahl(v, "sek_bild")
        zuletzt = _zahl(v, "zuletzt_gearbeitet")
    gesamt = int(z["gesamt"] or 0)
    fertig = int(z["fertig"] or 0)
    mit = int(z["mit_vorschau"] or 0)
    ueber = int(z["uebersprungen"] or 0)
    offen = max(0, mit - fertig - ueber)
    aus = {"gesamt": gesamt, "mit_vorschau": mit, "beschrieben": fertig,
           "offen": offen, "uebersprungen": ueber, "vorschau_fehlt": gesamt - mit,
           "sekunden_je_bild": round(sek, 1) if sek else None,
           "rest_stunden": round(offen * sek / 3600, 1) if sek else None,
           "zuletzt_gearbeitet": zuletzt or None,
           "arbeiter": _arbeiter.zustand if _arbeiter else "aus"}
    if geraet:
        aus.update({"voll_noetig": g is None or not g["voll"],
                    "zuletzt": g["zuletzt"] if g else None})
    return aus


def tausender(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def stand_satz(s: dict | None = None) -> str:
    """'1.240 von 8.300 Fotos beschrieben …' -- fuer Sascha."""
    s = s or stand()
    if not s["gesamt"]:
        return ("Es sind noch keine Fotos vom Handy da. In der App lässt sich die Fotosuche "
                "in den Einstellungen einschalten.")
    teile = [f"{tausender(s['beschrieben'])} von {tausender(s['gesamt'])} Fotos sind beschrieben"]
    if s["vorschau_fehlt"]:
        teile.append(f"von {tausender(s['vorschau_fehlt'])} fehlt noch die Vorschau vom Handy")
    if s["offen"]:
        rest = ""
        if s.get("rest_stunden"):
            std = s["rest_stunden"]
            rest = (f", das sind noch etwa {round(std):d} Stunden Rechenzeit" if std >= 1.5
                    else ", das ist in gut einer Stunde Rechenzeit erledigt" if std > 0.7
                    else ", das ist in unter einer Stunde erledigt")
        teile.append(f"{tausender(s['offen'])} warten auf die Beschreibung{rest}")
    if s["uebersprungen"]:
        teile.append(f"{tausender(s['uebersprungen'])} ließen sich nicht beschreiben")
    satz = "; ".join(teile) + "."
    if s["offen"]:
        satz += (" Beschrieben wird nachts oder wenn die Grafikkarte länger frei ist – "
                 "nie während wir sprechen.")
    return satz


# --- Ollama ---------------------------------------------------------------------

def _b64(jpeg: bytes) -> str:
    return base64.b64encode(jpeg).decode("ascii")


def _erzeugen(modell: str, prompt: str, jpeg: bytes, format_: str | None = None,
              stopp: threading.Event | None = None, zeit: float = ZEIT_BILD,
              halten: str = HALTEN) -> str:
    """Ein Bild an ein lokales Modell, gestreamt -- abbrechbar zwischen Stuecken.

    Bricht der Aufrufer ab (stopp gesetzt), wird die Verbindung geschlossen;
    Ollama hoert dann mit dem Rechnen auf.
    """
    nutzlast = {"model": modell, "prompt": prompt, "images": [_b64(jpeg)],
                "stream": True, "keep_alive": halten, "options": {"temperature": 0}}
    if format_:
        nutzlast["format"] = format_
    if modell == BILD_MODELL:
        nutzlast["think"] = False
    else:
        # glm-ocr laeuft sich sonst in Wiederholungen fest (gemessen: 20 s
        # leere Markdown-Zaeune). Ein Foto hat selten mehr Text als das.
        nutzlast["options"]["num_predict"] = 600
    stuecke = []
    with httpx.Client(timeout=httpx.Timeout(zeit, connect=5.0)) as c:
        with c.stream("POST", f"{OLLAMA}/api/generate", json=nutzlast) as a:
            # Waehrend das Modell das Bild einliest, kommt noch kein Stueck --
            # gemessen 3 s bis zum ersten Abbruchpunkt. Ein Waechter schliesst
            # die Verbindung deshalb sofort, wenn Sarvis die Karte braucht.
            fertig = threading.Event()

            def waechter():
                while not fertig.is_set():
                    if stopp is not None and stopp.wait(0.1):
                        try:
                            a.close()
                        except Exception:
                            pass
                        return
                    if stopp is None:
                        return
            if stopp is not None:
                threading.Thread(target=waechter, daemon=True).start()
            try:
                return _lesen(a, modell, stuecke, stopp)
            except Abgebrochen:
                raise
            except Exception:
                if stopp is not None and stopp.is_set():
                    raise Abgebrochen()
                raise
            finally:
                fertig.set()


def _lesen(a, modell: str, stuecke: list, stopp) -> str:
    """Die gestreamte Antwort einsammeln. Abgebrochen, wenn gestoppt wurde."""
    if a.status_code != 200:
        a.read()
        raise RuntimeError(f"{modell} antwortet mit {a.status_code}: {a.text[:200]}")
    fertig = False
    for zeile in a.iter_lines():
        if stopp is not None and stopp.is_set():
            raise Abgebrochen()
        if not zeile:
            continue
        d = json.loads(zeile)
        if d.get("error"):
            raise RuntimeError(f"{modell}: {d['error']}")
        stuecke.append(d.get("response") or "")
        if d.get("done"):
            fertig = True
            break
    if not fertig:
        # Der Waechter hat die Verbindung geschlossen -- oder Ollama brach ab.
        if stopp is not None and stopp.is_set():
            raise Abgebrochen()
        raise RuntimeError(f"{modell}: Antwort unvollständig")
    return "".join(stuecke).strip()


def einbetten(texte: list[str], halten: str = HALTEN) -> np.ndarray:
    """Texte -> normierte Vektoren (bge-m3, lokal)."""
    with httpx.Client(timeout=ZEIT_EINBETTEN) as c:
        a = c.post(f"{OLLAMA}/api/embed", json={"model": EINBETT_MODELL, "input": texte,
                                                "keep_alive": halten})
    if a.status_code != 200:
        raise RuntimeError(f"Einbettung antwortet mit {a.status_code}")
    m = np.asarray(a.json()["embeddings"], dtype=np.float32)
    n = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(n > 0, n, 1)


def entladen(modelle=UNSERE_MODELLE) -> None:
    """Modelle sofort aus dem Grafikspeicher (keep_alive 0)."""
    for m in modelle:
        try:
            with httpx.Client(timeout=10) as c:
                if m == EINBETT_MODELL:
                    c.post(f"{OLLAMA}/api/embed", json={"model": m, "input": [], "keep_alive": 0})
                else:
                    c.post(f"{OLLAMA}/api/generate", json={"model": m, "keep_alive": 0})
        except httpx.HTTPError:
            pass


def geladene_modelle() -> list[str]:
    try:
        with httpx.Client(timeout=5) as c:
            d = c.get(f"{OLLAMA}/api/ps").json()
        return [str(m.get("name") or m.get("model") or "") for m in d.get("models") or []]
    except (httpx.HTTPError, ValueError):
        return []


def gpu_anteil(modell: str) -> float | None:
    """Welcher Anteil des geladenen Modells liegt im Grafikspeicher? None: nicht geladen."""
    try:
        with httpx.Client(timeout=5) as c:
            d = c.get(f"{OLLAMA}/api/ps").json()
    except (httpx.HTTPError, ValueError):
        return None
    for m in d.get("models") or []:
        if str(m.get("name") or "").startswith(modell):
            return int(m.get("size_vram") or 0) / max(1, int(m.get("size") or 1))
    return None


def vram_frei_mb() -> int | None:
    try:
        aus = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout
        belegt, gesamt = (int(x) for x in aus.strip().splitlines()[0].split(","))
        return gesamt - belegt
    except Exception:
        return None


# --- Beschreiben ------------------------------------------------------------------

BESCHREIBEN = (
    "Beschreibe dieses Foto für eine Fotosuche. Antworte nur mit JSON in genau dieser Form: "
    '{"satz": "…", "stichwoerter": ["…"], "text_im_bild": true}. '
    "satz: ein deutscher Satz, was zu sehen ist – Gegenstände, Farben, Raum oder Ort. "
    "Menschen nur als „eine Person“ oder „zwei Personen“, keine Namen. "
    "stichwoerter: 5 bis 10 deutsche Suchwörter (Hauptwörter, auch Farbe + Gegenstand). "
    "text_im_bild: true, wenn lesbare Schrift oder Ziffern im Bild sind (Schild, Zähler, "
    "Brief, Bildschirm), sonst false.")


def _beschreibung_lesen(roh: str) -> tuple[str, list[str], bool]:
    t = roh.strip()
    if t.startswith("```"):
        t = t.strip("`").split("\n", 1)[-1].rsplit("```", 1)[0]
    try:
        d = json.loads(t[t.find("{"):t.rfind("}") + 1])
    except ValueError:
        return " ".join(roh.split())[:400], [], True
    satz = " ".join(str(d.get("satz") or "").split())[:400]
    stw = [" ".join(str(w).split())[:40] for w in (d.get("stichwoerter") or [])
           if str(w).strip()][:12]
    text = d.get("text_im_bild")
    return satz, stw, bool(text) if isinstance(text, bool) else str(text).lower() == "true"


def _ocr_saeubern(text: str) -> str:
    """glm-ocr setzt Markdown-Zaeune und wiederholt sich gern (gemessen am
    Zaehlerbild: der Text zweimal, dann hunderte leere Zaeune). Zaeune weg,
    jede Zeile nur einmal."""
    zeilen, gesehen = [], set()
    for z in text.splitlines():
        z = " ".join(z.split())
        if not z or z.startswith("```") or z in gesehen:
            continue
        gesehen.add(z)
        zeilen.append(z)
    return "\n".join(zeilen)[:2000]


def _einbett_text(z) -> str:
    teile = [z["satz"] or ""]
    if z["stichwoerter"]:
        teile.append("Stichwörter: " + z["stichwoerter"])
    if z["text"]:
        teile.append("Text im Bild: " + " ".join(z["text"].split())[:600])
    return ". ".join(t for t in teile if t)


def haeppchen(stopp: threading.Event | None = None, anzahl: int = HAEPPCHEN) -> dict:
    """Ein Haeppchen Arbeit: beschreiben, Text lesen, einbetten.

    Gibt zurueck, was geschafft wurde. Wirft Abgebrochen, wenn Sarvis die
    Grafikkarte braucht -- was bis dahin fertig war, ist gespeichert.
    """
    stopp = stopp or threading.Event()
    erledigt = {"beschrieben": 0, "gelesen": 0, "eingebettet": 0, "fehler": 0,
                "sek_beschreiben": [], "sek_lesen": [], "sek_einbetten": 0.0}

    def pruefen():
        if stopp.is_set():
            raise Abgebrochen()

    # 1. Beschreiben (minicpm-v)
    with _db() as v:
        zeilen = v.execute(
            "SELECT geraet, id FROM fotos WHERE vorschau = 1 AND satz IS NULL AND fehler < ?"
            " ORDER BY datum DESC LIMIT ?", (FEHLER_MAX, anzahl)).fetchall()
    for z in zeilen:
        pruefen()
        pfad = _vorschau_pfad(z["geraet"], z["id"])
        try:
            jpeg = pfad.read_bytes()
        except OSError:
            with _sperre, _db() as v:
                v.execute("UPDATE fotos SET vorschau = 0 WHERE geraet = ? AND id = ?",
                          (z["geraet"], z["id"]))
            continue
        t = time.perf_counter()
        try:
            roh = _erzeugen(BILD_MODELL, BESCHREIBEN, jpeg, "json", stopp)
            satz, stw, text_da = _beschreibung_lesen(roh)
            if not satz:
                raise RuntimeError("leere Beschreibung")
        except Abgebrochen:
            raise
        except Exception as e:
            log.warning("Foto nicht beschrieben: %s", str(e)[:120])
            erledigt["fehler"] += 1
            with _sperre, _db() as v:
                v.execute("UPDATE fotos SET fehler = fehler + 1 WHERE geraet = ? AND id = ?",
                          (z["geraet"], z["id"]))
            continue
        sek = time.perf_counter() - t
        anteil = gpu_anteil(BILD_MODELL) if not erledigt["sek_beschreiben"] else None
        if anteil is not None and anteil < GPU_ANTEIL_MIN:
            # Erstes Bild des Haeppchens: Liegt genug vom Modell auf der Karte?
            # Das Ergebnis behalten wir, weitergemacht wird erst mit Platz.
            with _sperre, _db() as v:
                v.execute("UPDATE fotos SET satz = ?, stichwoerter = ?, ocr_offen = ?"
                          " WHERE geraet = ? AND id = ?",
                          (satz, ", ".join(stw), 1 if text_da else 0, z["geraet"], z["id"]))
            raise KeinPlatz()
        erledigt["sek_beschreiben"].append(sek)
        erledigt["beschrieben"] += 1
        with _sperre, _db() as v:
            v.execute("UPDATE fotos SET satz = ?, stichwoerter = ?, ocr_offen = ?"
                      " WHERE geraet = ? AND id = ?",
                      (satz, ", ".join(stw), 1 if text_da else 0, z["geraet"], z["id"]))
            _mitteln(v, "sek_beschreiben", sek)

    # 2. Text lesen (glm-ocr) -- nur, wo minicpm Schrift gesehen hat
    with _db() as v:
        zeilen = v.execute("SELECT geraet, id FROM fotos WHERE ocr_offen = 1 LIMIT ?",
                           (anzahl,)).fetchall()
    if zeilen:
        pruefen()
        entladen([BILD_MODELL])        # beide zusammen passen nicht neben Whisper
    for z in zeilen:
        pruefen()
        t = time.perf_counter()
        try:
            jpeg = _vorschau_pfad(z["geraet"], z["id"]).read_bytes()
            text = _ocr_saeubern(_erzeugen(OCR_MODELL, "Text Recognition:", jpeg, None, stopp))
        except Abgebrochen:
            raise
        except Exception as e:
            log.warning("Text nicht gelesen: %s", str(e)[:120])
            text = ""
        sek = time.perf_counter() - t
        erledigt["sek_lesen"].append(sek)
        erledigt["gelesen"] += 1
        with _sperre, _db() as v:
            v.execute("UPDATE fotos SET text = ?, ocr_offen = 0 WHERE geraet = ? AND id = ?",
                      (text, z["geraet"], z["id"]))
            _mitteln(v, "sek_lesen", sek)

    # 3. Einbetten (bge-m3) -- alles, was beschrieben und gelesen ist
    with _db() as v:
        zeilen = v.execute(
            "SELECT geraet, id, satz, stichwoerter, text FROM fotos WHERE satz IS NOT NULL"
            " AND ocr_offen = 0 AND vektor IS NULL LIMIT 64").fetchall()
    if zeilen:
        pruefen()
        entladen([BILD_MODELL, OCR_MODELL])
        t = time.perf_counter()
        vek = einbetten([_einbett_text(z) for z in zeilen])
        erledigt["sek_einbetten"] = time.perf_counter() - t
        jetzt = time.time()
        with _sperre, _db() as v:
            for z, x in zip(zeilen, vek):
                v.execute("UPDATE fotos SET vektor = ?, beschrieben = ? WHERE geraet = ? AND id = ?",
                          (x.astype(np.float16).tobytes(), jetzt, z["geraet"], z["id"]))
            erledigt["eingebettet"] = len(zeilen)
            # Sekunden je Bild insgesamt -- fuer "noch etwa N Stunden"
            je = (_zahl(v, "sek_beschreiben") + _zahl(v, "sek_lesen") * 0.3
                  + erledigt["sek_einbetten"] / max(1, len(zeilen)))
            _zahl_setzen(v, "sek_bild", je)
            _zahl_setzen(v, "zuletzt_gearbeitet", jetzt)
    return erledigt


def arbeit_da() -> bool:
    if not (ORDNER / "index.db").exists():
        return False            # Fotosuche nie benutzt -- nichts anlegen
    with _db() as v:
        return v.execute(
            "SELECT 1 FROM fotos WHERE vorschau = 1 AND vektor IS NULL AND"
            " (fehler < ? OR satz IS NOT NULL) LIMIT 1", (FEHLER_MAX,)).fetchone() is not None


def darf_arbeiten(jetzt: datetime | None = None) -> tuple[bool, str]:
    """Ist die Grafikkarte frei fuer uns? (ja/nein, Grund in Klartext)."""
    jetzt = jetzt or datetime.now()
    nachts = NACHT[0] <= jetzt.hour < NACHT[1]
    ruhe = vorrang.seit_belegt()
    noetig = RUHE_NACHT_S if nachts else RUHE_TAG_S
    if ruhe < noetig:
        return False, "wartet, bis eine Weile nicht gesprochen wurde"
    fremd = [m for m in geladene_modelle()
             if not any(m.startswith(u) for u in UNSERE_MODELLE)]
    if fremd:
        return False, "wartet, die Grafikkarte rechnet gerade für etwas anderes"
    frei = vram_frei_mb()
    if frei is not None and frei < VRAM_NOETIG_MB and BILD_MODELL not in " ".join(
            geladene_modelle()):
        return False, "wartet, auf der Grafikkarte ist gerade nicht genug Platz"
    return True, "beschreibt Fotos"


class Arbeiter(threading.Thread):
    """Der Takt im Hintergrund: prueft alle TAKT_S, ob er darf, und arbeitet."""

    def __init__(self):
        super().__init__(name="fotos-arbeiter", daemon=True)
        self.zustand = "wartet"
        self._wecker = threading.Event()

    def wecken(self):
        self._wecker.set()

    def run(self):
        while True:
            self._wecker.wait(TAKT_S)
            self._wecker.clear()
            try:
                if not arbeit_da():
                    self.zustand = "nichts zu tun"
                    continue
                ok, grund = darf_arbeiten()
                self.zustand = grund
                if not ok:
                    continue
                stopp = vorrang.stopp_signal()
                stopp.clear()
                while arbeit_da():
                    ok, grund = darf_arbeiten()
                    self.zustand = grund
                    if not ok:
                        break
                    e = haeppchen(stopp)
                    if not (e["beschrieben"] or e["gelesen"] or e["eingebettet"]):
                        break       # nur Fehler -- nicht im Kreis drehen
                entladen()
            except KeinPlatz:
                self.zustand = "wartet, auf der Grafikkarte ist gerade nicht genug Platz"
                entladen()
                log.info("Fotobeschreibung zurückgestellt: Bildmodell passt nicht ganz auf die Karte")
            except Abgebrochen:
                # Sarvis spricht: Modelle sofort raus aus dem Grafikspeicher.
                self.zustand = "zurückgestellt, Sarvis spricht"
                entladen()
                log.info("Fotobeschreibung zurückgestellt: Sarvis braucht die Grafikkarte")
            except Exception as e:
                log.warning("Fotobeschreibung: %s", e)
                self.zustand = "Fehler, versucht es später wieder"
                entladen()


def einrichten() -> None:
    """Den Takt starten -- einmal je Prozess (werkzeuge/__init__.py)."""
    global _arbeiter
    with _sperre:
        if _arbeiter is None:
            _arbeiter = Arbeiter()
            _arbeiter.start()


def wecken() -> None:
    if _arbeiter is not None:
        _arbeiter.wecken()


# --- Suchen -----------------------------------------------------------------------

_FUELL = set("""foto fotos bild bilder bildern aufnahme aufnahmen zeig zeige mir mein meine meinem
meinen meiner das dem den der die des ein eine einem einen einer und oder mit vom von bei beim
im in am an auf aus zu zum zur fuer letzte letzten letzter letztes woche monat jahr winter sommer
herbst fruehling gestern heute wo wie was wann ist sind hab habe gemacht""".split())


def falten(text: str) -> str:
    t = " ".join(str(text or "").casefold().split())
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(alt, neu)
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def _worte(anfrage: str) -> list[str]:
    return [w for w in falten(anfrage).split() if len(w) >= 3 and w not in _FUELL]


def _wort_passt(wort: str, text: str) -> bool:
    """'zaehlerstand' passt auf 'zaehlerstand' und 'gaszaehler' auf 'zaehler'."""
    if wort in text:
        return True
    # Zusammengesetzte Woerter: der Wortstamm reicht ("zaehlerstand" -> "zaehler")
    return len(wort) >= 8 and wort[:max(5, len(wort) - 5)] in text


def suchen(was: str = "", von: float | None = None, bis: float | None = None,
           bereich: tuple[float, float, float, float] | None = None, album: str = "",
           anzahl: int = 12) -> dict:
    """Fotos finden. bereich = (sued, nord, west, ost).

    Mit Text: Aehnlichkeit der Einbettung + Bonus fuer Woerter, die in
    Beschreibung, Stichwoertern oder dem gelesenen Text wirklich vorkommen.
    Ohne Text: neueste zuerst.
    """
    bed, werte = ["1 = 1"], []
    if von is not None:
        bed.append("datum >= ?")
        werte.append(von)
    if bis is not None:
        bed.append("datum < ?")
        werte.append(bis)
    if bereich:
        s, n, w, o = bereich
        bed.append("lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?")
        werte += [s, n, w, o]
    if album:
        bed.append("album LIKE ?")
        werte.append(f"%{album}%")
    with _db() as v:
        zeilen = v.execute(
            "SELECT geraet, id, datum, lat, lon, album, satz, stichwoerter, text, vektor,"
            f" vorschau FROM fotos WHERE {' AND '.join(bed)}", werte).fetchall()
        gesamt = v.execute("SELECT COUNT(*) FROM fotos").fetchone()[0]
    anzahl = max(1, min(TREFFER_MAX, int(anzahl or 12)))
    unbeschrieben = sum(1 for z in zeilen if z["vektor"] is None)
    if not was.strip():
        liste = sorted(zeilen, key=lambda z: -(z["datum"] or 0))
        treffer = [dict(_eintrag(z), wert=None) for z in liste if z["vorschau"]][:anzahl]
        return {"treffer": treffer, "im_filter": len(zeilen), "unbeschrieben": unbeschrieben,
                "gesamt": gesamt}
    mit = [z for z in zeilen if z["vektor"] is not None]
    if not mit:
        return {"treffer": [], "im_filter": len(zeilen), "unbeschrieben": unbeschrieben,
                "gesamt": gesamt}
    q = einbetten([was], halten="2m")[0]
    m = np.stack([np.frombuffer(z["vektor"], dtype=np.float16).astype(np.float32) for z in mit])
    aehnlich = m @ q
    worte = _worte(was)
    bewertet = []
    for z, a in zip(mit, aehnlich):
        wert = float(a)
        if worte:
            text = falten(" ".join([z["satz"] or "", z["stichwoerter"] or "", z["text"] or ""]))
            wert += WORT_BONUS * sum(_wort_passt(w, text) for w in worte) / len(worte)
        bewertet.append((wert, z))
    bewertet.sort(key=lambda x: -x[0])
    bester = bewertet[0][0]
    grenze = max(MIN_WERT, bester - SPANNE)
    treffer = [dict(_eintrag(z), wert=round(w, 3)) for w, z in bewertet if w >= grenze][:anzahl]
    return {"treffer": treffer, "im_filter": len(zeilen), "unbeschrieben": unbeschrieben,
            "gesamt": gesamt, "bester": round(bester, 3)}


def _eintrag(z) -> dict:
    return {"geraet": z["geraet"], "id": z["id"], "datum": z["datum"], "lat": z["lat"],
            "lon": z["lon"], "album": z["album"] or "", "satz": z["satz"] or "",
            "text": z["text"] or ""}


def letzte_merken(treffer: list[dict]) -> None:
    _letzte[:] = [dict(t) for t in treffer]


def letzte(nummer: int) -> dict | None:
    if 1 <= nummer <= len(_letzte):
        return _letzte[nummer - 1]
    return None


def vorschau(geraet: str, kennung: str, kante: int = KANTE) -> bytes | None:
    try:
        roh = _vorschau_pfad(geraet, kennung).read_bytes()
    except OSError:
        return None
    return roh if kante >= KANTE else _neu_kodieren(roh, kante, 78)


# --- Ergebnisblatt ------------------------------------------------------------------

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember"]


def datum_text(sek: float | None, mit_uhrzeit: bool = False) -> str:
    if not sek:
        return "ohne Datum"
    d = datetime.fromtimestamp(sek)
    t = f"{d.day}. {MONATE[d.month - 1]} {d.year}"
    return t + (f", {d:%H:%M} Uhr" if mit_uhrzeit else "")


def blatt_bauen(treffer: list[dict], titel: str, untertitel: str = "") -> Path:
    """HTML mit Vorschaubildern (data:-Bilder, das Blatt laedt nichts nach).

    Antippen: Der Link sarvis-foto://oeffnen?id=… wird von der App
    abgefangen und oeffnet das Original in der Galerie. Eine Weboberflaeche
    kann damit nichts anfangen -- dort hilft "oeffne das dritte".
    """
    from html import escape
    from .werkzeuge import bericht
    karten = []
    for nr, t in enumerate(treffer, 1):
        jpeg = vorschau(t["geraet"], t["id"], BLATT_KANTE)
        if jpeg is None:
            continue
        bild = f'<img src="data:image/jpeg;base64,{_b64(jpeg)}" alt="">'
        satz = escape(t["satz"]) if t["satz"] else "noch nicht beschrieben"
        karten.append(
            f'<figure class="foto"><a href="sarvis-foto://oeffnen?id={escape(t["id"])}">'
            f'{bild}</a><figcaption><b>{nr}</b> · {escape(datum_text(t["datum"]))}'
            f'<br><span>{satz}</span></figcaption></figure>')
    stil = ("<style>.fotos{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));"
            "gap:12px}.foto{margin:0}.foto img{width:100%;aspect-ratio:1;object-fit:cover;"
            "border-radius:12px;display:block}.foto figcaption{font-size:13px;margin-top:6px;"
            "line-height:1.35}.foto figcaption span{opacity:.75}.foto a{display:block}</style>")
    hinweis = ('<p class="unter">Antippen öffnet das Original auf dem Handy. '
               "Oder sag: „Öffne das zweite.“</p>")
    html = bericht.seite_bauen(titel, stil + hinweis + '<div class="fotos">'
                               + "".join(karten) + "</div>", untertitel=untertitel)
    ordner = _ordner_anlegen(ORDNER / "blaetter")
    grenze = time.time() - BLATT_TAGE * 86400
    for alt in ordner.glob("*.html"):
        try:
            if alt.stat().st_mtime < grenze:
                alt.unlink()
        except OSError:
            pass
    ziel = ordner / f"fotos-{secrets.token_hex(8)}.html"
    _datei_schreiben(ziel, html.encode("utf-8"))
    return ziel

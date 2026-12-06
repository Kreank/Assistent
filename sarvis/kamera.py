"""Kamera mit Verstand (seit 06.12.2026, Fahrplan Etappe 4).

Vertrag mit der App: einsatz/AENDERUNG-APP-KAMERA-2026-12-06.md.

DER WEG EINES BILDES

    App  --POST /kamera-->  hier: pruefen, verkleinern, EXIF weg, in den
                            Arbeitsspeicher (hoechstens BILDER_MAX Stueck,
                            BILD_GILT_S lang)
    Kopf --kamera_ansehen-> bekommt das Bild als Bildblock (das Claude Agent
                            SDK reicht Bilder aus eigenen Werkzeugen durch)
                            -- oder nur den Text, lokal gelesen von glm-ocr

Bilder landen NICHT auf der Platte. Auf die Platte kommt ein Bild nur,
wenn Sascha es ablegen laesst (Archiv oder Geraet am Objekt), und dann
ueber eine Rueckfrage in Klartext.

WARUM VERKLEINERN UND NEU KODIEREN

Erstens: Claude rechnet Bilder ueber ~1568 px ohnehin herunter, groesser
kostet nur Zeit. Zweitens und wichtiger: Ein Handyfoto traegt im EXIF den
GPS-Punkt, an dem es aufgenommen wurde. Neu kodiert ist er weg -- ein Foto
vom Brief verraet dann nicht mehr, wo Sascha wohnt.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import threading
import time
from collections import OrderedDict
from pathlib import Path
from uuid import uuid4

import httpx

from . import config

log = logging.getLogger("sarvis.kamera")

ORDNER: Path = config.DATEN / "kamera"

BILD_MAX = 12 * 1024 * 1024        # was die App schicken darf
KANTE_MAX = 1568                   # laengste Kante fuer den Kopf
BILD_GILT_S = 10 * 60              # danach ist das Bild weg
FRISCH_S = 3 * 60                  # so lange gilt "das Foto von eben"
BILDER_MAX = 4

OLLAMA = "http://127.0.0.1:11434"
OCR_MODELL = "glm-ocr"
# Kurz halten: Sarvis hat Vorrang auf der Grafikkarte (Whisper bleibt immer
# geladen). Das OCR-Modell soll nach getaner Arbeit gleich wieder Platz machen.
OCR_HALTEN = "60s"
OCR_ZEIT = 120.0

_sperre = threading.Lock()
_bilder: "OrderedDict[str, dict]" = OrderedDict()
_typenschild: dict | None = None


# --- Bilder annehmen ------------------------------------------------------

def _art(roh: bytes) -> str | None:
    if roh[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if roh[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if roh[:4] == b"RIFF" and roh[8:12] == b"WEBP":
        return "webp"
    if roh[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1"):
        return "heic"
    return None


def _aufraeumen() -> None:
    grenze = time.time() - BILD_GILT_S
    for k in [k for k, b in _bilder.items() if b["zeit"] < grenze]:
        _bilder.pop(k, None)
    while len(_bilder) > BILDER_MAX:
        _bilder.popitem(last=False)


def annehmen(roh: bytes, geraet: str = "", frage: str = "", text: str = "",
             bloecke=None) -> tuple[dict | None, str]:
    """Ein Bild aus der App. (eintrag, fehler)."""
    if not roh:
        return None, "leer"
    if len(roh) > BILD_MAX:
        return None, "zu gross"
    art = _art(roh)
    if art is None:
        return None, "kein Bild (JPEG, PNG oder WebP)"
    if art == "heic":
        return None, "HEIC kann ich nicht lesen – bitte als JPEG schicken"
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(roh)) as bild:
            bild = ImageOps.exif_transpose(bild)
            bild = bild.convert("RGB")
            breite, hoehe = bild.size
            if max(breite, hoehe) > KANTE_MAX:
                bild.thumbnail((KANTE_MAX, KANTE_MAX))
            aus = io.BytesIO()
            bild.save(aus, "JPEG", quality=85, optimize=True)   # ohne EXIF
            groesse = bild.size
    except Exception as e:
        log.warning("Bild nicht lesbar: %s", type(e).__name__)
        return None, "das Bild lässt sich nicht öffnen"
    sauber = []
    for b in (bloecke or [])[:80]:
        if not isinstance(b, dict):
            continue
        t = str(b.get("text") or "").strip()[:500]
        box = b.get("box")
        if t and isinstance(box, list) and len(box) == 4:
            try:
                sauber.append({"nr": len(sauber) + 1, "text": t,
                               "box": [max(0.0, min(1.0, float(x))) for x in box]})
            except (TypeError, ValueError):
                continue
    e = {"kennung": "k" + uuid4().hex[:10], "jpeg": aus.getvalue(), "zeit": time.time(),
         "geraet": geraet, "frage": " ".join(str(frage or "").split())[:300],
         "text": str(text or "")[:8000], "bloecke": sauber, "angesehen": False,
         "groesse": groesse}
    with _sperre:
        _bilder[e["kennung"]] = e
        _aufraeumen()
    return e, ""


def holen(kennung: str) -> dict | None:
    with _sperre:
        _aufraeumen()
        return _bilder.get(kennung)


def neuestes(max_alter: float = FRISCH_S) -> dict | None:
    with _sperre:
        _aufraeumen()
        if not _bilder:
            return None
        e = next(reversed(_bilder.values()))
        return e if time.time() - e["zeit"] <= max_alter else None


def angesehen(kennung: str) -> None:
    with _sperre:
        if kennung in _bilder:
            _bilder[kennung]["angesehen"] = True


def verwerfen(kennung: str = "") -> int:
    with _sperre:
        if kennung:
            return 1 if _bilder.pop(kennung, None) else 0
        n = len(_bilder)
        _bilder.clear()
        return n


def zeile() -> str:
    """Fuer den Vorspann: ein frisches Foto, das noch niemand angesehen hat."""
    e = neuestes(FRISCH_S)
    if not e or e["angesehen"]:
        return ""
    alter = int(time.time() - e["zeit"])
    frage = f", Frage dazu: „{e['frage']}“" if e["frage"] else ""
    return (f"[Kamera: Sascha hat vor {alter} s ein Foto geschickt{frage} – "
            "ansehen mit kamera_ansehen.]")


def b64(e: dict) -> str:
    return base64.b64encode(e["jpeg"]).decode("ascii")


# --- Texterkennung lokal ----------------------------------------------------

def ocr(e: dict) -> tuple[str, str]:
    """Text im Bild, gelesen vom lokalen glm-ocr. (text, fehler)."""
    try:
        with httpx.Client(timeout=OCR_ZEIT) as c:
            a = c.post(f"{OLLAMA}/api/generate", json={
                "model": OCR_MODELL, "prompt": "Text Recognition:",
                "images": [b64(e)], "stream": False, "keep_alive": OCR_HALTEN,
                "options": {"temperature": 0}})
        if a.status_code != 200:
            return "", f"Texterkennung antwortet mit {a.status_code}"
        text = str(a.json().get("response") or "").strip()
    except (httpx.HTTPError, ValueError) as f:
        return "", f"Texterkennung nicht erreichbar ({type(f).__name__})"
    # glm-ocr setzt gern Markdown-Zaeune um alles.
    if text.startswith("```"):
        text = text.strip("`").split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return text, ""


# --- Typenschild und Geraete am Objekt -------------------------------------

def typenschild_merken(daten: dict) -> None:
    global _typenschild
    _typenschild = {**daten, "zeit": time.time()}


def letztes_typenschild(max_alter: float = 2 * 3600) -> dict | None:
    if _typenschild and time.time() - _typenschild["zeit"] <= max_alter:
        return dict(_typenschild)
    return None


def _geraete() -> list:
    try:
        return json.loads((ORDNER / "geraete.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def geraete(objekt: str = "") -> list:
    alle = _geraete()
    if not objekt:
        return alle
    o = objekt.strip().lower()
    return [g for g in alle if o in g.get("objekt", "").lower()]


def geraet_ablegen(objekt: str, raum: str, typenschild: dict, foto: dict | None) -> dict:
    ORDNER.mkdir(parents=True, exist_ok=True)
    kennung = "g" + uuid4().hex[:10]
    datei = ""
    if foto is not None:
        (ORDNER / "fotos").mkdir(exist_ok=True)
        datei = f"fotos/{kennung}.jpg"
        (ORDNER / datei).write_bytes(foto["jpeg"])
    eintrag = {"id": kennung, "objekt": objekt, "raum": raum,
               "hersteller": typenschild.get("hersteller", ""),
               "typ": typenschild.get("typ", ""),
               "baujahr": typenschild.get("baujahr", ""),
               "seriennummer": typenschild.get("seriennummer", ""),
               "weitere": typenschild.get("weitere", ""),
               "links": typenschild.get("links", []), "foto": datei,
               "angelegt": time.time()}
    with _sperre:
        alle = _geraete()
        alle.append(eintrag)
        tmp = ORDNER / "geraete.tmp"
        tmp.write_text(json.dumps(alle, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(ORDNER / "geraete.json")
    return eintrag

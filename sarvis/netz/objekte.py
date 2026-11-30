"""Bruecke zum Dienst "objekte" (Raumaufnahme, seit 30.11.2026 eigenstaendig).

Der Dienst lauscht nur auf 127.0.0.1:9800 (Projekt /srv/storage/projects/objekte).
Sarvis ist sein Ein- und Ausgang:

  Hinweg   Die App schickt wie bisher an sarvis.tech-artist.de/raumscan und
           /raumplan. Sarvis prueft den Geraeteschluessel (nur /raumscan, die
           Raumplan-Seite hat ihren eigenen Link-Schluessel) und reicht durch.
  Rueckweg Der Dienst ruft POST /intern/objekte/melden: Blaetter hinlegen und
           zeigen, Werkstueck zeigen, Satz sagen. Nur von 127.0.0.1 und nur mit
           dem gemeinsamen Schluessel OBJEKTE_API_KEY.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import urllib.request

from aiohttp import ClientSession, ClientTimeout, web

from .. import config

log = logging.getLogger("sarvis.objekte")

DIENST = "http://127.0.0.1:9800"
_ruf = {"sagen": None, "melden": None}


def einrichten(sagen=None, melden=None) -> None:
    """Aus werkzeuge/raum.py: wie Sarvis von selbst spricht und meldet."""
    _ruf["sagen"] = sagen
    _ruf["melden"] = melden


def _schluessel() -> str:
    return str(config._env_werte().get("OBJEKTE_API_KEY") or "")


# --- Hinweg: durchreichen ------------------------------------------------------

_DURCH = ("Content-Type", "Content-Length")


async def durchreichen(anfrage: web.Request, wer: str | None = None) -> web.StreamResponse:
    """Anfrage 1:1 an den Dienst, Koerper gestreamt (Pakete bis 500 MB)."""
    kopf = {k: v for k, v in anfrage.headers.items() if k in _DURCH}
    kopf["X-Objekte-Schluessel"] = _schluessel()
    kopf["X-Objekte-Basis"] = f"https://{anfrage.host}" if anfrage.host else ""
    if wer:
        # Geraetenamen koennen Umlaute haben -- Kopfzeilen vertragen nur ASCII
        from urllib.parse import quote
        kopf["X-Objekte-Wer"] = quote(wer)
    ziel = DIENST + anfrage.path_qs
    try:
        async with ClientSession(timeout=ClientTimeout(total=900)) as s:
            async with s.request(anfrage.method, ziel, headers=kopf,
                                 data=anfrage.content if anfrage.can_read_body else None) as r:
                inhalt = await r.read()
                antwort = web.Response(body=inhalt, status=r.status)
                for k in ("Content-Type", "Cache-Control", "Content-Security-Policy"):
                    if k in r.headers:
                        antwort.headers[k] = r.headers[k]
                return antwort
    except Exception as e:
        log.warning("objekte nicht erreichbar (%s): %s", type(e).__name__, e)
        return web.json_response({"fehler": "Raumaufnahme gerade nicht erreichbar"}, status=503)


# --- fuer Sarvis' Werkzeuge ------------------------------------------------------

def _rufen(methode: str, pfad: str, daten=None, zeit: float = 60):
    kopf = {"X-Objekte-Schluessel": _schluessel()}
    koerper = None
    if daten is not None:
        koerper = json.dumps(daten).encode()
        kopf["Content-Type"] = "application/json"
    a = urllib.request.Request(DIENST + pfad, data=koerper, headers=kopf, method=methode)
    with urllib.request.urlopen(a, timeout=zeit) as r:
        return json.loads(r.read() or b"null")


async def rufen(methode: str, pfad: str, daten=None, zeit: float = 60):
    return await asyncio.to_thread(_rufen, methode, pfad, daten, zeit)


# --- Rueckweg: melden ------------------------------------------------------------

async def melden(anfrage: web.Request) -> web.Response:
    if anfrage.remote not in ("127.0.0.1", "::1") or "X-Real-IP" in anfrage.headers:
        return web.json_response({"fehler": "nur intern"}, status=403)
    soll = _schluessel()
    if not soll or not hmac.compare_digest(soll, anfrage.headers.get("X-Objekte-Schluessel", "")):
        return web.json_response({"fehler": "kein Zugang"}, status=401)
    try:
        d = await anfrage.json()
    except Exception:
        return web.json_response({"fehler": "kein JSON"}, status=400)
    if not isinstance(d, dict) or not isinstance(d.get("blaetter") or [], list):
        return web.json_response({"fehler": "Form stimmt nicht"}, status=400)
    from .. import anzeige as anzeige_modul
    from . import begleiter, blaetter
    from pathlib import Path

    kennungen = []
    gezeigt = []
    for b in [x for x in d.get("blaetter") or [] if isinstance(x, dict)]:
        typ = b.get("typ") if b.get("typ") in ("html", "pdf") else None
        try:
            # aufgeloest (.. und Symlinks), nur Dateien aus dem Datenordner des Dienstes
            pfad = Path(str(b.get("pfad") or "")).resolve()
            drin = pfad.is_relative_to(Path("/srv/data/objekte").resolve())
        except (OSError, ValueError):
            drin = False
        if not typ or not drin or not pfad.is_file():
            kennungen.append("")
            continue
        titel, datei = str(b.get("titel") or ""), str(b.get("datei") or "")
        alt = str(b.get("kennung") or "")
        if alt and blaetter.nachsehen(alt):
            await asyncio.to_thread(blaetter.erneuern, alt, pfad, typ, titel, datei)
            k = alt
        else:
            k = await asyncio.to_thread(blaetter.hinlegen, pfad, typ, titel, datei, 30.0)
        try:
            extra = await asyncio.to_thread(begleiter.anreichern, k)
        except Exception as e:
            log.warning("Vorschau %s: %s", k[:8], e)
            extra = {}
        kennungen.append(k)
        gezeigt.append((k, typ, titel, datei, pfad, extra))

    sicht = anzeige_modul.aktuelle()
    offen = False
    if sicht.ueber_netz():
        for k, typ, titel, datei, pfad, extra in gezeigt:
            if typ == "html":
                sicht.blatt(k, sorte="html", titel=titel, adresse=blaetter.adresse(k),
                            bytes_=pfad.stat().st_size, extra=extra or None)
            else:
                sicht.blatt(k, sorte="datei", titel=titel, adresse=blaetter.adresse(k),
                            datei=datei, bytes_=pfad.stat().st_size, extra=extra or None)
        w = d.get("werkstueck") if isinstance(d.get("werkstueck"), dict) else {}
        if w.get("sid"):
            try:
                from ..werkzeuge import werkraum
                e = await werkraum.rufen("POST", "/api/eintritt", {"id": w["sid"]})
                sicht.blatt(f"werkraum-{w['sid']}", sorte="werkraum",
                            titel=str(w.get("titel") or "Raum 3D"), adresse=e["adresse"])
            except Exception as e:
                log.warning("Eintritt %s: %s", w.get("sid"), e)
        draht = sicht.draht()
        offen = bool(draht and draht.wie_viele())

    satz, kopf = str(d.get("satz") or ""), str(d.get("kopf") or "")
    if satz:
        if _ruf["melden"] and kopf:
            try:
                _ruf["melden"](kopf, satz[:160])
            except Exception:
                pass
        if _ruf["sagen"]:
            # nicht auf das Sprechen warten -- der Dienst soll weiterrechnen
            asyncio.ensure_future(_ruf["sagen"](satz))
    return web.json_response({"kennungen": kennungen, "offen": offen})

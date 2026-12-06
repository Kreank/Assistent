"""HTTP-Wege fuer die Kontakte (seit 06.12.2026, Fahrplan Etappe 6).

Vertrag: einsatz/AENDERUNG-APP-KONTAKTE-2026-12-06.md. Alle Wege tragen den
Geraeteschluessel im Kopf X-Sarvis-Schluessel.

    POST /kontakte/abgleich            {"voll", "kontakte": [...], "geloescht": [...]}
    GET  /kontakte/stand               ob ein voller Abgleich noetig ist
    POST /kontakte/loeschen            Kopie auf dem Server loeschen
    GET  /kontakte/spitznamen          Saschas Spitznamen (Einstellungen)
    POST /kontakte/spitznamen/loeschen {"spitzname"}

Anruf und SMS laufen NICHT hier, sondern als Frage am Draht an das
sprechende Geraet (netz/handy.py): "anruf_starten", "sms_senden".
Namen und Nummern stehen nie im Laufprotokoll -- nur Anzahlen.
"""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from .. import kontakte as kt

log = logging.getLogger("sarvis.kontakte")


def _json(daten, status: int = 200) -> web.Response:
    return web.json_response(daten, status=status, headers={"Cache-Control": "no-store"})


async def _koerper(anfrage: web.Request) -> dict:
    try:
        k = await anfrage.json()
    except Exception:
        return {}
    return k if isinstance(k, dict) else {}


def anmelden(app: web.Application, wer) -> None:

    async def abgleich(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        k = await _koerper(anfrage)
        kontakte = k.get("kontakte")
        if kontakte is None:
            kontakte = []
        if not isinstance(kontakte, list) or not isinstance(k.get("geloescht") or [], list):
            return _json({"fehler": "kontakte und geloescht müssen Listen sein"}, 400)
        try:
            d = await asyncio.to_thread(kt.abgleich, geraet, kontakte,
                                        k.get("geloescht") or [], bool(k.get("voll")))
        except ValueError as e:
            return _json({"fehler": str(e)}, 400)
        if not d.get("gut"):
            return _json(d, 409 if d.get("voll_noetig") else 413)
        return _json(d)

    async def stand(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        return _json(await asyncio.to_thread(kt.stand, geraet))

    async def loeschen(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        k = await _koerper(anfrage)
        n = await asyncio.to_thread(kt.loeschen, None if k.get("alle_geraete") else geraet,
                                    bool(k.get("spitznamen")))
        log.info("Kontakte von %s gelöscht (%d)", geraet, n)
        return _json({"gut": True, "geloescht": n})

    async def spitznamen(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        liste = [{"spitzname": s["spitzname"], "name": s["name"], "seit": s.get("seit")}
                 for s in kt.spitznamen().values()]
        return _json({"spitznamen": sorted(liste, key=lambda s: s["spitzname"].casefold())})

    async def spitzname_loeschen(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        s = str((await _koerper(anfrage)).get("spitzname") or "")
        if not s:
            return _json({"fehler": "spitzname fehlt"}, 400)
        weg = await asyncio.to_thread(kt.spitzname_loeschen, s)
        if weg is None:
            return _json({"fehler": "diesen Spitznamen gibt es nicht"}, 404)
        return _json({"gut": True})

    app.router.add_post("/kontakte/abgleich", abgleich)
    app.router.add_get("/kontakte/stand", stand)
    app.router.add_post("/kontakte/loeschen", loeschen)
    app.router.add_get("/kontakte/spitznamen", spitznamen)
    app.router.add_post("/kontakte/spitznamen/loeschen", spitzname_loeschen)

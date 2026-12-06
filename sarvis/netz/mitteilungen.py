"""HTTP-Wege fuer Mitteilungen vom Handy (seit 06.12.2026, Fahrplan Etappe 5).

Vertrag: einsatz/AENDERUNG-APP-MITTEILUNGEN-2026-12-06.md. Alle Wege tragen
den Geraeteschluessel im Kopf X-Sarvis-Schluessel (HTTPS ueber Caddy), wie
/standort und /kamera.

    POST /mitteilungen/einliefern   Buendel vom Handy (neu, geaendert, entfernt,
                                    abgleich)
    GET  /mitteilungen/stand        was gerade auf dem Server liegt (Einstellungen)
    POST /mitteilungen/vergessen    {"app"?} -- alles bzw. eine App sofort loeschen
    GET  /mitteilungen/regeln       Wichtig-Regeln (Einstellungen)
    POST /mitteilungen/regel/loeschen {"id"}

Inhalte von Mitteilungen stehen nie im Laufprotokoll -- nur Anzahlen.
Die Antwort an eine Mitteilung geht NICHT ueber HTTP, sondern als
Draht-Nachricht "mitteilung_antworten" (sarvis/mitteilungen.antworten).
"""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from .. import mitteilungen as mt

log = logging.getLogger("sarvis.mitteilungen")

KOERPER_MAX = 1024 * 1024


def _json(daten, status: int = 200) -> web.Response:
    return web.json_response(daten, status=status, headers={"Cache-Control": "no-store"})


async def _koerper(anfrage: web.Request) -> dict | None:
    if anfrage.content_length and anfrage.content_length > KOERPER_MAX:
        return None
    try:
        roh = await anfrage.read()
        if len(roh) > KOERPER_MAX:
            return None
        import json
        k = json.loads(roh or b"{}")
    except Exception:
        return {}
    return k if isinstance(k, dict) else {}


def anmelden(app: web.Application, wer) -> None:

    async def einliefern(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        k = await _koerper(anfrage)
        if k is None:
            return _json({"fehler": "zu gross (1 MB)"}, 413)
        buendel = k.get("mitteilungen") or []
        entfernt = k.get("entfernt") or []
        if not isinstance(buendel, list) or not isinstance(entfernt, list):
            return _json({"fehler": "mitteilungen und entfernt muessen Listen sein"}, 400)
        if len(buendel) > mt.MAX_BUENDEL:
            return _json({"fehler": f"hoechstens {mt.MAX_BUENDEL} je Buendel"}, 413)
        e = await asyncio.to_thread(mt.einliefern, geraet, buendel, entfernt,
                                    bool(k.get("abgleich")))
        meldungen = e.pop("meldungen", [])
        if meldungen:
            await mt.melden(meldungen)
        log.info("Mitteilungen von %s: %d neu, %d geändert, %d entfernt, %d Codes verworfen, "
                 "%d Wichtig-Meldungen", geraet, e["neu"], e["aktualisiert"], len(entfernt),
                 e["verworfen_codes"], len(meldungen))
        return _json({"gut": True, **e, "wichtig": len(meldungen)})

    async def stand(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        return _json(await asyncio.to_thread(mt.stand))

    async def vergessen(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        k = await _koerper(anfrage) or {}
        weg = await asyncio.to_thread(mt.alle_vergessen, str(k.get("app") or ""))
        log.info("Mitteilungen vergessen auf Wunsch von %s: %d", geraet, weg)
        return _json({"gut": True, "entfernt": weg})

    async def regeln(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        liste = [{**r, "text": mt.regel_text(r)} for r in await asyncio.to_thread(mt.regeln)]
        return _json({"regeln": liste})

    async def regel_loeschen(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        kennung = str((await _koerper(anfrage) or {}).get("id") or "")
        if not kennung:
            return _json({"fehler": "id fehlt"}, 400)
        weg = await asyncio.to_thread(mt.regel_loeschen, "", kennung)
        if not weg:
            return _json({"fehler": "diese Regel gibt es nicht"}, 404)
        return _json({"gut": True})

    async def wache_starten(_app) -> None:
        _app["mitteilungen_wache"] = asyncio.create_task(mt.wache())

    async def wache_stoppen(_app) -> None:
        t = _app.get("mitteilungen_wache")
        if t is not None:
            t.cancel()

    app.router.add_post("/mitteilungen/einliefern", einliefern)
    app.router.add_get("/mitteilungen/stand", stand)
    app.router.add_post("/mitteilungen/vergessen", vergessen)
    app.router.add_get("/mitteilungen/regeln", regeln)
    app.router.add_post("/mitteilungen/regel/loeschen", regel_loeschen)
    app.on_startup.append(wache_starten)
    app.on_cleanup.append(wache_stoppen)

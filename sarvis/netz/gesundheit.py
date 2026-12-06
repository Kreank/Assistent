"""HTTP-Wege fuer Gesundheit und Schlaf (seit 06.12.2026, Fahrplan Etappe 11).

Vertrag: einsatz/AENDERUNG-APP-GESUNDHEIT-2026-12-06.md. Alle Wege tragen den
Geraeteschluessel im Kopf X-Sarvis-Schluessel.

    POST /gesundheit/abgleich        {"von", "bis", "schritte", "schlaf", "puls", "gewicht"}
    GET  /gesundheit/stand           was der Server hat, ob voll abgeglichen werden muss
    POST /gesundheit/loeschen        {} alles, {"arten": ["gewicht"]} einzelne
    GET  /gesundheit/einstellungen   Schlaf im Ueberblick, Bewegungs-Erinnerung
    POST /gesundheit/einstellungen   {"ueberblick", "erinnerung", "schwelle", "tage", "uhrzeit"}

Werte stehen nie im Laufprotokoll -- nur Anzahlen. Dazu der Takt der
Bewegungs-Erinnerung (gesundheit.wache), gestartet mit dem Server.
"""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from .. import gesundheit as gs

log = logging.getLogger("sarvis.gesundheit")


def _json(daten, status: int = 200) -> web.Response:
    return web.json_response(daten, status=status, headers={"Cache-Control": "no-store"})


async def _koerper(anfrage: web.Request) -> dict | None:
    try:
        k = await anfrage.json()
    except Exception:
        return None
    return k if isinstance(k, dict) else None


def _einstellungen_aussen(e: dict) -> dict:
    return {k: e.get(k) for k in ("ueberblick", "erinnerung", "schwelle", "tage", "uhrzeit")}


def anmelden(app: web.Application, wer) -> None:

    async def abgleich(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        k = await _koerper(anfrage)
        if k is None:
            return _json({"fehler": "Körper muss ein JSON-Objekt sein"}, 400)
        try:
            d = await asyncio.to_thread(gs.abgleich, geraet, k)
        except ValueError as e:
            return _json({"fehler": str(e)}, 400)
        return _json(d)

    async def stand(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        return _json(await asyncio.to_thread(gs.stand))

    async def loeschen(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        k = await _koerper(anfrage) or {}
        arten = k.get("arten")
        if arten is not None and (not isinstance(arten, list)
                                  or any(a not in gs.ARTEN for a in arten)):
            return _json({"fehler": f"arten: Liste aus {', '.join(gs.ARTEN)}"}, 400)
        zahlen = await asyncio.to_thread(gs.loeschen, arten or None)
        log.info("Gesundheitsdaten gelöscht von %s (%s)", geraet,
                 ", ".join(arten) if arten else "alles")
        return _json({"gut": True, "geloescht": zahlen})

    async def einstellungen(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        if anfrage.method == "POST":
            k = await _koerper(anfrage)
            if k is None:
                return _json({"fehler": "Körper muss ein JSON-Objekt sein"}, 400)
            felder = {f: k.get(f) for f in ("ueberblick", "erinnerung", "schwelle", "tage", "uhrzeit")
                      if f in k}
            try:
                e = await asyncio.to_thread(lambda: gs.einstellungen_setzen(**felder))
            except (ValueError, TypeError) as fehler:
                return _json({"fehler": str(fehler)}, 400)
            return _json({"gut": True, **_einstellungen_aussen(e)})
        return _json(_einstellungen_aussen(await asyncio.to_thread(gs.einstellungen)))

    async def wache_starten(_app) -> None:
        _app["gesundheit_wache"] = asyncio.create_task(gs.wache())

    async def wache_stoppen(_app) -> None:
        t = _app.get("gesundheit_wache")
        if t is not None:
            t.cancel()

    app.router.add_post("/gesundheit/abgleich", abgleich)
    app.router.add_get("/gesundheit/stand", stand)
    app.router.add_post("/gesundheit/loeschen", loeschen)
    app.router.add_get("/gesundheit/einstellungen", einstellungen)
    app.router.add_post("/gesundheit/einstellungen", einstellungen)
    app.on_startup.append(wache_starten)
    app.on_cleanup.append(wache_stoppen)

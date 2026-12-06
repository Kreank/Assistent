"""HTTP-Wege fuer den Standort (seit 06.12.2026, Fahrplan Etappe 3).

Vertrag: einsatz/AENDERUNG-APP-STANDORT-2026-12-06.md. Alle Wege tragen den
Geraeteschluessel im Kopf X-Sarvis-Schluessel, wie /datei und /ablage.

    POST /standort/ort                 grober Ort (nur wenn die App gefragt wurde
                                       oder Sascha in der App "hier" tippt)
    POST /standort/ort/vergessen       letzten Ort sofort verwerfen
    GET  /standort/geofences           was das Handy ueberwachen soll
    POST /standort/ausgeloest          Zone betreten/verlassen
    GET  /standort/orte                eigene Orte + Ortserinnerungen (Einstellungen)
    POST /standort/erinnerung/loeschen {"id"}
    POST /standort/orte/loeschen       {"name"}

Koordinaten stehen nie im Laufprotokoll.
"""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from .. import standort as so

log = logging.getLogger("sarvis.standort")


def _json(daten, status: int = 200) -> web.Response:
    return web.json_response(daten, status=status, headers={"Cache-Control": "no-store"})


async def _koerper(anfrage: web.Request) -> dict:
    try:
        k = await anfrage.json()
    except Exception:
        return {}
    return k if isinstance(k, dict) else {}


def anmelden(app: web.Application, wer) -> None:
    """Wege eintragen und den Takt der Losgeh-Warnung beim Hochfahren starten."""

    async def ort(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        k = await _koerper(anfrage)
        alter = k.get("alter_s")
        zeit = None
        if alter is not None:
            try:
                import time
                zeit = time.time() - max(0.0, float(alter))
            except (TypeError, ValueError):
                return _json({"fehler": "alter_s muss eine Zahl sein"}, 400)
        e = so.setzen(k.get("lat"), k.get("lon"), k.get("genau_m"), geraet, zeit)
        if e is None:
            return _json({"fehler": "lat/lon fehlen oder sind ungültig"}, 400)
        return _json({"gut": True, "gilt_bis": e["zeit"] + so.ORT_GILT_S})

    async def ort_vergessen(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        so.vergessen()
        return _json({"gut": True})

    async def geofences(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        d = await asyncio.to_thread(so.geofences)
        try:
            d["ort_fenster"] = await so.ort_fenster()
        except Exception:
            d["ort_fenster"] = []
        return _json(d)

    async def ausgeloest(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        k = await _koerper(anfrage)
        zone = str(k.get("zone") or "")
        erinnerung = str(k.get("erinnerung") or "")
        art = str(k.get("art") or "")
        if not zone and not erinnerung:
            return _json({"fehler": "zone oder erinnerung fehlt"}, 400)
        if art and art not in ("ankommen", "verlassen"):
            return _json({"fehler": "art: ankommen oder verlassen"}, 400)
        antwort = await asyncio.to_thread(so.ausgeloest, zone, erinnerung, art, geraet)
        if not antwort.get("gut"):
            return _json(antwort, 404 if "gibt es nicht" in antwort.get("fehler", "") else 409)
        return _json(antwort)

    async def orte(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        d = await asyncio.to_thread(so.geofences)
        eigene = [{"name": o["name"], "adresse": o.get("adresse", ""),
                   "radius_m": o["radius_m"], "lat": o["lat"], "lon": o["lon"]}
                  for o in so.orte().values()]
        return _json({"orte": eigene, "erinnerungen": d["erinnerungen"], "stand": d["stand"]})

    async def erinnerung_loeschen(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        kennung = str((await _koerper(anfrage)).get("id") or "")
        if not kennung:
            return _json({"fehler": "id fehlt"}, 400)
        weg = await asyncio.to_thread(so.erinnerung_loeschen, kennung)
        if weg is None:
            return _json({"fehler": "diese Erinnerung gibt es nicht"}, 404)
        log.info("Ortserinnerung geloescht von %s", geraet)
        return _json({"gut": True, "stand": so.stand()})

    async def ort_loeschen(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        name = str((await _koerper(anfrage)).get("name") or "")
        weg = await asyncio.to_thread(so.ort_loeschen, name)
        if weg is None:
            return _json({"fehler": "diesen Ort gibt es nicht"}, 404)
        return _json({"gut": True})

    async def wache_starten(_app) -> None:
        _app["standort_wache"] = asyncio.create_task(so.wache())

    async def wache_stoppen(_app) -> None:
        t = _app.get("standort_wache")
        if t is not None:
            t.cancel()

    app.router.add_post("/standort/ort", ort)
    app.router.add_post("/standort/ort/vergessen", ort_vergessen)
    app.router.add_get("/standort/geofences", geofences)
    app.router.add_post("/standort/ausgeloest", ausgeloest)
    app.router.add_get("/standort/orte", orte)
    app.router.add_post("/standort/erinnerung/loeschen", erinnerung_loeschen)
    app.router.add_post("/standort/orte/loeschen", ort_loeschen)
    app.on_startup.append(wache_starten)
    app.on_cleanup.append(wache_stoppen)

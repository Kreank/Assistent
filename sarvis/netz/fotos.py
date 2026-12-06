"""HTTP-Wege fuer die Fotosuche (seit 06.12.2026, Fahrplan Etappe 10).

Vertrag: einsatz/AENDERUNG-APP-FOTOS-2026-12-06.md. Alle Wege tragen den
Geraeteschluessel im Kopf X-Sarvis-Schluessel.

    POST /fotos/abgleich   {"voll", "lauf", "ende", "fotos": [...], "geloescht": [...]}
    POST /fotos/vorschau   multipart: id, bild (JPEG/PNG/WebP, hoechstens 512 px)
    GET  /fotos/stand      wie weit Abgleich und Beschreibung sind
    POST /fotos/loeschen   Kopie auf dem Server loeschen (Index + Vorschauen)

"Foto oeffnen" laeuft NICHT hier, sondern als Nachricht am Draht an das
Geraet, dem das Foto gehoert ("foto_oeffnen", werkzeuge/fotos.py).
Im Laufprotokoll stehen nur Anzahlen, nie Kennungen, Orte oder Zeiten.
"""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from .. import fotos as ft

log = logging.getLogger("sarvis.fotos")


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
        fotos = k.get("fotos") if k.get("fotos") is not None else []
        if not isinstance(fotos, list) or not isinstance(k.get("geloescht") or [], list):
            return _json({"fehler": "fotos und geloescht müssen Listen sein"}, 400)
        try:
            d = await asyncio.to_thread(ft.abgleich, geraet, fotos, k.get("geloescht") or [],
                                        bool(k.get("voll")), str(k.get("lauf") or ""),
                                        bool(k.get("ende")))
        except ValueError as e:
            return _json({"fehler": str(e)}, 400)
        if not d.get("gut"):
            return _json(d, 409 if d.get("voll_noetig") else 413)
        return _json(d)

    async def vorschau(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        if anfrage.content_length and anfrage.content_length > ft.VORSCHAU_MAX + 64 * 1024:
            return _json({"fehler": "zu gross", "hoechstens": ft.VORSCHAU_MAX}, 413)
        kennung, roh = "", bytearray()
        try:
            teile = await anfrage.multipart()
            while True:
                teil = await teile.next()
                if teil is None:
                    break
                if teil.name == "bild":
                    while True:
                        brocken = await teil.read_chunk(64 * 1024)
                        if not brocken:
                            break
                        roh += brocken
                        if len(roh) > ft.VORSCHAU_MAX:
                            return _json({"fehler": "zu gross",
                                          "hoechstens": ft.VORSCHAU_MAX}, 413)
                elif teil.name == "id":
                    kennung = (await teil.text())[:100]
        except Exception:
            return _json({"fehler": "multipart erwartet"}, 400)
        d, fehler = await asyncio.to_thread(ft.vorschau_annehmen, geraet, kennung, bytes(roh))
        if d is None:
            status = {"zu gross": 413, "unbekannt": 404}.get(fehler, 415 if "Bild" in fehler else 400)
            if fehler == "unbekannt":
                fehler = "Dieses Foto kenne ich nicht – erst abgleichen."
            return _json({"fehler": fehler}, status)
        return _json(d)

    async def stand(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        s = await asyncio.to_thread(ft.stand, geraet)
        s["satz"] = ft.stand_satz(s)
        return _json(s)

    async def loeschen(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        k = await _koerper(anfrage)
        n = await asyncio.to_thread(ft.loeschen, None if k.get("alle_geraete") else geraet)
        log.info("Fotoindex von %s gelöscht (%d)", geraet, n)
        return _json({"gut": True, "geloescht": n})

    # Die Abgleich-Anfrage darf groesser sein als eine Draht-Nachricht nicht:
    # 2000 Eintraege sind rund 400 KB, das passt in NACHRICHT_MAX (4 MB).
    app.router.add_post("/fotos/abgleich", abgleich)
    app.router.add_post("/fotos/vorschau", vorschau)
    app.router.add_get("/fotos/stand", stand)
    app.router.add_post("/fotos/loeschen", loeschen)

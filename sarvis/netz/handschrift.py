"""HTTP-Wege der Handschrift-Notizen (seit 07.12.2026).

Vertrag: einsatz/AENDERUNG-APP-HANDSCHRIFT-2026-12-07.md. Die Logik steht
in sarvis/handschrift.py; hier nur Zugang, Grenzen, JSON und Fehlerform.
Alles mit X-Sarvis-Schluessel, sonst 401.

    POST /handschrift                         Seite abschicken (202, idempotent)
    GET  /handschrift?offen=1                 Karten, die noch warten (Web-App)
    GET  /handschrift/<kennung>               Stand wie die Draht-Nachricht
    POST /handschrift/<kennung>/ausfuehren    {"ja": ["v1", …]}  (409 beim zweiten Mal)
    GET  /ablage/handschrift/<schluessel>?seite=1   Originalseite als PNG
    GET  /ablage/bild/<name>                  Skizzen-Ausschnitt als PNG

Warum der Koerper hier selbst gelesen wird: Die Anwendung erlaubt je
Anfrage nur 4 MB (server.NACHRICHT_MAX, fuer den Draht gedacht). Ein
Blatt darf als PNG 8 MB haben, base64 also rund 11 MB.
"""
from __future__ import annotations

import asyncio
import json
import logging

from aiohttp import web

from .. import handschrift

log = logging.getLogger("sarvis.handschrift")


def _json(daten, status: int = 200) -> web.Response:
    return web.json_response(daten, status=status, headers={"Cache-Control": "no-store"})


def _kein_zugang() -> web.Response:
    return _json({"fehler": "kein Zugang"}, 401)


def anmelden(app: web.Application, wer) -> None:

    async def abschicken(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _kein_zugang()
        if anfrage.content_length and anfrage.content_length > handschrift.KOERPER_MAX:
            return _json({"fehler": "Das Blatt ist zu groß (höchstens 8 MB)."}, 413)
        roh = bytearray()
        while True:
            brocken = await anfrage.content.read(256 * 1024)
            if not brocken:
                break
            roh += brocken
            if len(roh) > handschrift.KOERPER_MAX:
                return _json({"fehler": "Das Blatt ist zu groß (höchstens 8 MB)."}, 413)
        try:
            k = json.loads(bytes(roh).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return _json({"fehler": "JSON erwartet"}, 400)
        if not isinstance(k, dict):
            return _json({"fehler": "JSON-Objekt erwartet"}, 400)
        try:
            status, stand = await asyncio.to_thread(handschrift.annehmen, k, geraet)
        except handschrift.HandschriftFehler as f:
            return _json({"fehler": f.text}, f.status)
        if status == 202:
            handschrift._melden(stand["kennung"])
            handschrift.lesen_starten(stand["kennung"])
        return _json(stand, status)

    async def offene(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _kein_zugang()
        return _json({"eintraege": await asyncio.to_thread(handschrift.offene)})

    async def stand(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _kein_zugang()
        d = await asyncio.to_thread(handschrift.stand, anfrage.match_info["kennung"])
        if d is None:
            return _json({"fehler": "Diese Handschrift gibt es nicht."}, 404)
        return _json(d)

    async def ausfuehren(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _kein_zugang()
        try:
            k = await anfrage.json()
        except Exception:
            return _json({"fehler": "JSON erwartet"}, 400)
        if not isinstance(k, dict):
            return _json({"fehler": "JSON-Objekt erwartet"}, 400)
        try:
            d = await handschrift.ausfuehren(anfrage.match_info["kennung"], k.get("ja"))
        except handschrift.HandschriftFehler as f:
            return _json({"fehler": f.text, **f.daten}, f.status)
        log.info("Handschrift %s ausgeführt von %s", anfrage.match_info["kennung"], geraet)
        return _json(d)

    def _png(pfad) -> web.Response:
        return web.Response(body=pfad.read_bytes(), content_type="image/png",
                            headers={"Cache-Control": "private, max-age=86400"})

    async def seite(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _kein_zugang()
        try:
            n = int(anfrage.query.get("seite") or 1)
        except ValueError:
            return _json({"fehler": "seite muss eine Zahl sein"}, 400)
        p = await asyncio.to_thread(handschrift.seite_pfad,
                                    anfrage.match_info["schluessel"], n)
        if p is None:
            return _json({"fehler": "Diese Seite gibt es nicht."}, 404)
        return await asyncio.to_thread(_png, p)

    async def bild(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _kein_zugang()
        p = await asyncio.to_thread(handschrift.bild_pfad, anfrage.match_info["name"])
        if p is None:
            return _json({"fehler": "Dieses Bild gibt es nicht."}, 404)
        return await asyncio.to_thread(_png, p)

    app.router.add_post("/handschrift", abschicken)
    app.router.add_get("/handschrift", offene)
    app.router.add_get("/handschrift/{kennung}", stand)
    app.router.add_post("/handschrift/{kennung}/ausfuehren", ausfuehren)
    app.router.add_get("/ablage/handschrift/{schluessel}", seite)
    app.router.add_get("/ablage/bild/{name}", bild)

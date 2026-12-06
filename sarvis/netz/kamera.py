"""HTTP-Weg fuer die Kamera (seit 06.12.2026, Fahrplan Etappe 4).

Vertrag: einsatz/AENDERUNG-APP-KAMERA-2026-12-06.md.

    POST /kamera            multipart: bild (Pflicht), frage, nummer, text, bloecke
    POST /kamera/verwerfen  {"bild": "<kennung>"} oder {} fuer alle

Warum HTTP und nicht der Draht: dieselbe Begruendung wie bei /datei -- ein
Foto sprengt mit base64 schnell die 4 MB je Nachricht.

Drei Faelle, je nachdem was mitkommt:

  nummer   Antwort auf "kamera_ausloesen" vom Server (Sarvis wollte sehen).
           Das wartende Werkzeug bekommt das Bild sofort.
  frage    Sascha hat getippt/gesagt, was er wissen will. Die Frage geht wie
           ein Zuruf ins Gespraech; Sarvis sieht im Vorspann, dass ein Foto da
           ist, und holt es sich mit kamera_ansehen.
  nichts   Bild liegt bereit (3 Minuten "das Foto von eben"), die Frage kommt
           gleich gesprochen ueber den Draht ("sprache").
"""
from __future__ import annotations

import asyncio
import json
import logging

from aiohttp import web

from .. import kamera

log = logging.getLogger("sarvis.kamera")


def _json(daten, status: int = 200) -> web.Response:
    return web.json_response(daten, status=status, headers={"Cache-Control": "no-store"})


def anmelden(app: web.Application, wer, endpunkt=None) -> None:
    """endpunkt: der Endpunkt aus server.py -- fuer zuruf_an (Frage ins Gespraech)."""

    async def bild(anfrage: web.Request) -> web.Response:
        geraet = await wer(anfrage)
        if geraet is None:
            return _json({"fehler": "kein Zugang"}, 401)
        if anfrage.content_length and anfrage.content_length > kamera.BILD_MAX + 256 * 1024:
            return _json({"fehler": "zu gross", "hoechstens": kamera.BILD_MAX}, 413)
        felder: dict[str, str] = {}
        roh = bytearray()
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
                        if len(roh) > kamera.BILD_MAX:
                            return _json({"fehler": "zu gross",
                                          "hoechstens": kamera.BILD_MAX}, 413)
                elif teil.name in ("frage", "nummer", "text", "bloecke"):
                    felder[teil.name] = (await teil.text())[:20000]
        except Exception:
            return _json({"fehler": "multipart erwartet"}, 400)
        if not roh:
            return _json({"fehler": "kein Feld 'bild'"}, 400)
        bloecke = None
        if felder.get("bloecke"):
            try:
                bloecke = json.loads(felder["bloecke"])
            except ValueError:
                return _json({"fehler": "bloecke ist kein JSON"}, 400)
        e, fehler = await asyncio.to_thread(
            kamera.annehmen, bytes(roh), geraet, felder.get("frage", ""),
            felder.get("text", ""), bloecke)
        if e is None:
            return _json({"fehler": fehler}, 413 if fehler == "zu gross" else 415)
        antwort = {"gut": True, "bild": e["kennung"],
                   "bis": e["zeit"] + kamera.BILD_GILT_S}
        nummer = felder.get("nummer", "").strip()
        if nummer:
            from . import handy
            antwort["angenommen"] = handy.erfuellen(nummer, {"bild": e["kennung"]})
            if not antwort["angenommen"]:
                # Zu spaet -- das Werkzeug hat aufgegeben. Das Bild bleibt als
                # "Foto von eben" liegen, Sarvis sieht es beim naechsten Zuruf.
                antwort["spaet"] = True
        elif e["frage"] and endpunkt is not None and endpunkt.zuruf_an is not None:
            await endpunkt.zuruf_an(e["frage"], geraet)
            antwort["frage_gestellt"] = True
        else:
            antwort["wartet_auf_frage"] = True
        log.info("Kamerabild %s von %s (%d KB)", e["kennung"], geraet, len(e["jpeg"]) // 1024)
        return _json(antwort)

    async def verwerfen(anfrage: web.Request) -> web.Response:
        if await wer(anfrage) is None:
            return _json({"fehler": "kein Zugang"}, 401)
        try:
            k = await anfrage.json()
        except Exception:
            k = {}
        n = kamera.verwerfen(str((k or {}).get("bild") or ""))
        return _json({"gut": True, "verworfen": n})

    app.router.add_post("/kamera", bild)
    app.router.add_post("/kamera/verwerfen", verwerfen)

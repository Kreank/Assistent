"""Das Handy etwas fragen -- den Ort, ein Foto (seit 06.12.2026).

Bisher fragte der Server nur EIN Geraet etwas: das mit dem Browser
(traeger.fragen, fuer die Web-Werkzeuge). Ort und Kamera gehoeren aber
dem Geraet, mit dem Sascha gerade spricht -- und nur, wenn es das kann.
Deshalb hier ein eigener, kleiner Weg:

    Server -> Handy   {"art": "ort_frage", "nummer": "…", …}
    Handy -> Server   {"art": "antwort", "nummer": "…", "inhalt": {…}}

Die Antwort laeuft ueber denselben Weg wie jede andere ("antwort" in
server._verarbeiten -> Oberflaeche.antwort). Wer zusaetzlich per HTTP
antwortet (die Kamera schickt das Bild per POST, weil es zu gross fuer
den Draht ist), loest dieselbe Nummer mit erfuellen() ein.

WELCHES GERAET: das, dem gerade geantwortet wird (anzeige.ziel()) -- und
nur dieses, wenn es die Faehigkeit gemeldet hat. Spricht gerade niemand
(Hintergrundtakt), das erste verbundene Geraet, das sie hat.
Kein Geraet mit der Faehigkeit -> None, und der Aufrufer sagt ehrlich,
dass es gerade nicht geht. Gefragt wird nie "an alle": Zwei Handys, die
gleichzeitig ihren Ort schicken, waeren schon ein Bewegungsprotokoll.
"""
from __future__ import annotations

import asyncio
import logging
from uuid import uuid4

log = logging.getLogger("sarvis.handy")

# Nummer -> Future. Fuer Antworten, die nicht ueber den Draht kommen.
_wartend: dict[str, asyncio.Future] = {}


def _traeger():
    try:
        from .. import anzeige
        return anzeige.aktuelle().draht()
    except Exception:
        return None


def geraet_mit(faehigkeit: str, ausweichen: bool = False):
    """Die Oberflaeche, die gefragt wuerde -- oder None.

    ausweichen=True (seit 06.12.2026, Handy steuern): Kann das sprechende
    Geraet es nicht (Weboberflaeche am PC), nimm das erste verbundene, das
    es kann. Fuer Ort und Kamera bleibt es streng -- dort waere das ein
    heimlicher Blick durchs Handy in der Tasche. "Taschenlampe an" oder
    "wo ist mein Handy?" vom PC aus meint dagegen genau das Handy, und die
    Wirkung ist am Geraet selbst zu sehen und zu hoeren.
    """
    traeger = _traeger()
    if traeger is None or not getattr(traeger, "oberflaechen", None):
        return None
    try:
        from .. import anzeige
        ziel = anzeige.ziel()
    except Exception:
        ziel = None
    alle = [o for o in traeger.oberflaechen if faehigkeit in o.faehigkeiten]
    if not alle:
        return None
    if ziel:
        # Spricht Sascha gerade von einem Geraet, gilt NUR dieses. Fragt er am
        # Rechner nach dem Wetter, geht keine Frage ans Handy in der Tasche.
        eigenes = next((o for o in alle if o.name == ziel), None)
        if eigenes is not None or not ausweichen:
            return eigenes
    # Niemand spricht (Hintergrundtakt der Losgeh-Warnung) oder Ausweichen
    # erlaubt und das sprechende Geraet kann es nicht: das erste Geraet.
    return alle[0]


async def fragen(art: str, faehigkeit: str, sekunden: float,
                 ausweichen: bool = False, **felder) -> tuple[dict | None, str]:
    """Eine Frage an das passende Geraet. (inhalt, geraetename).

    inhalt None heisst: niemand da, der es kann, oder keine Antwort in
    der Zeit. Der Aufrufer unterscheidet das nicht -- fuer Sascha ist es
    derselbe Satz.
    """
    o = geraet_mit(faehigkeit, ausweichen)
    if o is None:
        return None, ""
    schleife = asyncio.get_running_loop()
    nummer = uuid4().hex[:12]
    fut = schleife.create_future()
    o.offen[nummer] = fut
    _wartend[nummer] = fut
    o.einlegen({"art": art, "nummer": nummer, **felder})
    try:
        inhalt = await asyncio.wait_for(asyncio.shield(fut), sekunden)
        return (inhalt if isinstance(inhalt, dict) else {}), o.name
    except (asyncio.TimeoutError, asyncio.CancelledError):
        return None, o.name
    finally:
        o.offen.pop(nummer, None)
        _wartend.pop(nummer, None)


def erfuellen(nummer: str, inhalt: dict) -> bool:
    """Eine offene Frage von aussen beantworten (z. B. per HTTP)."""
    fut = _wartend.get(str(nummer or ""))
    if fut is None or fut.done():
        return False
    fut.set_result(inhalt)
    return True


def senden_an(geraet: str | None, felder: dict) -> None:
    """Etwas an ein Geraet (oder an alle mit None) schicken."""
    traeger = _traeger()
    if traeger is None:
        return
    try:
        if geraet:
            traeger.senden_gezielt(geraet, felder)
        else:
            traeger.senden(felder)
    except Exception as e:
        log.warning("an %s nicht gesendet: %s", geraet or "alle", e)

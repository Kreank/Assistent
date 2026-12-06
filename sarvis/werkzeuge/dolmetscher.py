# -*- coding: utf-8 -*-
"""Werkzeug `dolmetscher` (seit 06.12.2026, Fahrplan Etappe 9).

Schaltet den Live-Dolmetscher an (mit Sprache) oder aus. Die Arbeit
selbst macht sarvis/dolmetscher.py -- dort steht auch, warum nichts davon
an den Kopf oder ins Gedächtnis geht.

Stufe "still": Es geht nichts in Saschas Namen nach außen; der Modus ist
sofort zu hören und zu sehen und mit „Dolmetscher aus“ oder dem Knopf
beendet.
"""
from __future__ import annotations

from claude_agent_sdk import tool

from ..dolmetscher import FREMDE, SPRACHEN, kern

FAEHIGKEIT = "kann_dolmetscher"


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


def werkzeuge(protokoll=None, leuchten=None) -> list:
    from .. import anzeige

    sprachen = ", ".join(f"{s} = {SPRACHEN[s]['name']}" for s in FREMDE)

    @tool(
        "dolmetscher",
        "Live-Dolmetscher zwischen Sascha (Deutsch) und einem Gegenüber. "
        "tun='an' mit sprache startet ihn ('Dolmetsch mal Englisch', 'übersetz für "
        "mich ins Polnische', 'ich brauch einen Dolmetscher für Türkisch'); "
        f"möglich: {sprachen}. Ohne genannte Sprache: Englisch. Ab dann hört Sarvis "
        "ohne Weckwort zu, erkennt je Satz die Sprache und übersetzt gesprochen und als "
        "Text in die andere – diese Sätze kommen NICHT mehr bei dir an. Beendet wird mit "
        "„Dolmetscher aus“ / „danke, fertig“ (auch in der Fremdsprache), dem Knopf in der "
        "App oder nach 3 Minuten Ruhe. tun='aus' beendet ihn sofort. Nach dem Start sagst "
        "du nur EINEN kurzen deutschen Satz (z. B. „Dolmetscher läuft – Deutsch und "
        "Englisch.“); den Gruß an das Gegenüber spricht der Dolmetscher selbst.",
        {"type": "object", "properties": {
            "tun": {"type": "string", "enum": ["an", "aus"]},
            "sprache": {"type": "string", "enum": list(FREMDE),
                        "description": "Sprache des Gegenübers (nur bei tun='an')."},
        }, "required": ["tun"]},
    )
    async def dolmetscher(args):
        if leuchten:
            leuchten("Programme")
        tun = str(args.get("tun") or "")
        if tun == "aus":
            if await kern.beenden("werkzeug"):
                return _ok("Der Dolmetscher ist aus.")
            return _ok("Der Dolmetscher lief gar nicht.")
        if tun != "an":
            return _fehler("tun muss 'an' oder 'aus' sein.")
        geraet = anzeige.ziel()
        ok, text = await kern.starten(str(args.get("sprache") or "en"), geraet)
        if not ok:
            return _fehler(text)
        hinweis = ""
        try:
            from ..netz import handy as draht
            o = draht.geraet_mit(FAEHIGKEIT)
            if o is None:
                hinweis = (" Die geteilte Ansicht mit dem Text (eine Hälfte für das "
                           "Gegenüber) gibt es nur in der Sarvis-App; an diesem Gerät gibt "
                           "es die Übersetzung nur gesprochen.")
        except Exception:
            pass
        return _ok(text + hinweis + " Sag Sascha jetzt nur einen kurzen deutschen Satz, "
                   "dass es läuft und dass „Dolmetscher aus“ es beendet.")

    return [dolmetscher]


"""Raumscan-Werkzeuge fuer Sarvis (seit 29.11.2026).

Seit 30.11.2026 rechnet der eigene Dienst "objekte" (/srv/storage/projects/objekte,
127.0.0.1:9800). Sarvis ist nur noch Stimme und Bildschirm: diese Werkzeuge
rufen den Dienst, der Dienst meldet sich ueber netz/objekte.py zurueck.

  raum_referenzmass  Sascha nennt das echte Mass ("die Wand ist 4,15")
  raum_zeigen        die letzte Zeichnung wieder hinlegen
  raum_neu_rechnen   noch einmal rechnen
  raum_3d            3D nur auf Wunsch
"""
import json

from claude_agent_sdk import tool

from ..netz import objekte


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


async def _aktion(aktion: str, daten: dict | None = None) -> dict:
    try:
        return await objekte.rufen("POST", f"/api/raum/{aktion}", daten or {}, zeit=120)
    except Exception as e:
        return {"gut": False, "text": f"Die Raumaufnahme ist gerade nicht erreichbar ({type(e).__name__})."}


def werkzeuge(protokoll=None, leuchten=None, sagen=None, melden=None) -> list:
    objekte.einrichten(sagen=sagen, melden=melden)

    @tool(
        "raum_referenzmass",
        "Nach einer Raumaufnahme hat Sarvis gefragt, ob ein gemessenes Wandmaß stimmt "
        "('Wand A habe ich mit 4,20 Meter gemessen. Stimmt das?'). Nennt Sascha "
        "darauf ein anderes Maß ('nein, 4,15', 'die ist 415 Zentimeter'), ruf das mit "
        "mass_m in METERN auf (415 cm -> 4.15). Sagt er 'stimmt', ruf es mit dem "
        "genannten Maß auf. Nennt er eine andere Wand ('Wand B ist 3,38'), gib wand mit "
        "an. Rechnet die Zeichnung und den 3D-Raum nach.",
        {"type": "object", "properties": {
            "mass_m": {"type": "number", "description": "Das echte Maß in Metern."},
            "wand": {"type": "string", "description": "Wandbuchstabe (A, B, …); leer = die erfragte."},
        }, "required": ["mass_m"]},
    )
    async def raum_referenzmass(args):
        try:
            mass = float(args.get("mass_m"))
        except (TypeError, ValueError):
            return _fehler("Ich brauche das Maß als Zahl in Metern.")
        text = (await _aktion("referenzmass", {"mass_m": mass, "wand": str(args.get("wand") or "")})).get("text", "")
        if protokoll is not None:
            protokoll.merken(f"raum_referenzmass: {mass} m")
        return _ok(text)

    @tool(
        "raum_zeigen",
        "Legt die Zeichnung (Grundriss) des zuletzt aufgenommenen Raums wieder hin und "
        "gibt die Maße als Daten zurück: Wände, Türen, Fenster, Möbel. Für Fragen wie "
        "'zeig mir nochmal den Grundriss' oder 'wie breit ist das Sofa'.",
        {"type": "object", "properties": {}},
    )
    async def raum_zeigen(args):
        d = await _aktion("zeigen")
        if not d.get("gut"):
            return _fehler(d.get("text") or "Es gibt noch keinen aufgenommenen Raum.")
        raum = d["raum"]
        kurz = {k: raum[k] for k in ("raumhoehe", "waende", "oeffnungen")}
        kurz["moebel"] = [{k: m.get(k) for k in ("art", "name", "breite", "tiefe", "hoehe", "gemessen")}
                          for m in raum["moebel"]]
        kurz["bauteile"] = [{k: b.get(k) for k in ("art", "breite", "tiefe", "hoehe")}
                            for b in raum.get("bauteile") or []]
        return _ok(("Die Zeichnung liegt vor Sascha. " if d.get("offen") else "Gerade sieht niemand zu. ")
                   + "Maße (Meter, gemessen=false heißt geschätzt): "
                   + json.dumps(kurz, ensure_ascii=False))

    @tool(
        "raum_neu_rechnen",
        "Rechnet die zuletzt aufgenommene Raumaufnahme noch einmal ganz neu: neue "
        "Zeichnung, neue Frage nach dem Referenzmaß, neuer 3D-Auftrag. Für 'rechne "
        "meinen Raum nochmal' oder wenn die Zeichnung offensichtlich falsch war.",
        {"type": "object", "properties": {}},
    )
    async def raum_neu_rechnen(args):
        d = await _aktion("neu")
        return _ok(d["text"]) if d.get("gut") else _fehler(d.get("text") or "Ging nicht.")

    @tool(
        "raum_3d",
        "Lässt den zuletzt aufgenommenen Raum in 3D bauen (Werkmeister, dauert einige "
        "Minuten). 3D entsteht NICHT von selbst, nur wenn Sascha es will: 'mach den "
        "Raum in 3D', '3D generieren'.",
        {"type": "object", "properties": {}},
    )
    async def raum_3d(args):
        d = await _aktion("3d")
        if protokoll is not None and d.get("gut"):
            protokoll.merken("raum_3d")
        return _ok(d.get("text", "")) if d.get("gut") else _fehler(d.get("text") or "Ging nicht.")

    return [raum_referenzmass, raum_zeigen, raum_neu_rechnen, raum_3d]

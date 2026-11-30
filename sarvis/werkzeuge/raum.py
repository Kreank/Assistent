"""Raumscan-Werkzeuge fuer Sarvis (seit 29.11.2026).

Der Ablauf selbst laeuft ohne Sarvis' Zutun (sarvis/raum/ablauf.py): Paket
kommt an -> Grundriss -> Blatt + Frage nach dem Referenzmass; 3D nur auf Wunsch (raum_3d).
Sarvis braucht nur zwei Handgriffe:

  raum_referenzmass  Sascha nennt das echte Mass ("die Wand ist 4,15")
                     oder bestaetigt es ("stimmt")
  raum_zeigen        die letzte Zeichnung wieder hinlegen
"""
import json

from claude_agent_sdk import tool

from ..raum import ablauf


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


def werkzeuge(protokoll=None, leuchten=None, sagen=None, melden=None) -> list:
    ablauf.einrichten(sagen=sagen, melden=melden)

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
        text = await ablauf.referenzmass(mass, str(args.get("wand") or ""))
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
        kennung = ablauf.zuletzt()
        if not kennung:
            return _fehler("Es gibt noch keinen aufgenommenen Raum.")
        try:
            raum = json.loads((ablauf.ordner(kennung) / "raum" / "raum.json").read_text())
        except (OSError, ValueError):
            return _fehler("Zu diesem Raum gibt es noch keine Zeichnung.")
        offen = await ablauf._blatt_zeigen(kennung, raum, "")
        kurz = {k: raum[k] for k in ("raumhoehe", "waende", "oeffnungen")}
        kurz["moebel"] = [{k: m[k] for k in ("art", "breite", "tiefe", "hoehe", "gemessen")}
                          for m in raum["moebel"]]
        kurz["bauteile"] = [{k: b.get(k) for k in ("art", "breite", "tiefe", "hoehe")}
                            for b in raum.get("bauteile") or []]
        return _ok(("Die Zeichnung liegt vor Sascha. " if offen else "Gerade sieht niemand zu. ")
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
        kennung = ablauf.zuletzt()
        if not kennung:
            return _fehler("Es gibt noch keinen aufgenommenen Raum.")
        ablauf.starten(kennung)
        return _ok("Läuft. Die neue Zeichnung kommt in wenigen Sekunden von selbst.")

    @tool(
        "raum_3d",
        "Lässt den zuletzt aufgenommenen Raum in 3D bauen (Werkmeister, dauert einige "
        "Minuten). 3D entsteht NICHT von selbst, nur wenn Sascha es will: 'mach den "
        "Raum in 3D', '3D generieren'.",
        {"type": "object", "properties": {}},
    )
    async def raum_3d(args):
        gut, text = await ablauf.dreid_starten()
        if protokoll is not None and gut:
            protokoll.merken("raum_3d")
        return _ok(text) if gut else _fehler(text)

    return [raum_referenzmass, raum_zeigen, raum_neu_rechnen, raum_3d]

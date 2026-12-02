"""Raumscan-Werkzeuge fuer Sarvis (seit 29.11.2026).

Seit 30.11.2026 rechnet der eigene Dienst "objekte" (/srv/storage/projects/objekte,
127.0.0.1:9800). Sarvis ist nur noch Stimme und Bildschirm: diese Werkzeuge
rufen den Dienst, der Dienst meldet sich ueber netz/objekte.py zurueck.

  raum_referenzmass  Sascha nennt das echte Mass ("die Wand ist 4,15")
  raum_zeigen        die letzte Zeichnung wieder hinlegen
  raum_neu_rechnen   noch einmal rechnen
  raum_3d            3D nur auf Wunsch
  objekt_loeschen, raum_loeschen, raum_objekt_umbenennen, raum_papierkorb
                     Verwalten mit Namen, Geloeschtes 30 Tage im Papierkorb (1.12.2026)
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
        "Legt die Zeichnung (Grundriss) eines aufgenommenen Raums hin (PDF) und gibt die "
        "Maße als Daten zurück: Wände, Türen, Fenster, Möbel. Ohne Angaben: der zuletzt "
        "aufgenommene Raum; mit Namen jeder Raum ('zeig mir das Bad der Wohnung Borussiastraße'). "
        "Gibt es den Namen mehrmals, nennt das Werkzeug die Kandidaten mit Aufnahmezeit -- dann "
        "nachfragen. Für die ganze Wohnung/das Geschoss: objekt_plan.",
        {"type": "object", "properties": {
            "raum": {"type": "string", "description": "Raumname, z. B. 'Bad'. Leer = zuletzt aufgenommen."},
            "objekt": {"type": "string", "description": "Objektname, falls mehrdeutig."},
            "uhrzeit": {"type": "string", "description": "Aufnahmezeit HH:MM, falls mehrdeutig."},
        }},
    )
    async def raum_zeigen(args):
        d = await _aktion("zeigen", {"name": args.get("raum") or "", "objekt": args.get("objekt") or "",
                                     "uhrzeit": args.get("uhrzeit") or ""})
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

    @tool(
        "objekt_plan",
        "Zeigt den zusammengesetzten Plan eines Hauses/einer Wohnung (Geschossplan aus "
        "mehreren aufgenommenen Räumen, mit Wanddicken, Raumliste, Flächen und Hinweisen, "
        "wo Räume nicht zusammenpassen). Für 'zeig mir das Erdgeschoss', 'wie groß ist die "
        "Wohnung', 'welche Häuser habe ich aufgenommen'. Ohne Angaben: das zuletzt "
        "bearbeitete Objekt, das Geschoss mit den meisten Räumen.",
        {"type": "object", "properties": {
            "objekt": {"type": "string", "description": "Name oder Teil des Namens; leer = zuletzt."},
            "geschoss": {"type": "string", "description": "z. B. 'Erdgeschoss', 'Keller', 'OG'; leer = meiste Räume."},
        }},
    )
    async def objekt_plan(args):
        try:
            liste = (await objekte.rufen("GET", "/objekte")).get("objekte") or []
        except Exception as e:
            return _fehler(f"Die Raumaufnahme ist gerade nicht erreichbar ({type(e).__name__}).")
        if not liste:
            return _fehler("Es ist noch kein Haus und keine Wohnung angelegt.")
        such = str(args.get("objekt") or "").lower().strip()
        treffer = [o for o in liste if such and such in o["name"].lower()] or liste[-1:]
        o = treffer[0]
        gid = ""
        gs = str(args.get("geschoss") or "").lower().strip()
        if gs:
            for g in o["geschosse"]:
                if gs in g["name"].lower() or gs.replace("og", "obergeschoss") in g["name"].lower():
                    gid = g["id"]
                    break
        try:
            d = await objekte.rufen("POST", f"/objekte/{o['id']}/plan", {"geschoss": gid}, zeit=180)
        except Exception as e:
            return _fehler(f"Plan ging nicht ({type(e).__name__}).")
        if not d.get("gut"):
            return _fehler(d.get("text") or "Plan ging nicht.")
        kurz = {"objekt": o["name"], "art": o.get("art_name"), "geschoss": d["geschoss"],
                "raeume": d["raeume"], "flaeche_m2": d["flaeche_m2"], "probleme": d["probleme"],
                "alle_objekte": [x["name"] for x in liste]}
        return _ok("Der Plan liegt vor Sascha (Blatt + PDF). " + json.dumps(kurz, ensure_ascii=False))

    @tool(
        "objekt_3d",
        "Lässt ein ganzes aufgenommenes Haus / eine Wohnung in 3D bauen: alle Räume aller "
        "Geschosse übereinander (Werkmeister, dauert einige Minuten). Nur wenn Sascha es will: "
        "'bau das Haus in 3D', 'zeig mir die Wohnung in 3D'. Ohne Namen: das zuletzt angelegte Objekt.",
        {"type": "object", "properties": {
            "objekt": {"type": "string", "description": "Name oder Teil des Namens; leer = zuletzt."},
        }},
    )
    async def objekt_3d(args):
        try:
            liste = (await objekte.rufen("GET", "/objekte")).get("objekte") or []
        except Exception as e:
            return _fehler(f"Die Raumaufnahme ist gerade nicht erreichbar ({type(e).__name__}).")
        if not liste:
            return _fehler("Es ist noch kein Haus und keine Wohnung angelegt.")
        such = str(args.get("objekt") or "").lower().strip()
        o = ([x for x in liste if such and such in x["name"].lower()] or liste[-1:])[0]
        try:
            d = await objekte.rufen("POST", f"/objekte/{o['id']}/3d", {}, zeit=200)
        except Exception as e:
            return _fehler(f"Ging nicht ({type(e).__name__}).")
        if protokoll is not None and d.get("gut"):
            protokoll.merken(f"objekt_3d: {o['name']}")
        return _ok(d.get("text", "")) if d.get("gut") else _fehler(d.get("text") or "Ging nicht.")

    @tool(
        "objekt_straenge",
        "Zeigt das Strangschema eines aufgenommenen Hauses (Seitenansicht aller Heizungs-, "
        "Trinkwasser-, Abwasser- und Gasstränge über die Geschosse, mit Heizkörpern, "
        "Entnahmestellen und Absperrungen) und beantwortet Fragen wie 'welche Wohnung hängt "
        "an Strang W2', 'wer hat kein Wasser, wenn ich H1 absperre', 'wo wird W1 abgesperrt', "
        "'an welchen Strängen hängt die Wohnung OG links'. Ohne Namen: das zuletzt angelegte Objekt.",
        {"type": "object", "properties": {
            "objekt": {"type": "string", "description": "Name oder Teil des Namens; leer = zuletzt."},
        }},
    )
    async def objekt_straenge(args):
        try:
            liste = (await objekte.rufen("GET", "/objekte")).get("objekte") or []
        except Exception as e:
            return _fehler(f"Die Raumaufnahme ist gerade nicht erreichbar ({type(e).__name__}).")
        if not liste:
            return _fehler("Es ist noch kein Haus angelegt.")
        such = str(args.get("objekt") or "").lower().strip()
        o = ([x for x in liste if such and such in x["name"].lower()] or liste[-1:])[0]
        try:
            d = await objekte.rufen("POST", f"/objekte/{o['id']}/straenge", {}, zeit=200)
        except Exception as e:
            return _fehler(f"Ging nicht ({type(e).__name__}).")
        if not d.get("straenge"):
            return _ok(f"In {o['name']} sind noch keine Stränge eingezeichnet. Das geht auf der "
                       "Einzeichnen-Seite eines Raums unter 'Haustechnik'.")
        kurz = {sid: {"art": v["strang"]["art"],
                      "wohnungen": sorted({t["wohnung"] or "ganzes Haus" for t in v["teile"]}),
                      "anschluesse": [f"{t['geschoss_name']}, {t['raum']}: {t['name']}" for t in v["teile"]],
                      "absperrung": [f"{a['geschoss_name']}, {a['raum']}" for a in v["absperrung"]]}
                for sid, v in (d.get("zuordnung") or {}).items()}
        return _ok("Das Strangschema liegt vor Sascha (Blatt + PDF). Zuordnung: "
                   + json.dumps({"objekt": o["name"], "straenge": kurz, "ohne_strang": d.get("ohne_strang")},
                                ensure_ascii=False))

    # --- Verwalten (1.12.2026): loeschen/umbenennen/wiederherstellen mit Namen ---
    async def _verwalten(daten: dict) -> dict:
        d = await _aktion("verwalten", daten)
        return _ok(d.get("text", "")) if d.get("gut") else _fehler(d.get("text") or "Ging nicht.")

    @tool(
        "objekt_loeschen",
        "Löscht ein aufgenommenes Haus / eine Wohnung (Objekt). Die Räume darin bleiben erhalten "
        "und werden lose. Das Objekt liegt danach 30 Tage im Papierkorb und lässt sich "
        "wiederherstellen. Nur auf ausdrücklichen Wunsch: 'lösch das Objekt Familie Richter'.",
        {"type": "object", "properties": {
            "objekt": {"type": "string", "description": "Name des Objekts, wie Sascha ihn sagt."},
        }, "required": ["objekt"]},
    )
    async def objekt_loeschen(args):
        return await _verwalten({"was": "objekt_loeschen", "name": args.get("objekt")})

    @tool(
        "raum_loeschen",
        "Löscht einen aufgenommenen Raum (Zeichnung, Möbel, Haustechnik). Er liegt danach 30 Tage "
        "im Papierkorb und lässt sich wiederherstellen. Gibt es den Namen mehrmals, nennt das "
        "Werkzeug die Kandidaten mit Aufnahmezeit -- dann bei Sascha nachfragen, welcher.",
        {"type": "object", "properties": {
            "raum": {"type": "string", "description": "Raumname, z. B. 'Flur'. Leer = zuletzt aufgenommen."},
            "uhrzeit": {"type": "string", "description": "Aufnahmezeit HH:MM, falls mehrdeutig."},
            "objekt": {"type": "string", "description": "Objektname, falls mehrdeutig."},
        }},
    )
    async def raum_loeschen(args):
        return await _verwalten({"was": "raum_loeschen", "name": args.get("raum"),
                                 "uhrzeit": args.get("uhrzeit"), "objekt": args.get("objekt")})

    @tool(
        "raum_objekt_umbenennen",
        "Benennt einen Raum oder ein Objekt (Haus/Wohnung) um, oder nimmt einen Raum aus seinem "
        "Objekt heraus (Raum bleibt erhalten). 'nenn den Flur Diele', 'benenn Familie Richter in "
        "Musterweg 3 um', 'nimm das Bad aus dem Objekt'.",
        {"type": "object", "properties": {
            "was": {"type": "string", "enum": ["raum_umbenennen", "objekt_umbenennen", "raum_loesen"]},
            "name": {"type": "string", "description": "Jetziger Name."},
            "neu": {"type": "string", "description": "Neuer Name (nicht bei raum_loesen)."},
            "uhrzeit": {"type": "string", "description": "Aufnahmezeit HH:MM, falls der Raumname mehrdeutig ist."},
            "objekt": {"type": "string", "description": "Objektname, falls der Raumname mehrdeutig ist."},
        }, "required": ["was", "name"]},
    )
    async def raum_objekt_umbenennen(args):
        return await _verwalten({k: args.get(k) for k in ("was", "name", "neu", "uhrzeit", "objekt")})

    @tool(
        "raum_papierkorb",
        "Zeigt, was an Räumen und Objekten im Papierkorb liegt, oder holt etwas daraus zurück "
        "('hol Familie Richter zurück', 'was hab ich gelöscht').",
        {"type": "object", "properties": {
            "zurueckholen": {"type": "string", "description": "Name dessen, was zurück soll; leer = nur anzeigen."},
        }},
    )
    async def raum_papierkorb(args):
        name = str(args.get("zurueckholen") or "").strip()
        return await _verwalten({"was": "wiederherstellen", "name": name} if name else {"was": "papierkorb"})

    return [raum_referenzmass, raum_zeigen, raum_neu_rechnen, raum_3d, objekt_plan, objekt_3d, objekt_straenge,
            objekt_loeschen, raum_loeschen, raum_objekt_umbenennen, raum_papierkorb]

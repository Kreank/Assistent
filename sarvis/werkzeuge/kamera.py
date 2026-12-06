# -*- coding: utf-8 -*-
"""Kamera-Werkzeuge (seit 06.12.2026, Fahrplan Etappe 4).

    kamera_ansehen          das Foto von eben ansehen -- oder am Handy ausloesen
                            ("schau mal"). Mit nur_text: lokal gelesen (glm-ocr),
                            ohne dass das Bild zum Kopf geht.
    uebersetzung_einblenden Uebersetzung ueber das Foto legen (Textbloecke der App)
    typenschild_blatt       Geraet, Baujahr, Anleitung, Ersatzteile als Blatt
    foto_ablegen            Foto ins Archiv oder als Geraet an ein Objekt -- FRAGT
    geraete_am_objekt       was an einem Objekt an Geraeten abgelegt ist

Die Logik steht in sarvis/kamera.py, der Vertrag in
einsatz/AENDERUNG-APP-KAMERA-2026-12-06.md.
"""
import asyncio
import time

from claude_agent_sdk import tool

from .. import kamera


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


ABGELEHNT = {
    "aus": "In der App ist „Kamera auf Zuruf“ ausgeschaltet.",
    "keine_berechtigung": "Die App darf die Kamera nicht benutzen – die Freigabe fehlt.",
    "abgebrochen": "Sascha hat die Aufnahme abgebrochen.",
    "beschaeftigt": "Die Kamera ist am Handy gerade belegt.",
    "nicht_sichtbar": "Die App ist am Handy gerade nicht offen – die Kamera geht nur bei offener App.",
}

# Wie lange Sarvis auf ein Foto wartet, das er am Handy ausgeloest hat. Die
# App zeigt erst die Vorschau mit Countdown, damit Sascha zielen kann.
AUSLOESEN_S = 45.0


def werkzeuge(protokoll=None, leuchten=None) -> list:
    from .. import anzeige as anzeige_modul
    from ..netz import handy
    sicht = anzeige_modul.aktuelle()

    def leuchte():
        if leuchten:
            leuchten("Dateien")

    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    async def _foto(neu: bool, grund: str) -> tuple[dict | None, str]:
        if not neu:
            e = kamera.neuestes()
            if e:
                return e, ""
        inhalt, geraet = await handy.fragen("kamera_ausloesen", "kann_kamera",
                                            AUSLOESEN_S, grund=grund[:120])
        if inhalt is None:
            if not geraet:
                return None, ("Gerade ist kein Handy mit Kamera verbunden. Sag Sascha, "
                              "er soll die Kamera in der App öffnen und auslösen.")
            return None, "Vom Handy kam kein Foto (keine Antwort in 45 Sekunden)."
        if inhalt.get("abgelehnt"):
            return None, ABGELEHNT.get(str(inhalt["abgelehnt"]),
                                       "Das Handy hat kein Foto geschickt.")
        e = kamera.holen(str(inhalt.get("bild") or ""))
        if e is None:
            return None, "Das Foto kam nicht an."
        return e, ""

    @tool(
        "kamera_ansehen",
        "Sieh dir das Foto aus Saschas Handykamera an. Steht im Vorspann "
        "'[Kamera: … Foto geschickt]', nimm das Foto von eben. Sagt Sascha "
        "'schau mal', 'was ist das', 'lies mir das vor', ohne dass ein Foto da "
        "ist, löst dieses Werkzeug die Kamera am Handy aus (neu=true für ein "
        "frisches Foto). Für reines Vorlesen von Text nimm nur_text=true: dann "
        "liest die lokale Texterkennung, und das Bild selbst kommt nicht zu dir. "
        "Typenschild → danach WebSearch nach Anleitung/Ersatzteil und "
        "typenschild_blatt. Brief/Rechnung → Inhalt nennen und fragen, ob es "
        "ins Archiv soll (foto_ablegen).",
        {"type": "object", "properties": {
            "neu": {"type": "boolean", "description": "true = auf jeden Fall ein neues Foto am Handy auslösen."},
            "nur_text": {"type": "boolean", "description": "true = nur den Text lesen (lokal), Bild nicht ansehen."},
            "grund": {"type": "string", "description": "Was die App beim Auslösen anzeigt, z. B. 'Halt die Kamera auf das Typenschild'."},
        }},
    )
    async def kamera_ansehen(args):
        leuchte()
        e, fehler = await _foto(bool(args.get("neu")), str(args.get("grund") or ""))
        if e is None:
            return _fehler(fehler)
        kamera.angesehen(e["kennung"])
        alter = int(time.time() - e["zeit"])
        kopf = f"Foto vom Handy, vor {alter} s aufgenommen"
        if e["frage"]:
            kopf += f". Saschas Frage dazu: „{e['frage']}“"
        if args.get("nur_text"):
            text, f = await asyncio.to_thread(kamera.ocr, e)
            if f and not e["text"]:
                return _fehler(f + ". Versuch es ohne nur_text, dann sehe ich das Bild selbst an.")
            teile = [kopf + "."]
            if text:
                teile.append("Text (lokale Texterkennung):\n" + text)
            if e["text"] and (not text or len(e["text"]) > len(text) * 1.5):
                teile.append("Text (Texterkennung am Handy):\n" + e["text"])
            if not text and not e["text"]:
                teile.append("Es ist kein Text zu erkennen.")
            return _ok("\n\n".join(teile))
        teile = [kopf + "."]
        if e["bloecke"]:
            teile.append("Textblöcke, die das Handy erkannt hat (für "
                         "uebersetzung_einblenden die Nummern verwenden):\n"
                         + "\n".join(f"{b['nr']}: {b['text']}" for b in e["bloecke"]))
        elif e["text"]:
            teile.append("Text, den das Handy erkannt hat:\n" + e["text"])
        return {"content": [
            {"type": "image", "data": kamera.b64(e), "mimeType": "image/jpeg"},
            {"type": "text", "text": "\n\n".join(teile)}]}

    @tool(
        "uebersetzung_einblenden",
        "Legt eine Übersetzung über das Foto in der App – je Textblock, den das "
        "Handy erkannt hat (Nummern aus kamera_ansehen). Für 'übersetz das'. "
        "Sag die Übersetzung trotzdem kurz. Ohne Textblöcke vom Handy kommt die "
        "Übersetzung als Blatt.",
        {"type": "object", "properties": {
            "sprache": {"type": "string", "description": "Zielsprache, z. B. 'Deutsch'."},
            "bloecke": {"type": "array", "items": {"type": "object", "properties": {
                "nr": {"type": "integer"}, "text": {"type": "string"}}},
                "description": "Übersetzung je Blocknummer."},
            "ganzer_text": {"type": "string", "description": "Die ganze Übersetzung am Stück (für das Blatt)."},
        }, "required": ["sprache"]},
    )
    async def uebersetzung_einblenden(args):
        e = kamera.neuestes(kamera.BILD_GILT_S)
        if e is None:
            return _fehler("Das Foto ist nicht mehr da – lass Sascha neu auslösen.")
        sprache = str(args.get("sprache") or "Deutsch")
        nach_nr = {}
        for b in args.get("bloecke") or []:
            try:
                nach_nr[int(b.get("nr"))] = str(b.get("text") or "")
            except (TypeError, ValueError, AttributeError):
                continue
        ueber = [{"box": b["box"], "text": nach_nr[b["nr"]], "original": b["text"]}
                 for b in e["bloecke"] if b["nr"] in nach_nr and nach_nr[b["nr"]].strip()]
        if ueber:
            handy.senden_an(e["geraet"] or None, {"art": "kamera_ueberlagerung",
                                                 "bild": e["kennung"], "sprache": sprache,
                                                 "bloecke": ueber})
            return _ok(f"Die Übersetzung liegt auf dem Foto ({len(ueber)} Textblöcke). "
                       "Sag den Kern kurz.")
        ganz = str(args.get("ganzer_text") or "").strip() or "\n\n".join(nach_nr.values())
        if not ganz:
            return _fehler("Ich brauche die Übersetzung – je Block oder als ganzer Text.")
        sicht.blatt("kamera-uebersetzung", sorte="markdown", titel=f"Übersetzung ({sprache})",
                    inhalt=ganz, sekunden=600)
        return _ok("Die Übersetzung liegt als Blatt da (das Handy hat keine Textblöcke "
                   "geschickt, darum nicht über dem Foto). Sag den Kern kurz.")

    @tool(
        "typenschild_blatt",
        "Nach einem Typenschild-Foto: legt ein Blatt mit Gerät, Baujahr und "
        "Links zu Anleitung und Ersatzteilen hin und merkt sich das Gerät für "
        "foto_ablegen. VORHER mit WebSearch nach '<Hersteller> <Typ> "
        "Bedienungsanleitung' bzw. 'Ersatzteile' suchen und die besten Treffer "
        "als funde mitgeben. Baujahr: steht es nicht drauf, aus der "
        "Seriennummer ableiten, wenn die Suche sicher zeigt wie – sonst leer lassen.",
        {"type": "object", "properties": {
            "hersteller": {"type": "string"},
            "typ": {"type": "string"},
            "baujahr": {"type": "string"},
            "seriennummer": {"type": "string"},
            "weitere": {"type": "string", "description": "Weitere Angaben vom Schild, kurz (Leistung, Gasart …)."},
            "funde": {"type": "array", "items": {"type": "object", "properties": {
                "titel": {"type": "string"}, "adresse": {"type": "string"},
                "art": {"type": "string", "enum": ["anleitung", "ersatzteil", "info"]}}},
                "description": "Links aus der Websuche."},
        }, "required": ["hersteller", "typ"]},
    )
    async def typenschild_blatt(args):
        from urllib.parse import quote_plus
        hersteller = str(args.get("hersteller") or "").strip()
        typ = str(args.get("typ") or "").strip()
        if not hersteller or not typ:
            return _fehler("Ich brauche Hersteller und Typ.")
        geraet = f"{hersteller} {typ}"
        funde = [f for f in (args.get("funde") or []) if isinstance(f, dict)
                 and str(f.get("adresse") or "").startswith(("https://", "http://"))]
        z = [f"**{geraet}**", ""]
        for feld, name in (("baujahr", "Baujahr"), ("seriennummer", "Seriennummer"),
                           ("weitere", "Weitere Angaben")):
            if str(args.get(feld) or "").strip():
                z.append(f"- {name}: {str(args.get(feld)).strip()}")
        for art, ueber in (("anleitung", "Anleitungen"), ("ersatzteil", "Ersatzteile"),
                           ("info", "Weiteres")):
            teil = [f for f in funde if (f.get("art") or "info") == art]
            if teil:
                z += ["", f"## {ueber}"]
                z += [f"- [{str(f.get('titel') or f['adresse'])[:120]}]({f['adresse']})" for f in teil]
        z += ["", "## Selbst weitersuchen",
              f"- [Anleitung als PDF](https://www.google.com/search?q={quote_plus(geraet + ' Bedienungsanleitung filetype:pdf')})",
              f"- [Ersatzteile](https://www.google.com/search?q={quote_plus(geraet + ' Ersatzteile')})"]
        sicht.blatt("typenschild", sorte="markdown", titel=geraet, inhalt="\n".join(z),
                    sekunden=900)
        e = kamera.neuestes(kamera.BILD_GILT_S)
        kamera.typenschild_merken({
            "hersteller": hersteller, "typ": typ,
            "baujahr": str(args.get("baujahr") or "").strip(),
            "seriennummer": str(args.get("seriennummer") or "").strip(),
            "weitere": str(args.get("weitere") or "").strip(),
            "links": [{"titel": f.get("titel", ""), "adresse": f["adresse"],
                       "art": f.get("art", "info")} for f in funde],
            "bild": e["kennung"] if e else ""})
        return _ok(f"Das Blatt zu {geraet} liegt da ({len(funde)} Links). Frag Sascha, "
                   "ob du das Gerät mit Foto an einem Objekt ablegen sollst – nur wenn "
                   "er ja sagt, foto_ablegen.")

    @tool(
        "foto_ablegen",
        "Legt das Foto von eben dauerhaft ab: wohin='archiv' für Brief, Rechnung, "
        "Police (mit denselben Angaben wie archiv_ablegen), wohin='objekt' für ein "
        "Typenschild an einem aufgenommenen Haus/einer Wohnung (Objekt aus dem "
        "Raumscan, Gerätedaten aus typenschild_blatt). Ohne Ablage wird kein Foto "
        "gespeichert – es verfällt nach zehn Minuten.",
        {"type": "object", "properties": {
            "wohin": {"type": "string", "enum": ["archiv", "objekt"]},
            "titel": {"type": "string", "description": "Archiv: kurzer Titel, z. B. 'Brief Finanzamt Grundsteuer 2027'."},
            "absender": {"type": "string"}, "art": {"type": "string"},
            "datum": {"type": "string", "description": "TT.MM.JJJJ"},
            "laeuft_bis": {"type": "string"}, "kuendigen_bis": {"type": "string"},
            "betrag": {"type": "string"},
            "schlagworte": {"type": "array", "items": {"type": "string"}},
            "objekt": {"type": "string", "description": "Objekt: Name des Hauses/der Wohnung."},
            "raum": {"type": "string", "description": "Objekt: Raum, z. B. 'Bad', 'Keller'."},
        }, "required": ["wohin"]},
    )
    async def foto_ablegen(args):
        wohin = str(args.get("wohin") or "")
        e = kamera.neuestes(kamera.BILD_GILT_S)
        if wohin == "archiv":
            if e is None:
                return _fehler("Das Foto ist nicht mehr da – es verfällt nach zehn Minuten.")
            titel = str(args.get("titel") or "").strip()
            if not titel:
                return _fehler("Für das Archiv brauche ich einen Titel.")
            from . import archiv, eingang
            from .. import config
            if not config.archiv_schluessel():
                return _fehler("Das Archiv ist nicht eingerichtet.")
            name = f"Kamera {titel[:60]}.jpg"
            pfad = await asyncio.to_thread(eingang.ablegen, name, e["jpeg"],
                                           e["geraet"] or "Kamera")
            ablegen = {t.name: t for t in archiv.werkzeuge(protokoll, leuchten)}["archiv_ablegen"]
            felder = {k: args[k] for k in ("titel", "absender", "art", "datum", "laeuft_bis",
                                           "kuendigen_bis", "betrag", "schlagworte") if args.get(k)}
            ergebnis = await ablegen.handler({"datei": pfad.name, **felder})
            vermerken(f"foto_ablegen: Archiv {titel}")
            return ergebnis
        if wohin == "objekt":
            schild = kamera.letztes_typenschild()
            if schild is None:
                return _fehler("Ich habe kein Typenschild von eben – erst typenschild_blatt.")
            objekt = str(args.get("objekt") or "").strip()
            from ..netz import objekte
            try:
                liste = (await objekte.rufen("GET", "/objekte", zeit=20)).get("objekte") or []
            except Exception:
                return _fehler("Die Raumaufnahme ist gerade nicht erreichbar.")
            namen = [str(o.get("name") or "") for o in liste]
            treffer = [n for n in namen if n.lower() == objekt.lower()] or \
                      [n for n in namen if objekt and objekt.lower() in n.lower()]
            if len(treffer) != 1:
                vorhanden = ", ".join(namen) or "keine"
                return _fehler((f"Ein Objekt „{objekt}“ finde ich nicht" if not treffer else
                                f"„{objekt}“ passt auf mehrere") + f". Vorhanden: {vorhanden}.")
            foto = kamera.holen(schild.get("bild") or "") or e
            g = await asyncio.to_thread(kamera.geraet_ablegen, treffer[0],
                                        str(args.get("raum") or "").strip(), schild, foto)
            vermerken(f"foto_ablegen: {g['hersteller']} {g['typ']} an {treffer[0]}")
            wo = f"{treffer[0]}" + (f", {g['raum']}" if g["raum"] else "")
            return _ok(f"{g['hersteller']} {g['typ']} liegt jetzt bei {wo}"
                       + (" mit Foto." if g["foto"] else " (ohne Foto, das war schon verfallen)."))
        return _fehler("wohin muss 'archiv' oder 'objekt' sein.")

    @tool(
        "geraete_am_objekt",
        "Welche Geräte (Typenschilder) an einem Objekt abgelegt sind – Hersteller, "
        "Typ, Baujahr, Raum, Links. Ohne Objekt: alle.",
        {"type": "object", "properties": {"objekt": {"type": "string"}}},
    )
    async def geraete_am_objekt(args):
        objekt = str(args.get("objekt") or "").strip()
        liste = kamera.geraete(objekt)
        if not liste:
            return _ok("Dazu ist noch kein Gerät abgelegt." if objekt
                       else "Es ist noch kein Gerät an einem Objekt abgelegt.")
        z = []
        for g in liste:
            zeile = f"- **{g['hersteller']} {g['typ']}** – {g['objekt']}"
            if g.get("raum"):
                zeile += f", {g['raum']}"
            if g.get("baujahr"):
                zeile += f", Baujahr {g['baujahr']}"
            z.append(zeile)
            z += [f"  - [{l.get('titel') or l['adresse']}]({l['adresse']})" for l in g.get("links", [])[:4]]
        sicht.blatt("geraete", sorte="markdown", titel="Geräte" + (f" – {objekt}" if objekt else ""),
                    inhalt="\n".join(z), sekunden=600)
        kurz = "; ".join(f"{g['hersteller']} {g['typ']} ({g['objekt']})" for g in liste[:5])
        return _ok(f"{len(liste)} Gerät(e): {kurz}. Die Liste liegt als Blatt da.")

    return [kamera_ansehen, uebersetzung_einblenden, typenschild_blatt, foto_ablegen,
            geraete_am_objekt]

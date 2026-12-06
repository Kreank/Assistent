# -*- coding: utf-8 -*-
"""Standort-Werkzeuge (seit 06.12.2026, Fahrplan Etappe 3).

    wo_bin_ich               grober Ort des Handys, als Ortsname
    in_der_naehe             "wo ist hier eine Apotheke", naechste zuerst
    fahrzeit                 wie lange mit dem Auto, mit Autobahn-Meldungen
    wann_los                 fuer die naechsten Termine mit Adresse
    ort_merken               eigener Ort ("hier ist zu Hause", Adresse)
    orte_zeigen              eigene Orte und Ortserinnerungen
    ort_vergessen            eigenen Ort loeschen (fragt)
    ortserinnerung_anlegen   "erinnere mich an Milch, wenn ich beim Edeka bin"
    ortserinnerung_loeschen

Die Logik steht in sarvis/standort.py, der Vertrag mit der App in
einsatz/AENDERUNG-APP-STANDORT-2026-12-06.md.
"""
import asyncio
import time

from claude_agent_sdk import tool

from .. import standort as so


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


KEIN_ORT = ("Deinen Standort bekomme ich gerade nicht – entweder ist die App nicht "
            "offen, der Standort in der App ausgeschaltet oder das Handy hat keinen Empfang.")


async def _hier(zweck: str) -> tuple[tuple[float, float] | None, str]:
    """(Punkt, Herkunft) -- Handy, sonst Zuhause, sonst nichts."""
    ort = await so.ort_holen(so.ORT_FRISCH_S, zweck=zweck)
    if ort:
        return (ort["lat"], ort["lon"]), "hier"
    heim = so.ort_finden("zuhause")
    if heim:
        return (heim["lat"], heim["lon"]), "zuhause"
    return None, ""


async def _punkt_aus(text: str, nahe) -> tuple[tuple[float, float] | None, str]:
    """Eigener Ort oder Adresse -> Punkt."""
    eigen = so.ort_finden(text)
    if eigen:
        return (eigen["lat"], eigen["lon"]), eigen["name"]
    t = await asyncio.to_thread(so.adresse_suchen, text, nahe)
    if t:
        return (t[0], t[1]), text
    return None, text


def werkzeuge(protokoll=None, leuchten=None) -> list:
    from .. import anzeige as anzeige_modul
    sicht = anzeige_modul.aktuelle()

    def leuchte():
        if leuchten:
            leuchten("Unterwegs")

    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    @tool(
        "wo_bin_ich",
        "Wo Sascha gerade ist – grob, als Stadtteil, vom Handy. Für 'wo bin ich', "
        "'in welchem Ort bin ich'. Wetter, Fahrzeit und 'in der Nähe' holen den "
        "Standort selbst – dafür brauchst du dieses Werkzeug nicht vorher.",
        {"type": "object", "properties": {}},
    )
    async def wo_bin_ich(args):
        leuchte()
        ort = await so.ort_holen(so.ORT_FRISCH_S, zweck="frage")
        if not ort:
            return _fehler(KEIN_ORT)
        name = await asyncio.to_thread(so.ortsname, ort["lat"], ort["lon"])
        alter = int((time.time() - ort["zeit"]) / 60)
        wann = "gerade eben" if alter < 2 else f"vor {alter} Minuten"
        eigen = [o for o in so.orte().values()
                 if so.abstand_m(ort["lat"], ort["lon"], o["lat"], o["lon"]) <= o["radius_m"]]
        if eigen:
            return _ok(f"Du bist {('zu Hause' if eigen[0]['name'] == 'Zuhause' else 'bei ' + eigen[0]['name'])} "
                       f"(Stand {wann}).")
        return _ok(f"Du bist in {name or 'einer Gegend, deren Namen ich nicht finde'} "
                   f"(Stand {wann}, auf etwa 100 Meter genau).")

    @tool(
        "in_der_naehe",
        "Sucht Orte in der Nähe: Läden, Apotheke, Tankstelle, Baumarkt, Bäcker, "
        "eine Kette wie Edeka oder dm. Ohne 'bei' gilt Saschas aktueller "
        "Standort (vom Handy), sonst Zuhause. Gibt die nächsten mit Entfernung "
        "und legt ein Blatt mit Kartenlinks hin. Quelle: OpenStreetMap.",
        {"type": "object", "properties": {
            "suchwort": {"type": "string", "description": "z. B. 'Apotheke', 'Edeka', 'Baumarkt'."},
            "bei": {"type": "string", "description": "Optional: eigener Ort oder Adresse/Ortsname, um den gesucht wird."},
            "umkreis_km": {"type": "number", "description": "Vorgabe 3, höchstens 15."},
        }, "required": ["suchwort"]},
    )
    async def in_der_naehe(args):
        leuchte()
        wort = str(args.get("suchwort") or "").strip()
        if not wort:
            return _fehler("Wonach soll ich suchen?")
        bei = str(args.get("bei") or "").strip()
        if bei:
            punkt, herkunft = await _punkt_aus(bei, None)
            if punkt is None:
                return _fehler(f"Einen Ort „{bei}“ finde ich nicht.")
            wo = f"bei {herkunft}"
        else:
            punkt, herkunft = await _hier("naehe")
            if punkt is None:
                return _fehler(KEIN_ORT + " Und Zuhause ist noch nicht gemerkt.")
            wo = "in deiner Nähe" if herkunft == "hier" else "in der Nähe von zu Hause"
        try:
            umkreis = max(0.5, min(15.0, float(args.get("umkreis_km") or 3)))
        except (TypeError, ValueError):
            umkreis = 3.0
        treffer = await asyncio.to_thread(so.in_der_naehe, wort, punkt[0], punkt[1], umkreis, 8)
        if not treffer:
            return _ok(f"{wort} finde ich {wo} im Umkreis von {so.entfernung_text(umkreis * 1000)} nicht.")
        zeilen = [f"- **{t['name']}** – {so.entfernung_text(t['abstand_m'])}"
                  + (f", {t['adresse']}" if t["adresse"] else "")
                  + f" – [Karte]({so.maps_link(t['lat'], t['lon'], t['name'])})" for t in treffer]
        sicht.blatt("in-der-naehe", sorte="markdown", titel=f"{wort} {wo}",
                    inhalt="\n".join(zeilen) + "\n\n*Daten © OpenStreetMap-Mitwirkende*",
                    sekunden=600)
        kurz = "; ".join(f"{t['name']} ({so.entfernung_text(t['abstand_m'])}"
                         + (f", {t['adresse']}" if t["adresse"] else "") + ")" for t in treffer[:3])
        return _ok(f"{wort} {wo}, Luftlinie: {kurz}. Die Liste mit Kartenlinks liegt als Blatt da.")

    @tool(
        "fahrzeit",
        "Wie lange es mit dem Auto dauert, mit gemeldeten Staus und Sperrungen "
        "auf den Autobahnen der Strecke. Ohne 'von' ab Saschas aktuellem "
        "Standort (sonst ab Zuhause). Für 'wie lange brauche ich nach …', "
        "'wann bin ich bei …'. Stadtverkehr ist nicht eingerechnet.",
        {"type": "object", "properties": {
            "nach": {"type": "string", "description": "Ziel: Adresse, Ort oder eigener Ort ('Arbeit')."},
            "von": {"type": "string", "description": "Optional: Start, sonst aktueller Standort."},
        }, "required": ["nach"]},
    )
    async def fahrzeit(args):
        leuchte()
        nach = str(args.get("nach") or "").strip()
        if not nach:
            return _fehler("Wohin denn?")
        von_text = str(args.get("von") or "").strip()
        if von_text:
            von, _ = await _punkt_aus(von_text, None)
            herkunft = f"ab {von_text}"
        else:
            von, h = await _hier("fahrzeit")
            herkunft = "ab hier" if h == "hier" else "ab zu Hause gerechnet"
        if von is None:
            return _fehler(KEIN_ORT if not von_text else f"Den Start „{von_text}“ finde ich nicht.")
        ziel, _ = await _punkt_aus(nach, von)
        if ziel is None:
            return _fehler(f"Das Ziel „{nach}“ finde ich nicht.")
        route = await asyncio.to_thread(so.fahrzeit, von, ziel)
        if route is None:
            return _fehler("Der Routendienst antwortet gerade nicht.")
        stau = await asyncio.to_thread(so.verkehr_auf_strecke, route)
        verlust = sum(m["minuten"] for m in stau[:3])
        minuten = route["sekunden"] / 60 + verlust
        satz = (f"Nach {nach} {herkunft}: etwa {so.minuten_text(minuten)} mit dem Auto, "
                f"{so.entfernung_text(route['meter'])}")
        sv = so.verkehr_satz(stau)
        satz += (f". Gemeldet: {sv}." if sv else
                 (". Auf den Autobahnen der Strecke ist nichts gemeldet." if route["autobahnen"] else "."))
        return _ok(satz + " Stadtverkehr ist nicht eingerechnet.")

    @tool(
        "wann_los",
        "Wann Sascha zu seinen nächsten Terminen mit Adresse losmuss: Fahrzeit "
        "+ Autobahn-Meldungen + 10 Minuten Puffer. Für 'wann muss ich los?'. "
        "Die automatische Warnung ('In 10 Minuten los …') kommt ohnehin von selbst.",
        {"type": "object", "properties": {
            "stunden": {"type": "number", "description": "Wie weit voraus, Vorgabe 8."},
        }},
    )
    async def wann_los(args):
        leuchte()
        try:
            stunden = max(1.0, min(24.0, float(args.get("stunden") or 8)))
        except (TypeError, ValueError):
            stunden = 8.0
        termine = await so.termine_mit_ort(stunden)
        if not termine:
            return _ok(f"In den nächsten {int(stunden)} Stunden hast du keinen Termin mit Adresse.")
        if not so.letzter(30 * 60):
            await so.ort_holen(10 * 60, zweck="losgehen")
        liste = await asyncio.to_thread(so.losgeh_pruefen, termine, None, None, True)
        if not liste:
            return _ok("Zu deinen nächsten Terminen finde ich die Adresse nicht oder du bist schon da.")
        saetze = []
        for w in liste[:3]:
            saetze.append(f"„{w['termin']['titel']}“ um {w['beginn'].strftime('%H:%M')}: "
                          f"losfahren um {w['losgehen'].strftime('%H:%M')} "
                          f"({so.minuten_text(w['fahrt_min'])} Fahrt"
                          + (f", {so.verkehr_satz(w['stau'])}" if w["stau"] else "") + ")")
        return _ok("; ".join(saetze) + f". Puffer {so.PUFFER_MIN} Minuten eingerechnet.")

    @tool(
        "ort_merken",
        "Merkt einen eigenen Ort: Zuhause, Arbeit, Lieblingsladen, Oma. Mit "
        "'hier' (Vorgabe, wenn keine Adresse genannt ist) gilt Saschas aktueller "
        "Standort vom Handy – für 'merk dir, hier ist zu Hause'. Sonst die "
        "genannte Adresse. Eigene Orte nutzen Ortserinnerungen, Fahrzeit und "
        "Losgeh-Warnung.",
        {"type": "object", "properties": {
            "name": {"type": "string", "description": "z. B. 'Zuhause', 'Arbeit', 'Oma'."},
            "adresse": {"type": "string", "description": "Optional: Adresse statt aktuellem Standort."},
            "radius_m": {"type": "integer", "description": "Optional, 100–2000 m, Vorgabe 150."},
        }, "required": ["name"]},
    )
    async def ort_merken(args):
        leuchte()
        name = str(args.get("name") or "").strip()
        if not name:
            return _fehler("Wie soll der Ort heißen?")
        adresse = str(args.get("adresse") or "").strip()
        if adresse:
            t = await asyncio.to_thread(so.adresse_suchen, adresse, None)
            if t is None:
                return _fehler(f"Die Adresse „{adresse}“ finde ich nicht.")
            lat, lon, klar = t
        else:
            # Fuer einen eigenen Ort darf der Punkt nicht alt sein.
            ort = await so.ort_holen(2 * 60, zweck="ort_merken")
            if not ort:
                return _fehler(KEIN_ORT + " Nenn mir sonst die Adresse.")
            lat, lon, klar = ort["lat"], ort["lon"], ""
        e = so.ort_setzen(name, lat, lon, args.get("radius_m"), klar)
        vermerken(f"ort_merken: {e['name']}")
        wo = f" ({klar.split(',')[0]})" if klar else " (dein jetziger Standort)"
        return _ok(f"Gemerkt: {e['name']}{wo}, Umkreis {e['radius_m']} Meter.")

    @tool(
        "orte_zeigen",
        "Zeigt die eigenen Orte (Zuhause, Arbeit …) und alle Ortserinnerungen "
        "als Blatt. Für 'welche Orte kennst du', 'welche Ortserinnerungen habe ich'.",
        {"type": "object", "properties": {}},
    )
    async def orte_zeigen(args):
        orte = so.orte()
        erinnerungen = so.erinnerungen()
        if not orte and not erinnerungen:
            return _ok("Ich kenne noch keine eigenen Orte und es gibt keine Ortserinnerungen.")
        zeilen = ["## Eigene Orte"]
        zeilen += [f"- **{o['name']}**" + (f" – {o['adresse'].split(',')[0]}" if o.get("adresse") else "")
                   + f" (Umkreis {o['radius_m']} m)" for o in orte.values()] or ["- noch keine"]
        zeilen += ["", "## Ortserinnerungen"]
        for e in erinnerungen:
            wann = "wenn du ankommst" if e["wann"] == "ankommen" else "wenn du gehst"
            n = len(e["zonen"])
            wo = e["ort"] + (f" ({n} Filialen)" if e["art"] == "kette" and n > 1 else "")
            zeilen.append(f"- **{e['text']}** – {wo}, {wann}"
                          + ("" if e["einmalig"] else ", jedes Mal"))
        if not erinnerungen:
            zeilen.append("- keine")
        sicht.blatt("orte", sorte="markdown", titel="Orte und Ortserinnerungen",
                    inhalt="\n".join(zeilen), sekunden=600)
        kurz = ", ".join(o["name"] for o in orte.values()) or "keine"
        return _ok(f"Eigene Orte: {kurz}. Ortserinnerungen: {len(erinnerungen)}. "
                   "Die Liste liegt als Blatt da.")

    @tool(
        "ort_vergessen",
        "Löscht einen eigenen Ort (nicht die Ortserinnerungen – die haben ihr eigenes Werkzeug).",
        {"type": "object", "properties": {
            "name": {"type": "string", "description": "Name des eigenen Orts."},
        }, "required": ["name"]},
    )
    async def ort_vergessen(args):
        name = str(args.get("name") or "").strip()
        weg = so.ort_loeschen(name)
        if weg is None:
            return _fehler(f"Einen eigenen Ort „{name}“ kenne ich nicht.")
        vermerken(f"ort_vergessen: {weg['name']}")
        return _ok(f"{weg['name']} ist vergessen.")

    @tool(
        "ortserinnerung_anlegen",
        "Erinnert Sascha, wenn er an einem Ort ankommt oder ihn verlässt: "
        "'erinnere mich an Milch, wenn ich beim Edeka bin', '… wenn ich zu Hause "
        "bin', 'wenn ich von der Arbeit gehe'. Ort ist ein eigener Ort (Zuhause, "
        "Arbeit …) oder ein Laden/eine Kette – dann gelten alle Filialen in der "
        "Nähe. Das Handy löst selbst aus, auch ohne Netz.",
        {"type": "object", "properties": {
            "text": {"type": "string", "description": "Woran erinnert wird, kurz: 'Milch kaufen'."},
            "ort": {"type": "string", "description": "'Zuhause', 'Arbeit', 'Edeka', 'dm', 'Baumarkt' …"},
            "wann": {"type": "string", "enum": ["ankommen", "verlassen"], "description": "Vorgabe: ankommen."},
            "jedes_mal": {"type": "boolean", "description": "true = bleibt bestehen und kommt jedes Mal. Vorgabe: einmal."},
        }, "required": ["text", "ort"]},
    )
    async def ortserinnerung_anlegen(args):
        leuchte()
        ort = str(args.get("ort") or "")
        nahe = None
        if not so.ort_finden(ort):
            hier = await so.ort_holen(so.ORT_FRISCH_S, zweck="ortserinnerung")
            if hier:
                nahe = (hier["lat"], hier["lon"])
        e, fehler = await asyncio.to_thread(
            so.erinnerung_anlegen, str(args.get("text") or ""), ort,
            str(args.get("wann") or "ankommen"), not bool(args.get("jedes_mal")), nahe)
        if e is None:
            return _fehler(fehler)
        vermerken(f"ortserinnerung_anlegen: {e['text']} @ {e['ort']}")
        wann = "ankommst" if e["wann"] == "ankommen" else "gehst"
        if e["art"] == "kette":
            wo = (f"bei einer der {len(e['zonen'])} Filialen von {e['ort']} in der Nähe"
                  if len(e["zonen"]) > 1 else f"bei {e['zonen'][0]['name']}")
            satz = f"Mach ich: „{e['text']}“, wenn du {wo} {wann}."
        else:
            wo = "zu Hause" if e["ort"] == "Zuhause" else f"bei {e['ort']}"
            if e["wann"] == "verlassen":
                wo = "von zu Hause" if e["ort"] == "Zuhause" else f"von {e['ort']}"
            satz = f"Mach ich: „{e['text']}“, wenn du {wo} {wann}."
        if not _app_kann_ort():
            satz += (" Gerade ist kein Handy verbunden, das Ortserinnerungen überwacht – "
                     "sie kommt dort an, sobald die App wieder verbunden ist und der "
                     "Schalter für Ortserinnerungen an ist.")
        return _ok(satz)

    @tool(
        "ortserinnerung_loeschen",
        "Löscht eine Ortserinnerung – gesucht nach Text oder Ort ('die mit der Milch', 'die beim Edeka').",
        {"type": "object", "properties": {
            "was": {"type": "string", "description": "Teil des Textes oder des Orts."},
        }, "required": ["was"]},
    )
    async def ortserinnerung_loeschen(args):
        was = str(args.get("was") or "")
        treffer = so.erinnerung_finden(was)
        if not treffer:
            return _fehler(f"Eine Ortserinnerung zu „{was}“ finde ich nicht.")
        if len(treffer) > 1:
            namen = "; ".join(f"„{e['text']}“ ({e['ort']})" for e in treffer[:4])
            return _fehler(f"Da passen mehrere: {namen}. Welche meinst du?")
        weg = so.erinnerung_loeschen(treffer[0]["id"])
        vermerken(f"ortserinnerung_loeschen: {weg['text']}")
        return _ok(f"Die Ortserinnerung „{weg['text']}“ ({weg['ort']}) ist gelöscht.")

    def _app_kann_ort() -> bool:
        try:
            return bool(sicht.kann("kann_geofence"))
        except Exception:
            return False

    return [wo_bin_ich, in_der_naehe, fahrzeit, wann_los, ort_merken, orte_zeigen,
            ort_vergessen, ortserinnerung_anlegen, ortserinnerung_loeschen]

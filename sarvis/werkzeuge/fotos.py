# -*- coding: utf-8 -*-
"""Fotos durchsuchen (seit 06.12.2026, Fahrplan Etappe 10).

    fotos_suchen     still   findet Fotos nach Inhalt, Zeit, Ort, Album; Blatt mit Vorschauen
    foto_oeffnen     still   oeffnet ein Ergebnis im Original auf dem Handy
    foto_ansehen     still   EIN Vorschaubild an den Kopf -- nur auf ausdrueckliche Frage
    fotos_stand      still   "1.240 von 8.300 Fotos beschrieben"
    fotos_vergessen  fragen  Index und Vorschauen vom Server loeschen

Die Logik steht in sarvis/fotos.py, der Vertrag mit der App in
einsatz/AENDERUNG-APP-FOTOS-2026-12-06.md.
"""
import asyncio
import math
import time
from datetime import date, datetime, timedelta
from uuid import uuid4

from claude_agent_sdk import tool

from .. import fotos as ft

OEFFNEN_WARTEN_S = 10.0
UMKREIS_ADRESSE_M = 250
UMKREIS_MIN_M = 300


def _fotosuche_aus() -> None:
    """Noch keine Fotos da: Die App zeigt zur Antwort die Karte
    "Fotosuche einschalten?" -- am Kennzeichen, nicht am Wortlaut."""
    from .. import anzeige
    anzeige.antwort_merkmal(hinweis="fotosuche_aus")


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


def _tag(text: str, ende: bool = False) -> float | None:
    """'2026-01-15' -> Sekunden (Tagesbeginn; bei ende=True der Folgetag)."""
    text = str(text or "").strip()[:10]
    if not text:
        return None
    try:
        d = date.fromisoformat(text)
    except ValueError:
        return None
    if ende:
        d += timedelta(days=1)
    return datetime(d.year, d.month, d.day).timestamp()


def bereich_um(lat: float, lon: float, radius_m: float) -> tuple:
    dlat = radius_m / 111_000.0
    dlon = radius_m / (111_000.0 * max(0.2, math.cos(math.radians(lat))))
    return (lat - dlat, lat + dlat, lon - dlon, lon + dlon)


def _objekt_namen() -> list[str]:
    """Namen der Raumscan-Objekte ("Borussiastr. 62a") -- leer, wenn der Dienst schlaeft."""
    try:
        from ..netz import objekte
        d = objekte._rufen("GET", "/objekte", None, 5)
        return [str(o.get("name") or "") for o in (d or {}).get("objekte") or [] if o.get("name")]
    except Exception:
        return []


def ort_aufloesen(text: str, umkreis_m: float | None = None) -> tuple[tuple | None, str]:
    """Gesprochener Ort -> (Bereich sued/nord/west/ost, Klartext). Laeuft im Thread.

    Reihenfolge: eigene Orte ("zuhause") > Raumscan-Objekt ("Borussiastraße")
    > OpenStreetMap. Nach aussen geht nur der gesprochene Ortsname, nie ein
    Ort aus den Fotos.
    """
    from .. import standort
    text = " ".join(str(text or "").split())
    if not text:
        return None, ""
    eigen = standort.ort_finden(text)
    if eigen:
        r = max(float(umkreis_m or 0), float(eigen.get("radius_m") or 0), UMKREIS_MIN_M)
        return bereich_um(eigen["lat"], eigen["lon"], r), eigen["name"]
    such = ft.falten(text)
    for name in _objekt_namen():
        n = ft.falten(name)
        worte = [w for w in such.split() if len(w) >= 4]
        stamm = [w[:-6] if w.endswith("strasse") else w for w in worte]
        if n and (such in n or n in such or any(s and s in n for s in stamm)):
            treffer = standort.adresse_suchen(name)
            if treffer:
                return bereich_um(treffer[0], treffer[1], umkreis_m or UMKREIS_ADRESSE_M), name
    d = standort._nominatim("search", {"q": text, "limit": 1, "countrycodes": "de"})
    if not isinstance(d, list) or not d:
        return None, ""
    try:
        lat, lon = float(d[0]["lat"]), float(d[0]["lon"])
        s, n, w, o = (float(x) for x in d[0]["boundingbox"])
    except (KeyError, TypeError, ValueError):
        return None, ""
    name = str(d[0].get("name") or text)
    if umkreis_m:
        return bereich_um(lat, lon, umkreis_m), name
    klein = bereich_um(lat, lon, UMKREIS_MIN_M)
    return (min(s, klein[0]), max(n, klein[1]), min(w, klein[2]), max(o, klein[3])), name


def _geraet_fuer(geraet: str, faehigkeit: str = "kann_fotos"):
    """Die verbundene Oberflaeche, der das Foto gehoert -- wenn sie es kann."""
    from ..netz import handy
    traeger = handy._traeger()
    for o in getattr(traeger, "oberflaechen", None) or []:
        if o.name == geraet and faehigkeit in o.faehigkeiten:
            return o
    return None


async def _fragen_an(o, art: str, sekunden: float, **felder) -> dict | None:
    """Wie netz/handy.fragen, aber an genau dieses Geraet."""
    from ..netz import handy
    schleife = asyncio.get_running_loop()
    nummer = uuid4().hex[:12]
    fut = schleife.create_future()
    o.offen[nummer] = fut
    handy._wartend[nummer] = fut
    o.einlegen({"art": art, "nummer": nummer, **felder})
    try:
        inhalt = await asyncio.wait_for(asyncio.shield(fut), sekunden)
        return inhalt if isinstance(inhalt, dict) else {}
    except (asyncio.TimeoutError, asyncio.CancelledError):
        return None
    finally:
        o.offen.pop(nummer, None)
        handy._wartend.pop(nummer, None)


def werkzeuge(protokoll=None, leuchten=None) -> list:
    from .. import anzeige as anzeige_modul
    from ..netz import blaetter, handy
    sicht = anzeige_modul.aktuelle()

    def leuchte():
        if leuchten:
            leuchten("Fotos")

    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    @tool(
        "fotos_suchen",
        "Durchsucht Saschas Handyfotos und zeigt die Treffer als Blatt mit "
        "Vorschaubildern ('zeig mir das Foto vom Zählerstand letzten Winter', 'das "
        "Bild mit dem roten Auto', 'Fotos von letzter Woche in Potsdam'). 'was' ist "
        "der Bildinhalt in Saschas Worten (ohne Zeit und Ort). Zeiten selbst in "
        "Tage umrechnen: 'letzten Winter' = von 1. Dezember bis Ende Februar davor. "
        "'ort' ist ein Ortsname, eine Adresse, ein eigener Ort ('zuhause') oder ein "
        "Objekt aus dem Raumscan. Die Bilder sieht der Kopf NICHT, nur die lokal "
        "erzeugten Beschreibungen. Danach: foto_oeffnen (Original aufs Handy) oder, "
        "nur wenn Sascha ausdrücklich fragt, was auf einem Bild ist, foto_ansehen.",
        {"type": "object", "properties": {
            "was": {"type": "string", "description": "Bildinhalt, z. B. 'Zählerstand', 'rotes Auto', 'Bad'."},
            "von": {"type": "string", "description": "Erster Tag, JJJJ-MM-TT."},
            "bis": {"type": "string", "description": "Letzter Tag (einschließlich), JJJJ-MM-TT."},
            "ort": {"type": "string", "description": "Ortsname, Adresse, eigener Ort oder Raumscan-Objekt."},
            "umkreis_m": {"type": "integer", "description": "Nur wenn Sascha einen Umkreis nennt."},
            "album": {"type": "string", "description": "Album/Ordner auf dem Handy, z. B. 'WhatsApp', 'Screenshots'."},
            "anzahl": {"type": "integer", "description": "Höchstens so viele (Vorgabe 12, max. 24)."},
        }},
    )
    async def fotos_suchen(args):
        leuchte()
        was = " ".join(str(args.get("was") or "").split())[:200]
        von, bis = _tag(args.get("von")), _tag(args.get("bis"), ende=True)
        if args.get("von") and von is None or args.get("bis") and bis is None:
            return _fehler("Datum bitte als JJJJ-MM-TT.")
        bereich, ortsname = None, ""
        if args.get("ort"):
            try:
                umkreis = float(args.get("umkreis_m") or 0) or None
            except (TypeError, ValueError):
                umkreis = None
            bereich, ortsname = await asyncio.to_thread(ort_aufloesen, args["ort"], umkreis)
            if bereich is None:
                return _fehler(f"Den Ort „{args['ort']}“ finde ich nicht. Frag nach, wo genau.")
        s = await asyncio.to_thread(ft.stand)
        if not s["gesamt"]:
            _fotosuche_aus()
            return _ok(ft.stand_satz(s))
        try:
            e = await asyncio.to_thread(ft.suchen, was, von, bis, bereich,
                                        str(args.get("album") or "")[:80],
                                        int(args.get("anzahl") or 12))
        except Exception as f:
            return _fehler(f"Die Suche ging gerade nicht ({type(f).__name__}). Die lokale "
                           "Einbettung (Grafikkarte) antwortet nicht – später noch einmal.")
        treffer = e["treffer"]
        rahmen = []
        if von or bis:
            rahmen.append("zwischen " + (ft.datum_text(von) if von else "Anfang")
                          + " und " + (ft.datum_text(bis - 1) if bis else "heute"))
        if ortsname:
            rahmen.append(f"bei {ortsname}")
        rahmen_text = (" " + " ".join(rahmen)) if rahmen else ""
        if not treffer:
            satz = f"Keine passenden Fotos{rahmen_text} gefunden"
            if e["im_filter"] and e["unbeschrieben"] and was:
                satz += (f" – aber {ft.tausender(e['unbeschrieben'])} Fotos{rahmen_text} sind "
                         "noch nicht beschrieben, die konnte ich nach Inhalt noch nicht durchsuchen")
            elif bereich and not e["im_filter"]:
                satz += " (Fotos ohne Ortsangabe kann ich nicht nach Ort finden)"
            return _ok(satz + ".")
        ft.letzte_merken(treffer)
        titel = (f"Fotos: {was}" if was else "Fotos") + (f" · {ortsname}" if ortsname else "")
        unter = f"{len(treffer)} Treffer{rahmen_text}"
        try:
            pfad = await asyncio.to_thread(ft.blatt_bauen, treffer, titel, unter)
            kennung = blaetter.hinlegen(pfad, "html", titel, tage=ft.BLATT_TAGE)
            sicht.blatt(kennung, sorte="html", titel=titel, adresse=blaetter.adresse(kennung),
                        bytes_=pfad.stat().st_size)
            gezeigt = "Das Blatt mit den Vorschaubildern liegt vor Sascha; antippen öffnet das Original auf dem Handy."
        except Exception as f:
            gezeigt = f"(Das Blatt ließ sich nicht zeigen: {type(f).__name__}.)"
        zeilen = []
        for nr, t in enumerate(treffer[:8], 1):
            z = f"{nr}. {ft.datum_text(t['datum'], True)}: {t['satz'] or 'noch nicht beschrieben'}"
            if nr <= 3 and t["text"]:
                z += f" — Text im Bild: „{' '.join(t['text'].split())[:160]}“"
            zeilen.append(z)
        mehr = f" (und {len(treffer) - 8} weitere)" if len(treffer) > 8 else ""
        hinweis = ""
        if was and e["unbeschrieben"]:
            hinweis = (f"\nHinweis: {ft.tausender(e['unbeschrieben'])} Fotos{rahmen_text} sind noch "
                       "nicht beschrieben und deshalb nicht nach Inhalt durchsucht.")
        return _ok(f"{len(treffer)} Foto{'s' if len(treffer) != 1 else ''}{rahmen_text}{mehr}. "
                   f"{gezeigt}\n" + "\n".join(zeilen) + hinweis
                   + "\nNicht alles vorlesen – kurz sagen, was gefunden wurde.")

    @tool(
        "foto_oeffnen",
        "Öffnet ein Foto aus der letzten Fotosuche im Original auf dem Handy, dem es "
        "gehört ('öffne das zweite', 'zeig das erste groß'). nummer = Platz im Ergebnis.",
        {"type": "object", "properties": {
            "nummer": {"type": "integer", "description": "1 = erstes Ergebnis."},
        }, "required": ["nummer"]},
    )
    async def foto_oeffnen(args):
        leuchte()
        try:
            t = ft.letzte(int(args.get("nummer") or 0))
        except (TypeError, ValueError):
            t = None
        if t is None:
            return _fehler("Dieses Foto gibt es in der letzten Suche nicht. Erst suchen.")
        o = _geraet_fuer(t["geraet"])
        if o is None:
            return _fehler("Das Foto liegt auf einem Handy, das gerade nicht mit mir verbunden "
                           "ist (oder die Fotosuche ist dort ausgeschaltet). Sag Sascha das kurz.")
        inhalt = await _fragen_an(o, "foto_oeffnen", OEFFNEN_WARTEN_S, foto=t["id"])
        if inhalt is None:
            return _fehler("Das Handy hat nicht geantwortet – ob das Foto offen ist, weiß ich nicht.")
        ergebnis = str(inhalt.get("ergebnis") or "")
        return {
            "geoeffnet": _ok("Das Foto ist auf dem Handy offen."),
            "nicht_gefunden": _fehler("Das Foto gibt es auf dem Handy nicht mehr – wohl gelöscht."),
            "aus": _fehler("Die Fotosuche ist in der App ausgeschaltet."),
            "keine_berechtigung": _fehler("Die App darf gerade nicht auf die Fotos zugreifen. "
                                          "Sie fragt beim nächsten Mal danach."),
        }.get(ergebnis, _fehler(f"Das Handy meldet „{ergebnis or 'nichts'}“."))

    @tool(
        "foto_ansehen",
        "Zeigt dir EIN Foto aus der letzten Fotosuche als Bild (Vorschau, 512 px). "
        "NUR benutzen, wenn Sascha ausdrücklich wissen will, was auf genau diesem Foto "
        "zu sehen ist und die lokale Beschreibung dafür nicht reicht ('was steht auf "
        "dem Zettel im zweiten Foto?'). Saschas Fotos sind privat – nie mehrere, nie "
        "auf Verdacht.",
        {"type": "object", "properties": {
            "nummer": {"type": "integer", "description": "1 = erstes Ergebnis."},
        }, "required": ["nummer"]},
    )
    async def foto_ansehen(args):
        leuchte()
        try:
            t = ft.letzte(int(args.get("nummer") or 0))
        except (TypeError, ValueError):
            t = None
        if t is None:
            return _fehler("Dieses Foto gibt es in der letzten Suche nicht. Erst suchen.")
        jpeg = await asyncio.to_thread(ft.vorschau, t["geraet"], t["id"])
        if jpeg is None:
            return _fehler("Von diesem Foto liegt keine Vorschau mehr auf dem Server.")
        vermerken("foto_ansehen: ein Foto an den Kopf gegeben")
        return {"content": [
            {"type": "image", "data": ft._b64(jpeg), "mimeType": "image/jpeg"},
            {"type": "text", "text": f"Foto vom {ft.datum_text(t['datum'], True)}. Lokale "
                                     f"Beschreibung: {t['satz'] or '–'}"},
        ]}

    @tool(
        "fotos_stand",
        "Wie weit die Fotosuche ist: wie viele Fotos vom Handy da sind und wie viele "
        "schon beschrieben ('wie weit sind die Fotos?').",
        {"type": "object", "properties": {}},
    )
    async def fotos_stand(args):
        leuchte()
        s = await asyncio.to_thread(ft.stand)
        if not s["gesamt"]:
            _fotosuche_aus()
        return _ok(ft.stand_satz(s))

    @tool(
        "fotos_vergessen",
        "Löscht die Fotosuche auf dem Server: alle Vorschaubilder, Beschreibungen und "
        "den Suchindex. Die Fotos auf dem Handy bleiben; der Abgleich in der App wird "
        "ausgeschaltet.",
        {"type": "object", "properties": {}},
    )
    async def fotos_vergessen(args):
        n = await asyncio.to_thread(ft.loeschen, None)
        handy.senden_an(None, {"art": "fotos_geloescht"})
        vermerken("fotos_vergessen: Fotoindex und Vorschauen gelöscht")
        return _ok(f"Erledigt: {ft.tausender(n)} Fotos aus der Suche gelöscht. Auf dem Handy "
                   "bleiben sie, der Abgleich ist dort ausgeschaltet.")

    return [fotos_suchen, foto_oeffnen, foto_ansehen, fotos_stand, fotos_vergessen]

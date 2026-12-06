# -*- coding: utf-8 -*-
"""Gesundheit und Schlaf (seit 06.12.2026, Fahrplan Etappe 11).

    gesundheit             still   Schlaf, Schritte, Puls, Gewicht -- Zeitraum,
                                   Vergleich, Tendenz, auf Wunsch als Blatt
    gesundheit_einstellen  still   Schlaf im Morgen-Ueberblick an/aus,
                                   Bewegungs-Erinnerung an/aus + Schwelle
    gesundheit_vergessen   fragen  alle Gesundheitsdaten vom Server loeschen

Dazu der Abschnitt "Schlaf" im Morgen-Ueberblick: ein Satz (Dauer, Vergleich
zum Schnitt der letzten 7 Naechte), abschaltbar.

Die Daten sind besonders sensibel. Deshalb: nur auf Frage, keine
Bewertungen, keine Diagnosen. Die Logik steht in sarvis/gesundheit.py, der
Vertrag mit der App in einsatz/AENDERUNG-APP-GESUNDHEIT-2026-12-06.md.
"""
import asyncio
import logging
import time
from datetime import date, timedelta
from html import escape

from claude_agent_sdk import tool

from .. import gesundheit as gs

log = logging.getLogger("sarvis.gesundheit")

ABGLEICH_WARTEN_S = 25.0
FRISCH_S = 30 * 60          # juenger als das: nicht extra am Handy nachfragen

HINWEIS = ("\n(Neutral wiedergeben, wie gemessen. Keine Bewertung, keine Diagnose, "
           "keine Ratschläge. Nicht ungefragt in spätere Antworten einflechten.)")


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


async def _frisch_holen() -> str:
    """Sind die Daten aelter als FRISCH_S, das Handy um einen Abgleich bitten.

    Das Handy schickt dann wie gewohnt POST /gesundheit/abgleich und
    antwortet erst danach. Gibt einen Halbsatz fuer Sarvis zurueck ("" = ok).
    """
    from ..netz import handy
    st = await asyncio.to_thread(gs.stand)
    if st.get("zuletzt") and time.time() - st["zuletzt"] < FRISCH_S:
        return ""
    if handy.geraet_mit("kann_gesundheit", ausweichen=True) is None:
        return ""
    inhalt, _ = await handy.fragen("gesundheit_abgleichen", "kann_gesundheit",
                                   ABGLEICH_WARTEN_S, ausweichen=True)
    if inhalt is None:
        return "(Das Handy hat gerade nicht nachgeliefert – die Werte sind vom letzten Abgleich.)"
    if inhalt.get("ergebnis") == "keine_berechtigung":
        return ("(Die App hat für Health Connect keine Erlaubnis mehr – die Werte sind vom "
                "letzten Abgleich.)")
    return ""


def _verdichten(punkte: list[dict], art: str) -> list[dict]:
    """Mehr als 40 Tage -> Wochenmittel (das Diagramm traegt hoechstens 40)."""
    if len(punkte) <= 40:
        return [{k: p[k] for k in ("name", "wert", "wert2") if k in p} for p in punkte]
    wochen: dict = {}
    for p in punkte:
        d = p["datum"]
        mo = d - timedelta(days=d.weekday())
        wochen.setdefault(mo, []).append(p)
    raus = []
    for mo, liste in sorted(wochen.items()):
        w = [p["wert"] for p in liste if p.get("wert") is not None]
        w2 = [p["wert2"] for p in liste if p.get("wert2") is not None]
        raus.append({"name": f"KW {mo.isocalendar()[1]}",
                     "wert": round(sum(w) / len(w), 2) if w else None,
                     "wert2": round(sum(w2) / len(w2), 2) if w2 else None})
    return [p for p in raus if p["wert"] is not None][-40:]


DIAGRAMM = {
    "schlaf": {"titel": "Schlaf je Nacht", "einheit": "Stunden", "form": "saeulen",
               "reihen": ["Schlaf", "davon Tiefschlaf"]},
    "schritte": {"titel": "Schritte je Tag", "einheit": "Schritte", "form": "saeulen",
                 "reihen": ["Schritte"]},
    "puls": {"titel": "Puls", "einheit": "Schläge pro Minute", "form": "linie",
             "reihen": ["Ruhepuls", "nachts im Mittel"]},
    "gewicht": {"titel": "Gewicht", "einheit": "kg", "form": "linie", "reihen": ["Gewicht"]},
}


def _blatt_bauen(titel: str, untertitel: str, abschnitte: list[tuple[str, dict]]):
    """HTML-Seite mit einem Diagramm je Art. Laeuft im Thread."""
    from . import bericht
    from ..netz import blaetter, begleiter
    teile, diagramme = [], []
    for art, a in abschnitte:
        teile.append(f'<section class="block"><h2>{escape(gs.ARTEN_TEXT[art])}</h2>'
                     f"<p>{escape(a['text'])}</p>")
        punkte = _verdichten(a.get("punkte") or [], art)
        if len(punkte) >= 2:
            d = dict(DIAGRAMM[art])
            if not any(p.get("wert2") is not None for p in punkte):
                d["reihen"] = d["reihen"][:1]
                punkte = [{"name": p["name"], "wert": p["wert"]} for p in punkte]
            diagramme.append({**d, "punkte": punkte})
            teile.append(f"[[diagramm:{len(diagramme)}]]")
        teile.append("</section>")
    teile.append('<p class="hinweis">Gemessen von der Uhr, gelesen über Health Connect. '
                 "Beschreibung ohne Bewertung.</p>")
    html = bericht.seite_bauen(titel, "\n".join(teile), untertitel=untertitel,
                               diagramme=diagramme)
    ziel = bericht._ziel("gesundheit")
    if ziel is None:
        raise OSError("Ablage nicht beschreibbar")
    ziel.write_text(html, encoding="utf-8")
    try:
        ziel.chmod(0o600)
    except OSError:
        pass
    bericht._aufraeumen()
    kennung = blaetter.hinlegen(ziel, "html", titel)
    try:
        extra = begleiter.anreichern(kennung)
    except Exception:
        extra = {}
    return ziel, kennung, extra


def werkzeuge(protokoll=None, leuchten=None) -> list:
    from .. import anzeige as anzeige_modul
    from ..netz import handy
    sicht = anzeige_modul.aktuelle()

    def leuchte():
        if leuchten:
            leuchten("Gesundheit")

    def vermerken(text: str):
        # Nur WAS gefragt wurde, nie Werte -- das Protokoll ist kein Gesundheitsarchiv.
        if protokoll is not None:
            protokoll.merken(text)

    @tool(
        "gesundheit",
        "Saschas Gesundheitswerte von der Galaxy Watch (über Health Connect): Schlaf "
        "(Dauer, Phasen, Einschlafzeit), Schritte, Puls (Ruhepuls, nachts), Gewicht. "
        "NUR benutzen, wenn Sascha ausdrücklich danach fragt ('wie hab ich geschlafen', "
        "'wie viele Schritte diese Woche', 'wie war mein Puls in der Nacht', 'wie hat "
        "sich mein Gewicht entwickelt'). Zeitraum als zeitraum ODER von/bis. "
        "vergleich=true vergleicht mit dem gleich langen Zeitraum davor. blatt=true "
        "zeigt zusätzlich ein Blatt mit Diagramm ('zeig mir …'). Antwort neutral, "
        "ohne Bewertung oder Diagnose.",
        {"type": "object", "properties": {
            "was": {"type": "string", "enum": ["schlaf", "schritte", "puls", "gewicht", "alles"]},
            "zeitraum": {"type": "string", "enum": gs.ZEITRAEUME,
                         "description": "Ohne Angabe: Schlaf und Puls letzte Nacht, Schritte "
                                        "heute, Gewicht 90 Tage, alles 7 Tage."},
            "von": {"type": "string", "description": "Optional JJJJ-MM-TT."},
            "bis": {"type": "string", "description": "Optional JJJJ-MM-TT."},
            "vergleich": {"type": "boolean"},
            "blatt": {"type": "boolean"},
        }, "required": ["was"]},
    )
    async def gesundheit(args):
        leuchte()
        was = str(args.get("was") or "alles")
        arten = list(gs.ARTEN) if was == "alles" else [was]
        if any(a not in gs.ARTEN for a in arten):
            return _fehler("Ich kenne Schlaf, Schritte, Puls und Gewicht.")
        nachsatz = await _frisch_holen()
        st = await asyncio.to_thread(gs.stand)
        if not st.get("arten"):
            dabei = handy.geraet_mit("kann_gesundheit", ausweichen=True) is not None
            return _ok("Ich habe noch keine Gesundheitsdaten. "
                       + ("Die App gleicht gerade ab – frag gleich noch einmal."
                          if dabei else
                          "In der Sarvis-App unter Einstellungen → Gesundheit lässt sich "
                          "einschalten, welche Werte von der Uhr kommen sollen."))
        vorgabe = {"schlaf": "letzte_nacht", "puls": "letzte_nacht", "schritte": "heute",
                   "gewicht": "90_tage"}
        heute = gs.heute()
        teile, fuers_blatt, arzt = [], [], False
        bezeichnung = ""
        for art in arten:
            if art not in st["arten"]:
                if was != "alles":
                    teile.append(f"Zu {gs.ARTEN_TEXT[art]} habe ich keine Daten – vielleicht ist "
                                 "diese Art in der App nicht freigegeben.")
                continue
            name = args.get("zeitraum") or ("7_tage" if was == "alles" else vorgabe[art])
            von, bis, bezeichnung = gs.zeitraum(name, args.get("von"), args.get("bis"), heute)
            a = await asyncio.to_thread(gs.ANTWORTEN[art], von, bis, bezeichnung, heute)
            text = a["text"]
            if args.get("vergleich") and von != bis:
                v = await asyncio.to_thread(gs.vergleich_text, art, von, bis, heute)
                if v:
                    text += " " + v
            teile.append(text)
            arzt = arzt or bool(a.get("arzt"))
            fuers_blatt.append((art, {**a, "text": text}))
        if not teile:
            return _ok("Dazu habe ich keine Daten.")
        if arzt:
            teile.append(gs.ARZT)
        if args.get("blatt") and fuers_blatt:
            titel = ("Gesundheit" if was == "alles" else gs.ARTEN_TEXT[was]) + " – " + (
                bezeichnung or "Überblick")
            try:
                ziel, kennung, extra = await asyncio.to_thread(
                    _blatt_bauen, titel, "Werte von der Uhr", fuers_blatt)
                from ..netz import blaetter
                sicht.blatt(kennung, sorte="html", titel=titel, adresse=blaetter.adresse(kennung),
                            bytes_=ziel.stat().st_size, extra=extra)
                teile.append("(Das Blatt mit Diagramm liegt vor Sascha.)")
            except Exception as e:
                log.warning("Gesundheits-Blatt ging nicht: %s", type(e).__name__)
                teile.append(f"(Das Blatt ließ sich gerade nicht bauen: {type(e).__name__}.)")
        if nachsatz:
            teile.append(nachsatz)
        vermerken(f"gesundheit: {gs.ARTEN_TEXT.get(was, 'alle Werte')} abgefragt")
        return _ok(" ".join(teile) + HINWEIS)

    @tool(
        "gesundheit_einstellen",
        "Einstellungen zu den Gesundheitswerten: ueberblick = Schlaf-Satz im "
        "Morgen-Überblick an/aus; erinnerung = sanfte Bewegungs-Erinnerung an/aus "
        "('erinner mich, wenn ich mich kaum bewege'); schwelle = Schritte je Tag, "
        "darunter zählt ein Tag als 'kaum bewegt' (Vorgabe 2000); tage = wie viele "
        "Tage hintereinander (Vorgabe 3); uhrzeit = wann die Erinnerung kommt "
        "(Vorgabe 10:00). Ohne Angaben: aktuellen Stand nennen.",
        {"type": "object", "properties": {
            "ueberblick": {"type": "boolean"},
            "erinnerung": {"type": "boolean"},
            "schwelle": {"type": "integer"},
            "tage": {"type": "integer"},
            "uhrzeit": {"type": "string", "description": "HH:MM"},
        }},
    )
    async def gesundheit_einstellen(args):
        felder = {k: args.get(k) for k in ("ueberblick", "erinnerung", "schwelle", "tage", "uhrzeit")
                  if args.get(k) is not None}
        try:
            e = await asyncio.to_thread(lambda: gs.einstellungen_setzen(**felder))
        except (ValueError, TypeError):
            return _fehler("Die Uhrzeit verstehe ich nicht. Nichts geändert.")
        satz = [("Schlaf im Morgen-Überblick: " + ("an" if e["ueberblick"] else "aus") + ".")]
        if e["erinnerung"]:
            satz.append(f"Bewegungs-Erinnerung: an – wenn du {e['tage']} "
                        f"{'Tag' if e['tage'] == 1 else 'Tage'} hintereinander unter "
                        f"{gs.zahl(e['schwelle'])} Schritten bleibst, stupse ich dich um "
                        f"{e['uhrzeit']} Uhr an.")
        else:
            satz.append("Bewegungs-Erinnerung: aus.")
        if felder:
            vermerken("gesundheit_einstellen: geändert")
        return _ok(("Geändert. " if felder else "") + " ".join(satz))

    @tool(
        "gesundheit_vergessen",
        "Löscht ALLE Gesundheitsdaten (Schlaf, Schritte, Puls, Gewicht) vom Server und "
        "schaltet den Abgleich in der App aus. In Health Connect und Samsung Health "
        "auf dem Handy bleibt alles. Für 'vergiss meine Gesundheitsdaten'.",
        {"type": "object", "properties": {}},
    )
    async def gesundheit_vergessen(args):
        zahlen = await asyncio.to_thread(gs.loeschen, None)
        # Auch die Blaetter mit Diagrammen, die aus diesen Werten gebaut wurden.
        from .. import config

        def blaetter_weg():
            for p in config.ABLAGE.glob("gesundheit-*.html"):
                p.unlink(missing_ok=True)
        await asyncio.to_thread(blaetter_weg)
        handy.senden_an(None, {"art": "gesundheit_geloescht"})
        vermerken("gesundheit_vergessen: Gesundheitsdaten gelöscht")
        n = sum(zahlen.values()) if zahlen else 0
        return _ok(f"Erledigt: {n} Einträge vom Server gelöscht. Auf dem Handy und in "
                   "Samsung Health bleiben sie; der Abgleich in der App ist ausgeschaltet.")

    return [gesundheit, gesundheit_einstellen, gesundheit_vergessen]


# --- Abschnitt im Ueberblick ---------------------------------------------------

async def schlaf_ueberblick(lage):
    """Nur morgens: ein Satz zur letzten Nacht (abschaltbar)."""
    if lage.art != "morgens":
        return None
    from . import ueberblick as ue
    s = await asyncio.to_thread(gs.ueberblick_schlaf, lage.tag)
    if s is None:
        return None
    # Ein Satz zum Schlaf gehoert in jeden Morgen-Ueberblick, auch wenn
    # sonst nichts ansteht (immer) -- aber nie in die Push-Mitteilung
    # (Sperrbildschirm): kein push, nicht anstehend.
    return ue.Abschnitt(titel="Schlaf", vorrang=70, sprechen=s["satz"], kennzahl=s["kennzahl"],
                        zeilen=[escape(s["zeile"])], immer=True)


def _anmelden_im_ueberblick() -> None:
    try:
        from . import ueberblick
        ueberblick.lieferant_anmelden(schlaf_ueberblick, vor=ueberblick.termine)
    except Exception:
        pass


_anmelden_im_ueberblick()

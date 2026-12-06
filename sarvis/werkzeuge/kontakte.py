# -*- coding: utf-8 -*-
"""Kontakte, Anrufen, SMS, Geburtstage (seit 06.12.2026, Fahrplan Etappe 6).

    kontakt_finden     still   Handy + Google zusammen, mit Spitznamen und Akte
    anrufen            fragen  startet den Anruf auf dem Handy, das spricht
    sms_senden         fragen  SMS vom Handy, das spricht
    geburtstage        still   "wann hat Lisa Geburtstag", "wer hat bald"
    spitzname_merken   still   "Mama ist Maria Mueller"
    kontakte_loeschen  fragen  Kopie der Handy-Kontakte auf dem Server loeschen

Dazu der Abschnitt "Geburtstage" im Morgen-/Abend-Ueberblick (Tag selbst und
eine Woche vorher).

Neben den vorhandenen Werkzeugen, nicht statt ihnen: kontakt_suchen (Google,
fuer Mailadressen) und kontakt_anlegen bleiben, Telegram bleibt Telegram,
anrufe_zeigen liest weiter den Anrufbeantworter. WhatsApp laeuft ueber
Etappe 5 (Benachrichtigungen), nicht hier.

Die Logik steht in sarvis/kontakte.py, der Vertrag mit der App in
einsatz/AENDERUNG-APP-KONTAKTE-2026-12-06.md.
"""
import asyncio
from datetime import date, datetime, timedelta
from html import escape

from claude_agent_sdk import tool

from .. import kontakte as kt

ANRUF_WARTEN_S = 15.0
SMS_WARTEN_S = 25.0


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


def _akte(name: str) -> list[str]:
    """Was das Gedaechtnis ueber diesen Menschen weiss (Akten, ein paar Zeilen)."""
    try:
        from . import erinnern
        treffer = erinnern.nachschlagen(name, hoechstens=2)
    except Exception:
        return []
    zeilen = []
    for datei, z in treffer:
        zeilen += [x.lstrip("-# ").strip() for x in z if not x.startswith("#")][:4]
    return [z for z in zeilen if z][:6]


def _akte_ergaenzen(name: str, satz: str) -> None:
    """Eine Zeile in die Akte des Menschen -- wie person_merken."""
    from . import erinnern
    pfad = erinnern._personenordner() / f"{erinnern._sauberer_name(name)}.md"
    if not pfad.exists():
        pfad.write_text(f"# {name}\n\n", encoding="utf-8")
    with open(pfad, "a", encoding="utf-8") as f:
        f.write(f"- {datetime.now():%Y-%m-%d} — {satz}\n")


def _geburtstag_satz(gb: str, heute: date) -> str:
    d = kt.naechster_geburtstag(gb, heute)
    if d is None:
        return ""
    alter = kt.alter_am(gb, d)
    tage = (d - heute).days
    wann = ("heute" if tage == 0 else "morgen" if tage == 1
            else f"in {tage} Tagen, am {kt.TAGE[d.weekday()]}")
    return (f"{kt.datum_text(d)} ({wann}"
            + (f", wird {alter}" if alter else "") + ")")


def _ergebnis_text(ergebnis: str, grund: str, erfolg: str, funktion: str) -> tuple[str, bool]:
    """Rueckmeldung des Handys -> Satz fuer Sarvis, (text, ist_fehler)."""
    grund = f" ({grund})" if grund else ""
    return {
        "gestartet": (erfolg, False),
        "gesendet": (erfolg, False),
        "gewaehlt": ("Auf dem Handy ist die Wählansicht offen – Sascha muss nur noch auf "
                     "Anrufen tippen. Die App darf noch nicht selbst anrufen.", False),
        "entwurf": ("Die SMS liegt fertig im Nachrichtenprogramm des Handys – Sascha muss "
                    "nur noch auf Senden tippen. Die App darf noch nicht selbst senden.", False),
        "abgelehnt": ("Am Handy abgebrochen – nichts passiert.", True),
        "aus": (f"„{funktion}“ ist in der App ausgeschaltet (Einstellungen, Kontakte "
                "und Telefon).", True),
        "keine_berechtigung": ("Die App hat die Erlaubnis dafür noch nicht. Sie fragt "
                               "beim nächsten Mal am Handy danach.", True),
        "fehlgeschlagen": (f"Das Handy meldet einen Fehler{grund} – nichts rausgegangen.", True),
    }.get(ergebnis, (f"Das Handy meldet „{ergebnis or 'nichts'}“{grund}.", True))


def _geraet_bereit(faehigkeit: str):
    """Nur das Geraet, mit dem Sascha gerade spricht -- und nur, wenn es das kann."""
    from .. import anzeige
    from ..netz import handy
    try:
        ziel = anzeige.ziel()
    except Exception:
        ziel = None
    if not ziel:
        return None
    return handy.geraet_mit(faehigkeit)


def werkzeuge(protokoll=None, leuchten=None) -> list:
    from .. import anzeige as anzeige_modul
    from ..netz import handy
    sicht = anzeige_modul.aktuelle()

    def leuchte():
        if leuchten:
            leuchten("Kontakte")

    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    @tool(
        "kontakt_finden",
        "Findet einen Menschen in Saschas Handy-Kontakten und Google-Kontakten "
        "zusammen – auch über Spitznamen ('Mama', 'Chef'). Gibt Name, Nummern "
        "mit Art (mobil/Festnetz/Arbeit), Geburtstag, Mailadressen und was im "
        "Gedächtnis über ihn steht. Für 'wer ist …', 'welche Nummer hat …'. "
        "Vor anrufen/sms_senden nicht nötig – die suchen selbst.",
        {"type": "object", "properties": {
            "name": {"type": "string", "description": "Name, Teil davon oder Spitzname."},
        }, "required": ["name"]},
    )
    async def kontakt_finden(args):
        leuchte()
        name = " ".join(str(args.get("name") or "").split())
        if not name:
            return _fehler("Wen soll ich suchen?")
        treffer = await asyncio.to_thread(kt.finden, name)
        if not treffer:
            spitz = "" if len(name.split()) > 1 else (
                " Wenn es ein Spitzname ist: Frag, wer gemeint ist, und merk es dir "
                "mit spitzname_merken.")
            return _ok(f"Unter „{name}“ finde ich niemanden in den Handy- und "
                       f"Google-Kontakten.{spitz}")
        heute = date.today()
        zeilen = []
        for k in treffer[:6]:
            teile = [k["name"]]
            if k.get("spitznamen"):
                teile[0] += " (" + ", ".join(f"„{s}“" for s in k["spitznamen"]) + ")"
            if k["nummern"]:
                teile.append("; ".join(kt.nummer_nennen(n) for n in k["nummern"]))
            if k.get("geburtstag"):
                teile.append("Geburtstag " + _geburtstag_satz(k["geburtstag"], heute))
            if k.get("mails"):
                teile.append(", ".join(k["mails"]))
            teile.append("aus " + " und ".join(k["quellen"]))
            akte = await asyncio.to_thread(_akte, k["name"])
            if akte:
                teile.append("Gedächtnis: " + " / ".join(akte))
            zeilen.append(" — ".join(teile))
        mehr = (f"\n(Mehrere passen – frag nach, wer gemeint ist.)" if len(treffer) > 1 else "")
        return _ok("\n".join(zeilen) + mehr)

    @tool(
        "anrufen",
        "Startet einen Anruf auf dem Handy, mit dem Sascha gerade spricht ('ruf "
        "Mama an', 'ruf Tom auf dem Handy an'). 'wen' ist der gesprochene Name "
        "oder Spitzname. Hat der Mensch mehrere Nummern und Sascha sagt nicht "
        "welche, kommt eine Gegenfrage zurück – stell sie und setz dann mit "
        "nummernart neu an. Für eine diktierte Nummer statt eines Namens "
        "rufnummer setzen.",
        {"type": "object", "properties": {
            "wen": {"type": "string", "description": "Name oder Spitzname, z. B. 'Mama', 'Tom Becker'."},
            "nummernart": {"type": "string", "enum": ["mobil", "festnetz", "arbeit", "sonst"],
                           "description": "Nur, wenn Sascha es sagt oder auf die Gegenfrage antwortet."},
            "rufnummer": {"type": "string", "description": "Nur bei einer diktierten Nummer."},
        }},
    )
    async def anrufen(args):
        leuchte()
        a = kt.festgehalten("anrufen", args) or await asyncio.to_thread(
            kt.aufloesen, args.get("wen", ""), args.get("nummernart", ""),
            args.get("rufnummer", ""), "anruf")
        if a["status"] != "eindeutig":
            return _fehler(a["klaerung"])
        if _geraet_bereit("kann_anrufen") is None:
            return _fehler("Anrufen geht nur über das Handy, von dem aus Sascha gerade "
                           "spricht – und dort muss in der App „Anrufen“ eingeschaltet "
                           "sein. Sag ihm das kurz.")
        n = a["nummer"]
        inhalt, _ = await handy.fragen(
            "anruf_starten", "kann_anrufen", ANRUF_WARTEN_S,
            rufnummer=n["roh"], name=a["name"], nummernart=n["art"])
        wer = a["anrede"] or kt.nummer_gruppen(n["roh"])
        if inhalt is None:
            return _fehler("Das Handy hat nicht geantwortet – ich weiß nicht, ob der "
                           "Anruf läuft. Sag Sascha, er soll aufs Handy schauen.")
        text, fehler = _ergebnis_text(str(inhalt.get("ergebnis") or ""),
                                      str(inhalt.get("grund") or "")[:80],
                                      f"Der Anruf bei {wer} läuft. Sag höchstens ein Wort "
                                      "dazu – Sascha telefoniert jetzt.", "Anrufen")
        if inhalt.get("ergebnis") in ("gestartet", "gewaehlt"):
            vermerken(f"anrufen: Anruf bei {wer} gestartet")
        return _fehler(text) if fehler else _ok(text)

    @tool(
        "sms_senden",
        "Schickt eine SMS vom Handy, mit dem Sascha gerade spricht ('schick Tom "
        "per SMS meine Adresse'). Text fertig ausformulieren, so wie er "
        "rausgehen soll – Sarvis liest ihn vorher vor. Geht an die Handynummer, "
        "bei mehreren kommt eine Gegenfrage. Für WhatsApp NICHT dieses Werkzeug.",
        {"type": "object", "properties": {
            "wen": {"type": "string", "description": "Name oder Spitzname."},
            "text": {"type": "string", "description": "Der fertige SMS-Text."},
            "nummernart": {"type": "string", "enum": ["mobil", "festnetz", "arbeit", "sonst"]},
            "rufnummer": {"type": "string", "description": "Nur bei einer diktierten Nummer."},
        }, "required": ["text"]},
    )
    async def sms_senden(args):
        leuchte()
        text = str(args.get("text") or "").strip()
        if not text:
            return _fehler("Was soll in der SMS stehen?")
        if len(text) > 1500:
            return _fehler("Das ist zu lang für eine SMS (höchstens 1500 Zeichen).")
        a = kt.festgehalten("sms_senden", args) or await asyncio.to_thread(
            kt.aufloesen, args.get("wen", ""), args.get("nummernart", ""),
            args.get("rufnummer", ""), "sms")
        if a["status"] != "eindeutig":
            return _fehler(a["klaerung"])
        if _geraet_bereit("kann_sms") is None:
            return _fehler("SMS gehen nur über das Handy, von dem aus Sascha gerade "
                           "spricht – und dort muss in der App „SMS senden“ eingeschaltet "
                           "sein. Sag ihm das kurz.")
        n = a["nummer"]
        inhalt, _ = await handy.fragen(
            "sms_senden", "kann_sms", SMS_WARTEN_S,
            rufnummer=n["roh"], name=a["name"], text=text)
        wer = a["anrede"] or kt.nummer_gruppen(n["roh"])
        if inhalt is None:
            return _fehler("Das Handy hat nicht rechtzeitig geantwortet – ob die SMS raus "
                           "ist, weiß ich nicht. NICHT noch einmal senden; Sascha soll im "
                           "Nachrichtenverlauf am Handy nachsehen.")
        text_, fehler = _ergebnis_text(str(inhalt.get("ergebnis") or ""),
                                       str(inhalt.get("grund") or "")[:80],
                                       f"Die SMS an {wer} ist raus.", "SMS senden")
        if inhalt.get("ergebnis") in ("gesendet", "entwurf"):
            vermerken(f"sms_senden: SMS an {wer} gesendet")
        return _fehler(text_) if fehler else _ok(text_)

    @tool(
        "geburtstage",
        "Geburtstage aus Handy- und Google-Kontakten. Mit 'wer': wann dieser "
        "Mensch Geburtstag hat und wie alt er wird ('wann hat Lisa Geburtstag?'). "
        "Ohne 'wer': wer in den nächsten Tagen Geburtstag hat.",
        {"type": "object", "properties": {
            "wer": {"type": "string", "description": "Optional: Name oder Spitzname."},
            "tage": {"type": "integer", "description": "Ohne 'wer': wie weit voraus, Vorgabe 30."},
        }},
    )
    async def geburtstage(args):
        leuchte()
        heute = date.today()
        wer = " ".join(str(args.get("wer") or "").split())
        if wer:
            treffer = await asyncio.to_thread(kt.finden, wer)
            if not treffer:
                return _ok(f"Unter „{wer}“ finde ich niemanden in den Kontakten.")
            saetze = []
            for k in treffer[:4]:
                anrede = k.get("gerufen") or k["name"]
                if k.get("geburtstag"):
                    saetze.append(f"{anrede}"
                                  + (f" ({k['name']})" if anrede != k["name"] else "")
                                  + f": {_geburtstag_satz(k['geburtstag'], heute)}")
                else:
                    akte = [z for z in await asyncio.to_thread(_akte, k["name"])
                            if "geburt" in z.casefold()]
                    saetze.append(f"{anrede}: im Telefonbuch steht kein Geburtstag"
                                  + (f"; im Gedächtnis: {akte[0]}" if akte else ""))
            return _ok(". ".join(saetze) + ".")
        try:
            tage = max(1, min(366, int(args.get("tage") or 30)))
        except (TypeError, ValueError):
            tage = 30
        liste = await asyncio.to_thread(kt.geburtstage_bis, heute, tage)
        if not liste:
            return _ok(f"In den nächsten {tage} Tagen hat niemand aus deinen Kontakten Geburtstag.")
        zeilen = [f"- **{g['anrede']}**" + (f" ({g['name']})" if g["anrede"] != g["name"] else "")
                  + f" – {kt.TAGE[g['tag'].weekday()]}, {kt.datum_text(g['tag'])}"
                  + (f", wird {g['alter']}" if g["alter"] else "") for g in liste]
        sicht.blatt("geburtstage", sorte="markdown", titel=f"Geburtstage der nächsten {tage} Tage",
                    inhalt="\n".join(zeilen), sekunden=600)
        kurz = "; ".join(f"{g['anrede']} am {kt.datum_text(g['tag'])}" for g in liste[:4])
        return _ok(f"{len(liste)} Geburtstag{'e' if len(liste) > 1 else ''} in den nächsten "
                   f"{tage} Tagen: {kurz}" + (" und weitere" if len(liste) > 4 else "")
                   + ". Die Liste liegt als Blatt da.")

    @tool(
        "spitzname_merken",
        "Merkt, wen Sascha mit einem Spitznamen meint: 'Mama ist Maria Müller', "
        "'mit Chef meine ich Herrn Kettner'. Danach findet 'ruf Mama an' den "
        "Kontakt. Auch benutzen, wenn Sascha auf die Frage 'wer ist Mama?' "
        "antwortet. vergessen=true löscht die Zuordnung.",
        {"type": "object", "properties": {
            "spitzname": {"type": "string"},
            "kontakt": {"type": "string", "description": "Der Name, wie er in den Kontakten steht."},
            "vergessen": {"type": "boolean"},
        }, "required": ["spitzname"]},
    )
    async def spitzname_merken(args):
        spitz = " ".join(str(args.get("spitzname") or "").split())
        if not spitz:
            return _fehler("Welcher Spitzname?")
        if args.get("vergessen"):
            weg = await asyncio.to_thread(kt.spitzname_loeschen, spitz)
            if weg is None:
                return _fehler(f"Einen Spitznamen „{spitz}“ kenne ich nicht.")
            vermerken(f"spitzname_merken: „{spitz}“ vergessen")
            return _ok(f"„{spitz}“ ist vergessen.")
        name = " ".join(str(args.get("kontakt") or "").split())
        if not name:
            return _fehler("Wen meint Sascha damit? Frag nach dem Namen.")
        treffer = await asyncio.to_thread(kt.finden, name, True, False)
        if not treffer:
            return _fehler(f"„{name}“ finde ich nicht in den Kontakten. Frag nach, wie "
                           "der Kontakt heißt.")
        if len({kt.falten(k["name"]) for k in treffer}) > 1:
            return _fehler("Da passen mehrere: " + "; ".join(k["name"] for k in treffer[:5])
                           + ". Frag, wer gemeint ist.")
        k = treffer[0]
        await asyncio.to_thread(kt.spitzname_setzen, spitz, k["name"])
        try:
            await asyncio.to_thread(_akte_ergaenzen, k["name"], f"Wird von Sascha „{spitz}“ genannt.")
        except Exception:
            pass
        vermerken(f"spitzname_merken: „{spitz}“ = {k['name']}")
        return _ok(f"Gemerkt: „{spitz}“ ist {k['name']}.")

    @tool(
        "kontakte_loeschen",
        "Löscht die Kopie der Handy-Kontakte auf dem Server (die Kontakte auf dem "
        "Handy bleiben) und schaltet den Abgleich in der App aus. Mit "
        "spitznamen=true auch die gemerkten Spitznamen.",
        {"type": "object", "properties": {
            "spitznamen": {"type": "boolean"},
        }},
    )
    async def kontakte_loeschen(args):
        n = await asyncio.to_thread(kt.loeschen, None, bool(args.get("spitznamen")))
        handy.senden_an(None, {"art": "kontakte_geloescht"})
        vermerken("kontakte_loeschen: Kopie der Handy-Kontakte gelöscht")
        return _ok(f"Erledigt: {n} Kontakte vom Server gelöscht"
                   + (" samt Spitznamen" if args.get("spitznamen") else "")
                   + ". Auf dem Handy bleiben sie, der Abgleich ist dort ausgeschaltet.")

    return [kontakt_finden, anrufen, sms_senden, geburtstage, spitzname_merken,
            kontakte_loeschen]


# --- Abschnitt im Ueberblick --------------------------------------------------

async def geburtstage_ueberblick(lage):
    """Geburtstage: am Tag selbst, und morgens zusaetzlich eine Woche vorher."""
    from . import ueberblick as ue
    heute_liste = await asyncio.to_thread(kt.geburtstage_um, lage.tag)
    woche = []
    if lage.art == "morgens":
        woche = await asyncio.to_thread(kt.geburtstage_um, lage.tag + timedelta(days=7))
    if not heute_liste and not woche:
        return None
    wann = "heute" if lage.tag == lage.jetzt.date() else "morgen"
    a = ue.Abschnitt(titel="Geburtstage", vorrang=20)
    for g in heute_liste:
        a.zeilen.append(f"<strong>{escape(g['anrede'])}</strong>"
                        + (f" ({escape(g['name'])})" if g["anrede"] != g["name"] else "")
                        + f" hat {wann} Geburtstag"
                        + (f' <span class="dazu">wird {g["alter"]}</span>' if g["alter"] else ""))
    for g in woche:
        a.zeilen.append(f"{escape(g['anrede'])}"
                        + (f" ({escape(g['name'])})" if g["anrede"] != g["name"] else "")
                        + f' <span class="dazu">in einer Woche, {kt.TAGE[g["tag"].weekday()]} '
                        + f'{kt.datum_text(g["tag"])}'
                        + (f', wird {g["alter"]}' if g["alter"] else "") + "</span>")
    saetze = []
    if heute_liste:
        a.anstehend = True
        namen = kt._oder([g["anrede"] for g in heute_liste]).replace(" oder ", " und ")
        eins = heute_liste[0]
        saetze.append(f"{namen} {'hat' if len(heute_liste) == 1 else 'haben'} {wann} Geburtstag"
                      + (f" und wird {eins['alter']}" if len(heute_liste) == 1 and eins["alter"] else "")
                      + ".")
        a.push = "Geburtstag: " + ", ".join(g["anrede"] for g in heute_liste[:2])
    if woche:
        namen = kt._oder([g["anrede"] for g in woche]).replace(" oder ", " und ")
        saetze.append(f"In einer Woche {'hat' if len(woche) == 1 else 'haben'} {namen} Geburtstag.")
        if not a.push:
            a.push = "Geburtstag in einer Woche"
    a.sprechen = " ".join(saetze)
    return a


def _anmelden_im_ueberblick() -> None:
    try:
        from . import ueberblick
        ueberblick.lieferant_anmelden(geburtstage_ueberblick, vor=ueberblick.wetter)
    except Exception:
        pass


_anmelden_im_ueberblick()

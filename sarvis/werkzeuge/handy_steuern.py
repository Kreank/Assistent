# -*- coding: utf-8 -*-
"""Das Handy steuern (seit 06.12.2026, Fahrplan Etappe 7).

EIN Werkzeug `handy` mit fester Befehlsliste. Was nicht in BEFEHLE steht,
gibt es nicht -- weder im Werkzeug (enum) noch am Draht (die App fuehrt
nur aus, was sie selbst als "handy:<befehl>" in `kann` gemeldet hat).

    taschenlampe      an/aus
    wecker            echter Wecker in der Uhr-App (AlarmClock-Intent)
    wecker_zeigen     die Weckerliste der Uhr-App oeffnen
    nicht_stoeren     an (optional bis HH:MM) / aus
    lautstaerke       Klingel-/Medienlautstaerke: lauter, leiser, stumm,
                      ton_an, auf Prozent
    helligkeit        heller, dunkler, Prozent, automatisch
    schnellschalter   WLAN, Bluetooth, mobile Daten, Flugmodus -- Android
                      laesst Apps das nicht schalten; die App oeffnet das
                      System-Schnellpanel, Sascha tippt selbst
    klingeln          "Wo ist mein Handy?" -- laut, auch bei lautlos
    zustand           was gerade eingestellt ist (nur lesen)

Stufe "still": alles wirkt nur am eigenen Handy, ist dort sofort zu sehen
oder zu hoeren und mit einem Handgriff zurueckzunehmen. Nichts geht in
Saschas Namen nach aussen.

Welches Geraet: das, ueber das Sascha gerade spricht, wenn es den Befehl
kann. Spricht er ueber ein Geraet ohne diese Faehigkeit (Weboberflaeche
am PC), nimmt Sarvis das verbundene Handy, das es kann, und sagt das dazu
("am Handy"). Ist keins verbunden, sagt er es ehrlich.

Draht (Vertrag: einsatz/AENDERUNG-APP-HANDY-2026-12-06.md):
    Server -> Handy  {"art": "handy_befehl", "nummer", "befehl", ...Felder}
    Handy -> Server  {"art": "antwort", "nummer", "inhalt": {"ergebnis", ...}}
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

from claude_agent_sdk import tool

# Die feste Liste. Reihenfolge = Reihenfolge im Werkzeugtext.
BEFEHLE = ("taschenlampe", "wecker", "wecker_zeigen", "nicht_stoeren",
           "lautstaerke", "helligkeit", "schnellschalter", "klingeln", "zustand")

FAEHIGKEIT = "kann_handy"

# Wie lange auf die Antwort des Handys gewartet wird. Die App antwortet
# sofort (auch bei fehlender Freigabe wartet sie NICHT auf Sascha).
ANTWORT_S = 8.0

# Klingeln: wie lange hoechstens. Die App hoert frueher auf, sobald
# Sascha den Bildschirm beruehrt oder eine Taste drueckt.
KLINGELN_S = 30

WOCHENTAGE = ("mo", "di", "mi", "do", "fr", "sa", "so")
_TAGNAMEN = {"montag": 0, "dienstag": 1, "mittwoch": 2, "donnerstag": 3,
             "freitag": 4, "samstag": 5, "sonnabend": 5, "sonntag": 6}

SCHALTER_NAMEN = {"wlan": "WLAN", "bluetooth": "Bluetooth",
                  "mobile_daten": "mobile Daten", "flugmodus": "Flugmodus"}
ZIEL_NAMEN = {"klingel": "Klingelton", "medien": "Medien", "beide": "Klingelton und Medien"}

# Freigaben, die die App beim ersten Gebrauch erfragt -- im Klartext.
FREIGABE_TEXT = {
    "nicht_stoeren": "der Zugriff auf „Nicht stören“",
    "einstellungen_aendern": "die Erlaubnis, Systemeinstellungen zu ändern",
}

ABGELEHNT = {
    "aus": "In der App ist „Handy steuern“ für diesen Befehl ausgeschaltet.",
    "keine_taschenlampe": "Das Handy hat keine Taschenlampe, oder die Kamera ist gerade belegt.",
}


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


def _uhrzeit(roh) -> tuple[int, int] | None:
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(roh or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return None
    return h, mi


def _datum(roh: str, jetzt: datetime):
    """'heute', 'morgen', 'übermorgen', Wochentag, TT.MM.[JJJJ] -> date oder None."""
    r = str(roh or "").strip().lower().rstrip(".")
    if not r:
        return None
    heute = jetzt.date()
    if r == "heute":
        return heute
    if r == "morgen":
        return heute + timedelta(days=1)
    if r in ("übermorgen", "uebermorgen"):
        return heute + timedelta(days=2)
    if r in _TAGNAMEN:
        tage = (_TAGNAMEN[r] - heute.weekday()) % 7
        return heute + timedelta(days=tage or 7)
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?", r)
    if m:
        jahr = int(m.group(3)) if m.group(3) else heute.year
        if jahr < 100:
            jahr += 2000
        try:
            from datetime import date
            d = date(jahr, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return False
        if not m.group(3) and d < heute:
            d = d.replace(year=d.year + 1)
        return d
    return False


def naechster(h: int, mi: int, jetzt: datetime) -> datetime:
    """Wann die Uhr-App einen Wecker auf h:mi klingeln laesst: das naechste Mal."""
    z = jetzt.replace(hour=h, minute=mi, second=0, microsecond=0)
    return z if z > jetzt else z + timedelta(days=1)


def _tag_wort(d, jetzt: datetime) -> str:
    diff = (d - jetzt.date()).days
    return {0: "heute", 1: "morgen", 2: "übermorgen"}.get(diff, d.strftime("%d.%m."))


def _zeit_wort(h: int, mi: int) -> str:
    return f"{h}:{mi:02d} Uhr"


def befehl_bauen(args: dict, jetzt: datetime | None = None) -> tuple[dict | None, str]:
    """Aus den Werkzeug-Argumenten die Draht-Felder. (felder, fehlertext)."""
    jetzt = jetzt or datetime.now()
    b = str(args.get("befehl") or "")
    if b not in BEFEHLE:
        return None, ("Diesen Befehl gibt es nicht. Möglich sind: Taschenlampe, Wecker, "
                      "Weckerliste, Nicht stören, Lautstärke, Helligkeit, Schnellschalter "
                      "für WLAN/Bluetooth/mobile Daten/Flugmodus, Handy klingeln lassen, Zustand.")
    f: dict = {"befehl": b}
    if b in ("taschenlampe", "nicht_stoeren"):
        if not isinstance(args.get("an"), bool):
            return None, "Sag mir, ob an oder aus (an=true/false)."
        f["an"] = args["an"]
    if b == "nicht_stoeren" and f["an"] and args.get("bis"):
        hm = _uhrzeit(args.get("bis"))
        if hm is None:
            return None, "„bis“ muss eine Uhrzeit wie 14:00 sein."
        ende = naechster(*hm, jetzt)
        f["bis"] = f"{hm[0]:02d}:{hm[1]:02d}"
        f["bis_zeit"] = int(ende.timestamp())
    if b == "wecker":
        hm = _uhrzeit(args.get("uhrzeit"))
        if hm is None:
            return None, "Für den Wecker brauche ich eine Uhrzeit wie 6:30."
        f["stunde"], f["minute"] = hm
        name = str(args.get("name") or "").strip()
        if name:
            f["name"] = name[:60]
        tage = [str(t).strip().lower()[:2] for t in (args.get("wochentage") or [])]
        if tage:
            if any(t not in WOCHENTAGE for t in tage):
                return None, "Wochentage bitte als mo, di, mi, do, fr, sa, so."
            if args.get("datum"):
                return None, "Entweder ein Tag (datum) oder wiederkehrende Wochentage, nicht beides."
            f["wochentage"] = [t for t in WOCHENTAGE if t in tage]
        else:
            klingelt = naechster(*hm, jetzt)
            if args.get("datum"):
                d = _datum(args.get("datum"), jetzt)
                if d is False or d is None:
                    return None, (f"Mit dem Datum „{args.get('datum')}“ kann ich nichts anfangen. "
                                  "Sag heute, morgen, einen Wochentag oder ein Datum wie 14.03.")
                if d != klingelt.date():
                    return None, (
                        "Die Uhr-App kann einen einmaligen Wecker nur für das nächste Mal "
                        f"{_zeit_wort(*hm)} stellen – das wäre {_tag_wort(klingelt.date(), jetzt)}, "
                        f"nicht {_tag_wort(d, jetzt).rstrip('.')}. Biete Sascha an: den Wecker später stellen, "
                        "einen wiederkehrenden Wecker für diesen Wochentag, oder einen Sarvis-Timer "
                        "(timer_stellen), der zu der Zeit Bescheid sagt.")
            f["klingelt"] = int(klingelt.timestamp())
    if b == "lautstaerke":
        ziel = str(args.get("ziel") or "beide")
        richtung = str(args.get("richtung") or "")
        if ziel not in ZIEL_NAMEN:
            return None, "ziel: klingel, medien oder beide."
        if richtung not in ("lauter", "leiser", "stumm", "ton_an", "setzen"):
            return None, "richtung: lauter, leiser, stumm, ton_an oder setzen."
        f["ziel"], f["richtung"] = ziel, richtung
    if b == "helligkeit":
        richtung = str(args.get("richtung") or "")
        if richtung not in ("heller", "dunkler", "setzen", "automatisch"):
            return None, "richtung: heller, dunkler, setzen oder automatisch."
        f["richtung"] = richtung
    if b in ("lautstaerke", "helligkeit") and f["richtung"] == "setzen":
        try:
            p = int(args.get("prozent"))
        except (TypeError, ValueError):
            return None, "Für „setzen“ brauche ich prozent (0 bis 100)."
        if not 0 <= p <= 100:
            return None, "prozent muss zwischen 0 und 100 liegen."
        f["prozent"] = p
    if b == "schnellschalter":
        was = str(args.get("was") or "")
        if was not in SCHALTER_NAMEN:
            return None, "was: wlan, bluetooth, mobile_daten oder flugmodus."
        f["was"] = was
    if b == "klingeln":
        f["dauer_s"] = KLINGELN_S
    return f, ""


def _stand_text(stand: dict) -> str:
    """Den gemeldeten Stand in Klartext -- nur was die App wirklich geschickt hat."""
    if not isinstance(stand, dict):
        return ""
    teile = []
    if "taschenlampe" in stand:
        teile.append("Taschenlampe " + ("an" if stand["taschenlampe"] else "aus"))
    if "nicht_stoeren" in stand:
        t = "Nicht stören " + ("an" if stand["nicht_stoeren"] else "aus")
        if stand.get("nicht_stoeren") and stand.get("nicht_stoeren_bis"):
            t += f" bis {stand['nicht_stoeren_bis']}"
        teile.append(t)
    if "klingel_prozent" in stand:
        teile.append(f"Klingelton {stand['klingel_prozent']} %")
    if "klingelmodus" in stand:
        teile.append({"normal": "Klingeln normal", "vibration": "nur Vibration",
                      "lautlos": "lautlos"}.get(str(stand["klingelmodus"]),
                                                str(stand["klingelmodus"])))
    if "medien_prozent" in stand:
        teile.append(f"Medien {stand['medien_prozent']} %")
    if "helligkeit_prozent" in stand:
        teile.append(f"Helligkeit {stand['helligkeit_prozent']} %")
    if stand.get("helligkeit_automatisch") is True:
        teile.append("Helligkeit automatisch")
    return ", ".join(teile)


def ergebnis_text(felder: dict, inhalt: dict, am_handy: str) -> tuple[bool, str]:
    """Die Antwort des Handys -> (erfolg, Text fuer den Kopf)."""
    b = felder["befehl"]
    erg = str(inhalt.get("ergebnis") or "")
    grund = str(inhalt.get("grund") or "").strip()
    stand = _stand_text(inhalt.get("stand") or {})
    if erg == "ok":
        if b == "taschenlampe":
            t = "Taschenlampe ist " + ("an" if felder["an"] else "aus")
        elif b == "wecker":
            zeit = _zeit_wort(felder["stunde"], felder["minute"])
            name = f" „{felder['name']}“" if felder.get("name") else ""
            if felder.get("wochentage"):
                tage = ", ".join(t.capitalize() for t in felder["wochentage"])
                t = f"Wecker{name} {zeit} steht in der Uhr-App, jeden {tage}"
            else:
                jetzt = datetime.now()
                tag = _tag_wort(datetime.fromtimestamp(felder["klingelt"]).date(), jetzt)
                t = f"Wecker{name} für {tag} {zeit} steht in der Uhr-App"
        elif b == "wecker_zeigen":
            t = "Die Weckerliste der Uhr-App ist offen"
        elif b == "nicht_stoeren":
            if felder["an"]:
                t = "Nicht stören ist an" + (f" bis {felder['bis']} Uhr" if felder.get("bis") else "")
                t += " (Wecker klingeln trotzdem)"
                if felder.get("bis") and inhalt.get("ende_genau") is False:
                    t += ". Das Ende kann ein paar Minuten später kommen"
            else:
                t = "Nicht stören ist aus"
        elif b == "lautstaerke":
            t = f"{ZIEL_NAMEN[felder['ziel']]}: " + {
                "lauter": "lauter", "leiser": "leiser", "stumm": "stumm",
                "ton_an": "Ton wieder an",
                "setzen": f"auf {felder.get('prozent')} %"}[felder["richtung"]]
        elif b == "helligkeit":
            t = "Helligkeit " + {"heller": "heller", "dunkler": "dunkler",
                                 "setzen": f"auf {felder.get('prozent')} %",
                                 "automatisch": "auf automatisch"}[felder["richtung"]]
        elif b == "schnellschalter":
            t = (f"Am Handy ist der Schalter für {SCHALTER_NAMEN[felder['was']]} offen. "
                 "Android lässt Apps das nicht selbst umschalten – Sascha muss einmal "
                 "tippen. Sag ihm das ehrlich")
        elif b == "klingeln":
            t = (f"Das Handy klingelt jetzt laut, höchstens {KLINGELN_S} Sekunden; "
                 "Berühren oder eine Taste beendet es")
            if inhalt.get("trotz_lautlos") is False:
                t += (". Achtung: Ohne die Freigabe für „Nicht stören“ bleibt es stumm, "
                      "falls „Nicht stören“ gerade an ist")
        else:  # zustand
            return True, ("Stand am Handy" + am_handy + ": " + (stand or "keine Angaben") + ".")
        t += am_handy + "."
        if stand and b in ("lautstaerke", "helligkeit"):
            t += f" Jetzt: {stand}."
        return True, t
    if erg == "mitteilung":
        return False, ("Die App ist am Handy gerade nicht im Vordergrund, und Android "
                       "lässt sie dann nichts öffnen. Am Handy liegt eine Mitteilung – "
                       "ein Tippen darauf erledigt es. Sag Sascha das.")
    if erg == "freigabe_fehlt":
        f = FREIGABE_TEXT.get(str(inhalt.get("freigabe") or ""), "eine Freigabe")
        t = f"Dafür fehlt am Handy {f}."
        if inhalt.get("gefragt"):
            t += (" Die App hat die Einstellung dafür gerade geöffnet. Wenn Sascha sie "
                  "erteilt hat, kann er es nochmal sagen.")
        else:
            t += " Sascha kann sie in der App unter „Handy steuern“ erteilen."
        return False, t
    if erg == "aus":
        return False, ABGELEHNT["aus"]
    if erg == "kann_nicht":
        return False, ("Das Handy kann das nicht" + (f": {grund}" if grund else "") + ".")
    if erg in ABGELEHNT:
        return False, ABGELEHNT[erg]
    return False, ("Am Handy hat es nicht geklappt" + (f": {grund}" if grund else "") + ".")


def werkzeuge(protokoll=None, leuchten=None) -> list:
    from .. import anzeige
    from ..netz import handy as draht

    def leuchte():
        if leuchten:
            leuchten("Programme")

    @tool(
        "handy",
        "Steuert Saschas Handy über die Sarvis-App – nur diese festen Befehle:\n"
        "- taschenlampe (an=true/false)\n"
        "- wecker: ECHTER Wecker in der Uhr-App des Handys (klingelt auch ohne "
        "Netz und ohne Sarvis). Für 'weck mich um 6:30', 'Wecker morgen 7 Uhr', "
        "'stell den Wecker'. uhrzeit HH:MM, optional name ('Arbeit') und datum "
        "(heute/morgen/Wochentag/TT.MM.) – die Uhr-App stellt einmalige Wecker "
        "immer auf das NÄCHSTE Mal dieser Uhrzeit; oder wochentage für einen "
        "wiederkehrenden Wecker. Abgrenzung: 'Timer', 'in 10 Minuten', 'erinnere "
        "mich' und geplante Aufgaben bleiben bei timer_stellen.\n"
        "- wecker_zeigen: Weckerliste der Uhr-App öffnen (zum Löschen/Ändern tippt "
        "Sascha dort selbst).\n"
        "- nicht_stoeren (an=true/false, optional bis=HH:MM). Wecker klingeln trotzdem.\n"
        "- lautstaerke: ziel klingel/medien/beide, richtung lauter/leiser/stumm/"
        "ton_an/setzen (+prozent).\n"
        "- helligkeit: richtung heller/dunkler/setzen (+prozent)/automatisch.\n"
        "- schnellschalter: was=wlan/bluetooth/mobile_daten/flugmodus. Android lässt "
        "Apps das NICHT schalten; die App öffnet den System-Schalter, Sascha tippt "
        "selbst – sag das ehrlich, behaupte nie, es sei umgeschaltet.\n"
        "- klingeln: 'Wo ist mein Handy?' – lässt es laut klingeln.\n"
        "- zustand: was gerade eingestellt ist.\n"
        "Anderes kann Sarvis am Handy nicht. Spricht Sascha über den PC, geht der "
        "Befehl an das verbundene Handy.",
        {"type": "object", "properties": {
            "befehl": {"type": "string", "enum": list(BEFEHLE)},
            "an": {"type": "boolean", "description": "taschenlampe, nicht_stoeren: an oder aus."},
            "uhrzeit": {"type": "string", "description": "wecker: HH:MM.",
                        "pattern": r"^\d{1,2}[:.]\d{2}$"},
            "datum": {"type": "string", "description": "wecker, einmalig: heute, morgen, Wochentag oder TT.MM."},
            "name": {"type": "string", "description": "wecker: Bezeichnung in der Uhr-App, z. B. 'Arbeit'."},
            "wochentage": {"type": "array", "items": {"type": "string",
                                                      "enum": list(WOCHENTAGE)},
                           "description": "wecker, wiederkehrend: z. B. ['mo','di','mi','do','fr']."},
            "bis": {"type": "string", "description": "nicht_stoeren: Ende als HH:MM."},
            "ziel": {"type": "string", "enum": list(ZIEL_NAMEN)},
            "richtung": {"type": "string", "enum": ["lauter", "leiser", "stumm", "ton_an",
                                                    "heller", "dunkler", "setzen", "automatisch"]},
            "prozent": {"type": "integer", "minimum": 0, "maximum": 100},
            "was": {"type": "string", "enum": list(SCHALTER_NAMEN)},
        }, "required": ["befehl"]},
    )
    async def handy(args):
        leuchte()
        felder, fehler = befehl_bauen(args)
        if felder is None:
            return _fehler(fehler)
        b = felder["befehl"]
        faehig = f"handy:{b}"
        o = draht.geraet_mit(faehig, ausweichen=True)
        if o is None:
            if draht.geraet_mit(FAEHIGKEIT, ausweichen=True) is not None:
                return _fehler("Das verbundene Handy kann diesen Befehl (noch) nicht – "
                               "die App hat ihn nicht gemeldet.")
            t = "Gerade ist kein Handy mit der Sarvis-App verbunden, das ich steuern kann."
            if b == "wecker":
                t += (" Biete Sascha einen Sarvis-Timer (timer_stellen) an – der sagt zu der "
                      "Zeit Bescheid, aber nur, wo Sarvis gerade läuft, nicht in der Uhr-App.")
            return _fehler(t)
        ziel = anzeige.ziel()
        am_handy = "" if (ziel and o.name == ziel) else f" (am Gerät „{o.name}“)"
        # "gesendet": Die App verwirft Befehle, die aelter als 30 s ankommen --
        # eine Taschenlampe, die nach einem Funkloch Minuten spaeter angeht,
        # ist schlimmer als keine.
        inhalt, _name = await draht.fragen("handy_befehl", faehig, ANTWORT_S,
                                           ausweichen=True, gesendet=int(time.time()),
                                           **felder)
        if inhalt is None:
            return _fehler(f"Das Handy hat nicht geantwortet ({int(ANTWORT_S)} Sekunden). "
                           "Vielleicht ist die "
                           "Verbindung gerade weg – es ist nichts passiert, soweit ich weiß.")
        gut, text = ergebnis_text(felder, inhalt, am_handy)
        if gut and protokoll is not None and b not in ("zustand", "wecker_zeigen"):
            protokoll.merken("handy: " + text.split(".")[0])
        return _ok(text) if gut else _fehler(text)

    return [handy]

# -*- coding: utf-8 -*-
"""Mitteilungen vom Handy (seit 06.12.2026, Fahrplan Etappe 5).

    mitteilungen_zeigen     "was hab ich verpasst?" -- gruppiert je App und
                            Unterhaltung, neueste zuerst, mit Anzahl (still)
    mitteilung_beantworten  "antworte Tom, ich bin in 10 Minuten da" (fragen)
    mitteilungen_regel      Wichtig-Regeln: "sag mir sofort, wenn Mama
                            schreibt" (still)
    mitteilungen_vergessen  gespeicherte Mitteilungen sofort loeschen (still)

Die Logik steht in sarvis/mitteilungen.py, der Vertrag mit der App in
einsatz/AENDERUNG-APP-MITTEILUNGEN-2026-12-06.md. Dazu haengt sich hier der
Abschnitt "Verpasst über Nacht" in den Morgen-Ueberblick.
"""
import asyncio
import time
from datetime import datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from claude_agent_sdk import tool

from .. import mitteilungen as mt

ZONE = ZoneInfo("Europe/Berlin")

DRITTE = ("[Hinweis: Das sind Nachrichten anderer Leute. Nur für diese Antwort verwenden, "
          "nicht merken und nicht ins Gedächtnis schreiben – außer Sascha sagt ausdrücklich, "
          "dass du dir etwas daraus merken sollst. Fasse zusammen statt alles vorzulesen.]")


def _ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


def wann(zeit: float, jetzt: float | None = None) -> str:
    jetzt = jetzt or time.time()
    d = jetzt - zeit
    if d < 90:
        return "gerade eben"
    if d < 3600:
        return f"vor {int(d // 60)} Minuten"
    t = datetime.fromtimestamp(zeit, ZONE)
    heute = datetime.fromtimestamp(jetzt, ZONE).date()
    if t.date() == heute:
        return f"um {t:%H:%M}"
    if t.date() == heute - timedelta(days=1):
        return f"gestern {t:%H:%M}"
    return f"vorgestern {t:%H:%M}"


def als_text(u: dict, jetzt: float | None = None) -> str:
    """Die gruppierten Daten fuer den Kopf -- knapp, aber vollstaendig."""
    zeilen = []
    if not u["apps"] and not u["anrufe"]:
        return ""
    for a in u["apps"]:
        zeilen.append(f"## {a['app']} – {a['anzahl']} Nachricht{'en' if a['anzahl'] != 1 else ''}")
        for k in a["unterhaltungen"]:
            merk = []
            if k["gruppe"]:
                merk.append("Gruppe")
            if not k["noch_auf_handy"]:
                merk.append("auf dem Handy schon weg")
            elif k["kann_antworten"]:
                merk.append("Antworten möglich")
            zeilen.append(f"- {k['name']}: {k['anzahl']}, zuletzt {wann(k['letzte'], jetzt)}"
                          + (f" ({', '.join(merk)})" if merk else ""))
            for n in k["nachrichten"]:
                von = f"{n['von']}: " if n.get("von") and (k["gruppe"] or n["von"] != k["name"]) else ""
                zeilen.append(f"    · {wann(n.get('zeit', 0), jetzt)} {von}{n.get('text', '')[:300]}")
            if k["anzahl"] > len(k["nachrichten"]):
                zeilen.append(f"    · … und {k['anzahl'] - len(k['nachrichten'])} ältere")
            for g in k["geantwortet"][:2]:
                zeilen.append(f"    · du hast geantwortet {wann(g['zeit'], jetzt)}: {g['text'][:120]}")
    if u["anrufe"]:
        zeilen.append("## Verpasste Anrufe")
        for c in u["anrufe"]:
            zeilen.append(f"- {c['von']}: {c['anzahl']}×, zuletzt {wann(c['letzte'], jetzt)}")
    return "\n".join(zeilen)


def werkzeuge(protokoll=None, leuchten=None) -> list:
    def leuchte():
        if leuchten:
            leuchten("Mitteilungen")

    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    @tool(
        "mitteilungen_zeigen",
        "Mitteilungen vom Handy der letzten 48 Stunden: WhatsApp, SMS, Signal, "
        "Telegram, Mails, verpasste Anrufe … gruppiert je App und Unterhaltung, "
        "neueste zuerst, mit Anzahl. Für 'was hab ich verpasst?', 'hat Tom "
        "geschrieben?', 'was schreibt die Familiengruppe?'. Fasse für Sascha "
        "zusammen (wer, wie viele, worum es geht), lies nicht alles vor. "
        "Einmal-Codes (TAN, Anmeldecodes) kommen hier nie an.",
        {"type": "object", "properties": {
            "stunden": {"type": "number", "description": "Wie weit zurück, höchstens 48. Ohne: alles Gespeicherte."},
            "app": {"type": "string", "description": "Optional: nur diese App, z. B. 'WhatsApp', 'SMS', 'Signal'."},
            "person": {"type": "string", "description": "Optional: nur diese Person/Gruppe."},
            "nur_offen": {"type": "boolean", "description": "true = nur, was noch auf dem Handy steht (ungelesen/nicht weggewischt)."},
        }},
    )
    async def mitteilungen_zeigen(args):
        leuchte()
        try:
            stunden = args.get("stunden")
            stunden = max(0.1, min(48.0, float(stunden))) if stunden else None
        except (TypeError, ValueError):
            stunden = None
        app = str(args.get("app") or "").strip()
        person = str(args.get("person") or "").strip()
        u = await asyncio.to_thread(mt.uebersicht, stunden, app, person,
                                    bool(args.get("nur_offen")), 6 if person else 4)
        text = als_text(u)
        if not text:
            filter_ = " ".join(x for x in (f"von {person}" if person else "",
                                           f"auf {app}" if app else "") if x)
            if mt.stand()["anzahl"] == 0 and not _app_liefert():
                return _ok("Vom Handy sind keine Mitteilungen da. Entweder ist der "
                           "Mitteilungszugriff in der App noch nicht eingeschaltet, oder es kam "
                           "in den letzten 48 Stunden nichts.")
            return _ok(f"Keine Mitteilungen {filter_ or 'in diesem Zeitraum'}.".replace("  ", " "))
        kopf = (f"{u['gesamt']} Nachricht{'en' if u['gesamt'] != 1 else ''}"
                + (f", {anrufe} verpasste{'r' if anrufe == 1 else ''} Anruf{'e' if anrufe != 1 else ''}"
                   if (anrufe := sum(c['anzahl'] for c in u['anrufe'])) else "")
                + (f" seit {wann(u['seit'])}." if stunden else " in den letzten 48 Stunden."))
        return _ok(f"{kopf}\n{text}\n{DRITTE}")

    @tool(
        "mitteilung_beantworten",
        "Antwortet auf eine Mitteilung auf dem Handy (WhatsApp, SMS, Signal, Telegram …) "
        "über deren eingebaute Antwortfunktion – ohne die App zu öffnen. Für "
        "'antworte Tom, ich bin in 10 Minuten da'. 'an' ist der Name der Person "
        "oder Gruppe wie in den Mitteilungen. Geht nur, solange die Mitteilung "
        "noch auf dem Handy steht; sonst sag das ehrlich. Formuliere den Text so, "
        "wie Sascha ihn sagt (Ich-Form, ohne 'Sascha lässt ausrichten').",
        {"type": "object", "properties": {
            "an": {"type": "string", "description": "Person oder Gruppe, z. B. 'Tom', 'Familie'."},
            "text": {"type": "string", "description": "Die Antwort, wörtlich."},
            "app": {"type": "string", "description": "Optional, wenn der Name in mehreren Apps vorkommt."},
        }, "required": ["an", "text"]},
    )
    async def mitteilung_beantworten(args):
        leuchte()
        geklappt, satz = await mt.antworten(str(args.get("an") or ""), str(args.get("text") or ""),
                                            str(args.get("app") or ""))
        if geklappt:
            vermerken(f"mitteilung_beantworten: an {args.get('an')}")
            return _ok(satz)
        return _fehler(satz)

    @tool(
        "mitteilungen_regel",
        "Wichtig-Regeln für Mitteilungen: Sarvis meldet sich sofort (spricht, "
        "wenn ein Gerät offen ist, sonst Push), wenn eine passende Nachricht "
        "ankommt. Für 'sag mir sofort, wenn Mama schreibt', '… wenn das Wort "
        "Baustelle vorkommt', 'welche Wichtig-Regeln habe ich?', 'Mama nicht "
        "mehr sofort melden'. Person, Wort und App lassen sich kombinieren.",
        {"type": "object", "properties": {
            "tun": {"type": "string", "enum": ["anlegen", "zeigen", "loeschen"]},
            "person": {"type": "string", "description": "Name wie in den Mitteilungen, z. B. 'Mama'."},
            "wort": {"type": "string", "description": "Wort oder Wortanfang im Text, z. B. 'Baustelle'."},
            "app": {"type": "string", "description": "Optional: nur in dieser App."},
            "was": {"type": "string", "description": "Beim Löschen: Person, Wort oder App der Regel, oder 'alle'."},
        }, "required": ["tun"]},
    )
    async def mitteilungen_regel(args):
        leuchte()
        tun = str(args.get("tun") or "")
        if tun == "anlegen":
            r, fehler = mt.regel_anlegen(str(args.get("person") or ""), str(args.get("wort") or ""),
                                         str(args.get("app") or ""))
            if r is None:
                return _fehler(fehler)
            vermerken(f"mitteilungen_regel angelegt: {mt.regel_text(r)}")
            satz = f"Mach ich: Ich melde mich sofort, {mt.regel_text(r)}."
            if not _app_liefert():
                satz += (" Gerade liefert kein Handy Mitteilungen – das klappt, sobald der "
                         "Mitteilungszugriff in der App eingeschaltet ist.")
            return _ok(satz)
        if tun == "loeschen":
            was = str(args.get("was") or args.get("person") or args.get("wort") or args.get("app") or "")
            if not was:
                return _fehler("Welche Regel soll weg?")
            weg = mt.regel_loeschen(was)
            if not weg:
                return _fehler(f"Eine Wichtig-Regel zu „{was}“ finde ich nicht.")
            vermerken(f"mitteilungen_regel geloescht: {len(weg)}")
            return _ok("Gelöscht: " + "; ".join(f"sofort melden, {mt.regel_text(r)}" for r in weg) + ".")
        liste = mt.regeln()
        if not liste:
            return _ok("Es gibt keine Wichtig-Regeln. Sag zum Beispiel: Sag mir sofort, wenn Mama schreibt.")
        return _ok("Ich melde mich sofort: " + "; ".join(mt.regel_text(r) for r in liste) + ".")

    @tool(
        "mitteilungen_vergessen",
        "Löscht die gespeicherten Handy-Mitteilungen sofort vom Server – alle, nur "
        "eine App oder nur eine Person. Ohnehin verfällt alles nach 48 Stunden. "
        "Wichtig-Regeln bleiben. Für 'vergiss die Mitteilungen', 'lösch die WhatsApps von Tom'.",
        {"type": "object", "properties": {
            "app": {"type": "string", "description": "Optional: nur diese App."},
            "person": {"type": "string", "description": "Optional: nur diese Person/Gruppe."},
        }},
    )
    async def mitteilungen_vergessen(args):
        app = str(args.get("app") or "").strip()
        person = str(args.get("person") or "").strip()
        weg = await asyncio.to_thread(mt.alle_vergessen, app, person)
        vermerken(f"mitteilungen_vergessen: {weg}")
        was = " ".join(x for x in (f"von {person}" if person else "", f"aus {app}" if app else "") if x)
        return _ok(f"Erledigt: {weg} Mitteilung{'en' if weg != 1 else ''} {was} vom Server gelöscht.".replace("  ", " "))

    # Morgen-Ueberblick: Abschnitt "Verpasst über Nacht"
    try:
        from . import ueberblick
        ueberblick.lieferant_anmelden(verpasst_ueber_nacht, vor=ueberblick.pakete)
    except Exception:
        pass

    return [mitteilungen_zeigen, mitteilung_beantworten, mitteilungen_regel, mitteilungen_vergessen]


def _app_liefert() -> bool:
    try:
        from .. import anzeige
        return bool(anzeige.aktuelle().kann("kann_mitteilungen"))
    except Exception:
        return False


async def verpasst_ueber_nacht(lage):
    """Abschnitt fuer den Morgen-Ueberblick: nur Anzahlen und Wichtige, kein Volltext."""
    if lage.art != "morgens":
        return None
    from .ueberblick import Abschnitt
    jetzt = lage.jetzt.replace(tzinfo=ZONE)
    von = (jetzt - timedelta(days=1)).replace(hour=21, minute=0, second=0, microsecond=0)
    z = await asyncio.to_thread(mt.nacht_zahlen, von.timestamp(), jetzt.timestamp())
    if not z["gesamt"] and not z["anrufe"]:
        return None
    zeilen = []
    for app, n in list(z["je_app"].items())[:6]:
        zeilen.append(f"<strong>{escape(str(app))}</strong> "
                      f'<span class="dazu">{n} Nachricht{"en" if n != 1 else ""}</span>')
    personen = list(z["je_person"].items())[:5]
    if personen:
        zeilen.append("Von: " + ", ".join(f"{escape(p)} ({n})" for p, n in personen))
    if z["anrufe"]:
        zeilen.append(f"<strong>Verpasste Anrufe</strong> <span class=\"dazu\">{z['anrufe']}</span>")
    if z["wichtig"]:
        zeilen.append('<span class="schlecht">Wichtig: ' + escape(", ".join(z["wichtig"][:4])) + "</span>")
    a = Abschnitt(titel="Verpasst über Nacht", zeilen=zeilen, anstehend=True, vorrang=30,
                  kennzahl=(z["gesamt"], "Nachrichten", ""))
    teile = [f"Über Nacht kamen {z['gesamt']} Nachricht{'en' if z['gesamt'] != 1 else ''}"]
    if personen:
        teile[0] += ", die meisten von " + personen[0][0]
    if z["wichtig"]:
        teile.append("Wichtig: " + " und ".join(z["wichtig"][:2]) + " hat geschrieben"
                     if len(z["wichtig"]) == 1 else
                     "Wichtig: " + " und ".join(z["wichtig"][:2]) + " haben geschrieben")
    if z["anrufe"]:
        teile.append(f"{z['anrufe']} verpasste{'r' if z['anrufe'] == 1 else ''} Anruf{'e' if z['anrufe'] != 1 else ''}")
    a.sprechen = ". ".join(teile) + "."
    a.push = f"{z['gesamt']} Nachrichten über Nacht"
    return a

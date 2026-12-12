"""Morgen- und Abend-Überblick (Etappe 1 des Fahrplans, 06.12.2026).

Sarvis meldet sich zu festen Zeiten von selbst mit einem Blatt zum
Nachlesen und einer Web-Push-Mitteilung. Gesprochen wird NICHT von
selbst -- um 5:00 Uhr soll niemand geweckt werden. Ein kurzer Sprechtext
(hoechstens etwa 30 Sekunden) wird mitgeliefert und erst vorgelesen, wenn
Sascha danach fragt ("lies mir den Überblick vor") oder in der App auf
"Vorlesen" tippt.

ZEITPLAN (Saschas Entscheidung vom 06.12.2026)

    Mo-Fr  morgens 5:00, abends 22:00
    Sa+So  morgens 8:00, abends 1:00 nachts

Ein Abend vor 12 Uhr Mittag liegt nach Mitternacht: Der Abend-Überblick
vom Samstag kommt am Sonntag um 1:00, der vom Sonntag am Montag um 1:00.
Er gehoert trotzdem zu dem Tag, an dem er "Abend" ist, und schaut auf den
Tag danach -- also am Sonntag um 1:00 auf den Sonntag.

Gerechnet wird auf der Wanduhr in Europe/Berlin. Die Einstellungen liegen
unter DATEN/ueberblick.json und sind per Sprache aenderbar
(ueberblick_einstellen).

WARUM EIN EIGENER TAKT UND NICHT DER WECKER

Der Wecker (zeit.py) kennt "taeglich", "woechentlich", "monatlich" -- aber
keine Zeit je Wochentag, und seine geplanten Aufgaben laufen als Zug durch
das Modell. Der Überblick soll aber ohne Modellaufruf entstehen (schnell,
kostenlos, auch wenn der Kopf gerade nicht erreichbar ist) und nicht als
"Geplant 7" in Saschas Timerliste auftauchen. Darum eine kleine eigene
Schleife, die nur die naechste Zeit ausrechnet und bis dahin wartet.

WOHER DIE DATEN KOMMEN

Direkt aus den Modulen der Werkzeuge, ohne Modell: Kalender (Google +
Outlook), Wetter (DWD ueber Bright Sky), Archiv (Fristen, neue Briefe),
Finanzen (Kontostand, groessere Abbuchungen), Google Tasks (Aufgaben,
Merkzettel), Werkraum und Hintergrundauftraege. Jede Quelle laeuft fuer
sich mit eigener Zeitgrenze; faellt eine aus, fehlt nur ihr Abschnitt.

EINHAENGEN

Weitere Abschnitte (Pakete, spaeter Geburtstage, Schlaf, verpasste
Nachrichten) kommen ueber lieferant_anmelden() dazu. Die Pakete liefert
das Modul werkzeuge/pakete.py mit ueberblick_zeilen(morgen) -- fehlt es,
fehlt nur der Abschnitt.
"""
import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from html import escape
from zoneinfo import ZoneInfo

from claude_agent_sdk import tool

from .. import config

log = logging.getLogger("sarvis.ueberblick")

ZONE = ZoneInfo("Europe/Berlin")
EINSTELLUNGEN = config.DATEN / "ueberblick.json"
# Der zuletzt erzeugte Überblick (Titel, Blatt, Sprechtext) und welche
# Termine schon geliefert sind -- damit ein Neustart nichts doppelt schickt.
ZUSTAND = config.DATEN / "ueberblick_zustand.json"

TAGE = ["mo", "di", "mi", "do", "fr", "sa", "so"]
TAGNAMEN = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag",
            "Samstag", "Sonntag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
          "August", "September", "Oktober", "November", "Dezember"]

VORGABE_ZEITEN = {
    **{t: {"morgens": "05:00", "abends": "22:00"} for t in TAGE[:5]},
    **{t: {"morgens": "08:00", "abends": "01:00"} for t in TAGE[5:]},
}
VORGABE = {"an": True, "zeiten": VORGABE_ZEITEN, "auffaellig_ab": 100}

# Ein verpasster Termin (Dienst lief gerade nicht) wird bis so lange danach
# noch nachgeliefert. Spaeter ist es kein Morgen-Überblick mehr.
NACHHOLEN_MIN = 90
# Wie lange eine einzelne Quelle haben darf.
QUELLE_SEK = 25.0
# Sprechtext: rund 30 Sekunden bei ruhigem Tempo.
SPRECH_MAX = 430

TAGE_GRUPPEN = {
    "alle": TAGE, "werktags": TAGE[:5], "wochenende": TAGE[5:],
    **{t: [t] for t in TAGE},
}

_werkstatt = None          # von werkzeuge() gesetzt -- fuer laufende Auftraege


# --- Einstellungen ----------------------------------------------------------

def _json_lesen(pfad, vorgabe):
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vorgabe


def _json_schreiben(pfad, daten) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_suffix(".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, pfad)


def einstellungen() -> dict:
    roh = _json_lesen(EINSTELLUNGEN, {})
    e = {"an": bool(roh.get("an", True)),
         "auffaellig_ab": roh.get("auffaellig_ab", VORGABE["auffaellig_ab"]),
         "zeiten": {}}
    zeiten = roh.get("zeiten") or {}
    for t in TAGE:
        z = zeiten.get(t) or {}
        e["zeiten"][t] = {
            art: (z[art] if art in z else VORGABE_ZEITEN[t][art])
            for art in ("morgens", "abends")}
    return e


def _uhrzeit(text) -> tuple[int, int] | None:
    """'6' / '6:30' / '06.30' / '22 Uhr' -> (6, 30). Sonst None."""
    m = re.match(r"^\s*(\d{1,2})(?:[:.](\d{2}))?\s*(?:uhr)?\s*$",
                 str(text or ""), re.IGNORECASE)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if h == 24 and mi == 0:
        h = 0
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return h, mi


def _passt(art: str, h: int) -> bool:
    """Morgens zwischen 3 und 13 Uhr; abends ab 15 Uhr oder bis 3:59 nachts."""
    if art == "morgens":
        return 3 <= h <= 13
    return h >= 15 or h <= 3


# --- Zeitplan -----------------------------------------------------------------

def _termine_um(tag: date, e: dict) -> list[tuple[datetime, str, date]]:
    """Die (hoechstens zwei) Termine, die zum logischen Tag `tag` gehoeren."""
    raus = []
    z = e["zeiten"][TAGE[tag.weekday()]]
    for art in ("morgens", "abends"):
        hm = _uhrzeit(z.get(art)) if z.get(art) else None
        if hm is None:
            continue
        wann = datetime(tag.year, tag.month, tag.day, hm[0], hm[1])
        if art == "abends" and hm[0] < 12:
            wann += timedelta(days=1)          # nach Mitternacht
        raus.append((wann, art, tag))
    return raus


def naechster(jetzt: datetime, e: dict | None = None):
    """(Zeitpunkt, art, logischer_tag) des naechsten Überblicks -- oder None.

    jetzt: Wanduhr ohne Zeitzone (Europe/Berlin).
    """
    e = e or einstellungen()
    if not e["an"]:
        return None
    kandidaten = []
    for d in range(-1, 9):
        kandidaten += _termine_um(jetzt.date() + timedelta(days=d), e)
    spaeter = [k for k in kandidaten if k[0] > jetzt]
    return min(spaeter, key=lambda k: k[0]) if spaeter else None


def letzter_faelliger(jetzt: datetime, e: dict | None = None):
    """Der juengste Termin, der schon vorbei ist (fuers Nachholen)."""
    e = e or einstellungen()
    if not e["an"]:
        return None
    kandidaten = []
    for d in range(-2, 1):
        kandidaten += _termine_um(jetzt.date() + timedelta(days=d), e)
    frueher = [k for k in kandidaten if k[0] <= jetzt]
    return max(frueher, key=lambda k: k[0]) if frueher else None


def _schluessel(art: str, tag: date) -> str:
    return f"{tag.isoformat()}-{art}"


def plan_text(e: dict | None = None) -> str:
    """Der Zeitplan in Klartext -- fuer Sascha, ohne Interna."""
    e = e or einstellungen()
    if not e["an"]:
        return "Der Überblick ist ganz ausgeschaltet."

    def zeit(t, art):
        z = e["zeiten"][t].get(art)
        if not z:
            return "keiner"
        h, m = _uhrzeit(z)
        s = f"{h}:{m:02d} Uhr"
        if art == "abends" and h < 12:
            s += " nachts"
        return s

    gruppen = []
    for name, tage in (("Montag bis Freitag", TAGE[:5]),
                       ("Samstag und Sonntag", TAGE[5:])):
        einzeln = {(zeit(t, "morgens"), zeit(t, "abends")) for t in tage}
        if len(einzeln) == 1:
            m, a = einzeln.pop()
            gruppen.append(f"{name}: morgens {m}, abends {a}")
        else:
            for t in tage:
                gruppen.append(f"{TAGNAMEN[TAGE.index(t)]}: morgens "
                               f"{zeit(t, 'morgens')}, abends {zeit(t, 'abends')}")
    return ". ".join(gruppen) + "."


# --- Abschnitte ----------------------------------------------------------------

@dataclass
class Abschnitt:
    titel: str                       # Ueberschrift auf dem Blatt
    zeilen: list = field(default_factory=list)   # (html) Zeilen
    sprechen: str = ""               # ein kurzer Satz, "" = nichts zu sagen
    anstehend: bool = False          # steht wirklich etwas an?
    vorrang: int = 50                # kleiner = wichtiger (fuers Kuerzen)
    kennzahl: tuple | None = None    # (wert, etikett, dazu)
    hinweis: str = ""                # klein darunter
    push: str = ""                   # Stichwort fuer die Mitteilung
    immer: bool = False              # Satz + Block auch, wenn sonst nichts ansteht (Schlaf)


@dataclass
class Lage:
    art: str          # "morgens" oder "abends"
    tag: date         # der Tag, um den es geht (abends: morgen)
    jetzt: datetime   # Wanduhr Europe/Berlin, ohne Zeitzone


def _e(text) -> str:
    return escape(str(text or ""))


def _wann_text(lage: Lage) -> str:
    """'heute' / 'morgen' -- aus Sicht des Sprechens."""
    return "heute" if lage.tag == lage.jetzt.date() else "morgen"


def _uhr(d: datetime) -> str:
    return f"{d.hour}:{d.minute:02d}"


# Termine ---------------------------------------------------------------------

async def _termine_google(von: datetime, bis: datetime) -> list[dict]:
    from . import google
    if not google.bereit():
        return []
    dienst = await google._hole("calendar", "v3")
    if dienst is None:
        return []
    antwort = await asyncio.to_thread(
        lambda: dienst.events().list(
            calendarId="primary", timeMin=von.isoformat(),
            timeMax=bis.isoformat(), singleEvents=True, orderBy="startTime",
            maxResults=google.TERMINE_GRENZE).execute())
    raus = []
    for ev in antwort.get("items", []):
        if ev.get("status") == "cancelled":
            continue
        s = ev.get("start") or {}
        if s.get("dateTime"):
            beginn = datetime.fromisoformat(
                s["dateTime"].replace("Z", "+00:00")).astimezone(ZONE)
            ganz = False
        else:
            beginn = datetime.fromisoformat(s.get("date")).replace(tzinfo=ZONE)
            ganz = True
        raus.append({"beginn": beginn.replace(tzinfo=None), "ganz": ganz,
                     "titel": ev.get("summary") or "(ohne Titel)",
                     "ort": ev.get("location") or ""})
    return raus


async def _termine_outlook(von: datetime, bis: datetime) -> list[dict]:
    from . import microsoft
    if not microsoft.bereit():
        return []
    daten = await microsoft._graph("GET", "/me/calendarView", params={
        "startDateTime": von.isoformat(), "endDateTime": bis.isoformat(),
        "$orderby": "start/dateTime", "$top": 50,
        "$select": "subject,start,location,isAllDay,isCancelled"},
        kopf={"Prefer": 'outlook.timezone="Europe/Berlin"'})
    raus = []
    for t in daten.get("value") or []:
        if t.get("isCancelled"):
            continue
        try:
            beginn = datetime.fromisoformat(t["start"]["dateTime"][:19])
        except (KeyError, ValueError, TypeError):
            continue
        raus.append({"beginn": beginn, "ganz": bool(t.get("isAllDay")),
                     "titel": t.get("subject") or "(ohne Titel)",
                     "ort": (t.get("location") or {}).get("displayName") or ""})
    return raus


async def termine(lage: Lage) -> Abschnitt | None:
    von = datetime(lage.tag.year, lage.tag.month, lage.tag.day, tzinfo=ZONE)
    bis = von + timedelta(days=1)
    ergebnisse = await asyncio.gather(_termine_google(von, bis),
                                      _termine_outlook(von, bis),
                                      return_exceptions=True)
    liste, ausfall = [], []
    for name, erg in zip(("Google", "Outlook"), ergebnisse):
        if isinstance(erg, Exception):
            log.warning("Überblick: %s-Kalender ging nicht: %s", name, erg)
            ausfall.append(name)
        else:
            liste += erg
    if len(ausfall) == 2:
        return None
    # Doppelt eingetragene (in beiden Kalendern) nur einmal.
    gesehen, termine_ = set(), []
    for t in sorted(liste, key=lambda t: (not t["ganz"], t["beginn"])):
        schl = (t["titel"].casefold().strip(), t["ganz"] or t["beginn"])
        if schl in gesehen:
            continue
        gesehen.add(schl)
        termine_.append(t)
    wann = _wann_text(lage)
    a = Abschnitt(titel="Termine heute" if wann == "heute" else "Termine morgen",
                  vorrang=10)
    if ausfall:
        a.hinweis = f"Der {ausfall[0]}-Kalender war gerade nicht erreichbar."
    if not termine_:
        a.kennzahl = ("keine", "Termine", "")
        return a
    a.anstehend = True
    for t in termine_:
        zeit = "ganztägig" if t["ganz"] else _uhr(t["beginn"])
        a.zeilen.append(f"<strong>{_e(zeit)}</strong> {_e(t['titel'])}"
                        + (f' <span class="dazu">— {_e(t["ort"])}</span>'
                           if t["ort"] else ""))
    mit_zeit = [t for t in termine_ if not t["ganz"]]
    erster = mit_zeit[0] if mit_zeit else termine_[0]
    n = len(termine_)
    zeit_erster = "" if erster["ganz"] else f" um {_uhr(erster['beginn'])}"
    if n == 1:
        a.sprechen = f"{wann.capitalize()} hast du einen Termin: {erster['titel']}{zeit_erster}."
    else:
        a.sprechen = (f"{wann.capitalize()} stehen {n} Termine an, der erste: "
                      f"{erster['titel']}{zeit_erster}.")
    a.kennzahl = (str(n), "Termin" if n == 1 else "Termine",
                  f"erster {_uhr(erster['beginn'])}" if not erster["ganz"] else "")
    a.push = (f"{n} Termin{'e' if n > 1 else ''}"
              + (f", erster {_uhr(erster['beginn'])}" if not erster["ganz"] else ""))
    return a


# Wetter ----------------------------------------------------------------------

async def wetter(lage: Lage) -> Abschnitt | None:
    from . import wetter as w
    tag = datetime(lage.tag.year, lage.tag.month, lage.tag.day)
    # Der Tag, an dem man draussen ist: 6 bis 22 Uhr.
    von, bis = tag.replace(hour=6), tag.replace(hour=22)
    stunden = await asyncio.to_thread(w._stunden_holen, w.HEIMAT_LAT,
                                      w.HEIMAT_LON, von, bis)
    if stunden is None:
        return None
    satz = w._satz_ueber(stunden)
    if not satz:
        return None
    wann = _wann_text(lage)
    a = Abschnitt(titel="Wetter " + wann, vorrang=20)
    a.zeilen.append(_e(w._gross(satz)) + ".")
    temps = [h["temperature"] for h in stunden if h.get("temperature") is not None]
    if temps:
        tief, hoch = w._zahl(min(temps)), w._zahl(max(temps))
        spanne = tief if tief == hoch else f"{tief} bis {hoch}"
        a.kennzahl = (spanne.replace("-", "−") + " °C", f"Wetter {wann}", "")
    # "-1 Grad" liest die Stimme als Strich; "minus 1" ist eindeutig.
    a.sprechen = f"Das Wetter {wann}: " + re.sub(r"(?<![\w,])-(\d)", r"minus \1",
                                                 satz) + "."
    nass = any((h.get("precipitation") or 0) > 0.05 for h in stunden)
    if nass:
        a.push = "Regen"

    # Amtliche Warnungen, die den Tag beruehren.
    stand, d = await asyncio.to_thread(
        w._holen, f"{w.BRIGHTSKY}/alerts",
        {"lat": w.HEIMAT_LAT, "lon": w.HEIMAT_LON, "tz": w.ZEITZONE})
    if stand == 200:
        tag_anfang = tag.replace(tzinfo=ZONE)
        tag_ende = tag_anfang + timedelta(days=1)
        rang = {"extreme": 0, "severe": 1, "moderate": 2, "minor": 3}
        warnungen = []
        for al in sorted(d.get("alerts") or [],
                         key=lambda x: rang.get(x.get("severity"), 9)):
            try:
                beginn = datetime.fromisoformat(al["onset"])
                ende = datetime.fromisoformat(al["expires"])
            except (KeyError, TypeError, ValueError):
                continue
            if ende <= tag_anfang or beginn >= tag_ende:
                continue
            name = w._ereignis_name(al.get("event_de") or "")
            if not name or name in warnungen:
                continue
            warnungen.append(name)
            a.zeilen.append(f'<span class="schlecht">Warnung: {_e(name)}</span>'
                            f' <span class="dazu">{_e(_spanne(beginn, ende))}</span>')
        if warnungen:
            a.anstehend = True
            a.vorrang = 5
            a.sprechen = (f"Achtung, der Wetterdienst warnt vor "
                          f"{' und '.join(warnungen[:2])}. " + a.sprechen)
            a.push = "Wetterwarnung: " + warnungen[0]
    return a


def _spanne(beginn: datetime, ende: datetime) -> str:
    """'Mo 18 Uhr bis Di 10 Uhr' -- der Wochentag, sobald zwei Tage im Spiel sind."""
    b, e = beginn.astimezone(ZONE), ende.astimezone(ZONE)

    def uhr(d):
        return f"{d.hour} Uhr" if d.minute == 0 else f"{d.hour}:{d.minute:02d} Uhr"
    if b.date() == e.date():
        return f"{TAGNAMEN[b.weekday()][:2]} {uhr(b)} bis {uhr(e)}"
    return (f"{TAGNAMEN[b.weekday()][:2]} {uhr(b)} bis "
            f"{TAGNAMEN[e.weekday()][:2]} {uhr(e)}")


# Archiv ----------------------------------------------------------------------

async def archiv(lage: Lage) -> Abschnitt | None:
    if not config.archiv_schluessel():
        return None
    from . import archiv as ar
    kasten = ar._Archiv()
    namen = await kasten.namen()
    heute = lage.jetzt.date()
    # Morgens zwei Wochen voraus, abends nur, was bis uebermorgen drängt.
    bis = heute + timedelta(days=14 if lage.art == "morgens" else 2)
    gefunden = {}
    for feld in (ar.FELD_KUENDIGEN_BIS, ar.FELD_LAEUFT_BIS):
        abfrage = json.dumps([feld, "range", [heute.isoformat(), bis.isoformat()]])
        daten, fehler = await kasten.anfrage(
            "GET", "/documents/", params={"custom_field_query": abfrage,
                                          "page_size": 50})
        if fehler:
            raise RuntimeError(fehler)
        for d in daten.get("results", []):
            gefunden[d["id"]] = d
    fristen = []
    for d in gefunden.values():
        for f in d.get("custom_fields") or []:
            feld = namen["custom_fields"].get(f.get("field"))
            if feld in (ar.FELD_KUENDIGEN_BIS, ar.FELD_LAEUFT_BIS) and f.get("value"):
                try:
                    wann = date.fromisoformat(str(f["value"])[:10])
                except ValueError:
                    continue
                if heute <= wann <= bis:
                    fristen.append((wann, feld, d))
    fristen.sort(key=lambda x: x[0])

    neue = []
    if lage.art == "morgens":
        seit = (lage.jetzt - timedelta(hours=24)).replace(tzinfo=ZONE)
        daten, fehler = await kasten.anfrage(
            "GET", "/documents/", params={"added__gt": seit.isoformat(),
                                          "ordering": "-added", "page_size": 10})
        if not fehler:
            neue = daten.get("results", [])

    if not fristen and not neue:
        return None
    a = Abschnitt(titel="Briefe und Fristen", vorrang=15, anstehend=True)

    def absender(d):
        return namen["correspondents"].get(d.get("correspondent")) or ""

    for wann, feld, d in fristen:
        tage = (wann - heute).days
        rest = ("heute" if tage == 0 else "morgen" if tage == 1
                else f"in {tage} Tagen")
        was = "kündigen bis" if feld == ar.FELD_KUENDIGEN_BIS else "läuft aus am"
        a.zeilen.append(f"<strong>{_e(d.get('title') or 'Schreiben')}</strong>"
                        + (f" ({_e(absender(d))})" if absender(d) else "")
                        + f": {was} {wann:%d.%m.} "
                        f'<span class="{"schlecht" if tage <= 3 else "dazu"}">{rest}</span>')
    for d in neue:
        a.zeilen.append(f"Neu im Archiv: {_e(d.get('title') or 'Schreiben')}"
                        + (f" ({_e(absender(d))})" if absender(d) else ""))
    teile = []
    if fristen:
        wann, feld, d = fristen[0]
        tage = (wann - heute).days
        rest = "heute" if tage == 0 else "morgen" if tage == 1 else f"in {tage} Tagen"
        verb = "gekündigt werden" if feld == ar.FELD_KUENDIGEN_BIS else "ausläuft"
        if feld == ar.FELD_KUENDIGEN_BIS:
            erster = f"{d.get('title') or 'Ein Vertrag'} muss {rest} {verb}"
        else:
            erster = f"{d.get('title') or 'Ein Vertrag'} läuft {rest} aus"
        teile.append(erster + (f", dazu {len(fristen) - 1} weitere Frist"
                               f"{'en' if len(fristen) > 2 else ''}"
                               if len(fristen) > 1 else ""))
        a.push = f"{len(fristen)} Frist{'en' if len(fristen) > 1 else ''}"
    if neue:
        teile.append(f"{len(neue)} neue{'s' if len(neue) == 1 else ''} "
                     f"Schreiben im Archiv")
        a.push = a.push or f"{len(neue)} neue Post"
    a.sprechen = (". ".join(t[0].upper() + t[1:] for t in teile) + ".")
    return a


# Finanzen --------------------------------------------------------------------

def _euro(wert, mit_vorzeichen: bool = False) -> str:
    try:
        d = Decimal(str(wert))
    except (InvalidOperation, TypeError, ValueError):
        return str(wert)
    text = f"{abs(d):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if mit_vorzeichen:
        text = ("− " if d < 0 else "+ ") + text
    return text + " €"


async def finanzen(lage: Lage) -> Abschnitt | None:
    if lage.art != "morgens" or not config.finanz_schluessel():
        return None
    from . import finanzen as fi
    e = einstellungen()
    a = Abschnitt(titel="Geld", vorrang=30)
    status, fehler = await fi._holen("/bank/status")
    if not fehler and isinstance(status, dict) and status.get("eingerichtet"):
        konten = [k for k in status.get("konten", [])
                  if k.get("saldo") is not None]
        # Leere Unterkonten (Aufrunden 0,00 €) nur mitzaehlen, nicht nennen.
        genannt = [k for k in konten if Decimal(str(k["saldo"])) != 0] or konten[:1]
        if konten:
            summe = sum(Decimal(str(k["saldo"])) for k in konten)
            haupt = konten[0]
            stand = max((k.get("stand") or "" for k in konten), default="")
            try:
                zeit = datetime.fromisoformat(stand).astimezone(ZONE)
                stand_text = f"Stand {zeit:%d.%m.}, {zeit:%H:%M} Uhr"
            except ValueError:
                stand_text = ""
            a.kennzahl = (_euro(summe), "auf allen Konten",
                          f"{haupt.get('name') or 'Hauptkonto'} "
                          f"{_euro(haupt['saldo'])}")
            a.zeilen.append(" · ".join(
                f"{_e(k.get('name') or 'Konto')} {_e(_euro(k['saldo']))}"
                for k in genannt))
            if stand_text:
                a.hinweis = stand_text
            a.sprechen = f"Auf deinen Konten liegen zusammen {fi._betrag(summe)}."
            if summe < 0:
                a.sprechen = f"Deine Konten stehen zusammen {fi._betrag(summe)} im Minus."
        if status.get("freigabe_abgebrochen"):
            a.zeilen.append('<span class="schlecht">N26 hat die Verbindung beendet — '
                            'bitte einmal neu freigeben, Link in Claude Code.</span>')
            a.sprechen += " N26 hat die Verbindung beendet, du musst sie neu freigeben."
            a.anstehend = True
        elif status.get("letzter_fehler"):
            a.zeilen.append('<span class="schlecht">Der letzte Abruf bei der Bank '
                            'hat nicht geklappt — der Stand ist nicht ganz frisch.</span>')
            a.sprechen += " Der letzte Bankabruf hat nicht geklappt."
            a.anstehend = True
        tage = status.get("freigabe_tage_uebrig")
        if isinstance(tage, int) and tage <= 14:
            a.zeilen.append(f'<span class="schlecht">Die Bankfreigabe läuft in '
                            f'{tage} Tagen ab — einmal in der N26-App erneuern.</span>')
            a.anstehend = True

    # Groessere Abbuchungen seit gestern.
    gestern = (lage.jetzt.date() - timedelta(days=1)).isoformat()
    buchungen, fehler2 = await fi._holen("/transaktionen", von=gestern, limit=100)
    ab = Decimal(str(e.get("auffaellig_ab") or 100))
    gross = []
    if not fehler2 and isinstance(buchungen, list):
        for b in buchungen:
            try:
                betrag = Decimal(str(b.get("betrag")))
            except (InvalidOperation, TypeError):
                continue
            if b.get("umbuchung_id") or betrag > -ab:
                continue
            gross.append((betrag, b))
    gross.sort(key=lambda x: x[0])
    for betrag, b in gross:
        wer = (b.get("gegenpartei") or b.get("verwendungszweck") or "unbekannt").strip()
        tag = "heute" if b.get("datum") == lage.jetzt.date().isoformat() else "gestern"
        a.zeilen.append(f'<span class="schlecht">{_e(_euro(betrag, True))}</span> '
                        f"{_e(wer)} <span class=\"dazu\">{tag}</span>")
    if gross:
        a.anstehend = True
        betrag, b = gross[0]
        wer = (b.get("gegenpartei") or b.get("verwendungszweck") or "").strip()
        satz = f"Seit gestern abgebucht: {fi._betrag(betrag)}" + (f" an {wer}" if wer else "")
        if len(gross) > 1:
            satz += f", dazu {len(gross) - 1} weitere größere Abbuchung" \
                    f"{'en' if len(gross) > 2 else ''}"
        a.sprechen = (a.sprechen + " " + satz + ".").strip()
        a.push = f"{len(gross)} größere Abbuchung{'en' if len(gross) > 1 else ''}"
    if not a.zeilen and not a.kennzahl:
        return None
    return a


# Aufgaben und Merkzettel -----------------------------------------------------

async def aufgaben(lage: Lage) -> Abschnitt | None:
    from . import google
    if not google.bereit():
        return None
    dienst = await google._hole("tasks", "v1")
    if dienst is None:
        return None
    listen = (await asyncio.to_thread(
        lambda: dienst.tasklists().list().execute())).get("items", [])
    faellig, offen, merk = [], [], []
    for liste in listen:
        eintraege = (await asyncio.to_thread(
            lambda k=liste["id"]: dienst.tasks().list(
                tasklist=k, showCompleted=False, showHidden=False,
                maxResults=100).execute())).get("items", [])
        ist_merk = (liste.get("title") or "").casefold() == google.MERKZETTEL.casefold()
        for t in eintraege:
            titel = (t.get("title") or "").strip()
            if not titel or t.get("status") == "completed":
                continue
            frist = None
            if t.get("due"):
                try:
                    frist = date.fromisoformat(t["due"][:10])
                except ValueError:
                    pass
            if frist is not None and frist <= lage.tag:
                faellig.append((frist, titel))
            elif ist_merk:
                merk.append(titel)
            else:
                offen.append((frist, titel))
    if not faellig and not offen and not merk:
        return None
    a = Abschnitt(titel="Aufgaben", vorrang=25)
    heute = lage.jetzt.date()
    for frist, titel in sorted(faellig):
        wann = ("überfällig seit " + f"{frist:%d.%m.}" if frist < heute
                else "heute fällig" if frist == heute else "morgen fällig")
        a.zeilen.append(f"<strong>{_e(titel)}</strong> "
                        f'<span class="{"schlecht" if frist < heute else "dazu"}">{wann}</span>')
    if lage.art == "morgens":
        offen.sort(key=lambda x: (x[0] is None, x[0] or date.max))
        for frist, titel in offen[:6]:
            a.zeilen.append(_e(titel) + (f' <span class="dazu">bis {frist:%d.%m.}</span>'
                                         if frist else ""))
        if len(offen) > 6:
            a.zeilen.append(f'<span class="dazu">und {len(offen) - 6} weitere</span>')
    if merk:
        a.zeilen.append("<strong>Merkzettel:</strong> " + _e(", ".join(merk[:8]))
                        + (f" und {len(merk) - 8} mehr" if len(merk) > 8 else ""))
    if faellig:
        a.anstehend = True
        n = len(faellig)
        wann = "heute" if lage.tag == heute else "morgen"
        ueber = sum(1 for f, _ in faellig if f < heute)
        if ueber == n:
            a.sprechen = (f"{n} Aufgabe{'n sind' if n > 1 else ' ist'} überfällig"
                          + (f": {faellig[0][1]}" if n == 1 else "") + ".")
        else:
            a.sprechen = (f"{n} Aufgabe{'n sind' if n > 1 else ' ist'} {wann} fällig"
                          + (f": {faellig[0][1]}" if n == 1 else "")
                          + (f", davon {ueber} überfällig" if ueber else "") + ".")
        a.push = f"{n} Aufgabe{'n' if n > 1 else ''} fällig"
    elif lage.art == "morgens" and offen:
        a.sprechen = f"Auf deiner Liste stehen {len(offen)} offene Aufgaben."
    if lage.art == "morgens" or faellig or merk:
        a.kennzahl = (str(len(faellig) + len(offen)), "offene Aufgaben",
                      f"{len(faellig)} fällig" if faellig else "")
    if not a.zeilen:
        return None
    return a


# Werkraum und Hintergrundauftraege ------------------------------------------

async def werkraum(lage: Lage) -> Abschnitt | None:
    if lage.art != "morgens":
        return None
    from . import werkraum as wr
    zeilen, sprechen = [], []
    try:
        liste = await wr.rufen("GET", "/api/stuecke", zeit=10) or []
    except Exception as e:
        log.info("Überblick: Werkraum nicht erreichbar: %s", type(e).__name__)
        liste = []
    baut = [s for s in liste if not s.get("geloescht")
            and s.get("zustand") in ("neu", "baut")]
    wartet = [s for s in liste if not s.get("geloescht")
              and s.get("zustand") == "wartet"]
    for s in baut:
        zeilen.append(f"<strong>{_e(s.get('titel') or 'Werkstück')}</strong> "
                      '<span class="dazu">der Werkmeister baut noch</span>')
    for s in wartet:
        zeilen.append(f"<strong>{_e(s.get('titel') or 'Werkstück')}</strong> "
                      '<span class="schlecht">wartet auf deine Antwort</span>')
    if wartet:
        sprechen.append(f"Der Werkmeister wartet bei {wartet[0].get('titel') or 'einem Werkstück'}"
                        " auf deine Antwort")
    if baut:
        sprechen.append(f"{len(baut)} Werkstück{'e sind' if len(baut) > 1 else ' ist'} noch in Arbeit")
    if _werkstatt is not None:
        for au in sorted(getattr(_werkstatt, "auftraege", {}).values(),
                         key=lambda x: x.nummer):
            if getattr(au, "status", "") == "läuft":
                zeilen.append(f"<strong>{_e(au.projekt)}</strong> "
                              f'<span class="dazu">{_e(str(au.was)[:80])}</span>')
                sprechen.append(f"Am Projekt {au.projekt} wird gerade gearbeitet")
    if not zeilen:
        return None
    a = Abschnitt(titel="Werkraum und Aufträge", zeilen=zeilen, anstehend=True,
                  vorrang=40)
    a.sprechen = ". ".join(sprechen[:2]) + "."
    a.push = f"{len(zeilen)} Auftrag läuft" if len(zeilen) == 1 else f"{len(zeilen)} Aufträge laufen"
    return a


# Pakete (Etappe 2, eigenes Modul) -------------------------------------------

async def pakete(lage: Lage) -> Abschnitt | None:
    try:
        from . import pakete as pk
    except ImportError:
        return None
    zeilen = await asyncio.to_thread(pk.ueberblick_zeilen,
                                     morgen=lage.art == "abends")
    zeilen = [str(z).strip() for z in zeilen or [] if str(z).strip()]
    if not zeilen:
        return None
    a = Abschnitt(titel="Pakete", zeilen=[_e(z) for z in zeilen],
                  anstehend=True, vorrang=35)
    a.sprechen = zeilen[0].rstrip(".") + "." + (
        f" Dazu {len(zeilen) - 1} weitere Paketmeldung{'en' if len(zeilen) > 2 else ''}."
        if len(zeilen) > 1 else "")
    a.push = f"{len(zeilen)} Paket{'e' if len(zeilen) > 1 else ''}"
    return a


# Reihenfolge auf dem Blatt. Spaetere Etappen haengen sich mit
# lieferant_anmelden() an (Geburtstage, Schlaf, verpasste Nachrichten).
LIEFERANTEN: list = [termine, wetter, archiv, finanzen, aufgaben, pakete, werkraum]


def lieferant_anmelden(lieferant, vor=None) -> None:
    """Einen weiteren Abschnitt einhaengen.

    lieferant: async (Lage) -> Abschnitt | None. Wirft er oder braucht er
    laenger als QUELLE_SEK, fehlt nur sein Abschnitt.
    """
    if lieferant in LIEFERANTEN:
        return
    if vor in LIEFERANTEN:
        LIEFERANTEN.insert(LIEFERANTEN.index(vor), lieferant)
    else:
        LIEFERANTEN.append(lieferant)


async def _einzeln(lieferant, lage: Lage):
    name = getattr(lieferant, "__name__", "?")
    t = time.perf_counter()
    try:
        a = await asyncio.wait_for(lieferant(lage), QUELLE_SEK)
        return name, a, round(time.perf_counter() - t, 2), ""
    except Exception as e:      # auch TimeoutError
        log.warning("Überblick: Abschnitt %s fehlt: %s: %s", name,
                    type(e).__name__, e)
        return name, None, round(time.perf_counter() - t, 2), type(e).__name__


# --- Zusammenbauen ------------------------------------------------------------

@dataclass
class Ueberblick:
    art: str
    tag: date
    titel: str
    untertitel: str
    html: str
    sprechtext: str
    push_titel: str
    push_text: str
    abschnitte: list
    messung: list            # (name, sekunden, fehler) je Quelle


def _datum_lang(d: date) -> str:
    return f"{TAGNAMEN[d.weekday()]}, {d.day}. {MONATE[d.month - 1]} {d.year}"


def _sprechtext(lage: Lage, abschnitte: list) -> str:
    if lage.art == "morgens":
        gruss = "Guten Morgen."
    else:
        gruss = f"Dein Blick auf {TAGNAMEN[lage.tag.weekday()]}."
    stehen_an = [a for a in abschnitte if a.anstehend]
    wetter_ = next((a for a in abschnitte if a.titel.startswith("Wetter")), None)
    if not stehen_an:
        satz = f"{_wann_text(lage).capitalize()} steht nichts an"
        if wetter_ and wetter_.kennzahl:
            satz += ", draußen " + wetter_.kennzahl[0].replace("−", "minus ").replace(
                "°C", "Grad")
        immer = [a.sprechen for a in abschnitte if a.immer and a.sprechen]
        return " ".join([gruss] + immer + [satz + "."])
    saetze = [(a.vorrang, i, a.sprechen) for i, a in enumerate(abschnitte)
              if a.sprechen]
    # Wichtiges behalten, bis es in rund 30 Sekunden passt.
    behalten = sorted(saetze)
    while behalten and len(gruss) + sum(len(s) + 1 for _, _, s in behalten) > SPRECH_MAX:
        behalten.pop()
    behalten.sort(key=lambda x: x[1])
    return " ".join([gruss] + [s for _, _, s in behalten])


def _html(lage: Lage, abschnitte: list, sprechtext: str) -> str:
    teile = []
    zahlen = [a.kennzahl for a in abschnitte if a.kennzahl]
    if zahlen:
        teile.append('<div class="kennzahlen">' + "".join(
            f'<div class="kennzahl"><span class="wert">{_e(w)}</span>'
            f'<span class="etikett">{_e(et)}</span>'
            + (f'<span class="dazu">{_e(dz)}</span>' if dz else "") + "</div>"
            for w, et, dz in zahlen) + "</div>")
    teile.append('<section class="block"><h2>Kurz gesagt</h2>'
                 f"<p>{_e(sprechtext)}</p></section>")
    stehen_an = any(a.anstehend for a in abschnitte)
    for a in abschnitte:
        if not a.zeilen:
            continue
        # Steht nichts an, bleibt das Blatt so kurz wie der Satz: nur das
        # Wetter, kein Auffuellen mit leeren Listen.
        if not stehen_an and not a.titel.startswith("Wetter") and not a.immer:
            continue
        teile.append(f'<section class="block"><h2>{_e(a.titel)}</h2>'
                     '<ul class="punkte">'
                     + "".join(f"<li>{z}</li>" for z in a.zeilen) + "</ul>"
                     + (f'<p class="hinweis">{_e(a.hinweis)}</p>' if a.hinweis else "")
                     + "</section>")
    return "\n".join(teile)


async def erzeugen(art: str | None = None, jetzt: datetime | None = None,
                   tag: date | None = None) -> Ueberblick:
    """Den Überblick bauen -- ohne ihn zu verschicken.

    art: "morgens" / "abends"; ohne Angabe nach Uhrzeit (bis 14 Uhr morgens).
    tag: der Tag, um den es geht; ohne Angabe heute (morgens) bzw. morgen.
    """
    jetzt = jetzt or datetime.now(ZONE).replace(tzinfo=None)
    if art not in ("morgens", "abends"):
        art = "morgens" if 3 <= jetzt.hour < 15 else "abends"
    if tag is None:
        tag = jetzt.date()
        if art == "abends" and jetzt.hour >= 12:
            tag += timedelta(days=1)
    lage = Lage(art=art, tag=tag, jetzt=jetzt)
    ergebnisse = await asyncio.gather(*(_einzeln(l, lage) for l in list(LIEFERANTEN)))
    abschnitte = [a for _, a, _, _ in ergebnisse if a is not None]
    messung = [(n, s, f) for n, _, s, f in ergebnisse]
    sprechtext = _sprechtext(lage, abschnitte)

    if art == "morgens":
        titel = "Dein Morgen-Überblick"
        untertitel = _datum_lang(tag)
    else:
        titel = "Dein Abend-Überblick"
        untertitel = "Vorschau auf " + _datum_lang(tag)

    from . import bericht
    inhalt = _html(lage, abschnitte, sprechtext)
    html = bericht.seite_bauen(titel, inhalt, untertitel=untertitel,
                               stand=f"Stand {jetzt:%d.%m.%Y, %H:%M} Uhr")
    stichworte = [a.push for a in sorted(abschnitte, key=lambda a: a.vorrang)
                  if a.push and a.anstehend]
    if not stichworte:
        push_text = ("Heute steht nichts an." if art == "morgens"
                     else "Morgen steht nichts an.")
    else:
        push_text = " · ".join(stichworte[:4])
    return Ueberblick(art=art, tag=tag, titel=titel, untertitel=untertitel,
                      html=html, sprechtext=sprechtext, push_titel=titel,
                      push_text=push_text + " — antippen zum Lesen",
                      abschnitte=abschnitte, messung=messung)


# --- Ausliefern ---------------------------------------------------------------

def _zustand() -> dict:
    return _json_lesen(ZUSTAND, {})


def _zustand_merken(**felder) -> None:
    z = _zustand()
    z.update(felder)
    _json_schreiben(ZUSTAND, z)


def _datei_schreiben(ue: Ueberblick):
    """Das Blatt in die Ablage legen und abrufbar machen. Laeuft im Thread."""
    from . import bericht
    from ..netz import blaetter, begleiter
    stamm = "morgen-ueberblick" if ue.art == "morgens" else "abend-ueberblick"
    ziel = bericht._ziel(stamm)
    if ziel is None:
        raise OSError("Ablage nicht beschreibbar")
    ziel.write_text(ue.html, encoding="utf-8")
    bericht._aufraeumen()
    kennung = blaetter.hinlegen(ziel, "html", ue.titel)
    try:
        extra = begleiter.anreichern(kennung)
    except Exception as e:
        log.info("Überblick: keine Vorschau: %s", e)
        extra = {}
    return ziel, kennung, extra


async def ausliefern(ue: Ueberblick, buehne: bool = False,
                     benachrichtigen: bool = True) -> str:
    """Blatt hinlegen, in den Verlauf eintragen, Web Push schicken.

    buehne: zusaetzlich auf den offenen Oberflaechen aufschlagen (wenn
    Sascha im Gespraech danach fragt). Der Zeitplan tut das nicht.
    Gibt die Kennung des Blatts zurueck.
    """
    from .. import anzeige as anzeige_modul
    from .. import gespraeche
    from ..netz import blaetter
    ziel, kennung, extra = await asyncio.to_thread(_datei_schreiben, ue)
    adresse = blaetter.adresse(kennung)
    groesse = ziel.stat().st_size
    sicht = anzeige_modul.aktuelle()
    # Kennzeichen fuer die App ("Vorlesen", stille Mitteilung) -- auf
    # beiden Wegen gleich, auch beim Ueberblick auf Zuruf (07.12.2026).
    merkmale = {"art": "ueberblick", "ueberblick": ue.art,
                "sprechtext": ue.sprechtext}
    if buehne:
        sicht.blatt(kennung, sorte="html", titel=ue.titel, adresse=adresse,
                    bytes_=groesse, extra=extra, merkmale=merkmale)
    else:
        # Wie leitstand._draht_melden: ein eigener Verlaufseintrag, damit
        # er auch dann dasteht, wenn um 5 Uhr niemand verbunden ist. Die
        # Art "ueberblick" und der Sprechtext sind fuer die App ("Vorlesen").
        daten = {"kennung": kennung, "sorte": "html", "titel": ue.titel,
                 "adresse": adresse, "inhalt": "", "datei": "", "bytes": groesse,
                 **{k: v for k, v in extra.items()
                    if k in ("mime", "seiten", "pdf", "vorschau")},
                 **merkmale}
        faden = gespraeche.aktiv()
        e = await asyncio.to_thread(gespraeche.eintragen, faden, "sarvis",
                                    "blatt", ue.titel, daten, "")
        e.pop("erster_zuruf", None)
        try:
            await asyncio.to_thread(
                gespraeche.ablegen, kennung, "html", ue.titel,
                pfad=str(ziel), bytes_=groesse, typ="html",
                faden_id=e.get("faden") or faden, eintrag=e.get("id") or 0)
        except Exception as fehler:
            log.warning("Überblick: nicht in die Ablage: %s", fehler)
        sicht.eintrag(e)
    _zustand_merken(letzter={"art": ue.art, "tag": ue.tag.isoformat(),
                             "titel": ue.titel, "kennung": kennung,
                             "sprechtext": ue.sprechtext, "zeit": time.time()})
    if benachrichtigen:
        from ..netz import push
        push.benachrichtigen(ue.push_titel, ue.push_text, "ueberblick",
                             ziel=f"/?blatt={kennung}")
    return kennung


# --- Der Takt -----------------------------------------------------------------

async def _faellig(art: str, tag: date) -> None:
    schl = _schluessel(art, tag)
    if schl in (_zustand().get("geliefert") or []):
        return
    # Zuerst vermerken: Stuerzt das Bauen ab, soll der Takt nicht im
    # Sekundentakt neu anfangen und Sascha mit Mitteilungen fluten.
    geliefert = (_zustand().get("geliefert") or [])[-20:] + [schl]
    _zustand_merken(geliefert=geliefert)
    t = time.perf_counter()
    ue = await erzeugen(art=art, tag=tag + timedelta(days=1 if art == "abends" else 0))
    await ausliefern(ue)
    print(f"  Überblick {art} für {ue.tag:%d.%m.} geliefert "
          f"({time.perf_counter() - t:.1f}s, "
          f"{len(ue.abschnitte)} Abschnitte)")


async def zeitplan() -> None:
    """Die Schleife: wartet auf den naechsten Termin, liefert, von vorn.

    Sie schaut alle 30 Sekunden auf die Wanduhr statt einmal lange zu
    schlafen -- so greifen geaenderte Zeiten sofort, und ein schlafender
    Rechner oder die Zeitumstellung verschieben nichts.
    """
    # Nachholen, was ein Neustart gerade verpasst hat.
    try:
        jetzt = datetime.now(ZONE).replace(tzinfo=None)
        k = letzter_faelliger(jetzt)
        if k and (jetzt - k[0]) <= timedelta(minutes=NACHHOLEN_MIN):
            await _faellig(k[1], k[2])
    except Exception as e:
        log.warning("Überblick: Nachholen ging nicht: %s", e)
    while True:
        try:
            jetzt = datetime.now(ZONE).replace(tzinfo=None)
            k = naechster(jetzt)
            if k is None:
                await asyncio.sleep(60)
                continue
            rest = (k[0] - jetzt).total_seconds()
            if rest > 30:
                await asyncio.sleep(30)
                continue
            await asyncio.sleep(max(0.0, rest))
            await _faellig(k[1], k[2])
        except asyncio.CancelledError:
            raise
        except Exception as e:          # die Schleife darf nie sterben
            log.warning("Überblick: Takt-Fehler: %s", e)
            await asyncio.sleep(60)


# --- Werkzeuge ----------------------------------------------------------------

def _antwort(text: str, fehler: bool = False) -> dict:
    a = {"content": [{"type": "text", "text": text}]}
    if fehler:
        a["is_error"] = True
    return a


def werkzeuge(protokoll=None, leuchten=None, werkstatt=None) -> list:
    global _werkstatt
    _werkstatt = werkstatt

    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    @tool(
        "ueberblick_jetzt",
        "Der Morgen- oder Abend-Überblick SOFORT: Termine, Wetter, Fristen "
        "aus dem Archiv, Kontostand und größere Abbuchungen, fällige "
        "Aufgaben, Merkzettel, laufende Aufträge (abends: Vorschau auf "
        "morgen). Für 'gib mir meinen Überblick', 'was steht heute an', "
        "'was kommt morgen'. Mit nur_vorlesen=true für 'lies mir den "
        "Überblick vor', wenn er schon gekommen ist — dann wird nichts neu "
        "gebaut. Das Blatt geht vor Sascha auf; du bekommst den Sprechtext "
        "zurück und sprichst ihn.",
        {"type": "object", "properties": {
            "art": {"type": "string", "enum": ["morgens", "abends"],
                    "description": "morgens = heute, abends = Vorschau auf "
                                   "morgen. Ohne Angabe nach Uhrzeit."},
            "nur_vorlesen": {"type": "boolean",
                             "description": "Den zuletzt gelieferten "
                                            "Überblick vorlesen statt neu bauen."},
        }},
    )
    async def ueberblick_jetzt(args):
        if leuchten:
            leuchten("Kalender")
        if args.get("nur_vorlesen"):
            letzter = _zustand().get("letzter") or {}
            if letzter.get("sprechtext") and time.time() - float(letzter.get("zeit") or 0) < 18 * 3600:
                return _antwort("Sprich diesen Überblick (er liegt schon als "
                                "Blatt bereit), gern leicht geglättet, ohne "
                                "etwas hinzuzufügen:\n" + letzter["sprechtext"])
        try:
            ue = await erzeugen(art=args.get("art"))
            await ausliefern(ue, buehne=True, benachrichtigen=False)
        except Exception as e:
            log.warning("Überblick auf Zuruf ging nicht: %s", e)
            return _antwort(f"Den Überblick konnte ich gerade nicht bauen "
                            f"({type(e).__name__}).", True)
        vermerken(f"ueberblick_jetzt: {ue.titel} gezeigt")
        fehlt = [n for n, _, f in ue.messung if f]
        nachsatz = ""
        if fehlt:
            nachsatz = ("\n(Nicht erreichbar waren gerade: "
                        + ", ".join(fehlt) + " — sag das in einem Halbsatz.)")
        return _antwort(f"»{ue.titel}« liegt als Blatt vor Sascha. Sprich "
                        "diesen Text, gern leicht geglättet, ohne etwas "
                        "hinzuzufügen:\n" + ue.sprechtext + nachsatz)

    @tool(
        "ueberblick_einstellen",
        "Zeitplan des Morgen- und Abend-Überblicks ändern, ab- oder "
        "anschalten oder ansehen. Beispiele: 'morgens erst um 6' -> "
        "was=morgens, tage=werktags, uhrzeit=6:00. 'am Wochenende keinen' -> "
        "was=beide, tage=wochenende, aus=true. 'abends um halb elf' -> "
        "was=abends, uhrzeit=22:30. Ohne Änderung zurückgegeben wird der "
        "aktuelle Plan. Abendzeiten nach Mitternacht (bis 3:59) zählen zum "
        "Vorabend. Gespeichert wird dauerhaft.",
        {"type": "object", "properties": {
            "was": {"type": "string", "enum": ["morgens", "abends", "beide"],
                    "description": "Welcher Überblick. Vorgabe beide."},
            "tage": {"type": "string",
                     "enum": list(TAGE_GRUPPEN.keys()),
                     "description": "Für welche Tage. Nennt Sascha keine Tage, "
                                    "nimm 'werktags' (das Wochenende hat "
                                    "eigene Zeiten) — außer er sagt 'immer' "
                                    "oder 'jeden Tag', dann 'alle'."},
            "uhrzeit": {"type": "string",
                        "description": "Neue Uhrzeit, HH:MM. Morgens 3–13 Uhr, "
                                       "abends ab 15 Uhr oder bis 3:59 nachts."},
            "aus": {"type": "boolean",
                    "description": "true = für diese Tage abschalten, "
                                   "false = wieder anschalten (mit der "
                                   "gewohnten Zeit, wenn keine genannt ist)."},
            "auffaellig_ab": {"type": "number",
                              "description": "Ab welchem Betrag in Euro eine "
                                             "Abbuchung im Überblick erscheint."},
        }},
    )
    async def ueberblick_einstellen(args):
        e = einstellungen()
        geaendert = False
        was = args.get("was") or "beide"
        arten = ["morgens", "abends"] if was == "beide" else [was]
        tage = TAGE_GRUPPEN.get(args.get("tage") or "alle")
        if tage is None:
            return _antwort("Diese Tage kenne ich nicht.", True)
        uhrzeit = args.get("uhrzeit")
        aus = args.get("aus")
        if uhrzeit:
            hm = _uhrzeit(uhrzeit)
            if hm is None:
                return _antwort(f"Die Uhrzeit {uhrzeit} verstehe ich nicht. "
                                "Nichts geändert.", True)
            for art in arten:
                if not _passt(art, hm[0]):
                    return _antwort(
                        f"{hm[0]}:{hm[1]:02d} Uhr passt nicht zum "
                        f"{'Morgen' if art == 'morgens' else 'Abend'} "
                        "(morgens 3 bis 13 Uhr, abends ab 15 Uhr oder bis "
                        "3:59 nachts). Nichts geändert.", True)
            for t in tage:
                for art in arten:
                    e["zeiten"][t][art] = f"{hm[0]:02d}:{hm[1]:02d}"
            e["an"] = True
            geaendert = True
        elif aus is True:
            if was == "beide" and args.get("tage") in (None, "alle"):
                e["an"] = False
            else:
                for t in tage:
                    for art in arten:
                        e["zeiten"][t][art] = None
            geaendert = True
        elif aus is False:
            e["an"] = True
            for t in tage:
                for art in arten:
                    if not e["zeiten"][t].get(art):
                        e["zeiten"][t][art] = VORGABE_ZEITEN[t][art]
            geaendert = True
        if args.get("auffaellig_ab") is not None:
            try:
                e["auffaellig_ab"] = max(1, int(float(args["auffaellig_ab"])))
                geaendert = True
            except (TypeError, ValueError):
                pass
        if geaendert:
            await asyncio.to_thread(_json_schreiben, EINSTELLUNGEN, e)
            vermerken("ueberblick_einstellen: Zeitplan geändert -- " + plan_text(e))
        k = naechster(datetime.now(ZONE).replace(tzinfo=None), e)
        naechst = ""
        if k:
            naechst = (f" Der nächste ({'Morgen' if k[1] == 'morgens' else 'Abend'}"
                       f"-Überblick) kommt {TAGNAMEN[k[0].weekday()]} um "
                       f"{k[0].hour}:{k[0].minute:02d} Uhr.")
        return _antwort(("Geändert. " if geaendert else "")
                        + "Überblick: " + plan_text(e) + naechst
                        + f" Abbuchungen erscheinen ab {e['auffaellig_ab']} Euro.")

    return [ueberblick_jetzt, ueberblick_einstellen]

"""Pakete verfolgen (Etappe 2 des Fahrplans, 06.12.2026).

"Wann kommt mein Paket?" -- Sarvis liest die Versandmails in Gmail und
Outlook selbst und weiss danach, was unterwegs ist.

WIE ES LAEUFT

- Die Leitstand-Schleife (netz/leitstand.py, Takt 60 s) stoesst
  takt_anstossen() an. Wirklich gesucht wird nur alle ABRUF_ALLE_S
  (30 min) -- und zwar als eigene Aufgabe, damit die Schleife nicht
  wartet. Ein zweiter Zeitplaner wird dafuer nicht gebraucht.
- Gesucht wird in den Mails der letzten TAGE_ZURUECK Tage. Jede Mail wird
  nur einmal gelesen (Merker "gesehen"); danach reicht ein schmaler
  Blick auf das, was seit dem letzten Abruf kam.
- Erkannt wird mit Regeln, nicht mit einem Modell: Absender, Betreff,
  Sendungsnummern-Muster und feste Saetze ("wird heute zugestellt").
  Das ist schnell, kostet nichts und laesst sich mit erfundenen Mails
  pruefen (einsatz/pakete_pruefen.py).

WARUM KEIN ABRUF BEI DEN VERSANDDIENSTEN (Entscheidung 06.12.2026)

Kein Dienst bietet einen oeffentlichen, fuer private Programme erlaubten
Weg ohne Anmeldung:
- DHL hat eine offizielle Sendungsverfolgungs-API, die aber einen
  (kostenlosen) Schluessel aus dem DHL-Entwicklerportal braucht.
- Hermes, DPD, GLS und UPS haben nur ihre Webseiten. Die laufen ueber
  Skripte und Bot-Schutz; die JSON-Adressen dahinter sind nicht
  dokumentiert und nicht freigegeben. Das waere Scraping.
- Amazon-Zustellungen lassen sich nur im Kundenkonto verfolgen.
Deshalb gilt der Stand aus den Mails. Die Versanddienste schicken die
entscheidenden Mails ohnehin selbst ("kommt heute", "zugestellt", "liegt
in der Filiale"). Auf dem Blatt steht je Paket ein Link zur offiziellen
Verfolgungsseite -- den oeffnet Sascha selbst, wenn er mehr wissen will.

MELDUNGEN

Web-Push bei "heute in Zustellung" und bei "zugestellt" / "liegt zur
Abholung bereit" -- je Paket und Ereignis genau einmal (Liste "gemeldet"
am Paket). Gemeldet wird nur, was frisch ist (MELDEN_FRISCH_S); beim
allerersten Lauf ueber drei Wochen Mails wird die Vergangenheit nur
still als gemeldet vermerkt.

Nur lesen: Hier wird keine Mail verschoben, markiert oder geloescht.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser

from claude_agent_sdk import tool

from .. import config

DATEI = config.DATEN / "pakete.json"
FASSUNG = 1                    # hoeher setzen, wenn die Erkennung sich aendert:
                               # dann wird alles einmal neu gelesen
TAGE_ZURUECK = 21
ABRUF_ALLE_S = 30 * 60
FRISCH_FUER_FRAGE_S = 10 * 60  # Frage nach Paketen: aelter -> erst neu suchen
FRAGE_WARTEN_S = 25.0          # so lange darf die Frage auf den Abruf warten
MELDEN_FRISCH_S = 12 * 3600
ZUGESTELLT_ZEIGEN_TAGE = 3
ABHOLBEREIT_ZEIGEN_TAGE = 10
OHNE_NACHRICHT_VERGESSEN_TAGE = 30
MAILS_JE_LAUF = 80             # Obergrenze fuer volle Mails je Abruf
KOPF_ZEICHEN = 2500            # nur der Anfang zaehlt -- unten steht Werbung

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag",
              "Samstag", "Sonntag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
          "August", "September", "Oktober", "November", "Dezember"]

# --- Versanddienste ----------------------------------------------------------

DIENSTE = {
    "dhl": {"name": "DHL",
            "absender": r"dhl\.|deutschepost|deutsche-post|dpdhl",
            "wort": r"\bDHL\b|\bDeutsche Post\b|\bPackstation\b",
            "verfolgen": "https://www.dhl.de/de/privatkunden/pakete-empfangen/"
                         "verfolgen.html?piececode={n}"},
    "hermes": {"name": "Hermes",
               "absender": r"hermes",
               "wort": r"\bHermes\b",
               "verfolgen": "https://www.myhermes.de/empfangen/"
                            "sendungsverfolgung/sendungsinformation#{n}"},
    "dpd": {"name": "DPD",
            "absender": r"dpd\.|@dpd",
            "wort": r"\bDPD\b",
            "verfolgen": "https://tracking.dpd.de/status/de_DE/parcel/{n}"},
    "gls": {"name": "GLS",
            "absender": r"gls-|gls\.|@gls",
            "wort": r"\bGLS\b",
            "verfolgen": "https://gls-group.com/DE/de/paketverfolgung?match={n}"},
    "ups": {"name": "UPS",
            "absender": r"ups\.com|@ups\.",
            "wort": r"\bUPS\b",
            "verfolgen": "https://www.ups.com/track?loc=de_DE&tracknum={n}"},
    "amazon": {"name": "Amazon",
               "absender": r"amazon\.",
               "wort": r"\bAmazon Logistics\b|\bAmazon-Zusteller|\bAmazon Zustell",
               "verfolgen": ""},
}

# Sendungsnummern, die man an ihrer Form erkennt -- die duerfen auch ohne
# Stichwort davor stehen.
NUMMER_FORM = [
    ("ups", re.compile(r"\b(1Z[0-9A-Z]{16})\b")),
    ("dhl", re.compile(r"\b(JJD\d{12,20})\b")),
    ("dhl", re.compile(r"\b(00340\d{15})\b")),
    ("dhl", re.compile(r"\b([A-Z]{2}\d{9}DE)\b")),
    ("amazon", re.compile(r"\b(TBA\d{12})\b")),
    ("hermes", re.compile(r"\b(H\d{19})\b")),
]
# Alle anderen nur mit Stichwort davor oder in einer Verfolgungsadresse.
NUMMER_STICHWORT = re.compile(
    r"(?:Sendungs|Tracking|Paket|Track|Versand|Parcel)[- ]?"
    r"(?:nummer|nr\.?|ID|code|number|no\.?)\s*[:#]?\s*\n?\s*([A-Z0-9]{8,35})\b",
    re.I)
NUMMER_LINK = re.compile(
    r"(?:piececode|idc|tracknum|trackingnumber|tracking_number|trackingNumber|"
    r"parcelNumber|parcelno|match|sendungsnummer|shipmentNumber|tracking-id)"
    r"=([A-Za-z0-9]{8,35})", re.I)
NUMMER_PFAD = re.compile(
    r"(?:dpd\.[a-z]+/status/[a-z_A-Z]+/parcel/|/sendungsverfolgung[^\s\"']*#)"
    r"([A-Za-z0-9]{8,35})", re.I)

BESTELLNUMMER = re.compile(
    r"\b(\d{3}-\d{7}-\d{7})\b"                         # Amazon
    r"|Bestell(?:nummer|nr\.?|-Nr\.?|ung Nr\.?)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-]{4,30})",
    re.I)

# Werbung, Rechnungen und Ruecksendungen: keine kommenden Pakete.
BETREFF_NEIN = re.compile(
    r"gutschein|rabatt|newsletter|angebot|\bsale\b|\bdeal|% |prozent|"
    r"rechnung|zahlung|bewert|umfrage|feedback|retoure|rücksendung|"
    r"rückversand|erstattung|\breturn", re.I)

# Vorfilter fuer Absender + Betreff, bevor eine Mail ganz geholt wird.
VORFILTER = re.compile(
    r"dhl|deutschepost|hermes|dpd|gls|\bups\b|amazon|versandt|versendet|"
    r"verschickt|versand|sendung|paket|zustell|zugestellt|geliefert|lieferung|"
    r"unterwegs|auf dem weg|abholbereit|abholung|tracking|shipped|delivered|"
    r"delivery|package|parcel", re.I)

GMAIL_ABSENDER = ["dhl", "deutschepost", "hermes", "dpd", "gls-pakete",
                  "gls-group", "ups.com", "amazon"]
GMAIL_BETREFF = ["versandt", "versendet", "verschickt", "Versand", "Sendung",
                 "Paket", "Zustellung", "zugestellt", "geliefert", "Lieferung",
                 "unterwegs", "abholbereit", "Abholung", "shipped", "delivered",
                 "delivery"]

# --- Stand -------------------------------------------------------------------
# Reihenfolge = Vorrang innerhalb eines Satzes. "zugestellt" verlangt die
# Vergangenheit ("wurde zugestellt"), damit "wird heute zugestellt" nicht
# als schon da gilt.

STAENDE = [
    ("zugestellt", [
        r"\b(wurde|wurden|ist|sind)\s+(heute\s+|soeben\s+|gerade\s+|erfolgreich\s+|bereits\s+)*"
        r"(zugestellt|geliefert|abgegeben|abgeholt)\b",
        r"^zugestellt\b", r"\bzugestellt:", r"\bpaket ist da\b",
        r"\b(has been|was) delivered\b", r"^delivered\b",
        r"\bbeim nachbarn\b.{0,40}\babgegeben\b",
        r"\bin (ihren|deinen|den) (paketkasten|briefkasten)\b.{0,40}(gelegt|zugestellt|eingeworfen)",
    ]),
    ("abholbereit", [
        r"\bzur abholung bereit\b", r"\babholbereit\b", r"\bready for pick ?up\b",
        r"\bliegt\b.{0,60}\b(filiale|packstation|paketshop|postfiliale|"
        r"abholstation|paketstation|paketbox|pickup|parcelshop)",
        r"\b(in|an) (die|der|eine|einer|den|dem)\b.{0,40}"
        r"(filiale|packstation|paketshop|abholstation|parcelshop)\b.{0,40}"
        r"(gebracht|eingelegt|zugestellt|geliefert|abgegeben|weitergeleitet)",
        r"\bkann (jetzt|ab sofort)\b.{0,60}\babgeholt werden\b",
    ]),
    ("problem", [
        r"\bkonnte(n)?\b.{0,60}\bnicht zugestellt\b",
        r"\bnicht angetroffen\b", r"\bzustellversuch\b.{0,30}\b(erfolglos|nicht)",
        r"\bverzögert\b|\bverzögerung\b|\bdelayed\b",
        r"\b(zurück|retour) an den absender\b",
        r"\badresse\b.{0,30}\b(unvollständig|fehlerhaft|nicht gefunden)",
    ]),
    ("heute", [
        r"\b(wird|werden|kommt|kommen|erhalten sie|erhältst du|bekommst du)\b"
        r"\s+(\w+\s+){0,3}?heute\b",
        r"\bheute\b.{0,30}\b(in (die |der )?zustellung|zugestellt|geliefert|ankommend|kommen)",
        r"\bin (der |die )?zustellung\b", r"\bzustellung (erfolgt )?heute\b",
        r"\bout for delivery\b", r"\barriving today\b", r"\bheute ankommend\b",
        r"\blieferung heute\b",
        r"\b(zusteller|zustellerin|fahrer|fahrerin|kurier)\b.{0,20}\b(ist )?unterwegs\b",
        r"\bzustellfahrzeug\b",
    ]),
    ("unterwegs", [
        r"\bversandt\b", r"\bverschickt\b", r"\bversendet\b", r"\bunterwegs\b",
        r"\bauf dem weg\b", r"\bshipped\b", r"\bon (its|the) way\b",
        r"\bübergeben\b", r"\b(paket|start|verteil)zentrum\b",
        r"\bkommt (bald|morgen|am)\b", r"\bpaketankündigung\b",
        r"\bsendung kommt\b", r"\bin transit\b", r"\bversandbestätigung\b",
    ]),
    ("angekuendigt", [
        r"\bsendungsdaten\b.{0,60}\bübermittelt\b", r"\bangekündigt\b",
        r"\bwird (in kürze|bald|demnächst) (versandt|verschickt|versendet)\b",
        r"\blabel created\b", r"\bversandetikett\b",
    ]),
]
STAENDE = [(s, [re.compile(m, re.I) for m in liste]) for s, liste in STAENDE]
RANG = {"angekuendigt": 0, "unterwegs": 1, "problem": 2, "heute": 3,
        "abholbereit": 4, "zugestellt": 5}

# Saetze, die nur eine Moeglichkeit beschreiben ("Falls niemand da ist,
# bringen wir es in die Filiale"), zaehlen nicht fuer den Stand.
BEDINGT = re.compile(r"^\s*(falls|wenn|sollte|sollten|sollen|bei fragen|if|"
                     r"tipp|hinweis|bitte beachte|wussten sie|so funktioniert)\b",
                     re.I)

ORT_ABHOLEN = re.compile(
    r"\b(Packstation\s*\d{2,4}|Postfiliale\s*\d{2,4}|Filiale\s*\d{2,4}|"
    r"Paketshop|PaketShop|Parcelshop|ParcelShop|Paketstation|Paketbox|"
    r"Abholstation|Filiale|Packstation)\b")


# --- Text aus Mails ----------------------------------------------------------

class _Html(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6",
             "table", "section", "article", "ul", "ol", "hr", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.teile: list[str] = []
        self.links: list[str] = []
        self._weg = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._weg += 1
        elif tag in self.BLOCK:
            self.teile.append("\n")
        elif tag == "td":
            self.teile.append(" ")
        if tag == "a":
            for k, v in attrs:
                if k == "href" and v:
                    self.links.append(v)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self._weg = max(0, self._weg - 1)
        elif tag in self.BLOCK:
            self.teile.append("\n")

    def handle_data(self, data):
        if not self._weg:
            self.teile.append(data)


def html_zu_text(roh: str) -> tuple[str, list[str]]:
    p = _Html()
    try:
        p.feed(roh or "")
        p.close()
    except Exception:
        pass
    return _saeubern("".join(p.teile)), p.links


def _saeubern(text: str) -> str:
    text = (text or "").replace("‌", "").replace("­", "") \
        .replace("​", "").replace("\xa0", " ")
    zeilen = [" ".join(z.split()) for z in text.splitlines()]
    return "\n".join(z for z in zeilen if z)


def _saetze(text: str) -> list[str]:
    """Zeilen und Saetze, bedingte Saetze weggelassen."""
    raus = []
    for zeile in text.splitlines():
        for satz in re.split(r"(?<=[.!?])\s+", zeile):
            satz = satz.strip()
            if satz and not BEDINGT.match(satz):
                raus.append(satz)
    return raus


# --- Erkennung einer einzelnen Mail -------------------------------------------

def _adresse(absender: str) -> str:
    m = re.search(r"<([^>]+)>", absender or "")
    return (m.group(1) if m else absender or "").strip().lower()


def _anzeigename(absender: str) -> str:
    name = re.sub(r"\s*<[^>]+>", "", absender or "").strip().strip('"\' ')
    if "@" in name or not name:
        adr = _adresse(absender)
        dom = adr.split("@")[-1] if "@" in adr else adr
        teile = [t for t in dom.split(".") if t not in
                 ("mail", "email", "news", "info", "noreply", "shop", "de",
                  "com", "net", "org", "eu", "at", "ch", "co", "uk", "service",
                  "versand", "order", "orders", "kundenservice")]
        name = teile[-1].capitalize() if teile else ""
    return name


def _dienst_vom_absender(absender: str) -> str | None:
    adr = _adresse(absender)
    for k, d in DIENSTE.items():
        if re.search(d["absender"], adr, re.I):
            return k
    return None


def _dienst_im_text(text: str) -> str | None:
    for k, d in DIENSTE.items():
        if re.search(d["wort"], text):
            return k
    return None


def _haendler_sauber(name: str) -> str:
    name = re.sub(r"\b(versand|kundenservice|kundendienst|service|team|shop|"
                  r"no-?reply|bestellung(en)?|info|support|via)\b", "", name,
                  flags=re.I)
    name = re.sub(r"\.(de|com|at|ch|eu)\b", "", name, flags=re.I)
    name = re.split(r"[|–\-:,]", name)[0]
    return " ".join(name.split()).strip(" .") or ""


HAENDLER_IM_TEXT = [
    re.compile(r"\b(?:Sendung|Paket|Päckchen|Bestellung|Lieferung|parcel|shipment)\s+"
               r"(?:von|vom Absender|from)\s+([A-ZÄÖÜ0-9][\w&.'’ +-]{1,40}?)"
               r"(?=\s+(?:ist|wird|kommt|wurde|hat|befindet|liegt|steht|geht|is|has)\b|[.,:!\n(]|$)"),
    re.compile(r"\bAbsender\s*:\s*([^\n,]{2,40})", re.I),
    re.compile(r"\bVersender\s*:\s*([^\n,]{2,40})", re.I),
]
HAENDLER_NEIN = re.compile(r"^(ihnen|dir|euch|heute|morgen|uns|der|die|das|"
                           r"einem|einer|ihrem|deinem|you)\b", re.I)


def _haendler_im_text(text: str) -> str | None:
    for muster in HAENDLER_IM_TEXT:
        m = muster.search(text)
        if m:
            name = _haendler_sauber(m.group(1))
            if name and not HAENDLER_NEIN.match(name) and len(name) <= 40:
                return name
    return None


WARE_ZITAT = re.compile(r"[„\"“»‚']([^„\"“”»«‚‘']{3,140})[“”\"«‘']")
WARE_ZEILE = re.compile(r"^(?:Artikel|Produkt|Ware|Item|Artikelbezeichnung)\s*:?\s+(.{3,140})$",
                        re.I | re.M)


def _ware_kuerzen(roh: str) -> str:
    w = re.sub(r"\s+und\s+\d+\s+weitere(r|n)?\s+Artikel.*$", "", roh, flags=re.I)
    w = re.sub(r"(\.\.\.|…)$", "", w).strip()
    w = re.split(r"\s[|–-]\s|,|\(|\[", w)[0].strip()
    worte = w.split()
    if len(worte) > 6:
        w = " ".join(worte[:6])
    return w.strip(" .:;")


def _ware(betreff: str, text: str) -> str | None:
    m = WARE_ZITAT.search(betreff or "")
    if m:
        w = _ware_kuerzen(m.group(1))
        if w:
            return w
    m = WARE_ZEILE.search(text[:KOPF_ZEICHEN] or "")
    if m:
        w = _ware_kuerzen(m.group(1))
        if w and not re.search(r"\d{6,}", w):
            return w
    return None


def _nummern(text: str, links: list[str]) -> list[tuple[str, str | None]]:
    """(nummer, dienst-oder-None) in Fundreihenfolge, ohne Doppelte."""
    gefunden: list[tuple[str, str | None]] = []

    def dazu(n: str, dienst: str | None):
        n = n.strip().upper()
        if sum(c.isdigit() for c in n) < 8 or len(set(n)) < 4:
            return
        if any(n == g[0] for g in gefunden):
            return
        gefunden.append((n, dienst))

    for dienst, muster in NUMMER_FORM:
        for m in muster.finditer(text):
            dazu(m.group(1), dienst)
    for link in links:
        for muster in (NUMMER_LINK, NUMMER_PFAD):
            for m in muster.finditer(link):
                dazu(m.group(1), None)
    for m in NUMMER_STICHWORT.finditer(text):
        dazu(m.group(1), None)
    return gefunden


def _dienst_der_nummer(n: str) -> str | None:
    for dienst, muster in NUMMER_FORM:
        if muster.fullmatch(n) or muster.search(n):
            return dienst
    return None


def _stand_in(satz: str) -> str | None:
    for stand, muster in STAENDE:
        if any(m.search(satz) for m in muster):
            return stand
    return None


VORRANG = [s for s, _ in STAENDE]


def stand_erkennen(betreff: str, text: str) -> tuple[str | None, str]:
    """(stand, satz) aus Betreff und Textanfang.

    Im Text zaehlt der erste Satz mit einem Stand und die drei danach --
    weiter unten stehen allgemeine Erklaerungen und Werbung. Aus Betreff
    und diesem Fenster gewinnt der Stand mit dem hoechsten Vorrang
    ("wird heute zugestellt" schlaegt "ist unterwegs").
    """
    kandidaten = []
    s = _stand_in(betreff or "")
    if s:
        kandidaten.append((s, betreff))
    saetze = _saetze((text or "")[:KOPF_ZEICHEN])
    for i, satz in enumerate(saetze):
        if _stand_in(satz):
            for nachbar in saetze[i:i + 4]:
                s = _stand_in(nachbar)
                if s:
                    kandidaten.append((s, nachbar))
            break
    if not kandidaten:
        return None, ""
    stand, satz = min(kandidaten, key=lambda k: VORRANG.index(k[0]))
    return stand, " ".join(satz.split())[:200]


# --- Liefertag ---------------------------------------------------------------

TAG_STICHWORT = (r"(?:voraussichtlich|zustellung|zugestellt|lieferung|geliefert|"
                 r"liefertermin|lieferdatum|zustelltag|ankunft|ankommen|erwartet|"
                 r"kommt|erhalten sie|erhältst du|eintreffen|arriving|delivery|"
                 r"zustellzeitraum|lieferzeitraum|liefertag)")
MONAT_RE = "|".join(MONATE + ["Maerz", "Jan", "Feb", "Mär", "Apr", "Jun", "Jul",
                              "Aug", "Sep", "Sept", "Okt", "Nov", "Dez"])
WOCHENTAG_RE = "|".join(WOCHENTAGE)


def _monat(wort: str) -> int | None:
    w = wort.lower().replace("ae", "ä")[:3]
    for i, m in enumerate(MONATE):
        if m.lower()[:3] == w:
            return i + 1
    return None


def _jahr_raten(tag: int, monat: int, bezug: date) -> date | None:
    for jahr in (bezug.year, bezug.year + 1, bezug.year - 1):
        try:
            d = date(jahr, monat, tag)
        except ValueError:
            continue
        if -60 <= (d - bezug).days <= 300:
            return d
    return None


def _datum_aus(stueck: str, bezug: date) -> list[date]:
    tage: list[date] = []
    for m in re.finditer(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})?", stueck):
        t, mo, j = int(m.group(1)), int(m.group(2)), m.group(3)
        try:
            if j:
                jj = int(j) + (2000 if len(j) == 2 else 0)
                tage.append(date(jj, mo, t))
            else:
                d = _jahr_raten(t, mo, bezug)
                if d:
                    tage.append(d)
        except ValueError:
            pass
    for m in re.finditer(rf"\b(\d{{1,2}})\.?\s+({MONAT_RE})\.?\b(?:\s+(\d{{4}}))?",
                         stueck, re.I):
        mo = _monat(m.group(2))
        if not mo:
            continue
        try:
            d = (date(int(m.group(3)), mo, int(m.group(1))) if m.group(3)
                 else _jahr_raten(int(m.group(1)), mo, bezug))
        except ValueError:
            d = None
        if d:
            tage.append(d)
    return tage


def tag_erkennen(betreff: str, text: str, bezug: date) -> dict:
    """{"erwartet": iso|None, "bis": iso|None, "zeitfenster": str|None}."""
    kopf = (betreff or "") + "\n" + "\n".join(_saetze((text or "")[:KOPF_ZEICHEN]))
    raus = {"erwartet": None, "bis": None, "zeitfenster": None}
    tage: list[date] = []
    for m in re.finditer(TAG_STICHWORT, kopf, re.I):
        stueck = kopf[m.end(): m.end() + 70]
        stueck = stueck.split("\n\n")[0]
        tage = _datum_aus(stueck, bezug)
        if tage:
            break
        w = re.match(r"[^\n]{0,25}?\b(heute|übermorgen|morgen|today|tomorrow)\b",
                     stueck, re.I)
        if w:
            wort = w.group(1).lower()
            plus = {"heute": 0, "today": 0, "morgen": 1, "tomorrow": 1,
                    "übermorgen": 2}[wort]
            tage = [bezug + timedelta(days=plus)]
            break
        w = re.match(rf"[^\n]{{0,25}}?\b({WOCHENTAG_RE})\b", stueck, re.I)
        if w:
            ziel = [x.lower() for x in WOCHENTAGE].index(w.group(1).lower())
            tage = [bezug + timedelta(days=(ziel - bezug.weekday()) % 7)]
            break
    if not tage:
        # "kommt morgen", "Lieferung morgen" stehen oft ohne Datum davor.
        w = re.search(r"\b(morgen|übermorgen)\b", betreff or "", re.I)
        if w:
            tage = [bezug + timedelta(days=1 if w.group(1).lower() == "morgen" else 2)]
    if tage:
        raus["erwartet"] = tage[0].isoformat()
        if len(tage) > 1 and tage[1] > tage[0]:
            raus["bis"] = tage[1].isoformat()
    f = re.search(r"zwischen\s+(\d{1,2})(?:[:.](\d{2}))?\s*(?:Uhr\s+)?und\s+"
                  r"(\d{1,2})(?:[:.](\d{2}))?\s*Uhr", kopf, re.I) or \
        re.search(r"\b(\d{1,2}):(\d{2})\s*(?:Uhr\s*)?[-–]\s*(\d{1,2}):(\d{2})\s*Uhr", kopf)
    if f:
        a = f.group(1) + (f":{f.group(2)}" if f.group(2) and f.group(2) != "00" else "")
        b = f.group(3) + (f":{f.group(4)}" if f.group(4) and f.group(4) != "00" else "")
        raus["zeitfenster"] = f"zwischen {a} und {b} Uhr"
    return raus


# --- Gesamtauswertung --------------------------------------------------------

def mail_auswerten(mail: dict) -> dict | None:
    """Eine Mail -> eine Paketmeldung oder None.

    mail: {"kennung", "konto", "absender", "betreff", "text", "links",
           "zeit" (Unix-Sekunden)}
    """
    absender = mail.get("absender") or ""
    betreff = " ".join((mail.get("betreff") or "").split())
    text = _saeubern(mail.get("text") or "")
    links = mail.get("links") or []
    zeit = float(mail.get("zeit") or time.time())
    bezug = datetime.fromtimestamp(zeit).date()

    dienst_absender = _dienst_vom_absender(absender)
    if BETREFF_NEIN.search(betreff) and not dienst_absender:
        return None
    if re.search(r"retoure|rücksendung|rückversand|\breturn", betreff, re.I):
        return None

    kopf = text[:KOPF_ZEICHEN]
    stand, satz = stand_erkennen(betreff, kopf)
    nummern = _nummern(kopf + "\n" + text[KOPF_ZEICHEN:KOPF_ZEICHEN * 2], links)
    dienst_text = _dienst_im_text(betreff + "\n" + kopf)

    # Ist das ueberhaupt eine Versandmail? Es braucht einen Versanddienst
    # (Absender oder genannt) bzw. eine Sendungsnummer UND einen Stand.
    # Ohne Dienst und Nummer ist "zur Abholung bereit" eher die Apotheke,
    # "unterwegs" eher der Lieferdienst mit Essen.
    if stand is None:
        return None
    if not (dienst_absender or dienst_text or nummern):
        return None
    nummer, dienst_nummer = (nummern[0] if nummern else (None, None))
    if nummer and not dienst_nummer:
        dienst_nummer = _dienst_der_nummer(nummer)
    dienst = dienst_nummer or (dienst_absender if dienst_absender != "amazon" else None) \
        or dienst_text or dienst_absender

    if dienst_absender and dienst_absender != "amazon":
        haendler = _haendler_im_text(betreff + "\n" + kopf)
    else:
        haendler = _haendler_sauber(_anzeigename(absender))
    if (haendler and dienst and dienst_absender != "amazon"
            and haendler.lower() == DIENSTE[dienst]["name"].lower()):
        haendler = None

    bestell = None
    m = BESTELLNUMMER.search(betreff + "\n" + kopf)
    if m:
        bestell = (m.group(1) or m.group(2) or "").upper() or None
        if bestell and nummer and bestell == nummer:
            bestell = None

    tag = tag_erkennen(betreff, kopf, bezug)
    if stand == "heute" and not tag["erwartet"]:
        tag["erwartet"] = bezug.isoformat()

    ort = None
    if stand == "abholbereit":
        o = ORT_ABHOLEN.search(satz) or ORT_ABHOLEN.search(kopf)
        if o:
            ort = o.group(1)

    return {
        "mail": mail.get("kennung"),
        "konto": mail.get("konto"),
        "zeit": zeit,
        "dienst": dienst,
        "nummer": nummer,
        "haendler": haendler or None,
        "ware": _ware(betreff, kopf),
        "bestellnummer": bestell,
        "stand": stand,
        "satz": satz,
        "ort": ort,
        "vom_haendler": dienst_absender in (None, "amazon"),
        **tag,
    }


def _neues_paket(m: dict) -> dict:
    return {"dienst": None, "nummer": None, "haendler": None, "ware": None,
            "bestellnummer": None, "stand": None, "satz": "", "ort": None,
            "stand_zeit": 0.0, "erwartet": None, "bis": None,
            "zeitfenster": None, "erste": m["zeit"], "zuletzt": m["zeit"],
            "quellen": [], "gemeldet": []}


def _passt(p: dict, m: dict) -> bool:
    if m["nummer"] and p.get("nummer") == m["nummer"]:
        return True
    if m["bestellnummer"] and p.get("bestellnummer") == m["bestellnummer"]:
        # Eine Bestellung kann in mehreren Paketen kommen: Ist die Nummer
        # schon eine andere, ist es ein anderes Paket.
        return not (m["nummer"] and p.get("nummer") and p["nummer"] != m["nummer"])
    if (not m["nummer"] and not m["bestellnummer"] and m["ware"]
            and p.get("ware") == m["ware"] and p.get("haendler") == m["haendler"]):
        return True
    return False


def _uebernehmen(p: dict, m: dict) -> None:
    for feld in ("nummer", "bestellnummer", "ware"):
        if m.get(feld) and not p.get(feld):
            p[feld] = m[feld]
    if m.get("dienst") and (not p.get("dienst") or p["dienst"] == "amazon"):
        p["dienst"] = m["dienst"]
    # Der Haendler aus einer Haendlermail schlaegt den aus einer
    # Dienstmail -- "Absender: Lager Sued GmbH" ist schlechter als der Shop.
    if m.get("haendler"):
        if m.get("vom_haendler"):
            p["haendler"] = m["haendler"]
            p["haendler_sicher"] = True
        elif not p.get("haendler_sicher"):
            p["haendler"] = m["haendler"]
    p["zuletzt"] = max(p.get("zuletzt") or 0, m["zeit"])
    p["erste"] = min(p.get("erste") or m["zeit"], m["zeit"])
    if m.get("mail") and m["mail"] not in p["quellen"]:
        p["quellen"].append(m["mail"])

    alt = p.get("stand")
    neuer = m["zeit"] >= (p.get("stand_zeit") or 0)
    if alt is None:
        uebernehmen = True
    elif alt == "zugestellt":
        uebernehmen = False
    elif alt == "abholbereit":
        uebernehmen = m["stand"] == "zugestellt"
    else:
        uebernehmen = neuer or RANG[m["stand"]] >= RANG["abholbereit"]
    if uebernehmen:
        p["stand"] = m["stand"]
        p["satz"] = m.get("satz") or ""
        p["stand_zeit"] = m["zeit"]
        if m.get("ort"):
            p["ort"] = m["ort"]
    if m.get("erwartet") and (neuer or not p.get("erwartet")):
        p["erwartet"], p["bis"] = m["erwartet"], m.get("bis")
        p["zeitfenster"] = m.get("zeitfenster")


def zusammenfuehren(pakete: dict, meldungen: list[dict]) -> dict:
    """Paketmeldungen (aus mail_auswerten) in den Bestand einordnen."""
    for m in sorted(meldungen, key=lambda x: x["zeit"]):
        treffer = [k for k, p in pakete.items() if _passt(p, m)]
        if treffer:
            schluessel = treffer[0]
            # Haendlermail mit Bestellnummer + Dienstmail mit Sendungsnummer
            # waren bisher zwei -- jetzt ist klar, dass es eins ist.
            for weiterer in treffer[1:]:
                anderes = pakete.pop(weiterer)
                for q in anderes.get("quellen", []):
                    if q not in pakete[schluessel]["quellen"]:
                        pakete[schluessel]["quellen"].append(q)
                for feld in ("nummer", "bestellnummer", "ware", "haendler", "dienst"):
                    if anderes.get(feld) and not pakete[schluessel].get(feld):
                        pakete[schluessel][feld] = anderes[feld]
                pakete[schluessel]["gemeldet"] = sorted(
                    set(pakete[schluessel]["gemeldet"]) | set(anderes.get("gemeldet", [])))
                if (anderes.get("stand_zeit") or 0) > pakete[schluessel].get("stand_zeit", 0):
                    for feld in ("stand", "satz", "stand_zeit", "erwartet", "bis",
                                 "zeitfenster", "ort"):
                        pakete[schluessel][feld] = anderes.get(feld)
        else:
            schluessel = ("n:" + m["nummer"] if m["nummer"] else
                          "b:" + m["bestellnummer"] if m["bestellnummer"] else
                          "m:" + str(m.get("mail") or m["zeit"]))
            pakete[schluessel] = _neues_paket(m)
        _uebernehmen(pakete[schluessel], m)
    return pakete


# --- Sichtbarkeit und Saetze -------------------------------------------------

def _heute() -> date:
    return date.today()


def sichtbar(p: dict, jetzt: float | None = None) -> bool:
    jetzt = jetzt or time.time()
    alter_tage = (jetzt - (p.get("stand_zeit") or p.get("zuletzt") or 0)) / 86400
    if p.get("stand") == "zugestellt":
        return alter_tage <= ZUGESTELLT_ZEIGEN_TAGE
    if p.get("stand") == "abholbereit":
        return alter_tage <= ABHOLBEREIT_ZEIGEN_TAGE
    return alter_tage <= TAGE_ZURUECK


def bezeichnung(p: dict) -> str:
    dienst = DIENSTE.get(p.get("dienst") or "", {}).get("name")
    haendler = p.get("haendler")
    ware = p.get("ware")
    if ware and haendler:
        s = f"{ware} von {haendler}"
    elif ware:
        s = ware
    elif haendler:
        s = f"ein Paket von {haendler}"
    elif dienst:
        s = f"ein {dienst}-Paket"
    else:
        s = "ein Paket"
    if dienst and (ware or haendler) and dienst.lower() != (haendler or "").lower():
        s += f" ({dienst})"
    return s


def _tag_text(iso: str | None, heute: date) -> str | None:
    if not iso:
        return None
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return None
    diff = (d - heute).days
    if diff == 0:
        return "heute"
    if diff == 1:
        return "morgen"
    if diff == 2:
        return "übermorgen"
    if diff == -1:
        return "gestern"
    if 2 < diff <= 6:
        return f"am {WOCHENTAGE[d.weekday()]}"
    return f"am {WOCHENTAGE[d.weekday()]}, {d.day}. {MONATE[d.month - 1]}"


def ort_text(ort: str | None) -> str:
    """'Packstation 123' -> 'in der Packstation 123', 'Paketshop' -> 'im Paketshop'."""
    if not ort:
        return ""
    if re.match(r"(paket|parcel)shop", ort, re.I):
        return "im Paketshop"
    if re.match(r"postfiliale|filiale", ort, re.I):
        return "in der " + ort.replace("Postfiliale", "Filiale")
    return "in der " + ort


def _gross(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def stand_teile(p: dict, heute: date | None = None) -> tuple[str, str]:
    """("Kommt heute", ", zwischen 10 und 12 Uhr") -- Kopf und Nachsatz."""
    heute = heute or _heute()
    stand = p.get("stand")
    wann = _tag_text(p.get("erwartet"), heute)
    bis = _tag_text(p.get("bis"), heute)
    fenster = f", {p['zeitfenster']}" if p.get("zeitfenster") else ""
    stand_tag = datetime.fromtimestamp(p.get("stand_zeit") or 0).date()
    if stand == "zugestellt":
        nach = f" – {_tag_text(stand_tag.isoformat(), heute)} zugestellt"
        if re.search(r"nachbar", p.get("satz") or "", re.I):
            nach += " – beim Nachbarn abgegeben"
        return "Schon da", nach
    if stand == "abholbereit":
        return "Liegt zur Abholung bereit", (f" – {ort_text(p['ort'])}" if p.get("ort") else "")
    if stand == "heute" and stand_tag == heute:
        return "Kommt heute", fenster
    if stand == "heute":
        return ("Sollte schon da sein",
                f" – war für {_tag_text(stand_tag.isoformat(), heute) or 'neulich'} angekündigt")
    if stand == "problem":
        return "Problem", f" – {p.get('satz') or 'der Versanddienst meldet eine Störung'}"
    vorne = "Angekündigt" if stand == "angekuendigt" else "Unterwegs"
    if wann == "heute" and not bis:
        return "Kommt heute", fenster
    if wann and bis:
        return vorne, (f" – voraussichtlich zwischen {wann.replace('am ', '')} "
                       f"und {bis.replace('am ', '')}")
    if wann:
        if wann in ("gestern",) or (p.get("erwartet") or "") < heute.isoformat():
            return "Überfällig", f" – war für {wann.replace('am ', '')} angekündigt"
        return vorne, f" – voraussichtlich {wann}{fenster}"
    return vorne, " – noch ohne Liefertag"


def zeile(p: dict, heute: date | None = None, nummer: bool = False) -> str:
    vorne, nach = stand_teile(p, heute)
    s = f"{vorne}: {bezeichnung(p)}{nach}"
    if nummer and p.get("nummer"):
        s += f" [Sendungsnummer {p['nummer']}]"
    return s


def _ordnung(p: dict) -> tuple:
    folge = {"heute": 0, "abholbereit": 1, "problem": 2, "unterwegs": 3,
             "angekuendigt": 4, "zugestellt": 5}
    return (folge.get(p.get("stand"), 9), p.get("erwartet") or "9999")


# --- Speicher ----------------------------------------------------------------

def laden() -> dict:
    try:
        z = json.loads(DATEI.read_text(encoding="utf-8"))
        if z.get("fassung") == FASSUNG:
            return z
    except (OSError, ValueError):
        pass
    return {"fassung": FASSUNG, "letzter_abruf": 0, "gesehen": {}, "pakete": {},
            "abruf": {}}


def speichern(z: dict) -> None:
    DATEI.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATEI.with_suffix(".tmp")
    tmp.write_text(json.dumps(z, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(DATEI)


def aufraeumen(z: dict, jetzt: float) -> None:
    grenze = jetzt - (TAGE_ZURUECK + 9) * 86400
    z["gesehen"] = {k: t for k, t in z["gesehen"].items() if t >= grenze}
    for k in list(z["pakete"]):
        p = z["pakete"][k]
        if jetzt - (p.get("zuletzt") or 0) > OHNE_NACHRICHT_VERGESSEN_TAGE * 86400:
            del z["pakete"][k]


# --- Meldungen ---------------------------------------------------------------

def faellige_meldungen(z: dict, jetzt: float, erster_lauf: bool = False) -> list[tuple[str, str]]:
    """(titel, text) fuer jedes neue Ereignis -- und als gemeldet vermerken."""
    raus = []
    heute = datetime.fromtimestamp(jetzt).date()
    for p in z["pakete"].values():
        stand = p.get("stand")
        stand_tag = datetime.fromtimestamp(p.get("stand_zeit") or 0).date()
        if stand == "heute" and stand_tag == heute:
            ereignis = f"heute:{heute.isoformat()}"
            titel = "Paket kommt heute"
            text = f"{_gross(bezeichnung(p))} ist heute in Zustellung"
            text += f", {p['zeitfenster']}." if p.get("zeitfenster") else "."
        elif stand == "zugestellt":
            ereignis = "zugestellt"
            titel = "Paket ist da"
            text = f"{_gross(bezeichnung(p))} wurde zugestellt."
            if re.search(r"nachbar", p.get("satz") or "", re.I):
                text = f"{_gross(bezeichnung(p))} wurde beim Nachbarn abgegeben."
        elif stand == "abholbereit":
            ereignis = "abholbereit"
            titel = "Paket zum Abholen"
            text = f"{_gross(bezeichnung(p))} liegt zur Abholung bereit"
            text += f" {ort_text(p['ort'])}." if p.get("ort") else "."
        else:
            continue
        if ereignis in p["gemeldet"]:
            continue
        p["gemeldet"].append(ereignis)
        if erster_lauf or jetzt - (p.get("stand_zeit") or 0) > MELDEN_FRISCH_S:
            continue            # Vergangenheit: still vermerken
        raus.append((titel, text))
    return raus


# --- Abruf aus den Postfaechern ----------------------------------------------

def _gmail_text(nutzlast: dict) -> tuple[str, str]:
    """(klartext, html) aus einer Gmail-Nutzlast."""
    klar, roh = [], []

    def lauf(teil):
        mime = teil.get("mimeType", "")
        daten = (teil.get("body") or {}).get("data")
        if daten and mime.startswith("text/plain"):
            klar.append(base64.urlsafe_b64decode(daten).decode("utf-8", "replace"))
        elif daten and mime.startswith("text/html"):
            roh.append(base64.urlsafe_b64decode(daten).decode("utf-8", "replace"))
        for t in teil.get("parts") or []:
            lauf(t)

    lauf(nutzlast or {})
    return "\n".join(klar), "\n".join(roh)


async def _gmail_mails(seit: float, gesehen: dict, frei: int) -> tuple[list[dict], int, str | None]:
    from . import google
    if not google.bereit():
        return [], 0, "nicht angemeldet"
    dienst = await google._hole("gmail", "v1")
    if dienst is None:
        return [], 0, "Zugang abgelaufen"
    q = (f"after:{int(seit)} ("
         + " OR ".join(f"from:{a}" for a in GMAIL_ABSENDER) + " OR "
         + " OR ".join(f"subject:{b}" for b in GMAIL_BETREFF) + ")")
    liste = await asyncio.to_thread(
        lambda: dienst.users().messages().list(userId="me", q=q, maxResults=100).execute())
    treffer = liste.get("messages", [])
    raus = []
    for m in treffer:
        kennung = "g:" + m["id"]
        if kennung in gesehen or len(raus) >= frei:
            continue
        n = await asyncio.to_thread(
            lambda k=m["id"]: dienst.users().messages().get(
                userId="me", id=k, format="full").execute())
        kopf = {h.get("name", "").lower(): h.get("value", "")
                for h in (n.get("payload") or {}).get("headers", [])}
        klar, roh = _gmail_text(n.get("payload") or {})
        links: list[str] = []
        if roh:
            text_h, links = html_zu_text(roh)
            text = text_h if len(text_h) > len(klar) // 2 else klar
        else:
            text = klar
        raus.append({"kennung": kennung, "konto": "gmail",
                     "absender": kopf.get("from", ""), "betreff": kopf.get("subject", ""),
                     "text": text, "links": links,
                     "zeit": int(n.get("internalDate", 0)) / 1000 or time.time()})
    return raus, len(treffer), None


async def _outlook_mails(seit: float, gesehen: dict, frei: int) -> tuple[list[dict], int, str | None]:
    from . import microsoft
    if not microsoft.bereit():
        return [], 0, "nicht angemeldet"
    ab = datetime.fromtimestamp(seit, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = "/me/messages"
    params = {"$filter": f"receivedDateTime ge {ab}",
              "$select": "id,subject,from,receivedDateTime,bodyPreview",
              "$top": "100", "$orderby": "receivedDateTime desc"}
    kandidaten, seiten = [], 0
    try:
        while url and seiten < 10:
            daten = await microsoft._graph("GET", url, params=params)
            params, seiten = None, seiten + 1
            for m in daten.get("value", []):
                von = (m.get("from") or {}).get("emailAddress") or {}
                kurz = " ".join([von.get("name", ""), von.get("address", ""),
                                 m.get("subject") or ""])
                if VORFILTER.search(kurz):
                    kandidaten.append(m)
            url = daten.get("@odata.nextLink")
    except microsoft.KeinZugang:
        return [], 0, "Zugang abgelaufen"
    raus = []
    for m in kandidaten:
        kennung = "o:" + m["id"]
        if kennung in gesehen or len(raus) >= frei:
            continue
        voll = await microsoft._graph(
            "GET", f"/me/messages/{m['id']}", params={"$select": "body"},
            kopf={"Prefer": 'outlook.body-content-type="html"'})
        body = (voll.get("body") or {})
        if body.get("contentType") == "html":
            text, links = html_zu_text(body.get("content") or "")
        else:
            text, links = body.get("content") or "", []
        von = (m.get("from") or {}).get("emailAddress") or {}
        try:
            zeit = datetime.fromisoformat(
                m["receivedDateTime"].replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError):
            zeit = time.time()
        raus.append({"kennung": kennung, "konto": "outlook",
                     "absender": f"{von.get('name', '')} <{von.get('address', '')}>",
                     "betreff": m.get("subject") or "", "text": text,
                     "links": links, "zeit": zeit})
    return raus, len(kandidaten), None


_laeuft: asyncio.Task | None = None
_schloss: asyncio.Lock | None = None


async def abrufen(senden=None, voll: bool = False) -> dict:
    """Postfaecher lesen, Bestand fortschreiben, Neues melden.

    Gibt eine kleine Zusammenfassung zurueck (Zahlen, keine Inhalte).
    """
    global _schloss
    if _schloss is None:
        _schloss = asyncio.Lock()
    async with _schloss:
        z = laden()
        jetzt = time.time()
        erster_lauf = not z["letzter_abruf"]
        grenze = jetzt - TAGE_ZURUECK * 86400
        seit = grenze if (voll or erster_lauf) else max(grenze, z["letzter_abruf"] - 2 * 86400)
        bericht = {"gelesen": 0, "kandidaten": 0, "versandmails": 0, "fehler": {}}
        meldungen = []
        frei = MAILS_JE_LAUF
        for name, holer in (("gmail", _gmail_mails), ("outlook", _outlook_mails)):
            try:
                mails, kandidaten, fehler = await holer(seit, z["gesehen"], frei)
            except Exception as e:  # ein Postfach darf das andere nicht stoppen
                mails, kandidaten, fehler = [], 0, type(e).__name__
            if fehler:
                bericht["fehler"][name] = fehler
            bericht["kandidaten"] += kandidaten
            frei -= len(mails)
            for mail in mails:
                bericht["gelesen"] += 1
                z["gesehen"][mail["kennung"]] = mail["zeit"]
                try:
                    m = mail_auswerten(mail)
                except Exception:
                    m = None
                if m:
                    meldungen.append(m)
        bericht["versandmails"] = len(meldungen)
        zusammenfuehren(z["pakete"], meldungen)
        aufraeumen(z, jetzt)
        neu = faellige_meldungen(z, jetzt, erster_lauf=erster_lauf)
        z["letzter_abruf"] = jetzt
        z["abruf"] = {"zeit": jetzt, **{k: v for k, v in bericht.items()}}
        speichern(z)
        if senden:
            for titel, text in neu:
                try:
                    senden(titel, text, "meldung")
                except Exception:
                    pass
        bericht["meldungen"] = len(neu)
        bericht["pakete"] = sum(1 for p in z["pakete"].values() if sichtbar(p, jetzt))
        return bericht


def takt_anstossen(senden=None) -> None:
    """Aus der Leitstand-Schleife: alle ABRUF_ALLE_S einen Abruf starten.

    Kehrt sofort zurueck; der Abruf laeuft als eigene Aufgabe.
    """
    global _laeuft
    if _laeuft is not None and not _laeuft.done():
        return
    try:
        letzter = laden().get("letzter_abruf") or 0
    except Exception:
        letzter = 0
    if time.time() - letzter < ABRUF_ALLE_S:
        return

    async def lauf():
        try:
            b = await abrufen(senden)
            if b.get("meldungen") or b.get("versandmails"):
                print(f"  Pakete: {b['versandmails']} Versandmails, "
                      f"{b['pakete']} Pakete, {b['meldungen']} Meldungen")
        except Exception as e:
            print(f"  Pakete-Abruf ging nicht: {type(e).__name__}")

    _laeuft = asyncio.get_running_loop().create_task(lauf())


# --- Fuer den Ueberblick (Etappe 1) -------------------------------------------

def ueberblick_zeilen(morgen: bool = False) -> list[str]:
    """Kurze Klartext-Zeilen fuer den Morgen- bzw. Abend-Ueberblick.

    morgen=False: was heute kommt, was zum Abholen bereitliegt, Probleme.
    morgen=True:  was morgen erwartet wird (und was noch abzuholen ist).
    Leere Liste, wenn nichts ansteht. Liest nur den Speicher, kein Netz.
    """
    z = laden()
    jetzt = time.time()
    heute = _heute()
    ziel = heute + timedelta(days=1 if morgen else 0)
    raus = []
    for p in sorted(z["pakete"].values(), key=_ordnung):
        if not sichtbar(p, jetzt):
            continue
        stand = p.get("stand")
        stand_tag = datetime.fromtimestamp(p.get("stand_zeit") or 0).date()
        was = bezeichnung(p)
        if stand == "abholbereit":
            ort = f" – {ort_text(p['ort'])}" if p.get("ort") else ""
            raus.append(f"Zum Abholen: {was}{ort}")
        elif stand == "problem":
            if not morgen:
                raus.append(f"Problem: {was}")
        elif stand in ("heute", "unterwegs", "angekuendigt"):
            erwartet = p.get("erwartet")
            if stand == "heute" and stand_tag == heute and not morgen:
                fenster = f", {p['zeitfenster']}" if p.get("zeitfenster") else ""
                raus.append(f"Heute kommt: {was}{fenster}")
            elif erwartet == ziel.isoformat() and stand != "heute":
                raus.append(f"{'Morgen' if morgen else 'Heute'} kommt: {was}")
            elif (not morgen and erwartet and erwartet < heute.isoformat()
                  and stand in ("heute", "unterwegs")):
                raus.append(f"Überfällig: {was}")
    return raus


# --- Werkzeug ----------------------------------------------------------------

def _blatt(pakete: list[dict], heute: date) -> str:
    zeilen = ["| Was | Stand | |", "|---|---|---|"]
    for p in pakete:
        d = DIENSTE.get(p.get("dienst") or "", {})
        link = ""
        if p.get("nummer") and d.get("verfolgen"):
            link = f"[verfolgen]({d['verfolgen'].format(n=p['nummer'])})"
        vorne, nach = stand_teile(p, heute)
        stand = (vorne + nach).replace(" – ", ", ").replace("|", "/")
        zeilen.append(f"| {_gross(bezeichnung(p)).replace('|', '/')} | {stand} | {link} |")
    return "\n".join(zeilen)


def werkzeuge(protokoll=None, leuchten=None) -> list:

    @tool(
        "pakete",
        "Sagt, welche Pakete unterwegs sind und wann sie kommen — erkannt aus "
        "den Versandmails in Gmail und Outlook (DHL, Hermes, DPD, GLS, UPS, "
        "Amazon und Händlermails). Benutze das bei 'wann kommt mein Paket', "
        "'kommt heute was', 'ist mein Paket schon da', 'liegt was in der "
        "Filiale'. Antworte in Klartext: was, von wem, wann. Sendungsnummern "
        "nur, wenn Sascha ausdrücklich danach fragt (dann nummern=true). "
        "Nur lesen: Es wird keine Mail verändert.",
        {"type": "object", "properties": {
            "nummern": {"type": "boolean",
                        "description": "Sendungsnummern mitliefern – nur auf ausdrückliche Nachfrage."},
            "neu_suchen": {"type": "boolean",
                           "description": "Postfächer jetzt neu durchsehen, auch wenn der letzte Blick frisch ist."}}},
    )
    async def pakete_werkzeug(args):
        if leuchten:
            leuchten("E-Mail")
        z = laden()
        hinweis = ""
        if args.get("neu_suchen") or time.time() - (z.get("letzter_abruf") or 0) > FRISCH_FUER_FRAGE_S:
            try:
                await asyncio.wait_for(asyncio.shield(abrufen(_push_senden())), FRAGE_WARTEN_S)
            except asyncio.TimeoutError:
                hinweis = ("(Die Postfächer werden noch durchgesehen – das hier ist "
                           "der Stand vom letzten Blick.)")
            except Exception:
                hinweis = "(Die Postfächer ließen sich gerade nicht durchsehen.)"
            z = laden()
        fehler = (z.get("abruf") or {}).get("fehler") or {}
        if fehler:
            namen = {"gmail": "Gmail", "outlook": "Outlook"}
            hinweis += (" (Nicht erreichbar: "
                        + ", ".join(namen.get(k, k) for k in fehler) + ".)")
        heute = _heute()
        liste = sorted((p for p in z["pakete"].values() if sichtbar(p)), key=_ordnung)
        if not liste:
            text = ("In den Mails der letzten drei Wochen ist kein Paket unterwegs "
                    "und keins angekündigt.")
            return {"content": [{"type": "text", "text": (text + " " + hinweis).strip()}]}
        nummern = bool(args.get("nummern"))
        text = "\n".join(zeile(p, heute, nummer=nummern) for p in liste)
        try:
            from .. import anzeige as anzeige_modul
            sicht = anzeige_modul.aktuelle()
            if sicht is not None and sicht.ueber_netz():
                sicht.blatt("pakete", sorte="markdown", titel="Pakete",
                            inhalt=_blatt(liste, heute), sekunden=900.0)
                text += "\n(Blatt 'Pakete' mit Links zur Sendungsverfolgung liegt in der App.)"
        except Exception:
            pass
        return {"content": [{"type": "text", "text": (text + "\n" + hinweis).strip()}]}

    return [pakete_werkzeug]


def _push_senden():
    try:
        from ..netz import push
        return push.benachrichtigen
    except Exception:
        return None

"""Mitteilungen vom Handy: lesen, zusammenfassen, beantworten (seit 06.12.2026).

Fahrplan Etappe 5. Vertrag mit der App:
einsatz/AENDERUNG-APP-MITTEILUNGEN-2026-12-06.md.

WAS HIER LIEGT -- UND WIE LANGE

    mitteilungen.json  was das Handy eingeliefert hat (WhatsApp, SMS, Signal,
                       Telegram, Mails, verpasste Anrufe ...). Daten DRITTER:
                       hoechstens HALTEN_S (48 h), dann weg -- beim naechsten
                       Lesen/Schreiben und spaetestens im Stundentakt (wache()).
                       Nie ins Gedaechtnis; das tut nur Sascha selbst mit
                       "merk dir ...".
    regeln.json        Saschas Wichtig-Regeln ("sag mir sofort, wenn Mama
                       schreibt"). Das sind SEINE Einstellungen, sie bleiben.

    Ordner 0700, Dateien 0600: nur der Sarvis-Prozess liest sie. Der Kopf
    kommt nur ueber die Werkzeuge heran; der Ordner steht dazu in
    orte.FRAGEN_TROTZ_FREI, damit ein Read/Grep nicht still hineinsieht.

WAS NIE ANKOMMT (die App filtert, der Server filtert noch einmal)

    - Einmal-Codes: TAN, 2FA, Anmelde-/Bestaetigungscodes. Die App erkennt sie
      schon auf dem Handy und schickt sie nicht. Kommt doch einer an, wirft
      ihn einmal_code() hier weg; gezaehlt wird nur die Anzahl.
    - Sarvis' eigene Mitteilungen, laufende/stille Systemmeldungen (Laden,
      Downloads, Dienste, Medienwiedergabe).

ANTWORTEN

Ueber die Antwortfunktion der Mitteilung (RemoteInput) auf dem Handy, das sie
eingeliefert hat -- nur dieses kann es. Draht: "mitteilung_antworten" an
genau dieses Geraet, Rueckmeldung als "antwort" mit ergebnis gesendet / weg /
aus / fehler. Ist die Mitteilung auf dem Handy weg, sagt Sarvis das ehrlich.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
from pathlib import Path
from uuid import uuid4

from . import config

log = logging.getLogger("sarvis.mitteilungen")

ORDNER: Path = config.DATEN / "mitteilungen"

HALTEN_S = 48 * 3600          # Daten Dritter: hoechstens 48 Stunden
TAKT_S = 3600                 # Aufraeumtakt, auch wenn nichts eingeht
ANTWORT_S = 12.0              # so lange wartet der Server auf das Handy
MAX_EINTRAEGE = 3000          # Obergrenze im Speicher (aelteste fliegen)
MAX_BUENDEL = 200             # Mitteilungen je Einlieferung
MAX_NACHRICHTEN = 12          # Einzelnachrichten je Mitteilung
MAX_TEXT = 2000               # Zeichen je Text
WICHTIG_RUHE_S = 120          # je Unterhaltung hoechstens eine Sofortmeldung so oft
WICHTIG_FRISCH_S = 15 * 60    # aeltere Nachrichten (Abgleich nach Neuverbinden) melden nicht

# Sarvis' eigene App -- die App filtert sie selbst, der Server zur Sicherheit auch.
EIGENE_PAKETE = {"de.techartist.sarvis"}
# Reine Systemmeldungen. Bewusst exakte Paketnamen: "com.google.android.gm"
# ist Gmail und soll durch.
SYSTEM_PAKETE = {
    "android", "com.android.systemui", "com.android.providers.downloads",
    "com.android.vending", "com.google.android.gms", "com.android.settings",
    "com.samsung.android.lool", "com.miui.securitycenter", "com.android.bluetooth",
    # Seit 07.12.2026 (am S26 Ultra beobachtet): "Screenshot gespeichert",
    # Bildschirmaufnahme, Android Auto verbunden, Modi und Routinen,
    # Digitales Wohlbefinden -- Hinweise des Geraets, keine Nachrichten.
    "com.samsung.android.app.smartcapture", "com.samsung.android.app.screenrecorder",
    "com.google.android.projection.gearhead", "com.samsung.android.app.routines",
    "com.samsung.android.forest", "com.google.android.apps.wellbeing",
}
# Android Notification.CATEGORY_* fuer stille Meldungen
SYSTEM_KATEGORIEN = {"progress", "service", "transport", "sys", "status",
                     "navigation", "stopwatch", "workout", "location_sharing",
                     "alarm"}   # klingelnder Wecker/Routine: nichts "Verpasstes"
ANRUF_KATEGORIEN = {"missed_call"}

_sperre = threading.RLock()
_ruf: dict = {"sagen": None, "melden": None}
_zuletzt_gemeldet: dict[str, float] = {}


# --- Einmal-Codes --------------------------------------------------------------

_CODE_WORT = re.compile(
    r"(?<![a-zäöüß])(?:"
    r"m?tan|sms-?tan|push-?tan|photo-?tan|chip-?tan|otp|2fa|pin|passcode|"
    r"einmal(?:passwort|kennwort|code)|"
    r"(?:bestätigungs|bestaetigungs|sicherheits|verifizierungs|verifikations|"
    r"anmelde|login|zugangs|freigabe|authentifizierungs|aktivierungs|"
    r"autorisierungs|prüf|pruef|registrierungs)[-\s]?(?:code|nummer|pin|kennwort|passwort)|"
    r"(?:verification|security|login|sign-?in|one[-\s]?time|confirmation|"
    r"authentication|access|auth)\s+(?:code|pin|password|passcode)|"
    r"code"
    r")(?![a-zäöüß])", re.I)
# 4-8 Ziffern, auch "123-456", "123 456" oder "G-482913"
_CODE_ZAHL = re.compile(r"(?<!\d)(?<!\d[.,:/])(?:[A-Z]{1,3}-)?\d{3,4}[-\s]?\d{1,4}(?!\d|[.,:/]\d)|"
                        r"(?<!\d)(?<!\d[.,:/])\d{4,8}(?!\d|[.,:/]\d)")


def einmal_code(text: str) -> bool:
    """Sieht der Text nach TAN/2FA/Anmeldecode aus? Dann wird er verworfen.

    Lieber einmal zu viel: Ein verschluckter Tuercode vom Nachbarn ist
    aergerlich, ein Bankcode auf dem Server waere ein Fehler.
    """
    t = str(text or "")
    if not t:
        return False
    if not _CODE_WORT.search(t):
        return False
    return any(len(re.sub(r"\D", "", m.group(0))) >= 4 for m in _CODE_ZAHL.finditer(t))


# --- Speicher -------------------------------------------------------------------

def _datei(name: str) -> Path:
    return ORDNER / name


def _ordner() -> None:
    ORDNER.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(ORDNER, 0o700)
    except OSError:
        pass


def _lesen(name: str, vorgabe):
    try:
        return json.loads(_datei(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vorgabe


def _schreiben(name: str, daten) -> None:
    _ordner()
    ziel = _datei(name)
    tmp = ziel.with_name(ziel.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    tmp.replace(ziel)


def _leer() -> dict:
    return {"eintraege": {}, "verworfen": {"codes": 0, "system": 0}}


def _laden() -> dict:
    d = _lesen("mitteilungen.json", None)
    if not isinstance(d, dict) or not isinstance(d.get("eintraege"), dict):
        d = _leer()
    d.setdefault("verworfen", {"codes": 0, "system": 0})
    return d


def _verfallen(d: dict, jetzt: float | None = None) -> int:
    """Alles, was aelter als 48 h ist, raus. Gibt die Zahl entfernter zurueck."""
    jetzt = jetzt or time.time()
    grenze = jetzt - HALTEN_S
    weg = 0
    for k in list(d["eintraege"]):
        e = d["eintraege"][k]
        if _system(e):          # Regel nachgeschaerft: Altbestand mit raus
            del d["eintraege"][k]
            weg += 1
            continue
        e["nachrichten"] = [n for n in e.get("nachrichten") or [] if n.get("zeit", 0) >= grenze]
        e["geantwortet"] = [a for a in e.get("geantwortet") or [] if a.get("zeit", 0) >= grenze]
        if _juengste(e) < grenze:
            del d["eintraege"][k]
            weg += 1
    if len(d["eintraege"]) > MAX_EINTRAEGE:
        alt = sorted(d["eintraege"], key=lambda k: _juengste(d["eintraege"][k]))
        for k in alt[: len(d["eintraege"]) - MAX_EINTRAEGE]:
            del d["eintraege"][k]
            weg += 1
    return weg


def _juengste(e: dict) -> float:
    z = [float(e.get("zeit") or 0)] + [float(n.get("zeit") or 0) for n in e.get("nachrichten") or []]
    return max(z)


def aufraeumen() -> int:
    """Verfall anwenden und speichern (Takt und Pruefskript)."""
    with _sperre:
        d = _laden()
        weg = _verfallen(d)
        if weg:
            _schreiben("mitteilungen.json", d)
        return weg


def alle_vergessen(app: str = "", person: str = "") -> int:
    """Gespeicherte Mitteilungen loeschen -- alle, einer App oder einer Person."""
    with _sperre:
        d = _laden()
        vorher = len(d["eintraege"])
        if not app and not person:
            d["eintraege"] = {}
        else:
            for k in list(d["eintraege"]):
                e = d["eintraege"][k]
                if app and not _app_passt(e, app):
                    continue
                if person and not _name_passt(_unterhaltung(e), person) \
                        and not any(_name_passt(n.get("von", ""), person) for n in e.get("nachrichten") or []):
                    continue
                del d["eintraege"][k]
        _schreiben("mitteilungen.json", d)
        return vorher - len(d["eintraege"])


# --- Einliefern -------------------------------------------------------------------

def _text(x, n: int = MAX_TEXT) -> str:
    return " ".join(str(x or "").split())[:n]


def _schluessel(x) -> str:
    """Der Android-Schluessel einer Mitteilung -- UNVERAENDERT (07.12.2026).

    Er geht beim Antworten genau so ans Handy zurueck, und das sucht die
    Mitteilung damit. WhatsApp-Schluessel tragen ein Zeilenende im Tag
    ("…6KY=\n|10383"); _text() machte daraus ein Leerzeichen, das Handy fand
    die Mitteilung nicht mehr und meldete "weg". Deshalb nichts glaetten,
    nichts kuerzen: zu lang oder leer heisst verwerfen.
    """
    s = str(x or "")
    return s if s.strip() and len(s) <= 500 else ""


def _zeit(x, jetzt: float) -> float:
    try:
        z = float(x)
    except (TypeError, ValueError):
        return jetzt
    if z > 1e12:                 # Millisekunden (Android postTime)
        z /= 1000.0
    return min(z, jetzt)


def _unterhaltung(e: dict) -> str:
    return e.get("unterhaltung") or e.get("titel") or e.get("app_name") or "?"


def _ukey(e: dict) -> str:
    return f"{e.get('app')}|{_fold(_unterhaltung(e))}"


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w ]+", " ", s).split())


def _name_passt(name: str, suche: str) -> bool:
    a, b = _fold(name), _fold(suche)
    if not a or not b:
        return False
    return a == b or f" {b} " in f" {a} " or (len(b) >= 3 and a.startswith(b))


def _app_passt(e: dict, app: str) -> bool:
    a = _fold(app)
    return bool(a) and (a in _fold(e.get("app_name", "")) or a == _fold(e.get("app", ""))
                        or (a == "sms" and "messag" in _fold(e.get("app", ""))))


def _system(m: dict) -> bool:
    paket = str(m.get("app") or "")
    if paket in EIGENE_PAKETE or paket in SYSTEM_PAKETE:
        return True
    if m.get("laufend") or m.get("still"):
        return True
    return str(m.get("kategorie") or "") in SYSTEM_KATEGORIEN


def einliefern(geraet: str, buendel: list, entfernt: list | None = None,
               abgleich: bool = False, jetzt: float | None = None) -> dict:
    """Ein Buendel vom Handy aufnehmen. Gibt Zaehlung + ausgeloeste Wichtig-Meldungen.

    abgleich=True: Das Buendel ist ALLES, was gerade auf dem Handy steht
    (nach dem Einschalten oder Neuverbinden). Was von diesem Geraet nicht
    mehr dabei ist, gilt als "auf dem Handy weg".
    """
    jetzt = jetzt or time.time()
    grenze = jetzt - HALTEN_S
    neu = aktualisiert = codes = system = alt = 0
    meldungen: list[dict] = []
    with _sperre:
        d = _laden()
        regeln = _regeln_laden()
        gesehen = set()
        for m in (buendel or [])[:MAX_BUENDEL]:
            if not isinstance(m, dict):
                continue
            schluessel = _schluessel(m.get("schluessel"))
            if not schluessel:
                continue
            if _system(m):
                system += 1
                continue
            nachrichten = []
            codes_vorher = codes
            for n in (m.get("nachrichten") or [])[-MAX_NACHRICHTEN:]:
                if not isinstance(n, dict):
                    continue
                t = _text(n.get("text"))
                if not t:
                    continue
                if einmal_code(t):
                    codes += 1
                    continue
                nachrichten.append({"von": _text(n.get("von"), 120), "text": t,
                                    "zeit": _zeit(n.get("zeit"), jetzt)})
            text = _text(m.get("text"))
            titel = _text(m.get("titel"), 200)
            if einmal_code(text) or einmal_code(titel):
                codes += 1
                if not nachrichten:
                    continue
                text = ""
            zeit = _zeit(m.get("zeit"), jetzt)
            if not nachrichten and (codes > codes_vorher or (not text and not titel)):
                # Nur Codes drin (oder gar nichts): die ganze Mitteilung bleibt draussen
                continue
            e_neu = {
                "geraet": geraet, "schluessel": schluessel,
                "app": _text(m.get("app"), 120), "app_name": _text(m.get("app_name"), 60) or _text(m.get("app"), 60),
                "kategorie": _text(m.get("kategorie"), 40), "titel": titel, "text": text,
                "unterhaltung": _text(m.get("unterhaltung"), 200), "gruppe": bool(m.get("gruppe")),
                "kann_antworten": bool(m.get("kann_antworten")), "zeit": zeit, "eingang": jetzt,
                "weg": None, "nachrichten": nachrichten,
            }
            if _juengste(e_neu) < grenze:
                alt += 1
                continue
            k = f"{geraet}|{schluessel}"
            gesehen.add(k)
            vorher = d["eintraege"].get(k)
            if vorher is None:
                # Uebergang 07.12.2026: frueher geglaetteter Schluessel -> umziehen
                alt_k = f"{geraet}|{_text(schluessel, 300)}"
                if alt_k != k and alt_k in d["eintraege"]:
                    vorher = d["eintraege"].pop(alt_k)
            if vorher:
                bekannt = {(n.get("von"), n.get("text"), round(n.get("zeit", 0))) for n in vorher.get("nachrichten") or []}
                frische = [n for n in nachrichten if (n["von"], n["text"], round(n["zeit"])) not in bekannt]
                # Nachrichten zusammenfuehren: WhatsApp zeigt oft nur die letzten
                zusammen = (vorher.get("nachrichten") or []) + frische
                zusammen.sort(key=lambda n: n.get("zeit", 0))
                e_neu["nachrichten"] = zusammen[-40:]
                e_neu["geantwortet"] = vorher.get("geantwortet") or []
                e_neu["id"] = vorher.get("id")
                if not nachrichten and (text, titel) == (vorher.get("text"), vorher.get("titel")):
                    frisch_ohne = False
                else:
                    frisch_ohne = not nachrichten and text != vorher.get("text")
                aktualisiert += 1
            else:
                frische = list(nachrichten)
                frisch_ohne = not nachrichten
                e_neu["geantwortet"] = []
                e_neu["id"] = hashlib.sha1(k.encode()).hexdigest()[:10]
                neu += 1
            d["eintraege"][k] = e_neu
            # Wichtig-Regeln: nur auf wirklich neue, frische Nachrichten
            pruefen = [n for n in frische if n["zeit"] >= jetzt - WICHTIG_FRISCH_S]
            if frisch_ohne and zeit >= jetzt - WICHTIG_FRISCH_S:
                pruefen.append({"von": _unterhaltung(e_neu) if not e_neu["gruppe"] else "",
                                "text": text or titel, "zeit": zeit})
            for n in pruefen:
                treffer = _regel_treffer(regeln, e_neu, n)
                if treffer:
                    meldungen.append(_meldung(e_neu, n, treffer))
                    break
        for x in entfernt or []:
            s = _schluessel(x.get("schluessel") if isinstance(x, dict) else x)
            e = d["eintraege"].get(f"{geraet}|{s}")
            if e and not e.get("weg"):
                e["weg"] = {"zeit": jetzt, "grund": _text(x.get("grund") if isinstance(x, dict) else "", 30) or "weg"}
        if abgleich:
            for k, e in d["eintraege"].items():
                if e.get("geraet") == geraet and k not in gesehen and not e.get("weg"):
                    e["weg"] = {"zeit": jetzt, "grund": "abgleich"}
        d["verworfen"]["codes"] = int(d["verworfen"].get("codes", 0)) + codes
        d["verworfen"]["system"] = int(d["verworfen"].get("system", 0)) + system
        _verfallen(d, jetzt)
        _schreiben("mitteilungen.json", d)
    # Ruhezeit je Unterhaltung: Mama schreibt fuenf Nachrichten -> eine Meldung
    raus = []
    for mg in meldungen:
        if jetzt - _zuletzt_gemeldet.get(mg["ukey"], 0) < WICHTIG_RUHE_S:
            continue
        _zuletzt_gemeldet[mg["ukey"]] = jetzt
        raus.append(mg)
    return {"neu": neu, "aktualisiert": aktualisiert, "verworfen_codes": codes,
            "verworfen_system": system, "zu_alt": alt, "meldungen": raus}


# --- Lesen und gruppieren --------------------------------------------------------

def _ist_anruf(e: dict) -> bool:
    if e.get("kategorie") in ANRUF_KATEGORIEN:
        return True
    t = _fold(e.get("titel", ""))
    return ("dialer" in e.get("app", "") or "telecom" in e.get("app", "")) and \
        ("verpasst" in t or "missed" in t)


def uebersicht(stunden: float | None = None, app: str = "", person: str = "",
               nur_offen: bool = False, je_unterhaltung: int = 5,
               jetzt: float | None = None) -> dict:
    """Gut gruppierte Daten: je App, je Unterhaltung, neueste zuerst, mit Anzahl."""
    jetzt = jetzt or time.time()
    with _sperre:
        d = _laden()
        if _verfallen(d, jetzt):
            _schreiben("mitteilungen.json", d)
        eintraege = list(d["eintraege"].values())
        verworfen = dict(d["verworfen"])
    ab = jetzt - (float(stunden) * 3600 if stunden else HALTEN_S)
    unterhaltungen: dict[str, dict] = {}
    anrufe: dict[str, dict] = {}
    for e in eintraege:
        if _juengste(e) < ab:
            continue
        if app and not _app_passt(e, app):
            continue
        if nur_offen and e.get("weg"):
            continue
        name = _unterhaltung(e)
        nachrichten = [n for n in e.get("nachrichten") or [] if n.get("zeit", 0) >= ab]
        if not nachrichten:
            nachrichten = [{"von": "" if e.get("gruppe") else name,
                            "text": e.get("text") or e.get("titel") or "", "zeit": e.get("zeit", 0)}]
        if person and not _name_passt(name, person) \
                and not any(_name_passt(n.get("von", ""), person) for n in nachrichten):
            continue
        if _ist_anruf(e):
            wer = e.get("text") or e.get("unterhaltung") or e.get("titel") or "Unbekannt"
            a = anrufe.setdefault(_fold(wer), {"von": wer, "anzahl": 0, "letzte": 0})
            a["anzahl"] += max(1, _anruf_anzahl(e))
            a["letzte"] = max(a["letzte"], e.get("zeit", 0))
            continue
        k = _ukey(e)
        u = unterhaltungen.setdefault(k, {
            "app": e.get("app_name") or e.get("app"), "name": name, "gruppe": bool(e.get("gruppe")),
            "anzahl": 0, "letzte": 0, "kann_antworten": False, "noch_auf_handy": False,
            "nachrichten": [], "geantwortet": [], "_seen": set()})
        for n in nachrichten:
            sig = (n.get("von"), n.get("text"), round(n.get("zeit", 0)))
            if sig in u["_seen"]:
                continue
            u["_seen"].add(sig)
            u["nachrichten"].append(n)
        u["letzte"] = max(u["letzte"], _juengste(e))
        if not e.get("weg"):
            u["noch_auf_handy"] = True
            if e.get("kann_antworten"):
                u["kann_antworten"] = True
        u["geantwortet"] += [a for a in e.get("geantwortet") or [] if a.get("zeit", 0) >= ab]
    apps: dict[str, dict] = {}
    for u in unterhaltungen.values():
        u.pop("_seen", None)
        u["nachrichten"].sort(key=lambda n: -n.get("zeit", 0))
        u["anzahl"] = len(u["nachrichten"])
        u["nachrichten"] = u["nachrichten"][:je_unterhaltung]
        u["geantwortet"].sort(key=lambda a: -a.get("zeit", 0))
        a = apps.setdefault(u["app"], {"app": u["app"], "anzahl": 0, "letzte": 0, "unterhaltungen": []})
        a["anzahl"] += u["anzahl"]
        a["letzte"] = max(a["letzte"], u["letzte"])
        a["unterhaltungen"].append(u)
    liste = sorted(apps.values(), key=lambda a: -a["letzte"])
    for a in liste:
        a["unterhaltungen"].sort(key=lambda u: -u["letzte"])
    return {"apps": liste,
            "anrufe": sorted(anrufe.values(), key=lambda a: -a["letzte"]),
            "gesamt": sum(a["anzahl"] for a in liste),
            "verworfen_codes": int(verworfen.get("codes", 0)),
            "seit": ab}


def _anruf_anzahl(e: dict) -> int:
    m = re.search(r"(\d+)\s*(?:verpasste|missed)", e.get("titel", "") + " " + e.get("text", ""), re.I)
    return int(m.group(1)) if m else 1


def stand() -> dict:
    """Fuer die Einstellungen der App: was liegt gerade auf dem Server?"""
    with _sperre:
        d = _laden()
        if _verfallen(d):
            _schreiben("mitteilungen.json", d)
        eintraege = list(d["eintraege"].values())
    juengste = max((e.get("eingang", 0) for e in eintraege), default=0)
    aelteste = min((_juengste(e) for e in eintraege), default=0)
    je_app: dict[str, int] = {}
    pakete: dict[str, dict] = {}
    for e in eintraege:
        je_app[e.get("app_name") or e.get("app")] = je_app.get(e.get("app_name") or e.get("app"), 0) + 1
        # Wunsch der App (07.12.2026): Paketname dazu, fuer "Ausgenommene Apps"
        paket = str(e.get("app") or "")
        if paket:
            a = pakete.setdefault(paket, {"paket": paket, "name": e.get("app_name") or paket,
                                          "anzahl": 0})
            a["anzahl"] += 1
    return {"anzahl": len(eintraege), "je_app": je_app,
            "je_paket": sorted(pakete.values(), key=lambda a: -a["anzahl"]),
            "letzte_einlieferung": juengste or None,
            "verfaellt_ab": (aelteste + HALTEN_S) if aelteste else None,
            "halten_stunden": HALTEN_S // 3600,
            "verworfen_codes": int(d["verworfen"].get("codes", 0)),
            "regeln": len(regeln())}


# --- Antworten ---------------------------------------------------------------------

def ziel_finden(an: str, app: str = "") -> tuple[dict | None, str]:
    """Die Mitteilung, auf die geantwortet wird -- oder ein ehrlicher Satz, warum nicht.

    Gesucht wird die Unterhaltung (Name oder Absender), bei mehreren die
    neueste noch vorhandene Mitteilung mit Antwortfunktion.
    """
    an = str(an or "").strip()
    if not an:
        return None, "An wen soll die Antwort gehen?"
    with _sperre:
        d = _laden()
        _verfallen(d)
        eintraege = [e for e in d["eintraege"].values() if not _ist_anruf(e)]
    kandidaten = [e for e in eintraege if (not app or _app_passt(e, app)) and (
        _name_passt(_unterhaltung(e), an)
        or any(_name_passt(n.get("von", ""), an) for n in e.get("nachrichten") or []))]
    if not kandidaten:
        wo = f" auf {app}" if app else ""
        return None, (f"Von {an}{wo} habe ich in den letzten 48 Stunden keine Mitteilung. "
                      "Antworten kann ich nur auf eine Mitteilung, die auf dem Handy angekommen ist.")
    # Genau passender Name schlaegt Teiltreffer
    genau = [e for e in kandidaten if _fold(_unterhaltung(e)) == _fold(an)]
    if genau:
        kandidaten = genau
    gruppen: dict[str, list] = {}
    for e in kandidaten:
        gruppen.setdefault(_ukey(e), []).append(e)
    if len(gruppen) > 1:
        namen = sorted({f"{_unterhaltung(g[0])} ({g[0].get('app_name')})" for g in gruppen.values()})
        return None, f"Das passt auf mehrere: {', '.join(namen[:4])}. Wen meinst du?"
    liste = sorted(next(iter(gruppen.values())), key=lambda e: -_juengste(e))
    da = [e for e in liste if not e.get("weg")]
    if not da:
        e = liste[0]
        return None, (f"Die Mitteilung von {_unterhaltung(e)} ist auf dem Handy nicht mehr da – "
                      f"antworten geht nur, solange sie dort steht. Schreib bitte direkt in "
                      f"{e.get('app_name') or 'der App'}.")
    mit = [e for e in da if e.get("kann_antworten")]
    if not mit:
        e = da[0]
        return None, (f"Auf die Mitteilung von {_unterhaltung(e)} lässt sich nicht direkt antworten – "
                      f"{e.get('app_name') or 'die App'} bietet dort keine Antwortfunktion an.")
    return mit[0], ""


def _oberflaeche(geraet: str, faehigkeit: str = "kann_mitteilung_antworten"):
    try:
        from . import anzeige
        traeger = anzeige.aktuelle().draht()
    except Exception:
        return None
    for o in list(getattr(traeger, "oberflaechen", None) or []):
        if o.name == geraet and faehigkeit in o.faehigkeiten:
            return o
    return None


def hindernis(an: str, text: str, app: str = "") -> str | None:
    """Was gegen das Antworten spricht, BEVOR Sascha gefragt wird -- sonst None."""
    if not str(text or "").strip():
        return "Was soll ich antworten?"
    e, fehler = ziel_finden(an, app)
    if e is None:
        return fehler
    if _oberflaeche(e["geraet"]) is None:
        return ("Das Handy, auf dem die Mitteilung steht, ist gerade nicht mit mir verbunden "
                "oder Antworten ist in der App ausgeschaltet – deshalb kann ich nicht antworten.")
    return None


def ziel_beschreiben(an: str, app: str = "") -> str:
    """'Tom auf WhatsApp' / 'in der Gruppe „Familie“ auf WhatsApp' -- fuer die Rueckfrage."""
    e, _ = ziel_finden(an, app)
    if e is None:
        return f"{an}" + (f" auf {app}" if app else "")
    name = _unterhaltung(e)
    wo = e.get("app_name") or "der App"
    return f"in der Gruppe „{name}“ auf {wo}" if e.get("gruppe") else f"{name} auf {wo}"


async def antworten(an: str, text: str, app: str = "",
                    sekunden: float = ANTWORT_S) -> tuple[bool, str]:
    """Antwort ueber das Handy rausschicken. (geklappt, Satz fuer Sascha)."""
    text = " ".join(str(text or "").split())[:MAX_TEXT]
    if not text:
        return False, "Was soll ich antworten?"
    e, fehler = ziel_finden(an, app)
    if e is None:
        return False, fehler
    o = _oberflaeche(e["geraet"])
    if o is None:
        return False, ("Das Handy, auf dem die Mitteilung steht, ist gerade nicht mit mir verbunden "
                       "oder Antworten ist in der App ausgeschaltet.")
    name = _unterhaltung(e)
    wo = e.get("app_name") or "der App"
    schleife = asyncio.get_running_loop()
    nummer = uuid4().hex[:12]
    fut = schleife.create_future()
    o.offen[nummer] = fut
    o.einlegen({"art": "mitteilung_antworten", "nummer": nummer,
                "schluessel": e["schluessel"], "text": text})
    try:
        inhalt = await asyncio.wait_for(asyncio.shield(fut), sekunden)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        inhalt = None
    finally:
        o.offen.pop(nummer, None)
    inhalt = inhalt if isinstance(inhalt, dict) else None
    ergebnis = str((inhalt or {}).get("ergebnis") or "")
    if ergebnis == "gesendet":
        _vermerken(e, text, "gesendet")
        return True, f"Gesendet an {name} auf {wo}: „{text}“."
    if ergebnis == "weg":
        _vermerken(e, None, "weg")
        return False, (f"Die Mitteilung von {name} ist auf dem Handy inzwischen weg – "
                       f"die Antwort ist nicht rausgegangen. Schreib bitte direkt in {wo}. "
                       "(Das Handy hat sie nicht mehr gefunden. Keinen Grund raten und Sascha "
                       "nichts vorwerfen; sagt er, sie ist noch da, ist es ein Fehler.)")
    if ergebnis == "aus":
        return False, "Antworten über Sarvis ist in der App ausgeschaltet – nichts gesendet."
    if inhalt is None:
        return False, ("Das Handy hat nicht rechtzeitig bestätigt. Ob die Antwort raus ist, weiß ich "
                       f"nicht – schau bitte kurz in {wo} nach.")
    grund = _text((inhalt or {}).get("grund"), 120)
    return False, f"Das Handy konnte nicht antworten{(' (' + grund + ')') if grund else ''} – nichts gesendet."


def _vermerken(e: dict, text: str | None, wie: str) -> None:
    with _sperre:
        d = _laden()
        k = f"{e['geraet']}|{e['schluessel']}"
        x = d["eintraege"].get(k)
        if not x:
            return
        if wie == "gesendet":
            x.setdefault("geantwortet", []).append({"text": text, "zeit": time.time()})
        else:
            x["weg"] = {"zeit": time.time(), "grund": "nicht_mehr_da"}
        _schreiben("mitteilungen.json", d)


# --- Wichtig-Regeln ---------------------------------------------------------------

def _regeln_laden() -> list[dict]:
    r = _lesen("regeln.json", [])
    return r if isinstance(r, list) else []


def regeln() -> list[dict]:
    with _sperre:
        return _regeln_laden()


def regel_anlegen(person: str = "", wort: str = "", app: str = "") -> tuple[dict | None, str]:
    person, wort, app = (_text(person, 80), _text(wort, 80), _text(app, 40))
    if not person and not wort and not app:
        return None, "Wann soll ich mich melden – bei einer Person, einem Wort oder einer App?"
    with _sperre:
        liste = _regeln_laden()
        for r in liste:
            if (_fold(r.get("person")), _fold(r.get("wort")), _fold(r.get("app"))) == \
                    (_fold(person), _fold(wort), _fold(app)):
                return r, ""
        r = {"id": uuid4().hex[:8], "person": person, "wort": wort, "app": app,
             "angelegt": time.time()}
        liste.append(r)
        _schreiben("regeln.json", liste)
        return r, ""


def regel_loeschen(was: str = "", kennung: str = "") -> list[dict]:
    """Loescht passende Regeln (nach Kennung oder Person/Wort/App). Gibt die geloeschten."""
    with _sperre:
        liste = _regeln_laden()
        if kennung:
            weg = [r for r in liste if r.get("id") == kennung]
        elif _fold(was) in ("alle", "alles"):
            weg = list(liste)
        else:
            weg = [r for r in liste if any(_name_passt(r.get(f) or "", was) or
                                           (_fold(r.get(f)) and _fold(r.get(f)) == _fold(was))
                                           for f in ("person", "wort", "app"))]
        if weg:
            liste = [r for r in liste if r not in weg]
            _schreiben("regeln.json", liste)
        return weg


def regel_text(r: dict) -> str:
    teile = []
    if r.get("person"):
        teile.append(f"wenn {r['person']} schreibt")
    if r.get("wort"):
        teile.append(f"wenn „{r['wort']}“ vorkommt")
    if r.get("app"):
        teile.append(f"bei {r['app']}" if teile else f"bei jeder Mitteilung von {r['app']}")
    return " und ".join(teile[:2]) + ((" " + teile[2]) if len(teile) > 2 else "")


def _regel_treffer(liste: list[dict], e: dict, n: dict) -> dict | None:
    text = _fold(f"{n.get('text', '')} {e.get('titel', '')}")
    for r in liste:
        if r.get("app") and not _app_passt(e, r["app"]):
            continue
        if r.get("person"):
            namen = [n.get("von", ""), e.get("unterhaltung", ""), e.get("titel", "")]
            if e.get("gruppe"):
                namen = [n.get("von", "")]
            if not any(_name_passt(x, r["person"]) for x in namen if x):
                continue
        if r.get("wort"):
            w = _fold(r["wort"])
            if not w or not re.search(rf"(?<!\w){re.escape(w)}", text):
                continue
        return r
    return None


def _meldung(e: dict, n: dict, r: dict) -> dict:
    wer = n.get("von") or _unterhaltung(e)
    app = e.get("app_name") or "dem Handy"
    wo = f" in „{_unterhaltung(e)}“" if e.get("gruppe") else ""
    inhalt = _text(n.get("text"), 220)
    if _ist_anruf(e):
        sprechen = f"{wer} hat angerufen."
        push = f"{wer} hat angerufen."
    else:
        sprechen = f"{wer} schreibt dir auf {app}{wo}: „{inhalt}“" if inhalt else f"{wer} hat dir auf {app} geschrieben."
        push = f"{wer} hat dir auf {app}{wo} geschrieben."
    return {"sprechen": sprechen, "push_titel": "Wichtige Nachricht", "push_text": push,
            "regel": regel_text(r), "ukey": _ukey(e)}


def einrichten(sagen=None, melden=None) -> None:
    """Aus werkzeuge/__init__.bauen: wie Sarvis von selbst spricht und meldet."""
    _ruf["sagen"] = sagen
    _ruf["melden"] = melden


def _geraet_offen() -> bool:
    try:
        from . import anzeige
        traeger = anzeige.aktuelle().draht()
        return bool(getattr(traeger, "oberflaechen", None))
    except Exception:
        return False


async def melden(meldungen: list[dict]) -> int:
    """Wichtig-Meldungen hinaus: Push immer (ohne Nachrichtentext, Sperrbildschirm),
    sprechen, wenn ein Geraet verbunden ist. Gibt die Zahl zurueck."""
    n = 0
    for mg in meldungen or []:
        if _ruf["melden"] is not None:
            try:
                _ruf["melden"](mg["push_titel"], mg["push_text"])
            except Exception as e:
                log.warning("Wichtig-Push nicht verschickt: %s", e)
        if _ruf["sagen"] is not None and _geraet_offen():
            try:
                await _ruf["sagen"](mg["sprechen"])
            except Exception as e:
                log.warning("Wichtig-Meldung nicht gesprochen: %s", e)
        n += 1
    return n


async def wache() -> None:
    """Stundentakt: Verfall auch dann, wenn nichts Neues kommt."""
    while True:
        try:
            weg = await asyncio.to_thread(aufraeumen)
            if weg:
                log.info("Mitteilungen: %d nach 48 h entfernt", weg)
        except Exception as e:
            log.warning("Mitteilungen aufräumen: %s: %s", type(e).__name__, e)
        await asyncio.sleep(TAKT_S)


# --- Morgen-Ueberblick: "verpasst über Nacht" --------------------------------------

def nacht_zahlen(von: float, bis: float) -> dict:
    """Nur Anzahlen je App/Person und Wichtige -- kein Volltext."""
    aufraeumen()
    regeln_ = regeln()
    je_app, je_person, wichtig, anrufe = {}, {}, [], 0
    with _sperre:
        eintraege = list(_laden()["eintraege"].values())
    for e in eintraege:
        nachrichten = [n for n in e.get("nachrichten") or [] if von <= n.get("zeit", 0) <= bis]
        if not e.get("nachrichten") and von <= e.get("zeit", 0) <= bis:
            nachrichten = [{"von": "" if e.get("gruppe") else _unterhaltung(e),
                            "text": e.get("text") or "", "zeit": e.get("zeit")}]
        if not nachrichten:
            continue
        if _ist_anruf(e):
            anrufe += max(1, _anruf_anzahl(e))
            continue
        app = e.get("app_name") or e.get("app")
        je_app[app] = je_app.get(app, 0) + len(nachrichten)
        name = _unterhaltung(e)
        je_person[name] = je_person.get(name, 0) + len(nachrichten)
        for n in nachrichten:
            if _regel_treffer(regeln_, e, n):
                wer = n.get("von") or name
                if wer not in wichtig:
                    wichtig.append(wer)
                break
    return {"je_app": dict(sorted(je_app.items(), key=lambda x: -x[1])),
            "je_person": dict(sorted(je_person.items(), key=lambda x: -x[1])),
            "wichtig": wichtig, "anrufe": anrufe,
            "gesamt": sum(je_app.values())}

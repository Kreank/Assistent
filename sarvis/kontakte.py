"""Kontakte: Handy + Google zusammen, Spitznamen, Geburtstage (seit 06.12.2026).

Fahrplan Etappe 6. Vertrag mit der App: einsatz/AENDERUNG-APP-KONTAKTE-2026-12-06.md.

WAS GESPEICHERT WIRD -- UND WAS NICHT

    handy.json       Kopie der Handy-Kontakte, je Geraet. NUR Name, Nummern
                     (mit Art) und Geburtstag. Keine Adressen, keine Mails,
                     keine Fotos, keine Notizen -- was die App mehr schickt,
                     wird hier verworfen, nicht gespeichert.
    spitznamen.json  Saschas eigene Woerter: "Mama" -> Maria Mueller.

Beides unter /srv/data/sarvis/kontakte/, Ordner 700, Dateien 600 -- lesen
kann nur der Sarvis-Benutzer. Loeschen: POST /kontakte/loeschen oder per
Sprache (kontakte_loeschen, mit Rueckfrage).

Google-Kontakte werden NICHT abgelegt, nur 6 Stunden im Arbeitsspeicher
gehalten (wie beim Anrufbeantworter, netz/telefon.py).

WARUM DIE AUFLOESUNG FESTGEHALTEN WIRD

Vor einem Anruf liest Sarvis vor, WEN er unter WELCHER Nummer anruft. Das
Werkzeug laeuft erst nach dem Ja. Liefe die Suche dazwischen ein zweites
Mal, koennte ein Abgleich vom Handy genau in der Luecke eine andere Nummer
ergeben -- angerufen wuerde dann etwas anderes als bestaetigt. Deshalb haelt
vorab() die Aufloesung fest, die Frage nennt genau diese, und das Werkzeug
waehlt genau diese.
"""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from . import config

log = logging.getLogger("sarvis.kontakte")

ORDNER: Path = config.DATEN / "kontakte"

KONTAKTE_MAX = 10000          # je Geraet
NUMMERN_MAX = 10              # je Kontakt
GOOGLE_FRISCH_S = 6 * 3600
FESTHALTEN_S = 10 * 60

ARTEN = ("mobil", "festnetz", "arbeit", "sonst")
ART_TEXT = {"mobil": "mobil", "festnetz": "Festnetz", "arbeit": "Arbeit", "sonst": ""}
# Was Sascha sagt -> Art
_ART_WOERTER = {
    "mobil": "mobil", "handy": "mobil", "mobile": "mobil", "cell": "mobil",
    "festnetz": "festnetz", "zuhause": "festnetz", "zu hause": "festnetz",
    "privat": "festnetz", "home": "festnetz", "daheim": "festnetz",
    "arbeit": "arbeit", "büro": "arbeit", "buero": "arbeit", "dienstlich": "arbeit",
    "geschäftlich": "arbeit", "geschaeftlich": "arbeit", "work": "arbeit", "firma": "arbeit",
    "sonst": "sonst", "andere": "sonst",
}

_sperre = threading.RLock()
_google = {"zeit": 0.0, "liste": []}
_fest: dict[str, tuple[float, dict]] = {}


# --- Speicher ---------------------------------------------------------------

def _lesen(datei: str, vorgabe):
    try:
        return json.loads((ORDNER / datei).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vorgabe


def _schreiben(datei: str, daten) -> None:
    ORDNER.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(ORDNER, 0o700)
    except OSError:
        pass
    ziel = ORDNER / datei
    tmp = ziel.with_suffix(".tmp")
    # Erst mit 600 anlegen, dann schreiben -- nie ein Augenblick mit 644.
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    tmp.replace(ziel)


# --- Nummern ----------------------------------------------------------------

def nummer_normal(roh: str) -> str:
    """Zum Vergleichen: +49 171 2345678, 0171/2345678 -> 491712345678.

    Kurzwahlen (112, 22 22 22) bleiben, wie sie sind -- ohne Laendervorwahl.
    """
    z = re.sub(r"[^\d+]", "", str(roh or ""))
    if not z:
        return ""
    if z.startswith("+"):
        return z[1:]
    if z.startswith("00"):
        return z[2:]
    if z.startswith("0"):
        return "49" + z[1:]
    return z


def nummer_gruppen(roh: str) -> str:
    """Zum Vorlesen: 0171 234 56 78 -- Vorwahl, dann Zweiergruppen."""
    roh = str(roh or "")
    n = nummer_normal(roh)
    if not n:
        return ""
    if not re.sub(r"[^\d+]", "", roh).startswith(("+", "0")) and len(n) < 7:
        return " ".join(n[i:i + 2] for i in range(0, len(n), 2))   # Kurzwahl
    if n.startswith("49"):
        national = "0" + n[2:]
        if national.startswith("01"):
            vorne = 4
        elif national[:3] in ("030", "040", "069", "089"):
            vorne = 3
        else:
            vorne = 4 if len(national) > 8 else 3
        kopf, rest = national[:vorne], national[vorne:]
    else:
        kopf, rest = "+" + n[:2], n[2:]
    gruppen = []
    if len(rest) % 2:
        gruppen.append(rest[:3])
        rest = rest[3:]
    gruppen += [rest[i:i + 2] for i in range(0, len(rest), 2)]
    return " ".join([kopf] + [g for g in gruppen if g])


def art_aus(text) -> str:
    t = " ".join(str(text or "").casefold().split())
    return _ART_WOERTER.get(t, "")


# --- Namen ------------------------------------------------------------------

def falten(text: str) -> str:
    t = " ".join(str(text or "").casefold().split())
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"),
                     ("é", "e"), ("è", "e"), ("á", "a"), ("ó", "o"), ("ç", "c")):
        t = t.replace(alt, neu)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return " ".join(t.split())


# --- Geburtstag -------------------------------------------------------------

def geburtstag_lesen(roh) -> str:
    """'1960-05-12', '--05-12', '19600512', '12.05.1960' -> '1960-05-12' / '--05-12'."""
    s = str(roh or "").strip()
    m = (re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
         or re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s))
    if m:
        j, mo, t = int(m[1]), int(m[2]), int(m[3])
    elif (m := re.fullmatch(r"--(\d{1,2})-?(\d{1,2})", s)):
        j, mo, t = 0, int(m[1]), int(m[2])
    elif (m := re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})?", s)):
        j, mo, t = int(m[3] or 0), int(m[2]), int(m[1])
    else:
        return ""
    try:
        date(2000, mo, t)          # Schaltjahr: 29.02. gilt
    except ValueError:
        return ""
    if j and not (1900 <= j <= date.today().year):
        j = 0
    return f"{j:04d}-{mo:02d}-{t:02d}" if j else f"--{mo:02d}-{t:02d}"


def _monat_tag(gb: str) -> tuple[int, int, int] | None:
    if not gb:
        return None
    if gb.startswith("--"):
        return 0, int(gb[2:4]), int(gb[5:7])
    return int(gb[:4]), int(gb[5:7]), int(gb[8:10])


def geburtstag_im_jahr(gb: str, jahr: int) -> date | None:
    """Der Tag in diesem Jahr -- 29.02. in Nicht-Schaltjahren am 28.02."""
    mt = _monat_tag(gb)
    if mt is None:
        return None
    _, mo, t = mt
    try:
        return date(jahr, mo, t)
    except ValueError:
        return date(jahr, 2, 28)


def naechster_geburtstag(gb: str, ab: date) -> date | None:
    d = geburtstag_im_jahr(gb, ab.year)
    if d is None:
        return None
    if d < ab:
        d = geburtstag_im_jahr(gb, ab.year + 1)
    return d


def alter_am(gb: str, tag: date) -> int | None:
    mt = _monat_tag(gb)
    if not mt or not mt[0]:
        return None
    return tag.year - mt[0]


MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
          "August", "September", "Oktober", "November", "Dezember"]
TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def datum_text(d: date) -> str:
    return f"{d.day}. {MONATE[d.month - 1]}"


# --- Abgleich vom Handy -----------------------------------------------------

def _kontakt_sauber(k) -> dict | None:
    """Nur Name, Nummern (mit Art), Geburtstag -- alles andere faellt weg."""
    if not isinstance(k, dict):
        return None
    kennung = str(k.get("id") or "").strip()[:120]
    name = " ".join(str(k.get("name") or "").split())[:120]
    if not kennung or not name:
        return None
    nummern, gesehen = [], set()
    for n in (k.get("nummern") or [])[:NUMMERN_MAX * 2]:
        if isinstance(n, str):
            n = {"nummer": n}
        if not isinstance(n, dict):
            continue
        roh = re.sub(r"[^\d+*# ()/.-]", "", str(n.get("nummer") or ""))[:40].strip()
        norm = nummer_normal(roh)
        if len(norm) < 3 or norm in gesehen:
            continue
        gesehen.add(norm)
        art = str(n.get("art") or "").strip().lower()
        nummern.append({"roh": roh, "norm": norm,
                        "art": art if art in ARTEN else "sonst",
                        "etikett": " ".join(str(n.get("etikett") or "").split())[:40]})
        if len(nummern) >= NUMMERN_MAX:
            break
    return {"id": kennung, "name": name, "nummern": nummern,
            "geburtstag": geburtstag_lesen(k.get("geburtstag"))}


def abgleich(geraet: str, kontakte: list, geloescht: list | None = None,
             voll: bool = False) -> dict:
    """Kontakte eines Geraets uebernehmen. voll=True ersetzt alles von dort."""
    if not isinstance(kontakte, list):
        raise ValueError("kontakte muss eine Liste sein")
    with _sperre:
        alle = _lesen("handy.json", {"geraete": {}})
        g = alle["geraete"].get(geraet)
        if not voll and g is None:
            return {"gut": False, "voll_noetig": True,
                    "fehler": "Erst einmal vollständig abgleichen (voll: true)."}
        bestand = {} if voll or g is None else dict(g.get("kontakte") or {})
        neu = geaendert = 0
        verworfen = 0
        for roh in kontakte:
            k = _kontakt_sauber(roh)
            if k is None:
                verworfen += 1
                continue
            if k["id"] in bestand:
                if bestand[k["id"]] != k:
                    geaendert += 1
            else:
                neu += 1
            bestand[k["id"]] = k
        weg = 0
        for kennung in (geloescht or []):
            if bestand.pop(str(kennung), None) is not None:
                weg += 1
        if len(bestand) > KONTAKTE_MAX:
            return {"gut": False, "fehler": f"Mehr als {KONTAKTE_MAX} Kontakte."}
        jetzt = time.time()
        alle["geraete"][geraet] = {"zeit": jetzt, "kontakte": bestand}
        _schreiben("handy.json", alle)
    log.info("Kontakte von %s: %d gesamt (%s), %d neu, %d geändert, %d gelöscht",
             geraet, len(bestand), "voll" if voll else "Änderungen", neu, geaendert, weg)
    return {"gut": True, "anzahl": len(bestand), "neu": neu, "geaendert": geaendert,
            "geloescht": weg, "verworfen": verworfen, "stand": jetzt}


def stand(geraet: str) -> dict:
    g = _lesen("handy.json", {"geraete": {}})["geraete"].get(geraet)
    if not g:
        return {"anzahl": 0, "zuletzt": None, "voll_noetig": True}
    return {"anzahl": len(g.get("kontakte") or {}), "zuletzt": g.get("zeit"),
            "voll_noetig": False}


def loeschen(geraet: str | None = None, spitznamen_auch: bool = False) -> int:
    """Handy-Kontakte vom Server loeschen -- eines Geraets oder aller."""
    with _sperre:
        alle = _lesen("handy.json", {"geraete": {}})
        if geraet:
            g = alle["geraete"].pop(geraet, None)
            n = len((g or {}).get("kontakte") or {})
        else:
            n = sum(len(g.get("kontakte") or {}) for g in alle["geraete"].values())
            alle["geraete"] = {}
        if alle["geraete"]:
            _schreiben("handy.json", alle)
        else:
            try:
                (ORDNER / "handy.json").unlink()
            except FileNotFoundError:
                pass
        if spitznamen_auch:
            try:
                (ORDNER / "spitznamen.json").unlink()
            except FileNotFoundError:
                pass
        _fest.clear()
    return n


# --- Google (nur im Arbeitsspeicher) ---------------------------------------

_GOOGLE_ART = {"mobile": "mobil", "home": "festnetz", "work": "arbeit",
               "workMobile": "arbeit", "main": "festnetz"}


def _google_laden() -> list[dict]:
    from .werkzeuge import google
    if not google.bereit():
        return []
    dienst = google._dienst("people", "v1")
    if dienst is None:
        return []
    liste, seite = [], None
    for _ in range(20):
        a = dienst.people().connections().list(
            resourceName="people/me", pageSize=1000, pageToken=seite,
            personFields="names,phoneNumbers,birthdays,emailAddresses").execute()
        for p in a.get("connections", []):
            name = (p.get("names") or [{}])[0].get("displayName", "")
            if not name:
                continue
            nummern, gesehen = [], set()
            for t in p.get("phoneNumbers") or []:
                roh = str(t.get("value") or "")
                norm = nummer_normal(roh)
                if len(norm) < 3 or norm in gesehen:
                    continue
                gesehen.add(norm)
                nummern.append({"roh": roh, "norm": norm,
                                "art": _GOOGLE_ART.get(t.get("type", ""), "sonst"),
                                "etikett": t.get("formattedType", "")})
            gb = ""
            for b in p.get("birthdays") or []:
                d = b.get("date") or {}
                if d.get("month") and d.get("day"):
                    gb = geburtstag_lesen(f"{d.get('year') or 0:04d}-{d['month']:02d}-{d['day']:02d}"
                                          if d.get("year") else f"--{d['month']:02d}-{d['day']:02d}")
                    break
            mails = [m.get("value", "") for m in (p.get("emailAddresses") or [])[:3] if m.get("value")]
            liste.append({"id": "g:" + p.get("resourceName", name), "name": name,
                          "nummern": nummern, "geburtstag": gb, "mails": mails,
                          "quellen": ["Google"]})
        seite = a.get("nextPageToken")
        if not seite:
            break
    return liste


def google_kontakte(laden: bool = True) -> list[dict]:
    if laden and time.time() - _google["zeit"] > GOOGLE_FRISCH_S:
        try:
            _google["liste"] = _google_laden()
        except Exception as e:
            log.warning("Google-Kontakte nicht geladen: %s", e)
        _google["zeit"] = time.time()
    return _google["liste"]


# --- Alles zusammen ---------------------------------------------------------

def alle(google_laden: bool = True) -> list[dict]:
    """Handy (alle Geraete) + Google, zusammengefuehrt.

    Zusammengelegt wird nur, was denselben Namen UND eine gemeinsame Nummer
    hat (oder einer hat gar keine). Zwei verschiedene "Tom Becker" mit
    verschiedenen Nummern bleiben zwei -- lieber einmal nachfragen als den
    Falschen anrufen.
    """
    roh = []
    for gname, g in _lesen("handy.json", {"geraete": {}})["geraete"].items():
        for k in (g.get("kontakte") or {}).values():
            roh.append({**k, "mails": [], "quellen": ["Handy"]})
    roh += [dict(k) for k in google_kontakte(google_laden)]
    fertig: list[dict] = []
    for k in roh:
        schl = falten(k["name"])
        nummern = {n["norm"] for n in k["nummern"]}
        ziel = None
        for f in fertig:
            if f["_schl"] != schl:
                continue
            andere = {n["norm"] for n in f["nummern"]}
            if not nummern or not andere or nummern & andere:
                ziel = f
                break
        if ziel is None:
            fertig.append({**k, "nummern": list(k["nummern"]), "_schl": schl,
                           "quellen": list(k["quellen"])})
            continue
        for n in k["nummern"]:
            if n["norm"] not in {m["norm"] for m in ziel["nummern"]}:
                ziel["nummern"].append(n)
        if not ziel.get("geburtstag") or (ziel["geburtstag"].startswith("--")
                                         and k.get("geburtstag", "")[:1].isdigit()):
            ziel["geburtstag"] = k.get("geburtstag") or ziel.get("geburtstag", "")
        ziel["mails"] = list(dict.fromkeys(ziel.get("mails", []) + k.get("mails", [])))
        for q in k["quellen"]:
            if q not in ziel["quellen"]:
                ziel["quellen"].append(q)
    for f in fertig:
        f.pop("_schl", None)
        f["spitznamen"] = []
    spitz = spitznamen()
    for s in spitz.values():
        for f in fertig:
            if falten(f["name"]) == falten(s["name"]):
                f["spitznamen"].append(s["spitzname"])
    return fertig


# --- Spitznamen -------------------------------------------------------------

def spitznamen() -> dict:
    return _lesen("spitznamen.json", {})


def spitzname_setzen(spitzname: str, name: str) -> dict:
    with _sperre:
        s = spitznamen()
        e = {"spitzname": " ".join(spitzname.split()), "name": name, "seit": time.time()}
        s[falten(spitzname)] = e
        _schreiben("spitznamen.json", s)
        _fest.clear()
    return e


def spitzname_loeschen(spitzname: str) -> dict | None:
    with _sperre:
        s = spitznamen()
        e = s.pop(falten(spitzname), None)
        if e is not None:
            _schreiben("spitznamen.json", s)
            _fest.clear()
    return e


# --- Suchen -----------------------------------------------------------------

def finden(wen: str, google_laden: bool = True, mit_spitznamen: bool = True) -> list[dict]:
    """Kontakte zu einem gesprochenen Namen -- beste Trefferstufe zuerst.

    Stufen: Spitzname > ganzer Name > alle Woerter passen (auch als Anfang,
    "Tom" fuer "Thomas" aber NICHT) > aehnlich geschrieben (Spracherkennung
    macht aus "Meier" gern "Maier").
    """
    such = falten(wen)
    if not such:
        return []
    kontakte = alle(google_laden)
    if mit_spitznamen:
        s = spitznamen().get(such)
        if s:
            treffer = [k for k in kontakte if falten(k["name"]) == falten(s["name"])]
            if treffer:
                return [dict(k, gerufen=s["spitzname"]) for k in treffer]
    ganz = [k for k in kontakte if falten(k["name"]) == such]
    if ganz:
        return ganz
    worte = such.split()

    def passt(k):
        teile = falten(k["name"]).split()
        return all(any(t == w or (len(w) >= 3 and t.startswith(w)) for t in teile)
                   for w in worte)
    teil = [k for k in kontakte if passt(k)]
    if teil:
        return teil

    def aehnlich(k):
        name = falten(k["name"])
        werte = [difflib.SequenceMatcher(None, such, name).ratio()]
        werte += [difflib.SequenceMatcher(None, w, t).ratio()
                  for w in worte for t in name.split() if len(w) >= 3]
        return max(werte)
    bewertet = sorted(((aehnlich(k), k) for k in kontakte), key=lambda x: -x[0])
    return [k for wert, k in bewertet if wert >= 0.84][:6]


def name_zu_nummer(roh: str) -> str:
    """Fuer den Anrufbeantworter: wer ist diese Nummer (Handy-Kontakte)?"""
    n = nummer_normal(roh)
    if not n:
        return ""
    for g in _lesen("handy.json", {"geraete": {}})["geraete"].values():
        for k in (g.get("kontakte") or {}).values():
            if any(x["norm"] == n for x in k["nummern"]):
                return k["name"]
    return ""


# --- Aufloesen fuer Anruf und SMS ------------------------------------------

def nummer_nennen(n: dict) -> str:
    """'mobil: 0171 234 56 78' -- Art (wenn bekannt) und Nummer in Gruppen."""
    art = ART_TEXT.get(n.get("art", ""), "") or n.get("etikett", "")
    return (f"{art}: " if art else "") + nummer_gruppen(n["roh"])


def _anrede(k: dict) -> str:
    return k.get("gerufen") or k["name"]


def aufloesen(wen: str = "", nummernart: str = "", rufnummer: str = "",
              zweck: str = "anruf", google_laden: bool = True) -> dict:
    """Wen genau, welche Nummer genau? Ergebnis mit status:

    eindeutig         name, anrede, nummer {roh, norm, art}
    unbekannt         niemand passt
    mehrere_personen  kandidaten (Namen)
    mehrere_nummern   kandidaten ("mobil: 0171 …")
    keine_nummer      Kontakt ohne passende Nummer
    klaerung          ein fertiger Satz fuer Sarvis, wenn nicht eindeutig
    """
    wen = " ".join(str(wen or "").split())
    art = art_aus(nummernart) or (str(nummernart or "").lower() if str(nummernart or "").lower() in ARTEN else "")
    direkt = re.sub(r"[^\d+]", "", str(rufnummer or ""))
    if len(direkt.lstrip("+")) >= 3:
        norm = nummer_normal(direkt)
        wer = next((k for k in alle(google_laden)
                    if any(n["norm"] == norm for n in k["nummern"])), None)
        nummer = next((n for n in (wer or {}).get("nummern", []) if n["norm"] == norm),
                      {"roh": direkt, "norm": norm, "art": "sonst", "etikett": ""})
        name = wer["name"] if wer else ""
        return {"status": "eindeutig", "name": name, "anrede": wen or name or "",
                "nummer": nummer, "klaerung": ""}

    if not wen:
        return {"status": "unbekannt", "klaerung":
                "Nicht ausgeführt: Es fehlt, wen. Frag den Nutzer, wen er meint."}
    treffer = finden(wen, google_laden)
    if not treffer:
        return {"status": "unbekannt", "klaerung":
                f"Nicht ausgeführt: Unter „{wen}“ finde ich niemanden, weder in den "
                "Handy-Kontakten noch bei Google. Frag den Nutzer, wer gemeint ist. "
                "Ist es ein Spitzname (Mama, Schatz, Chef), merk dir danach die "
                "Zuordnung mit spitzname_merken und setz den Anruf bzw. die SMS "
                "dann noch einmal an."}
    if len(treffer) > 1:
        namen = [k["name"] for k in treffer[:5]]
        return {"status": "mehrere_personen", "kandidaten": namen, "klaerung":
                f"Nicht ausgeführt, weil mehrdeutig. Frag den Nutzer in Klartext: "
                f"„Meinst du {_oder(namen)}?“ – und setz es dann mit dem vollen Namen "
                "noch einmal an."}
    k = treffer[0]
    anrede = _anrede(k)
    nummern = list(k["nummern"])
    if not nummern:
        return {"status": "keine_nummer", "klaerung":
                f"Nicht ausgeführt: Für {anrede} ist keine Telefonnummer gespeichert. "
                "Sag das dem Nutzer."}
    if art:
        passend = [n for n in nummern if n["art"] == art]
        if not passend:
            da = _oder([ART_TEXT[n["art"]] or "ohne Angabe" for n in nummern])
            return {"status": "keine_nummer", "kandidaten": [nummer_nennen(n) for n in nummern],
                    "klaerung": f"Nicht ausgeführt: {anrede} hat keine Nummer "
                                f"„{ART_TEXT[art] or art}“, sondern {da}. Frag den Nutzer, "
                                "welche er will."}
        nummern = passend
    elif zweck == "sms":
        mobil = [n for n in nummern if n["art"] == "mobil"]
        if mobil:
            nummern = mobil
    if len(nummern) > 1:
        arten = [ART_TEXT[n["art"]] for n in nummern]
        if all(arten) and len(set(arten)) == len(arten):
            frage = f"{anrede} hat {_zahl(len(nummern))} Nummern: {_oder(arten)}?"
        else:
            frage = (f"{anrede} hat {_zahl(len(nummern))} Nummern: "
                     f"{_oder([nummer_nennen(n) for n in nummern])}. Welche?")
        return {"status": "mehrere_nummern", "kandidaten": [nummer_nennen(n) for n in nummern],
                "klaerung": f"Nicht ausgeführt, weil {anrede} mehrere Nummern hat. "
                            f"Frag den Nutzer genau so: „{frage}“ – und setz es dann "
                            "mit der gewählten Art (nummernart) noch einmal an."}
    return {"status": "eindeutig", "name": k["name"], "anrede": anrede,
            "nummer": nummern[0], "klaerung": ""}


def _oder(liste: list[str]) -> str:
    liste = [x for x in liste if x]
    if len(liste) <= 1:
        return "".join(liste)
    return ", ".join(liste[:-1]) + " oder " + liste[-1]


def _zahl(n: int) -> str:
    return {2: "zwei", 3: "drei", 4: "vier", 5: "fünf"}.get(n, str(n))


# --- Festhalten zwischen Frage und Ausfuehrung ------------------------------

def _schluessel(werkzeug: str, eingabe: dict) -> str:
    return werkzeug + "|" + json.dumps(eingabe or {}, sort_keys=True, default=str)


def festhalten(werkzeug: str, eingabe: dict) -> dict:
    """Aufloesen und fuer FESTHALTEN_S merken (vorab, vor der Rueckfrage)."""
    e = eingabe or {}
    a = aufloesen(e.get("wen", ""), e.get("nummernart", ""), e.get("rufnummer", ""),
                  zweck="sms" if werkzeug == "sms_senden" else "anruf")
    jetzt = time.time()
    for k in [k for k, (t, _) in _fest.items() if jetzt - t > FESTHALTEN_S]:
        _fest.pop(k, None)
    _fest[_schluessel(werkzeug, e)] = (jetzt, a)
    return a


def festgehalten(werkzeug: str, eingabe: dict) -> dict | None:
    t_a = _fest.get(_schluessel(werkzeug, eingabe or {}))
    if t_a is None or time.time() - t_a[0] > FESTHALTEN_S:
        return None
    return t_a[1]


def vorab(werkzeug: str, eingabe: dict) -> str | None:
    """Vor der Rueckfrage: Ist klar, wen und welche Nummer? Sonst der Satz."""
    a = festhalten(werkzeug, eingabe)
    return a["klaerung"] or None


def rueckfrage(werkzeug: str, eingabe: dict) -> str:
    """Die Frage in Klartext: Name, Art und Nummer in Gruppen."""
    e = eingabe or {}
    a = festgehalten(werkzeug, e)
    if a is None:
        try:
            a = aufloesen(e.get("wen", ""), e.get("nummernart", ""), e.get("rufnummer", ""),
                          zweck="sms" if werkzeug == "sms_senden" else "anruf",
                          google_laden=False)
        except Exception:
            a = {"status": "unbekannt"}
    if a.get("status") == "eindeutig":
        anrede = a["anrede"] or nummer_gruppen(a["nummer"]["roh"])
        teile = []
        if a["name"] and a["name"] != anrede:
            teile.append(a["name"])
        if anrede != nummer_gruppen(a["nummer"]["roh"]):
            teile.append(nummer_nennen(a["nummer"]))
        zusatz = f" ({', '.join(teile)})" if teile else ""
    else:
        anrede = " ".join(str(e.get("wen") or "").split()) or "jemanden"
        zusatz = ""
    if werkzeug == "anrufen":
        return f"Soll ich {anrede}{zusatz} anrufen?"
    text = " ".join(str(e.get("text") or "").split())
    if len(text) > 320:
        text = text[:300].rsplit(" ", 1)[0] + " …"
    return f"Soll ich {anrede}{zusatz} per SMS schreiben: „{text}“?"


# --- Geburtstage ------------------------------------------------------------

def geburtstage_um(tag: date, google_laden: bool = True) -> list[dict]:
    """Wer an diesem Tag Geburtstag hat -- mit Alter, wenn das Jahr bekannt ist."""
    aus = []
    for k in alle(google_laden):
        gb = k.get("geburtstag") or ""
        if gb and geburtstag_im_jahr(gb, tag.year) == tag:
            aus.append({"name": k["name"], "anrede": (k["spitznamen"] or [k["name"]])[0],
                        "tag": tag, "alter": alter_am(gb, tag), "geburtstag": gb})
    return sorted(aus, key=lambda x: x["name"])


def geburtstage_bis(ab: date, tage: int, google_laden: bool = True) -> list[dict]:
    ende = ab + timedelta(days=tage)
    aus = []
    for k in alle(google_laden):
        gb = k.get("geburtstag") or ""
        d = naechster_geburtstag(gb, ab) if gb else None
        if d and d <= ende:
            aus.append({"name": k["name"], "anrede": (k["spitznamen"] or [k["name"]])[0],
                        "tag": d, "alter": alter_am(gb, d), "geburtstag": gb})
    return sorted(aus, key=lambda x: (x["tag"], x["name"]))

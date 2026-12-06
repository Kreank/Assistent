"""Standort: der letzte Ort, eigene Orte, Ortserinnerungen, Losgeh-Warnung.

Seit 06.12.2026 (Fahrplan Etappe 3). Vertrag mit der App:
einsatz/AENDERUNG-APP-STANDORT-2026-12-06.md.

WAS GESPEICHERT WIRD -- UND WAS NICHT

    letzter Ort       NUR im Arbeitsspeicher, ein einziger Punkt, auf rund
                      100 m gerundet, mit Zeitstempel. Verfaellt nach
                      ORT_GILT_S. Ein Neustart vergisst ihn. Kein
                      Bewegungsprotokoll, keine Zeile im Laufprotokoll mit
                      Koordinaten.
    eigene Orte       orte.json -- "zuhause", "arbeit", der Lieblingsladen.
                      Die legt Sascha selbst an ("merk dir, hier ist zu Hause").
    Ortserinnerungen  erinnerungen.json -- Text, Ort, Geofences.

WOHER DER ORT KOMMT

Nur auf Anfrage. Braucht ein Werkzeug den Ort und hat Sascha keinen
genannt, fragt der Server das Geraet, mit dem er gerade spricht
("ort_frage" am Draht, netz/handy.py). Die App antwortet mit einem groben
Punkt oder mit "aus". Die App schickt den Ort NIE von sich aus im Takt.
Begruendung: Ein Feld bei jedem Gespraechsbeginn haette den Ort auch dann
geschickt, wenn es um Musik geht -- das waere genau das Mitschreiben, das
nicht sein soll.

WOHER "EDEKA" KOMMT

Aus OpenStreetMap ueber Nominatim -- dieselbe Quelle, die Sarvis schon fuer
die Tankstellensuche nimmt (werkzeuge/unterwegs.py). Bedingungen von
Nominatim: erkennbare Kennung, hoechstens eine Anfrage je Sekunde, keine
Massenabfragen. Deshalb hier eine Sekundensperre und ein kleiner Speicher.
Daten (c) OpenStreetMap-Mitwirkende, ODbL.

FAHRZEIT

OSRM (router.project-osrm.org, OpenStreetMap-Strassennetz) fuer die reine
Fahrzeit -- ohne Verkehr. Den Verkehr liefert die Autobahn GmbH des Bundes
(wie autobahn_lage): Meldungen auf Autobahnen, die die Route wirklich
benutzt, und die nahe an der Strecke liegen, kommen als Zeitverlust dazu.
Stadtverkehr kennt keine der beiden Quellen -- dafuer ist der Puffer da.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx

from . import config

log = logging.getLogger("sarvis.standort")

ORDNER: Path = config.DATEN / "standort"

# Wie lange der letzte Ort gilt. Danach wird neu gefragt.
ORT_GILT_S = 15 * 60
# Fuer Wetter und "in der Naehe" reicht ein Ort, der ein paar Minuten alt ist.
ORT_FRISCH_S = 10 * 60
# Wie lange auf die Antwort des Handys gewartet wird.
ORT_FRAGE_S = 8.0
# Rundung: drei Nachkommastellen sind ~110 m Nord-Sued, in Berlin ~70 m
# Ost-West. Genug fuer Wetter, Wege und "naechster Edeka".
STELLEN = 3

NOMINATIM = "https://nominatim.openstreetmap.org"
OSRM = "https://router.project-osrm.org/route/v1/driving"
KENNUNG = "Sarvis-Sprachassistent/1.0 (privat, geringe Last)"
ZEITGRENZE = 15.0

# Geofences: Android erlaubt 100 je App. Wir lassen Luft.
ZONEN_MAX = 90
ZONEN_JE_KETTE = 8
KETTE_UMKREIS_KM = 6.0
RADIUS_LADEN_M = 120
RADIUS_EIGEN_M = 150
RADIUS_MIN_M = 100   # darunter loest Android unzuverlaessig aus
RADIUS_MAX_M = 2000

# Losgeh-Warnung
PUFFER_MIN = 10       # Ankunft so viele Minuten vor Beginn
VORLAUF_MIN = 10      # "In 10 Minuten los"
SCHAU_STUNDEN = 4     # so weit voraus werden Termine angesehen
TAKT_S = 5 * 60

_sperre = threading.Lock()
_letzter: dict | None = None
_nominatim_zuletzt = 0.0
_nominatim_sperre = threading.Lock()
_namen_speicher: dict[tuple, str] = {}
_adressen_speicher: dict[str, tuple[float, float, str] | None] = {}


# --- Der letzte Ort (nur im Speicher) -------------------------------------

def setzen(lat, lon, genau_m=None, geraet: str = "", zeit: float | None = None) -> dict | None:
    """Den letzten Ort merken -- gerundet. None, wenn die Zahlen nichts taugen."""
    global _letzter
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    try:
        genau = max(0, int(float(genau_m))) if genau_m is not None else None
    except (TypeError, ValueError):
        genau = None
    jetzt = time.time()
    try:
        z = float(zeit) if zeit else jetzt
    except (TypeError, ValueError):
        z = jetzt
    # Ein Zeitstempel aus der Zukunft (falsche Handyuhr) zaehlt als jetzt.
    z = min(z, jetzt)
    with _sperre:
        _letzter = {"lat": round(lat, STELLEN), "lon": round(lon, STELLEN),
                    "genau_m": genau, "zeit": z, "geraet": geraet}
        return dict(_letzter)


def letzter(max_alter: float = ORT_GILT_S) -> dict | None:
    """Der letzte Ort, wenn er nicht aelter ist als max_alter Sekunden."""
    global _letzter
    with _sperre:
        if _letzter is None:
            return None
        if time.time() - _letzter["zeit"] > ORT_GILT_S:
            _letzter = None          # verfallen -- weg damit
            return None
        if time.time() - _letzter["zeit"] > max_alter:
            return None
        return dict(_letzter)


def vergessen() -> None:
    global _letzter
    with _sperre:
        _letzter = None


async def ort_holen(max_alter: float = ORT_FRISCH_S, zweck: str = "") -> dict | None:
    """Der aktuelle Ort: aus dem Speicher, sonst beim Handy nachgefragt.

    None heisst: kein Handy verbunden, das den Ort schicken kann, Standort
    in der App aus, oder keine Antwort. Der Aufrufer faellt dann auf einen
    eigenen Ort bzw. den Heimatort zurueck und SAGT das.
    """
    frisch = letzter(max_alter)
    if frisch:
        return frisch
    from .netz import handy
    inhalt, geraet = await handy.fragen("ort_frage", "kann_ort", ORT_FRAGE_S,
                                        zweck=zweck or "frage")
    if not inhalt or inhalt.get("abgelehnt"):
        return None
    return setzen(inhalt.get("lat"), inhalt.get("lon"), inhalt.get("genau_m"),
                  geraet, _alter_zu_zeit(inhalt.get("alter_s")))


def _alter_zu_zeit(alter) -> float | None:
    try:
        return time.time() - max(0.0, float(alter))
    except (TypeError, ValueError):
        return None


# --- Rechnen ----------------------------------------------------------------

def abstand_m(lat1, lon1, lat2, lon2) -> float:
    """Luftlinie in Metern (Haversine)."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def entfernung_text(m: float) -> str:
    if m < 950:
        return f"{int(round(m, -1))} m"
    return f"{m / 1000:.1f} km".replace(".", ",")


def minuten_text(minuten: float) -> str:
    m = int(round(minuten))
    if m < 60:
        return "eine Minute" if m == 1 else f"{m} Minuten"
    h, r = divmod(m, 60)
    teil = "eine Stunde" if h == 1 else f"{h} Stunden"
    return teil + (f" {r} Minuten" if r else "")


# --- Nominatim (OpenStreetMap) ----------------------------------------------

def _nominatim(weg: str, params: dict):
    """Ein Aufruf mit Sekundensperre. None bei jedem Fehler."""
    global _nominatim_zuletzt
    with _nominatim_sperre:
        warte = 1.05 - (time.monotonic() - _nominatim_zuletzt)
        if warte > 0:
            time.sleep(warte)
        _nominatim_zuletzt = time.monotonic()
        try:
            with httpx.Client(timeout=ZEITGRENZE) as c:
                a = c.get(f"{NOMINATIM}/{weg}",
                          params={**params, "format": "jsonv2",
                                  "accept-language": "de"},
                          headers={"User-Agent": KENNUNG})
            if a.status_code != 200:
                return None
            return a.json()
        except (httpx.HTTPError, ValueError):
            return None


def ortsname(lat: float, lon: float) -> str:
    """Grober Name fuer einen Punkt: 'Berlin-Lankwitz'. '' wenn unbekannt."""
    schl = (round(lat, 2), round(lon, 2))
    if schl in _namen_speicher:
        return _namen_speicher[schl]
    d = _nominatim("reverse", {"lat": lat, "lon": lon, "zoom": 14})
    name = ""
    if isinstance(d, dict):
        a = d.get("address") or {}
        stadt = a.get("city") or a.get("town") or a.get("village") or a.get("municipality") or ""
        teil = a.get("suburb") or a.get("city_district") or a.get("quarter") or ""
        if stadt and teil and teil != stadt:
            name = f"{stadt}-{teil}"
        else:
            name = stadt or teil
    _namen_speicher[schl] = name
    return name


def adresse_suchen(text: str, nahe: tuple[float, float] | None = None
                   ) -> tuple[float, float, str] | None:
    """Adresse oder Ortsname -> (lat, lon, Klartext). Auf Deutschland begrenzt."""
    schl = (text or "").strip().lower()
    if not schl:
        return None
    if schl in _adressen_speicher:
        return _adressen_speicher[schl]
    params = {"q": text.strip(), "limit": 1, "countrycodes": "de"}
    if nahe:
        # Vorzugsbereich, nicht Grenze: "Schlossstrasse 1" gibt es oft.
        la, lo = nahe
        params["viewbox"] = f"{lo - 0.3},{la + 0.2},{lo + 0.3},{la - 0.2}"
    d = _nominatim("search", params)
    treffer = None
    if isinstance(d, list) and d:
        try:
            treffer = (float(d[0]["lat"]), float(d[0]["lon"]),
                       str(d[0].get("display_name") or text))
        except (KeyError, TypeError, ValueError):
            treffer = None
    _adressen_speicher[schl] = treffer
    return treffer


def _kurzadresse(eintrag: dict) -> str:
    a = eintrag.get("address") or {}
    strasse = " ".join(x for x in (a.get("road"), a.get("house_number")) if x)
    teil = a.get("suburb") or a.get("city_district") or a.get("city") or ""
    return ", ".join(x for x in (strasse, teil) if x)


def in_der_naehe(suchwort: str, lat: float, lon: float,
                 umkreis_km: float = KETTE_UMKREIS_KM, anzahl: int = 8) -> list[dict]:
    """Orte zu einem Suchwort im Umkreis, naechste zuerst.

    'Edeka', 'Apotheke', 'Baumarkt' -- Nominatim sucht im Kasten um den Punkt
    (bounded=1), sortiert wird hier nach Luftlinie.
    """
    wort = (suchwort or "").strip()
    if not wort:
        return []
    dlat = umkreis_km / 111.0
    dlon = umkreis_km / (111.0 * max(0.2, math.cos(math.radians(lat))))
    d = _nominatim("search", {
        "q": wort, "limit": 40, "bounded": 1, "addressdetails": 1,
        "viewbox": f"{lon - dlon},{lat + dlat},{lon + dlon},{lat - dlat}"})
    raus = []
    gesehen = set()
    for e in d if isinstance(d, list) else []:
        try:
            la, lo = float(e["lat"]), float(e["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        m = abstand_m(lat, lon, la, lo)
        if m > umkreis_km * 1000:
            continue
        schl = (round(la, 4), round(lo, 4))
        if schl in gesehen:
            continue
        gesehen.add(schl)
        raus.append({"name": str(e.get("name") or wort), "lat": la, "lon": lo,
                     "adresse": _kurzadresse(e), "abstand_m": m,
                     "art": str(e.get("type") or "")})
    raus.sort(key=lambda x: x["abstand_m"])
    return raus[:anzahl]


def maps_link(lat: float, lon: float, name: str = "") -> str:
    from urllib.parse import quote_plus
    q = f"{lat},{lon}" if not name else f"{name} {lat},{lon}"
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(q)}"


# --- Eigene Orte ------------------------------------------------------------

_GLEICH = {
    "zuhause": ("zuhause", "zu hause", "daheim", "home", "heim", "wohnung", "bei mir"),
    "arbeit": ("arbeit", "büro", "buero", "firma", "auf arbeit", "werkstatt"),
}


def _schluessel(name: str) -> str:
    n = " ".join((name or "").strip().lower().split())
    for kern, alle in _GLEICH.items():
        if n in alle:
            return kern
    return n


def _lesen(datei: str, vorgabe):
    try:
        return json.loads((ORDNER / datei).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vorgabe


def _schreiben(datei: str, daten) -> None:
    ORDNER.mkdir(parents=True, exist_ok=True)
    ziel = ORDNER / datei
    tmp = ziel.with_suffix(".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ziel)


def orte() -> dict:
    return _lesen("orte.json", {})


def ort_finden(name: str) -> dict | None:
    return orte().get(_schluessel(name))


def ort_setzen(name: str, lat: float, lon: float, radius_m: int | None = None,
               adresse: str = "") -> dict:
    with _sperre:
        alle = orte()
        schl = _schluessel(name)
        anzeigename = "Zuhause" if schl == "zuhause" else ("Arbeit" if schl == "arbeit"
                                                          else name.strip())
        r = int(radius_m or RADIUS_EIGEN_M)
        alle[schl] = {"name": anzeigename, "lat": round(float(lat), 5),
                      "lon": round(float(lon), 5),
                      "radius_m": max(RADIUS_MIN_M, min(RADIUS_MAX_M, r)),
                      "adresse": adresse, "angelegt": time.time()}
        _schreiben("orte.json", alle)
        eintrag = alle[schl]
    # Erinnerungen an diesem Ort ziehen mit um.
    _erinnerungen_nachziehen(schl, eintrag)
    return eintrag


def ort_loeschen(name: str) -> dict | None:
    with _sperre:
        alle = orte()
        weg = alle.pop(_schluessel(name), None)
        if weg is not None:
            _schreiben("orte.json", alle)
    return weg


# --- Ortserinnerungen -------------------------------------------------------

def _erinnerungen() -> dict:
    d = _lesen("erinnerungen.json", {})
    d.setdefault("stand", 0)
    d.setdefault("liste", [])
    d.setdefault("erledigt", [])
    return d


def erinnerungen() -> list[dict]:
    return _erinnerungen()["liste"]


def stand() -> int:
    return int(_erinnerungen()["stand"])


def _speichern_und_melden(d: dict) -> None:
    d["stand"] = int(d.get("stand", 0)) + 1
    # Erledigte nur eine Woche aufheben -- fuer "hat die Erinnerung geklappt?"
    grenze = time.time() - 7 * 86400
    d["erledigt"] = [e for e in d["erledigt"] if e.get("erledigt", 0) > grenze][-50:]
    _schreiben("erinnerungen.json", d)
    try:
        from .netz import handy
        handy.senden_an(None, {"art": "geofences", "stand": d["stand"]})
    except Exception:
        pass


def _zonen_belegt(d: dict) -> int:
    return sum(len(e.get("zonen") or []) for e in d["liste"])


def erinnerung_anlegen(text: str, ort: str, wann: str = "ankommen",
                       einmalig: bool = True, nahe: tuple[float, float] | None = None
                       ) -> tuple[dict | None, str]:
    """Eine Ortserinnerung. (erinnerung, fehlertext).

    Eigener Ort ("zuhause", "Arbeit", "Lieblingsladen") -> eine Zone.
    Sonst gilt das Wort als Laden/Kette: die Filialen im Umkreis von `nahe`
    (aktueller Ort, sonst Zuhause) werden je eine Zone. Gemeint ist dann
    "jede dieser Filialen" -- der Fahrplan sagt "die naechste bzw. jede".
    """
    text = " ".join((text or "").split())[:200]
    ort_roh = " ".join((ort or "").split())[:80]
    if not text or not ort_roh:
        return None, "Ich brauche, woran ich erinnern soll und an welchem Ort."
    wann = "verlassen" if str(wann).startswith("verl") else "ankommen"
    eigen = ort_finden(ort_roh)
    zonen = []
    art = "eigener"
    if eigen:
        zonen.append({"name": eigen["name"], "lat": eigen["lat"], "lon": eigen["lon"],
                      "radius_m": eigen["radius_m"], "adresse": eigen.get("adresse", "")})
        ort_name = eigen["name"]
    else:
        if _schluessel(ort_roh) in _GLEICH:
            wer = "Zuhause" if _schluessel(ort_roh) == "zuhause" else "die Arbeit"
            return None, (f"Ich weiß noch nicht, wo {wer} ist. Sag mir, wenn du dort "
                          "bist: „Merk dir, hier ist " + ("zu Hause" if wer == "Zuhause"
                                                           else "die Arbeit") + "“ – "
                          "oder nenn mir die Adresse.")
        if nahe is None:
            heim = ort_finden("zuhause")
            if heim:
                nahe = (heim["lat"], heim["lon"])
        if nahe is None:
            return None, ("Ich weiß gerade nicht, wo du bist, und Zuhause ist noch nicht "
                          "gemerkt – so finde ich keine Filialen in deiner Nähe.")
        filialen = in_der_naehe(ort_roh, nahe[0], nahe[1], KETTE_UMKREIS_KM, ZONEN_JE_KETTE)
        if not filialen:
            return None, (f"Einen Ort „{ort_roh}“ finde ich im Umkreis von "
                          f"{int(KETTE_UMKREIS_KM)} Kilometern nicht.")
        art = "kette"
        ort_name = ort_roh
        for f in filialen:
            zonen.append({"name": f["name"], "lat": round(f["lat"], 5),
                          "lon": round(f["lon"], 5), "radius_m": RADIUS_LADEN_M,
                          "adresse": f["adresse"]})
    with _sperre:
        d = _erinnerungen()
        frei = ZONEN_MAX - _zonen_belegt(d)
        if frei <= 0:
            return None, ("Das Handy kann höchstens 90 Orte gleichzeitig beobachten, und "
                          "die sind belegt. Lösch erst eine andere Ortserinnerung.")
        zonen = zonen[:frei]
        kennung = "oe" + uuid4().hex[:10]
        for i, z in enumerate(zonen, 1):
            z["id"] = f"{kennung}-{i}"
        e = {"id": kennung, "text": text, "ort": ort_name, "art": art, "wann": wann,
             "einmalig": bool(einmalig), "angelegt": time.time(), "zonen": zonen}
        d["liste"].append(e)
        _speichern_und_melden(d)
    return e, ""


def _erinnerungen_nachziehen(schl: str, ort: dict) -> None:
    with _sperre:
        d = _erinnerungen()
        geaendert = False
        for e in d["liste"]:
            if e.get("art") == "eigener" and _schluessel(e.get("ort", "")) == schl:
                for z in e["zonen"]:
                    z.update({"lat": ort["lat"], "lon": ort["lon"],
                              "radius_m": ort["radius_m"], "name": ort["name"]})
                geaendert = True
        if geaendert:
            _speichern_und_melden(d)


def erinnerung_finden(was: str) -> list[dict]:
    """Nach Text oder Ort -- fuer "loesch die Erinnerung mit der Milch"."""
    w = (was or "").strip().lower()
    alle = erinnerungen()
    if not w:
        return []
    return [e for e in alle if w in e["text"].lower() or w in e["ort"].lower()
            or e["id"] == was]


def erinnerung_loeschen(kennung: str) -> dict | None:
    with _sperre:
        d = _erinnerungen()
        for i, e in enumerate(d["liste"]):
            if e["id"] == kennung:
                weg = d["liste"].pop(i)
                _speichern_und_melden(d)
                return weg
    return None


def geofences() -> dict:
    """Was die App ueberwachen soll -- flach, eine Zeile je Zone."""
    d = _erinnerungen()
    zonen = []
    for e in d["liste"]:
        for z in e.get("zonen") or []:
            zonen.append({"id": z["id"], "erinnerung": e["id"], "name": z["name"],
                          "lat": z["lat"], "lon": z["lon"], "radius_m": z["radius_m"],
                          "ausloesen": e["wann"], "text": e["text"],
                          "titel": _meldetitel(e, z)})
    return {"stand": int(d["stand"]), "zonen": zonen,
            "erinnerungen": [_fuer_app(e) for e in d["liste"]]}


def _meldetitel(e: dict, z: dict) -> str:
    wo = z.get("name") or e["ort"]
    return (f"Du bist bei {wo}" if e["wann"] == "ankommen" else f"Du verlässt {wo}")


def _fuer_app(e: dict) -> dict:
    return {"id": e["id"], "text": e["text"], "ort": e["ort"], "wann": e["wann"],
            "einmalig": e["einmalig"], "angelegt": e["angelegt"],
            "orte": len(e.get("zonen") or [])}


def ausgeloest(zone: str = "", erinnerung: str = "", art: str = "",
               geraet: str = "") -> dict:
    """Das Handy meldet: Zone betreten/verlassen. Gibt die Antwort an die App.

    Doppelt gemeldet (zweite Filiale derselben Kette, Netz kam spaeter
    wieder) ist kein Fehler: dann {"gut": true, "schon": true}.
    """
    kennung = erinnerung or (zone.rsplit("-", 1)[0] if "-" in zone else "")
    with _sperre:
        d = _erinnerungen()
        e = next((x for x in d["liste"] if x["id"] == kennung), None)
        if e is None:
            schon = next((x for x in d["erledigt"] if x["id"] == kennung), None)
            if schon:
                return {"gut": True, "schon": True, "text": schon["text"]}
            return {"gut": False, "fehler": "diese Erinnerung gibt es nicht (mehr)"}
        z = next((x for x in e["zonen"] if x["id"] == zone), None) or (e["zonen"] or [{}])[0]
        if art and art != e["wann"]:
            return {"gut": False, "fehler": f"diese Erinnerung gilt beim {e['wann']}"}
        e["zuletzt"] = time.time()
        if e["einmalig"]:
            d["liste"].remove(e)
            e["erledigt"] = time.time()
            e["wo"] = z.get("name", e["ort"])
            d["erledigt"].append(e)
            _speichern_und_melden(d)
        else:
            _schreiben("erinnerungen.json", d)
    log.info("Ortserinnerung ausgeloest (%s) von %s", "einmalig" if e["einmalig"] else "bleibt",
             geraet or "?")
    return {"gut": True, "schon": False, "text": e["text"],
            "titel": _meldetitel(e, z), "bleibt": not e["einmalig"]}


# --- Fahrzeit ---------------------------------------------------------------

def fahrzeit(von: tuple[float, float], nach: tuple[float, float]) -> dict | None:
    """Reine Fahrzeit mit dem Auto (ohne Verkehr). None bei Fehler.

    {"sekunden", "meter", "autobahnen": {"A100", …}, "punkte": [(lat, lon), …]}
    """
    try:
        with httpx.Client(timeout=ZEITGRENZE) as c:
            a = c.get(f"{OSRM}/{von[1]},{von[0]};{nach[1]},{nach[0]}",
                      params={"overview": "full", "geometries": "geojson",
                              "steps": "true"},
                      headers={"User-Agent": KENNUNG})
        d = a.json() if a.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        return None
    if d.get("code") != "Ok" or not d.get("routes"):
        return None
    r = d["routes"][0]
    bahnen = set()
    for leg in r.get("legs") or []:
        for s in leg.get("steps") or []:
            for ref in str(s.get("ref") or "").split(";"):
                ref = ref.replace(" ", "").strip()
                if ref.startswith("A") and ref[1:2].isdigit():
                    bahnen.add(ref)
    punkte = [(p[1], p[0]) for p in (r.get("geometry") or {}).get("coordinates") or []]
    return {"sekunden": float(r.get("duration") or 0), "meter": float(r.get("distance") or 0),
            "autobahnen": bahnen, "punkte": punkte}


def verkehr_auf_strecke(route: dict, naehe_m: float = 800) -> list[dict]:
    """Stau/Sperrung der Autobahn GmbH, die nahe an der Route liegen.

    Gefiltert wird ueber den Abstand der Meldung zu den Routenpunkten. Die
    Fahrtrichtung kann so nicht sicher getrennt werden; eine Meldung der
    Gegenrichtung kann mitkommen -- der Satz sagt deshalb "gemeldet", nicht
    "du stehst gleich".
    """
    if not route or not route.get("autobahnen"):
        return []
    from .werkzeuge import unterwegs as uw
    punkte = route["punkte"][::max(1, len(route["punkte"]) // 400)]
    raus = []
    for bahn in sorted(route["autobahnen"]):
        stand, d = uw._holen(f"{uw.AUTOBAHN}/{bahn}/services/warning")
        if stand != 200:
            continue
        for e in d.get("warning") or []:
            k = e.get("coordinate") or {}
            try:
                la, lo = float(k["lat"]), float(k["long"])
            except (KeyError, TypeError, ValueError):
                continue
            if min((abstand_m(la, lo, p[0], p[1]) for p in punkte), default=1e9) > naehe_m:
                continue
            verlust = uw._verlust(e)
            gesperrt = uw._gesperrt(e)
            if not verlust and not gesperrt:
                continue
            raus.append({"autobahn": bahn, "art": uw._art(e), "minuten": verlust,
                         "wo": uw._ort(e), "gesperrt": gesperrt})
    raus.sort(key=lambda x: (not x["gesperrt"], -x["minuten"]))
    return raus


def verkehr_satz(meldungen: list[dict]) -> str:
    if not meldungen:
        return ""
    m = meldungen[0]
    satz = f"{m['art']} auf der {m['autobahn']}"
    if m["wo"]:
        satz += f" {m['wo']}"
    if m["minuten"]:
        satz += f" (etwa {minuten_text(m['minuten'])} länger)"
    if len(meldungen) > 1:
        satz += f", dazu {len(meldungen) - 1} weitere Meldung" + ("en" if len(meldungen) > 2 else "")
    return satz


# --- Losgeh-Warnung ---------------------------------------------------------

_gewarnt: dict[str, float] = {}


async def termine_mit_ort(stunden: float = SCHAU_STUNDEN) -> list[dict]:
    """Google-Termine der naechsten Stunden, die einen Ort haben."""
    try:
        from .werkzeuge import google
        if not google.bereit():
            return []
        from .netz import seitenleiste as sl
        dienst = await sl._dienst()
        if dienst is None:
            return []
        kalender = [k for k in await sl._kalenderliste(dienst) if k["sichtbar"]]
    except Exception as e:
        log.warning("Termine fuer die Losgeh-Warnung nicht geholt: %s", type(e).__name__)
        return []
    von = datetime.now().astimezone()
    bis = von + timedelta(hours=stunden)

    def holen():
        raus = []
        for kal in kalender:
            try:
                r = dienst.events().list(calendarId=kal["id"], timeMin=von.isoformat(),
                                         timeMax=bis.isoformat(), singleEvents=True,
                                         orderBy="startTime", maxResults=50).execute()
            except Exception:
                continue
            for e in r.get("items", []):
                if e.get("status") == "cancelled":
                    continue
                t = sl._termin_aus(e, kal)
                if t["ganztags"] or not t["ort"].strip():
                    continue
                raus.append(t)
        return raus

    return await asyncio.to_thread(holen)


_fenster_speicher: dict = {"zeit": 0.0, "fenster": []}


async def ort_fenster(stunden: float = 24) -> list[dict]:
    """Wann der Server fuer die Losgeh-Warnung einen Ort braucht.

    Je Termin mit Adresse in den naechsten `stunden`: die zwei Stunden davor.
    Die App schickt NUR in diesen Fenstern (und nur mit Schalter an) hoechstens
    alle 15 Minuten einen groben Ort -- auch wenn sie im Hintergrund ist und
    der Draht zu. Ausserhalb der Fenster nie. Zehn Minuten zwischengespeichert,
    damit nicht jeder Abruf der Geofences den Kalender fragt.
    """
    if time.time() - _fenster_speicher["zeit"] < 600:
        return _fenster_speicher["fenster"]
    fenster = []
    for t in await termine_mit_ort(stunden):
        b = _termin_beginn(t)
        if b is None:
            continue
        ende = b.timestamp()
        fenster.append({"von": ende - 2 * 3600, "bis": ende})
    _fenster_speicher.update(zeit=time.time(), fenster=fenster)
    return fenster


def _termin_beginn(t: dict) -> datetime | None:
    try:
        b = datetime.fromisoformat(str(t["beginn"]))
    except (KeyError, ValueError):
        return None
    return b if b.tzinfo else b.astimezone()


def _startpunkt() -> tuple[tuple[float, float] | None, str]:
    """Von wo gerechnet wird: letzter Ort (wenn frisch genug), sonst Zuhause."""
    ort = letzter(30 * 60)
    if ort:
        return (ort["lat"], ort["lon"]), "von deinem Standort"
    heim = ort_finden("zuhause")
    if heim:
        return (heim["lat"], heim["lon"]), "ab zu Hause gerechnet"
    from .werkzeuge import wetter
    return (wetter.HEIMAT_LAT, wetter.HEIMAT_LON), f"ab {wetter.HEIMAT_NAME} gerechnet"


def losgeh_pruefen(termine: list[dict], jetzt: datetime | None = None,
                   start: tuple[tuple[float, float] | None, str] | None = None,
                   immer: bool = False) -> list[dict]:
    """Welche Termine jetzt eine Losgeh-Warnung brauchen.

    Fuer jeden Termin: Ziel finden, Fahrzeit + Stau + PUFFER_MIN.
    Faellig, wenn die Losgehzeit in hoechstens VORLAUF_MIN Minuten ist
    (oder schon vorbei, der Termin aber noch nicht). immer=True rechnet
    alle durch (zum Ansehen/Pruefen), ohne Faelligkeit.
    """
    jetzt = jetzt or datetime.now().astimezone()
    von, wie = start or _startpunkt()
    raus = []
    for t in termine:
        beginn = _termin_beginn(t)
        if beginn is None or beginn <= jetzt:
            continue
        ziel = adresse_suchen(t["ort"], nahe=von)
        if ziel is None or von is None:
            continue
        if abstand_m(von[0], von[1], ziel[0], ziel[1]) < 300:
            continue      # schon da
        route = fahrzeit(von, (ziel[0], ziel[1]))
        if route is None:
            continue
        stau = verkehr_auf_strecke(route)
        verlust = sum(m["minuten"] for m in stau[:3])
        fahrt_min = route["sekunden"] / 60 + verlust
        losgehen = beginn - timedelta(minutes=fahrt_min + PUFFER_MIN)
        bis_los = (losgehen - jetzt).total_seconds() / 60
        faellig = bis_los <= VORLAUF_MIN
        if not (faellig or immer):
            continue
        if bis_los >= 1.5:
            satz = f"In {minuten_text(bis_los)} los"
        else:
            satz = "Jetzt los"
        satz += f" zu „{t['titel'] or 'deinem Termin'}“ um {beginn.strftime('%H:%M')}"
        satz += f": {minuten_text(fahrt_min)} Fahrt"
        sv = verkehr_satz(stau)
        if sv:
            satz += f", {sv}"
        satz += f" ({wie})."
        raus.append({"termin": t, "beginn": beginn, "losgehen": losgehen,
                     "fahrt_min": fahrt_min, "stau": stau, "faellig": faellig,
                     "text": satz, "schluessel": f"{t.get('id')}@{t.get('beginn')}"})
    return raus


_ruf: dict = {"melden": None, "sagen": None}


def einrichten(sagen=None, melden=None) -> None:
    """Aus werkzeuge/__init__.bauen: wie Sarvis von selbst spricht und meldet."""
    _ruf["sagen"] = sagen
    _ruf["melden"] = melden


async def wache() -> None:
    """Der Hintergrundtakt fuer die Losgeh-Warnung. Laeuft fuer immer.

    Gestartet beim Hochfahren des Endpunkts (netz/standort.py, on_startup).
    """
    await asyncio.sleep(60)          # erst nach dem Hochfahren
    while True:
        try:
            await losgeh_durchgang(_ruf["melden"], _ruf["sagen"])
        except Exception as e:
            log.warning("Losgeh-Warnung: %s: %s", type(e).__name__, e)
        await asyncio.sleep(TAKT_S)


async def losgeh_durchgang(melden=None, sagen=None, termine=None) -> list[dict]:
    if termine is None:
        termine = await termine_mit_ort()
    if not termine:
        return []
    # Fuer bald anstehende Termine darf der aktuelle Ort gefragt werden --
    # das ist der zweite erlaubte Zweck laut Fahrplan.
    bald = [t for t in termine if (b := _termin_beginn(t)) and
            b - datetime.now().astimezone() < timedelta(hours=2)]
    if bald and not letzter(10 * 60):
        try:
            await ort_holen(10 * 60, zweck="losgehen")
        except Exception:
            pass
    warnungen = await asyncio.to_thread(losgeh_pruefen, termine)
    jetzt = time.time()
    for k in [k for k, v in _gewarnt.items() if v < jetzt - 86400]:
        _gewarnt.pop(k, None)
    raus = []
    for w in warnungen:
        if w["schluessel"] in _gewarnt:
            continue
        _gewarnt[w["schluessel"]] = jetzt
        raus.append(w)
        if melden is not None:
            try:
                melden("Losgehen", w["text"])
            except Exception as e:
                log.warning("Losgeh-Push nicht verschickt: %s", e)
        if sagen is not None:
            try:
                await sagen(w["text"])
            except Exception:
                pass
    return raus

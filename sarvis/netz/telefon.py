"""Andockstelle fuer den Telefon-Dienst (seit 05.12.2026).

Der Anrufbeantworter laeuft als EIGENER Dienst neben Sarvis
(/srv/storage/projects/sarvis-telefon, systemd-Benutzerdienst, weil er an
Bluetooth und PipeWire des Hosts haengt). Er fuehrt das Gespraech selbst --
mit einem eigenen, lokalen Kopf, der NICHTS weiss und NICHTS kann.

Sarvis leiht ihm nur zwei Sinnesorgane und nimmt das Ergebnis an:

    POST /intern/telefon/hoeren     rohes PCM s16le 16 kHz mono -> {"text"}
    POST /intern/telefon/sprechen   {"text"} -> rohes PCM float32 mono,
                                    Abtastrate in X-Rate, gestreamt
    POST /intern/telefon/kontakt    {"nummer"} -> {"name"} (nur der Name,
                                    aus Saschas Google-Kontakten)
    POST /intern/telefon/anruf      fertige Anrufnotiz -> ablegen + Push

Warum geliehen und nicht im Dienst geladen: Whisper liegt schon auf der
Grafikkarte (1,3 GB), ein zweites waere dieselbe Arbeit doppelt -- und die
Stimme soll dieselbe sein wie in der App (Pocket "juergen").

WAS HIER NICHT HINEINGEHT: Der Telefon-Dienst bekommt nichts aus Sarvis'
Gedaechtnis, Kalender, Konten. Die einzige Auskunft ist der Name zu einer
Nummer -- fuer die Notiz an Sascha und die Begruessung (PLAN.md, Regel 1).

Zugang wie bei objekte: nur 127.0.0.1, nicht ueber Caddy (der setzt
X-Real-IP), und ein eigener Schluessel TELEFON_API_KEY.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from aiohttp import web

from .. import config

log = logging.getLogger("sarvis.telefon")

ORDNER = Path("/srv/data/sarvis/telefon")
ANRUFE = ORDNER / "anrufe.jsonl"
HOEREN_MAX = 16000 * 2 * 60          # eine Aeusserung hoechstens 60 s
TEXT_MAX = 600
KONTAKTE_FRISCH_S = 3600

_sinne = {"ohren": None, "mund": None}
_kontakte = {"zeit": 0.0, "nummern": {}}


def einrichten(ohren, mund) -> None:
    _sinne["ohren"] = ohren
    _sinne["mund"] = mund


def _schluessel() -> str:
    return str(config._env_werte().get("TELEFON_API_KEY") or "")


def _intern(anfrage: web.Request) -> web.Response | None:
    if (anfrage.remote not in ("127.0.0.1", "::1")
            or "X-Real-IP" in anfrage.headers
            or "X-Forwarded-For" in anfrage.headers):
        return web.json_response({"fehler": "nur intern"}, status=403)
    soll = _schluessel()
    ist = anfrage.headers.get("X-Telefon-Schluessel", "")
    if not soll or not hmac.compare_digest(soll, ist):
        return web.json_response({"fehler": "kein Zugang"}, status=401)
    return None


# --- Nummern -------------------------------------------------------------------

def nummer_normal(roh: str) -> str:
    """+49 170 1234567, 0170/1234567, 0049170... -> 491701234567."""
    z = re.sub(r"[^\d+]", "", str(roh or ""))
    if z.startswith("+"):
        z = z[1:]
    elif z.startswith("00"):
        z = z[2:]
    elif z.startswith("0"):
        z = "49" + z[1:]
    return z


def nummer_lesbar(roh: str) -> str:
    """491707427920 -> 0170 7427920 (deutsch), sonst +<land>..."""
    n = nummer_normal(roh)
    if not n:
        return ""
    if n.startswith("49"):
        rest = "0" + n[2:]
        if rest.startswith("01") and len(rest) > 4:
            return f"{rest[:4]} {rest[4:]}"
        return rest
    return "+" + n


def _kontakte_laden() -> dict:
    from ..werkzeuge import google
    dienst = google._dienst("people", "v1")
    if dienst is None:
        return {}
    nummern, seite = {}, None
    for _ in range(20):
        a = dienst.people().connections().list(
            resourceName="people/me", personFields="names,phoneNumbers",
            pageSize=1000, pageToken=seite).execute()
        for p in a.get("connections", []):
            name = (p.get("names") or [{}])[0].get("displayName", "")
            for t in p.get("phoneNumbers") or []:
                n = nummer_normal(t.get("canonicalForm") or t.get("value"))
                if name and len(n) >= 6:
                    nummern[n] = name
        seite = a.get("nextPageToken")
        if not seite:
            break
    return nummern


async def name_zu(nummer: str) -> str:
    n = nummer_normal(nummer)
    if len(n) < 6:
        return ""
    if time.time() - _kontakte["zeit"] > KONTAKTE_FRISCH_S:
        try:
            _kontakte["nummern"] = await asyncio.to_thread(_kontakte_laden)
            _kontakte["zeit"] = time.time()
        except Exception as e:
            log.warning("Kontakte nicht geladen: %s", e)
    return _kontakte["nummern"].get(n, "")


# --- Routen --------------------------------------------------------------------

async def hoeren(anfrage: web.Request) -> web.Response:
    if (nein := _intern(anfrage)) is not None:
        return nein
    ohren = _sinne["ohren"]
    if ohren is None:
        return web.json_response({"fehler": "Ohren fehlen"}, status=503)
    daten = await anfrage.read()
    if not daten or len(daten) > HOEREN_MAX or len(daten) % 2:
        return web.json_response({"fehler": "Laenge"}, status=400)
    proben = np.frombuffer(daten, dtype="<i2").astype("float32") / 32768.0
    hinweise = anfrage.headers.get("X-Hinweise") or None
    try:
        text = await asyncio.to_thread(ohren.hoeren, proben, hinweise)
    except Exception as e:
        log.warning("Telefon hoeren: %s", e)
        return web.json_response({"fehler": "Whisper"}, status=500)
    return web.json_response({"text": text})


async def sprechen(anfrage: web.Request) -> web.StreamResponse:
    if (nein := _intern(anfrage)) is not None:
        return nein
    mund = _sinne["mund"]
    if mund is None:
        return web.json_response({"fehler": "Mund fehlt"}, status=503)
    try:
        text = str((await anfrage.json()).get("text") or "").strip()[:TEXT_MAX]
    except Exception:
        return web.json_response({"fehler": "kein JSON"}, status=400)
    if not text:
        return web.json_response({"fehler": "leer"}, status=400)

    schleife = asyncio.get_running_loop()
    schlange: asyncio.Queue = asyncio.Queue()

    def erzeugen():
        try:
            for proben, rate, _ in mund.sprechen_strom(text):
                if len(proben):
                    schleife.call_soon_threadsafe(
                        schlange.put_nowait, (np.asarray(proben, "float32"), rate))
        except Exception as e:
            log.warning("Telefon sprechen: %s", e)
        finally:
            schleife.call_soon_threadsafe(schlange.put_nowait, None)

    faden = asyncio.create_task(asyncio.to_thread(erzeugen))
    erstes = await schlange.get()
    if erstes is None:
        await faden
        return web.json_response({"fehler": "keine Stimme"}, status=500)
    antwort = web.StreamResponse(headers={
        "Content-Type": "application/octet-stream",
        "X-Rate": str(int(erstes[1]))})
    await antwort.prepare(anfrage)
    stueck = erstes
    try:
        while stueck is not None:
            await antwort.write(stueck[0].tobytes())
            stueck = await schlange.get()
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    await faden
    await antwort.write_eof()
    return antwort


async def kontakt(anfrage: web.Request) -> web.Response:
    if (nein := _intern(anfrage)) is not None:
        return nein
    try:
        nummer = str((await anfrage.json()).get("nummer") or "")
    except Exception:
        return web.json_response({"fehler": "kein JSON"}, status=400)
    return web.json_response({"name": await name_zu(nummer)})


def _kurz(x, n: int) -> str:
    return re.sub(r"\s+", " ", str(x or "")).strip()[:n]


async def anruf(anfrage: web.Request) -> web.Response:
    """Die fertige Notiz zu einem Anruf. Keine Mitschrift, nur das Ergebnis."""
    if (nein := _intern(anfrage)) is not None:
        return nein
    try:
        d = await anfrage.json()
    except Exception:
        return web.json_response({"fehler": "kein JSON"}, status=400)
    if not isinstance(d, dict):
        return web.json_response({"fehler": "Form"}, status=400)
    nummer = _kurz(d.get("nummer"), 40)
    eintrag = {
        "id": _kurz(d.get("id"), 40),
        "zeit": float(d.get("zeit") or time.time()),
        "nummer": nummer,
        "name": _kurz(d.get("name"), 80) or (await name_zu(nummer) if nummer else ""),
        "art": _kurz(d.get("art"), 20) or "nachricht",
        "worum": _kurz(d.get("worum"), 500),
        "rueckruf": bool(d.get("rueckruf")),
        "dringend": bool(d.get("dringend")),
        "dauer_s": int(d.get("dauer_s") or 0),
    }
    ORDNER.mkdir(parents=True, exist_ok=True)
    with ANRUFE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")

    wer = wer_text(eintrag)
    if eintrag["art"] == "werbung":
        titel, text = "Anruf: Werbung abgewimmelt", wer
    else:
        titel = ("DRINGEND: " if eintrag["dringend"] else "") + f"Anruf: {wer}"
        text = eintrag["worum"] or "Keine Nachricht hinterlassen."
        if eintrag["rueckruf"]:
            text += " (Rückruf erbeten)"
    try:
        from . import push
        push.benachrichtigen(titel, text, "meldung")   # Web-App (Service Worker)
    except Exception as e:
        log.warning("Push Anruf: %s", e)
    # Die Handy-App empfaengt KEIN Web Push, nur Meldungen am Draht
    # (geraet/Meldungen.kt, Rueckmeldung 05.12.) -- also zusaetzlich ein
    # Verlaufseintrag sarvis/meldung, wie beim Leitstand (netz/leitstand.py).
    try:
        _draht_melden(titel, text, eintrag)
    except Exception as e:
        log.warning("Draht-Meldung Anruf: %s", e)
    log.info("Anruf notiert (%s, %s s)", eintrag["art"], eintrag["dauer_s"])
    return web.json_response({"ok": True})


def _draht_melden(titel: str, text: str, eintrag: dict) -> None:
    """daten.art = "anruf"; nummer als E.164 fuer einen Rueckruf-Knopf."""
    from .. import anzeige as anzeige_modul
    from .. import gespraeche
    nummer = nummer_normal(eintrag.get("nummer") or "")
    e = gespraeche.eintragen(gespraeche.aktiv(), "sarvis", "meldung",
                             f"{titel}: {text}",
                             {"art": "anruf", "titel": titel,
                              "nummer": f"+{nummer}" if nummer else "",
                              "dringend": eintrag["dringend"]}, "")
    e.pop("erster_zuruf", None)
    anzeige_modul.aktuelle().eintrag(e)


# --- Fuer das Werkzeug ---------------------------------------------------------

def wer_text(e: dict) -> str:
    """Regel 5a: Nummer IMMER mit -- auch bei Kontakten."""
    nummer = nummer_lesbar(e.get("nummer") or "")
    if not nummer:
        return (e.get("name") or "Unbekannt") + " (Nummer unterdrückt)"
    if e.get("name"):
        return f"{e['name']} ({nummer})"
    return nummer


def anrufe(seit: float = 0.0, anzahl: int = 20) -> list[dict]:
    if not ANRUFE.exists():
        return []
    alle = []
    for zeile in ANRUFE.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(zeile)
        except ValueError:
            continue
        if e.get("zeit", 0) >= seit:
            alle.append(e)
    return alle[-anzahl:][::-1]


def zeit_text(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%d.%m. %H:%M")


def anmelden(app: web.Application) -> None:
    app.router.add_post("/intern/telefon/hoeren", hoeren)
    app.router.add_post("/intern/telefon/sprechen", sprechen)
    app.router.add_post("/intern/telefon/kontakt", kontakt)
    app.router.add_post("/intern/telefon/anruf", anruf)

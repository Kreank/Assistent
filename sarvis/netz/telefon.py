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
# Der volle Wortlaut des Anrufers, je Anruf eine Datei (seit 08.12.2026).
# Bewusst NICHT in anrufe.jsonl: Die Notiz bleibt, der Wortlaut ist eine
# Mitschrift und wird wie die im Telefon-Dienst nach 30 Tagen geloescht
# (PLAN sarvis-telefon, Mitschrift Regel 5).
WORTLAUT = ORDNER / "wortlaut"
WORTLAUT_TAGE = 30
# Eine Aeusserung hoechstens 180 s (vorher 60). Der Dienst schneidet
# selbst erst bei 150 s -- hier darf nichts mit "Laenge" abgelehnt werden,
# was er schickt; abgelehnt hiesse: der ganze Satz ist weg.
HOEREN_MAX = 16000 * 2 * 180
TEXT_MAX = 600
KONTAKTE_FRISCH_S = 3600

_sinne = {"ohren": None, "mund": None}
_kontakte = {"zeit": 0.0, "nummern": {}}


def einrichten(ohren, mund) -> None:
    _sinne["ohren"] = ohren
    _sinne["mund"] = mund


def wecker_setzen(wecker) -> None:
    """Fuer die Erinnerung an einen Termin, den ein Anrufer genannt hat."""
    _sinne["wecker"] = wecker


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
    name = _kontakte["nummern"].get(n, "")
    if not name:
        # Seit 06.12.2026 auch die Handy-Kontakte (Etappe 6) -- viele
        # Nummern stehen nur im Telefonbuch des Handys, nicht bei Google.
        try:
            from .. import kontakte
            name = await asyncio.to_thread(kontakte.name_zu_nummer, nummer)
        except Exception as e:
            log.warning("Handy-Kontakte nicht gelesen: %s", e)
    return name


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
    # X-Hinweise wird bewusst NICHT mehr an Whisper gegeben (08.12.2026):
    # Hotwords liessen ganze Saetze verschwinden. Siehe config.HOTWORDS.
    try:
        text = await asyncio.to_thread(ohren.hoeren, proben, None)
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


# --- Der Kopf am Telefon: Claude (Sascha, 06.12.2026) --------------------
# "Denken tust du! Schon immer!" -- kein lokales Modell. Je Anruf ein eigenes,
# kurzlebiges Gespraech, getrennt von Saschas Faden (PLAN.md "Ein Anruf ist ein
# zweites Gespraech"):
# - tools=[]: keine eingebauten Werkzeuge, keine MCP-Server, kein Projekt-
#   kontext. Er kann buchstaeblich nichts ausser Text liefern.
# - Den Vorspann schickt der Telefon-Dienst; Saschas Gedaechtnis/Zustand
#   kommt hier NICHT hinein (harte Regel 1).
# - Nach dem Anruf wird die Sitzungsdatei geloescht -- die Mitschrift gibt es
#   nur beim Telefon-Dienst, der sie nach 30 Tagen loescht.

_KOPF_ORDNER = Path("/tmp/telefon-kopf")
_koepfe: dict[str, dict] = {}


async def _kein_werkzeug(name, eingabe, kontext):
    from claude_agent_sdk import PermissionResultDeny
    return PermissionResultDeny(message="Am Telefon gibt es keine Werkzeuge.")


async def _kopf_oeffnen(kennung: str, vorspann: str) -> dict:
    from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient
    _KOPF_ORDNER.mkdir(exist_ok=True)
    klient = ClaudeSDKClient(options=ClaudeAgentOptions(
        model=config.MODELL, system_prompt=vorspann, tools=[], allowed_tools=[],
        mcp_servers={}, strict_mcp_config=True, setting_sources=[],
        permission_mode="default", can_use_tool=_kein_werkzeug,
        effort="low", cwd=str(_KOPF_ORDNER),
        env={"ENABLE_TOOL_SEARCH": "false"}))
    await klient.connect()
    k = {"klient": klient, "sperre": asyncio.Lock(), "seit": time.time(),
         "sitzung": ""}
    _koepfe[kennung] = k
    return k


async def _kopf_schliessen(kennung: str) -> None:
    k = _koepfe.pop(kennung, None)
    if not k:
        return
    try:
        await k["klient"].disconnect()
    except Exception:
        pass
    if k["sitzung"]:
        for f in (Path.home() / ".claude" / "projects").glob(f"*/{k['sitzung']}.jsonl"):
            try:
                f.unlink()
            except OSError:
                pass


async def _aufraeumen_koepfe() -> None:
    for kennung, k in list(_koepfe.items()):
        if time.time() - k["seit"] > 600:
            await _kopf_schliessen(kennung)


async def kopf_start(anfrage: web.Request) -> web.Response:
    if (nein := _intern(anfrage)) is not None:
        return nein
    d = await anfrage.json()
    kennung, vorspann = _kurz(d.get("id"), 40), str(d.get("vorspann") or "")
    if not kennung or not vorspann:
        return web.json_response({"fehler": "id/vorspann"}, status=400)
    await _aufraeumen_koepfe()
    if kennung not in _koepfe:
        t = time.monotonic()
        await _kopf_oeffnen(kennung, vorspann)
        log.info("Telefon-Kopf bereit (%.1f s)", time.monotonic() - t)
    return web.json_response({"ok": True})


async def kopf_frage(anfrage: web.Request) -> web.Response:
    """Ein Zug: Text rein, Antworttext raus. Nichts sonst."""
    from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock
    if (nein := _intern(anfrage)) is not None:
        return nein
    d = await anfrage.json()
    # 4000 Zeichen waren zu knapp (08.12.2026): Zum Zusammenfassen geht
    # die GANZE Mitschrift plus Anweisung hierher, und drei Minuten Anruf
    # sind leicht 3000 Zeichen -- das Ende des Anrufs fiel weg.
    kennung, text = _kurz(d.get("id"), 40), str(d.get("text") or "")[:40000]
    k = _koepfe.get(kennung)
    if k is None:
        if not d.get("vorspann"):
            return web.json_response({"fehler": "kein Kopf"}, status=404)
        k = await _kopf_oeffnen(kennung, str(d["vorspann"]))
    t = time.monotonic()
    teile: list[str] = []
    async with k["sperre"]:
        await k["klient"].query(text)
        async for n in k["klient"].receive_response():
            if isinstance(n, AssistantMessage):
                teile += [b.text for b in n.content if isinstance(b, TextBlock)]
            elif isinstance(n, ResultMessage):
                k["sitzung"] = getattr(n, "session_id", "") or k["sitzung"]
    log.info("Telefon-Kopf antwortet (%.1f s)", time.monotonic() - t)
    return web.json_response({"text": "".join(teile)})


async def kopf_ende(anfrage: web.Request) -> web.Response:
    if (nein := _intern(anfrage)) is not None:
        return nein
    d = await anfrage.json()
    await _kopf_schliessen(_kurz(d.get("id"), 40))
    return web.json_response({"ok": True})


# --- Terminabgleich (Sascha, 06.12.2026) ---------------------------------
# Ein Anrufer sagt "wir haben morgen 12 Uhr einen Termin". Der Telefon-Dienst
# fragt hier NUR: steht zu dieser Zeit etwas im Kalender, ja oder nein? Er
# bekommt keinen Titel, keinen anderen Termin, nichts aus dem Kalender --
# nur das eine Ja/Nein auf eine Behauptung, die der Anrufer selbst gemacht
# hat. Verneint wird am Telefon nie ("steht nicht drin" sagt er nicht).

_FUELL = {"termin", "uhr", "morgen", "heute", "bescheid", "sagen", "erinnern",
          "erinnerung", "wegen", "einen", "einem", "haben", "wir", "der", "die",
          "das", "und", "bei", "beim", "mit", "fuer", "für", "noch", "sascha"}


def _termin_daten(d) -> dict | None:
    if not isinstance(d, dict):
        return None
    datum = _kurz(d.get("datum"), 10)
    uhrzeit = _kurz(d.get("uhrzeit"), 5)
    try:
        tag = datetime.strptime(datum, "%Y-%m-%d").date()
    except ValueError:
        return None
    heute = datetime.now().date()
    if not (heute <= tag <= heute.replace(year=heute.year + 1)):
        return None
    if uhrzeit and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", uhrzeit):
        uhrzeit = ""
    return {"datum": tag.isoformat(), "uhrzeit": uhrzeit,
            "worum": _kurz(d.get("worum"), 120)}


async def _steht_im_kalender(t: dict) -> bool:
    from datetime import timedelta
    from ..werkzeuge import google
    dienst = await google._hole("calendar", "v3")
    if dienst is None:
        return False
    tag = datetime.strptime(t["datum"], "%Y-%m-%d").astimezone()
    von, bis = tag, tag + timedelta(days=1)
    antwort = await asyncio.to_thread(
        lambda: dienst.events().list(
            calendarId="primary", timeMin=von.isoformat(), timeMax=bis.isoformat(),
            singleEvents=True, orderBy="startTime", maxResults=50).execute())
    woerter = {w for w in re.findall(r"\w{4,}", t.get("worum", "").lower())} - _FUELL
    for e in antwort.get("items", []):
        start = (e.get("start") or {}).get("dateTime")
        text = " ".join(str(e.get(k) or "") for k in
                        ("summary", "location", "description")).lower()
        passt_wort = any(w in text for w in woerter)
        if t["uhrzeit"]:
            if not start:
                continue
            beginn = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone()
            h, m = map(int, t["uhrzeit"].split(":"))
            soll = beginn.replace(hour=h, minute=m, second=0)
            if abs((beginn - soll).total_seconds()) <= 20 * 60:
                return True
        elif passt_wort:
            return True
    return False


async def termin(anfrage: web.Request) -> web.Response:
    if (nein := _intern(anfrage)) is not None:
        return nein
    try:
        t = _termin_daten(await anfrage.json())
    except Exception:
        t = None
    if t is None:
        return web.json_response({"steht": False})
    try:
        steht = await _steht_im_kalender(t)
    except Exception as e:
        log.warning("Terminabgleich: %s", e)
        steht = False
    return web.json_response({"steht": steht})


def _erinnerung_stellen(t: dict, wer: str) -> str:
    """Sarvis erinnert Sascha am Termintag (2 h vorher, ohne Uhrzeit 8 Uhr)."""
    from datetime import timedelta
    wecker = _sinne.get("wecker")
    if wecker is None:
        return ""
    tag = datetime.strptime(t["datum"], "%Y-%m-%d")
    if t["uhrzeit"]:
        h, m = map(int, t["uhrzeit"].split(":"))
        beginn = tag.replace(hour=h, minute=m)
        wann = (beginn - timedelta(hours=2)).astimezone()
    else:
        wann = tag.replace(hour=8).astimezone()
    jetzt = datetime.now().astimezone()
    if wann <= jetzt + timedelta(minutes=5):
        return ""
    um = f" um {t['uhrzeit']} Uhr" if t["uhrzeit"] else ""
    was = (f"Termin{um}" + (f": {t['worum']}" if t.get("worum") else "")
           + f" (angerufen hat {wer})"
           + ("" if t.get("steht") else ", steht nicht im Kalender"))
    wecker.stellen_bis(wann, was)
    return f"{wann:%d.%m. %H:%M}"


def _termin_text(t: dict) -> str:
    tage = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    tag = datetime.strptime(t["datum"], "%Y-%m-%d")
    s = f"Termin {tage[tag.weekday()]} {tag:%d.%m.}"
    if t["uhrzeit"]:
        s += f" {t['uhrzeit']} Uhr"
    s += " – steht im Kalender" if t.get("steht") else " – steht NICHT im Kalender"
    return s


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
        # Grosszuegig: Ging die Zusammenfassung schief, steht hier der
        # volle Wortlaut des Anrufers -- der darf nicht gekappt werden.
        "worum": _kurz(d.get("worum"), 4000),
        "rueckruf": bool(d.get("rueckruf")),
        "dringend": bool(d.get("dringend")),
        "dauer_s": int(d.get("dauer_s") or 0),
    }
    t = _termin_daten(d.get("termin"))
    if t is not None:
        t["steht"] = bool((d.get("termin") or {}).get("steht"))
        eintrag["termin"] = t
    wortlaut = [str(x).strip() for x in (d.get("wortlaut") or [])
                if str(x).strip()] if isinstance(d.get("wortlaut"), list) else []
    if wortlaut and eintrag["id"] and re.fullmatch(r"[\w-]+", eintrag["id"]):
        wortlaut_ablegen(eintrag["id"], wortlaut)
        eintrag["wortlaut"] = True        # nur der Hinweis, dass es ihn gibt
    ORDNER.mkdir(parents=True, exist_ok=True)
    with ANRUFE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")

    wer = wer_text(eintrag)
    if eintrag["art"] == "werbung":
        titel, text = "Anruf: Werbung abgewimmelt", wer
    else:
        titel = ("DRINGEND: " if eintrag["dringend"] else "") + f"Anruf: {wer}"
        text = eintrag["worum"] or "Keine Nachricht hinterlassen."
        if eintrag.get("wortlaut"):
            text += " · Wortlaut unter „Anrufe“"
        if eintrag["rueckruf"]:
            text += " (Rückruf erbeten)"
        if t is not None:
            text += f" · {_termin_text(t)}"
            try:
                wann = _erinnerung_stellen(t, wer)
                if wann:
                    text += f" · Erinnerung am {wann}"
            except Exception as e:
                log.warning("Erinnerung Anruf: %s", e)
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


def wortlaut_ablegen(kennung: str, zeilen: list[str]) -> None:
    WORTLAUT.mkdir(parents=True, exist_ok=True)
    (WORTLAUT / f"{kennung}.json").write_text(
        json.dumps(zeilen, ensure_ascii=False), encoding="utf-8")
    wortlaut_aufraeumen()


def wortlaut(kennung: str) -> list[str]:
    """Was der Anrufer gesagt hat, Wort fuer Wort -- leer nach 30 Tagen."""
    if not kennung or not re.fullmatch(r"[\w-]+", kennung):
        return []
    d = WORTLAUT / f"{kennung}.json"
    try:
        return json.loads(d.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def wortlaut_aufraeumen() -> int:
    if not WORTLAUT.is_dir():
        return 0
    grenze = time.time() - WORTLAUT_TAGE * 86400
    weg = 0
    for d in WORTLAUT.glob("*.json"):
        if d.stat().st_mtime < grenze:
            d.unlink(missing_ok=True)
            weg += 1
    return weg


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
    wortlaut_aufraeumen()
    return alle[-anzahl:][::-1]


def zeit_text(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%d.%m. %H:%M")


def anmelden(app: web.Application) -> None:
    app.router.add_post("/intern/telefon/hoeren", hoeren)
    app.router.add_post("/intern/telefon/sprechen", sprechen)
    app.router.add_post("/intern/telefon/kontakt", kontakt)
    app.router.add_post("/intern/telefon/anruf", anruf)
    app.router.add_post("/intern/telefon/termin", termin)
    app.router.add_post("/intern/telefon/kopf/start", kopf_start)
    app.router.add_post("/intern/telefon/kopf/frage", kopf_frage)
    app.router.add_post("/intern/telefon/kopf/ende", kopf_ende)

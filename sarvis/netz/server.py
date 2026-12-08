"""Der Endpunkt: eine Adresse, beliebig viele Oberflaechen.

    sarvis.tech-artist.de  ->  Caddy  ->  127.0.0.1:8900

Zwei Wege fuehren hier hinein:

    GET  /            die Oberflaeche selbst (HTML, JS, das Symbol)
    GET  /blatt/<k>   ein Bericht, ein PDF, eine Word-Datei
    WS   /draht       der Ereignisstrom in beide Richtungen

WAS UEBER DEN DRAHT GEHT

    Server -> Oberflaeche   die zwoelf Anzeige-Arten aus anzeige.py,
                            dazu "ton" mit gesprochenem Audio und
                            "schirm" mit dem Bildstrom des Browsers
    Oberflaeche -> Server   "zuruf" (getippter Text), "sprache"
                            (aufgenommenes Audio), "antwort" (auf eine
                            gestellte Frage), "hier" (Lebenszeichen)
                            sowie "schirm_an", "klick", "taste",
                            "rollen" -- die Fernsteuerung des Browsers

DIE REIHENFOLGE BEIM ANMELDEN IST NICHT BELIEBIG

Der Schluessel geht als erste Nachricht ueber die schon offene
Verbindung, nicht als Query-Parameter in der Adresse. Der Unterschied
ist nicht kosmetisch: Eine URL steht im Zugriffslog von Caddy, im
Verlauf des Browsers und in jedem Weiterleitungs-Header. Ein
Schluessel, der dort steht, ist kein Geheimnis mehr.

Bis die Anmeldung durch ist, wird nichts gesendet und nichts
entgegengenommen ausser genau dieser einen Nachricht. Wer nach
ANMELDE_FRIST nicht angemeldet ist, fliegt.

WARUM KEIN "WER ZUERST KOMMT"

Mehrere Oberflaechen duerfen gleichzeitig verbunden sein -- das ist der
Sinn der Sache: Handy und Dev-PC zeigen dasselbe. Sprechen darf
trotzdem nur eine zur Zeit, denn es gibt nur ein Gespraech und einen
Gespraechsfaden. Ein Zuruf vom Handy, waehrend der Dev-PC gerade
aufnimmt, ist deshalb kein Fehler, sondern dasselbe wie Reinreden: Er
unterbricht. Das entscheidet aber die Schleife in main.py, nicht dieser
Server -- er reicht nur weiter.
"""
import asyncio
import re
import base64
import json
import logging
import time
from pathlib import Path

from aiohttp import WSMsgType, web

from .. import ablage, config, gespraeche
from ..werkzeuge import eingang
from . import blaetter, geraete
from .fernsicht import Fernsicht
from .traeger import NetzTraeger, Oberflaeche, als_text

log = logging.getLogger("sarvis.netz")

# Fehlversuche mit IP ins Laufprotokoll (Hausstandard: "Fehlversuche mit IP
# loggen"). Am WebSocket sieht Caddy nur 101 -- ein falscher Schluessel
# taucht sonst nirgends auf. Gedrosselt: hoechstens eine Zeile je IP und
# Minute, damit ein Schwall das Protokoll nicht flutet.
_FEHL_ZULETZT: dict[str, float] = {}


def _fehlversuch(ip: str, wo: str) -> None:
    import time as _t
    jetzt = _t.monotonic()
    if jetzt - _FEHL_ZULETZT.get(ip, -999.0) < 60:
        return
    if len(_FEHL_ZULETZT) > 1000:
        _FEHL_ZULETZT.clear()
    _FEHL_ZULETZT[ip] = jetzt
    print(f"  ! Zugang abgelehnt: falscher Geräteschlüssel von {ip} ({wo})",
          flush=True)

# Wo die Oberflaeche liegt. Neben dem Quelltext, nicht unter DATEN:
# Sie ist Programm und gehoert ins Git.
WEB = config.WURZEL / "web"

# Wie lange eine Verbindung Zeit hat, sich anzumelden.
ANMELDE_FRIST = 10.0

# Groesste Nachricht, die eine Oberflaeche schicken darf. Sprache ist
# das Groesste, was vorkommt: eine Minute bei 16 kHz als int16 sind
# 1,9 MB, als base64 rund 2,6 MB.
#
# Stand bis 08.12.2026 auf 4 MB -- das sind nur rund 95 Sekunden am
# Stueck, und eine laengere Sprachnachricht haette die ganze Verbindung
# gekappt. 16 MB tragen gut sechs Minuten als EINE Nachricht. Wer
# laenger spricht, schickt in Stuecken (sprache_teil, siehe unten);
# dafuer gilt diese Grenze nur je Stueck.
NACHRICHT_MAX = 16 * 1024 * 1024

# Sprachnachricht in Stuecken: "sprache_teil" haengt an, "sprache_ende"
# gibt die ganze Aufnahme an Whisper. Damit gibt es praktisch keine
# Laengengrenze mehr -- nur diese Notbremse, damit ein haengengebliebener
# Client nicht endlos RAM fuellt. 30 Minuten int16 sind 57,6 MB.
SPRACHE_MAX_SEK = 30 * 60

# Zuletzt verarbeitete Aufnahme je Geraet: (sha1, Zeit). Gegen doppelte
# Antworten, wenn die App nach verlorenem ok neu schickt.
_LETZTE_AUFNAHME: dict[str, tuple[str, float]] = {}


# Wie oft hoechstens ueber DIESELBE unbekannte Art gemeckert wird.
UNBEKANNT_PAUSE = 60.0


class Endpunkt:
    """Haelt die Verbindungen und reicht zwischen Netz und Sarvis durch.

    Kennt Sarvis selbst NICHT. Was ein Zuruf bedeutet, entscheidet die
    Schleife; hier wird er nur entgegengenommen und weitergegeben. Das
    ist Absicht: Ein Endpunkt, der Gespraechslogik enthaelt, ist die
    zweite Stelle, an der man sie spaeter aendern muss.
    """

    def __init__(self, zuruf_an=None, sprache_an=None, strom_an=None,
                 auto_an=None, datei_an=None, weg_an=None,
                 faden_an=None, da_an=None):
        """zuruf_an(text, geraet)        -- eine getippte Zeile kam an
        sprache_an(proben, geraet)    -- eine fertige Aufnahme kam an
        strom_an(daten, rate, geraet) -- ein Stueck Dauerstrom kam an
        auto_an(an, geraet)             -- die Oberflaeche sitzt im Auto
        datei_an(pfad, geraet)          -- eine Datei kam herein
        weg_an(geraet)                -- eine Oberflaeche ist gegangen
        faden_an(art, m, geraet)      -- ein Fadenbefehl (faden_neu, ...)
        da_an(geraet)                 -- eine Oberflaeche ist angemeldet
        Alle werden in der Ereignisschleife von Sarvis gerufen.
        """
        self.faden_an = faden_an
        # Seit 13.11.2026, von main.py gesetzt: der Wecker (GET /geplant)
        # und wer erfahren muss, dass Sascha etwas vergessen liess.
        self.wecker = None
        self.vergessen_an = None
        self.da_an = da_an
        self.zuruf_an = zuruf_an
        self.sprache_an = sprache_an
        self.strom_an = strom_an
        self.auto_an = auto_an
        self.datei_an = datei_an
        # Wann zuletzt ueber welche unbekannte Art gemeckert wurde.
        self._gemeckert: dict[str, float] = {}
        self.weg_an = weg_an
        self.traeger: NetzTraeger | None = None
        # Wer Sarvis' Browser gerade zusieht und darin klickt. Der
        # Endpunkt haelt das Buch nicht selbst -- siehe fernsicht.py.
        self.fernsicht = Fernsicht()

    # --- HTTP ------------------------------------------------------------

    async def _seite(self, anfrage: web.Request) -> web.StreamResponse:
        datei = WEB / "index.html"
        if not datei.is_file():
            return web.Response(
                status=503,
                text="Die Oberfläche ist noch nicht gebaut.",
            )
        return web.FileResponse(datei)

    async def _leben(self, anfrage: web.Request) -> web.Response:
        """Fuer Caddy und fuers Nachsehen -- verraet nichts Vertrauliches."""
        return web.json_response({
            "wach": True,
            "oberflaechen": self.traeger.wie_viele() if self.traeger else 0,
        })

    async def _datei(self, anfrage: web.Request) -> web.Response:
        """Eine Datei, die jemand aus der App herueberschickt.

        WARUM HTTP UND NICHT DER DRAHT: Der traegt 4 MB je Nachricht, und
        base64 blaeht um ein Drittel auf -- eine 5-MB-Datei passt nicht
        mehr. In Stuecke zerlegen hiesse, im Protokoll eine
        Zusammensetz-Logik zu fuehren samt der Frage, was bei einem
        abgebrochenen Stueck geschieht. Das kann HTTP schon.

        ANMELDUNG: Derselbe Geraeteschluessel wie am Draht, hier im
        Kopf "X-Sarvis-Schluessel". Nicht als Abfrage in der Adresse:
        Adressen landen in Protokollen und im Verlauf des Browsers,
        Koepfe nicht.

        Bewusst KEINE Ausnahme fuer "ist ja nur eine Datei": Wer
        hochladen darf, fuellt Sarvis' Eingang und damit seinen Kontext.
        """
        name = await self._wer(anfrage)
        if name is None:
            # Dieselbe Antwort wie am Draht und ebenso ohne Hinweis,
            # WAS falsch war.
            return web.json_response({"fehler": "kein Zugang"}, status=401)

        if anfrage.content_length and \
                anfrage.content_length > config.DATEI_MAX:
            return web.json_response(
                {"fehler": "zu gross",
                 "hoechstens": config.DATEI_MAX}, status=413)

        try:
            teile = await anfrage.multipart()
            feld = await teile.next()
        except Exception:
            feld = None
        if feld is None or feld.name != "datei":
            return web.json_response(
                {"fehler": "kein Feld 'datei'"}, status=400)

        dateiname = feld.filename or "datei"
        if not eingang.endung_erlaubt(dateiname):
            # Die Endungsliste ist eine Positivliste. Was hier auflaeuft,
            # ist entweder wirklich unerwuenscht oder eine Endung, an die
            # niemand gedacht hat -- deshalb wird sie mitgeteilt, statt
            # nur "nein" zu sagen.
            return web.json_response(
                {"fehler": "diese Art Datei nehme ich nicht",
                 "endung": Path(dateiname.lower()).suffix},
                status=415)

        # Stueckweise lesen und dabei mitzaehlen: Ohne das koennte ein
        # Client ohne content_length beliebig viel schicken.
        roh = bytearray()
        while True:
            brocken = await feld.read_chunk(64 * 1024)
            if not brocken:
                break
            roh += brocken
            if len(roh) > config.DATEI_MAX:
                return web.json_response({"fehler": "zu gross"}, status=413)
        if not roh:
            return web.json_response({"fehler": "leer"}, status=400)

        pfad = await asyncio.to_thread(
            eingang.ablegen, dateiname, bytes(roh), name)
        if self.datei_an is not None:
            await self.datei_an(pfad, name)
        return web.json_response({"gut": True, "name": pfad.name,
                                  "bytes": len(roh)})

    async def _raumscan(self, anfrage: web.Request) -> web.Response:
        """Raumaufnahme aus der App -> Dienst "objekte" (seit 30.11.2026 eigenstaendig).

        Hier nur die Tuer: Geraeteschluessel pruefen und durchreichen.
        """
        name = await self._wer(anfrage)
        if name is None:
            return web.json_response({"fehler": "kein Zugang"}, status=401)
        from . import objekte
        return await objekte.durchreichen(anfrage, name)

    async def _raumplan(self, anfrage: web.Request) -> web.Response:
        """Einzeichnen-Seite: eigener Link-Schluessel, den prueft der Dienst."""
        from . import objekte
        return await objekte.durchreichen(anfrage)

    async def _dateien(self, anfrage: web.Request) -> web.Response:
        """Was es fuer die App zum Herunterladen gibt -- und was sie schickte.

        Ein Blatt geht nur an Oberflaechen, die gerade verbunden sind. Was
        Sarvis verschickt, waehrend die App zu ist, waere sonst nur noch in
        seinem Satz "liegt bereit" vorhanden. Diese Liste holt die App beim
        Verbinden und nach jedem Datei-Blatt.

        Mit Geraeteschluessel im Kopf wie /datei: Die Liste selbst ist die
        Sammlung der geheimen Adressen.
        """
        if await self._wer(anfrage) is None:
            return web.json_response({"fehler": "kein Zugang"}, status=401)

        def von_dir():
            try:
                alle = sorted((d for d in config.EINGANG.glob("*")
                               if d.is_file()),
                              key=lambda d: d.stat().st_mtime, reverse=True)
            except OSError:
                return []
            return [{"datei": d.name, "bytes": d.stat().st_size,
                     "seit": d.stat().st_mtime} for d in alle[:60]]

        von_sarvis = await asyncio.to_thread(blaetter.dateien)
        geschickt = await asyncio.to_thread(von_dir)
        return web.json_response({"von_sarvis": von_sarvis,
                                  "von_dir": geschickt},
                                 headers={"Cache-Control": "no-store"})

    async def _waechter(self, anfrage: web.Request) -> web.StreamResponse:
        """Der Service Worker an der WURZEL -- sonst reicht er nur bis /dabei/.

        Unter /dabei/waechter.js registriert, galt er nur fuer /dabei/ und
        sah weder die Seite noch das Teilen (POST /teilen). Fuers Teilen
        aus dem Android-Menue muss er genau diesen Aufruf abfangen.
        """
        return web.FileResponse(WEB / "waechter.js", headers={
            "Content-Type": "text/javascript; charset=utf-8",
            "Cache-Control": "no-cache"})

    async def _teilen(self, anfrage: web.Request) -> web.Response:
        """Rueckfall, wenn das Teilen am Service Worker vorbeiging.

        Normal faengt waechter.js diesen POST ab und reicht die Datei an
        die Seite, die sie MIT Schluessel hochlaedt. Kommt er hier an,
        war der Worker noch nicht aktiv -- dann nichts annehmen (es fehlt
        der Schluessel) und zur Seite zurueck.
        """
        raise web.HTTPSeeOther("/?geteilt=verpasst")

    # --- Verlauf, Faeden, Ablage, Push (seit 11.11.2026) -----------------
    #
    # Alles hier traegt den Geraeteschluessel im Kopf, wie /datei und
    # /dateien. Es sind Gespraechsinhalte und die Liste der geheimen
    # Blatt-Adressen. Vertrag: einsatz/DRAHT.md, "Gespraechsverlauf und
    # Faeden", "Ablage", "Benachrichtigungen".

    async def _wer(self, anfrage: web.Request) -> str | None:
        schluessel = anfrage.headers.get("X-Sarvis-Schluessel", "")
        name = await asyncio.to_thread(geraete.pruefen, schluessel)
        if name is None and schluessel:
            _fehlversuch(anfrage.headers.get("X-Real-IP", "?"), anfrage.path)
        return name

    @staticmethod
    def _kein_zugang() -> web.Response:
        return web.json_response({"fehler": "kein Zugang"}, status=401)

    @staticmethod
    def _json(daten, status: int = 200) -> web.Response:
        return web.json_response(daten, status=status,
                                 headers={"Cache-Control": "no-store"})

    async def _faeden(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        aktiv = await asyncio.to_thread(gespraeche.aktiv)
        liste = await asyncio.to_thread(gespraeche.faeden)
        korb = await asyncio.to_thread(gespraeche.papierkorb)
        return self._json({"aktiv": aktiv, "liste": liste,
                           "papierkorb": korb})

    async def _verlauf(self, anfrage: web.Request) -> web.Response:
        """Die Eintraege eines Fadens, juengste zuletzt, aeltere seitenweise."""
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        q = anfrage.query
        kennung = q.get("faden") or await asyncio.to_thread(gespraeche.aktiv)
        try:
            vor = int(q.get("vor") or 0)
            anzahl = int(q.get("anzahl") or 60)
        except ValueError:
            return self._json({"fehler": "vor/anzahl muessen Zahlen sein"}, 400)
        faden = await asyncio.to_thread(gespraeche.faden, kennung)
        if faden is None:
            return self._json({"fehler": "diesen Faden gibt es nicht"}, 404)
        faden.pop("sitzung", None)
        seite = await asyncio.to_thread(gespraeche.verlauf, kennung, vor, anzahl)
        return self._json({"faden": faden, **seite})

    async def _suche(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        wort = anfrage.query.get("q", "")
        return self._json({"treffer": await asyncio.to_thread(
            gespraeche.suchen, wort)})

    # --- Geplant und Gedaechtnis (seit 13.11.2026) -----------------------
    #
    # Loeschen und Pausieren sind Handlungen des Menschen in seiner
    # eigenen App -- ohne Rueckfrage. Vertrag: einsatz/DRAHT.md.

    @staticmethod
    async def _json_koerper(anfrage: web.Request) -> dict:
        try:
            k = await anfrage.json()
        except Exception:
            return {}
        return k if isinstance(k, dict) else {}

    async def _geplant(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        if self.wecker is None:
            return self._json({"eintraege": []})
        return self._json({"eintraege": self.wecker.liste()})

    async def _geplant_nummer(self, anfrage):
        k = await self._json_koerper(anfrage)
        try:
            return k, int(k.get("nummer"))
        except (TypeError, ValueError):
            return k, None

    async def _geplant_loeschen(self, anfrage: web.Request) -> web.Response:
        wer = await self._wer(anfrage)
        if wer is None:
            return self._kein_zugang()
        _, nummer = await self._geplant_nummer(anfrage)
        if nummer is None:
            return self._json({"fehler": "nummer fehlt"}, 400)
        if self.wecker is None or not self.wecker.abbrechen(nummer):
            return self._json({"fehler": "diesen Eintrag gibt es nicht"}, 404)
        log.info("geplant %s geloescht von %s", nummer, wer)
        return self._json({"gut": True})

    async def _geplant_pausieren(self, anfrage: web.Request) -> web.Response:
        wer = await self._wer(anfrage)
        if wer is None:
            return self._kein_zugang()
        k, nummer = await self._geplant_nummer(anfrage)
        if nummer is None or "an" not in k:
            return self._json({"fehler": "nummer und an noetig"}, 400)
        if self.wecker is None or not self.wecker.pausieren(nummer, bool(k["an"])):
            return self._json({"fehler": "diesen Eintrag gibt es nicht"}, 404)
        log.info("geplant %s pausiert=%s von %s", nummer, bool(k["an"]), wer)
        return self._json({"gut": True})

    async def _gedaechtnis(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        from ..werkzeuge import erinnern
        return self._json(await asyncio.to_thread(erinnern.fuer_app))

    async def _gedaechtnis_vergessen(self, anfrage: web.Request) -> web.Response:
        wer = await self._wer(anfrage)
        if wer is None:
            return self._kein_zugang()
        k = await self._json_koerper(anfrage)
        kennung = str(k.get("id") or "")
        if not kennung:
            return self._json({"fehler": "id fehlt"}, 400)
        from ..werkzeuge import erinnern
        weg = await asyncio.to_thread(erinnern.per_kennung_vergessen, kennung)
        if weg is None:
            return self._json({"fehler": "diesen Eintrag gibt es nicht"}, 404)
        log.info("gedaechtnis %s vergessen von %s", kennung, wer)
        if self.vergessen_an is not None:
            self.vergessen_an(weg)
        return self._json({"gut": True})

    async def _ablage(self, anfrage: web.Request) -> web.Response:
        """Was Sarvis erzeugt hat -- und was du ihm geschickt hast."""
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        q = anfrage.query
        sorte = q.get("sorte", "")
        if sorte and sorte not in ablage.SORTEN:
            return self._json({"fehler": "sorte: markdown, html, datei, "
                                         "formular, notiz oder werkstueck"}, 400)
        # Ordner, Suche, Papierkorb (07.12.2026). Ohne diese Angaben kommt
        # dasselbe wie vorher -- plus ordner/von/geloescht, ohne Papierkorb.
        ja = lambda k: q.get(k, "") in ("1", "true", "ja")  # noqa: E731
        suche = q.get("suche", "").strip()
        try:
            liste = await asyncio.to_thread(
                ablage.liste, q.get("ordner") if "ordner" in q else None,
                ja("tief"), ja("unsortiert"), suche, ja("papierkorb"), sorte,
                300 if not (suche or "ordner" in q or ja("unsortiert")
                             or ja("papierkorb")) else 500)
        except ablage.AblageFehler as f:
            return self._json({"fehler": f.text}, f.status)

        def formulare_ergaenzen():
            # Formulare: ob noch offen und wie viele Fragen -- aus dem
            # Eintrag, der ist die Wahrheit. Offene zuerst (13.11.2026).
            for d in liste:
                if d["sorte"] != "formular":
                    continue
                e = gespraeche.eintrag(d["eintrag"]) or {}
                daten = e.get("daten") or {}
                d["offen"] = bool(daten.get("offen"))
                d["fragen"] = len(daten.get("fragen") or [])
            if not suche:
                liste.sort(key=lambda d: not d.get("offen", False))

        await asyncio.to_thread(formulare_ergaenzen)

        def begleit_ergaenzen():
            # mime/seiten/pdf/vorschau aus netz/begleiter.py (13.11.2026).
            from . import begleiter
            for d in liste:
                if d["sorte"] in ("html", "datei"):
                    for k, v in begleiter.felder(d["schluessel"]).items():
                        if k != "bytes" or not d.get("bytes"):
                            d[k] = v

        await asyncio.to_thread(begleit_ergaenzen)

        def handschrift_ergaenzen():
            # Notizen aus Handschrift: Zahl der Originalseiten (07.12.2026).
            # Fehlt bei allen anderen -- so steht es im Vertrag.
            from .. import handschrift
            n = handschrift.seitenzahlen([d["schluessel"] for d in liste
                                          if d["sorte"] == "notiz"])
            for d in liste:
                if d["schluessel"] in n:
                    d["handschrift"] = n[d["schluessel"]]

        await asyncio.to_thread(handschrift_ergaenzen)

        def von_dir():
            try:
                alle = sorted((d for d in config.EINGANG.glob("*")
                               if d.is_file()),
                              key=lambda d: d.stat().st_mtime, reverse=True)
            except OSError:
                return []
            return [{"datei": d.name, "bytes": d.stat().st_size,
                     "seit": d.stat().st_mtime} for d in alle[:60]]

        return self._json({"eintraege": liste,
                           "von_dir": await asyncio.to_thread(von_dir)})

    async def _werkraum_eintritt(self, anfrage: web.Request) -> web.Response:
        """Ein signierter Eintritt in den Werkraum (seit 25.11.2026).

        Fuer den Knopf "Werkraum" in der Oberflaeche: Wer hier mit
        Geraeteschluessel fragt, bekommt einen 10-Minuten-Link, optional
        gleich zu einem Werkstueck ({"id": ...}). Ausgestellt wird er vom
        Werkraum selbst (werkzeuge/werkraum.py), Sarvis reicht nur durch.
        """
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        try:
            m = await anfrage.json()
        except Exception:
            m = {}
        from ..werkzeuge import werkraum
        try:
            d = await werkraum.rufen("POST", "/api/eintritt",
                                     {"id": str((m or {}).get("id") or "")[:40]}, zeit=15)
        except Exception as e:
            return self._json({"fehler": f"Werkraum nicht erreichbar ({type(e).__name__})"}, 503)
        return self._json({"adresse": d.get("adresse", ""), "sorte": "werkraum"})

    # --- Werkraum fuer die native App (seit 06.12.2026) -------------------
    # Die App baut ihre Werkraum-Ansicht selbst (Sascha: "Android App bleibt
    # Android App"). Hier nur Daten; nur der Inhalt eines Werkstuecks ist
    # HTML und kommt weiter ueber /werkraum/eintritt. Vertrag:
    # einsatz/AENDERUNG-WERKRAUM-STOERUNG-2026-12-06.md

    _WR_FELDER = ("id", "titel", "zustand", "grund", "seit", "geaendert",
                  "laeuft", "hat_seite", "werk_adresse", "vorlage", "abgelegt")

    @staticmethod
    def _wr_sid(anfrage: web.Request) -> str:
        sid = anfrage.match_info.get("sid", "")
        return sid if sid.isalnum() and len(sid) <= 40 else ""

    def _wr_fehler(self, e: Exception) -> web.Response:
        import urllib.error
        if isinstance(e, urllib.error.HTTPError) and e.code == 404:
            return self._json({"fehler": "dieses Werkstueck gibt es nicht"}, 404)
        return self._json({"fehler": f"Werkraum nicht erreichbar ({type(e).__name__})"}, 503)

    async def _werkraum_stuecke(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        from ..werkzeuge import werkraum
        try:
            pfad = "/api/stuecke?abgelegt=1" if anfrage.query.get("abgelegt") == "1" else "/api/stuecke"
            liste = await werkraum.rufen("GET", pfad, zeit=15) or []
        except Exception as e:
            return self._wr_fehler(e)
        stuecke = [{k: s.get(k) for k in self._WR_FELDER if k in s}
                   for s in liste if isinstance(s, dict) and not s.get("geloescht")
                   # Baustellen fuer Vorlagen gehoeren nicht in Saschas Liste (wie im Web)
                   and not str(s.get("titel") or "").startswith("Vorlage:")]
        stuecke.sort(key=lambda s: -(s.get("geaendert") or 0))
        return self._json({"stuecke": stuecke})

    async def _werkraum_stueck(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        sid = self._wr_sid(anfrage)
        if not sid:
            return self._json({"fehler": "keine gueltige Kennung"}, 400)
        from ..werkzeuge import werkraum
        try:
            d = await werkraum.rufen("GET", f"/api/stueck/{sid}", zeit=15) or {}
        except Exception as e:
            return self._wr_fehler(e)
        if d.get("geloescht"):
            return self._json({"fehler": "dieses Werkstueck gibt es nicht"}, 404)
        stueck = {k: d.get(k) for k in self._WR_FELDER if k in d}
        stueck["verlauf"] = [{"wer": n.get("wer"), "text": n.get("text"), "zeit": n.get("zeit")}
                             for n in (d.get("verlauf") or []) if isinstance(n, dict)]
        stueck["dateien"] = d.get("dateien") or []
        return self._json(stueck)

    async def _werkraum_nachricht(self, anfrage: web.Request) -> web.Response:
        """Saschas Nachricht an den Werkmeister, z. B. "mach weiter"."""
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        sid = self._wr_sid(anfrage)
        text = str((await self._json_koerper(anfrage)).get("text") or "").strip()
        if not sid or not text:
            return self._json({"fehler": "Kennung und text noetig"}, 400)
        from ..werkzeuge import werkraum
        try:
            await werkraum.rufen("POST", f"/api/stueck/{sid}/nachricht",
                                 {"text": text[:8000], "wer": "sascha"}, zeit=15)
        except Exception as e:
            return self._wr_fehler(e)
        return self._json({"gut": True})

    async def _werkraum_vorlagen(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        from ..werkzeuge import werkraum
        try:
            return self._json({"vorlagen": await werkraum.rufen("GET", "/api/vorlagen", zeit=15)})
        except Exception as e:
            return self._wr_fehler(e)

    async def _werkraum_papierkorb(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        from ..werkzeuge import werkraum
        try:
            liste = await werkraum.rufen("GET", "/api/papierkorb", zeit=15) or []
        except Exception as e:
            return self._wr_fehler(e)
        stuecke = [{k: s.get(k) for k in (*self._WR_FELDER, "geloescht") if k in s}
                   for s in liste if isinstance(s, dict)
                   and not str(s.get("titel") or "").startswith("Vorlage:")]
        return self._json({"stuecke": stuecke})

    async def _werkraum_neu(self, anfrage: web.Request) -> web.Response:
        """Neues Werkstueck wie auf der Werkraum-Startseite: auftrag und/oder vorlage."""
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        m = await self._json_koerper(anfrage)
        was = str(m.get("auftrag") or "").strip()[:8000]
        vorlage = str(m.get("vorlage") or "").strip()[:40]
        if not was and not vorlage:
            return self._json({"fehler": "Was soll der Werkmeister bauen? (auftrag oder vorlage)"}, 400)
        titel = str(m.get("titel") or "").strip()[:120]
        if not titel:
            titel = ({"whiteboard": "Whiteboard", "praesentation": "Präsentation",
                      "tabelle": "Tabelle", "diagramm": "Diagramm", "design": "Entwurf",
                      "werkzeug": "Werkzeug"}.get(vorlage, "") if vorlage and not was
                     else " ".join(was.split()[:6])[:60]) or "Werkstück"
        from ..werkzeuge import werkraum
        try:
            d = await werkraum.rufen("POST", "/api/auftrag",
                                     {"titel": titel, "auftrag": was, "vorlage": vorlage,
                                      "von": "sascha"}, zeit=30)
        except Exception as e:
            return self._wr_fehler(e)
        return self._json({"id": d.get("id"), "titel": titel})

    async def _werkraum_aktion(self, anfrage: web.Request) -> web.Response:
        """anhalten, loeschen (in den Papierkorb), wiederherstellen."""
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        sid = self._wr_sid(anfrage)
        aktion = anfrage.match_info.get("aktion", "")
        if not sid or aktion not in ("anhalten", "loeschen", "wiederherstellen"):
            return self._json({"fehler": "unbekannte Aktion"}, 400)
        from ..werkzeuge import werkraum
        try:
            await werkraum.rufen("POST", f"/api/stueck/{sid}/{aktion}", {}, zeit=30)
        except Exception as e:
            return self._wr_fehler(e)
        return self._json({"gut": True})

    async def _werkraum_stand(self, anfrage: web.Request) -> web.Response:
        """Saschas Stand im Werkstueck: GET lesen, POST schreiben (Werkraum.speichern)."""
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        sid = self._wr_sid(anfrage)
        if not sid:
            return self._json({"fehler": "keine gueltige Kennung"}, 400)
        from ..werkzeuge import werkraum
        try:
            if anfrage.method == "GET":
                return self._json(await werkraum.rufen("GET", f"/api/stueck/{sid}/stand", zeit=15))
            roh = await anfrage.read()
            if len(roh) > 2 * 1024 * 1024:
                return self._json({"fehler": "Stand zu gross (2 MB)"}, 413)
            try:
                daten = json.loads(roh or b"null")
            except ValueError:
                return self._json({"fehler": "kein JSON"}, 400)
            await werkraum.rufen("POST", f"/api/stueck/{sid}/stand", daten, zeit=15)
        except Exception as e:
            return self._wr_fehler(e)
        return self._json({"gut": True})

    async def _werkraum_bild(self, anfrage: web.Request) -> web.Response:
        """Vorschaubild (PNG) -- so sieht das Werkstueck mit Saschas Inhalt aus."""
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        sid = self._wr_sid(anfrage)
        if not sid:
            return self._json({"fehler": "keine gueltige Kennung"}, 400)
        from ..werkzeuge import werkraum
        try:
            png = await werkraum.rufen("GET", f"/api/stueck/{sid}/bild", roh=True, zeit=90)
        except Exception as e:
            return self._wr_fehler(e)
        return web.Response(body=png, content_type="image/png",
                            headers={"Cache-Control": "no-store"})

    async def _werkraum_datei(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        sid = self._wr_sid(anfrage)
        name = Path(anfrage.match_info.get("name", "")).name
        if not sid or not name:
            return self._json({"fehler": "Kennung und Name noetig"}, 400)
        from urllib.parse import quote
        from ..werkzeuge import werkraum
        try:
            inhalt = await werkraum.rufen("GET", f"/api/stueck/{sid}/datei/{quote(name)}",
                                          roh=True, zeit=120)
        except Exception as e:
            return self._wr_fehler(e)
        schlicht = name.encode("ascii", "replace").decode().replace('"', "_")
        return web.Response(body=inhalt, headers={
            "Content-Type": "application/octet-stream", "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="{schlicht}"; '
                                   f"filename*=UTF-8''{quote(name)}"})

    # --- Ablage mit Ordnern (07.12.2026) ----------------------------------
    #
    # Vertrag: einsatz/AENDERUNG-APP-ABLAGE-ORDNER-2026-12-07.md. Die Logik
    # steht in sarvis/ablage.py; hier nur Zugang, JSON und Fehlerform.
    # Jede Aenderung schickt ablage.py selbst als "ablage_geaendert" an
    # alle Oberflaechen. Handlungen des Menschen in seiner App -- ohne
    # Rueckfrage, wie /geplant/loeschen.

    async def _ablage_tun(self, anfrage, arbeit) -> web.Response:
        wer = await self._wer(anfrage)
        if wer is None:
            return self._kein_zugang()
        k = await self._json_koerper(anfrage)
        try:
            antwort = await asyncio.to_thread(arbeit, k)
        except ablage.Veraltet as f:
            z = f.zeile
            return self._json({"fehler": f.text, "titel": z["titel"],
                               "inhalt": z["inhalt"], "geaendert": z["geaendert"]}, 409)
        except ablage.AblageFehler as f:
            return self._json({"fehler": f.text}, f.status)
        log.info("ablage %s von %s", anfrage.path, wer)
        return self._json({"gut": True, **(antwort or {})})

    @staticmethod
    def _schl(k: dict) -> str:
        s = str(k.get("schluessel") or "")
        if not s:
            raise ablage.AblageFehler("schluessel fehlt")
        return s

    async def _ablage_ordner_liste(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        return self._json(await asyncio.to_thread(ablage.baum))

    async def _ablage_ordner(self, anfrage: web.Request) -> web.Response:
        def arbeit(k):
            tun = str(k.get("tun") or "")
            pfad = k.get("pfad")
            haupt = bool(k.get("haupt"))
            if tun == "anlegen":
                return {"pfad": ablage.ordner_anlegen(pfad, haupt)}
            if tun == "umbenennen":
                return {"pfad": ablage.ordner_umbenennen(pfad, k.get("neu"), haupt)}
            if tun == "loeschen":
                return {"inhalt_nach": ablage.ordner_loeschen(pfad)}
            raise ablage.AblageFehler("tun: anlegen, umbenennen oder loeschen")
        return await self._ablage_tun(anfrage, arbeit)

    async def _ablage_verschieben(self, anfrage: web.Request) -> web.Response:
        def arbeit(k):
            if "ordner" not in k:
                raise ablage.AblageFehler("ordner fehlt ('' = Unsortiert)")
            return {"ordner": ablage.verschieben(self._schl(k), k.get("ordner") or "",
                                                 von="sascha")}
        return await self._ablage_tun(anfrage, arbeit)

    async def _ablage_umbenennen(self, anfrage: web.Request) -> web.Response:
        return await self._ablage_tun(anfrage, lambda k: {
            "titel": ablage.umbenennen(self._schl(k), k.get("titel"))})

    async def _ablage_loeschen(self, anfrage: web.Request) -> web.Response:
        return await self._ablage_ws_mit(anfrage, "loeschen", ablage.loeschen)

    async def _ablage_wiederherstellen(self, anfrage: web.Request) -> web.Response:
        return await self._ablage_ws_mit(anfrage, "wiederherstellen", ablage.wiederherstellen)

    async def _ablage_ws_mit(self, anfrage, tun: str, arbeit) -> web.Response:
        """Loeschen/Wiederherstellen; ein Werkstueck (ws-) geht dabei auch in
        den Papierkorb des Werkraums bzw. kommt von dort zurueck (07.12.2026)."""
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        k = await self._json_koerper(anfrage)
        schl = str(k.get("schluessel") or "")
        if schl.startswith("ws-"):
            from ..werkzeuge import werkraum
            try:
                await werkraum.rufen("POST", f"/api/stueck/{schl[3:]}/{tun}", {}, zeit=15)
            except Exception as e:
                return self._wr_fehler(e)
        # aiohttp haelt den gelesenen Koerper vor -- _ablage_tun liest ihn erneut.
        return await self._ablage_tun(anfrage, lambda k: arbeit(self._schl(k)))

    async def _ablage_mehrere(self, anfrage: web.Request) -> web.Response:
        """Mehrfachauswahl (07.12.2026): {tun: loeschen|wiederherstellen|
        verschieben, schluessel: [...], ordner}. Einzelne Fehler brechen nicht
        ab; Antwort {gut, erledigt, fehler: [{schluessel, fehler}], ordner}."""
        wer = await self._wer(anfrage)
        if wer is None:
            return self._kein_zugang()
        k = await self._json_koerper(anfrage)
        tun = str(k.get("tun") or "")
        liste = k.get("schluessel")
        if tun not in ("loeschen", "wiederherstellen", "verschieben"):
            return self._json({"fehler": "tun: loeschen, wiederherstellen oder verschieben"}, 400)
        if not isinstance(liste, list) or not liste or len(liste) > 500:
            return self._json({"fehler": "schluessel: Liste mit 1 bis 500 Einträgen"}, 400)
        if tun == "verschieben" and "ordner" not in k:
            return self._json({"fehler": "ordner fehlt ('' = Unsortiert)"}, 400)
        ziel = k.get("ordner") or ""
        fehler = []
        from ..werkzeuge import werkraum
        ablage.stumm(True)
        try:
            await self._mehrere_tun(tun, liste, ziel, fehler, werkraum, zaehler := [0, None])
        finally:
            ablage.stumm(False)
        erledigt, ordner = zaehler
        log.info("ablage/mehrere %s: %d erledigt, %d Fehler, von %s", tun, erledigt, len(fehler), wer)
        raus = {"gut": not fehler, "erledigt": erledigt, "fehler": fehler}
        if tun == "verschieben":
            raus["ordner"] = ordner if ordner is not None else ziel
        return self._json(raus)

    async def _mehrere_tun(self, tun, liste, ziel, fehler, werkraum, zaehler) -> None:
        for schl in dict.fromkeys(str(x or "") for x in liste):
            try:
                if not schl:
                    raise ablage.AblageFehler("leerer Schlüssel")
                if tun == "verschieben":
                    zaehler[1] = await asyncio.to_thread(ablage.verschieben, schl, ziel, von="sascha")
                else:
                    if schl.startswith("ws-"):
                        await werkraum.rufen("POST", f"/api/stueck/{schl[3:]}/{tun}", {}, zeit=15)
                    await asyncio.to_thread(getattr(ablage, tun), schl)
                zaehler[0] += 1
            except ablage.AblageFehler as f:
                fehler.append({"schluessel": schl, "fehler": f.text})
            except Exception as e:
                fehler.append({"schluessel": schl, "fehler": f"Werkraum: {e}"[:200]})

    async def _ablage_werkstueck(self, anfrage: web.Request) -> web.Response:
        """Ein Werkstueck in einen Ablage-Ordner legen (07.12.2026)."""
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        k = await self._json_koerper(anfrage)
        sid = str(k.get("id") or "")
        from ..werkzeuge import werkraum
        try:
            ergebnis = await werkraum.ablegen(sid, k.get("ordner") or "")
        except ablage.AblageFehler as f:
            return self._json({"fehler": f.text}, f.status)
        except Exception as e:
            return self._wr_fehler(e)
        return self._json({"gut": True, **ergebnis})

    async def _ablage_werkstueck_zurueck(self, anfrage: web.Request) -> web.Response:
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        k = await self._json_koerper(anfrage)
        from ..werkzeuge import werkraum
        try:
            await werkraum.zurueckholen(str(k.get("id") or ""))
        except ablage.AblageFehler as f:
            return self._json({"fehler": f.text}, f.status)
        except Exception as e:
            return self._wr_fehler(e)
        return self._json({"gut": True})

    async def _ablage_notiz(self, anfrage: web.Request) -> web.Response:
        def arbeit(k):
            n = ablage.notiz_anlegen(k.get("titel"), k.get("inhalt") or "",
                                     k.get("ordner") or "", von="sascha")
            return {"schluessel": n["schluessel"], "ordner": n["ordner"],
                    "geaendert": n["geaendert"]}
        return await self._ablage_tun(anfrage, arbeit)

    async def _ablage_notiz_aendern(self, anfrage: web.Request) -> web.Response:
        def arbeit(k):
            stand = ablage.notiz_aendern(
                self._schl(k), k.get("titel") if "titel" in k else None,
                k.get("inhalt") if "inhalt" in k else None, k.get("stand"))
            return {"geaendert": stand}
        return await self._ablage_tun(anfrage, arbeit)

    async def _ablage_oeffnen(self, anfrage: web.Request) -> web.Response:
        """Ein Stueck aus der Ablage holen -- und seine Adresse erneuern.

        Eine Blatt-Adresse gilt 7 bzw. 30 Tage (blaetter.py). Die Ablage
        haelt laenger. Wer hier mit Schluessel fragt, bekommt dieselbe
        Adresse mit neuer Frist, solange die Datei noch da ist.
        """
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        try:
            m = await anfrage.json()
        except Exception:
            return self._json({"fehler": "JSON erwartet"}, 400)
        schl = str((m or {}).get("schluessel") or "")
        zeile = await asyncio.to_thread(gespraeche.abgelegt, schl)
        if not zeile:
            return self._json({"fehler": "gibt es nicht"}, 404)
        if zeile["sorte"] == "markdown":
            return self._json({"sorte": "markdown", "titel": zeile["titel"],
                               "inhalt": zeile["inhalt"],
                               "ordner": zeile.get("ordner") or "",
                               "geaendert": zeile["geaendert"]})
        if zeile["sorte"] == "notiz":
            from .. import handschrift
            seiten = (await asyncio.to_thread(handschrift.seitenzahlen, [schl])).get(schl)
            return self._json({"sorte": "notiz", "titel": zeile["titel"],
                               "inhalt": zeile["inhalt"],
                               "ordner": zeile.get("ordner") or "",
                               "geaendert": zeile["geaendert"],
                               "geloescht": zeile.get("geloescht"),
                               **({"handschrift": seiten} if seiten else {})})
        if zeile["sorte"] == "werkstueck":
            return self._json({"sorte": "werkstueck", "id": schl[3:],
                               "titel": zeile["titel"], "vorlage": zeile.get("typ") or "",
                               "ordner": zeile.get("ordner") or ""})
        if zeile["sorte"] == "formular":
            e = await asyncio.to_thread(gespraeche.eintrag, zeile["eintrag"])
            if not e:
                return self._json({"fehler": "liegt nicht mehr da"}, 410)
            return self._json({"sorte": "formular", "titel": zeile["titel"],
                               "eintrag": e})
        typ = zeile["typ"] or ("html" if zeile["sorte"] == "html" else "beliebig")
        bis = await asyncio.to_thread(
            blaetter.erneuern, schl, zeile["pfad"], typ, zeile["titel"],
            zeile["datei"],
            blaetter.FRIST_VERSAND_TAGE if zeile["sorte"] == "datei" else 0.0)
        if not bis:
            return self._json({"fehler": "liegt nicht mehr da"}, 410)
        from . import begleiter
        extra = await asyncio.to_thread(begleiter.auffrischen, schl)
        # Kennzeichen des Verlaufseintrags mitgeben (07.12.2026): Ein
        # Ueberblick traegt art/ueberblick/sprechtext, damit die App ihn
        # auch aus der Ablage heraus vorlesen kann.
        if zeile.get("eintrag"):
            e = await asyncio.to_thread(gespraeche.eintrag, zeile["eintrag"])
            d = (e or {}).get("daten") or {}
            if d.get("art") == "ueberblick":
                extra = {**extra, "art": "ueberblick",
                         "ueberblick": d.get("ueberblick") or "",
                         "sprechtext": d.get("sprechtext") or ""}
        return self._json({**{k: v for k, v in extra.items() if k != "bytes"},
                           "sorte": zeile["sorte"], "titel": zeile["titel"],
                           "datei": zeile["datei"],
                           "bytes": zeile["bytes"] or extra.get("bytes", 0),
                           "adresse": blaetter.adresse(schl), "bis": bis})

    _HAKEN = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])")
    _haken_sperre = asyncio.Lock()

    async def _blatt_haken(self, anfrage: web.Request) -> web.Response:
        """Ein Kaestchen in einem Markdown-Blatt an- oder abhaken (13.11.2026).

        Nur [ ] <-> [x] in genau dieser Zeile. Steht dort keine
        Aufgabenzeile mehr, hat sich das Blatt geaendert: 409 mit dem
        aktuellen Inhalt. Danach geht der Eintrag mit derselben id an alle
        Geraete, und die Ablage traegt den neuen Stand -- dort liest
        Sarvis ihn (blatt_lesen).
        """
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        k = await self._json_koerper(anfrage)
        schl = str(k.get("schluessel") or "")
        try:
            nr = int(k.get("zeile"))
        except (TypeError, ValueError):
            return self._json({"fehler": "zeile muss eine Zahl sein"}, 400)
        if "an" not in k or not schl.startswith("md-"):
            return self._json({"fehler": "schluessel (md-…) und an noetig"}, 400)
        an = bool(k["an"])

        def haken():
            zeile = gespraeche.abgelegt(schl)
            if not zeile or zeile["sorte"] != "markdown":
                return 404, {"fehler": "gibt es nicht"}
            zeilen = zeile["inhalt"].split("\n")
            t = self._HAKEN.match(zeilen[nr]) if 0 <= nr < len(zeilen) else None
            if not t:
                return 409, {"fehler": "dort steht keine Aufgabenzeile mehr",
                             "inhalt": zeile["inhalt"]}
            zeilen[nr] = (t.group(1) + ("x" if an else " ") + t.group(3)
                          + zeilen[nr][t.end():])
            inhalt = "\n".join(zeilen)
            gespraeche.ablegen(schl, "markdown", zeile["titel"],
                               bytes_=len(inhalt.encode("utf-8")),
                               inhalt=inhalt)
            e = gespraeche.eintrag(zeile["eintrag"]) if zeile["eintrag"] else None
            neu = None
            if e:
                daten = dict(e.get("daten") or {})
                daten["inhalt"] = inhalt
                neu = gespraeche.aendern(e["id"], None, daten)
            return 200, {"gut": True, "inhalt": inhalt, "_eintrag": neu}

        async with self._haken_sperre:
            status, antwort = await asyncio.to_thread(haken)
        neu = antwort.pop("_eintrag", None)
        if neu:
            try:
                from .. import anzeige as anzeige_modul
                anzeige_modul.aktuelle().eintrag(neu)
            except Exception as fehler:
                log.warning("Haken nicht verteilt: %s", fehler)
        return self._json(antwort, status)

    async def _blatt_weiterbauen(self, anfrage: web.Request) -> web.Response:
        """Knopf "Im Werkraum weiterbauen" unter einem Bericht (06.12.2026).

        Holt die neben dem Bericht gemerkten Zahlen und gibt sie dem
        Werkmeister -- derselbe Weg wie das Werkzeug im_werkraum_weiterbauen.
        Das Werkstueck geht danach von selbst vor Sascha auf.
        """
        if await self._wer(anfrage) is None:
            return self._kein_zugang()
        k = await self._json_koerper(anfrage)
        schl = str(k.get("schluessel") or k.get("kennung") or "").strip()
        if not schl:
            return self._json({"fehler": "schluessel fehlt"}, 400)
        from . import blaetter
        from ..werkzeuge import bericht, werkraum
        e = await asyncio.to_thread(blaetter.nachsehen, schl)
        if not e:
            e = await asyncio.to_thread(gespraeche.abgelegt, schl)
        daten = (await asyncio.to_thread(bericht.weiterbau_daten, e["pfad"])
                 if e and e.get("pfad") else None)
        if not daten:
            return self._json({"fehler": "Zu diesem Bericht habe ich keine Zahlen "
                                         "mehr – frag Sarvis neu danach."}, 404)
        try:
            satz = await werkraum.weiterbauen(daten)
        except Exception as fehler:
            log.warning("Weiterbauen fehlgeschlagen: %s", fehler)
            return self._json({"fehler": "Der Werkraum antwortet gerade nicht."}, 502)
        return self._json({"gut": True, "text": satz})

    async def _push_schluessel(self, anfrage: web.Request) -> web.Response:
        name = await self._wer(anfrage)
        if name is None:
            return self._kein_zugang()
        from . import push
        oeffentlich = await asyncio.to_thread(push.oeffentlich)
        abos = await asyncio.to_thread(push.abos, name)
        return self._json({"schluessel": oeffentlich, "abos": len(abos)})

    async def _push_abo(self, anfrage: web.Request) -> web.Response:
        name = await self._wer(anfrage)
        if name is None:
            return self._kein_zugang()
        from . import push
        try:
            abo = await anfrage.json()
        except Exception:
            return self._json({"fehler": "JSON erwartet"}, 400)
        grund = await asyncio.to_thread(push.abo_speichern, abo, name)
        if grund:
            return self._json({"fehler": grund}, 400)
        return self._json({"gut": True})

    async def _push_abmelden(self, anfrage: web.Request) -> web.Response:
        name = await self._wer(anfrage)
        if name is None:
            return self._kein_zugang()
        from . import push
        try:
            m = await anfrage.json()
        except Exception:
            return self._json({"fehler": "JSON erwartet"}, 400)
        weg = await asyncio.to_thread(push.abo_loeschen,
                                      str((m or {}).get("endpoint") or ""), name)
        return self._json({"gut": True, "entfernt": weg})

    async def _push_probe(self, anfrage: web.Request) -> web.Response:
        """Eine Probe an die Abos DIESES Geraets -- zum Ausprobieren."""
        name = await self._wer(anfrage)
        if name is None:
            return self._kein_zugang()
        from . import push
        ergebnis = await asyncio.to_thread(push.alle_senden, {
            "titel": "Sarvis", "text": "Benachrichtigungen kommen an.",
            "art": "probe", "zeit": time.time()}, name)
        return self._json(ergebnis)

    # --- WebSocket -------------------------------------------------------

    async def _draht(self, anfrage: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=30.0, max_msg_size=NACHRICHT_MAX)
        await ws.prepare(anfrage)
        ws._sarvis_ip = anfrage.headers.get("X-Real-IP", "?")

        oberflaeche = await self._anmelden(ws)
        if oberflaeche is None:
            return ws

        log.info("Oberfläche verbunden: %s", oberflaeche.name)
        self.traeger.dazu(oberflaeche)
        if self.da_an is not None:
            # Gleich nach dem willkommen: welche Faeden es gibt und welcher
            # gilt. Geht an alle -- ein Zustand, den die anderen schon
            # kennen, schadet ihnen nicht.
            try:
                await self.da_an(oberflaeche.name)
            except Exception as e:
                log.warning("Begruessung an %s: %s", oberflaeche.name, e)
        sender = asyncio.create_task(self._senden(ws, oberflaeche))
        try:
            await self._empfangen(ws, oberflaeche)
        finally:
            sender.cancel()
            self.traeger.weg(oberflaeche)
            # Vor allem anderen: Sieht niemand mehr zu, hoert der
            # Bildstrom auf. Eine geschlossene Verbindung ist der
            # haeufigste Weg, wie ein Zuschauer verschwindet -- haeufiger
            # als das Umlegen des Schalters.
            try:
                await self.fernsicht.weg(oberflaeche)
            except Exception:
                pass
            if self.weg_an is not None:
                # Damit der Weckwort-Strom nicht auf eine Quelle wartet,
                # die es nicht mehr gibt.
                try:
                    await self.weg_an(oberflaeche.name)
                except Exception:
                    pass
            log.info("Oberfläche weg: %s", oberflaeche.name)
        return ws

    async def _anmelden(self, ws) -> Oberflaeche | None:
        """Die erste Nachricht muss der Schluessel sein.

        Der Vergleich laeuft in einem Faden: Er liest eine Datei und
        rechnet einen Hash, und beides gehoert nicht in die
        Ereignisschleife, die gleichzeitig ein Gespraech traegt.
        """
        try:
            erste = await asyncio.wait_for(ws.receive(), ANMELDE_FRIST)
        except asyncio.TimeoutError:
            await ws.close(code=4401, message=b"keine Anmeldung")
            return None
        if erste.type is not WSMsgType.TEXT:
            await ws.close(code=4401, message=b"keine Anmeldung")
            return None
        try:
            m = json.loads(erste.data)
        except ValueError:
            await ws.close(code=4400, message=b"unlesbar")
            return None

        name = await asyncio.to_thread(geraete.pruefen, m.get("schluessel", ""))
        if name is None:
            _fehlversuch(getattr(ws, "_sarvis_ip", "?"), "/draht")
            # Bewusst dieselbe Antwort wie bei fehlender Anmeldung und
            # bewusst ohne Hinweis, WAS falsch war.
            await ws.close(code=4401, message=b"kein Zugang")
            return None

        # Was diese Oberflaeche kann, sagt sie selbst. Ein Browser
        # meldet nichts -- er DARF keine Programme starten, und das ist
        # richtig so. Eine native App meldet "kann_rechner".
        koennen = {str(f) for f in (m.get("kann") or []) if str(f)}
        o = Oberflaeche(name, kann_browser=bool(m.get("kann_browser")),
                        faehigkeiten=koennen)
        await ws.send_str(als_text({
            "art": "willkommen",
            "geraet": name,
            "seit": time.time(),
        }))
        return o

    async def _senden(self, ws, o: Oberflaeche) -> None:
        """Was in der Schlange liegt, hinausschicken."""
        try:
            while True:
                felder = await o.schlange.get()
                await ws.send_str(als_text(felder))
        except (asyncio.CancelledError, ConnectionResetError):
            raise
        except Exception as e:
            log.warning("Senden an %s ging nicht: %s", o.name, e)

    def _sprache_anhaengen(self, m: dict, o: Oberflaeche) -> None:
        """Ein Stueck einer langen Sprachnachricht sammeln.

        Felder: kennung (gleich fuer alle Stuecke einer Aufnahme), nr
        (0, 1, 2, ...), rate, daten (base64-int16 wie bei "sprache").
        Eine neue kennung verwirft, was noch von einer alten herumliegt.
        Ein Stueck mit falscher Nummer heisst: unterwegs ging etwas
        verloren -- dann lieber die ganze Aufnahme verwerfen als Whisper
        einen Satz mit Loch zu geben.
        """
        kennung = str(m.get("kennung") or "")
        rate = int(m.get("rate") or 0)
        nr = int(m.get("nr") or 0)
        roh = _roh_aus(m.get("daten"))
        if not kennung or rate <= 0 or roh is None:
            return
        s = getattr(o, "sprachstuecke", None)
        if s is None or s["kennung"] != kennung:
            if nr != 0:
                log.warning("Sprachstueck %s/%d ohne Anfang verworfen",
                            kennung, nr)
                o.sprachstuecke = None
                return
            s = o.sprachstuecke = {"kennung": kennung, "rate": rate,
                                   "naechste": 0, "teile": [], "bytes": 0,
                                   "kaputt": False}
        if s["kaputt"]:
            return
        if nr != s["naechste"] or rate != s["rate"]:
            log.warning("Sprachnachricht %s: Stueck %d statt %d -- verworfen",
                        kennung, nr, s["naechste"])
            s["kaputt"] = True
            s["teile"] = []
            return
        if (s["bytes"] + len(roh)) / 2 / rate > SPRACHE_MAX_SEK:
            # Notbremse: Was bis hier kam, bleibt; der Rest faellt weg.
            if not s.get("gekappt"):
                s["gekappt"] = True
                log.warning("Sprachnachricht %s ueber %d min -- Rest "
                            "verworfen", kennung, SPRACHE_MAX_SEK // 60)
            s["naechste"] += 1
            return
        s["teile"].append(roh)
        s["bytes"] += len(roh)
        s["naechste"] += 1

    def _sprache_abschliessen(self, m: dict, o: Oberflaeche):
        """Die gesammelten Stuecke als eine Aufnahme -- oder None."""
        s = getattr(o, "sprachstuecke", None)
        o.sprachstuecke = None
        kennung = str(m.get("kennung") or "")
        if s is None or s["kennung"] != kennung:
            return None, False
        # Kein Untertitel "bitte noch einmal aufnehmen" mehr: Die App
        # bekommt sprache_stand ok=false und schickt selbst neu.
        if s["kaputt"]:
            return None, False
        if "stuecke" in m and int(m.get("stuecke") or 0) != s["naechste"]:
            log.warning("Sprachnachricht %s: %s Stuecke gemeldet, %d da",
                        kennung, m.get("stuecke"), s["naechste"])
            return None, False
        o._sprache_gekappt = bool(s.get("gekappt"))
        roh = b"".join(s["teile"])
        if not roh:
            return None, False
        # Doppelt? Kam unser ok=true nicht bei der App an, schickt sie
        # dieselbe Aufnahme unter neuer kennung noch einmal (Hinweis der
        # App, 08.12.2026). Dann bestaetigen, aber nicht zweimal antworten.
        import hashlib
        fingerabdruck = hashlib.sha1(roh).hexdigest()
        # Je GERAET, nicht je Verbindung: Geht das ok verloren, dann
        # meist, weil die Leitung riss -- die Wiederholung kommt auf
        # einer neuen Verbindung.
        letzte = _LETZTE_AUFNAHME
        alt = letzte.get(o.name)
        if alt and alt[0] == fingerabdruck and time.time() - alt[1] < 600:
            log.info("Sprachnachricht %s ist eine Wiederholung -- nur bestaetigt",
                     kennung)
            return None, True
        letzte[o.name] = (fingerabdruck, time.time())
        import numpy as np
        proben = np.frombuffer(roh, dtype="<i2").astype("float32") / 32768.0
        if s["rate"] != config.ABTASTRATE:
            log.warning("Sprachnachricht %s mit %d Hz statt %d",
                        kennung, s["rate"], config.ABTASTRATE)
            return None, False
        return proben, True

    async def _empfangen(self, ws, o: Oberflaeche) -> None:
        async for nachricht in ws:
            if nachricht.type is not WSMsgType.TEXT:
                continue
            try:
                m = json.loads(nachricht.data)
            except ValueError:
                continue
            await self._verarbeiten(m, o)

    async def _verarbeiten(self, m: dict, o: Oberflaeche) -> None:
        art = str(m.get("art") or "")

        if art == "zuruf":
            text = str(m.get("text") or "").strip()
            if text and self.zuruf_an is not None:
                await self.zuruf_an(text, o.name)

        elif art == "sprache":
            proben = _proben_aus(m.get("daten"), int(m.get("rate") or 0))
            if proben is not None and self.sprache_an is not None:
                await self.sprache_an(proben, o.name)

        elif art == "sprache_teil":
            self._sprache_anhaengen(m, o)

        elif art == "sprache_ende":
            proben, ok = self._sprache_abschliessen(m, o)
            # Empfangsbestaetigung (Vorschlag der App, 08.12.2026): Bei
            # ok=false -- oder wenn nichts kommt -- schickt die App die
            # Aufnahme unter neuer kennung noch einmal. Sie hat sie ja noch.
            o.einlegen({"art": "sprache_stand",
                        "kennung": str(m.get("kennung") or ""),
                        "ok": ok,
                        "gekappt": bool(getattr(o, "_sprache_gekappt", False))})
            o._sprache_gekappt = False
            if proben is not None and self.sprache_an is not None:
                await self.sprache_an(proben, o.name)

        elif art == "sprache_abbruch":
            o.sprachstuecke = None

        elif art == "strom":
            # Der Dauerstrom fuers Weckwort. Bewusst NICHT dekodiert und
            # nicht geprueft: Es kommen mehrere Buendel je Sekunde, und
            # was davon Sprache ist, entscheidet der VAD im
            # Weckwort-Faden. Hier waere jede Rechnung Arbeit in der
            # Ereignisschleife, die gleichzeitig ein Gespraech traegt.
            if self.strom_an is not None:
                await self.strom_an(m.get("daten"),
                                    int(m.get("rate") or 0), o.name)

        elif art == "antwort":
            # Die Antwort auf eine Frage, die WIR gestellt haben.
            o.antwort(str(m.get("nummer") or ""), m.get("inhalt") or {})

        elif art == "hier":
            pass  # Lebenszeichen, aiohttp haelt die Verbindung selbst wach

        elif art == "medien_stand":
            # Was am Handy gerade spielt, von der App selbst gemeldet (seit
            # 06.12.2026, Etappe 8). Nur der letzte Stand, nur im Speicher.
            from ..werkzeuge import musik_handy
            musik_handy.stand_merken(o, m.get("stand"))

        # --- Gespraechsfaeden (seit 11.11.2026) ---------------------------
        # Es gibt EIN Hirn und damit einen aktiven Faden fuer alle. Wer
        # wechselt, wechselt fuer jede Oberflaeche; alle bekommen danach
        # "faeden" mit dem neuen Stand. Was die Befehle tun, entscheidet
        # main.py -- hier wird nur weitergereicht.
        elif art == "formular_antwort":
            # Ein ausgefuelltes Formular (seit 13.11.2026). main.py prueft,
            # ob es das Formular gibt und ob es noch offen ist.
            if self.faden_an is not None:
                await self.faden_an(art, m, o.name)

        elif art == "faden_neu":
            if self.faden_an is not None:
                await self.faden_an(art, m, o.name)

        elif art == "faden_wechseln":
            if self.faden_an is not None:
                await self.faden_an(art, m, o.name)

        elif art == "faden_umbenennen":
            if self.faden_an is not None:
                await self.faden_an(art, m, o.name)

        elif art == "faden_archivieren":
            if self.faden_an is not None:
                await self.faden_an(art, m, o.name)

        # Papierkorb (seit 14.11.2026)
        elif art == "faden_loeschen":
            if self.faden_an is not None:
                await self.faden_an(art, m, o.name)

        elif art == "faden_wiederherstellen":
            if self.faden_an is not None:
                await self.faden_an(art, m, o.name)

        elif art == "papierkorb_leeren":
            if self.faden_an is not None:
                await self.faden_an(art, m, o.name)

        elif art == "dolmetscher":
            # Live-Dolmetscher (06.12.2026): Knopf "aus", Start aus der App,
            # getippter Satz. Siehe sarvis/dolmetscher.py.
            from .. import dolmetscher
            await dolmetscher.kern.vom_draht(m, o.name)

        elif art == "auto":
            # Die Oberflaeche sagt, ob sie gerade im Auto steckt.
            #
            # Warum das nicht bei der Anmeldung steht: Die laeuft einmal
            # beim Verbinden. Ein- und ausgestiegen wird mitten in einer
            # Verbindung, oft Stunden spaeter.
            #
            # Was der Server damit macht, steht im Horcher. Kurz: Er
            # erkennt Dauerlaerm ohnehin selbst an seinem Ton -- dieses
            # Wort macht ihn nur sicherer, weil es Auto von "lautes
            # Zimmer" unterscheidet.
            #
            # Auf das Feld wird ausdruecklich geprueft statt m.get("an")
            # zu nehmen. Ein fehlendes Feld ergaebe sonst stillschweigend
            # False -- also "nicht im Auto", und zwar genau dann, wenn
            # jemand es "im_auto" oder "modus" genannt hat. Die Funktion
            # bliebe aus, im Protokoll stuende nichts, und gefunden waere
            # es erst nach der dritten erfolglosen Fahrt.
            if "an" not in m:
                log.warning('auto von %s ohne Feld "an" (bekam: %s) -- '
                            "ignoriert. Tippfehler im Feldnamen?",
                            o.name, sorted(k for k in m if k != "art"))
            elif self.auto_an is not None:
                await self.auto_an(bool(m["an"]), o.name)

        # --- Die Fernsicht ------------------------------------------------
        # Alles ab hier erreicht nur, wer angemeldet ist: _anmelden()
        # laeuft VOR _empfangen(), und wer dort durchfaellt, bekommt die
        # Verbindung geschlossen und kommt nie in diese Methode. Ein
        # "klick" von einer unangemeldeten Verbindung ist damit nicht
        # unwahrscheinlich, sondern unmoeglich.
        #
        # Warum hier trotzdem NICHT nachgefragt wird, obwohl Sarvis' eigene
        # Klicks eine Rueckfrage ausloesen: siehe fernsicht.py, der lange
        # Block ueber klick(). Kurz -- die Rueckfrage schuetzt vor Sarvis,
        # nicht vor dem Menschen.

        elif art == "schirm_an":
            await self.fernsicht.schalten(o, bool(m.get("an")))

        elif art == "klick":
            await self.fernsicht.klick(o, m)

        elif art == "taste":
            await self.fernsicht.taste(o, m)

        elif art == "rollen":
            await self.fernsicht.rollen(o, m)

        else:
            # Unbekannte Arten werden ignoriert -- das steht so im
            # Protokoll und ist richtig: Eine neuere App darf einem
            # aelteren Server etwas schicken, das er noch nicht kennt,
            # ohne dass die Verbindung bricht.
            #
            # Ignorieren heisst aber nicht verschweigen. Wer sich beim
            # Namen vertippt -- "auto_modus" statt "auto", "im_auto"
            # statt "an" --, bekommt sonst NICHTS zu sehen: Die Funktion
            # bleibt einfach aus, alles wirkt normal, und gefunden wird
            # es erst nach der dritten erfolglosen Fahrt.
            #
            # Gedrosselt, weil ein Client, der eine unbekannte Art in
            # Schleife schickt, sonst das Protokoll flutet.
            jetzt = time.monotonic()
            if jetzt - self._gemeckert.get(art, -UNBEKANNT_PAUSE * 2) \
                    >= UNBEKANNT_PAUSE:
                self._gemeckert[art] = jetzt
                log.warning("Unbekannte Art %r von %s -- ignoriert. "
                            "Tippfehler im Namen?", art, o.name)

    # --- Aufbau ----------------------------------------------------------

    def anwendung(self, traeger: NetzTraeger) -> web.Application:
        self.traeger = traeger
        app = web.Application(client_max_size=NACHRICHT_MAX)
        app.router.add_get("/", self._seite)
        app.router.add_get("/leben", self._leben)
        app.router.add_post("/datei", self._datei)
        app.router.add_post("/raumscan", self._raumscan)
        app.router.add_post("/raumscan/{kennung}/3d", self._raumscan)
        # Schritt A (30.11.): Objekte/Haeuser -- gleiche Tuer wie /raumscan (Geraeteschluessel)
        app.router.add_get("/objekte", self._raumscan)
        app.router.add_post("/objekte", self._raumscan)
        app.router.add_post("/objekte/{oid}/{aktion}", self._raumscan)
        # Einzeichnen-Seite des Dienstes "objekte" (Zugang per Schluessel im Link)
        app.router.add_get("/raumplan/{kennung}", self._raumplan)
        app.router.add_get("/raumplan/{kennung}/daten", self._raumplan)
        app.router.add_post("/raumplan/{kennung}/moebel", self._raumplan)
        app.router.add_post("/raumplan/{kennung}/3d", self._raumplan)
        # 2.12.: alle weiteren Knoepfe der Raumplan-Seite (z. B. /tuer) -- der Dienst
        # prueft den Seitenschluessel selbst; fehlte /tuer, hiess es "keine Verbindung"
        app.router.add_post("/raumplan/{kennung}/{aktion:[a-z_]{1,20}}", self._raumplan)
        # Rueckkanal des Dienstes (nur 127.0.0.1 + Schluessel)
        from . import objekte as objekte_bruecke
        app.router.add_post("/intern/objekte/melden", objekte_bruecke.melden)
        # Telefon-Dienst (05.12.2026): hoeren/sprechen leihen, Anrufnotiz annehmen
        from . import telefon as telefon_bruecke
        telefon_bruecke.anmelden(app)
        app.router.add_get("/dateien", self._dateien)
        app.router.add_get("/faeden", self._faeden)
        app.router.add_get("/verlauf", self._verlauf)
        app.router.add_get("/suche", self._suche)
        app.router.add_get("/ablage", self._ablage)
        app.router.add_get("/geplant", self._geplant)
        app.router.add_post("/geplant/loeschen", self._geplant_loeschen)
        app.router.add_post("/geplant/pausieren", self._geplant_pausieren)
        app.router.add_get("/gedaechtnis", self._gedaechtnis)
        app.router.add_post("/gedaechtnis/vergessen", self._gedaechtnis_vergessen)
        app.router.add_post("/ablage/oeffnen", self._ablage_oeffnen)
        app.router.add_get("/ablage/ordner", self._ablage_ordner_liste)
        app.router.add_post("/ablage/ordner", self._ablage_ordner)
        app.router.add_post("/ablage/verschieben", self._ablage_verschieben)
        app.router.add_post("/ablage/umbenennen", self._ablage_umbenennen)
        app.router.add_post("/ablage/loeschen", self._ablage_loeschen)
        app.router.add_post("/ablage/mehrere", self._ablage_mehrere)
        app.router.add_post("/ablage/wiederherstellen", self._ablage_wiederherstellen)
        app.router.add_post("/ablage/werkstueck", self._ablage_werkstueck)
        app.router.add_post("/ablage/werkstueck/zurueck", self._ablage_werkstueck_zurueck)
        app.router.add_post("/ablage/notiz", self._ablage_notiz)
        app.router.add_post("/ablage/notiz/aendern", self._ablage_notiz_aendern)
        app.router.add_post("/werkraum/eintritt", self._werkraum_eintritt)
        app.router.add_get("/werkraum/stuecke", self._werkraum_stuecke)
        app.router.add_get("/werkraum/stueck/{sid}", self._werkraum_stueck)
        app.router.add_post("/werkraum/stueck/{sid}/nachricht", self._werkraum_nachricht)
        app.router.add_get("/werkraum/vorlagen", self._werkraum_vorlagen)
        app.router.add_get("/werkraum/papierkorb", self._werkraum_papierkorb)
        app.router.add_post("/werkraum/neu", self._werkraum_neu)
        app.router.add_post("/werkraum/stueck/{sid}/{aktion:anhalten|loeschen|wiederherstellen}",
                            self._werkraum_aktion)
        app.router.add_get("/werkraum/stueck/{sid}/stand", self._werkraum_stand)
        app.router.add_post("/werkraum/stueck/{sid}/stand", self._werkraum_stand)
        app.router.add_get("/werkraum/stueck/{sid}/bild", self._werkraum_bild)
        app.router.add_get("/werkraum/stueck/{sid}/datei/{name}", self._werkraum_datei)
        app.router.add_post("/blatt/haken", self._blatt_haken)
        app.router.add_post("/blatt/weiterbauen", self._blatt_weiterbauen)
        app.router.add_get("/push/schluessel", self._push_schluessel)
        app.router.add_post("/push/abo", self._push_abo)
        app.router.add_post("/push/abmelden", self._push_abmelden)
        app.router.add_post("/push/probe", self._push_probe)
        app.router.add_get("/waechter.js", self._waechter)
        app.router.add_post("/teilen", self._teilen)
        app.router.add_get("/draht", self._draht)
        if WEB.is_dir():
            app.router.add_static("/dabei/", WEB, name="dabei")
        # Die Spotify-Anmeldung. Zwei Wege ohne Geraeteschluessel --
        # Spotify hat keinen; was stattdessen schuetzt, steht in
        # netz/spotify.py.
        from . import spotify
        spotify.anmelden(app)
        # Kalender und Ordner fuer die Seitenleiste der App (14.11.2026).
        from . import seitenleiste
        seitenleiste.anmelden(app, self._wer)
        # Leitstand (05.12.2026): Server auf einen Blick, nur lesend.
        # Vertrag: einsatz/AENDERUNG-LEITSTAND-2026-12-05.md
        from . import leitstand
        leitstand.anmelden(app, self._wer)
        # Standort und Kamera (06.12.2026). Vertrag: einsatz/AENDERUNG-APP-
        # STANDORT-2026-12-06.md und AENDERUNG-APP-KAMERA-2026-12-06.md
        from . import kamera as kamera_wege, standort as standort_wege
        standort_wege.anmelden(app, self._wer)
        kamera_wege.anmelden(app, self._wer, self)
        # Mitteilungen vom Handy (06.12.2026, Etappe 5). Vertrag:
        # einsatz/AENDERUNG-APP-MITTEILUNGEN-2026-12-06.md
        from . import mitteilungen as mitteilungen_wege
        mitteilungen_wege.anmelden(app, self._wer)
        # Kontakte (06.12.2026, Etappe 6). Vertrag: einsatz/AENDERUNG-APP-
        # KONTAKTE-2026-12-06.md
        from . import kontakte as kontakte_wege
        kontakte_wege.anmelden(app, self._wer)
        # Gesundheit und Schlaf (06.12.2026, Etappe 11). Vertrag:
        # einsatz/AENDERUNG-APP-GESUNDHEIT-2026-12-06.md
        from . import gesundheit as gesundheit_wege
        gesundheit_wege.anmelden(app, self._wer)
        # Fotos durchsuchen (06.12.2026, Etappe 10). Vertrag: einsatz/
        # AENDERUNG-APP-FOTOS-2026-12-06.md
        from . import fotos as fotos_wege
        fotos_wege.anmelden(app, self._wer)
        # Handschrift-Notizen mit dem S-Pen (07.12.2026). Vertrag: einsatz/
        # AENDERUNG-APP-HANDSCHRIFT-2026-12-07.md
        from . import handschrift as handschrift_wege
        handschrift_wege.anmelden(app, self._wer)
        # Die Blaetter -- Berichte, PDFs, Word-Dateien. Ebenfalls ohne
        # Geraeteschluessel, und ebenfalls mit Begruendung: Ein <iframe>
        # und ein Download-Knopf schicken keine eigenen Kopfzeilen.
        # Was stattdessen schuetzt, steht in netz/blaetter.py.
        blaetter.anmelden(app)
        return app


def _roh_aus(daten) -> bytes | None:
    """base64-int16 in Rohbytes -- oder None, wenn es nicht passt."""
    if not daten:
        return None
    try:
        roh = base64.b64decode(daten, validate=True)
    except Exception:
        return None
    if not roh or len(roh) % 2:
        return None
    return roh


def _proben_aus(daten, rate: int):
    """base64-PCM in ein float32-Array -- oder None, wenn es nicht passt.

    Der Client schickt int16, weil das die Haelfte von float32 ist und
    fuer Sprache verlustfrei genug. Whisper will float32 zwischen -1
    und 1, also wird hier geteilt und nicht gerundet.
    """
    if not daten or rate <= 0:
        return None
    try:
        import numpy as np
        roh = base64.b64decode(daten, validate=True)
        if not roh or len(roh) % 2:
            return None
        return (np.frombuffer(roh, dtype="<i2").astype("float32") / 32768.0)
    except Exception:
        return None


async def starten(endpunkt: Endpunkt, traeger: NetzTraeger,
                  hafen: int = 8900) -> web.AppRunner:
    """Den Endpunkt hochfahren. Gibt den Runner zum spaeteren Beenden.

    Nur auf 127.0.0.1: Nach aussen fuehrt ausschliesslich Caddy, und das
    bringt HTTPS mit. Ein Endpunkt, der selbst am offenen Netz haengt,
    haette einen zweiten Weg hinein -- einen ohne Zertifikat.
    """
    app = endpunkt.anwendung(traeger)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    seite = web.TCPSite(runner, "127.0.0.1", hafen)
    await seite.start()
    log.info("Endpunkt hört auf 127.0.0.1:%d", hafen)
    return runner

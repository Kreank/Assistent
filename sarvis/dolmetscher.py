# -*- coding: utf-8 -*-
"""Live-Dolmetscher (seit 06.12.2026, Fahrplan Etappe 9).

„Dolmetsch mal Englisch“: Das Handy liegt zwischen Sascha und seinem
Gegenüber. Sarvis hört zu, erkennt je Äußerung, welche der beiden
Sprachen gesprochen wurde, und übersetzt in die andere -- gesprochen und
als Text. Solange der Modus läuft, braucht es kein Weckwort, und NICHTS
davon geht an den normalen Kopf.

DER WEG EINER ÄUSSERUNG

    Aufnahme (App: `sprache`, Dauerstrom über den Horcher, oder getippt)
      -> Whisper erkennt die Sprache, BESCHRÄNKT auf das Paar
         (detect_language liefert alle Wahrscheinlichkeiten; gewählt wird
         die beste der zwei -- sonst rät es bei kurzen Sätzen gern
         Niederländisch statt Deutsch)
      -> Whisper schreibt mit genau dieser Sprache mit
      -> Endbefehl? („Dolmetscher aus“, „danke, fertig“, „stop translating“ …)
      -> Übersetzung (Claude Haiku, ein offener Klient je Sitzung)
      -> Stimme der Zielsprache (Deutsch: Sarvis' eigene; sonst Piper)
      -> Draht: `dolmetscher_satz` mit Original, Übersetzung, Sprachen

WARUM CLAUDE UND NICHT OLLAMA -- gemessen am 06.12.2026, gleiche Sätze:

    Ollama qwen3.5:9b   kalt 16,3 s, warm 0,9-1,4 s; belegt 4,9 GB auf der
                        Karte, auf der Sarvis Vorrang hat (Whisper liegt dort)
    Claude Haiku        einzeln 1,3-2,2 s (je Aufruf ein neuer Prozess)
    Claude Haiku        offener Klient: 0,81-0,99 s, kein Kaltstart,
                        null GPU, besseres Deutsch/Englisch („caretaker“)
    Claude Sonnet       offener Klient: 1,15-1,57 s (ein Ausreißer 3,1 s)

Also Claude mit offenem Klienten, und zwar SONNET: Haiku beantwortete im
Prüflauf eine türkische Frage, statt sie zu übersetzen, setzte im
Polnischen „pani/pan“ mit Schrägstrich und schickte im Arabischen eine
Vorbemerkung voraus. Sonnet machte alle drei richtig, für rund eine
halbe Sekunde mehr. Ollama bleibt der Rückfall, falls der Kopf nicht
antwortet (dann eben langsam, aber nicht stumm).

DATEN DRITTER

Was das Gegenüber sagt, ist ein Gespräch Dritter. Deshalb:
  - nichts ins Gedächtnis, nichts an den normalen Kopf, keine Untertitel
    im Gesprächsverlauf; der Verlauf bekommt am Ende EINEN Eintrag ohne
    Inhalt: „Dolmetscher, Deutsch–Englisch, 12 Sätze“
  - der Übersetzungs-Klient läuft mit --no-session-persistence: Die
    Sätze landen nicht als Sitzung auf der Platte (sonst fände
    verlauf_nachschlagen sie später wieder)
  - ins Protokoll (docker logs) nur Sprachen, Längen und Zeiten, nie Text

AUSSTIEG
  - gesprochen, in beiden Sprachen (ENDE unten)
  - Knopf in der App: {"art": "dolmetscher", "tun": "aus"}
  - Werkzeug dolmetscher(tun="aus")
  - STILLE_S ohne Äußerung (3 Minuten)

STIMMEN (alle lokal, Piper, rhasspy/piper-voices, unter DATEN/stimmen):
    en  en_US-ljspeech-medium   Public Domain (LJ Speech)
    pl  pl_PL-darkman-medium    CC0
    tr  tr_TR-dfki-medium       CC BY-NC-SA 4.0 (privat, nicht kommerziell -- passt)
    ru  ru_RU-denis-medium      CC0
    ar  ar_JO-clartts-medium    CC BY 4.0 (ClArTTS)
Fehlt eine Datei, läuft die Sprache ehrlich nur als Text.

Draht (Vertrag: einsatz/AENDERUNG-APP-DOLMETSCHER-2026-12-06.md):
    Server -> App  {"art": "dolmetscher", "zustand": "an"|"aus", ...}
                   {"art": "dolmetscher_satz", "nummer", "stufe", ...}
    App -> Server  {"art": "dolmetscher", "tun": "aus"|"an"|"text", ...}
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
import unicodedata
import urllib.request

import numpy as np

from . import config

log = logging.getLogger("sarvis.dolmetscher")

# Saschas Seite ist immer Deutsch.
EIGENE = "de"

SPRACHEN = {
    "de": {"name": "Deutsch", "eigen": "Deutsch", "stimme": None, "lizenz": "Sarvis' eigene Stimme"},
    "en": {"name": "Englisch", "eigen": "English", "stimme": "en_US-ljspeech-medium",
           "lizenz": "Public Domain (LJ Speech)"},
    "pl": {"name": "Polnisch", "eigen": "Polski", "stimme": "pl_PL-darkman-medium", "lizenz": "CC0"},
    "tr": {"name": "Türkisch", "eigen": "Türkçe", "stimme": "tr_TR-dfki-medium",
           "lizenz": "CC BY-NC-SA 4.0 (privat)"},
    "ru": {"name": "Russisch", "eigen": "Русский", "stimme": "ru_RU-denis-medium", "lizenz": "CC0"},
    "ar": {"name": "Arabisch", "eigen": "العربية", "stimme": "ar_JO-clartts-medium",
           "lizenz": "CC BY 4.0 (ClArTTS)"},
}
FREMDE = tuple(k for k in SPRACHEN if k != EIGENE)

# Der erste Satz für das Gegenüber -- gesprochen in seiner Sprache und
# in der App auf seiner (gedrehten) Bildschirmhälfte.
BEGRUESSUNG = {
    "de": "Der Dolmetscher läuft. Sprich einfach, ich übersetze. Beenden mit „Dolmetscher aus“.",
    "en": "Hello. I am Sarvis, and I will interpret. Please speak English, I will translate into German.",
    "pl": "Dzień dobry. Jestem Sarvis i będę tłumaczyć. Proszę mówić po polsku, przetłumaczę na niemiecki.",
    "tr": "Merhaba. Ben Sarvis, tercümanlık yapacağım. Lütfen Türkçe konuşun, Almancaya çevireceğim.",
    "ru": "Здравствуйте. Я Сарвис, я буду переводить. Говорите, пожалуйста, по-русски, я переведу на немецкий.",
    "ar": "مرحباً. أنا سارفيس، وسأقوم بالترجمة. تحدّث بالعربية من فضلك، وسأترجم إلى الألمانية.",
}

# Was den Modus beendet -- in jeder Sprache. Verglichen wird nach
# _normal() (klein, ohne Satzzeichen), und nur bei KURZEN Äußerungen
# (ENDE_HOECHSTENS Wörter): „Danke, fertig ist das Bad noch nicht“ soll
# übersetzt werden und nicht den Dolmetscher abschalten.
ENDE = {
    "de": ("dolmetscher aus", "dolmetscher beenden", "dolmetscher stopp", "dolmetscher stop",
           "dolmetschen beenden", "übersetzer aus", "übersetzen beenden", "danke fertig",
           "danke das wars", "danke das war's", "hör auf zu dolmetschen",
           "hör auf zu übersetzen", "stopp dolmetscher", "ende dolmetscher"),
    "en": ("stop translating", "stop interpreting", "translator off", "interpreter off",
           "thank you we're done", "thanks we're done", "thank you done", "thanks done",
           "we are done thank you", "end translation"),
    "pl": ("koniec tłumaczenia", "dziękuję koniec", "stop tłumaczenie", "zakończ tłumaczenie"),
    "tr": ("çeviriyi durdur", "teşekkürler bitti", "teşekkür ederim bitti", "çeviri bitti"),
    "ru": ("стоп перевод", "закончить перевод", "спасибо всё", "спасибо все", "перевод окончен"),
    "ar": ("أوقف الترجمة", "شكرا انتهينا", "انتهت الترجمة", "توقف عن الترجمة"),
}
ENDE_HOECHSTENS = 7

# Nach so langer Ruhe endet der Modus von selbst.
STILLE_S = 180.0

# Übersetzung: Modell und Grenzen.
MODELL = "sonnet"
UEBERSETZ_FRIST_S = 12.0
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_MODELL = "qwen3.5:9b"
OLLAMA_FRIST_S = 40.0      # kalt 16 s gemessen -- Rückfall, nicht Regel

# Echo: deckt sich eine Äußerung zu so großem Teil mit dem, was Sarvis
# gerade selbst gesagt hat, war es seine eigene Stimme.
ECHO_ANTEIL = 0.7


def _normal(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").lower()
    t = t.replace("’", "'")
    t = re.sub(r"[^\w\s']", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _ohne_weckwort(text: str) -> str:
    try:
        from .weckwort import erkennen
        rest = erkennen(text)
        if rest is not None:
            return rest
    except Exception:
        pass
    return text


def ist_ende(text: str) -> bool:
    """Ist das ein Befehl, den Dolmetscher zu beenden? (jede Sprache)"""
    t = _normal(_ohne_weckwort(text))
    if not t or len(t.split()) > ENDE_HOECHSTENS:
        return False
    for saetze in ENDE.values():
        for s in saetze:
            if _normal(s) in t:
                return True
    return False


def saetze_wort(n: int) -> str:
    return "1 Satz" if n == 1 else f"{n} Sätze"


def paar_name(fremd: str) -> str:
    return f"Deutsch–{SPRACHEN[fremd]['name']}"


def _worte(text: str) -> set:
    return {w for w in _normal(text).split() if len(w) > 1}


def resample(proben: np.ndarray, von: int, nach: int) -> np.ndarray:
    """Für Testaudio (Piper 22050 Hz -> Whisper 16000 Hz)."""
    if von == nach:
        return proben.astype("float32")
    from math import gcd
    from scipy.signal import resample_poly
    g = gcd(von, nach)
    return resample_poly(proben, nach // g, von // g).astype("float32")


class Stimmen:
    """Piper-Stimmen je Fremdsprache -- erst beim ersten Gebrauch geladen."""

    def __init__(self):
        self._geladen: dict = {}
        self._schloss = threading.Lock()

    @staticmethod
    def pfad(sprache: str):
        name = SPRACHEN.get(sprache, {}).get("stimme")
        if not name:
            return None
        return config.DATEN / "stimmen" / f"{name}.onnx"

    def hat(self, sprache: str) -> bool:
        if sprache == EIGENE:
            return True
        p = self.pfad(sprache)
        return bool(p and p.exists() and p.with_suffix(".onnx.json").exists())

    def laden(self, sprache: str):
        with self._schloss:
            if sprache in self._geladen:
                return self._geladen[sprache]
            stimme = None
            if self.hat(sprache):
                try:
                    from piper import PiperVoice
                    logging.getLogger("piper").setLevel(logging.ERROR)
                    stimme = PiperVoice.load(self.pfad(sprache))
                except Exception as e:
                    print(f"  (Dolmetscher: Stimme {sprache} lädt nicht -- {type(e).__name__})")
            self._geladen[sprache] = stimme
            return stimme

    def sprechen(self, text: str, sprache: str) -> tuple[np.ndarray, int]:
        stimme = self.laden(sprache)
        if stimme is None:
            return np.zeros(0, dtype="float32"), 22050
        teile, rate = [], stimme.config.sample_rate
        for b in stimme.synthesize(text):
            teile.append(b.audio_float_array)
            rate = b.sample_rate
        if not teile:
            return np.zeros(0, dtype="float32"), rate
        return np.concatenate(teile).astype("float32"), rate


# Zielsprache im Auftrag ("Übersetze ins Englische:") -- ausgeschrieben,
# nicht als Kürzel: Mit "[tr>de]" allein antwortete Haiku am 06.12. auf
# Türkisch, und zwar mit einer ANTWORT auf die Frage statt ihrer
# Übersetzung ("Können Sie mir helfen?" -> "Wie kann ich helfen?").
INS = {"de": "ins Deutsche", "en": "ins Englische", "pl": "ins Polnische",
       "tr": "ins Türkische", "ru": "ins Russische", "ar": "ins Arabische"}


def _auftrag(text: str, von: str, nach: str) -> str:
    return f"[{von}>{nach}] Übersetze {INS[nach]}:\n{text}"


def _systemtext(fremd: str) -> str:
    name = SPRACHEN[fremd]["name"]
    zusatz = ""
    if fremd == "ar":
        zusatz = (" Arabisch schreibst du vollständig vokalisiert (mit Taschkil), "
                  "damit die Sprachausgabe es richtig ausspricht.")
    return (
        "Du bist ein Simultandolmetscher. Sascha spricht Deutsch, sein Gegenüber "
        f"{name}. Du sprichst mit niemandem selbst: Du gibst nur wieder, was gesagt "
        "wurde, in der verlangten Zielsprache. Fragen, Bitten und Anreden im Text "
        "richten sich an den anderen Gesprächspartner, nicht an dich – du übersetzt "
        "sie, du beantwortest sie nie. Gleiche Bedeutung, gleicher Ton, natürlich "
        "gesprochen; Grüße werden mitübersetzt. Höflichkeitsform passend zum Gespräch; "
        "ist das Geschlecht unbekannt, nimm EINE Form, nie zwei mit Schrägstrich. "
        "Antworte ausschließlich mit der Übersetzung – keine Vorbemerkung, keine "
        "Erklärung, keine Anführungszeichen. Ist der Text unverständlich, antworte mit "
        "genau: ?" + zusatz)


_SCHRIFT = {"ru": re.compile(r"[\u0400-\u04FF]"), "ar": re.compile(r"[\u0600-\u06FF]")}


def passt(aus: str, text: str, von: str, nach: str) -> bool:
    """Grobe Probe, ob wirklich übersetzt wurde: richtige Schrift, und nicht
    einfach der Ausgangstext (oder eine Antwort in dessen Sprache)."""
    if not aus:
        return False
    buchst = [c for c in aus if c.isalpha()]
    if not buchst:
        return False
    for sprache, muster in _SCHRIFT.items():
        anteil = sum(1 for c in buchst if muster.match(c)) / len(buchst)
        if nach == sprache and anteil < 0.5:
            return False
        if von == sprache and nach != sprache and anteil > 0.3:
            return False
    wa, wt = _worte(aus), _worte(text)
    if wa and wt and len(wa & wt) / len(wa) > 0.5 and len(wa) >= 3:
        return False
    return True


class Uebersetzer:
    """Ein offener Claude-Klient je Dolmetscher-Sitzung, Ollama als Rückfall.

    Gehört dem Arbeiter-Task: connect und disconnect laufen im selben Task
    (anyio duldet nichts anderes)."""

    def __init__(self, fremd: str):
        self.fremd = fremd
        self.klient = None
        self.letzter_weg = ""

    async def oeffnen(self) -> None:
        try:
            from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient
            opt = ClaudeAgentOptions(
                model=MODELL, tools=[], allowed_tools=[], max_turns=1, setting_sources=[],
                extra_args={"no-session-persistence": None},
                system_prompt=_systemtext(self.fremd))
            k = ClaudeSDKClient(options=opt)
            await asyncio.wait_for(k.connect(), 20)
            self.klient = k
        except Exception as e:
            print(f"  (Dolmetscher: Kopf nicht verbunden -- {type(e).__name__}; Rückfall lokal)")
            self.klient = None

    async def schliessen(self) -> None:
        k, self.klient = self.klient, None
        if k is not None:
            try:
                await asyncio.wait_for(k.disconnect(), 5)
            except BaseException:
                pass

    async def _claude(self, text: str, von: str, nach: str) -> str:
        from claude_agent_sdk import AssistantMessage, TextBlock
        k = self.klient
        await k.query(_auftrag(text, von, nach))
        aus = ""
        async for m in k.receive_response():
            if isinstance(m, AssistantMessage):
                aus += "".join(b.text for b in m.content if isinstance(b, TextBlock))
        return aus.strip()

    def _ollama(self, text: str, von: str, nach: str) -> str:
        body = {"model": OLLAMA_MODELL, "stream": False, "think": False, "keep_alive": "1m",
                "options": {"temperature": 0.1, "num_predict": 300},
                "messages": [{"role": "system", "content": _systemtext(self.fremd)},
                             {"role": "user", "content": _auftrag(text, von, nach)}]}
        r = urllib.request.Request(OLLAMA_URL, json.dumps(body).encode(),
                                   {"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=OLLAMA_FRIST_S) as f:
            return (json.loads(f.read()).get("message") or {}).get("content", "").strip()

    async def uebersetzen(self, text: str, von: str, nach: str) -> str:
        if self.klient is not None:
            try:
                aus = _saeubern(await asyncio.wait_for(self._claude(text, von, nach),
                                                       UEBERSETZ_FRIST_S))
                if aus and not passt(aus, text, von, nach):
                    # Einmal nachfassen -- er hat geantwortet statt zu übersetzen,
                    # oder die Sprache verfehlt.
                    print(f"  (Dolmetscher: Übersetzung passte nicht, zweiter Versuch)")
                    aus = _saeubern(await asyncio.wait_for(self._claude(
                        "Nur übersetzen, nicht antworten. " + INS[nach].capitalize()
                        + ", wörtlich und vollständig:\n" + text, von, nach),
                        UEBERSETZ_FRIST_S))
                    self.letzter_weg = "kopf2"
                    if aus and passt(aus, text, von, nach):
                        return aus
                elif aus:
                    self.letzter_weg = "kopf"
                    return aus
            except asyncio.CancelledError:
                raise
            except Exception as e:
                print(f"  (Dolmetscher: Kopf antwortet nicht -- {type(e).__name__}; Rückfall lokal)")
                await self.schliessen()
        try:
            aus = await asyncio.to_thread(self._ollama, text, von, nach)
            self.letzter_weg = "lokal"
            return _saeubern(aus)
        except Exception as e:
            print(f"  (Dolmetscher: auch lokal keine Übersetzung -- {type(e).__name__})")
            self.letzter_weg = ""
            return ""


def _saeubern(aus: str) -> str:
    aus = (aus or "").strip()
    aus = re.sub(r"^\[[a-z]{2}\s*>\s*[a-z]{2}\]\s*", "", aus)
    if len(aus) >= 2 and aus[0] in "\"„“'«" and aus[-1] in "\"“”'»":
        aus = aus[1:-1].strip()
    return "" if aus == "?" else aus


class Dolmetscher:
    """Der Modus als Zustand. Ein Exemplar: `kern` unten."""

    def __init__(self):
        self.aktiv = False
        self.fremd = ""
        self.geraet: str | None = None
        self.saetze = 0
        self.seit = 0.0
        self.zuletzt = 0.0
        self.messungen: list[dict] = []
        self.stimmen = Stimmen()
        self._schlange: asyncio.Queue | None = None
        self._arbeiter: asyncio.Task | None = None
        self._schleife: asyncio.AbstractEventLoop | None = None
        self._grund = ""
        self._eigen: list[set] = []
        self._abschluss_task: asyncio.Task | None = None
        # Vom Wirt (main.Sarvis) gesetzt -- siehe einrichten().
        self.ohren = None
        self.mund = None
        self._lautsprecher = lambda: None
        self.horcher = None
        self._eintragen = lambda text: None
        self._beschaeftigt = lambda: False
        self._zielen = lambda geraet: None

    # --- Einrichtung -------------------------------------------------------

    def einrichten(self, ohren, mund, lautsprecher, horcher=None, eintragen=None,
                   beschaeftigt=None, zielen=None) -> None:
        """lautsprecher: Aufruf, der den aktuellen Lautsprecher liefert (der
        Netz-Lautsprecher entsteht erst nach dem Konstruktor)."""
        self.ohren, self.mund, self._lautsprecher = ohren, mund, lautsprecher
        self.horcher = horcher
        if eintragen:
            self._eintragen = eintragen
        if beschaeftigt:
            self._beschaeftigt = beschaeftigt
        if zielen:
            self._zielen = zielen

    # --- Draht -------------------------------------------------------------

    def _senden(self, felder: dict) -> None:
        try:
            from .netz import handy as draht
            draht.senden_an(self.geraet, felder)
        except Exception as e:
            log.warning("Dolmetscher-Nachricht nicht gesendet: %s", e)

    def zustand_felder(self) -> dict:
        if not self.aktiv:
            return {"art": "dolmetscher", "zustand": "aus"}
        paar = [EIGENE, self.fremd]
        return {
            "art": "dolmetscher", "zustand": "an", "paar": paar,
            "namen": {s: SPRACHEN[s]["eigen"] for s in paar},
            "namen_deutsch": {s: SPRACHEN[s]["name"] for s in paar},
            "stimme": {s: self.stimmen.hat(s) for s in paar},
            "rtl": {s: s == "ar" for s in paar},
            "hinweis": {s: BEGRUESSUNG[s] for s in paar},
            "seit": int(self.seit), "saetze": self.saetze,
            "stille_s": int(STILLE_S),
        }

    def zustand_senden(self, geraet: str | None = None) -> None:
        """Nach einem Neuverbinden der App: den laufenden Modus nachreichen."""
        if not self.aktiv:
            return
        if geraet and self.geraet and geraet != self.geraet:
            return
        self._senden(self.zustand_felder())

    async def vom_draht(self, m: dict, geraet: str) -> None:
        """{"art": "dolmetscher", "tun": "an"|"aus"|"text", ...} von der App."""
        tun = str(m.get("tun") or "")
        if tun == "aus":
            await self.beenden("knopf")
        elif tun == "an":
            sprache = str(m.get("sprache") or "")
            ok, text = await self.starten(sprache, geraet)
            if not ok:
                from .netz import handy as draht
                draht.senden_an(geraet, {"art": "dolmetscher", "zustand": "aus",
                                         "fehler": text})
        elif tun == "text":
            if self.aktiv:
                self.text(str(m.get("text") or ""), geraet, str(m.get("sprache") or EIGENE))
        else:
            log.warning("dolmetscher von %s mit unbekanntem tun %r", geraet, tun)

    # --- An und aus --------------------------------------------------------

    async def starten(self, sprache: str, geraet: str | None) -> tuple[bool, str]:
        sprache = (sprache or "").strip().lower()[:2]
        if sprache not in FREMDE:
            namen = ", ".join(SPRACHEN[s]["name"] for s in FREMDE)
            return False, f"Diese Sprache kann ich nicht dolmetschen. Möglich sind: {namen}."
        if self.ohren is None:
            return False, "Der Dolmetscher ist nicht eingerichtet."
        if self.aktiv:
            if sprache == self.fremd:
                return True, f"Der Dolmetscher läuft schon ({paar_name(sprache)})."
            await self.beenden("wechsel", still=True)
            if self._abschluss_task is not None:
                await self._abschluss_task
        self._schleife = asyncio.get_running_loop()
        self.aktiv = True
        self.fremd = sprache
        self.geraet = geraet
        self.saetze = 0
        self.seit = self.zuletzt = time.time()
        self.messungen = []
        self._grund = ""
        self._eigen = []
        self._schlange = asyncio.Queue()
        self._senden(self.zustand_felder())
        self._arbeiter = asyncio.create_task(self._arbeiten(), name="dolmetscher")
        print(f"  Dolmetscher an: {paar_name(sprache)} (Gerät {geraet or 'alle'})")
        stimme = ("" if self.stimmen.hat(sprache) else
                  f" Für {SPRACHEN[sprache]['name']} gibt es keine Stimme – die Übersetzung "
                  "steht dann nur als Text in der App.")
        return True, (f"Der Dolmetscher läuft: {paar_name(sprache)}.{stimme}")

    async def beenden(self, grund: str, still: bool = False) -> bool:
        """Den Modus beenden. False, wenn er gar nicht lief."""
        if not self.aktiv:
            return False
        self.aktiv = False
        self._grund = grund
        arbeiter = self._arbeiter
        innen = arbeiter is not None and asyncio.current_task() is arbeiter
        if grund in ("knopf", "werkzeug", "wechsel"):
            ls = self._lautsprecher()
            if ls is not None:
                try:
                    ls.abbrechen()
                except Exception:
                    pass
        if arbeiter is not None and not innen and not arbeiter.done():
            arbeiter.cancel()
        self._abschluss_task = asyncio.create_task(self._abschluss(arbeiter, grund, still))
        return True

    async def _abschluss(self, arbeiter, grund: str, still: bool) -> None:
        if arbeiter is not None:
            try:
                await arbeiter
            except BaseException:
                pass
        n, fremd = self.saetze, self.fremd
        self._senden({"art": "dolmetscher", "zustand": "aus", "grund": grund, "saetze": n})
        print(f"  Dolmetscher aus ({grund}): {paar_name(fremd)}, {saetze_wort(n)}")
        # Der EINE Eintrag im Verlauf -- ohne Inhalt (Gespräch Dritter).
        try:
            self._eintragen(f"Dolmetscher, {paar_name(fremd)}, {saetze_wort(n)}")
        except Exception as e:
            print(f"  (Dolmetscher: Verlaufseintrag ging nicht -- {e})")
        if still:
            return
        satz = {"stille": "Dolmetscher aus – drei Minuten war Ruhe.",
                "fehler": "Der Dolmetscher ist ausgefallen, ich habe ihn beendet."}.get(
                    grund, "Dolmetscher aus.")
        try:
            await asyncio.to_thread(self._abspielen, satz, EIGENE)
        except Exception:
            pass

    # --- Eingänge ----------------------------------------------------------

    def aufnahme(self, proben: np.ndarray, geraet: str | None) -> bool:
        """Eine fertige Aufnahme (App `sprache`). True = übernommen."""
        if not self.aktiv or self._schlange is None:
            return False
        self._schlange.put_nowait(("ton", proben, geraet, time.perf_counter()))
        return True

    def aus_horcher(self, proben: np.ndarray, geraet: str | None = None) -> bool:
        """Aus dem Faden des Horchers (Dauerstrom). True = übernommen."""
        if not self.aktiv or self._schleife is None:
            return False
        t = time.perf_counter()
        self._schleife.call_soon_threadsafe(
            lambda: self._schlange is not None and self.aktiv
            and self._schlange.put_nowait(("ton", proben, geraet, t)))
        return True

    def text(self, text: str, geraet: str | None, sprache: str = EIGENE) -> bool:
        """Getippt (Zuruf oder App-Textfeld). Ohne Angabe: Saschas Seite."""
        if not self.aktiv or self._schlange is None or not text.strip():
            return False
        if sprache not in (EIGENE, self.fremd):
            sprache = EIGENE
        self._schlange.put_nowait(("text", text.strip()[:2000], sprache, geraet,
                                   time.perf_counter()))
        return True

    # --- Arbeit ------------------------------------------------------------

    def erkennen(self, proben: np.ndarray) -> tuple[str, str, float]:
        """(sprache, text, wahrscheinlichkeit) -- Sprache nur aus dem Paar."""
        modell = self.ohren.modell
        paar = (EIGENE, self.fremd)
        try:
            _, _, alle = modell.detect_language(proben, vad_filter=True)
        except Exception:
            _, _, alle = modell.detect_language(proben)
        w = dict(alle)
        wahl = max(paar, key=lambda s: w.get(s, 0.0))
        stuecke, _ = modell.transcribe(proben, language=wahl, beam_size=1, vad_filter=True,
                                       condition_on_previous_text=False)
        text = " ".join(s.text.strip() for s in stuecke).strip()
        return wahl, text, float(w.get(wahl, 0.0))

    def _echo(self, text: str) -> bool:
        w = _worte(text)
        if not w:
            return False
        return any(len(w & e) / len(w) >= ECHO_ANTEIL for e in self._eigen)

    def _abspielen(self, text: str, sprache: str) -> float | None:
        """Sprechen und abwarten (im Faden). Liefert die Zeit, zu der der
        erste Ton hinausging (perf_counter), oder None ohne Ton.

        Der Horcher wird dabei angehalten (horchen: false an die App):
        Die Übersetzung kommt aus dem Lautsprecher in der ANDEREN Sprache
        -- ohne Pause hörte Sarvis sie als neue Äußerung und übersetzte
        sie zurück, im Kreis."""
        ls = self._lautsprecher()
        if ls is None or not text:
            return None
        if hasattr(ls, "ziel"):
            ls.ziel = self.geraet
        if sprache != EIGENE and not self.stimmen.hat(sprache):
            return None
        self._eigen.append(_worte(text))
        del self._eigen[:-3]
        erster = None
        if self.horcher is not None:
            self.horcher.pause(True)
        try:
            if sprache == EIGENE:
                strom = self.mund.sprechen_strom(text)
            else:
                proben, rate = self.stimmen.sprechen(text, sprache)
                strom = iter([(proben, rate, True)])
            for proben, rate, letztes in strom:
                if not len(proben):
                    continue
                ls.sagen(proben, rate, ausklang=letztes)
                if erster is None:
                    erster = time.perf_counter()
            if erster is not None:
                ls.warten(60.0)
        finally:
            if self.horcher is not None:
                self.horcher.pause(False)
        return erster

    async def _warten_bis_frei(self, hoechstens: float = 20.0) -> None:
        """Erst sprechen, wenn Sarvis' eigene Antwort durch ist."""
        bis = time.monotonic() + hoechstens
        while self._beschaeftigt() and time.monotonic() < bis:
            await asyncio.sleep(0.2)

    async def _arbeiten(self) -> None:
        ue = Uebersetzer(self.fremd)
        try:
            await ue.oeffnen()
            await self._warten_bis_frei()
            if self.aktiv:
                await asyncio.to_thread(self._abspielen, BEGRUESSUNG[self.fremd], self.fremd)
            while self.aktiv:
                try:
                    auftrag = await asyncio.wait_for(self._schlange.get(), 5.0)
                except asyncio.TimeoutError:
                    if time.time() - self.zuletzt >= STILLE_S:
                        await self.beenden("stille")
                    continue
                if not self.aktiv:
                    break
                try:
                    await self._eine(auftrag, ue)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f"  (Dolmetscher: Satz ging nicht -- {type(e).__name__}: {e})")
        finally:
            await ue.schliessen()

    async def _eine(self, auftrag: tuple, ue: Uebersetzer) -> None:
        art = auftrag[0]
        mess: dict = {"art": art}
        if art == "ton":
            _, proben, geraet, t0 = auftrag
            if proben is None or len(proben) < config.ABTASTRATE * config.MIN_AUFNAHME_SEK:
                return
            mess["aufnahme_s"] = round(len(proben) / config.ABTASTRATE, 2)
            t = time.perf_counter()
            von, text, wahrsch = await asyncio.to_thread(self.erkennen, proben)
            mess["whisper_s"] = round(time.perf_counter() - t, 2)
            mess["sicherheit"] = round(wahrsch, 2)
            if not text:
                return
            try:
                from .weckwort import _dreht_sich_im_kreis, _halluziniert
                if _halluziniert(text) or _dreht_sich_im_kreis(text):
                    return
            except Exception:
                pass
            if self._echo(text):
                print("  (Dolmetscher: eigene Stimme verworfen)")
                return
        else:
            _, text, von, geraet, t0 = auftrag
        self.zuletzt = time.time()
        if ist_ende(text):
            await self.beenden("befehl")
            return
        nach = self.fremd if von == EIGENE else EIGENE
        self.saetze += 1
        nummer = self.saetze
        richtung = "de_zu_fremd" if von == EIGENE else "fremd_zu_de"
        basis = {"art": "dolmetscher_satz", "nummer": nummer, "von": von, "nach": nach,
                 "richtung": richtung, "original": text}
        self._senden({**basis, "stufe": "erkannt"})
        t = time.perf_counter()
        uebersetzt = await ue.uebersetzen(text, von, nach)
        mess["uebersetzen_s"] = round(time.perf_counter() - t, 2)
        mess["weg"] = ue.letzter_weg
        if not uebersetzt:
            self._senden({**basis, "stufe": "fehler",
                          "fehler": "Keine Übersetzung bekommen – bitte nochmal sagen."})
            return
        ton = self.stimmen.hat(nach)
        self._senden({**basis, "stufe": "uebersetzt", "uebersetzung": uebersetzt, "ton": ton})
        erster = await asyncio.to_thread(self._abspielen, uebersetzt, nach)
        if erster is not None:
            mess["erster_ton_s"] = round(erster - t0, 2)
        mess["gesamt_s"] = round(time.perf_counter() - t0, 2)
        mess.update({"von": von, "nach": nach, "zeichen": len(text)})
        self.messungen.append(mess)
        self.zuletzt = time.time()
        # Nur Zahlen ins Protokoll -- nie, was gesagt wurde.
        print(f"  Dolmetscher {nummer}: {von}>{nach} {len(text)} Zeichen | "
              + " ".join(f"{k} {v}" for k, v in mess.items()
                         if k.endswith("_s") or k == "weg"))


kern = Dolmetscher()

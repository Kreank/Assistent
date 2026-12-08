"""Ohren: Sprache zu Text, lokal auf der Grafikkarte."""
import time

import numpy as np
from faster_whisper import WhisperModel

from . import config, vorrang


# Ab wann eine Aufnahme in eigenen Stuecken verschriftet wird (siehe
# Ohren._lang) -- und wie lang ein Stueck hoechstens wird. Whisper sieht
# ohnehin nur 30 s auf einmal.
LANG_AB_SEK = 30
STUECK_SEK = 25

# Wie Whisper Diktat hoert (gemessen 08.12.2026 an gleichfoermigem
# Strangschema-Diktat, "Punkt 6, der Heizkoerper im Raum 6 haengt am
# Strang 9, bitte notieren" x 10, drei Aufnahmen, bei denen es haperte):
#   Standard (beam 1, Rueckfall bei hoher Kompression): 5/8/8 von 10 --
#     aus "Punkt 6 ... Strang 9" wurde "Punkt 6. Punkt 7. Punkt 8."
#   ohne Zeitmarken: genauso schlecht
#   beam 5, Temperatur 0, KEIN Kompressions-Rueckfall: 10/10/10
# Der Kompressions-Rueckfall haelt sich wiederholenden Text fuer einen
# Fehler und raet mit Zufall neu -- bei Diktat ist Wiederholung aber
# Inhalt. Endlosschleifen faengt weckwort._dreht_sich_im_kreis ab.
# Preis: gut 1 s Whisper je Minute Sprache.
GRUENDLICH = {"beam_size": 5, "temperature": 0.0,
              "compression_ratio_threshold": None}
GRUENDLICH_AB_SEK = 8


class Ohren:
    def __init__(self):
        print(f"  Whisper laedt ({config.WHISPER_MODELL} auf {config.WHISPER_GERAET}) ...")
        t = time.perf_counter()
        try:
            self.modell = WhisperModel(
                config.WHISPER_MODELL,
                device=config.WHISPER_GERAET,
                compute_type=config.WHISPER_GENAUIGKEIT,
            )
            self.geraet = config.WHISPER_GERAET
        except Exception as e:
            print(f"  GPU ging nicht ({e}) - falle auf die CPU zurueck.")
            self.modell = WhisperModel(
                config.WHISPER_MODELL, device="cpu", compute_type="int8"
            )
            self.geraet = "cpu"
        print(f"  Whisper bereit nach {time.perf_counter() - t:.1f}s ({self.geraet})")

    def hoeren(self, proben: np.ndarray, hinweise: str | None = None) -> str:
        """hinweise: Woerter, die Whisper erwarten soll.

        Ohne das schreibt es den Namen als "Salvis", "Salas" oder
        "Service" -- gemessen. Mit Hinweis trifft es ihn deutlich
        oefter, und das ist der saubere Weg: Man senkt nicht die
        Erkennungsschwelle, man verbessert die Erkennung.
        """
        vorrang.belegt()   # Hintergrundarbeit auf der Grafikkarte raeumt
        if len(proben) > LANG_AB_SEK * 16000:
            return self._lang(proben, hinweise)
        # Kurze Zurufe: schnell. Ab ein paar Sekunden: gruendlich -- dort
        # steckt Diktat, und Diktat wiederholt sich ("Raum 3 haengt am
        # Strang 6, Raum 4 haengt am Strang 7 ...").
        gruendlich = len(proben) > GRUENDLICH_AB_SEK * 16000
        stuecke, _ = self.modell.transcribe(
            proben,
            language=config.SPRACHE,
            vad_filter=True,      # Stille am Rand wegschneiden
            condition_on_previous_text=False,
            hotwords=hinweise or config.HOTWORDS or None,
            **(GRUENDLICH if gruendlich else {"beam_size": 1}),
        )
        return " ".join(s.text.strip() for s in stuecke).strip()

    def _lang(self, proben: np.ndarray, hinweise: str | None) -> str:
        """Lange Aufnahmen in eigenen Stuecken an Sprechpausen.

        Gemessen am 08.12.2026 an einer 3-Minuten-Rede mit 22 Absaetzen:
        In einem Rutsch liess large-v3-turbo 11 Absaetze einfach weg
        (das Fenster springt ueber ganze Saetze), BatchedInferencePipeline
        noch 2. In Stuecken von hoechstens STUECK_SEK, geschnitten an
        Pausen, kamen alle 22 an, Wort fuer Wort (550 von 550).
        Preis: rund 15 s Whisper fuer 3 Minuten statt 11 s.
        """
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        rate = 16000
        rede = get_speech_timestamps(proben, VadOptions(min_silence_duration_ms=300))
        if not rede:
            return ""
        grenzen, a, e = [], None, None
        for r in rede:
            if a is None:
                a = r["start"]
            elif r["end"] - a > STUECK_SEK * rate:
                grenzen.append((a, e))
                a = r["start"]
            e = r["end"]
        grenzen.append((a, e))
        texte = []
        rand = rate // 10
        for a, e in grenzen:
            stueck = proben[max(0, a - rand):e + rand]
            # Ein einzelnes Sprechstueck ohne jede Pause, laenger als
            # das Fenster: dann eben in festen Happen, nichts verwerfen.
            for b in range(0, len(stueck), 28 * rate):
                teil, _ = self.modell.transcribe(
                    stueck[b:b + 28 * rate],
                    language=config.SPRACHE,
                    vad_filter=False,
                    condition_on_previous_text=False,
                    **GRUENDLICH,
                    hotwords=hinweise or config.HOTWORDS or None,
                )
                texte.append(" ".join(s.text.strip() for s in teil))
        return " ".join(t for t in texte if t).strip()

    def aus_datei(self, pfad, hinweise: str | None = None) -> str:
        """Eine Tondatei verschriften -- Sprachnachrichten von anderen.

        faster-whisper dekodiert selbst (ueber PyAV), es braucht also
        weder ffmpeg im Bild noch einen Umweg ueber ein numpy-Array.
        Damit versteht es auch das OGG/Opus, in dem Telegram
        Sprachnachrichten verschickt.

        Anders als hoeren() OHNE vad_filter: Der schneidet Stille am Rand
        weg, was bei einem kurzen Zuruf ans Mikrofon richtig ist. Eine
        fremde Sprachnachricht faengt aber oft mit einer Pause an, und
        wer erst nach zwei Sekunden loslegt, verliert damit sein erstes
        Wort.
        """
        vorrang.belegt()
        stuecke, _ = self.modell.transcribe(
            str(pfad),
            language=config.SPRACHE,
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
            hotwords=hinweise or config.HOTWORDS or None,
        )
        return " ".join(s.text.strip() for s in stuecke).strip()

    def aufwaermen(self) -> None:
        """Erster Durchlauf ist immer langsam. Den zahlen wir beim Start.

        Wichtig: ohne Stille-Filter und mit echtem Signal. Mit Stille davor
        verwirft der Filter alles, der Encoder laeuft nie -- das Aufwaermen
        meldet dann in Sekundenbruchteilen Erfolg und der erste richtige
        Zuruf zahlt trotzdem die vollen acht Sekunden CUDA-Aufbau.
        """
        rauschen = (
            np.random.default_rng(0).standard_normal(config.ABTASTRATE * 2) * 0.05
        ).astype("float32")
        stuecke, _ = self.modell.transcribe(
            rauschen,
            language=config.SPRACHE,
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
        )
        list(stuecke)  # der Generator rechnet erst beim Auslesen

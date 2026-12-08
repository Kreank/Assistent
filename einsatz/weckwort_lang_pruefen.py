#!/usr/bin/env python3
"""Freihaendig ("Hey Sarvis"): Kommt eine lange Rede vollstaendig an?

WARUM ES DAS GIBT

Sascha, 08.12.2026: "Muss genau so gut funktionieren, wie wenn ich eine
Sprachnachricht schicke! Auch das Reagieren auf Hey Sarvis sollte gut
laufen!"

Die Pruefung speist echte Sprache (Sarvis' eigene Stimme) Block fuer
Block in den ECHTEN Horcher (weckwort.Horcher._block, echter VAD, echtes
Whisper) und spielt dabei Sarvis' Verhalten nach: Nach dem Wecken denkt
er einige Sekunden, dann spricht er, dann ist das Nachhoerfenster offen.

Faelle:
  kalt     -- "Hey Sarvis, ..." aus dem Stand, ~45 s am Stueck
  fenster  -- im offenen Nachhoerfenster ~3,5 min am Stueck
  denken   -- Denkpause von 2 s mitten im Gedanken, weiterreden,
              waehrend Sarvis schon ueberlegt
  kurz     -- "Hey Sarvis, wie spaet ist es?" (darf nicht langsamer werden)
  laerm    -- Fremdrede ohne Weckwort darf NICHT wecken

    docker exec sarvis python einsatz/weckwort_lang_pruefen.py [fall ...]
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np

from sarvis import config, weckwort
from sarvis.mund import Mund
from sarvis.ohren import Ohren

RATE, BLOCK = weckwort.RATE, weckwort.BLOCK

SAETZE = [
    ("Keller", "Im Keller steht der alte Gaskessel, der muss im Frühjahr raus."),
    ("Hinterhaus", "Das erste Hinterhaus hat vier Geschosse mit je zwei Wohnungen."),
    ("Zuordnung", "Für das Strangschema brauche ich je Heizkörper die Zuordnung."),
    ("Wochenende", "Am Wochenende will ich mit den Kindern an den See fahren."),
    ("Schornsteinfeger", "Erinnere mich morgen früh an die Rechnung vom Schornsteinfeger."),
    ("Dachboden", "Auf dem Dachboden liegen noch die Kartons mit den Weihnachtssachen."),
    ("Zangen", "Mein Werkzeugkoffer ist zu schwer, ich sollte die doppelten Zangen aussortieren."),
    ("Treppenhaus", "Der Stromzähler im Treppenhaus ist schwer zugänglich."),
    ("Hausverwaltung", "Der Termin mit der Hausverwaltung ist am Donnerstag in der Kantstraße."),
    ("Kaffee", "Ich brauche neuen Kaffee, am besten die dunkle Röstung."),
    ("Steigleitung", "Die Steigleitung im dritten Aufgang ist aus Stahl und zugesetzt."),
    ("Rosen", "Im Garten müssen die Rosen zurückgeschnitten werden."),
    ("Winterreifen", "Das Auto braucht neue Winterreifen und einen Ölwechsel."),
    ("Thermostatköpfe", "Die Thermostatköpfe im zweiten Stock sind alle verkalkt."),
    ("Zitronenbaum", "Und ganz zum Schluss das Erkennungswort: Zitronenbaum."),
]

mund = Mund()
_cache = {}
def ton(text: str) -> np.ndarray:
    if text not in _cache:
        t, r = mund.sprechen(text)
        t = np.asarray(t, "float32")
        if np.abs(t).max() > 1.5:
            t = t / 32768.0
        n = int(len(t) * RATE / r)
        t = np.interp(np.linspace(0, len(t) - 1, n), np.arange(len(t)), t).astype("float32")
        laut = np.flatnonzero(np.abs(t) > 0.02 * np.abs(t).max())
        t = t[max(0, laut[0] - 400): laut[-1] + 400]
        _cache[text] = t / np.abs(t).max() * 0.3
    return _cache[text]

def still(sek):
    return (np.random.randn(int(sek * RATE)) * 0.0015).astype("float32")


class Sim:
    """Der Horcher plus ein nachgespieltes Sarvis drumherum."""
    def __init__(self, ohren, denken_s=4.0, reden_s=4.0):
        self.zurufe = []
        self.h = weckwort.Horcher(ohren, self._wecken, anzeige=None, horch=_Stumm())
        from openwakeword.vad import VAD
        self.h.vad = VAD()
        self.h._laeuft = True
        self.denken_s, self.reden_s = denken_s, reden_s
        self.uhr = 0.0           # Audio-Zeit in s
        self._plan = []          # (audiozeit, aktion)

    def _wecken(self, zuruf):
        self.zurufe.append((round(self.uhr, 1), zuruf))
        # So wie main.py: Laeuft noch ein Durchgang, wird er unterbrochen
        # (_unterbrechen -> horcher.spricht(None)). Dann denkt er, dann
        # spricht er, danach Fenster offen.
        if self._plan:
            self._plan = []
            self.h.spricht(None)
        t = self.uhr
        self._plan += [(t + self.denken_s, "spricht"),
                       (t + self.denken_s + self.reden_s, "fertig")]

    def speisen(self, audio: np.ndarray):
        for i in range(0, len(audio) - BLOCK + 1, BLOCK):
            self.uhr += BLOCK / RATE
            for t, was in [p for p in self._plan if p[0] <= self.uhr]:
                self._plan.remove((t, was))
                if was == "spricht":
                    self.h.spricht("Ich schau mal nach, einen Moment.")
                else:
                    self.h.spricht(None)
                    self.h.nachhoeren()
            if self.h.pausiert:
                continue
            self.h._block(audio[i:i + BLOCK])
            # Die Uhr des Horchers laeuft in Echtzeit; hier ist Audio
            # schneller als Echtzeit. Deshalb wird perf_counter fuer die
            # Pruefung durch die Audio-Uhr ersetzt (siehe unten).


class _Stumm:
    def schonen(self, an): pass
    def senden_pausieren(self, an): pass


# Audio-Uhr statt Wanduhr: Der Horcher misst Deckel und Fenster mit
# time.perf_counter(). Im Test kommt Audio schneller als Echtzeit --
# also bekommt er die Audio-Uhr der laufenden Simulation.
_sim_aktiv = None
_echt = time.perf_counter
weckwort.time = type("Uhr", (), {
    "perf_counter": staticmethod(lambda: _sim_aktiv.uhr + 1000.0 if _sim_aktiv else _echt()),
    "time": staticmethod(time.time), "sleep": staticmethod(time.sleep),
    "monotonic": staticmethod(time.monotonic)})


def rede(saetze, pause=0.5):
    teile = []
    for _, s in saetze:
        teile += [ton(s), still(pause)]
    return np.concatenate(teile)


def lauf(name, ohren, audio_teile, vorher=None):
    global _sim_aktiv
    sim = Sim(ohren)
    _sim_aktiv = sim
    if vorher:
        vorher(sim)
    for a in audio_teile:
        sim.speisen(a)
    sim.speisen(still(20))          # alles auslaufen lassen
    _sim_aktiv = None
    return sim


fehl = []
def pruef(name, ok, info=""):
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)
    if not ok:
        fehl.append(name)


def alles_da(zurufe, saetze):
    text = " ".join(z for _, z in zurufe).lower()
    return [k for k, _ in saetze if k.lower()[:6] not in text]


def main():
    faelle = sys.argv[1:] or ["kurz", "kalt", "direkt", "denken", "fenster", "laerm"]
    ohren = Ohren()
    hey = ton("Hey Sarvis,")

    if "kurz" in faelle:
        sim = lauf("kurz", ohren, [still(1), hey, still(0.3), ton("wie spät ist es?")])
        z = sim.zurufe
        pruef("kurz: 'Hey Sarvis, wie spaet ist es?' weckt genau einmal",
              len(z) == 1 and "spät" in z[0][1].lower(), str(z))

    if "kalt" in faelle:
        teil = SAETZE[:7]
        sim = lauf("kalt", ohren, [still(1), hey, still(0.3), rede(teil)])
        fehlt = alles_da(sim.zurufe, teil)
        pruef("kalt: 'Hey Sarvis' + ~45 s am Stueck, alles da", not fehlt,
              f"{len(sim.zurufe)} Zuruf(e), fehlend {fehlt}" if fehlt else f"{len(sim.zurufe)} Zuruf(e)")
        if fehlt:
            for t, z in sim.zurufe:
                print(f"    @{t}s: {z[:160]}")

    if "direkt" in faelle:
        teil = SAETZE[:7]
        sim = lauf("direkt", ohren, [still(1), np.concatenate([hey, ton(teil[0][1])]),
                                     still(0.5), rede(teil[1:])])
        fehlt = alles_da(sim.zurufe, teil)
        pruef("direkt: 'Hey Sarvis' ohne Pause + ~45 s am Stueck, alles da", not fehlt,
              f"{len(sim.zurufe)} Zuruf(e), fehlend {fehlt}" if fehlt else f"{len(sim.zurufe)} Zuruf(e)")
        if fehlt or len(sim.zurufe) > 1:
            for t, z in sim.zurufe:
                print(f"    @{t}s: {z[:160]}")

    if "denken" in faelle:
        a, b = SAETZE[:2], SAETZE[2:5]
        sim = lauf("denken", ohren, [still(1), hey, still(0.3), rede(a),
                                     still(2.0), rede(b)])
        fehlt = alles_da(sim.zurufe, a + b)
        pruef("denken: Denkpause 2 s, dann weiter -- alles da", not fehlt,
              f"fehlend {fehlt}" if fehlt else f"{len(sim.zurufe)} Zuruf(e)")
        if fehlt:
            for t, z in sim.zurufe:
                print(f"    @{t}s: {z[:160]}")

    if "fenster" in faelle:
        teil = SAETZE * 2
        sim = lauf("fenster", ohren, [still(0.5), rede(teil)],
                   vorher=lambda s: s.h.nachhoeren())
        dauer = sum(len(ton(x)) for _, x in teil) / RATE + 0.5 * len(teil)
        fehlt = alles_da(sim.zurufe, teil)
        pruef(f"fenster: {dauer:.0f} s am Stueck im offenen Fenster, alles da",
              not fehlt, f"fehlend {fehlt}" if fehlt else f"{len(sim.zurufe)} Zuruf(e)")

    if "laerm" in faelle:
        sim = lauf("laerm", ohren, [still(1), rede(SAETZE[3:9], pause=0.3)])
        pruef("laerm: Rede ohne Weckwort weckt nicht", not sim.zurufe, str(sim.zurufe)[:200])

    print("ALLES OK" if not fehl else f"{len(fehl)} FEHLER: {fehl}")
    return 1 if fehl else 0


if __name__ == "__main__":
    sys.exit(main())

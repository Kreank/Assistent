#!/usr/bin/env python3
"""Verschluckt Whisper Woerter? Mit und ohne Namens-Hinweis.

Am 08.12.2026 gemessen: Der Hotword-Hinweis "Sarvis" liess large-v3-turbo
ganze Saetze ueberspringen. Seitdem: kein Hinweis fuer Sprachnachrichten,
beim Weckwort ein zweiter Durchgang ohne Hinweis (weckwort.py).

Diese Pruefung baut eine Rede aus Sarvis' eigener Stimme ("Hey Sarvis"
+ zehn Absaetze) und prueft:
  - Ohren.hoeren() ohne Hinweis: alle Absaetze da
  - Weckwort._inhalt_ohne_hinweis(): der Zuruf enthaelt alle Absaetze

    docker exec sarvis python einsatz/whisper_hinweis_pruefen.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
from sarvis import config
from sarvis.mund import Mund
from sarvis.ohren import Ohren
from sarvis import weckwort

fehl = []
def pruef(name, ok, info=""):
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)
    if not ok: fehl.append(name)

m = Mund()
def ton(s):
    t, r = m.sprechen(s); t = np.asarray(t, "float32")
    if np.abs(t).max() > 1.5: t = t / 32768.0
    n = int(len(t) * 16000 / r)
    return np.interp(np.linspace(0, len(t) - 1, n), np.arange(len(t)), t).astype("float32")

stille = np.zeros(6400, "float32")
saetze = [f"Punkt {i}: der Heizkörper im Raum {i} hängt am Strang {i+3}, bitte notieren." for i in range(1, 11)]
rede = np.concatenate(sum([[ton(s), stille] for s in saetze], []))
o = Ohren()

t = o.hoeren(rede)
n = sum(f"strang {i+3}" in t.lower() for i in range(1, 11))
pruef("Sprachnachricht ohne Hinweis vollstaendig", n >= 10, f"{n}/10, {len(rede)/16000:.0f}s")
if n < 10: print("  WORTLAUT:", t)

ruf = np.concatenate([ton("Hey Sarvis,"), stille, rede])
text1 = o.hoeren(ruf, hinweise="Hey Sarvis")
zuruf = weckwort.erkennen(text1)
pruef("Weckwort mit Hinweis erkannt", zuruf is not None, repr(text1[:50]))
if zuruf is not None:
    w = weckwort.Horcher.__new__(weckwort.Horcher); w.ohren = o
    _, z2 = w._hoeren_erkennen(ruf, False)
    n1 = sum(f"strang {i+3}" in zuruf.lower() for i in range(1, 11))
    n2 = sum(f"strang {i+3}" in z2.lower() for i in range(1, 11))
    pruef("Weckwort-Zuruf nach zweitem Durchgang vollstaendig", n2 >= 10,
          f"erster Durchgang {n1}/10, zweiter {n2}/10")
print("ALLES OK" if not fehl else f"{len(fehl)} FEHLER")
sys.exit(1 if fehl else 0)

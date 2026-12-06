"""Vorrang auf der Grafikkarte: Wann hat Sarvis sie zuletzt gebraucht?

Seit 06.12.2026 (Fahrplan Etappe 10, Fotos). Hintergrundarbeit auf der
Grafikkarte -- heute nur die Bildbeschreibung der Fotos (sarvis/fotos.py)
-- darf nur laufen, wenn Sarvis sie nicht braucht. Sarvis braucht sie,
sobald jemand spricht: Whisper (immer geladen, ~1,3 GB) verschriftet, und
die Antwort soll so schnell kommen wie ohne Hintergrundarbeit.

Zwei Stellen melden "belegt":

    ohren.Ohren.hoeren / aus_datei   jedes Mal, bevor Whisper rechnet --
                                     also auch beim Weckwort im Dauerstrom
    anzeige.Anzeige.zustand          jeder Gespraechszustand ausser "ruhig"
                                     (hoert, denkt, spricht, fragt)

Das kostet je Meldung eine Zeitstempel-Zuweisung und ein Event.set() --
nichts, worauf das Gespraech wartet. Wer Hintergrundarbeit macht, prueft
seit_belegt() vor jedem Haeppchen und horcht waehrenddessen auf
stopp_signal(): Ist es gesetzt, bricht er die laufende Anfrage ab und
gibt die Grafikkarte frei. Danach setzt er es selbst zurueck.
"""
from __future__ import annotations

import threading
import time

_zuletzt = time.monotonic()      # beim Start: gerade erst belegt gewesen
_stopp = threading.Event()


def belegt() -> None:
    """Sarvis braucht die Grafikkarte -- jetzt. Hintergrundarbeit raeumt."""
    global _zuletzt
    _zuletzt = time.monotonic()
    _stopp.set()


def seit_belegt() -> float:
    """Sekunden seit der letzten Meldung."""
    return time.monotonic() - _zuletzt


def stopp_signal() -> threading.Event:
    return _stopp

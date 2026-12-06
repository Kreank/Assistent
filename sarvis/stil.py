"""Der gemeinsame Glas-Stil für alles, was Sarvis als HTML ausliefert.

Quelle der Wahrheit ist einsatz/stil/glas.css (Regeln: GLAS.md). Sie wird
hier ZUR LAUFZEIT gelesen und nicht kopiert: Ändert sich dort eine Farbe,
trägt der nächste Bericht sie schon – und dank auffrischen() auch jeder
ältere, sobald er über /blatt/ geholt wird.

Darüber liegt der Eigenanteil der Blätter (sarvis/blatt.css): Kennzahlen,
Tabellen, Diagramme, Druckstil. glas.css selbst wird hier nie verändert.

Warum eingebettet und nicht per <link>: Ein Blatt läuft in einer
sandbox-CSP ohne eigenen Ursprung (netz/blaetter.KOEPFE) – erlaubt ist nur
Stil IM Dokument. Und ein PDF/Vorschaubild entsteht aus einer file://-Datei
in einem Chrome ohne Netz.
"""
import logging
import re
import threading
from pathlib import Path

log = logging.getLogger("sarvis.stil")

_WURZEL = Path(__file__).resolve().parent.parent
GLAS_CSS = _WURZEL / "einsatz" / "stil" / "glas.css"
BLATT_CSS = Path(__file__).resolve().parent / "blatt.css"

# Falls glas.css einmal nicht lesbar ist (Pfad verschoben, Platte voll):
# lieber ein schlichtes dunkles Blatt als ein ungestaltetes. Nur die Token,
# die blatt.css braucht – die Werte entsprechen glas.css vom 06.12.2026.
_NOTFALL = """:root{color-scheme:dark;--grund:#111315;--glas:rgba(255,255,255,.065);
--glas-hoch:rgba(255,255,255,.1);--glas-tief:rgba(0,0,0,.22);
--glas-rand:rgba(255,255,255,.13);--glas-licht:rgba(255,255,255,.24);
--text:#e3e4e6;--text-2:#bfc8cb;--text-3:#899295;--akzent:#7fd9f0;
--akzent-glas:rgba(127,217,240,.14);--gut:#8fd9aa;--warn:#ffc27a;--fehler:#ffb4ab;
--reihe-1:#7fd9f0;--reihe-2:#a7b4ff;--reihe-3:#8fd9aa;--reihe-4:#ffc27a;
--rund-s:12px;--rund-m:16px;--rund-l:22px;--rund-voll:999px;
--schrift:system-ui,Roboto,Arial,sans-serif;--schrift-titel:var(--schrift);
--schrift-mono:ui-monospace,monospace}
body.glas{margin:0;background:var(--grund);color:var(--text);
font:400 16px/1.55 var(--schrift)}"""

_cache: dict = {}
_sperre = threading.Lock()


def _lesen(pfad: Path) -> str | None:
    """Datei lesen, solange sie sich nicht ändert, aus dem Speicher."""
    try:
        stempel = pfad.stat().st_mtime_ns
    except OSError:
        return None
    with _sperre:
        alt = _cache.get(pfad)
        if alt and alt[0] == stempel:
            return alt[1]
    try:
        text = pfad.read_text(encoding="utf-8")
    except OSError:
        return None
    with _sperre:
        _cache[pfad] = (stempel, text)
    return text


def blatt_stil() -> str:
    """glas.css + Eigenanteil der Blätter, fertig zum Einbetten."""
    glas = _lesen(GLAS_CSS)
    if glas is None:
        log.warning("glas.css nicht lesbar (%s) – Notfallstil.", GLAS_CSS)
        glas = _NOTFALL
    eigen = _lesen(BLATT_CSS) or ""
    # "</" darf in einem <style>-Block nicht vorkommen; in CSS braucht es
    # niemand, also sicherheitshalber entschärfen.
    return (glas + "\n" + eigen).replace("</", "<\\/")


# --- Auffrischen beim Ausliefern -------------------------------------------
#
# Ein Bericht wird einmal gebaut und liegt dann bis zu 30 Tage in der
# Ablage. Damit auch er den aktuellen Stil trägt, tauscht die Auslieferung
# den Stilblock im KOPF aus – nur dort: Der Kopf stammt immer von
# bericht.seite_bauen (der Rumpf vom Modell kommt erst nach </head>, und
# _rumpf_richten schneidet einen fremden <head> heraus).

_STILBLOCK = re.compile(r"<style\b[^>]*>.*?</style>", re.DOTALL | re.IGNORECASE)
_HTML_AUF = re.compile(r"<html\b([^>]*)>", re.IGNORECASE)
_BODY_AUF = re.compile(r"<body\b([^>]*)>", re.IGNORECASE)
THEMEN = ("hell", "dunkel")


def ist_sarvis_seite(html: str) -> bool:
    kopf = html[: html.find("</head>")] if "</head>" in html else ""
    return 'http-equiv="Content-Security-Policy"' in kopf and "<style" in kopf


def auffrischen(html: str, thema: str = "") -> str:
    """Stil im Kopf erneuern, Glas-Klassen setzen, Thema erzwingen.

    Gibt das Dokument unverändert zurück, wenn es keine Sarvis-Seite ist.
    """
    ende = html.find("</head>")
    if ende < 0 or not ist_sarvis_seite(html):
        return html
    kopf, rest = html[:ende], html[ende:]
    neu = '<style id="sarvis-glas">\n' + blatt_stil() + "\n</style>"
    kopf, anzahl = _STILBLOCK.subn(lambda _t: neu, kopf, count=1)
    if not anzahl:
        return html
    if thema in THEMEN:
        def html_tag(t):
            attr = re.sub(r'\sdata-thema="[^"]*"', "", t.group(1))
            return f'<html{attr} data-thema="{thema}">'
        kopf = _HTML_AUF.sub(html_tag, kopf, count=1)
    # Ältere Seiten (vor dem Glas-Stil) haben einen nackten <body>.
    treffer = _BODY_AUF.search(rest)
    if treffer and "glas" not in treffer.group(1):
        rest = (rest[:treffer.start()] + '<body class="glas glas-seite">'
                + rest[treffer.end():])
    return kopf + rest

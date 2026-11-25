"""Die Werkbank -- Blaetter, in denen Code laufen darf. Aber nur unserer.

Ein gewoehnliches Blatt (netz/blaetter.py, Sorte "html") ist tot: Der
Rahmen in der Oberflaeche hat kein allow-scripts, die CSP sagt
script-src 'none'. Das ist richtig so, denn der Inhalt ist
Modellausgabe -- und das Modell hat vorher fremde Seiten gelesen.

Manches geht ohne Skripte aber nicht: Folien, die man durchblaettert,
ein Diagramm, das beim Antippen den Wert zeigt, eine Tabelle, die man
bearbeitet, ein Whiteboard. Dafuer gibt es diese Werkbank. Sie ist
EIN Weg fuer alles davon, kein Sonderweg je Funktion (Saschas Vorgabe
vom 25.11.2026: kein Flickenteppich).

DIE DREI RIEGEL, UND WARUM ES DREI SIND

1. Nur unser Code laeuft. Jeder Baustein ist eine feste Datei in diesem
   Ordner (folien.js, ...). Ihr sha256 steht in der CSP (script-src
   'sha256-...'), und NICHTS sonst darf laufen -- kein Inline-Skript aus
   Modellausgabe, kein onclick=, kein javascript:-Link, keine fremde
   Bibliothek. Das Modell liefert DATEN, nie Code: Text wird hier
   escaped, Strukturdaten gehen als JSON-Datenblock mit
   (<script type="application/json"> wird nie ausgefuehrt).

2. Ein eigener, leerer Ursprung. Die CSP beginnt mit "sandbox
   allow-scripts" OHNE allow-same-origin -- im Rahmen UND wenn jemand
   die Adresse direkt im Browser aufmacht. Selbst wenn Riegel 1 einmal
   bricht, kommt das Skript nicht an localStorage (Geraeteschluessel),
   nicht an Cookies und nicht an window.parent.

3. Kein Netz. connect-src 'none', img-src nur data:/blob:, keine
   Formulare. Ein Baustein kann nichts nachladen und nichts wegschicken.
   Alles, was eine Werkbank-Seite braucht, steht in ihr selbst -- sie
   funktioniert auch ohne WLAN und verraet niemandem, wann sie offen ist.

Und ohne Skripte (alte App, Druck, Vorschaubild) muss jede Seite
trotzdem LESBAR sein: Die Bausteine verbessern eine fertige Seite, sie
bauen sie nicht erst. Folien stehen dann untereinander.

EINEN NEUEN BAUSTEIN ANLEGEN

    sarvis/werk/<name>.js   das Verhalten (nur addEventListener, kein
                            eval, kein innerHTML mit Daten)
    sarvis/werk/<name>.css  das Aussehen (optional)

Mehr nicht: Hash und CSP rechnet dieses Modul beim Import selbst. Die
Seite baut seite(); der Aufrufer liefert nur Koerper und Daten.
"""
import base64
import hashlib
import json
from html import escape
from pathlib import Path

ORDNER = Path(__file__).resolve().parent

# Gemeinsamer Unterbau, den JEDE Werkbank-Seite bekommt (Farben, Thema,
# Schrift). Bausteine bauen darauf auf, statt jeder sein eigenes
# Farbschema mitzubringen.
GRUND = "grund"


def _lesen(name: str, endung: str) -> str:
    datei = ORDNER / f"{name}{endung}"
    try:
        return datei.read_text(encoding="utf-8")
    except OSError:
        return ""


def _bausteine() -> dict:
    """Alle Bausteine dieses Ordners: name -> (js, css)."""
    alle = {}
    # Die Leitung (_leitung.js) steht vor jedem Baustein: Jeder kann
    # Sarvis melden, was der Nutzer tut, und Befehle empfangen. Dateien
    # mit "_" vorn sind Teile, keine Bausteine.
    leitung = _lesen("_leitung", ".js")
    for js in sorted(ORDNER.glob("*.js")):
        if js.name.startswith("_"):
            continue
        code = leitung + "\n" + js.read_text(encoding="utf-8")
        # Ein "</script" im Baustein beendete den Block vorzeitig; der
        # Rest stuende als Text auf der Seite und der Hash passte nicht
        # mehr. Lieber beim Start laut scheitern.
        if "</script" in code.lower():
            raise ValueError(f"{js.name} enthaelt '</script' -- nicht erlaubt.")
        alle[js.stem] = (code, _lesen(js.stem, ".css"))
    return alle


BAUSTEINE = _bausteine()


def _hash(code: str) -> str:
    roh = hashlib.sha256(code.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(roh).decode("ascii") + "'"


# Alle zugelassenen Skripte. Eine Seite darf jeden davon enthalten --
# die Liste ist kurz, und eine Seite, die einen Baustein nicht laedt,
# fuehrt ihn auch nicht aus.
HASHES = sorted(_hash(js) for js, _ in BAUSTEINE.values())

_REGELN = (
    "default-src 'none'; "
    f"script-src {' '.join(HASHES) or chr(39) + 'none' + chr(39)}; "
    "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
    "media-src data: blob:; connect-src 'none'; worker-src 'none'; "
    "object-src 'none'; form-action 'none'; base-uri 'none'"
)

# Fuer den HTTP-Kopf (netz/blaetter.py). sandbox und frame-ancestors
# gehen NUR im Kopf, nicht im <meta> -- deshalb zwei Fassungen.
CSP_KOPF = ("sandbox allow-scripts allow-popups "
            "allow-popups-to-escape-sandbox; " + _REGELN
            + "; frame-ancestors 'self'")
CSP_META = _REGELN


def json_block(daten, kennung: str = "werk-daten") -> str:
    """Daten fuer einen Baustein -- als Datenblock, nicht als Skript.

    "<" wird zu \\u003c: Sonst beendet ein "</script>" im Text den Block,
    und alles danach waere HTML, das der Browser auswertet.
    """
    roh = json.dumps(daten, ensure_ascii=False, separators=(",", ":"))
    roh = (roh.replace("<", "\\u003c").replace(">", "\\u003e")
           .replace("&", "\\u0026"))
    return (f'<script type="application/json" id="{escape(kennung)}">'
            + roh + "</script>")


def seite(titel: str, baustein: str, koerper: str, daten=None,
          thema: str = "dunkel", klasse: str = "") -> str:
    """Eine vollstaendige Werkbank-Seite.

    koerper   fertiges, bereits ESCAPTES HTML vom Aufrufer (Python baut
              es, nicht das Modell) -- muss ohne Skript lesbar sein
    daten     optional, geht als JSON-Datenblock mit
    """
    if baustein not in BAUSTEINE:
        raise ValueError(f"Unbekannter Baustein: {baustein!r}")
    grund_css = _lesen(GRUND, ".css")
    js, css = BAUSTEINE[baustein]
    thema = "hell" if thema == "hell" else "dunkel"
    teile = [
        "<!DOCTYPE html>\n<html lang=\"de\">\n<head>\n",
        '<meta charset="utf-8">\n',
        '<meta name="viewport" content="width=device-width, '
        'initial-scale=1">\n',
        f'<meta http-equiv="Content-Security-Policy" content="{CSP_META}">\n',
        '<meta name="referrer" content="no-referrer">\n',
        f"<title>{escape(str(titel))}</title>\n",
        "<style>\n", grund_css, "\n", css, "\n</style>\n",
        "</head>\n",
        f'<body class="werk thema-{thema} {escape(klasse)}" '
        f'data-baustein="{escape(baustein)}">\n',
        koerper, "\n",
    ]
    if daten is not None:
        teile.append(json_block(daten) + "\n")
    # Das Skript wortgleich aus der Datei -- jede Abweichung, auch ein
    # Zeilenumbruch, aendert den Hash, und dann laeuft es nicht.
    teile += ["<script>", js, "</script>\n", "</body>\n</html>\n"]
    return "".join(teile)

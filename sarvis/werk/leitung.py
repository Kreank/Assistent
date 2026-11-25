"""Die Leitung, Serverseite: Was der Nutzer gerade in einem Werkbank-Blatt tut.

Der Baustein meldet seinen Stand an die Oberflaeche (werk/_leitung.js),
die Oberflaeche schickt ihn als "werk_stand" ueber den Draht, und hier
liegt er, bis Sarvis nachsieht (werkzeug werk_ansehen). Umgekehrt geht
ein Befehl als "werk" ueber den Draht hinein (anzeige.werk).

NUR IM SPEICHER. Der Stand ist ein Augenblick -- welche Folie offen ist,
was gerade auf dem Whiteboard steht. Was bleiben soll, speichert der
jeweilige Baustein selbst ab (spaeter: Whiteboard als Datei).

Was hier ankommt, kommt aus dem Browser des Nutzers und ist damit
FREMDE EINGABE: Es geht zwar nur ueber den angemeldeten Draht, aber der
Inhalt stammt aus einem Blatt, das aus Modellausgabe gebaut wurde. Er
wird gedeckelt und Sarvis als Daten gezeigt, nie als Anweisung.
"""
import json
import threading
import time

# Wie gross ein Stand hoechstens sein darf. Ein Whiteboard mit ein paar
# hundert Strichen passt rein; ein Stand von Megabytes waere ein Fehler
# im Baustein oder ein Angriff, und beides soll nicht im Speicher landen.
STAND_MAX = 256 * 1024

# Wie viele Blaetter wir uns merken. Offen ist meist eins.
BLAETTER_MAX = 20

_sperre = threading.Lock()
_staende: dict[str, dict] = {}


def melden(kennung: str, daten, geraet: str = "") -> bool:
    """Einen Stand annehmen. False, wenn er nicht taugt."""
    kennung = str(kennung or "")[:64]
    if not kennung or not isinstance(daten, dict):
        return False
    try:
        roh = json.dumps(daten, ensure_ascii=False)
    except (TypeError, ValueError):
        return False
    if len(roh) > STAND_MAX:
        return False
    with _sperre:
        _staende[kennung] = {"daten": daten, "zeit": time.time(),
                             "geraet": str(geraet or "")}
        if len(_staende) > BLAETTER_MAX:
            aeltester = min(_staende, key=lambda k: _staende[k]["zeit"])
            _staende.pop(aeltester, None)
    return True


def stand(kennung: str = "") -> tuple[str, dict] | None:
    """(kennung, eintrag) -- fuer eine Kennung oder den juengsten Stand."""
    with _sperre:
        if kennung:
            e = _staende.get(kennung)
            return (kennung, dict(e)) if e else None
        if not _staende:
            return None
        k = max(_staende, key=lambda k: _staende[k]["zeit"])
        return k, dict(_staende[k])

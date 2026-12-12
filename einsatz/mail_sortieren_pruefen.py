"""Prueft: getipptes Ja wirkt sofort, Sortieren fragt nicht, Hinausgehendes schon.

Anlass (Sascha, 12.12.2026): 20 Einzelfragen beim Aufraeumen des Postfachs,
und ein getipptes Ja wirkte erst, wenn die Frage zu Ende gesprochen war.

    docker compose exec -T sarvis python einsatz/mail_sortieren_pruefen.py

Fasst kein Postfach an: Netz und Stimme sind ersetzt, der Ablauf der
Rueckfrage, der Lautsprecher und die Erlaubnispruefung sind die echten.
"""
import asyncio
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sarvis import config, main  # noqa: E402
from sarvis.netz.klang_netz import NetzLautsprecher  # noqa: E402

fehler = 0


def pruef(was, gut, mehr=""):
    global fehler
    fehler += not gut
    print(f"{'ok  ' if gut else 'ROT '} {was} {mehr}")


class Traeger:
    def __init__(self):
        self.toene, self.stopp_bei = [], None

    def senden_gezielt(self, ziel, m):
        self.toene.append(time.monotonic())

    def senden(self, m):
        self.stopp_bei = time.monotonic()


class Mund:
    """8 s Ton in Stuecken zu 0,24 s, gerechnet im Tempo von Pocket."""
    def sprechen_strom(self, text):
        for _ in range(33):
            time.sleep(0.24 * 0.86)
            yield np.zeros(5760, dtype="float32"), 24000, False
        yield np.zeros(0, dtype="float32"), 24000, True


async def ja_test():
    s = main.Sarvis.__new__(main.Sarvis)
    t = Traeger()
    s.schleife = asyncio.get_running_loop()
    s.lautsprecher, s.mund = NetzLautsprecher(t), Mund()
    s.horcher, s.anzeige, s.freigaben = MagicMock(), MagicMock(), MagicMock()
    s.freigaben.erlaubt.return_value = False
    s._frage_sperre, s.antwort = None, None
    s._abgelehnt, s._zugestimmt, s._ja_folge = {}, {}, {}
    s._eintragen = lambda *a, **k: None
    s._aendern = lambda *a, **k: None
    frage = asyncio.create_task(s.nachfragen(
        "outlook_mail_senden", {"an": "a@example.org", "text": "Hallo"}))
    await asyncio.sleep(1.5)
    los = time.monotonic()
    s._antwort_geben("Ja")
    entscheidung, _ = await frage
    dauer = time.monotonic() - los
    pruef("Ja nach 1,5 s Vorlesen gilt sofort", entscheidung == "ja" and dauer < 1,
          f"({dauer:.2f} s)")
    await asyncio.sleep(1)
    spaet = [x for x in t.toene if x > t.stopp_bei + 0.02]
    pruef("danach kommt kein Ton mehr", not spaet, f"({len(spaet)} Stücke)")


async def stufen_test():
    from claude_agent_sdk import PermissionResultAllow
    from sarvis.hirn import Hirn
    gefragt = []

    async def nachfragen(kurz, e):
        gefragt.append(kurz)
        return "nein", "nein"
    h = Hirn.__new__(Hirn)
    h.freigaben, h.nachfragen, h.aufgabe_erlaubt = None, nachfragen, []
    M = "outlook_mail_verschieben"

    def weg(z):
        return {"schritte": [{"wohin": "archiv", "nummern": [1]},
                             {"wohin": z, "nummern": [2, 3]}]}
    faelle = [  # Werkzeug, Eingabe, allein?, darf es?, wird gefragt?
        (M, weg("papierkorb"), False, True, False),
        ("mail_verschieben", {"suche": "x", "wohin": "papierkorb"}, False, True, False),
        ("mail_einsortieren", {"suche": "x", "label": "Archiv"}, False, True, False),
        ("outlook_mails_nach_gmail", {"nummern": [1]}, False, True, False),
        ("termin_anlegen", {"titel": "x"}, False, True, False),
        ("outlook_mail_senden", {"an": "a@b.de", "text": "x"}, False, False, True),
        ("mail_senden", {"an": "a@b.de", "text": "x"}, False, False, True),
        ("outlook_termin_loeschen", {"nummer": 1}, False, False, True),
        ("drive_teilen", {"datei": "x"}, False, False, True),
        ("mail_einsortieren", {"suche": "x", "label": "Werbung"}, True, True, False),
        (M, weg("posteingang"), True, True, False),
        (M, weg("papierkorb"), True, False, False),
        (M, weg(" Papierkorb"), True, False, False),
        (M, {}, True, False, False),
        ("mail_verschieben", {"suche": "x", "wohin": "papierkorb"}, True, False, False),
        ("termin_anlegen", {"titel": "x"}, True, False, False),
        ("mail_senden", {"an": "a@b.de", "text": "x"}, True, False, False),
    ]
    for name, e, allein, darf, fragt in faelle:
        gefragt.clear()
        h.unbeaufsichtigt = allein
        r = await h._darf_ich("mcp__sarvis__" + name, e, NS())
        pruef(f"{name}{' (geplant)' if allein else ''}",
              isinstance(r, PermissionResultAllow) == darf and bool(gefragt) == fragt,
              "läuft" if darf else ("fragt" if fragt else "nein"))


async def outlook_test():
    from sarvis.werkzeuge import microsoft as ms
    rufe = []

    async def graph(methode, pfad, **k):
        rufe.append((pfad, k.get("json_daten")))
        if "/b/" in pfad:
            raise RuntimeError("Microsoft sagt 429")
        return {"id": pfad.split("/")[3] + "-neu"}
    ms._graph = graph
    ms._mails[:] = [{"id": i, "subject": i} for i in "abc"]
    w = next(x for x in ms.werkzeuge() if x.name == "outlook_mail_verschieben").handler
    r = await w({"schritte": [{"wohin": "papierkorb", "nummern": [1, 9]}]})
    pruef("unbekannte Nummer: nichts angefasst", r.get("is_error") and not rufe)
    r = await w({"schritte": [{"wohin": "papierkorb", "nummern": [1, 1]}]})
    pruef("doppelte Nummer: nichts angefasst", r.get("is_error") and not rufe)
    r = await w({"schritte": [{"wohin": "papierkorb", "nummern": [1, 2]},
                              {"wohin": "archiv", "nummern": [3]}]})
    text = r["content"][0]["text"]
    pruef("ein Fehler hält die anderen nicht auf, wird aber genannt",
          len(rufe) == 3 and "NICHT verschoben" in text and "1 nach archiv" in text)
    pruef("neue Kennung gemerkt (Rückholen geht)",
          [m["id"] for m in ms._mails] == ["a-neu", "b", "c-neu"])


async def alles():
    await ja_test()
    if "umkehrbar" in config.WERKZEUG_STUFEN.values():
        await stufen_test()
        await outlook_test()

asyncio.run(alles())
print(f"\n{fehler} Fehler.")
sys.exit(1 if fehler else 0)

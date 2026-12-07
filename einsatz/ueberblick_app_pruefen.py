"""Pruefung: Der Ueberblick ist fuer die App auf ALLEN Wegen erkennbar (07.12.2026).

Wunsch der App (ANTWORT-APP-STAND-2026-12-06.md, Frage 1): Auch der Ueberblick
auf Zuruf (ausliefern(buehne=True)) traegt die Kennzeichnung -- im
Verlaufseintrag (daten.art), in der blatt-Nachricht und in /ablage/oeffnen.

Laeuft gegen eine Wegwerf-Ablage, nichts landet in Saschas Verlauf:

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \\
        python einsatz/ueberblick_app_pruefen.py
"""
import asyncio
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp(prefix="ueberblick-app-"))

from sarvis import anzeige, gespraeche                     # noqa: E402
from sarvis.werkzeuge import ueberblick as ub              # noqa: E402

ergebnisse = []


def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(f"{'OK  ' if ok else 'FEHL'} {name}" + (f"  -> {info}" if info else ""))


class Traeger:
    def __init__(self):
        self.gesendet = []

    def senden(self, felder):
        self.gesendet.append(dict(felder))


async def main():
    # Wegwerf-Ablage: Datei, Zustand und Gespraeche nur im TMP-Ordner
    datei = TMP / "morgen-ueberblick.html"
    ub.ZUSTAND = TMP / "zustand.json"
    gespraeche.DATEI = TMP / "gespraeche.db"
    gespraeche.oeffnen()

    def schreiben(ue):
        datei.write_text(ue.html, encoding="utf-8")
        return datei, "kennungTEST123", {"mime": "text/html"}
    ub._datei_schreiben = schreiben

    traeger = Traeger()
    sicht = anzeige.Anzeige(traeger=traeger)
    anzeige.setzen(sicht)
    eintraege = []
    anzeige.mitschreiben(lambda art, f: eintraege.append((art, dict(f))))

    ue = ub.Ueberblick(art="morgens", tag=date.today(), titel="Dein Morgen-Überblick",
                       untertitel="", html="<p>Test</p>", sprechtext="Guten Morgen, Test.",
                       push_titel="", push_text="", abschnitte=[], messung=[])
    await ub.ausliefern(ue, buehne=True, benachrichtigen=False)

    blatt = [g for g in traeger.gesendet if g.get("art") == "blatt"]
    pruef("blatt-Nachricht ging raus", len(blatt) == 1, str(traeger.gesendet)[:200])
    b = blatt[0] if blatt else {}
    pruef("blatt-Nachricht: art bleibt 'blatt' (Nachrichtenart)", b.get("art") == "blatt")
    pruef("blatt-Nachricht: ueberblick = morgens", b.get("ueberblick") == "morgens", str(b))
    pruef("blatt-Nachricht: sprechtext dabei", b.get("sprechtext") == "Guten Morgen, Test.")
    pruef("Verlaufseintrag geschrieben", len(eintraege) == 1 and eintraege[0][0] == "blatt")
    d = eintraege[0][1] if eintraege else {}
    pruef("Verlaufseintrag: daten.art = ueberblick", d.get("art") == "ueberblick", str(d)[:200])
    pruef("Verlaufseintrag: ueberblick + sprechtext",
          d.get("ueberblick") == "morgens" and d.get("sprechtext") == "Guten Morgen, Test.")
    pruef("Verlaufseintrag: Blattfelder unveraendert",
          d.get("kennung") == "kennungTEST123" and d.get("sorte") == "html" and d.get("mime") == "text/html")

    # Gewoehnliches Blatt: keine Kennzeichen
    traeger.gesendet.clear()
    eintraege.clear()
    sicht.blatt("andere", sorte="markdown", titel="Notiz", inhalt="x")
    pruef("Normales Blatt ohne Kennzeichen",
          "ueberblick" not in traeger.gesendet[0] and "art" not in eintraege[0][1]
          and "sprechtext" not in eintraege[0][1])

    # --- POST /ablage/oeffnen: auch aus der Ablage als Ueberblick erkennbar --------
    from aiohttp import ClientSession
    from aiohttp.test_utils import TestServer
    from sarvis.netz import begleiter, blaetter, geraete, server
    blaetter.VERZEICHNIS = TMP / "blaetter.json"
    begleiter.auffrischen = lambda k: {"mime": "text/html"}   # kein Chrome im Test
    geraete.pruefen = lambda s: "Testhandy" if s == "probe" else None
    faden = gespraeche.aktiv()
    for name, daten in (("ue", {"kennung": "", "sorte": "html", "art": "ueberblick",
                                 "ueberblick": "abends", "sprechtext": "Morgen wird ruhig."}),
                        ("anders", {"kennung": "", "sorte": "html"})):
        f = TMP / f"{name}.html"
        f.write_text("<p>x</p>", encoding="utf-8")
        k = blaetter.hinlegen(f, "html", name)
        daten["kennung"] = k
        e = gespraeche.eintragen(faden, "sarvis", "blatt", name, daten, "")
        gespraeche.ablegen(k, "html", name, pfad=str(f), bytes_=8, typ="html",
                           faden_id=faden, eintrag=e["id"])
        daten["_k"] = k
        if name == "ue":
            k_ue = k
        else:
            k_anders = k
    ts = TestServer(server.Endpunkt().anwendung(None))
    await ts.start_server()
    async with ClientSession() as s:
        url = f"http://127.0.0.1:{ts.port}/ablage/oeffnen"
        kopf = {"X-Sarvis-Schluessel": "probe"}
        async with s.post(url, headers=kopf, json={"schluessel": k_ue}) as r:
            a = await r.json()
        pruef("/ablage/oeffnen Ueberblick: art, ueberblick, sprechtext",
              r.status == 200 and a.get("art") == "ueberblick" and a.get("ueberblick") == "abends"
              and a.get("sprechtext") == "Morgen wird ruhig." and a.get("sorte") == "html", str(a))
        async with s.post(url, headers=kopf, json={"schluessel": k_anders}) as r:
            a = await r.json()
        pruef("/ablage/oeffnen anderes Blatt: ohne Kennzeichen",
              r.status == 200 and "art" not in a and "sprechtext" not in a, str(a))
    await ts.close()

    ok = sum(1 for _, g in ergebnisse if g)
    print(f"\n{ok} von {len(ergebnisse)} bestanden.")
    return ok == len(ergebnisse)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(main()) else 1)

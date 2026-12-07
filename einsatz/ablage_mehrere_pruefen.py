"""Pruefung: Mehrfachauswahl /ablage/mehrere (07.12.2026). Wegwerf-Datenbank.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \\
        python einsatz/ablage_mehrere_pruefen.py
"""
import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiohttp import ClientSession                         # noqa: E402
from aiohttp.test_utils import TestServer                 # noqa: E402

from sarvis import ablage, gespraeche                     # noqa: E402
from sarvis import anzeige as anzeige_modul               # noqa: E402
from sarvis.netz import geraete, server                   # noqa: E402
from sarvis.netz.traeger import NetzTraeger               # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="ablage-mehrere-"))
gespraeche.DATEI = TMP / "gespraeche.db"
SCHLUESSEL = "probe-mehrere"
geraete.pruefen = lambda s: "Testhandy" if s == SCHLUESSEL else None
ergebnisse = []


def pruef(name, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"{'OK  ' if ok else 'FEHL'} {name}" + (f"  -> {info}" if info else ""))


async def main():
    gespraeche.oeffnen()
    traeger = NetzTraeger(asyncio.get_running_loop())
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    meldungen = []
    alt = anzeige_modul.Anzeige.ablage_geaendert
    anzeige_modul.Anzeige.ablage_geaendert = lambda self: meldungen.append(1)
    ts = TestServer(server.Endpunkt().anwendung(traeger))
    await ts.start_server()
    basis = f"http://127.0.0.1:{ts.port}"
    kopf = {"X-Sarvis-Schluessel": SCHLUESSEL}
    s = ClientSession()
    try:
        notizen = [ablage.notiz_anlegen(f"Grundriss Stand {i}", "x", "Projekte/Raumscan",
                                        von="sascha")["schluessel"] for i in range(30)]

        async def post(k):
            async with s.post(basis + "/ablage/mehrere", headers=kopf, json=k) as r:
                return r.status, await r.json()

        st, d = await post({"tun": "kaputt", "schluessel": notizen})
        pruef("falsches tun -> 400", st == 400)
        st, d = await post({"tun": "loeschen", "schluessel": []})
        pruef("leere Liste -> 400", st == 400)
        st, d = await post({"tun": "verschieben", "schluessel": notizen[:2]})
        pruef("verschieben ohne Ordner -> 400", st == 400)
        async with s.post(basis + "/ablage/mehrere", json={"tun": "loeschen", "schluessel": notizen}) as r:
            pruef("ohne Schlüssel -> 401", r.status == 401)

        meldungen.clear()
        st, d = await post({"tun": "loeschen", "schluessel": notizen[:25] + ["gibts-nicht"]})
        pruef("25 löschen, einer unbekannt", st == 200 and d["erledigt"] == 25
              and len(d["fehler"]) == 1 and d["fehler"][0]["schluessel"] == "gibts-nicht", str(d)[:200])
        pruef("… nur EINE Meldung an die Oberflächen", len(meldungen) == 1, str(len(meldungen)))
        rest = ablage.liste(ordner="Projekte/Raumscan")
        pruef("… 5 bleiben im Ordner", len(rest) == 5, str(len(rest)))
        st, d = await post({"tun": "wiederherstellen", "schluessel": notizen[:25]})
        pruef("25 wiederherstellen", st == 200 and d["erledigt"] == 25 and d["gut"], str(d)[:200])
        pruef("… wieder 30 im Ordner", len(ablage.liste(ordner="Projekte/Raumscan")) == 30)

        st, d = await post({"tun": "verschieben", "schluessel": notizen[:10], "ordner": "projekte/alt"})
        pruef("10 verschieben, Ordner entsteht", st == 200 and d["erledigt"] == 10
              and d["ordner"] == "Projekte/alt", str(d)[:200])
        pruef("… liegen dort, von=sascha",
              len(ablage.liste(ordner="Projekte/alt")) == 10
              and all(e["von"] == "sascha" for e in ablage.liste(ordner="Projekte/alt")))
        st, d = await post({"tun": "loeschen", "schluessel": [notizen[0], notizen[0]]})
        pruef("doppelter Schlüssel zählt einmal", d["erledigt"] == 1, str(d))
        # Per Sprache: alte Stände weg, je Titel den neuesten behalten
        import time
        from sarvis.werkzeuge import notizen as nz
        W = {t.name: t.handler for t in nz.werkzeuge()}
        for i in range(3):
            for t in ("Grundriss Flur", "Grundriss Küche"):
                ablage.notiz_anlegen(t, f"Stand {i}", "Projekte/Plan", von="sascha")
                time.sleep(0.01)
        ablage.notiz_anlegen("Einkauf", "Milch", "Projekte/Plan", von="sascha")
        frage = nz.ziel_fuer_rueckfrage("ablage_loeschen", {"was": "Grundriss", "alle": True,
                                                            "ordner": "Plan", "behalten": 1})
        pruef("Rückfrage nennt Zahl und Titel, keine Kennungen",
              "4 Einträge" in frage and "Grundriss" in frage and "nz-" not in frage, frage)
        r = await W["ablage_loeschen"]({"was": "Grundriss", "alle": True, "ordner": "Plan",
                                        "behalten": 1})
        txt = " ".join(c["text"] for c in r["content"])
        rest = ablage.liste(ordner="Projekte/Plan")
        pruef("Sprache: 4 alte Stände weg", "4 Einträge" in txt, txt)
        pruef("… je Titel der neueste bleibt, Einkauf unberührt",
              sorted((e["titel"], e["inhalt"] if "inhalt" in e else "") for e in rest)[0][0] == "Einkauf"
              and len(rest) == 3
              and all(ablage.eintrag(e["schluessel"])["inhalt"] == "Stand 2"
                      for e in rest if e["titel"].startswith("Grundriss")),
              str([(e["titel"]) for e in rest]))
        r = await W["ablage_loeschen"]({"alle": True})
        pruef("alle=true ohne Stichwort/Ordner -> Fehler", r.get("is_error"), str(r))
        r = await W["ablage_loeschen"]({"was": "Einkauf"})
        pruef("einzeln wie bisher", "„Einkauf“ liegt im Papierkorb" in r["content"][0]["text"])
    finally:
        anzeige_modul.Anzeige.ablage_geaendert = alt
        await s.close()
        await ts.close()
    print(f"\n{sum(ergebnisse)}/{len(ergebnisse)} bestanden.")
    return all(ergebnisse)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(main()) else 1)

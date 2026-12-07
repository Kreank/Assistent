"""Pruefung: Werkstuecke in der Ablage (07.12.2026).

Ablage in einer Wegwerf-Datenbank, Werkraum ECHT (der Werkraum muss
laufen): legt ein Test-Werkstueck an, legt es ab, holt es zurueck, loescht
es -- und laesst es am Ende im Papierkorb des Werkraums ("kann weg").

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \\
        python einsatz/werkstueck_ablage_pruefen.py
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
from sarvis.werkzeuge import werkraum                     # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="ws-ablage-"))
gespraeche.DATEI = TMP / "gespraeche.db"
SCHLUESSEL = "probe-ws"
geraete.pruefen = lambda s: "Testhandy" if s == SCHLUESSEL else None
ergebnisse = []


def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(f"{'OK  ' if ok else 'FEHL'} {name}" + (f"  -> {info}" if info else ""))


def text(r):
    return " ".join(c.get("text", "") for c in (r or {}).get("content", []))


async def main():
    gespraeche.oeffnen()
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    ts = TestServer(server.Endpunkt().anwendung(traeger))
    await ts.start_server()
    basis = f"http://127.0.0.1:{ts.port}"
    kopf = {"X-Sarvis-Schluessel": SCHLUESSEL}
    s = ClientSession()
    W = {t.name: t.handler for t in werkraum.werkzeuge()}

    neu = await werkraum.rufen("POST", "/api/auftrag",
                               {"titel": "Prüfung Ablage Tabelle (kann weg)", "vorlage": "tabelle"})
    sid = neu["id"]
    print(f"     Test-Werkstück {sid}")
    try:
        async def stuecke(abgelegt=False):
            async with s.get(basis + "/werkraum/stuecke" + ("?abgelegt=1" if abgelegt else ""),
                             headers=kopf) as r:
                return {x["id"]: x for x in (await r.json())["stuecke"]}

        pruef("vorher in der Werkraum-Liste", sid in await stuecke())

        async with s.post(basis + "/ablage/werkstueck", headers=kopf, json={"id": sid}) as r:
            d = await r.json()
        pruef("ohne Ordner -> 400", r.status == 400 and "Ordner" in d.get("fehler", ""), str(d))
        async with s.post(basis + "/ablage/werkstueck", json={"id": sid, "ordner": "Finanzen/X"}) as r:
            pruef("ohne Schlüssel -> 401", r.status == 401)

        async with s.post(basis + "/ablage/werkstueck", headers=kopf,
                          json={"id": sid, "ordner": "finanzen/Steuer Probe"}) as r:
            d = await r.json()
        pruef("ablegen -> ws-Schlüssel, Ordner in gespeicherter Schreibweise",
              r.status == 200 and d.get("schluessel") == f"ws-{sid}"
              and d.get("ordner") == "Finanzen/Steuer Probe", str(d))
        pruef("aus der Werkraum-Liste verschwunden", sid not in await stuecke())
        mit = await stuecke(abgelegt=True)
        pruef("mit ?abgelegt=1 da, Feld abgelegt", sid in mit and mit[sid].get("abgelegt"),
              str(mit.get(sid, {}).get("abgelegt")))

        async with s.get(basis + "/ablage", headers=kopf,
                         params={"ordner": "Finanzen/Steuer Probe"}) as r:
            e = (await r.json())["eintraege"]
        pruef("im Ordner: Sorte werkstueck mit werkstueck_id und vorlage",
              len(e) == 1 and e[0]["sorte"] == "werkstueck" and e[0]["werkstueck_id"] == sid
              and e[0]["vorlage"] == "tabelle" and e[0]["vorhanden"] is True, str(e)[:300])
        async with s.post(basis + "/ablage/oeffnen", headers=kopf,
                          json={"schluessel": f"ws-{sid}"}) as r:
            o = await r.json()
        pruef("/ablage/oeffnen -> sorte werkstueck, id, vorlage, ordner",
              o == {"sorte": "werkstueck", "id": sid, "titel": "Prüfung Ablage Tabelle (kann weg)",
                    "vorlage": "tabelle", "ordner": "Finanzen/Steuer Probe"}, str(o))
        pruef("Einsortierer fasst Werkstücke nie an", "werkstueck" not in ablage.EINSORTIERBAR)

        # Sprache: in einen anderen Ordner, dann zurueck
        r = await W["werkstueck_ablegen"]({"werkstueck": "Prüfung Ablage Tabelle",
                                           "ordner": "Projekte/Probe"})
        pruef("Werkzeug werkstueck_ablegen", "Projekte › Probe" in text(r) and not r.get("is_error"), text(r))
        r = await W["werkstueck_zurueckholen"]({"werkstueck": "Prüfung Ablage Tabelle"})
        pruef("Werkzeug werkstueck_zurueckholen", "wieder in der Werkraum-Liste" in text(r), text(r))
        pruef("… wieder in der Liste", sid in await stuecke())
        pruef("… Ablage-Eintrag weg", ablage.eintrag(f"ws-{sid}") is None)

        # Loeschen in der Ablage -> Papierkorb beider Seiten, und zurueck
        await werkraum.ablegen(sid, "Privat")
        async with s.post(basis + "/ablage/loeschen", headers=kopf,
                          json={"schluessel": f"ws-{sid}"}) as r:
            pruef("/ablage/loeschen 200", r.status == 200)
        korb = await werkraum.rufen("GET", "/api/papierkorb")
        pruef("… Werkstück im Papierkorb des Werkraums", any(x.get("id") == sid for x in korb or []))
        pruef("… Ablage-Eintrag im Papierkorb", (ablage.eintrag(f"ws-{sid}") or {}).get("geloescht"))
        async with s.post(basis + "/ablage/wiederherstellen", headers=kopf,
                          json={"schluessel": f"ws-{sid}"}) as r:
            pruef("/ablage/wiederherstellen 200", r.status == 200)
        korb = await werkraum.rufen("GET", "/api/papierkorb")
        pruef("… beides wieder da", not any(x.get("id") == sid for x in korb or [])
              and (ablage.eintrag(f"ws-{sid}") or {}).get("geloescht") is None)

        async with s.post(basis + "/ablage/werkstueck/zurueck", headers=kopf, json={"id": sid}) as r:
            pruef("POST /ablage/werkstueck/zurueck", r.status == 200 and sid in await stuecke())
    finally:
        try:
            await werkraum.rufen("POST", f"/api/stueck/{sid}/ablegen", {"ordner": ""})
            await werkraum.rufen("POST", f"/api/stueck/{sid}/loeschen", {})
        except Exception as e:
            print("     Aufräumen:", e)
        await s.close()
        await ts.close()

    ok = sum(1 for _, g in ergebnisse if g)
    print(f"\n{ok} von {len(ergebnisse)} bestanden.")
    return ok == len(ergebnisse)


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(main()) else 1)

"""Prueft die Ablage mit Ordnern (07.12.2026) in-process.

Vertrag: einsatz/AENDERUNG-APP-ABLAGE-ORDNER-2026-12-07.md. Echter
aiohttp-Endpunkt, ein simuliertes Handy am Draht (dieses Skript). Alles
liegt in einem tempfile-Ordner: gespraeche.DATEI, Gedaechtnis und Eingang
werden umgebogen, blaetter.json wird nicht gelesen. Der Einsortierer fragt
eine Ersatzfunktion statt Claude.

Mit ABLAGE_ECHT=1 zusaetzlich EIN echter Aufruf an das kleine Modell
(config.TITEL_MODELL) mit drei erfundenen Eintraegen.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \
        python einsatz/ablage_pruefen.py
    docker exec -i -u 1000 -e ABLAGE_ECHT=1 -w /srv/storage/projects/sarvis sarvis \
        python einsatz/ablage_pruefen.py
"""
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aiohttp import ClientSession
from aiohttp.test_utils import TestServer

from sarvis import ablage, config, gespraeche, rueckfrage
from sarvis import anzeige as anzeige_modul
from sarvis.netz import blaetter, geraete, server
from sarvis.netz.traeger import NetzTraeger

TMP = Path(tempfile.mkdtemp(prefix="ablage-"))
gespraeche.DATEI = TMP / "gespraeche.db"
config.GEDAECHTNIS = TMP / "gedaechtnis"
config.EINGANG = TMP / "eingang"
config.EINGANG.mkdir()
blaetter._laden = lambda: {}          # die echte blaetter.json bleibt unberuehrt
server.config.EINGANG = config.EINGANG
gespraeche.oeffnen()

SCHLUESSEL = "probe-schluessel"
geraete.pruefen = lambda s: "Testhandy" if s == SCHLUESSEL else None

ergebnisse = []


def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)


def text(r):
    return " | ".join(c.get("text", "") for c in r["content"])


def roh(sql, *werte):
    with gespraeche._verbindung() as v:
        return [dict(z) for z in v.execute(sql, werte)]


def zeile(schl):
    z = roh("SELECT * FROM ablage WHERE schluessel = ?", schl)
    return z[0] if z else None


async def main():
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    anzeige_modul.zielen("Testhandy")
    ep = server.Endpunkt()
    app = ep.anwendung(traeger)
    ts = TestServer(app)
    await ts.start_server()
    basis = f"http://127.0.0.1:{ts.port}"
    kopf = {"X-Sarvis-Schluessel": SCHLUESSEL}
    s = ClientSession()

    empfangen = []
    ws = await s.ws_connect(basis + "/draht")
    await ws.send_json({"schluessel": SCHLUESSEL, "kann": ["kann_ablage_zeigen"]})
    willkommen = await ws.receive_json()
    pruef("Draht-Anmeldung mit kann_ablage_zeigen", willkommen.get("art") == "willkommen")

    async def handy():
        async for n in ws:
            empfangen.append(json.loads(n.data))
    handy_t = asyncio.create_task(handy())

    async def geaendert_seit(n0, warten=1.0):
        ende = time.time() + warten
        while time.time() < ende:
            if any(m.get("art") == "ablage_geaendert" for m in empfangen[n0:]):
                return True
            await asyncio.sleep(0.05)
        return False

    async def get(pfad, **q):
        async with s.get(basis + pfad, params=q, headers=kopf) as r:
            return r.status, await r.json()

    async def post(pfad, koerper, schl=True):
        async with s.post(basis + pfad, json=koerper, headers=kopf if schl else {}) as r:
            return r.status, await r.json()

    # --- Zugang -------------------------------------------------------------------
    for methode, pfad in [("GET", "/ablage"), ("GET", "/ablage/ordner"),
                          ("POST", "/ablage/ordner"), ("POST", "/ablage/verschieben"),
                          ("POST", "/ablage/umbenennen"), ("POST", "/ablage/loeschen"),
                          ("POST", "/ablage/wiederherstellen"), ("POST", "/ablage/notiz"),
                          ("POST", "/ablage/notiz/aendern"), ("POST", "/ablage/oeffnen")]:
        async with s.request(methode, basis + pfad, json={},
                             headers={"X-Sarvis-Schluessel": "falsch"}) as r:
            ok1 = r.status == 401
        async with s.request(methode, basis + pfad, json={}) as r:
            ok2 = r.status == 401
        pruef(f"{methode} {pfad} ohne/falscher Schluessel -> 401", ok1 and ok2)

    # --- Bestand wie vor dem 07.12. -------------------------------------------------
    f = gespraeche.faden_anlegen("Autowerkstatt")
    bericht = TMP / "bericht.html"
    bericht.write_text("<h1>Bericht</h1>")
    gespraeche.ablegen("md-1", "markdown", "Einkaufsliste", inhalt="- [ ] Milch\n- [ ] Brot",
                       faden_id=f["id"], eintrag=1)
    gespraeche.ablegen("b-geheim1", "html", "Stromverbrauch November", datei="strom.html",
                       pfad=str(bericht), typ="html")
    gespraeche.ablegen("b-geheim2", "datei", "Vaykor Patchnotes", datei="patch.pdf",
                       pfad=str(TMP / "fehlt.pdf"))
    gespraeche.ablegen("fm-4", "formular", "Fragen zum Urlaub", eintrag=4)
    st, alt = await get("/ablage")
    alt_liste = gespraeche.ablage()
    felder_alt = {"schluessel", "sorte", "titel", "datei", "bytes", "faden", "eintrag",
                  "seit", "geaendert", "faden_titel", "vorhanden"}
    pruef("GET /ablage ohne Parameter: 200 und alle bisherigen Felder",
          st == 200 and all(felder_alt <= set(d) for d in alt["eintraege"])
          and "von_dir" in alt)
    pruef("GET /ablage ohne Parameter: dieselben Eintraege wie die alte Liste",
          sorted(d["schluessel"] for d in alt["eintraege"])
          == sorted(d["schluessel"] for d in alt_liste) and len(alt["eintraege"]) == 4)
    pruef("Bestand: ordner='' von='' geloescht=null",
          all(d["ordner"] == "" and d["von"] == "" and d["geloescht"] is None
              for d in alt["eintraege"]))
    pruef("vorhanden: Bericht ja, fehlende Datei nein",
          {d["schluessel"]: d["vorhanden"] for d in alt["eintraege"]}
          == {"md-1": True, "b-geheim1": True, "b-geheim2": False, "fm-4": True})
    st, x = await get("/ablage", sorte="bogus")
    pruef("GET /ablage?sorte=bogus -> 400", st == 400)

    # --- Ordnerbaum -------------------------------------------------------------------
    st, b = await get("/ablage/ordner")
    pruef("GET /ablage/ordner: fuenf feste Hauptordner in Reihenfolge",
          st == 200 and [o["pfad"] for o in b["ordner"]] == list(ablage.HAUPTORDNER)
          and all(o["haupt"] and o["fest"] for o in b["ordner"]))
    pruef("GET /ablage/ordner: unsortiert 4, papierkorb 0",
          b["unsortiert"] == 4 and b["papierkorb"] == 0, f"{b['unsortiert']}/{b['papierkorb']}")

    n0 = len(empfangen)
    st, a = await post("/ablage/ordner", {"tun": "anlegen", "pfad": "privat/Auto"})
    pruef("anlegen 'privat/Auto' -> 'Privat/Auto' (Schreibweise des Hauptordners)",
          st == 200 and a.get("pfad") == "Privat/Auto", a)
    pruef("ablage_geaendert nach Ordner anlegen", await geaendert_seit(n0))
    st, a = await post("/ablage/ordner", {"tun": "anlegen", "pfad": "PRIVAT/auto"})
    pruef("anlegen 'PRIVAT/auto' -> 400 schon vorhanden", st == 400 and "schon" in a["fehler"], a)
    st, a = await post("/ablage/ordner", {"tun": "anlegen", "pfad": "Hobby"})
    pruef("anlegen 'Hobby' ohne haupt -> 400", st == 400, a)
    st, a = await post("/ablage/ordner", {"tun": "anlegen", "pfad": "Hobby", "haupt": True})
    pruef("anlegen 'Hobby' mit haupt=true -> neuer Hauptordner", st == 200, a)
    for schlecht in ["", "a/b/c/d", "Privat/" + "x" * 61, "Privat//Auto", "Privat/\x07"]:
        st, a = await post("/ablage/ordner", {"tun": "anlegen", "pfad": schlecht})
        pruef(f"anlegen ungueltig {schlecht[:20]!r} -> 400", st == 400, a)
    st, a = await post("/ablage/ordner", {"tun": "anlegen", "pfad": "Privat/Wohnung/Küche"})
    pruef("anlegen mit fehlendem Elternordner (3 Ebenen)", st == 200)
    st, b = await get("/ablage/ordner")
    privat = b["ordner"][0]
    pruef("Baum: Privat hat Auto und Wohnung, Wohnung hat Küche",
          [u["name"] for u in privat["unter"]] == ["Auto", "Wohnung"]
          and privat["unter"][1]["unter"][0]["pfad"] == "Privat/Wohnung/Küche"
          and not privat["unter"][0]["haupt"], privat)
    pruef("Baum: Hobby als zusaetzlicher Hauptordner (haupt, nicht fest), hinten",
          b["ordner"][-1]["pfad"] == "Hobby" and b["ordner"][-1]["haupt"]
          and not b["ordner"][-1]["fest"])
    st, a = await post("/ablage/ordner", {"tun": "machen", "pfad": "Privat/X"})
    pruef("tun unbekannt -> 400", st == 400)

    # --- Verschieben / Umbenennen von Eintraegen --------------------------------------
    n0 = len(empfangen)
    st, a = await post("/ablage/verschieben", {"schluessel": "md-1", "ordner": "privat/auto"})
    pruef("verschieben nach 'privat/auto' -> gespeichert 'Privat/Auto', von=sascha",
          st == 200 and zeile("md-1")["ordner"] == "Privat/Auto"
          and zeile("md-1")["von"] == "sascha", a)
    pruef("ablage_geaendert nach verschieben", await geaendert_seit(n0))
    st, a = await post("/ablage/verschieben", {"schluessel": "gibtsnicht", "ordner": "Privat"})
    pruef("verschieben unbekannt -> 404", st == 404)
    st, a = await post("/ablage/verschieben", {"schluessel": "md-1", "ordner": "Neu/Ding"})
    pruef("verschieben in neuen Hauptordner -> 400", st == 400)
    st, a = await post("/ablage/verschieben", {"schluessel": "md-1"})
    pruef("verschieben ohne ordner -> 400", st == 400)
    st, a = await post("/ablage/verschieben", {"schluessel": "b-geheim1", "ordner": "Privat"})
    st, a = await post("/ablage/umbenennen", {"schluessel": "b-geheim1", "titel": "  Strom  Nov "})
    pruef("umbenennen -> Titel gesaeubert", st == 200 and zeile("b-geheim1")["titel"] == "Strom Nov")
    st, a = await post("/ablage/umbenennen", {"schluessel": "b-geheim1", "titel": " "})
    pruef("umbenennen leer -> 400", st == 400)
    st, a = await post("/ablage/umbenennen", {"schluessel": "x", "titel": "y"})
    pruef("umbenennen unbekannt -> 404", st == 404)

    st, l = await get("/ablage", ordner="Privat")
    st2, lt = await get("/ablage", ordner="privat", tief="1")
    pruef("?ordner=Privat nur direkt, &tief=1 mit Unterordnern",
          [d["schluessel"] for d in l["eintraege"]] == ["b-geheim1"]
          and sorted(d["schluessel"] for d in lt["eintraege"]) == ["b-geheim1", "md-1"])
    st, u = await get("/ablage", unsortiert="1")
    pruef("?unsortiert=1", sorted(d["schluessel"] for d in u["eintraege"]) == ["b-geheim2", "fm-4"])
    st, x = await get("/ablage", ordner="a/b/c/d")
    pruef("?ordner ungueltig -> 400", st == 400)

    # --- Ordner umbenennen ----------------------------------------------------------------
    n0 = len(empfangen)
    st, a = await post("/ablage/ordner", {"tun": "umbenennen", "pfad": "Privat/Auto",
                                          "neu": "Fahrzeug"})
    pruef("Ordner umbenennen (nur Name) -> Privat/Fahrzeug, Inhalt zieht mit",
          st == 200 and a["pfad"] == "Privat/Fahrzeug"
          and zeile("md-1")["ordner"] == "Privat/Fahrzeug", a)
    pruef("ablage_geaendert nach Ordner umbenennen", await geaendert_seit(n0))
    await post("/ablage/ordner", {"tun": "anlegen", "pfad": "Privat/Fahrzeug/Reifen"})
    await post("/ablage/verschieben", {"schluessel": "b-geheim2", "ordner": "Privat/Fahrzeug/Reifen"})
    st, a = await post("/ablage/ordner", {"tun": "umbenennen", "pfad": "Privat/Fahrzeug",
                                          "neu": "Projekte/Auto"})
    pruef("Ordner in anderen Hauptordner verschieben, Unterordner ziehen mit",
          st == 200 and zeile("md-1")["ordner"] == "Projekte/Auto"
          and zeile("b-geheim2")["ordner"] == "Projekte/Auto/Reifen"
          and "Projekte/Auto/Reifen" in ablage.ordner_pfade()
          and "Privat/Fahrzeug" not in ablage.ordner_pfade(), ablage.ordner_pfade())
    st, a = await post("/ablage/ordner", {"tun": "umbenennen", "pfad": "projekte/auto",
                                          "neu": "Projekte/AUTO"})
    pruef("Ordner nur in Gross/klein umbenennen", st == 200
          and zeile("md-1")["ordner"] == "Projekte/AUTO", a)
    st, a = await post("/ablage/ordner", {"tun": "umbenennen", "pfad": "Projekte/AUTO",
                                          "neu": "Privat/Wohnung/Küche/Auto"})
    pruef("umbenennen auf mehr als 3 Ebenen -> 400", st == 400, a)
    st, a = await post("/ablage/ordner", {"tun": "umbenennen", "pfad": "Projekte/AUTO",
                                          "neu": "Projekte/AUTO/Reifen/x"})
    pruef("umbenennen in sich selbst/zu tief -> 400", st == 400, a)
    st, a = await post("/ablage/ordner", {"tun": "umbenennen", "pfad": "Projekte/AUTO",
                                          "neu": "Privat/Wohnung"})
    pruef("umbenennen auf vorhandenen Ordner -> 400", st == 400, a)
    st, a = await post("/ablage/ordner", {"tun": "umbenennen", "pfad": "Privat", "neu": "Daheim"})
    pruef("Hauptordner umbenennen -> 400", st == 400, a)
    st, a = await post("/ablage/ordner", {"tun": "umbenennen", "pfad": "Privat/Gibtsnicht",
                                          "neu": "X"})
    pruef("unbekannten Ordner umbenennen -> 404", st == 404, a)

    # --- Ordner loeschen -----------------------------------------------------------------
    st, a = await post("/ablage/ordner", {"tun": "loeschen", "pfad": "Privat"})
    pruef("Hauptordner loeschen -> 400", st == 400)
    st, a = await post("/ablage/ordner", {"tun": "loeschen", "pfad": "Privat/Nix"})
    pruef("unbekannten Ordner loeschen -> 404", st == 404)
    n0 = len(empfangen)
    st, a = await post("/ablage/ordner", {"tun": "loeschen", "pfad": "Projekte/AUTO"})
    pruef("Ordner loeschen: Inhalt eine Ebene hoeher, Unterordner rueckt hoch",
          st == 200 and a.get("inhalt_nach") == "Projekte"
          and zeile("md-1")["ordner"] == "Projekte"
          and zeile("b-geheim2")["ordner"] == "Projekte/Reifen"
          and "Projekte/AUTO" not in ablage.ordner_pfade(), (a, ablage.ordner_pfade()))
    pruef("ablage_geaendert nach Ordner loeschen", await geaendert_seit(n0))
    st, a = await post("/ablage/verschieben", {"schluessel": "fm-4", "ordner": "Hobby"})
    st, a = await post("/ablage/ordner", {"tun": "loeschen", "pfad": "Hobby"})
    pruef("zusaetzlichen Hauptordner loeschen -> Inhalt nach Unsortiert (von='')",
          st == 200 and zeile("fm-4")["ordner"] == "" and zeile("fm-4")["von"] == ""
          and "Hobby" not in ablage.ordner_pfade())

    # --- Notizen ----------------------------------------------------------------------------
    st, n = await post("/ablage/notiz", {"titel": "Reifenwechsel", "ordner": "privat/wohnung",
                                         "inhalt": "Winterreifen beim ÄRZTEHAUS-Parkplatz "
                                                   "wechseln lassen. " + "Bla " * 80
                                                   + "Termin im Oktober."})
    schl_n = n.get("schluessel", "")
    pruef("POST /ablage/notiz mit Ordner -> nz-…, Ordner kanonisch, von=sascha",
          st == 200 and schl_n.startswith("nz-") and n["ordner"] == "Privat/Wohnung"
          and zeile(schl_n)["von"] == "sascha" and zeile(schl_n)["sorte"] == "notiz", n)
    st, n2 = await post("/ablage/notiz", {"titel": "Idee", "inhalt": "Ein Gewaechshaus"})
    pruef("POST /ablage/notiz ohne Ordner -> unsortiert, von=''",
          st == 200 and n2["ordner"] == "" and zeile(n2["schluessel"])["von"] == "", n2)
    st, a = await post("/ablage/notiz", {"titel": "", "inhalt": "x"})
    pruef("POST /ablage/notiz ohne Titel -> 400", st == 400)
    st, o = await post("/ablage/oeffnen", {"schluessel": schl_n})
    pruef("/ablage/oeffnen notiz -> sorte, titel, inhalt, ordner, geaendert",
          st == 200 and o["sorte"] == "notiz" and o["titel"] == "Reifenwechsel"
          and o["ordner"] == "Privat/Wohnung" and isinstance(o["geaendert"], float), o)
    stand = o["geaendert"]
    st, a = await post("/ablage/notiz/aendern", {"schluessel": schl_n, "inhalt": "Neu: Reifen",
                                                 "stand": stand})
    pruef("notiz/aendern mit richtigem stand -> neuer geaendert",
          st == 200 and a["geaendert"] > stand and zeile(schl_n)["inhalt"] == "Neu: Reifen", a)
    st, a = await post("/ablage/notiz/aendern", {"schluessel": schl_n, "inhalt": "alt",
                                                 "stand": stand})
    pruef("notiz/aendern mit altem stand -> 409 mit aktuellem Inhalt",
          st == 409 and a["fehler"] == "inzwischen geändert" and a["inhalt"] == "Neu: Reifen"
          and a["geaendert"] > stand, a)
    st, a = await post("/ablage/notiz/aendern", {"schluessel": schl_n, "titel": "Reifen 2026"})
    pruef("notiz/aendern nur titel ohne stand", st == 200 and zeile(schl_n)["titel"] == "Reifen 2026")
    st, a = await post("/ablage/notiz/aendern", {"schluessel": "nz-gibtsnicht", "inhalt": "x"})
    pruef("notiz/aendern unbekannt -> 404", st == 404)
    st, a = await post("/ablage/notiz/aendern", {"schluessel": "md-1", "inhalt": "x"})
    pruef("notiz/aendern an einem Blatt -> 400", st == 400)
    await post("/ablage/notiz/aendern", {"schluessel": schl_n,
                                         "inhalt": "Winterreifen beim ÄRZTEHAUS-Parkplatz "
                                                   "wechseln lassen. " + "Bla " * 80
                                                   + "Termin im Oktober bei Reifen-Paul."})

    # --- Suche ---------------------------------------------------------------------------------
    st, r = await get("/ablage", suche="reifen")
    schl_treffer = [d["schluessel"] for d in r["eintraege"]]
    pruef("Suche 'reifen': Notiz (Titel) und Ordnername 'Projekte/Reifen' gefunden",
          schl_n in schl_treffer and "b-geheim2" in schl_treffer, schl_treffer)
    st, r = await get("/ablage", suche="oktober")
    d = (r["eintraege"] or [{}])[0]
    pruef("Suche im Notiztext: auszug mit Fundstelle, hoechstens 160 Zeichen",
          d.get("schluessel") == schl_n and "Oktober" in d.get("auszug", "")
          and len(d["auszug"]) <= 160, d.get("auszug"))
    st, r = await get("/ablage", suche="ärztehaus")
    pruef("Suche ohne Gross/klein auch bei Umlauten ('ärztehaus' findet 'ÄRZTEHAUS')",
          [x["schluessel"] for x in r["eintraege"]] == [schl_n])
    st, r = await get("/ablage", suche="milch")
    pruef("Suche im Markdown-Blatt", [x["schluessel"] for x in r["eintraege"]] == ["md-1"])
    st, r = await get("/ablage", suche="milch", sorte="notiz")
    pruef("Suche kombiniert mit sorte", r["eintraege"] == [])

    # --- Papierkorb ----------------------------------------------------------------------------
    n0 = len(empfangen)
    st, a = await post("/ablage/loeschen", {"schluessel": "md-1"})
    st, l = await get("/ablage")
    st, k = await get("/ablage", papierkorb="1")
    st, b = await get("/ablage/ordner")
    pruef("loeschen -> nicht mehr in /ablage, aber im Papierkorb mit geloescht",
          "md-1" not in [x["schluessel"] for x in l["eintraege"]]
          and [x["schluessel"] for x in k["eintraege"]] == ["md-1"]
          and isinstance(k["eintraege"][0]["geloescht"], float) and b["papierkorb"] == 1)
    pruef("ablage_geaendert nach loeschen", await geaendert_seit(n0))
    st, a = await post("/ablage/loeschen", {"schluessel": "nix"})
    pruef("loeschen unbekannt -> 404", st == 404)
    st, a = await post("/ablage/wiederherstellen", {"schluessel": "md-1"})
    pruef("wiederherstellen -> wieder da, im alten Ordner",
          st == 200 and zeile("md-1")["geloescht"] is None and zeile("md-1")["ordner"] == "Projekte")
    st, a = await post("/ablage/wiederherstellen", {"schluessel": "nix"})
    pruef("wiederherstellen unbekannt -> 404", st == 404)
    # 30 Tage
    await post("/ablage/loeschen", {"schluessel": "fm-4"})
    await post("/ablage/loeschen", {"schluessel": n2["schluessel"]})
    with gespraeche._verbindung() as v:
        v.execute("UPDATE ablage SET geloescht = ? WHERE schluessel = 'fm-4'",
                  (time.time() - 31 * 86400,))
    weg = ablage.verfall(immer=True)
    pruef("Verfall nach 30 Tagen: nur der alte Eintrag ist endgueltig weg",
          weg == 1 and zeile("fm-4") is None and zeile(n2["schluessel"]) is not None)
    gespraeche.eintragen(f["id"], "sarvis", "formular", "Fragen zum Urlaub")
    with gespraeche._verbindung() as v:
        v.execute("UPDATE eintraege SET id = 4 WHERE id = (SELECT MAX(id) FROM eintraege)")
    gespraeche._formulare_nachtragen()
    pruef("Verfallenes Formular kommt beim Nachtragen nicht zurueck", zeile("fm-4") is None)
    await post("/ablage/wiederherstellen", {"schluessel": n2["schluessel"]})

    # --- Einsortierer (Ersatz statt Claude) ------------------------------------------------------
    for schl, sorte, titel in [("md-10", "markdown", "Ölwechsel Golf"),
                               ("md-11", "markdown", "Vaykor Ideen"),
                               ("md-12", "markdown", "Irgendwas"),
                               ("md-13", "markdown", "Zu tief"),
                               ("md-14", "markdown", "Fehlt in Antwort"),
                               ("md-15", "markdown", "Saschas eigenes")]:
        gespraeche.ablegen(schl, sorte, titel, inhalt=f"Text zu {titel}")
    with gespraeche._verbindung() as v:
        v.execute("UPDATE ablage SET seit = seit - 60")
        v.execute("UPDATE ablage SET von = 'sascha', ordner = 'Privat' WHERE schluessel = 'md-15'")
    gefragt = []

    async def ersatz(system, auftrag):
        gefragt.append(auftrag)
        return ("Hier: ```json\n" + json.dumps({
            "md-10": "privat/fahrzeug", "md-11": "Projekte/Vaykor", "md-12": "Neu/Ding",
            "md-13": "Privat/A/B", "md-15": "Finanzen", n2["schluessel"]: "Privat",
            "md-1": "Gesundheit"}) + "\n```")

    es = ablage.Einsortierer(fragen=ersatz)
    n0 = len(empfangen)
    n = await es.runde()
    pruef("Einsortierer: Auftrag enthaelt Ordnerbaum und Eintraege, nicht die von Sascha",
          gefragt and "Privat/Wohnung" in gefragt[0] and "md-10" in gefragt[0]
          and "md-15" not in gefragt[0] and "Text zu" in gefragt[0])
    pruef("Einsortierer: neuer Unterordner unter Hauptordner (2 Ebenen) wird angelegt",
          zeile("md-10")["ordner"] == "Privat/Fahrzeug" and zeile("md-11")["ordner"] == "Projekte/Vaykor"
          and "Projekte/Vaykor" in ablage.ordner_pfade())
    pruef("Einsortierer: neuer Hauptordner/3 Ebenen/fehlend -> unsortiert, aber von=sarvis",
          all(zeile(k)["ordner"] == "" and zeile(k)["von"] == "sarvis"
              for k in ("md-12", "md-13", "md-14")))
    pruef("Einsortierer: von=sascha nie angefasst",
          zeile("md-15")["ordner"] == "Privat" and zeile("md-15")["von"] == "sascha"
          and zeile("md-1")["ordner"] == "Projekte")
    pruef("Einsortierer: Notiz ohne Ordner einsortiert", zeile(n2["schluessel"])["ordner"] == "Privat")
    pruef("ablage_geaendert nach Einsortieren", await geaendert_seit(n0))
    pruef("Einsortierer: danach nichts mehr offen", await es.runde() == -1)
    gespraeche.ablegen("md-20", "markdown", "Ganz neu", inhalt="x")
    pruef("Einsortierer: frische Eintraege (< 15 s) warten noch", await es.runde() == -1)

    with gespraeche._verbindung() as v:
        v.execute("UPDATE ablage SET seit = seit - 60 WHERE schluessel = 'md-20'")

    async def kaputt(system, auftrag):
        return "Das weiss ich nicht."
    es2 = ablage.Einsortierer(fragen=kaputt)
    fehl = 0
    for _ in range(2):
        try:
            await es2.runde()
        except RuntimeError:
            fehl += 1
    zwischen = zeile("md-20")["von"]
    await es2.runde()
    pruef("Unlesbare Antwort: zweimal Fehler (bleibt offen), beim dritten 'weiß nicht'",
          fehl == 2 and zwischen == "" and zeile("md-20")["von"] == "sarvis"
          and zeile("md-20")["ordner"] == "")

    async def netzfehler(system, auftrag):
        raise ConnectionError("weg")
    gespraeche.ablegen("md-21", "markdown", "Noch einer", inhalt="x")
    with gespraeche._verbindung() as v:
        v.execute("UPDATE ablage SET seit = seit - 60 WHERE schluessel = 'md-21'")
    try:
        await ablage.Einsortierer(fragen=netzfehler).runde()
        geworfen = False
    except ConnectionError:
        geworfen = True
    pruef("Netzfehler: nichts kaputt, Eintrag bleibt offen fuer spaeter",
          geworfen and zeile("md-21")["von"] == "")
    pruef("antwort_lesen: Codezaun, Vorrede, Muell",
          ablage.antwort_lesen('ok {"a": "B"} fertig') == {"a": "B"}
          and ablage.antwort_lesen("[1,2]") is None and ablage.antwort_lesen("") is None)

    # --- Werkzeuge -------------------------------------------------------------------------------
    from sarvis.werkzeuge import notizen
    W = {t.name: t.handler for t in notizen.werkzeuge()}

    async def sofort(system, auftrag):
        schl = json.loads(auftrag.split("\n")[-1])["schluessel"]
        return json.dumps({schl: "Privat/Garten"})
    ablage.einsortierer().fragen = sofort
    r = await W["notiz_anlegen"]({"titel": "Tomaten", "inhalt": "- Gießen\n- Stäben"})
    pruef("notiz_anlegen ohne Ordner: sofort einsortiert, Ordner in Klartext",
          "„Privat › Garten“" in text(r), text(r))
    r = await W["notiz_anlegen"]({"titel": "Zählerstand", "inhalt": "Strom 12345",
                                  "ordner": "finanzen/strom"})
    pruef("notiz_anlegen mit Ordner (neu, 2 Ebenen)", "„Finanzen › strom“" in text(r), text(r))
    r = await W["notiz_anlegen"]({"titel": "Kram", "inhalt": "x", "ordner": "Wohnung"})
    pruef("notiz_anlegen: 'Wohnung' findet 'Privat/Wohnung'", "„Privat › Wohnung“" in text(r), text(r))
    pruef("notiz_anlegen Beschreibung: Regel Arbeit und Abgrenzung",
          "Kundennamen" in notizen.werkzeuge()[0].description
          and "notiz_schreiben" in notizen.werkzeuge()[0].description)
    r = await W["notiz_ergaenzen"]({"was": "Tomaten", "text": "Ausgeizen"})
    tom = ablage.finden("Tomaten", sorte="notiz")[0]
    pruef("notiz_ergaenzen haengt in der Liste als neuen Punkt an",
          zeile(tom["schluessel"])["inhalt"] == "- Gießen\n- Stäben\n- Ausgeizen", text(r))
    r = await W["notiz_ergaenzen"]({"was": "gibtsnicht xyz", "text": "a"})
    pruef("notiz_ergaenzen ohne Treffer -> ehrlich", "finde ich nicht" in text(r))
    r = await W["ablage_suchen"]({"was": "reifen"})
    pruef("ablage_suchen: Titel, Ordner in Klartext, Datum",
          "„Reifen 2026“ (Notiz) in „Privat › Wohnung“" in text(r), text(r))
    r = await W["ablage_suchen"]({"ordner": "Garten"})
    pruef("ablage_suchen nur Ordner", "Tomaten" in text(r), text(r))
    r = await W["ablage_suchen"]({"was": "x", "ordner": "Gibtsnicht"})
    pruef("ablage_suchen unbekannter Ordner -> nennt vorhandene", "gibt es nicht" in text(r))
    n0 = len(empfangen)
    r = await W["ablage_zeigen"]({"was": "Reifen 2026"})
    await asyncio.sleep(0.2)
    befehle = [m for m in empfangen[n0:] if m.get("art") == "befehl"]
    pruef("ablage_zeigen: Befehl mit Ordner und Schluessel an das Handy",
          befehle and befehle[0]["befehl"] == "ablage_zeigen"
          and befehle[0]["ordner"] == "Privat/Wohnung" and befehle[0]["schluessel"] == schl_n,
          befehle)
    pruef("ablage_zeigen: Antwort ohne Schluessel", schl_n not in text(r), text(r))
    n0 = len(empfangen)
    r = await W["ablage_zeigen"]({"ordner": "garten"})
    await asyncio.sleep(0.2)
    befehle = [m for m in empfangen[n0:] if m.get("art") == "befehl"]
    pruef("ablage_zeigen nur Ordner", befehle and befehle[0]["ordner"] == "Privat/Garten"
          and befehle[0]["schluessel"] == "")
    r = await W["ablage_verschieben"]({"was": "Tomaten", "ordner": "Projekte"})
    pruef("ablage_verschieben setzt von=sascha",
          zeile(tom["schluessel"])["ordner"] == "Projekte"
          and zeile(tom["schluessel"])["von"] == "sascha", text(r))
    r = await W["ordner_anlegen"]({"ordner": "Privat/Urlaub"})
    pruef("ordner_anlegen", "„Privat › Urlaub“" in text(r))
    r = await W["ordner_anlegen"]({"ordner": "Reisen"})
    pruef("ordner_anlegen neuer Hauptordner ohne haupt -> abgelehnt",
          r.get("is_error") and "Reisen" not in ablage.ordner_pfade())
    r = await W["ordner_umbenennen"]({"ordner": "Urlaub", "neu": "Reisen"})
    pruef("ordner_umbenennen per Kurzname", "„Privat › Reisen“" in text(r), text(r))
    r = await W["ordner_loeschen"]({"ordner": "Reisen"})
    pruef("ordner_loeschen", "Privat/Reisen" not in ablage.ordner_pfade(), text(r))
    r = await W["ablage_loeschen"]({"was": "Kram"})
    pruef("ablage_loeschen -> Papierkorb", "Papierkorb" in text(r)
          and ablage.liste(papierkorb=True)[0]["titel"] == "Kram")

    from sarvis.werkzeuge import erinnern
    G = {t.name: t.handler for t in erinnern.werkzeuge()}
    r = await G["gedaechtnis_nachschlagen"]({"stichwort": "Zählerstand"})
    pruef("gedaechtnis_nachschlagen findet Ablage-Notizen", "Zählerstand" in text(r), text(r))
    pruef("notiz_schreiben verweist auf notiz_anlegen",
          "notiz_anlegen" in [t for t in erinnern.werkzeuge() if t.name == "notiz_schreiben"][0].description)

    # --- Rueckfrage in Klartext ---------------------------------------------------------------
    f1 = rueckfrage.formulieren("ordner_loeschen", {"ordner": "privat/garten"})
    pruef("Rueckfrage ordner_loeschen in Klartext",
          f1 == "Soll ich den Ordner „Privat › Garten“ löschen? Der Inhalt wandert nach „Privat“.", f1)
    f2 = rueckfrage.formulieren("ablage_loeschen", {"was": "reifen 2026"})
    pruef("Rueckfrage ablage_loeschen nennt Titel und Ordner, keinen Schluessel",
          f2 == "Soll ich „Reifen 2026“ aus „Privat › Wohnung“ in den Papierkorb legen? "
                "Dort liegt es noch 30 Tage." and "nz-" not in f2, f2)
    pruef("Stufen: still bzw. fragen",
          all(config.WERKZEUG_STUFEN.get(n) == "still" for n in
              ("notiz_anlegen", "notiz_ergaenzen", "ablage_suchen", "ablage_zeigen",
               "ablage_verschieben", "ordner_anlegen", "ordner_umbenennen"))
          and config.WERKZEUG_STUFEN.get("ordner_loeschen") == "fragen"
          and config.WERKZEUG_STUFEN.get("ablage_loeschen") == "fragen")

    # --- Abwaertskompatibel nach allem --------------------------------------------------------
    st, l = await get("/ablage")
    pruef("GET /ablage ohne Parameter: ohne Papierkorb, neueste zuerst",
          all(x["geloescht"] is None for x in l["eintraege"])
          and [x["seit"] for x in l["eintraege"]] == sorted((x["seit"] for x in l["eintraege"]),
                                                             reverse=True))

    handy_t.cancel()
    await ws.close()
    await s.close()
    await ts.close()

    # --- optional: echter Aufruf ans kleine Modell ---------------------------------------------
    if os.environ.get("ABLAGE_ECHT") == "1":
        probe = [
            {"schluessel": "nz-probe1", "sorte": "notiz", "titel": "TÜV Golf",
             "inhalt": "Golf muss im März zum TÜV, Bremsen vorher prüfen lassen."},
            {"schluessel": "md-probe2", "sorte": "markdown", "titel": "Vaykor: Ideen für Bergbau",
             "inhalt": "- Asteroidenfelder mit Erzgehalt\n- Bergbaudrohnen", "faden_titel": "Vaykor"},
            {"schluessel": "b-probe3", "sorte": "html", "titel": "Hausratversicherung Vergleich",
             "datei": "hausrat.html"},
        ]
        pfade = ["Privat", "Privat/Auto", "Arbeit", "Projekte", "Projekte/Vaykor",
                 "Finanzen", "Gesundheit"]
        t0 = time.time()
        try:
            antwort = await ablage._claude_fragen(ablage.SYSTEM, ablage.auftrag(probe, pfade))
        except Exception as fehler:
            antwort = f"FEHLER {type(fehler).__name__}: {fehler}"
        dauer = time.time() - t0
        d = ablage.antwort_lesen(antwort) or {}
        print(f"\nECHT ({config.TITEL_MODELL}, {dauer:.1f} s): {antwort!r}")
        pruef("ECHT: Antwort lesbar und fuer alle drei Eintraege",
              set(d) >= {"nz-probe1", "md-probe2", "b-probe3"}, d)
        pruef("ECHT: TÜV -> Privat/Auto, Vaykor -> Projekte/Vaykor, Versicherung -> Finanzen…",
              d.get("nz-probe1") == "Privat/Auto" and d.get("md-probe2") == "Projekte/Vaykor"
              and str(d.get("b-probe3", "")).startswith("Finanzen"), d)

    gut = sum(1 for _, ok in ergebnisse if ok)
    print(f"\n{gut}/{len(ergebnisse)} Pruefungen bestanden.  (Daten: {TMP})")
    return 0 if gut == len(ergebnisse) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

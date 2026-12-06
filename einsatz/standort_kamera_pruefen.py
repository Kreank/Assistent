"""Prueft Etappe 3 (Standort) und 4 (Kamera) in-process -- seit 06.12.2026.

Echter aiohttp-Endpunkt, ein simuliertes Handy am Draht (dieses Skript), echte
Dienste: Nominatim, OSRM, Autobahn GmbH, DWD, lokales glm-ocr, Raumscan-Liste
(nur lesend). Datenordner werden nach /tmp umgebogen; es geht KEIN Push raus,
nichts ins Archiv, und der Kopf (Claude) wird nicht gefragt.

Testbilder rendert das Skript selbst (synthetisch, nichts Privates): ein
englisches Hinweisschild und ein Vaillant-Typenschild.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \
        python einsatz/standort_kamera_pruefen.py
"""
import asyncio, json, sys, time, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aiohttp import ClientSession, FormData
from aiohttp.test_utils import TestServer

from sarvis import anzeige as anzeige_modul, kamera, standort as so, config
from sarvis.netz import geraete, server
from sarvis.netz.traeger import NetzTraeger

TMP = Path(tempfile.mkdtemp(prefix="sehen-"))
so.ORDNER = TMP / "standort"
kamera.ORDNER = TMP / "kamera"
config.EINGANG = TMP / "eingang"
BILDER = TMP / "bilder"



def bilder_bauen():
    import os
    BILDER.mkdir(parents=True, exist_ok=True)
    os.chdir(BILDER)
    from PIL import Image, ImageDraw, ImageFont, ImageFilter

    def font(sz, bold=False):
        for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
            try: return ImageFont.truetype(p, sz)
            except Exception: pass
        return ImageFont.load_default()
    # 1) Schild mit englischem Text
    img = Image.new("RGB", (1400, 900), (235, 232, 220))
    d = ImageDraw.Draw(img)
    d.rectangle([60,60,1340,840], outline=(30,30,30), width=8, fill=(250,250,245))
    d.text((110,120), "NOTICE TO ALL VISITORS", font=font(64, True), fill=(160,20,20))
    y=260
    for z in ["The museum will be closed on Monday,", "December 8th, for maintenance.", "Tickets bought for that day remain valid", "until the end of the month.", "Thank you for your understanding."]:
        d.text((110,y), z, font=font(48), fill=(20,20,20)); y+=95
    img = img.rotate(3, expand=True, fillcolor=(90,90,90)).filter(ImageFilter.GaussianBlur(0.8))
    img.save("test_schild_englisch.jpg", quality=88)
    # 2) Typenschild (synthetisch)
    img = Image.new("RGB", (1500, 1000), (170,170,175))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([80,80,1420,920], 30, fill=(225,225,228), outline=(60,60,60), width=6)
    d.text((130,120), "Vaillant", font=font(90, True), fill=(0,90,60))
    rows=[("Typ","ecoTEC plus VC 206/5-5"),("Art.-Nr.","0010021898"),("Serien-Nr.","21154400100253200006001234N5"),("Baujahr","2015"),("Nennwärmeleistung","3,8 - 20,2 kW"),("Gasart","2H G20 20 mbar"),("PMS","3 bar"),("Elektr. Anschluss","230 V ~ 50 Hz, 80 W, IPX4D"), ("CE-0085CL0284","")]
    y=280
    for a,b in rows:
        d.text((130,y), a, font=font(40), fill=(30,30,30)); d.text((600,y), b, font=font(40, True), fill=(10,10,10)); y+=68
    img = img.rotate(-2, expand=True, fillcolor=(120,120,120)).filter(ImageFilter.GaussianBlur(0.6))
    img.save("test_typenschild.jpg", quality=88)

    os.chdir("/")


# Oeffentlicher Testpunkt: Alexanderplatz (kein privater Ort).
LAT, LON = 52.52193, 13.41322
SCHLUESSEL = "probe-schluessel"
geraete.pruefen = lambda s: "Testhandy" if s == SCHLUESSEL else None

ergebnisse = []
def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)

def text(r):
    return " | ".join(c.get("text", f"<{c['type']}>") for c in r["content"])


async def main():
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    anzeige_modul.zielen("Testhandy")
    zurufe = []
    async def zuruf_an(t, g): zurufe.append((t, g))
    ep = server.Endpunkt(zuruf_an=zuruf_an)
    app = ep.anwendung(traeger)
    ts = TestServer(app); await ts.start_server()
    basis = f"http://127.0.0.1:{ts.port}"
    kopf = {"X-Sarvis-Schluessel": SCHLUESSEL}
    s = ClientSession()

    # --- simuliertes Handy am Draht -------------------------------------
    empfangen = []
    ws = await s.ws_connect(basis + "/draht")
    await ws.send_json({"schluessel": SCHLUESSEL, "kann": ["kann_ort", "kann_kamera", "kann_geofence"]})
    willkommen = await ws.receive_json()
    pruef("Draht-Anmeldung mit kann_ort/kann_kamera", willkommen.get("art") == "willkommen")
    naechstes_foto = {"datei": "test_typenschild.jpg"}

    async def handy():
        async for m in ws:
            d = json.loads(m.data)
            empfangen.append(d)
            if d.get("art") == "ort_frage":
                await ws.send_json({"art": "antwort", "nummer": d["nummer"],
                                    "inhalt": {"lat": LAT, "lon": LON, "genau_m": 35, "alter_s": 4}})
            elif d.get("art") == "kamera_ausloesen":
                f = FormData()
                f.add_field("bild", (BILDER / naechstes_foto["datei"]).read_bytes(),
                            filename="foto.jpg", content_type="image/jpeg")
                f.add_field("nummer", d["nummer"])
                async with s.post(basis + "/kamera", data=f, headers=kopf) as r:
                    empfangen.append({"art": "_post_antwort", **(await r.json())})
    handy_t = asyncio.create_task(handy())

    from sarvis.werkzeuge import standort as sw, kamera as kw, wetter
    W = {t.name: t.handler for t in sw.werkzeuge() + kw.werkzeuge() + wetter.werkzeuge(None)}

    # --- Etappe 3 ---------------------------------------------------------
    async with s.post(basis + "/standort/ort", json={"lat": 1, "lon": 2}) as r:
        pruef("/standort/ort ohne Schluessel -> 401", r.status == 401)
    so.vergessen()
    r = await W["wetter_jetzt"]({})
    t = text(r)
    pruef("Wetter ohne Ortsangabe nimmt Handy-Ort", "Berlin-Mitte" in t or "Mitte" in t, t)
    pruef("Ort wurde per ort_frage geholt und gerundet",
          any(d.get("art") == "ort_frage" for d in empfangen) and so.letzter()["lat"] == round(LAT, 3),
          str(so.letzter()))
    r = await W["wo_bin_ich"]({}); pruef("wo_bin_ich", "Mitte" in text(r), text(r))
    r = await W["in_der_naehe"]({"suchwort": "Apotheke"}); pruef("in_der_naehe Apotheke", "Apotheke" in text(r), text(r)[:200])

    # eigener Ort per Adresse (oeffentlich: Rotes Rathaus)
    r = await W["ort_merken"]({"name": "Arbeit", "adresse": "Rathausstraße 15, 10178 Berlin"})
    pruef("ort_merken per Adresse", "Gemerkt: Arbeit" in text(r), text(r))
    r = await W["ort_merken"]({"name": "Zuhause"})
    pruef("ort_merken 'hier' (Handy-Ort)", "Gemerkt: Zuhause" in text(r), text(r))

    empfangen.clear()
    r = await W["ortserinnerung_anlegen"]({"text": "Milch kaufen", "ort": "Edeka"})
    pruef("Ortserinnerung Kette (Edeka)", "Milch kaufen" in text(r) and not r.get("is_error"), text(r))
    r2 = await W["ortserinnerung_anlegen"]({"text": "Müll rausbringen", "ort": "zu Hause", "wann": "ankommen"})
    pruef("Ortserinnerung eigener Ort (zu Hause)", "zu Hause" in text(r2), text(r2))
    r3 = await W["ortserinnerung_anlegen"]({"text": "Schlüssel", "ort": "Arbeit", "wann": "verlassen", "jedes_mal": True})
    pruef("Ortserinnerung verlassen/jedes Mal", "von Arbeit" in text(r3) or "Arbeit" in text(r3), text(r3))
    await asyncio.sleep(0.3)
    pruef("Draht-Hinweis 'geofences' ans Handy", any(d.get("art") == "geofences" for d in empfangen),
          str([d for d in empfangen if d.get("art") == "geofences"][-1:]))
    async with s.get(basis + "/standort/geofences", headers=kopf) as r:
        g = await r.json()
    edeka = [z for z in g["zonen"] if z["text"] == "Milch kaufen"]
    pruef("GET /standort/geofences", r.status == 200 and len(edeka) >= 1 and len(g["erinnerungen"]) == 3,
          f"{len(g['zonen'])} Zonen, Edeka-Filialen: {[z['name'] for z in edeka][:4]}, Stand {g['stand']}")
    print("    Beispielzone:", json.dumps(edeka[0], ensure_ascii=False))
    async with s.post(basis + "/standort/ausgeloest", headers=kopf,
                      json={"zone": edeka[0]["id"], "erinnerung": edeka[0]["erinnerung"], "art": "ankommen"}) as r:
        a = await r.json()
    pruef("ausgeloest -> Erinnerung", r.status == 200 and a.get("text") == "Milch kaufen" and not a.get("bleibt"), str(a))
    async with s.post(basis + "/standort/ausgeloest", headers=kopf,
                      json={"zone": edeka[-1]["id"], "art": "ankommen"}) as r:
        a2 = await r.json()
    pruef("zweite Filiale derselben Erinnerung -> schon", a2.get("schon") is True, str(a2))
    async with s.get(basis + "/standort/geofences", headers=kopf) as r:
        g2 = await r.json()
    pruef("einmalige Erinnerung ist weg, Stand gestiegen",
          not any(z["text"] == "Milch kaufen" for z in g2["zonen"]) and g2["stand"] > g["stand"], f"Stand {g2['stand']}")
    arbeit = [z for z in g2["zonen"] if z["ausloesen"] == "verlassen"][0]
    async with s.post(basis + "/standort/ausgeloest", headers=kopf, json={"zone": arbeit["id"], "art": "verlassen"}) as r:
        a3 = await r.json()
    pruef("jedes-Mal-Erinnerung bleibt", a3.get("bleibt") is True, str(a3))
    r = await W["orte_zeigen"]({}); pruef("orte_zeigen", "Zuhause" in text(r), text(r))
    r = await W["ortserinnerung_loeschen"]({"was": "Schlüssel"}); pruef("ortserinnerung_loeschen", "gelöscht" in text(r), text(r))

    r = await W["fahrzeit"]({"nach": "Potsdam Hauptbahnhof"})
    pruef("fahrzeit ab Handy-Ort", "Minuten" in text(r), text(r))

    # Losgeh-Warnung mit einem gedachten Termin -- KEIN echter Push
    gemeldet, gesagt = [], []
    beginn = (time.time() + 45 * 60)
    from datetime import datetime
    termin = {"id": "probe", "titel": "Probetermin", "ort": "Potsdam Hauptbahnhof",
              "beginn": datetime.fromtimestamp(beginn).astimezone().isoformat(timespec="minutes"),
              "ganztags": False}
    async def sagen(t): gesagt.append(t)
    w = await so.losgeh_durchgang(lambda ti, tx: gemeldet.append((ti, tx)), sagen, [termin])
    pruef("Losgeh-Warnung faellig (45 min vorher, Potsdam)", len(w) == 1 and gemeldet and gesagt,
          gemeldet[0][1] if gemeldet else str(w))
    w2 = await so.losgeh_durchgang(lambda ti, tx: gemeldet.append((ti, tx)), sagen, [termin])
    pruef("Losgeh-Warnung nur einmal je Termin", w2 == [] and len(gemeldet) == 1)
    termin2 = dict(termin, id="spaeter", beginn=datetime.fromtimestamp(time.time() + 3 * 3600).astimezone().isoformat(timespec="minutes"))
    w3 = await so.losgeh_durchgang(lambda ti, tx: gemeldet.append((ti, tx)), sagen, [termin2])
    pruef("Termin in 3 h -> noch keine Warnung", w3 == [])

    # --- Etappe 4 ---------------------------------------------------------
    async with s.post(basis + "/kamera", data=b"x") as r:
        pruef("/kamera ohne Schluessel -> 401", r.status == 401)
    f = FormData(); f.add_field("bild", b"kein bild", filename="x.jpg")
    async with s.post(basis + "/kamera", data=f, headers=kopf) as r:
        pruef("/kamera mit Nicht-Bild -> 415", r.status == 415, str(await r.json()))
    f = FormData()
    f.add_field("bild", (BILDER / "test_schild_englisch.jpg").read_bytes(), filename="a.jpg", content_type="image/jpeg")
    f.add_field("frage", "Übersetz das")
    f.add_field("bloecke", json.dumps([{"text": "NOTICE TO ALL VISITORS", "box": [0.08, 0.12, 0.7, 0.08]},
                                       {"text": "The museum will be closed on Monday,", "box": [0.08, 0.3, 0.8, 0.06]}]))
    async with s.post(basis + "/kamera", data=f, headers=kopf) as r:
        k = await r.json()
    pruef("/kamera mit Frage -> Zuruf ins Gespraech", r.status == 200 and k.get("frage_gestellt") and zurufe[-1] == ("Übersetz das", "Testhandy"), str(k))
    e = kamera.holen(k["bild"])
    from PIL import Image; import io
    im = Image.open(io.BytesIO(e["jpeg"]))
    pruef("Bild verkleinert, ohne EXIF", max(im.size) <= 1568 and not im.getexif(), f"{im.size}, {len(e['jpeg'])//1024} KB")
    from sarvis.werkzeuge import zustand_zeile
    class W0:  # Wecker ohne Eintraege
        def alle(self): return []
    z = zustand_zeile(W0())
    pruef("Vorspann nennt das frische Foto", "Foto geschickt" in z and "Übersetz das" in z, z)
    t0 = time.time()
    r = await W["kamera_ansehen"]({"nur_text": True})
    pruef("nur_text: glm-ocr liest Schild", "museum" in text(r).lower(), f"{time.time()-t0:.1f}s: " + text(r)[:300])
    r = await W["kamera_ansehen"]({})
    pruef("kamera_ansehen liefert Bildblock + Textbloecke", r["content"][0]["type"] == "image" and "1: NOTICE" in text(r), text(r)[:160])
    pruef("Vorspann ohne Foto, sobald angesehen", "Foto" not in zustand_zeile(W0()))
    empfangen.clear()
    r = await W["uebersetzung_einblenden"]({"sprache": "Deutsch", "bloecke": [
        {"nr": 1, "text": "HINWEIS AN ALLE BESUCHER"}, {"nr": 2, "text": "Das Museum ist am Montag geschlossen,"}]})
    await asyncio.sleep(0.3)
    ueber = [d for d in empfangen if d.get("art") == "kamera_ueberlagerung"]
    pruef("Uebersetzung als Ueberlagerung ans Handy", ueber and len(ueber[0]["bloecke"]) == 2, json.dumps(ueber[:1], ensure_ascii=False)[:250])

    # "schau mal" -- Server loest am Handy aus
    empfangen.clear()
    r = await W["kamera_ansehen"]({"neu": True, "grund": "Halt die Kamera auf das Typenschild"})
    await asyncio.sleep(0.5)
    aus = [d for d in empfangen if d.get("art") == "kamera_ausloesen"]
    pruef("kamera_ausloesen am Draht, Foto per POST mit nummer", aus and r["content"][0]["type"] == "image"
          and any(d.get("angenommen") for d in empfangen if d.get("art") == "_post_antwort"), str(aus[:1]))
    t0 = time.time()
    r = await W["kamera_ansehen"]({"nur_text": True})
    pruef("Typenschild lokal gelesen", "ecoTEC" in text(r) or "VC 206" in text(r), f"{time.time()-t0:.1f}s: " + text(r)[:400])
    r = await W["typenschild_blatt"]({"hersteller": "Vaillant", "typ": "ecoTEC plus VC 206/5-5", "baujahr": "2015",
                                      "funde": [{"titel": "Probe", "adresse": "https://www.vaillant.de/", "art": "anleitung"}]})
    pruef("typenschild_blatt", "Blatt" in text(r) and kamera.letztes_typenschild()["typ"].startswith("ecoTEC"), text(r))
    from sarvis import rueckfrage
    frage = rueckfrage.formulieren("foto_ablegen", {"wohin": "objekt", "objekt": "Musterhaus", "raum": "Keller"})
    pruef("Rueckfrage Objekt in Klartext", "Vaillant ecoTEC" in frage and "_" not in frage, frage)
    frage = rueckfrage.formulieren("foto_ablegen", {"wohin": "archiv", "titel": "Brief Finanzamt"})
    pruef("Rueckfrage Archiv in Klartext", frage == "Soll ich das Foto von eben als „Brief Finanzamt“ ins Archiv legen?", frage)
    # Ablage an ein ECHTES Objekt? Nur wenn eines existiert -- geschrieben wird in /tmp.
    from sarvis.netz import objekte
    try:
        liste = (await objekte.rufen("GET", "/objekte", zeit=20)).get("objekte") or []
    except Exception as x:
        liste = []; print("    objekte nicht erreichbar:", x)
    if liste:
        name = liste[0]["name"]
        r = await W["foto_ablegen"]({"wohin": "objekt", "objekt": name, "raum": "Keller"})
        pruef("foto_ablegen an Objekt (Daten nach /tmp)", "liegt jetzt bei" in text(r) and (kamera.ORDNER / "geraete.json").exists(), text(r))
        r = await W["geraete_am_objekt"]({"objekt": name}); pruef("geraete_am_objekt", "Vaillant" in text(r), text(r))
    r = await W["foto_ablegen"]({"wohin": "objekt", "objekt": "Gibt es nicht 4711"})
    pruef("foto_ablegen unbekanntes Objekt -> Liste", r.get("is_error") and "Vorhanden" in text(r), text(r)[:150])
    # Archiv: Paperless-Aufruf durch Attrappe ersetzt -- nicht ins echte Archiv.
    from sarvis.werkzeuge import archiv
    aufgerufen = {}
    echte = archiv.werkzeuge
    def attrappe(*a, **k):
        ts_ = echte(*a, **k)
        for t_ in ts_:
            if t_.name == "archiv_ablegen":
                async def h(args): aufgerufen.update(args); return {"content": [{"type": "text", "text": "(Attrappe) abgelegt"}]}
                t_.handler = h
        return ts_
    archiv.werkzeuge = attrappe
    alt_schl = config.archiv_schluessel; config.archiv_schluessel = lambda: "x"
    r = await W["foto_ablegen"]({"wohin": "archiv", "titel": "Testbrief", "absender": "Probe"})
    archiv.werkzeuge = echte; config.archiv_schluessel = alt_schl
    datei = list((TMP / "eingang").glob("*"))
    pruef("foto_ablegen Archiv: Foto in den Eingang, dann archiv_ablegen", datei and aufgerufen.get("datei") == datei[0].name
          and aufgerufen.get("titel") == "Testbrief", f"{[d.name for d in datei]} {aufgerufen}")

    handy_t.cancel(); await ws.close(); await s.close(); await ts.close()
    print(f"\n{sum(ok for _, ok in ergebnisse)}/{len(ergebnisse)} bestanden.  Daten: {TMP}")

bilder_bauen()
asyncio.run(main())
sys.exit(0 if all(ok for _, ok in ergebnisse) else 1)

"""Prueft Etappe 10 (Fotos durchsuchen) in-process -- seit 06.12.2026.

Echter aiohttp-Endpunkt, ein simuliertes Handy am Draht (dieses Skript), die
ECHTEN lokalen Modelle ueber Ollama (minicpm-v4.5, glm-ocr, bge-m3) auf
synthetisch gemalten Testbildern -- keine echten Fotos. Datenordner werden nach
/tmp umgebogen. Ortsdienste werden NICHT gefragt (Nominatim und der
Objekte-Dienst sind durch feste Antworten ersetzt).

Die Grafikkarte wird kurz benutzt (rund eine Minute). Nicht starten, waehrend
Sascha mit Sarvis spricht:

    docker logs --since 2m sarvis            # vorher: laeuft ein Gespraech?
    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \\
        python einsatz/fotos_pruefen.py
"""
import asyncio, io, json, os, re, shutil, stat, sys, tempfile, threading, time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

if "__file__" in globals():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
else:                                   # python - < einsatz/fotos_pruefen.py
    sys.path.insert(0, os.getcwd())
from aiohttp import ClientSession, FormData
from aiohttp.test_utils import TestServer
import numpy as np

from sarvis import anzeige as anzeige_modul, config, fotos as ft, rueckfrage, standort, vorrang
from sarvis.netz import blaetter, geraete, server
from sarvis.netz.traeger import NetzTraeger

TMP = Path(tempfile.mkdtemp(prefix="fotos-"))
ft.ORDNER = TMP / "fotos"
standort.ORDNER = TMP / "standort"
blaetter.VERZEICHNIS = TMP / "blaetter.json"

SCHLUESSEL = "probe-schluessel"
geraete.pruefen = lambda s: "Testhandy" if s == SCHLUESSEL else None

# --- Testbilder (gemalt, keine Fotos) ------------------------------------------
from PIL import Image, ImageDraw, ImageFont

SCHRIFT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def _f(groesse, mono=False):
    try:
        return ImageFont.truetype(MONO if mono else SCHRIFT, groesse)
    except OSError:
        return ImageFont.load_default(size=groesse)


def rotes_auto() -> Image.Image:
    b = Image.new("RGB", (1024, 768), (150, 200, 245))
    d = ImageDraw.Draw(b)
    d.rectangle([0, 520, 1024, 768], fill=(90, 90, 95))          # Strasse
    d.rectangle([0, 500, 1024, 520], fill=(200, 200, 200))       # Bordstein
    for x in range(40, 1024, 160):
        d.rectangle([x, 640, x + 80, 652], fill=(240, 240, 240))
    # Karosserie
    d.rounded_rectangle([170, 380, 860, 560], 40, fill=(210, 20, 25))
    d.polygon([(320, 380), (400, 270), (650, 270), (740, 380)], fill=(200, 15, 20))
    d.polygon([(345, 375), (415, 285), (520, 285), (520, 375)], fill=(170, 210, 235))
    d.polygon([(540, 375), (540, 285), (640, 285), (715, 375)], fill=(170, 210, 235))
    d.rectangle([830, 430, 860, 460], fill=(255, 240, 150))     # Scheinwerfer
    d.rectangle([170, 430, 195, 460], fill=(120, 0, 0))
    for cx in (330, 700):
        d.ellipse([cx - 70, 490, cx + 70, 630], fill=(25, 25, 25))
        d.ellipse([cx - 35, 525, cx + 35, 595], fill=(180, 180, 185))
    d.rectangle([450, 395, 490, 405], fill=(60, 0, 0))
    return b


def zaehler() -> Image.Image:
    b = Image.new("RGB", (1024, 768), (225, 222, 215))
    d = ImageDraw.Draw(b)
    d.rounded_rectangle([170, 120, 860, 650], 30, fill=(40, 45, 55))
    d.rounded_rectangle([200, 150, 830, 620], 20, fill=(235, 235, 230))
    d.text((260, 180), "Gaszähler G4", font=_f(44), fill=(20, 20, 20))
    d.rectangle([240, 290, 790, 400], fill=(15, 15, 15))
    ziffern = "04827,316"
    x = 255
    for i, z in enumerate(ziffern):
        if z == ",":
            d.text((x - 4, 300), ",", font=_f(80, True), fill=(255, 255, 255))
            x += 30
            continue
        farbe = (255, 255, 255) if i < 5 else (255, 60, 60)
        d.rectangle([x, 300, x + 52, 390], fill=(35, 35, 35))
        d.text((x + 3, 302), z, font=_f(80, True), fill=farbe)
        x += 60
    d.text((715, 410), "m³", font=_f(40), fill=(20, 20, 20))
    d.text((240, 470), "Qmax 6 m³/h   Nr. 7731 0042", font=_f(30), fill=(30, 30, 30))
    return b


def wiese() -> Image.Image:
    b = Image.new("RGB", (1024, 768), (110, 170, 240))
    d = ImageDraw.Draw(b)
    d.ellipse([760, 70, 900, 210], fill=(255, 230, 80))
    d.rectangle([0, 470, 1024, 768], fill=(70, 160, 60))
    d.polygon([(0, 470), (250, 330), (520, 470)], fill=(100, 130, 110))
    d.polygon([(380, 470), (700, 300), (1024, 470)], fill=(90, 120, 100))
    d.rectangle([180, 420, 210, 560], fill=(110, 70, 40))
    d.ellipse([120, 300, 270, 450], fill=(30, 120, 40))
    for x in range(20, 1024, 55):
        d.ellipse([x, 600 + (x * 7) % 90, x + 14, 614 + (x * 7) % 90], fill=(240, 240, 90))
    return b


def badezimmer() -> Image.Image:
    b = Image.new("RGB", (1024, 768), (235, 238, 240))
    d = ImageDraw.Draw(b)
    for x in range(0, 1024, 64):           # Fliesen
        for y in range(0, 520, 64):
            d.rectangle([x + 2, y + 2, x + 62, y + 62], fill=(200, 225, 235))
    d.rectangle([0, 520, 1024, 768], fill=(150, 140, 130))
    # Badewanne
    d.rounded_rectangle([60, 400, 560, 600], 40, fill=(250, 250, 250), outline=(180, 180, 180), width=4)
    d.rectangle([90, 330, 110, 410], fill=(190, 190, 195))     # Armatur
    d.rectangle([90, 330, 170, 345], fill=(190, 190, 195))
    # Waschbecken + Spiegel
    d.rectangle([700, 120, 900, 330], fill=(215, 230, 240), outline=(160, 160, 160), width=6)
    d.rounded_rectangle([680, 380, 920, 440], 20, fill=(250, 250, 250), outline=(180, 180, 180), width=4)
    d.rectangle([780, 440, 820, 600], fill=(240, 240, 240))
    d.rectangle([792, 350, 808, 385], fill=(190, 190, 195))
    # Toilette
    d.rounded_rectangle([600, 470, 680, 560], 15, fill=(250, 250, 250), outline=(180, 180, 180), width=3)
    d.ellipse([570, 540, 700, 620], fill=(250, 250, 250), outline=(180, 180, 180), width=3)
    return b


def schild() -> Image.Image:
    b = Image.new("RGB", (1024, 768), (180, 160, 140))
    d = ImageDraw.Draw(b)
    for y in range(0, 768, 40):           # Mauerwerk
        off = 0 if (y // 40) % 2 else 50
        for x in range(-50 + off, 1024, 100):
            d.rectangle([x + 2, y + 2, x + 98, y + 38], fill=(165, 90, 70))
    d.rectangle([140, 200, 880, 420], fill=(250, 245, 230), outline=(60, 40, 20), width=10)
    d.text((200, 240), "Bäckerei Sommer", font=_f(62), fill=(120, 50, 20))
    d.text((240, 345), "Frische Brötchen ab 6 Uhr", font=_f(40), fill=(60, 40, 20))
    return b


BILDER = {"auto": rotes_auto, "zaehler": zaehler, "wiese": wiese,
          "bad": badezimmer, "schild": schild}


def jpeg(bild: Image.Image, kante=512) -> bytes:
    bild = bild.copy()
    bild.thumbnail((kante, kante))
    aus = io.BytesIO()
    bild.save(aus, "JPEG", quality=85)
    return aus.getvalue()




def ts(text):
    return datetime.fromisoformat(text).timestamp()


# So, wie die App sie schickt -- mit Feldern, die NICHT gespeichert werden duerfen.
FOTOS = [
    {"id": "101", "aufgenommen": int(ts("2026-07-10T15:30") * 1000), "lat": 52.51234, "lon": 13.41987,
     "bytes": 3_400_000, "breite": 4000, "hoehe": 3000, "album": "Camera", "geaendert": "1752154200",
     "name": "IMG_20260710_153000.jpg", "pfad": "/storage/emulated/0/DCIM/Camera/IMG_20260710_153000.jpg"},
    {"id": "102", "aufgenommen": int(ts("2026-01-15T10:00") * 1000), "lat": None, "lon": None,
     "bytes": 2_100_000, "album": "Camera", "geaendert": "1768467600"},
    {"id": "103", "aufgenommen": int(ts("2025-06-01T12:00") * 1000), "lat": 52.40023, "lon": 13.05011,
     "bytes": 2_800_000, "album": "Camera", "geaendert": "1748772000"},
    {"id": "104", "aufgenommen": int(ts("2026-11-30T09:15") * 1000), "lat": 52.46612, "lon": 13.38544,
     "bytes": 2_500_000, "album": "Camera", "geaendert": "1764490500"},
    {"id": "105", "aufgenommen": int(ts("2026-12-01T08:05") * 1000), "lat": 52.40111, "lon": 13.05822,
     "bytes": 2_900_000, "album": "Camera", "geaendert": "1764572700"},
    {"id": "199", "aufgenommen": int(ts("2024-03-03T03:03") * 1000), "album": "Screenshots", "geaendert": "1"},
    {"id": "../../boese", "aufgenommen": 1},
]
BILD_ZU = {"101": rotes_auto, "102": zaehler, "103": wiese, "104": badezimmer, "105": schild}

ergebnisse = []


def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)


def text(r):
    return " | ".join(c.get("text", "") for c in r["content"] if c.get("type") == "text")


VERBOTEN = [re.compile(r"\b[a-z]+_[a-z_]+\b"), re.compile(r"\bNone\b"),
            re.compile(r"\b(?:id|nummer)\s*\d", re.I), re.compile(r"„“|\s[,?]")]


def lesbar(frage: str) -> bool:
    return not any(m.search(frage) for m in VERBOTEN)


def modus(p):
    return oct(stat.S_IMODE(os.stat(p).st_mode))


def gross_mit_gps(bild) -> bytes:
    """Wie ein Handyfoto: gross, mit EXIF samt GPS -- das muss weg."""
    from PIL import Image
    exif = Image.Exif()
    exif[0x010F] = "Testkamera"
    exif[0x8825] = {1: "N", 2: (52.0, 30.0, 0.0), 3: "E", 4: (13.0, 25.0, 0.0)}
    aus = io.BytesIO()
    bild.resize((2048, 1536)).save(aus, "JPEG", quality=80, exif=exif)
    return aus.getvalue()


async def platz_abwarten():
    """Etwas anderes belegt die Karte (z. B. ein zweites Whisper aus einem
    anderen Pruefskript)? Dann waere das Bildmodell halb auf der CPU -- warten."""
    frei = ft.vram_frei_mb()
    t_warte = time.monotonic()
    while ((frei or 0) < ft.VRAM_NOETIG_MB or [m for m in ft.geladene_modelle()
                                               if not m.startswith(ft.UNSERE_MODELLE)]) \
            and time.monotonic() - t_warte < 900:
        print(f"     (warte auf Grafikspeicher: {frei} MB frei)", flush=True)
        await asyncio.sleep(15)
        frei = ft.vram_frei_mb()
    return frei


async def main():
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    sicht_echt = anzeige_modul.Anzeige(True, traeger=traeger)
    anzeige_modul.setzen(sicht_echt)
    anzeige_modul.zielen("Testhandy")

    async def zuruf_an(t, g):
        pass
    ep = server.Endpunkt(zuruf_an=zuruf_an)
    app = ep.anwendung(traeger)
    tsrv = TestServer(app)
    await tsrv.start_server()
    basis = f"http://127.0.0.1:{tsrv.port}"
    kopf = {"X-Sarvis-Schluessel": SCHLUESSEL}
    s = ClientSession()

    # --- simuliertes Handy --------------------------------------------------
    empfangen = []
    antwort = {"foto_oeffnen": {"ergebnis": "geoeffnet"}}
    ws = await s.ws_connect(basis + "/draht")
    await ws.send_json({"schluessel": SCHLUESSEL, "kann": ["kann_fotos"]})
    w = await ws.receive_json()
    pruef("Draht-Anmeldung mit kann_fotos", w.get("art") == "willkommen")

    async def handy():
        async for m in ws:
            d = json.loads(m.data)
            empfangen.append(d)
            if d.get("art") in antwort and antwort[d["art"]] is not None:
                await ws.send_json({"art": "antwort", "nummer": d["nummer"], "inhalt": antwort[d["art"]]})
    handy_t = asyncio.create_task(handy())

    # --- Abgleich -----------------------------------------------------------
    async with s.post(basis + "/fotos/abgleich", json={"voll": True, "lauf": "a", "fotos": []}) as r:
        pruef("/fotos/abgleich ohne Schlüssel -> 401", r.status == 401)
    async with s.get(basis + "/fotos/stand", headers=kopf) as r:
        st = await r.json()
    pruef("GET /fotos/stand vor dem ersten Abgleich: voll_noetig", st.get("voll_noetig") is True
          and "noch keine Fotos" in st.get("satz", ""), str(st.get("satz")))
    async with s.post(basis + "/fotos/abgleich", headers=kopf, json={"fotos": FOTOS[:1]}) as r:
        d = await r.json()
    pruef("Änderungs-Abgleich ohne vollen -> 409 voll_noetig", r.status == 409 and d.get("voll_noetig"), str(d))
    async with s.post(basis + "/fotos/abgleich", headers=kopf, json={"voll": True, "fotos": FOTOS}) as r:
        pruef("voll ohne Laufkennung -> 400", r.status == 400)
    # erster voller Lauf: alles inkl. 199
    async with s.post(basis + "/fotos/abgleich", headers=kopf,
                      json={"voll": True, "lauf": "lauf1", "ende": True, "fotos": FOTOS}) as r:
        d = await r.json()
    pruef("voller Abgleich (6 gültig, 1 verworfen)", r.status == 200 and d["anzahl"] == 6
          and d["verworfen"] == 1 and len(d["vorschau_noetig"]) == 6, str({k: d[k] for k in ("anzahl", "verworfen")}))
    # zweiter voller Lauf in ZWEI Teilen, ohne 199 -> 199 faellt erst mit ende weg
    async with s.post(basis + "/fotos/abgleich", headers=kopf,
                      json={"voll": True, "lauf": "lauf2", "fotos": FOTOS[:3]}) as r:
        d = await r.json()
    pruef("voller Abgleich in Teilen: erster Teil löscht noch nichts", d["anzahl"] == 6 and d["geloescht"] == 0, str(d["anzahl"]))
    async with s.post(basis + "/fotos/abgleich", headers=kopf,
                      json={"voll": True, "lauf": "lauf2", "ende": True, "fotos": FOTOS[3:5]}) as r:
        d = await r.json()
    pruef("letzter Teil (ende) löscht, was im Lauf fehlte", d["anzahl"] == 5 and d["geloescht"] == 1
          and "199" not in d["vorschau_noetig"], str({k: d[k] for k in ("anzahl", "geloescht")}))
    # Frage der App (07.12.2026): leerer Aenderungs-Abgleich, nur um vorschau_noetig zu holen
    async with s.post(basis + "/fotos/abgleich", headers=kopf, json={"fotos": [], "geloescht": []}) as r:
        d = await r.json()
    pruef("leerer Änderungs-Abgleich -> 200 mit vorschau_noetig", r.status == 200 and d.get("gut")
          and d["anzahl"] == 5 and len(d["vorschau_noetig"]) == 5, str({k: d.get(k) for k in ("gut", "anzahl")}))
    db = ft.ORDNER / "index.db"
    roh_db = db.read_bytes() + (Path(str(db) + "-wal").read_bytes() if Path(str(db) + "-wal").exists() else b"")
    pruef("kein Dateiname/Pfad gespeichert", b"IMG_2026" not in roh_db and b"DCIM" not in roh_db)
    with ft._db() as v:
        z = v.execute("SELECT lat, lon FROM fotos WHERE id = '101'").fetchone()
    pruef("Ort auf ~100 m gerundet (3 Nachkommastellen)", (z["lat"], z["lon"]) == (52.512, 13.42), str(tuple(z)))
    pruef("Speicher nur für Sarvis (Ordner 700, Datenbank 600)",
          modus(ft.ORDNER) == "0o700" and modus(db) == "0o600"
          and all(modus(p) == "0o600" for p in ft.ORDNER.glob("index.db-*")),
          f"{modus(ft.ORDNER)} / {modus(db)} / {[modus(p) for p in ft.ORDNER.glob('index.db-*')]}")

    # --- Vorschauen ---------------------------------------------------------
    async def hochladen(kennung, daten, typ="image/jpeg"):
        f = FormData()
        f.add_field("id", kennung)
        f.add_field("bild", daten, filename="v.jpg", content_type=typ)
        async with s.post(basis + "/fotos/vorschau", headers=kopf, data=f) as r:
            return r.status, await r.json()
    st_, d = await hochladen("101", gross_mit_gps(rotes_auto()))
    pfad = ft._vorschau_pfad("Testhandy", "101")
    from PIL import Image
    with Image.open(pfad) as b:
        groesse, exif = b.size, dict(b.getexif())
    pruef("Vorschau: verkleinert auf 512 px, EXIF/GPS weg, Datei 600",
          st_ == 200 and max(groesse) == 512 and not exif and modus(pfad) == "0o600"
          and modus(pfad.parent) == "0o700", f"{st_} {groesse} exif={exif} {modus(pfad)}")
    for k in ("102", "103", "104", "105"):
        st_, d = await hochladen(k, jpeg(BILD_ZU[k]()))
    pruef("alle Vorschauen da", st_ == 200 and d["vorschau_offen"] == 0, str(d))
    st_, d = await hochladen("999", jpeg(wiese()))
    pruef("Vorschau zu unbekanntem Foto -> 404", st_ == 404, str(d))
    st_, d = await hochladen("103", b"kein bild", "text/plain")
    pruef("kein Bild -> 415", st_ == 415, str(d))
    st_, d = await hochladen("103", b"\xff\xd8\xff" + b"x" * (ft.VORSCHAU_MAX + 10))
    pruef("zu groß -> 413", st_ == 413, str(d))

    # --- Beschreiben mit den echten Modellen ---------------------------------
    vorrang._zuletzt = time.monotonic() - 3600   # niemand spricht
    vorrang.stopp_signal().clear()
    frei = await platz_abwarten()
    print(f"     (Grafikspeicher frei: {frei} MB, geladen: {ft.geladene_modelle()})", flush=True)
    t0 = time.perf_counter()
    zeiten = {"beschreiben": [], "lesen": [], "einbetten": 0.0}
    for _ in range(3):
        e = ft.haeppchen(vorrang.stopp_signal())
        zeiten["beschreiben"] += e["sek_beschreiben"]
        zeiten["lesen"] += e["sek_lesen"]
        zeiten["einbetten"] += e["sek_einbetten"]
        if not ft.arbeit_da():
            break
    gesamt_s = time.perf_counter() - t0
    ft.entladen()
    st = ft.stand()
    pruef("alle 5 Testbilder beschrieben, gelesen, eingebettet", st["beschrieben"] == 5 and st["offen"] == 0,
          str({k: st[k] for k in ("gesamt", "beschrieben", "offen", "uebersprungen")}))
    b = zeiten["beschreiben"]
    print(f"     Zeit: gesamt {gesamt_s:.1f} s für 5 Bilder inkl. Laden; je Bild beschreiben "
          f"{', '.join(f'{x:.1f}' for x in b)} s (Mittel ohne erstes {np.mean(b[1:]) if len(b) > 1 else 0:.1f} s), "
          f"Text lesen {', '.join(f'{x:.1f}' for x in zeiten['lesen'])} s, einbetten alle {zeiten['einbetten']:.1f} s; "
          f"Schätzung je Bild {st['sekunden_je_bild']} s", flush=True)
    with ft._db() as v:
        z = {r["id"]: dict(r) for r in v.execute("SELECT id, satz, stichwoerter, text FROM fotos")}
    for k in sorted(z):
        print(f"     {k}: {z[k]['satz']} | {z[k]['stichwoerter']} | Text: {' '.join(z[k]['text'].split())[:80]}", flush=True)
    a = ft.falten(z["101"]["satz"] + " " + z["101"]["stichwoerter"])
    pruef("minicpm erkennt das rote Auto", "rot" in a and "auto" in a, z["101"]["satz"])
    pruef("glm-ocr liest den Zählerstand", "4827" in z["102"]["text"].replace(" ", "") and "316" in z["102"]["text"],
          " ".join(z["102"]["text"].split())[:80])
    pruef("Schild: Text gelesen", "sommer" in ft.falten(z["105"]["text"]), " ".join(z["105"]["text"].split())[:60])
    pruef("Bild ohne Schrift: kein Texterkennungslauf", not z["103"]["text"])

    # --- Suchen -------------------------------------------------------------
    def ids(e):
        return [t["id"] for t in e["treffer"]]
    e = ft.suchen("Zählerstand")
    pruef("„Zählerstand“ findet den Zähler zuerst", ids(e)[:1] == ["102"], f"{ids(e)} {[t['wert'] for t in e['treffer']]}")
    e = ft.suchen("rotes Auto")
    pruef("„rotes Auto“ findet das Auto (und nur das)", ids(e) == ["101"], f"{ids(e)} {[t['wert'] for t in e['treffer']]}")
    e = ft.suchen("Badezimmer mit Badewanne")
    pruef("„Badezimmer mit Badewanne“ findet das Bad zuerst", ids(e)[:1] == ["104"], f"{ids(e)} {[t['wert'] for t in e['treffer']]}")
    e = ft.suchen("Bäckerei")
    pruef("„Bäckerei“ findet das Schild (über den gelesenen Text)", ids(e)[:1] == ["105"], f"{ids(e)} {[t['wert'] for t in e['treffer']]}")
    winter = (ts("2025-12-01T00:00"), ts("2026-03-01T00:00"))
    e = ft.suchen("Zählerstand", *winter)
    pruef("Zeitfilter „letzter Winter“ + Zählerstand", ids(e) == ["102"], str(ids(e)))
    e = ft.suchen("Zählerstand", ts("2026-06-01T00:00"), ts("2026-09-01T00:00"))
    pruef("Zeitfilter Sommer: kein Zähler", "102" not in ids(e), str(ids(e)))
    e = ft.suchen("", ts("2026-11-24T00:00"), ts("2026-12-07T00:00"))
    pruef("ohne Inhalt, nur Zeit: neueste zuerst", ids(e) == ["105", "104"], str(ids(e)))

    # --- Werkzeuge ----------------------------------------------------------
    from sarvis.werkzeuge import fotos as fw
    fw.OEFFNEN_WARTEN_S = 2.0
    W = {t.name: t.handler for t in fw.werkzeuge()}
    # Ortsdienste ersetzen: nichts geht ins Netz.
    gefragt_osm = []

    def osm(weg, params):
        gefragt_osm.append(params.get("q"))
        if params.get("q", "").lower() == "potsdam":
            return [{"lat": "52.4009", "lon": "13.0591", "name": "Potsdam",
                     "boundingbox": ["52.3418", "52.5146", "12.8867", "13.1683"]}]
        return []
    standort._nominatim = osm
    fw._objekt_namen = lambda: ["Borussiastr. 62a"]
    standort.adresse_suchen = lambda t, nahe=None: (52.4662, 13.3855, "Borussiastraße 62a, Berlin") \
        if "borussia" in t.lower() else None

    empfangen.clear()
    r = await W["fotos_suchen"]({"was": "Zählerstand", "von": "2025-12-01", "bis": "2026-02-28"})
    await asyncio.sleep(0.3)
    blatt = [d for d in empfangen if d.get("art") == "blatt"]
    pruef("fotos_suchen: Treffer + Blatt mit Vorschauen ans Handy",
          blatt and blatt[0]["sorte"] == "html" and blatt[0]["adresse"].startswith("/blatt/")
          and "ähler" in text(r), text(r)[:200])
    pruef("Antwort an den Kopf nennt den gelesenen Zählerstand", "4827" in text(r).replace(" ", ""), text(r)[:300])
    if blatt:
        async with s.get(basis + blatt[0]["adresse"]) as rr:
            html = await rr.text()
        pruef("Blatt abrufbar: Vorschau als data:-Bild, Link sarvis-foto://oeffnen?id=102",
              rr.status == 200 and "data:image/jpeg;base64," in html and "sarvis-foto://oeffnen?id=102" in html,
              f"{rr.status} {len(html)} Zeichen")
        dateien = list((ft.ORDNER / "blaetter").glob("*.html"))
        pruef("Ergebnisblatt liegt im Fotoordner mit 600", dateien and all(modus(p) == "0o600" for p in dateien))
    r = await W["fotos_suchen"]({"ort": "Potsdam"})
    pruef("Ort „Potsdam“ (OSM-Bereich): Schild und Wiese", sorted(t["id"] for t in ft._letzte) == ["103", "105"], text(r)[:160])
    r = await W["fotos_suchen"]({"ort": "Potsdam", "von": "2026-11-24", "bis": "2026-12-06"})
    pruef("„Fotos von letzter Woche in Potsdam“", [t["id"] for t in ft._letzte] == ["105"], text(r)[:160])
    r = await W["fotos_suchen"]({"was": "Bad", "ort": "Borussiastraße"})
    pruef("„Fotos vom Bad bei der Borussiastraße“ (Raumscan-Objekt)",
          [t["id"] for t in ft._letzte] == ["104"] and "Borussiastr. 62a" in text(r), text(r)[:160])
    pruef("nach außen ging nur der gesprochene Ortsname", gefragt_osm == ["Potsdam", "Potsdam"], str(gefragt_osm))
    standort.ort_setzen("zuhause", 52.5125, 13.4199, 200)
    r = await W["fotos_suchen"]({"ort": "zuhause"})
    pruef("eigener Ort „zuhause“", [t["id"] for t in ft._letzte] == ["101"], text(r)[:120])
    r = await W["fotos_suchen"]({"was": "rotes Auto"})
    pruef("Werkzeug: „das Bild mit dem roten Auto“", [t["id"] for t in ft._letzte] == ["101"], text(r)[:120])

    empfangen.clear()
    r = await W["foto_oeffnen"]({"nummer": 1})
    befehl = [d for d in empfangen if d.get("art") == "foto_oeffnen"]
    pruef("foto_oeffnen -> „foto_oeffnen“ mit Kennung ans Handy",
          befehl and befehl[0]["foto"] == "101" and set(befehl[0]) == {"art", "nummer", "foto"}
          and "offen" in text(r) and not r.get("is_error"), f"{befehl[:1]} -> {text(r)}")
    antwort["foto_oeffnen"] = {"ergebnis": "nicht_gefunden"}
    r = await W["foto_oeffnen"]({"nummer": 1})
    pruef("Handy: Foto weg -> ehrlich", r.get("is_error") and "nicht mehr" in text(r), text(r))
    antwort["foto_oeffnen"] = None
    r = await W["foto_oeffnen"]({"nummer": 1})
    pruef("Handy antwortet nicht -> ehrlich", r.get("is_error") and "nicht geantwortet" in text(r), text(r))
    r = await W["foto_oeffnen"]({"nummer": 7})
    pruef("Nummer außerhalb der Liste", r.get("is_error"), text(r))
    r = await W["foto_ansehen"]({"nummer": 1})
    bild = [c for c in r["content"] if c.get("type") == "image"]
    pruef("foto_ansehen: genau EIN Bild an den Kopf", len(bild) == 1 and bild[0]["mimeType"] == "image/jpeg", text(r))
    r = await W["fotos_stand"]({})
    pruef("fotos_stand in Klartext", "5 von 5 Fotos sind beschrieben" in text(r) and lesbar(text(r)), text(r))

    # --- Vorrang: ein Gespraech beginnt, waehrend beschrieben wird -------------
    with ft._db() as v:
        v.execute("UPDATE fotos SET satz = NULL, vektor = NULL, ocr_offen = 0 WHERE id IN ('103', '104')")
    ft.RUHE_NACHT_S = ft.RUHE_TAG_S = 0.5
    ft.TAKT_S = 0.5
    ft.entladen()
    await platz_abwarten()
    vorrang._zuletzt = time.monotonic() - 3600
    ok, grund = ft.darf_arbeiten()
    pruef("lange still -> darf arbeiten", ok, grund)
    arbeiter = ft.Arbeiter()
    ft._arbeiter = arbeiter
    arbeiter.start()
    t0 = time.monotonic()
    while time.monotonic() - t0 < 90 and not any(m.startswith(ft.BILD_MODELL) for m in ft.geladene_modelle()):
        await asyncio.sleep(0.2)
    await asyncio.sleep(1.0)            # mitten im ersten Bild
    pruef("Takt beschreibt im Hintergrund", arbeiter.zustand == "beschreibt Fotos", arbeiter.zustand)
    ft.RUHE_NACHT_S = ft.RUHE_TAG_S = 3600
    t_start = time.monotonic()
    sicht_echt.zustand(anzeige_modul.DENKT)   # wie main.py beim Zuruf
    while time.monotonic() - t_start < 20 and not arbeiter.zustand.startswith("zurückgestellt"):
        await asyncio.sleep(0.05)
    t_ab = time.monotonic() - t_start
    while time.monotonic() - t_start < 30 and any(m.startswith(ft.UNSERE_MODELLE) for m in ft.geladene_modelle()):
        await asyncio.sleep(0.1)
    t_frei = time.monotonic() - t_start
    pruef("Gespräch beginnt -> Beschreibung bricht ab und Modelle sind aus dem Grafikspeicher",
          arbeiter.zustand.startswith("zurückgestellt") and not any(
              m.startswith(ft.UNSERE_MODELLE) for m in ft.geladene_modelle()),
          f"abgebrochen nach {t_ab:.2f} s, Grafikspeicher frei nach {t_frei:.2f} s")
    print(f"     Rückzug: abgebrochen nach {t_ab:.2f} s, Modelle entladen nach {t_frei:.2f} s", flush=True)
    ok, grund = ft.darf_arbeiten()
    pruef("direkt danach: darf nicht arbeiten", not ok and "nicht gesprochen" in grund, grund)
    await asyncio.sleep(1.5)
    pruef("während des Gesprächs startet der Takt nicht neu",
          not any(m.startswith(ft.BILD_MODELL) for m in ft.geladene_modelle()), str(ft.geladene_modelle()))
    from sarvis.ohren import Ohren
    vorrang._zuletzt = time.monotonic() - 3600
    Ohren.hoeren(SimpleNamespace(modell=SimpleNamespace(transcribe=lambda *a, **k: ([], None))),
                 np.zeros(16000, dtype=np.float32))
    pruef("Whisper (Weckwort/Zuruf) meldet die Grafikkarte belegt", vorrang.seit_belegt() < 1.0)
    # Nachts nach 2 Minuten Stille, tagsueber erst nach 15 -- mit echtem Grafikspeicher.
    await platz_abwarten()
    ft.RUHE_NACHT_S, ft.RUHE_TAG_S = 120.0, 900.0
    vorrang._zuletzt = time.monotonic() - 300
    nacht, _ = ft.darf_arbeiten(datetime(2026, 12, 7, 3, 0))
    tag, _ = ft.darf_arbeiten(datetime(2026, 12, 7, 15, 0))
    pruef("nachts nach 5 min Stille ja, tagsüber nein", nacht and not tag, f"nachts {nacht}, tags {tag}")
    # Rest fertig machen (ohne Takt), damit nichts halb liegen bleibt
    vorrang._zuletzt = time.monotonic() - 3600
    ft.RUHE_NACHT_S = ft.RUHE_TAG_S = 3600     # Takt bleibt aus
    vorrang.stopp_signal().clear()
    while ft.arbeit_da():
        try:
            ft.haeppchen(vorrang.stopp_signal())
        except ft.KeinPlatz:
            ft.entladen()
            await platz_abwarten()
    ft.entladen()
    pruef("nach dem Rückzug weitergemacht: wieder alles beschrieben", ft.stand()["offen"] == 0)

    # --- Aenderungen, Loeschen ---------------------------------------------------
    async with s.post(basis + "/fotos/abgleich", headers=kopf, json={
            "fotos": [dict(FOTOS[0], geaendert="1752159999")], "geloescht": ["103"]}) as r:
        d = await r.json()
    pruef("Änderung (Bild bearbeitet) + Löschung", d.get("geaendert") == 1 and d.get("geloescht") == 1
          and d["vorschau_noetig"] == ["101"] and not ft._vorschau_pfad("Testhandy", "103").exists()
          and not ft._vorschau_pfad("Testhandy", "101").exists(), str({k: d.get(k) for k in ("geaendert", "geloescht", "vorschau_noetig")}))
    pruef("Gelöschtes ist nicht mehr zu finden", "103" not in [t["id"] for t in ft.suchen("Wiese mit Baum")["treffer"]])
    async with s.get(basis + "/fotos/stand", headers=kopf) as r:
        st = await r.json()
    pruef("GET /fotos/stand mit Satz", st["gesamt"] == 4 and st["vorschau_fehlt"] == 1 and "Vorschau" in st["satz"], st["satz"])
    frage = rueckfrage.formulieren("fotos_vergessen", {})
    pruef("Rückfrage zum Löschen in Klartext", lesbar(frage) and "Handy bleiben" in frage, frage)
    pruef("Löschen fragt immer, nie per Freigabe auf Zeit",
          config.WERKZEUG_STUFEN["fotos_vergessen"] == "fragen" and "fotos_vergessen" in config.FREIGABE_NIE)
    async with s.post(basis + "/fotos/loeschen", headers=kopf, json={}) as r:
        d = await r.json()
    pruef("POST /fotos/loeschen -> Index und Vorschauen weg", d.get("geloescht") == 4
          and not list((ft.ORDNER / "vorschau").rglob("*.jpg")) and ft.stand()["gesamt"] == 0, str(d))
    async with s.post(basis + "/fotos/abgleich", headers=kopf, json={"voll": True, "lauf": "x", "ende": True, "fotos": FOTOS[:2]}) as r:
        pass
    # Frage der App (07.12.2026): "Ort mitschicken" aus -> voller Abgleich ohne lat/lon
    with ft._db() as v:
        mit_ort = v.execute("SELECT COUNT(*) FROM fotos WHERE lat IS NOT NULL").fetchone()[0]
    ohne = [{k: w for k, w in f.items() if k not in ("lat", "lon")} for f in FOTOS[:2]]
    async with s.post(basis + "/fotos/abgleich", headers=kopf,
                      json={"voll": True, "lauf": "y", "ende": True, "fotos": ohne}) as r:
        d = await r.json()
    with ft._db() as v:
        rest = v.execute("SELECT COUNT(*) FROM fotos WHERE lat IS NOT NULL OR lon IS NOT NULL").fetchone()[0]
    pruef("Ort aus: voller Abgleich ohne lat/lon löscht gespeicherte Orte",
          mit_ort > 0 and rest == 0 and d["anzahl"] == 2, f"vorher {mit_ort}, nachher {rest}")
    empfangen.clear()
    r = await W["fotos_vergessen"]({})
    await asyncio.sleep(0.3)
    pruef("fotos_vergessen per Sprache -> „fotos_geloescht“ ans Handy",
          "2 Fotos" in text(r) and any(d.get("art") == "fotos_geloescht" for d in empfangen), text(r))

    # Kennzeichen statt Wortlaut (07.12.2026): keine Fotos -> hinweis am Antwort-Eintrag
    from sarvis import anzeige as anz
    anz.antwort_merkmale_nehmen()
    await W["fotos_stand"]({})
    pruef("Keine Fotos -> Kennzeichen hinweis: fotosuche_aus", anz.antwort_merkmale_nehmen()
          == {"hinweis": "fotosuche_aus"})
    await W["fotos_suchen"]({"was": "Auto"})
    pruef("… auch bei fotos_suchen", anz.antwort_merkmale_nehmen() == {"hinweis": "fotosuche_aus"})

    handy_t.cancel()
    await ws.close()
    await s.close()
    await tsrv.close()


try:
    asyncio.run(main())
finally:
    ft.entladen()
    shutil.rmtree(TMP, ignore_errors=True)

gut = sum(1 for _, ok in ergebnisse if ok)
print(f"\n{gut} von {len(ergebnisse)} bestanden.")
sys.exit(0 if gut == len(ergebnisse) else 1)

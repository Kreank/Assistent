"""Prueft Etappe 9 (Live-Dolmetscher) in-process -- seit 06.12.2026.

ECHT, nicht nachgestellt: echter aiohttp-Endpunkt mit echtem Draht, ein
simuliertes Handy (dieses Skript) mit `kann_dolmetscher`, das Aufnahmen
als `sprache` schickt und mitschreibt, was zurueckkommt. Das Testaudio
erzeugen Sarvis' eigene Piper-Stimmen (Deutsch: thorsten, sonst die
Dolmetscher-Stimmen), es laeuft durch ein eigenes Whisper (GPU, kurz),
die Uebersetzung macht wirklich der Kopf (Claude Haiku, ohne Sitzungs-
speicher), und der Ton geht ueber den echten Netz-Lautsprecher ans
simulierte Handy. Gemessen wird die Zeit vom Abschicken der Aufnahme bis
zum ersten Ton am Handy.

Nichts geht an ein echtes Geraet, der laufende Dienst wird nicht
beruehrt, der Gespraechsverlauf ist ein Platzhalter (eine Liste), und am
Ende wird geprueft, dass Gedaechtnis und Sitzungsablage unveraendert sind
und im Protokoll kein gesprochener Satz steht.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \
        python einsatz/dolmetscher_pruefen.py
"""
import asyncio
import io
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

from sarvis import anzeige as anzeige_modul, config  # noqa: E402
from sarvis import dolmetscher as dm  # noqa: E402
from sarvis.netz import geraete, server  # noqa: E402
from sarvis.netz.klang_netz import NetzLautsprecher  # noqa: E402
from sarvis.netz.traeger import NetzTraeger  # noqa: E402

SCHLUESSEL = {"probe-handy": "Testhandy"}
geraete.pruefen = lambda s: SCHLUESSEL.get(s)

ergebnisse = []
ECHT_STDOUT = sys.stdout


class Mitschrift(io.TextIOBase):
    """Alles, was gedruckt wird -- um am Ende zu pruefen, dass kein
    gesprochener Satz im Protokoll landet."""
    def __init__(self):
        self.teile = []

    def write(self, s):
        self.teile.append(s)
        return ECHT_STDOUT.write(s)

    def flush(self):
        ECHT_STDOUT.flush()


MITSCHRIFT = Mitschrift()


def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)


def aehnlich(a: str, b: str) -> float:
    wa, wb = dm._worte(a), dm._worte(b)
    return len(wa & wb) / max(1, len(wb))


SAETZE = {
    "de": ["Guten Tag, ich suche den Hausmeister. Wissen Sie, wo er wohnt?",
           "Können Sie ihm bitte sagen, dass die Heizung im Keller tropft?"],
    "en": ["Yes, he lives on the second floor, but he is not at home right now.",
           "Sure, I will tell him tonight when he comes back."],
    "pl": ["Dzień dobry, czy może mi pan pomóc? Szukam dworca."],
    "tr": ["Merhaba, bana yardım edebilir misiniz? Tren istasyonunu arıyorum."],
    "ru": ["Здравствуйте, вы можете мне помочь? Я ищу вокзал."],
    "ar": ["مرحبا، هل يمكنك مساعدتي؟ أنا أبحث عن محطة القطار."],
}


def schnappschuss(ordner: Path) -> dict:
    """Dateien und Stand eines Ordners -- fuer 'nichts geschrieben'."""
    aus = {}
    if not ordner.exists():
        return aus
    for p in ordner.rglob("*"):
        if p.is_file():
            st = p.stat()
            aus[str(p)] = (st.st_size, st.st_mtime_ns)
    return aus


async def main():
    sys.stdout = MITSCHRIFT
    schleife = asyncio.get_running_loop()
    gedaechtnis_vorher = schnappschuss(config.DATEN / "gedaechtnis")
    verlauf_ordner = Path(os.environ.get("SARVIS_VERLAUF") or
                          (config.DATEN / "home/.claude/projects"))
    sitzungen_vorher = schnappschuss(verlauf_ordner)

    # --- Ohren, Stimmen, Lautsprecher ------------------------------------
    from sarvis.mund import Mund
    from sarvis.ohren import Ohren
    t = time.perf_counter()
    ohren = Ohren()
    mund = Mund()
    print(f"(geladen in {time.perf_counter() - t:.1f}s)")
    from piper import PiperVoice
    thorsten = PiperVoice.load(config.DATEN / "stimmen" / "de_DE-thorsten-medium.onnx")

    def testaudio(text: str, sprache: str) -> np.ndarray:
        if sprache == "de":
            teile = [b.audio_float_array for b in thorsten.synthesize(text)]
            rate = thorsten.config.sample_rate
        else:
            p, rate = dm.kern.stimmen.sprechen(text, sprache)
            teile = [p]
        ton = dm.resample(np.concatenate(teile), rate, 16000)
        # etwas Stille davor/danach wie bei einer echten Aufnahme
        stille = np.zeros(4000, dtype="float32")
        return np.concatenate([stille, ton * 0.8, stille])

    traeger = NetzTraeger(schleife)
    anzeige = anzeige_modul.Anzeige(True, traeger=traeger)
    anzeige_modul.setzen(anzeige)
    lautsprecher = NetzLautsprecher(traeger)

    class FalscherHorcher:
        def __init__(self):
            self.pausen = []

        def pause(self, an):
            self.pausen.append(bool(an))

    horcher = FalscherHorcher()
    verlauf = []                 # statt gespraeche.db
    beschaeftigt = {"jetzt": False}
    dm.kern.einrichten(ohren=ohren, mund=mund, lautsprecher=lambda: lautsprecher,
                       horcher=horcher, eintragen=verlauf.append,
                       beschaeftigt=lambda: beschaeftigt["jetzt"])

    # --- main.Sarvis-Wege mit einem Platzhalter-Wirt ---------------------
    from sarvis.main import Sarvis

    class Wirt:
        pass
    wirt = Wirt()
    wirt.ohren = ohren
    wirt.anzeige = anzeige
    wirt.schlange = asyncio.Queue()
    wirt._antwort_an = lambda g: None

    async def sprache_an(proben, geraet):
        await Sarvis._sprache_vom_netz(wirt, proben, geraet)

    async def zuruf_an(text, geraet):
        await Sarvis._zuruf_vom_netz(wirt, text, geraet)

    ep = server.Endpunkt(zuruf_an=zuruf_an, sprache_an=sprache_an)
    app = ep.anwendung(traeger)
    ts = TestServer(app)
    await ts.start_server()
    s = ClientSession()
    ws = await s.ws_connect(f"http://127.0.0.1:{ts.port}/draht")
    await ws.send_json({"schluessel": "probe-handy", "kann": ["kann_dolmetscher"]})
    w = await ws.receive_json()
    pruef("Testhandy mit kann_dolmetscher angemeldet", w.get("art") == "willkommen")

    bekam = []                   # (zeit, nachricht)

    async def handy_liest():
        async for m in ws:
            try:
                d = json.loads(m.data)
            except Exception:
                continue
            bekam.append((time.perf_counter(), d))
    leser = asyncio.create_task(handy_liest())

    def seit(i, art=None, **gleich):
        return [(t, d) for t, d in bekam[i:] if (art is None or d.get("art") == art)
                and all(d.get(k) == v for k, v in gleich.items())]

    async def warte_auf(i, art, frist=40.0, **gleich):
        bis = time.perf_counter() + frist
        while time.perf_counter() < bis:
            treffer = seit(i, art, **gleich)
            if treffer:
                return treffer[0]
            await asyncio.sleep(0.05)
        return None

    async def sprechen_lassen(text, sprache):
        """Aufnahme schicken, auf Uebersetzung und ersten Ton warten.
        (nachricht_uebersetzt, sekunden_bis_erster_ton)"""
        audio = testaudio(text, sprache)
        roh = np.clip(audio * 32768, -32768, 32767).astype("<i2").tobytes()
        import base64
        i = len(bekam)
        t0 = time.perf_counter()
        await ws.send_json({"art": "sprache", "rate": 16000,
                            "daten": base64.b64encode(roh).decode()})
        ue = await warte_auf(i, "dolmetscher_satz", stufe="uebersetzt")
        if ue is None:
            fehler = seit(i, "dolmetscher_satz", stufe="fehler")
            return (fehler[0][1] if fehler else None), None
        j = bekam.index(ue)
        ton = await warte_auf(j, "ton", frist=20)
        erster = (ton[0] - t0) if ton else None
        # bis der Ton verklungen ist (der Dolmetscher arbeitet der Reihe nach)
        await asyncio.sleep(0.2)
        while horcher.pausen and horcher.pausen[-1]:
            await asyncio.sleep(0.1)
        return ue[1], erster

    # --- 1. Endbefehle als Text (alle Sprachen) --------------------------
    for satz, soll in (("Dolmetscher aus", True), ("Hey Sarvis, Dolmetscher aus.", True),
                       ("Danke, fertig!", True), ("Stop translating, please.", True),
                       ("Thank you, we're done.", True), ("Koniec tłumaczenia.", True),
                       ("Çeviriyi durdur.", True), ("Стоп перевод.", True),
                       ("أوقف الترجمة", True),
                       ("Danke, fertig ist das Bad aber noch lange nicht, da fehlt noch die Wand.", False),
                       ("Danke für die Hilfe.", False), ("I'm done with the kitchen.", False)):
        pruef(f"Endbefehl erkannt={soll}: {satz[:40]}", dm.ist_ende(satz) == soll)

    # --- 2. Werkzeug: an -------------------------------------------------
    from sarvis.werkzeuge import dolmetscher as wz
    W = {t.name: t.handler for t in wz.werkzeuge()}
    pruef("Werkzeug dolmetscher gebaut, Stufe still",
          "dolmetscher" in W and config.WERKZEUG_STUFEN.get("dolmetscher") == "still")
    r = await W["dolmetscher"]({"tun": "an", "sprache": "xx"})
    pruef("unbekannte Sprache ehrlich abgelehnt", r.get("is_error") and "Möglich sind" in
          r["content"][0]["text"], r["content"][0]["text"])
    anzeige_modul.zielen("Testhandy")
    i = len(bekam)
    beschaeftigt["jetzt"] = True       # Sarvis sagt gerade "Dolmetscher läuft"
    r = await W["dolmetscher"]({"tun": "an", "sprache": "en"})
    txt = r["content"][0]["text"]
    pruef("Werkzeug startet Deutsch–Englisch", not r.get("is_error") and "Deutsch–Englisch" in txt
          and "kurzen deutschen Satz" in txt, txt)
    z = await warte_auf(i, "dolmetscher", zustand="an", frist=5)
    pruef("Draht: dolmetscher an mit Paar, Namen, Stimmen, Gruß",
          z and z[1]["paar"] == ["de", "en"] and z[1]["stimme"] == {"de": True, "en": True}
          and z[1]["namen"]["en"] == "English" and z[1]["hinweis"]["en"].startswith("Hello"),
          json.dumps(z[1], ensure_ascii=False)[:200] if z else "nichts")
    await asyncio.sleep(1.5)
    pruef("Gruß wartet, bis Sarvis' eigene Antwort durch ist", not seit(i, "ton"))
    beschaeftigt["jetzt"] = False
    gruss = await warte_auf(i, "ton", frist=30)
    pruef("Gruß ans Gegenüber auf Englisch gesprochen (Ton am Handy)", gruss is not None)
    while horcher.pausen and horcher.pausen[-1]:
        await asyncio.sleep(0.1)
    pruef("Horcher während des Tons angehalten und danach wieder offen",
          horcher.pausen[:2] == [True, False], str(horcher.pausen))

    # --- 3. echte Sätze: Deutsch <-> Englisch -----------------------------
    zeiten = []
    for sprache in ("de", "en", "de", "en"):
        text = SAETZE[sprache][0 if len([z for z in zeiten if z[0] == sprache]) == 0 else 1]
        d, erster = await sprechen_lassen(text, sprache)
        ziel = "en" if sprache == "de" else "de"
        ok = (d and d.get("stufe") == "uebersetzt" and d["von"] == sprache and d["nach"] == ziel
              and d.get("uebersetzung") and aehnlich(d["original"], text) >= 0.6
              and erster is not None)
        pruef(f"{sprache}>{ziel}: erkannt, übersetzt, Ton ({erster or 0:.2f}s bis erster Ton)", ok,
              f"{d.get('original') if d else ''} => {d.get('uebersetzung') if d else ''}")
        zeiten.append((sprache, erster, dict(dm.kern.messungen[-1]) if dm.kern.messungen else {}))
    erkannt = seit(0, "dolmetscher_satz", stufe="erkannt")
    pruef("je Satz erst 'erkannt' (Original), dann 'uebersetzt'", len(erkannt) >= 4)
    pruef("Richtung im Draht", {d["richtung"] for _, d in erkannt} == {"de_zu_fremd", "fremd_zu_de"})

    # --- 4. Getippt im Modus -> übersetzt, nicht an den Kopf -------------
    i = len(bekam)
    await ws.send_json({"art": "zuruf", "text": "Vielen Dank für Ihre Hilfe."})
    d = await warte_auf(i, "dolmetscher_satz", stufe="uebersetzt", frist=20)
    pruef("getippte Zeile wird übersetzt (de>en), Kopf bekommt nichts",
          d and d[1]["nach"] == "en" and wirt.schlange.empty(),
          d[1].get("uebersetzung") if d else "")
    await asyncio.sleep(0.3)
    while horcher.pausen and horcher.pausen[-1]:
        await asyncio.sleep(0.1)
    i = len(bekam)
    await ws.send_json({"art": "dolmetscher", "tun": "text", "sprache": "en",
                        "text": "You're welcome, have a nice day."})
    d = await warte_auf(i, "dolmetscher_satz", stufe="uebersetzt", frist=20)
    pruef("App-Textfeld der Gegenüber-Hälfte (en>de)", d and d[1]["von"] == "en"
          and d[1]["nach"] == "de", d[1].get("uebersetzung") if d else "")
    await asyncio.sleep(0.3)
    while horcher.pausen and horcher.pausen[-1]:
        await asyncio.sleep(0.1)

    # --- 5. Dauerstrom über den echten Horcher (Umleitung) ---------------
    from sarvis.weckwort import Horcher

    class StummerHorch:
        quelle = "Testhandy"
        def senden_pausieren(self, an): pass

    wecker_gerufen = []
    h = Horcher(ohren, wecker_gerufen.append, horch=StummerHorch())
    h.umleitung = dm.kern.aus_horcher
    i = len(bekam)
    geweckt = await asyncio.to_thread(h._deuten, [testaudio(SAETZE["en"][1], "en")],
                                      time.perf_counter())
    d = await warte_auf(i, "dolmetscher_satz", stufe="uebersetzt")
    pruef("Dauerstrom: Horcher leitet um, kein Weckwort nötig, kein Zuruf an den Kopf",
          geweckt and not wecker_gerufen and d and d[1]["von"] == "en",
          d[1].get("uebersetzung") if d else "")
    await asyncio.sleep(0.3)
    while horcher.pausen and horcher.pausen[-1]:
        await asyncio.sleep(0.1)

    # --- 6. Echo: die eigene Übersetzung kommt durchs Mikrofon zurück ----
    letzte = [x for _, x in seit(0, "dolmetscher_satz", stufe="uebersetzt")][-1]
    vorher = dm.kern.saetze
    i = len(bekam)
    echo = testaudio(letzte["uebersetzung"], letzte["nach"])
    import base64
    await ws.send_json({"art": "sprache", "rate": 16000, "daten": base64.b64encode(
        np.clip(echo * 32768, -32768, 32767).astype("<i2").tobytes()).decode()})
    await asyncio.sleep(4)
    pruef("eigene Stimme (Echo) wird verworfen, nicht zurückübersetzt",
          dm.kern.saetze == vorher and not seit(i, "dolmetscher_satz"))

    # --- 7. Nachverbinden: App bekommt den Zustand neu -------------------
    i = len(bekam)
    dm.kern.zustand_senden("Testhandy")
    z = await warte_auf(i, "dolmetscher", zustand="an", frist=3)
    pruef("Zustand nach Neuverbinden nachgereicht", z and z[1]["saetze"] == dm.kern.saetze)

    # --- 8. Beenden per Sprache ------------------------------------------
    n_saetze = dm.kern.saetze
    i = len(bekam)
    audio = testaudio("Danke, fertig.", "de")
    await ws.send_json({"art": "sprache", "rate": 16000, "daten": base64.b64encode(
        np.clip(audio * 32768, -32768, 32767).astype("<i2").tobytes()).decode()})
    z = await warte_auf(i, "dolmetscher", zustand="aus", frist=20)
    pruef("„Danke, fertig.“ beendet den Modus (Grund befehl)",
          z and z[1].get("grund") == "befehl" and z[1].get("saetze") == n_saetze,
          json.dumps(z[1], ensure_ascii=False) if z else "")
    await asyncio.sleep(3)
    pruef("Verlauf: genau EIN Eintrag, ohne Inhalt",
          verlauf == [f"Dolmetscher, Deutsch–Englisch, {dm.saetze_wort(n_saetze)}"], str(verlauf))
    # Danach geht eine Aufnahme wieder normal an den Kopf
    await Sarvis._sprache_vom_netz(wirt, testaudio("Wie spät ist es?", "de"), "Testhandy")
    pruef("nach dem Ende geht Sprache wieder an den Kopf", not wirt.schlange.empty())
    while not wirt.schlange.empty():
        wirt.schlange.get_nowait()

    # --- 9. Knopf in der App ---------------------------------------------
    i = len(bekam)
    await ws.send_json({"art": "dolmetscher", "tun": "an", "sprache": "pl"})
    z = await warte_auf(i, "dolmetscher", zustand="an", frist=10)
    pruef("Start aus der App (Polnisch)", z and z[1]["paar"] == ["de", "pl"])
    await asyncio.sleep(1)
    await ws.send_json({"art": "dolmetscher", "tun": "aus"})
    z = await warte_auf(i, "dolmetscher", zustand="aus", frist=10)
    pruef("Knopf beendet sofort (Grund knopf, Ton gestoppt)",
          z and z[1].get("grund") == "knopf" and seit(i, "ton_stopp"))
    await asyncio.sleep(2)

    # --- 10. Die anderen Sprachen: Erkennung, Übersetzung, Stimme ---------
    for fremd in ("pl", "tr", "ru", "ar"):
        i = len(bekam)
        ok, _ = await dm.kern.starten(fremd, "Testhandy")
        gruss = await warte_auf(i, "ton", frist=30)      # Gruß abwarten
        pruef(f"Gruß auf {dm.SPRACHEN[fremd]['name']} gesprochen", ok and gruss is not None)
        await asyncio.sleep(0.3)
        while horcher.pausen and horcher.pausen[-1]:
            await asyncio.sleep(0.1)
        d, erster = await sprechen_lassen(SAETZE[fremd][0], fremd)
        pruef(f"{fremd}>de: Sprache erkannt, übersetzt, Ton ({erster or 0:.2f}s)",
              d and d.get("von") == fremd and d.get("uebersetzung") and erster is not None,
              f"{d.get('original') if d else ''} => {d.get('uebersetzung') if d else ''}")
        zeiten.append((fremd, erster, dict(dm.kern.messungen[-1]) if dm.kern.messungen else {}))
        d, erster = await sprechen_lassen(SAETZE["de"][1], "de")
        pruef(f"de>{fremd}: übersetzt und in {dm.SPRACHEN[fremd]['name']} gesprochen "
              f"({erster or 0:.2f}s)",
              d and d.get("nach") == fremd and d.get("uebersetzung") and erster is not None,
              d.get("uebersetzung") if d else "")
        zeiten.append((f"de>{fremd}", erster, dict(dm.kern.messungen[-1]) if dm.kern.messungen else {}))
        # Rückprobe: die gesprochene Übersetzung, wieder durch Whisper
        if d and d.get("uebersetzung"):
            rueck = testaudio(d["uebersetzung"], fremd)
            sp, txt, w = await asyncio.to_thread(dm.kern.erkennen, rueck)
            pruef(f"Rückprobe {fremd}: Stimme wird als {fremd} verstanden", sp == fremd,
                  f"{sp} {w:.2f}")
        await dm.kern.beenden("werkzeug", still=True)
        await dm.kern._abschluss_task
        await asyncio.sleep(0.5)

    # --- 11. Stille -> von selbst aus ------------------------------------
    dm.STILLE_S = 8.0
    i = len(bekam)
    await dm.kern.starten("en", "Testhandy")
    z = await warte_auf(i, "dolmetscher", zustand="aus", frist=40)
    pruef("nach der Stille-Grenze von selbst aus (Grund stille)",
          z and z[1].get("grund") == "stille")
    dm.STILLE_S = 180.0
    await asyncio.sleep(4)

    # --- 12. Werkzeug aus, wenn nichts läuft -----------------------------
    r = await W["dolmetscher"]({"tun": "aus"})
    pruef("Werkzeug aus ohne laufenden Modus -> ehrlich", "lief gar nicht" in r["content"][0]["text"])

    # --- 13. Nichts ins Gedächtnis, nichts in die Sitzungsablage ----------
    pruef("Gedächtnis unverändert", schnappschuss(config.DATEN / "gedaechtnis") == gedaechtnis_vorher)
    neu = set(schnappschuss(verlauf_ordner)) - set(sitzungen_vorher)
    pruef("keine neue Kopf-Sitzung auf der Platte (--no-session-persistence)", not neu,
          str(list(neu)[:3]))
    pruef("Verlaufseinträge enthalten keinen gesprochenen Inhalt",
          all(re.fullmatch(r"Dolmetscher, Deutsch–\w+, \d+ Sätze?", v) for v in verlauf), str(verlauf))
    protokoll = "".join(MITSCHRIFT.teile)
    gesprochen = [s for liste in SAETZE.values() for s in liste]
    # Die Pruefzeilen dieses Skripts zeigen Saetze absichtlich -- nur die
    # Zeilen des Dolmetschers selbst zaehlen.
    eigene = "\n".join(z for z in protokoll.splitlines()
                       if not z.startswith(("OK ", "FEHL ")))
    pruef("im Protokoll des Dolmetschers steht kein gesprochener Satz",
          not any(s[:25] in eigene for s in gesprochen))

    # --- Zeiten ----------------------------------------------------------
    print("\nZeiten (Aufnahme abgeschickt -> erster Ton am Handy):")
    for was, erster, m in zeiten:
        teile = " ".join(f"{k}={v}" for k, v in m.items() if k.endswith("_s") or k == "weg")
        print(f"  {was:7s} erster Ton {erster if erster is None else round(erster, 2)}s | {teile}")

    leser.cancel()
    await ws.close()
    await s.close()
    await ts.close()
    sys.stdout = ECHT_STDOUT
    print(f"\n{sum(ok for _, ok in ergebnisse)}/{len(ergebnisse)} bestanden.")


asyncio.run(main())
sys.exit(0 if all(ok for _, ok in ergebnisse) else 1)

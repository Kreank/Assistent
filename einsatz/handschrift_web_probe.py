"""Handschrift in der eigenen Web-App im echten Chrome durchklicken (07.12.2026).

Schreibblatt öffnen, mit der Maus Striche ziehen, Fertig -> Karte „liest“ ->
Karte mit Vorschlägen -> Haken ändern, OK -> Ergebnisse; Notiz öffnen
(==unsicher== gelb, Tabelle, Skizze), „Original“, „Weiterschreiben“.

Nur TMP-Daten (eigener Endpunkt, Wegwerf-DB, Wecker in TMP). Das LESEN
selbst ist hier eine feste Antwort -- mit der Maus gezogene Striche sind
keine Schrift. Echtes Lesen prüft einsatz/handschrift_pruefen.py.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \\
        python einsatz/handschrift_web_probe.py
"""
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ablage_web_probe as basis_probe                     # noqa: E402  (setzt TMP-DB)
from ablage_web_probe import TMP, SCHLUESSEL, Chrome, fehler, ergebnisse, pruef   # noqa: E402

import aiohttp                                             # noqa: E402
from aiohttp import web                                    # noqa: E402

from sarvis import ablage, config, handschrift, werkzeuge  # noqa: E402
from sarvis import anzeige as anzeige_modul                # noqa: E402
from sarvis.netz import server                             # noqa: E402
from sarvis.netz.traeger import NetzTraeger                # noqa: E402
from sarvis.werkzeuge import zeit                          # noqa: E402

handschrift.ORT = TMP / "handschrift"
config.TIMER_DATEI = TMP / "timer.json"
HAFEN, CDP = 18978, 19334
aufrufe = []


async def feste_antwort(system, teile, text):
    """Steht für das Modell: zwei Seiten, zwei Antworten."""
    aufrufe.append(len(teile))
    if len(aufrufe) == 1:
        heute = time.localtime()
        morgen = time.strftime("%d.%m.%Y", time.localtime(time.time() + 86400))
        return json.dumps({
            "titel": "Probe aus dem Browser",
            "markdown": "# Woche\n\n- [ ] Milch\n- [x] Brot\n\nDo 14 Uhr ==Zahnarzt==\n\n"
                        "| Was | Wer |\n| --- | --- |\n| Hotel | Tom |\n\n"
                        "![Skizze: Kringel](sarvis-bild:skizze-1)",
            "ordner": "",
            "vorschlaege": [
                {"art": "termin", "titel": "Zahnarzt", "datum": morgen, "uhrzeit": "14:00"},
                {"art": "erinnerung", "was": "Milch kaufen", "datum": morgen, "uhrzeit": "09:00"},
                {"art": "nachricht", "an": "Mama", "text": "Sonntag komme ich"}],
            "skizzen": [{"name": "skizze-1", "bild": 1, "x": 0.05, "y": 0.05, "b": 0.5, "h": 0.4}],
        }, ensure_ascii=False)
    return json.dumps({"titel": "x", "markdown": "Zweite Seite aus dem Browser", "ordner": "",
                       "vorschlaege": [], "skizzen": []})


async def main():
    handschrift.modell_fragen = feste_antwort
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    wecker = zeit.Wecker(sagen=lambda t: None)
    werkzeuge.GEBAUT.clear()
    werkzeuge.GEBAUT.update({w.name: w for w in zeit.werkzeuge(wecker)})   # kein Kalender: Absicht
    app = server.Endpunkt().anwendung(traeger)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", HAFEN).start()
    ablage.ordner_anlegen("Privat/Auto")

    profil = TMP / "chrome-hs"
    chrome = subprocess.Popen(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu",
                               f"--remote-debugging-port={CDP}", f"--user-data-dir={profil}",
                               "--window-size=1200,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with aiohttp.ClientSession() as s:
            for _ in range(50):
                try:
                    async with s.get(f"http://127.0.0.1:{CDP}/json") as r:
                        seiten = [p for p in await r.json() if p["type"] == "page"]
                    if seiten:
                        break
                except aiohttp.ClientError:
                    pass
                await asyncio.sleep(0.2)
            ws = await s.ws_connect(seiten[0]["webSocketDebuggerUrl"], max_msg_size=0)
            c = Chrome(ws)
            lausch = asyncio.create_task(c.lauschen())
            await c("Runtime.enable")
            await c("Page.enable")
            adresse = f"http://127.0.0.1:{HAFEN}/"
            await c("Page.navigate", url=adresse)
            await asyncio.sleep(1.5)
            await c.js(f"localStorage.setItem('sarvis-schluessel', '{SCHLUESSEL}')")
            await c("Page.navigate", url=adresse)
            await asyncio.sleep(2.5)
            pruef("verbunden", "verbunden" in (await c.js("document.getElementById('lage').textContent") or ""))

            async def ziehen(punkte):
                await c("Input.dispatchMouseEvent", type="mousePressed", x=punkte[0][0], y=punkte[0][1],
                        button="left", clickCount=1)
                for x, y in punkte[1:]:
                    await c("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y, button="left",
                            buttons=1)
                await c("Input.dispatchMouseEvent", type="mouseReleased", x=punkte[-1][0],
                        y=punkte[-1][1], button="left", clickCount=1)

            async def kritzeln():
                r = await c.js("JSON.stringify(document.querySelector('#schreibblatt canvas')"
                               ".getBoundingClientRect())")
                r = json.loads(r)
                x0, y0 = r["x"] + 40, r["y"] + 60
                await ziehen([(x0 + i * 6, y0 + (i % 5) * 4) for i in range(30)])
                await ziehen([(x0, y0 + 60), (x0 + 80, y0 + 60), (x0 + 80, y0 + 140), (x0, y0 + 140),
                              (x0, y0 + 60)])

            await c.js("document.getElementById('handschriftknopf').click()")
            await asyncio.sleep(0.4)
            pruef("Stift-Knopf öffnet das Schreibblatt",
                  await c.js("!document.getElementById('schreibblatt').hidden"))
            await kritzeln()
            n = await c.js("SB.striche.length")
            pruef("mit der Maus geschrieben: 2 Striche", n == 2, str(n))
            await c.js("document.querySelector('#schreibblatt [data-s=\"zurueck\"]').click()")
            pruef("Rückgängig nimmt einen zurück", await c.js("SB.striche.length") == 1)
            await c.js("document.querySelector('#schreibblatt [data-s=\"vor\"]').click()")
            pruef("Wiederholen holt ihn wieder", await c.js("SB.striche.length") == 2)
            await c.js("document.querySelector('#schreibblatt [data-farbe=\"#d93025\"]').click()")
            await c.js("document.querySelector('#schreibblatt [data-s=\"hintergrund\"]').click()")
            pruef("Papier umschalten -> kariert", await c.js("SB.hg") == "kariert")
            await c.bild("hs-1-blatt")
            await c.js("document.querySelector('#schreibblatt [data-s=\"fertig\"]').click()")
            await asyncio.sleep(0.3)
            pruef("Fertig schließt das Blatt", await c.js("document.getElementById('schreibblatt').hidden"))
            for _ in range(30):
                t = await c.js("document.getElementById('hskarten').innerText")
                if "OK" in (t or ""):
                    break
                await asyncio.sleep(0.3)
            await c.bild("hs-2-karte")
            pruef("Karte mit drei Vorschlägen im Klartext",
                  all(w in t for w in ("Termin", "Morgen, 14:00 – Zahnarzt", "Erinnerung",
                                       "Morgen 9:00 – Milch kaufen", "Entwurf an Mama")), t[:400])
            haken = await c.js("[...document.querySelectorAll('#hskarten input')].map(i => i.checked)")
            pruef("Haken: Termin und Erinnerung an, Nachricht aus", haken == [True, True, False], str(haken))
            pruef("Karte zeigt keine Kennungen", "v1" not in t and "nz-" not in t)
            # Termin abwählen (kein echter Kalender in der Probe), Erinnerung bleibt
            await c.js("document.querySelectorAll('#hskarten input')[0].click()")
            await c.js("document.querySelector('#hskarten button[data-hs=\"ok\"]').click()")
            await asyncio.sleep(1.5)
            t = await c.js("document.getElementById('hskarten').innerText")
            await c.bild("hs-3-ergebnis")
            pruef("OK -> Ergebnis „Erinnerung gestellt“", "Erinnerung gestellt" in t, t[:300])
            pruef("… Wecker hat die Erinnerung (echt, TMP)",
                  any(e["was"] == "Milch kaufen" for e in wecker.alle()), str(wecker.alle()))
            for e in wecker.alle():
                wecker.abbrechen(e["nummer"])
            # Notiz öffnen
            await c.js("document.querySelector('#hskarten button[data-hs=\"oeffnen\"]').click()")
            await asyncio.sleep(1.5)
            t = await c.js("document.querySelector('#ablage .liste').innerText")
            mark = await c.js("(document.querySelector('#ablage .text mark') || {}).textContent")
            pruef("Notiz offen, ==Zahnarzt== gelb markiert", mark == "Zahnarzt", str(mark))
            pruef("… Tabelle als Tabelle", await c.js("!!document.querySelector('#ablage .text table')"))
            await asyncio.sleep(0.8)
            pruef("… Skizze als Bild geladen",
                  await c.js("(document.querySelector('#ablage img.skizze') || {}).naturalWidth > 0"))
            pruef("… Knöpfe Original und Weiterschreiben", "Original" in t and "Weiterschreiben" in t, t[-200:])
            await c.bild("hs-4-notiz")
            await c.js("document.querySelector('#ablage button[data-n=\"original\"]').click()")
            await asyncio.sleep(1.2)
            pruef("Original zeigt die Seite als Bild",
                  await c.js("(document.querySelector('#originale img') || {}).naturalWidth > 0"))
            await c.bild("hs-5-original")
            await c.js("document.querySelector('#originale button[data-o=\"zu\"]').click()")
            # Weiterschreiben
            await c.js("document.querySelector('#ablage button[data-n=\"weiterschreiben\"]').click()")
            await asyncio.sleep(0.4)
            pruef("Weiterschreiben öffnet das Blatt für diese Notiz", bool(await c.js("SB.notiz")))
            await kritzeln()
            await c.js("document.querySelector('#schreibblatt [data-s=\"fertig\"]').click()")
            await asyncio.sleep(3.0)
            t = await c.js("document.querySelector('#ablage .liste').innerText")
            pruef("Seite 2 unten angehängt, Original (2 Seiten)",
                  "Zweite Seite aus dem Browser" in t and "2 Seiten" in t, t[-300:])
            # Ablage: Knopf Handschrift im Ordner
            await c.js("document.querySelector('#ablage button[data-n=\"zu\"]').click()")
            await c.js("ablageGehe('o:Privat/Auto')")
            await asyncio.sleep(1.0)
            pruef("Ablage-Ordner hat den Knopf „Handschrift“",
                  await c.js("!!document.querySelector('#ablage button[data-tun=\"handschrift\"]')"))
            await c.js("document.querySelector('#ablage button[data-tun=\"handschrift\"]').click()")
            pruef("… öffnet das Blatt mit diesem Ordner", await c.js("SB.ordner") == "Privat/Auto")
            await c.js("window.confirm = () => true;"
                       "document.querySelector('#schreibblatt [data-s=\"verwerfen\"]').click()")
            pruef("Verwerfen schließt", await c.js("document.getElementById('schreibblatt').hidden"))
            # Neu laden: offene Karte kommt wieder (die zweite Seite wartet noch auf OK)
            await c("Page.navigate", url=adresse)
            await asyncio.sleep(3.0)
            t = await c.js("document.getElementById('hskarten').innerText")
            pruef("nach dem Neuladen: wartende Karte wieder da", "Notiz liegt in" in (t or ""), t)
            lausch.cancel()
    finally:
        chrome.terminate()
        await runner.cleanup()
    pruef("keine JavaScript-Fehler", not fehler, fehler[:5])
    print(f"\n{sum(ergebnisse)}/{len(ergebnisse)} bestanden. Bilder: {TMP}/bild-hs-*.png")
    return 0 if all(ergebnisse) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

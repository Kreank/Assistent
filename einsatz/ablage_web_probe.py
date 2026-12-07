"""Klickt die Ablage der eigenen Web-App einmal im echten Chrome durch (07.12.2026).

Nur TMP-Daten: eigener Endpunkt auf 127.0.0.1 im Container, gespraeche.DATEI
im tempfile-Ordner, Chrome headless ueber das DevTools-Protokoll. Legt
Bildschirmfotos nach <TMP>/bild-*.png und meldet JavaScript-Fehler.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \
        python einsatz/ablage_web_probe.py
"""
import asyncio
import base64
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import aiohttp
from aiohttp import web

from sarvis import ablage, config, gespraeche
from sarvis import anzeige as anzeige_modul
from sarvis.netz import blaetter, geraete, server
from sarvis.netz.traeger import NetzTraeger

TMP = Path(tempfile.mkdtemp(prefix="ablage-web-"))
gespraeche.DATEI = TMP / "gespraeche.db"
config.EINGANG = TMP / "eingang"
config.EINGANG.mkdir()
server.config.EINGANG = config.EINGANG
blaetter._laden = lambda: {}
gespraeche.oeffnen()
SCHLUESSEL = "probe-schluessel"
geraete.pruefen = lambda s: "Browserprobe" if s == SCHLUESSEL else None
HAFEN, CDP = 18977, 19333
fehler = []
ergebnisse = []


def pruef(name, ok, info=""):
    ergebnisse.append(bool(ok))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)


class Chrome:
    def __init__(self, ws):
        self.ws, self.n, self.offen = ws, 0, {}

    async def lauschen(self):
        async for m in self.ws:
            d = json.loads(m.data)
            if "id" in d and d["id"] in self.offen:
                self.offen.pop(d["id"]).set_result(d)
            elif d.get("method") == "Runtime.exceptionThrown":
                fehler.append(d["params"]["exceptionDetails"].get("exception", {}).get("description")
                              or d["params"]["exceptionDetails"].get("text"))
            elif d.get("method") == "Runtime.consoleAPICalled" and d["params"]["type"] == "error":
                fehler.append(" ".join(str(a.get("value", a.get("description", "")))
                                       for a in d["params"]["args"]))

    async def __call__(self, methode, **params):
        self.n += 1
        f = asyncio.get_running_loop().create_future()
        self.offen[self.n] = f
        await self.ws.send_json({"id": self.n, "method": methode, "params": params})
        return (await asyncio.wait_for(f, 20)).get("result", {})

    async def js(self, ausdruck):
        r = await self("Runtime.evaluate", expression=ausdruck, awaitPromise=True,
                       returnByValue=True)
        if "exceptionDetails" in r:
            fehler.append(str(r["exceptionDetails"].get("exception", {}).get("description")))
        return r.get("result", {}).get("value")

    async def bild(self, name):
        r = await self("Page.captureScreenshot", format="png")
        (TMP / f"bild-{name}.png").write_bytes(base64.b64decode(r["data"]))


async def main():
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    app = server.Endpunkt().anwendung(traeger)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", HAFEN).start()

    # Beispieldaten
    gespraeche.ablegen("md-1", "markdown", "Einkaufsliste", inhalt="- [ ] Milch\n- [x] Brot")
    ablage.ordner_anlegen("Privat/Auto")
    ablage.ordner_anlegen("Projekte/Vaykor")
    n = ablage.notiz_anlegen("Reifenwechsel", "Winterreifen im Oktober.\n\n- [ ] Termin machen\n- [ ] Felgen putzen",
                             "Privat/Auto")
    ablage.notiz_anlegen("Idee Gewächshaus", "Ein kleines Gewächshaus", "")
    ablage.verschieben("md-1", "Privat", von="sascha")

    profil = TMP / "chrome"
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
            basis = f"http://127.0.0.1:{HAFEN}/"
            await c("Page.navigate", url=basis)
            await asyncio.sleep(1.5)
            await c.js(f"localStorage.setItem('sarvis-schluessel', '{SCHLUESSEL}')")
            await c("Page.navigate", url=basis)
            await asyncio.sleep(2.5)
            pruef("verbunden", "verbunden" in (await c.js("document.getElementById('lage').textContent") or ""))

            await c.js("document.getElementById('dateienknopf').click()")
            await asyncio.sleep(1.0)
            t = await c.js("document.querySelector('#ablage .liste').innerText")
            pruef("Start: Hauptordner-Karten, Unsortiert, Zuletzt",
                  all(w in t for w in ("Privat", "Arbeit", "Gesundheit", "Unsortiert", "Zuletzt",
                                        "Reifenwechsel")), t[:300])
            await c.bild("1-start")

            await c.js("document.querySelector('#ablage .kachel[data-ort=\"o:Privat\"]').click()")
            await asyncio.sleep(1.0)
            t = await c.js("document.querySelector('#ablage .liste').innerText")
            k = await c.js("document.querySelector('#ablage .krumen').innerText")
            pruef("Ordner Privat: Brotkrumen, Unterordner Auto, Eintrag Einkaufsliste",
                  "Privat" in k and "Auto" in t and "Einkaufsliste" in t, (k, t[:200]))
            await c.js("document.querySelector('#ablage .kachel[data-ort=\"o:Privat/Auto\"]').click()")
            await asyncio.sleep(1.0)
            await c.js("document.querySelector('#ablage button[data-schluessel^=\"nz-\"]').click()")
            await asyncio.sleep(1.0)
            t = await c.js("document.querySelector('#ablage .liste').innerText")
            pruef("Notiz geoeffnet mit Markdown und Kaestchen", "Winterreifen" in t and "☐" in t, t[:200])
            await c.bild("2-notiz")
            await c.js("document.querySelector('#ablage .haken.tippbar').click()")
            await asyncio.sleep(1.0)
            pruef("Haken tippen speichert ([x] in der ersten Aufgabe)",
                  "- [x] Termin machen" in ablage.eintrag(n["schluessel"])["inhalt"],
                  ablage.eintrag(n["schluessel"])["inhalt"])
            # Bearbeiten
            await c.js("document.querySelector('#ablage button[data-n=\"bearbeiten\"]').click()")
            await asyncio.sleep(0.3)
            await c.js("document.querySelector('#ablage .ninhalt').value += '\\n\\nNachtrag aus dem Browser'")
            # Gleichzeitig aendert Sarvis -> 409 -> confirm (headless: Dialog annehmen)
            ablage.notiz_ergaenzen(n["schluessel"], "Von Sarvis angehaengt")
            await c.js("window.confirm = () => true")
            await c.js("document.querySelector('#ablage button[data-n=\"speichern\"]').click()")
            await asyncio.sleep(1.2)
            inhalt = ablage.eintrag(n["schluessel"])["inhalt"]
            pruef("Speichern nach 409 mit 'meine Fassung' -> Nachtrag gespeichert",
                  "Nachtrag aus dem Browser" in inhalt, inhalt[-80:])
            # Neue Notiz im Ordner
            await c.js("document.querySelector('#ablage button[data-n=\"zu\"]').click()")
            await asyncio.sleep(0.8)
            await c.js("document.querySelector('#ablage button[data-tun=\"notiz\"]').click()")
            await asyncio.sleep(0.3)
            await c.js("document.querySelector('#ablage .ntitel').value = 'Ölwechsel';"
                       "document.querySelector('#ablage .ninhalt').value = 'Im Mai';"
                       "document.querySelector('#ablage button[data-n=\"speichern\"]').click()")
            await asyncio.sleep(1.0)
            neu = ablage.finden("Ölwechsel", sorte="notiz")
            pruef("Neue Notiz im Ordner Privat/Auto", neu and neu[0]["ordner"] == "Privat/Auto", neu[:1])
            # Suche
            await c.js("document.querySelector('#ablage button[data-n=\"zu\"]').click()")
            await asyncio.sleep(0.5)
            await c.js("const f = document.getElementById('ablagesuche'); f.value = 'gewächs';"
                       "f.dispatchEvent(new Event('input'))")
            await asyncio.sleep(1.2)
            t = await c.js("document.querySelector('#ablage .liste').innerText")
            pruef("Suche findet quer ueber Ordner", "Idee Gewächshaus" in t, t[:200])
            await c.bild("3-suche")
            # Draht: ablage_zeigen und ablage_geaendert
            await c.js("document.getElementById('ablagezu').click()")
            traeger.senden({"art": "befehl", "befehl": "ablage_zeigen", "ordner": "Projekte/Vaykor",
                            "schluessel": ""})
            await asyncio.sleep(1.2)
            k = await c.js("document.getElementById('ablage').hidden ? '' : "
                           "document.querySelector('#ablage .krumen').innerText")
            pruef("Befehl ablage_zeigen oeffnet Projekte › Vaykor", "Vaykor" in (k or ""), k)
            ablage.notiz_anlegen("Bergbau", "Asteroiden", "Projekte/Vaykor", von="sarvis")
            await asyncio.sleep(1.2)
            t = await c.js("document.querySelector('#ablage .liste').innerText")
            pruef("ablage_geaendert laedt die offene Ansicht neu", "Bergbau" in t, t[:200])
            # Loeschen mit Rueckgaengig
            await c.js("document.querySelector('#ablage button[data-menue]').click()")
            await asyncio.sleep(0.2)
            await c.bild("4-menue")
            await c.js("document.querySelector('#ablage .menue button[data-was=\"loeschen\"]').click()")
            await asyncio.sleep(0.8)
            pruef("Loeschen -> Papierkorb", ablage.liste(papierkorb=True)[0]["titel"] == "Bergbau")
            await c.js("document.querySelector('#ablage .rueck button').click()")
            await asyncio.sleep(0.8)
            pruef("Rueckgaengig stellt wieder her", not ablage.liste(papierkorb=True))
            # Mehrfachauswahl (07.12.2026)
            for t in ("Handel", "Forschung"):
                ablage.notiz_anlegen(t, "x", "Projekte/Vaykor", von="sarvis")
            await asyncio.sleep(1.2)
            await c.js("document.querySelector('#ablage button[data-tun=\"auswaehlen\"]').click()")
            await asyncio.sleep(0.3)
            pruef("Auswählen: alle drei Einträge mit Kästchen",
                  await c.js("document.querySelectorAll('#ablage .eintrag.waehlbar').length") == 3)
            await c.js("const w = document.querySelectorAll('#ablage button[data-waehle]');"
                       "w[0].click(); document.querySelectorAll('#ablage button[data-waehle]')[1].click()")
            await asyncio.sleep(0.3)
            z = await c.js("document.querySelector('#ablage .wahlzahl').textContent")
            pruef("zwei angetippt -> '2 ausgewählt'", z == "2 ausgewählt", z)
            await c.bild("6-auswahl")
            await c.js("document.querySelector('#ablage button[data-tun=\"w-loeschen\"]').click()")
            await asyncio.sleep(1.0)
            pruef("Löschen: zwei im Papierkorb, einer bleibt",
                  len(ablage.liste(papierkorb=True)) == 2
                  and len(ablage.liste(ordner="Projekte/Vaykor")) == 1)
            await c.js("document.querySelector('#ablage .rueck button').click()")
            await asyncio.sleep(1.0)
            pruef("Rückgängig holt beide zurück", not ablage.liste(papierkorb=True))
            await c.js("const b = document.querySelector('#ablage .eintrag button.datei');"
                       "b.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))")
            await asyncio.sleep(0.8)
            pruef("Lang drücken startet die Auswahl mit diesem Eintrag",
                  await c.js("document.querySelectorAll('#ablage .eintrag.gewaehlt').length") == 1)
            await c.js("document.querySelector('#ablage button[data-tun=\"w-fertig\"]').click()")
            await asyncio.sleep(0.3)
            pruef("Fertig beendet die Auswahl",
                  await c.js("document.querySelectorAll('#ablage .eintrag.waehlbar').length") == 0)
            # Server-Dateien
            await c.js("document.getElementById('serverdateien').click()")
            await asyncio.sleep(1.2)
            t = await c.js("document.querySelector('#ablage .liste').innerText")
            pruef("Einstellungen -> Server-Dateien zeigt die Orte", bool(t and t.strip()), (t or "")[:120])
            await c.bild("5-server")
            lausch.cancel()
    finally:
        chrome.terminate()
        await runner.cleanup()
    pruef("keine JavaScript-Fehler", not fehler, fehler[:5])
    print(f"\n{sum(ergebnisse)}/{len(ergebnisse)} bestanden. Bilder: {TMP}/bild-*.png")
    return 0 if all(ergebnisse) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

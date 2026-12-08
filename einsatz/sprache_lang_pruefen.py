#!/usr/bin/env python3
"""Lange Sprachnachrichten: kommen sie vollstaendig an?

WARUM ES DAS GIBT

Am 08.12.2026 brach eine Sprachnachricht nach genau 60,0 Sekunden ab
("vom Keller bis hin zur..."). Der Deckel sass in der App; der Server
haette mit 4 MB je Nachricht ohnehin nach rund 95 Sekunden die
Verbindung gekappt. Seitdem gibt es "sprache_teil"/"sprache_ende".

Diese Pruefung schickt eine echte, rund 2,5 Minuten lange Rede
(Sarvis' eigene Stimme, auf 16 kHz gebracht) ueber den echten Draht --
einmal in Stuecken, einmal als eine grosse Nachricht -- und laesst
Whisper sie abschreiben. Der LETZTE Satz muss im Text stehen.

    docker exec sarvis python einsatz/sprache_lang_pruefen.py
"""
import asyncio
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
from aiohttp import ClientSession
from aiohttp.test_utils import TestServer

from sarvis import config
from sarvis.netz import geraete, server
from sarvis.netz.traeger import NetzTraeger

geraete.pruefen = lambda s: {"probe-handy": "Testhandy"}.get(s)

ergebnisse = []
def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)


SAETZE = [("Keller","Im Keller steht der alte Gaskessel, der muss im Frühjahr raus und durch eine Wärmepumpe ersetzt werden."),
("Hinterhaus","Das erste Hinterhaus hat vier Geschosse, und jede Wohnung hat zwei bis drei Heizkörper an den Außenwänden."),
("Strangschema","Für das Strangschema brauche ich je Heizkörper die Zuordnung, sonst kann ich den hydraulischen Abgleich vergessen."),
("Wochenende","Am Wochenende will ich mit den Kindern an den See fahren, falls das Wetter einigermaßen mitspielt."),
("Rechnung","Erinnere mich bitte morgen früh daran, die Rechnung vom Schornsteinfeger zu bezahlen."),
("Dachboden","Auf dem Dachboden liegen noch die Kartons mit den Weihnachtssachen, die müssen nächste Woche runter."),
("Werkzeug","Mein Werkzeugkoffer ist zu schwer geworden, ich sollte die doppelten Zangen aussortieren."),
("Quest","Die Quest soll später die Räume scannen, und der Server rechnet daraus den Grundriss."),
("Strom","Der Stromzähler im Treppenhaus ist schwer zugänglich, da steht ein Fahrrad davor."),
("Termin","Der Termin mit der Hausverwaltung ist am Donnerstag um zehn, im Büro in der Kantstraße."),
("Kaffee","Ich brauche dringend neuen Kaffee, die Bohnen sind fast alle, am besten die dunkle Röstung."),
("Steigleitung","Die Steigleitung im dritten Aufgang ist aus Stahl und vermutlich innen schon ziemlich zugesetzt."),
("Garten","Im Garten müssen die Rosen zurückgeschnitten werden, bevor der erste richtige Frost kommt."),
("Auto","Das Auto braucht neue Winterreifen, und der Ölwechsel ist auch schon seit zwei Monaten überfällig."),
("Thermostat","Die Thermostatköpfe im zweiten Stock sind alle verkalkt und lassen sich kaum noch drehen."),
("Zitronenbaum","Zum Schluss noch das Erkennungswort, damit ich weiß, dass alles angekommen ist: Zitronenbaum.")]
# Abwechslungsreich mit Absicht: Ein Text aus 22 gleichen Saetzen liess
# Whisper zwischen gleichlautenden Stellen springen -- ein Fehler der
# Probe, nicht echter Rede. Hin und zurueck gelesen: rund 2,5 Minuten.
REIHE = SAETZE[:-1] + SAETZE[-2::-1] + SAETZE[-1:]


def rede() -> np.ndarray:
    """Rund 2,5 Minuten echte Sprache, 16 kHz float32."""
    from sarvis.mund import Mund
    m = Mund()
    teile = []
    for _, satz in REIHE:
        ton, rate = m.sprechen(satz)
        ton = np.asarray(ton, dtype="float32")
        if np.abs(ton).max() > 1.5:
            ton = ton / 32768.0
        n = int(len(ton) * config.ABTASTRATE / rate)
        ton = np.interp(np.linspace(0, len(ton) - 1, n),
                        np.arange(len(ton)), ton).astype("float32")
        teile += [ton, np.zeros(int(0.5 * config.ABTASTRATE), "float32")]
    return np.concatenate(teile)


async def main():
    proben = rede()
    sek = len(proben) / config.ABTASTRATE
    pruef("Rede ist laenger als zweieinhalb Minuten", sek > 140, f"{sek:.1f}s")
    int16 = np.clip(proben * 32768, -32768, 32767).astype("<i2")

    angekommen = []
    async def sprache_an(p, g):
        angekommen.append(p)

    ep = server.Endpunkt(zuruf_an=lambda t, g: None, sprache_an=sprache_an)
    traeger = NetzTraeger(asyncio.get_running_loop())
    ts = TestServer(ep.anwendung(traeger)); await ts.start_server()
    s = ClientSession()
    ws = await s.ws_connect(f"http://127.0.0.1:{ts.port}/draht",
                            max_msg_size=0)
    await ws.send_json({"schluessel": "probe-handy", "kann": []})
    await ws.receive_json()

    async def stand(kennung):
        """Auf die Empfangsbestaetigung zu dieser kennung warten."""
        for _ in range(50):
            try:
                m = await ws.receive_json(timeout=0.2)
            except Exception:
                continue
            if m.get("art") == "sprache_stand" and m.get("kennung") == kennung:
                return m
        return None

    # 1) In Stuecken zu 20 s
    stueck = config.ABTASTRATE * 20
    nr = 0
    for a in range(0, len(int16), stueck):
        await ws.send_json({"art": "sprache_teil", "kennung": "t1", "nr": nr,
                            "rate": 16000, "daten": base64.b64encode(
                                int16[a:a + stueck].tobytes()).decode()})
        nr += 1
    await ws.send_json({"art": "sprache_ende", "kennung": "t1", "stuecke": nr})
    st = await stand("t1")
    pruef("Bestaetigung ok=true bei vollstaendiger Aufnahme",
          st is not None and st.get("ok") is True, str(st))
    for _ in range(100):
        if angekommen: break
        await asyncio.sleep(0.05)
    ok = bool(angekommen) and len(angekommen[0]) == len(int16)
    pruef(f"in {nr} Stuecken vollstaendig angekommen", ok,
          f"{len(angekommen[0]) / 16000 if angekommen else 0:.1f}s")
    if ok:
        gleich = np.array_equal((angekommen[0] * 32768).astype("<i2"), int16)
        pruef("Stuecke bitgenau in richtiger Reihenfolge", gleich)

    # 1b) Dieselbe Aufnahme noch einmal (ok kam nicht an) -- auf einer
    #     NEUEN Verbindung, wie nach einem Abriss: bestaetigen, aber
    #     nicht ein zweites Mal an Whisper
    await ws.close()
    ws = await s.ws_connect(f"http://127.0.0.1:{ts.port}/draht", max_msg_size=0)
    await ws.send_json({"schluessel": "probe-handy", "kann": []})
    await ws.receive_json()
    angekommen.clear()
    nr = 0
    for a in range(0, len(int16), stueck):
        await ws.send_json({"art": "sprache_teil", "kennung": "t1b", "nr": nr,
                            "rate": 16000, "daten": base64.b64encode(
                                int16[a:a + stueck].tobytes()).decode()})
        nr += 1
    await ws.send_json({"art": "sprache_ende", "kennung": "t1b", "stuecke": nr})
    st = await stand("t1b")
    await asyncio.sleep(0.3)
    pruef("Wiederholung: bestaetigt (ok=true), aber nicht doppelt verarbeitet",
          st is not None and st.get("ok") is True and not angekommen, str(st))

    # 2) Luecke: Stueck 1 fehlt -> verwerfen, nicht Whisper mit Loch fuettern
    angekommen.clear()
    for n in (0, 2):
        await ws.send_json({"art": "sprache_teil", "kennung": "t2", "nr": n,
                            "rate": 16000, "daten": base64.b64encode(
                                int16[:stueck].tobytes()).decode()})
    await ws.send_json({"art": "sprache_ende", "kennung": "t2", "stuecke": 3})
    st = await stand("t2")
    await asyncio.sleep(0.3)
    pruef("Aufnahme mit Luecke wird verworfen", not angekommen)
    pruef("Bestaetigung ok=false bei Luecke", st is not None and st.get("ok") is False, str(st))

    # Unbekannte Aufnahme (Verbindung war dazwischen neu): ok=false
    await ws.send_json({"art": "sprache_ende", "kennung": "t3", "stuecke": 4})
    st = await stand("t3")
    pruef("Bestaetigung ok=false bei unbekannter Aufnahme",
          st is not None and st.get("ok") is False, str(st))

    # Letztes Stueck unterwegs verloren: 2 da, 3 gemeldet -> ok=false
    for n in (0, 1):
        await ws.send_json({"art": "sprache_teil", "kennung": "t4", "nr": n,
                            "rate": 16000, "daten": base64.b64encode(
                                int16[:stueck].tobytes()).decode()})
    await ws.send_json({"art": "sprache_ende", "kennung": "t4", "stuecke": 3})
    st = await stand("t4")
    pruef("Bestaetigung ok=false, wenn das letzte Stueck fehlt",
          st is not None and st.get("ok") is False, str(st))
    await asyncio.sleep(0.3)
    pruef("... und nichts Halbes geht an Whisper", not angekommen)

    # 3) Als EINE Nachricht (alter Weg, jetzt bis 16 MB)
    angekommen.clear()
    await ws.send_json({"art": "sprache", "rate": 16000,
                        "daten": base64.b64encode(int16.tobytes()).decode()})
    for _ in range(100):
        if angekommen: break
        await asyncio.sleep(0.05)
    pruef("als eine Nachricht vollstaendig angekommen",
          bool(angekommen) and len(angekommen[0]) == len(int16),
          f"{sek:.1f}s, {len(base64.b64encode(int16.tobytes())) / 1e6:.1f} MB")
    await ws.close(); await s.close(); await ts.close()

    # 4) Whisper schreibt alles ab, auch das Ende
    from sarvis.ohren import Ohren
    import time
    t = time.perf_counter()
    text = Ohren().hoeren(proben)
    dauer = time.perf_counter() - t
    print(f"  Whisper {dauer:.1f}s, Ende: ...{text[-140:]}")
    pruef("Whisper hat den letzten Satz", "zitronenbaum" in text.lower())
    fehlt = [k for k, _ in SAETZE if k.lower()[:6] not in text.lower()]
    pruef("Whisper hat alle Saetze", not fehlt,
          f"fehlend: {fehlt}" if fehlt else f"{len(text.split())} Woerter")
    if fehlt:
        print("  VOLLTEXT:", text)

    print()
    fehl = [n for n, o in ergebnisse if not o]
    print("ALLES OK" if not fehl else f"{len(fehl)} FEHLER: {fehl}")
    return 0 if not fehl else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

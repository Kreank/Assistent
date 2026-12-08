#!/usr/bin/env python3
"""Lange Sprachnachrichten: kommen sie vollstaendig an?

WARUM ES DAS GIBT

Am 08.12.2026 brach eine Sprachnachricht nach genau 60,0 Sekunden ab
("vom Keller bis hin zur..."). Der Deckel sass in der App; der Server
haette mit 4 MB je Nachricht ohnehin nach rund 95 Sekunden die
Verbindung gekappt. Seitdem gibt es "sprache_teil"/"sprache_ende".

Diese Pruefung schickt eine echte, rund drei Minuten lange Rede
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


def rede() -> np.ndarray:
    """Ueber drei Minuten echte Sprache, 16 kHz float32."""
    from sarvis.mund import Mund
    m = Mund()
    saetze = [f"Das ist Absatz Nummer {i} einer langen Sprachnachricht, "
              "die ich in einem Rutsch aufnehme, ohne abzusetzen, damit "
              "man sieht, ob am Ende noch alles ankommt." for i in range(1, 23)]
    saetze.append("Und zum Schluss das Erkennungswort: Dachetage Zitronenbaum.")
    teile = []
    for s in saetze:
        ton, rate = m.sprechen(s)
        ton = np.asarray(ton, dtype="float32")
        if ton.dtype.kind == "i" or np.abs(ton).max() > 1.5:
            ton = ton / 32768.0
        # auf 16 kHz bringen (linear reicht fuer Whisper)
        n = int(len(ton) * config.ABTASTRATE / rate)
        ton = np.interp(np.linspace(0, len(ton) - 1, n),
                        np.arange(len(ton)), ton).astype("float32")
        teile += [ton, np.zeros(int(0.4 * config.ABTASTRATE), "float32")]
    return np.concatenate(teile)


async def main():
    proben = rede()
    sek = len(proben) / config.ABTASTRATE
    pruef("Rede ist laenger als zweieinhalb Minuten", sek > 150, f"{sek:.1f}s")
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

    # 1) In Stuecken zu 20 s
    stueck = config.ABTASTRATE * 20
    nr = 0
    for a in range(0, len(int16), stueck):
        await ws.send_json({"art": "sprache_teil", "kennung": "t1", "nr": nr,
                            "rate": 16000, "daten": base64.b64encode(
                                int16[a:a + stueck].tobytes()).decode()})
        nr += 1
    await ws.send_json({"art": "sprache_ende", "kennung": "t1", "stuecke": nr})
    for _ in range(100):
        if angekommen: break
        await asyncio.sleep(0.05)
    ok = bool(angekommen) and len(angekommen[0]) == len(int16)
    pruef(f"in {nr} Stuecken vollstaendig angekommen", ok,
          f"{len(angekommen[0]) / 16000 if angekommen else 0:.1f}s")
    if ok:
        gleich = np.array_equal((angekommen[0] * 32768).astype("<i2"), int16)
        pruef("Stuecke bitgenau in richtiger Reihenfolge", gleich)

    # 2) Luecke: Stueck 1 fehlt -> verwerfen, nicht Whisper mit Loch fuettern
    angekommen.clear()
    for n in (0, 2):
        await ws.send_json({"art": "sprache_teil", "kennung": "t2", "nr": n,
                            "rate": 16000, "daten": base64.b64encode(
                                int16[:stueck].tobytes()).decode()})
    await ws.send_json({"art": "sprache_ende", "kennung": "t2", "stuecke": 3})
    await asyncio.sleep(0.5)
    pruef("Aufnahme mit Luecke wird verworfen", not angekommen)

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
    n = text.lower().count("absatz")
    pruef("Whisper hat (fast) alle Absaetze", n >= 20, f"{n} von 22")

    print()
    fehl = [n for n, o in ergebnisse if not o]
    print("ALLES OK" if not fehl else f"{len(fehl)} FEHLER: {fehl}")
    return 0 if not fehl else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

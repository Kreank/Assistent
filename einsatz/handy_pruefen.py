"""Prueft Etappe 7 (Handy steuern) in-process -- seit 06.12.2026.

Echter aiohttp-Endpunkt mit echtem Draht. Zwei simulierte Geraete haengen
daran (dieses Skript): ein "Testhandy", das jeden Befehl meldet und
beantwortet, und eine "PC-Weboberflaeche" ohne jede Faehigkeit. Es wird
nichts an ein echtes Geraet geschickt, nichts gespeichert, kein Kopf
gefragt.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \
        python einsatz/handy_pruefen.py
"""
import asyncio, json, sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aiohttp import ClientSession
from aiohttp.test_utils import TestServer

from sarvis import anzeige as anzeige_modul, config
from sarvis.netz import geraete, server
from sarvis.netz.traeger import NetzTraeger
from sarvis.werkzeuge import Protokoll, handy_steuern as hs

SCHLUESSEL = {"probe-handy": "Testhandy", "probe-pc": "PC-Weboberfläche",
              "probe-alt": "Althandy"}
geraete.pruefen = lambda s: SCHLUESSEL.get(s)
hs.ANTWORT_S = 2.0   # Zeitueberschreitung im Test nicht 8 s abwarten

ergebnisse = []
def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)

def text(r):
    return " | ".join(c.get("text", "") for c in r["content"])


async def main():
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    async def zuruf_an(t, g): pass
    ep = server.Endpunkt(zuruf_an=zuruf_an)
    app = ep.anwendung(traeger)
    ts = TestServer(app); await ts.start_server()
    basis = f"http://127.0.0.1:{ts.port}"
    s = ClientSession()

    # --- Geraete am Draht ------------------------------------------------
    empfangen = []          # was das Testhandy bekam
    antwort_als = {}        # befehl -> inhalt (Fehlerfaelle); sonst ok
    stumm = set()           # befehle, auf die das Handy NICHT antwortet

    async def anmelden(schl, kann):
        ws = await s.ws_connect(basis + "/draht")
        await ws.send_json({"schluessel": schl, "kann": kann})
        w = await ws.receive_json()
        return ws, w

    alle_kann = ["kann_handy"] + [f"handy:{b}" for b in hs.BEFEHLE]
    ws, w = await anmelden("probe-handy", alle_kann)
    pruef("Testhandy meldet kann_handy + alle Befehle", w.get("art") == "willkommen")
    ws_pc, w = await anmelden("probe-pc", [])
    pruef("PC-Weboberfläche ohne Fähigkeit angemeldet", w.get("art") == "willkommen")

    def stand_fuer(d):
        b = d["befehl"]
        if b == "lautstaerke":
            return {"klingel_prozent": 60, "medien_prozent": 35, "klingelmodus": "normal"}
        if b == "helligkeit":
            return {"helligkeit_prozent": 70}
        if b == "zustand":
            return {"taschenlampe": False, "nicht_stoeren": True, "nicht_stoeren_bis": "14:00",
                    "klingel_prozent": 60, "medien_prozent": 35, "helligkeit_prozent": 70}
        return {}

    async def handy_laeuft(sock, protokoll_liste):
        async for m in sock:
            d = json.loads(m.data)
            if d.get("art") != "handy_befehl":
                continue
            protokoll_liste.append(d)
            if d["befehl"] in stumm:
                continue
            inhalt = antwort_als.get(d["befehl"]) or {"ergebnis": "ok", "stand": stand_fuer(d)}
            await sock.send_json({"art": "antwort", "nummer": d["nummer"], "inhalt": inhalt})
    pc_bekam = []
    t1 = asyncio.create_task(handy_laeuft(ws, empfangen))
    t2 = asyncio.create_task(handy_laeuft(ws_pc, pc_bekam))
    await asyncio.sleep(0.2)

    prot = Protokoll()
    W = {t.name: t.handler for t in hs.werkzeuge(prot)}
    pruef("Werkzeug handy gebaut, Stufe still", "handy" in W
          and config.WERKZEUG_STUFEN.get("handy") == "still")

    async def befehl(args, ziel="Testhandy"):
        anzeige_modul.zielen(ziel)
        vorher = len(empfangen)
        r = await W["handy"](args)
        neu = empfangen[vorher:]
        return r, (neu[-1] if neu else None)

    # --- jeder Befehl ans simulierte Handy ---------------------------------
    r, d = await befehl({"befehl": "taschenlampe", "an": True})
    pruef("taschenlampe an", d and d["befehl"] == "taschenlampe" and d["an"] is True
          and not r.get("is_error") and "Taschenlampe ist an." in text(r), text(r))
    r, d = await befehl({"befehl": "taschenlampe", "an": False})
    pruef("taschenlampe aus", d and d["an"] is False and "aus" in text(r), text(r))

    r, d = await befehl({"befehl": "wecker", "uhrzeit": "6:30"})
    pruef("wecker 6:30 (nächstes Mal)", d and d["stunde"] == 6 and d["minute"] == 30
          and "klingelt" in d and "Uhr-App" in text(r), f"{d} {text(r)}")
    jetzt = datetime.now()
    # "morgen" passt nur, wenn die Uhrzeit heute schon vorbei ist -- also
    # eine Minute VOR jetzt nehmen, dann ist das naechste Mal sicher morgen.
    vorbei = (jetzt.replace(second=0, microsecond=0) - __import__("datetime").timedelta(minutes=1))
    r, d = await befehl({"befehl": "wecker", "uhrzeit": vorbei.strftime("%H:%M"),
                         "datum": "morgen", "name": "Arbeit"})
    pruef("wecker morgen mit Namen Arbeit", d and d.get("name") == "Arbeit"
          and "„Arbeit“ für morgen" in text(r), f"{d} {text(r)}")
    r, d = await befehl({"befehl": "wecker", "uhrzeit": "7:00", "wochentage": ["mo", "fr", "di"]})
    pruef("wecker wiederkehrend Mo/Di/Fr", d and d["wochentage"] == ["mo", "di", "fr"]
          and "klingelt" not in d and "jeden Mo, Di, Fr" in text(r), f"{d} {text(r)}")
    r, d = await befehl({"befehl": "wecker_zeigen"})
    pruef("wecker_zeigen", d and d["befehl"] == "wecker_zeigen" and "Weckerliste" in text(r), text(r))

    r, d = await befehl({"befehl": "nicht_stoeren", "an": True, "bis": "14:00"})
    pruef("nicht_stoeren bis 14 Uhr", d and d["bis"] == "14:00" and isinstance(d.get("bis_zeit"), int)
          and "bis 14:00 Uhr" in text(r) and "Wecker klingeln trotzdem" in text(r), text(r))
    r, d = await befehl({"befehl": "nicht_stoeren", "an": False})
    pruef("nicht_stoeren aus", d and d["an"] is False and "aus" in text(r), text(r))

    r, d = await befehl({"befehl": "lautstaerke", "ziel": "medien", "richtung": "lauter"})
    pruef("lautstaerke Medien lauter + Stand", d and d["ziel"] == "medien" and "Medien 35 %" in text(r), text(r))
    r, d = await befehl({"befehl": "lautstaerke", "richtung": "stumm"})
    pruef("stumm (Klingel + Medien)", d and d["ziel"] == "beide" and d["richtung"] == "stumm", text(r))
    r, d = await befehl({"befehl": "lautstaerke", "ziel": "klingel", "richtung": "setzen", "prozent": 60})
    pruef("Klingel auf 60 %", d and d["prozent"] == 60 and "auf 60 %" in text(r), text(r))

    r, d = await befehl({"befehl": "helligkeit", "richtung": "heller"})
    pruef("helligkeit heller", d and d["richtung"] == "heller" and "Helligkeit 70 %" in text(r), text(r))
    r, d = await befehl({"befehl": "helligkeit", "richtung": "automatisch"})
    pruef("helligkeit automatisch", d and "automatisch" in text(r), text(r))

    for was, wort in (("wlan", "WLAN"), ("bluetooth", "Bluetooth")):
        r, d = await befehl({"befehl": "schnellschalter", "was": was})
        pruef(f"schnellschalter {was}: ehrlich, nur geöffnet", d and d["was"] == was
              and wort in text(r) and "nicht selbst umschalten" in text(r), text(r))

    r, d = await befehl({"befehl": "klingeln"})
    pruef("klingeln (Wo ist mein Handy?)", d and d["dauer_s"] == hs.KLINGELN_S and "klingelt" in text(r), text(r))
    r, d = await befehl({"befehl": "zustand"})
    pruef("zustand in Klartext", "Nicht stören an bis 14:00" in text(r) and "Helligkeit 70 %" in text(r), text(r))
    pruef("Protokoll merkt Wirkungen, nicht Lesen", any("Taschenlampe" in e for e in prot.eintraege)
          and not any("Stand" in e for e in prot.eintraege), str(prot.eintraege[:3]))

    # --- Fehlerfaelle, ohne dass etwas ans Handy geht ----------------------
    for args, erwartet, name in (
        ({"befehl": "kaffee_kochen"}, "gibt es nicht", "unbekannter Befehl"),
        ({"befehl": "taschenlampe"}, "an oder aus", "taschenlampe ohne an/aus"),
        ({"befehl": "wecker", "uhrzeit": "25:00"}, "Uhrzeit", "wecker 25:00"),
        ({"befehl": "lautstaerke", "richtung": "setzen", "prozent": 140}, "0 und 100", "Prozent 140"),
        ({"befehl": "schnellschalter", "was": "nfc"}, "wlan, bluetooth", "Schalter nicht auf der Liste"),
        ({"befehl": "nicht_stoeren", "an": True, "bis": "irgendwann"}, "Uhrzeit", "bis unlesbar"),
    ):
        r, d = await befehl(args)
        pruef(f"abgelehnt: {name}", r.get("is_error") and erwartet in text(r) and d is None, text(r))

    # Wecker "morgen", wenn die Uhr-App heute klingeln wuerde (deterministisch)
    f, fe = hs.befehl_bauen({"befehl": "wecker", "uhrzeit": "7:00", "datum": "morgen"},
                            datetime(2026, 12, 7, 6, 0))
    pruef("wecker morgen 7:00 um 6:00 -> ehrlich: wäre heute", f is None and "das wäre heute" in fe
          and "timer_stellen" in fe, fe)
    f, fe = hs.befehl_bauen({"befehl": "wecker", "uhrzeit": "7:00", "datum": "morgen"},
                            datetime(2026, 12, 6, 21, 0))
    pruef("wecker morgen 7:00 um 21:00 -> geht", f and f["klingelt"] == int(datetime(2026, 12, 7, 7, 0).timestamp()), str(f))
    f, fe = hs.befehl_bauen({"befehl": "wecker", "uhrzeit": "7:00", "datum": "Donnerstag"},
                            datetime(2026, 12, 6, 21, 0))
    pruef("wecker Donnerstag (in 4 Tagen) -> ehrlich abgelehnt", f is None and "nicht 10.12." in fe, fe)

    # Antworten des Handys: Freigabe fehlt, ausgeschaltet, kann nicht, Mitteilung
    for befehl_name, inhalt, erwartet, name in (
        ("nicht_stoeren", {"ergebnis": "freigabe_fehlt", "freigabe": "nicht_stoeren", "gefragt": True},
         "Zugriff auf „Nicht stören“", "Freigabe fehlt (DND), App hat gefragt"),
        ("helligkeit", {"ergebnis": "freigabe_fehlt", "freigabe": "einstellungen_aendern"},
         "Systemeinstellungen zu ändern", "Freigabe fehlt (Systemeinstellungen)"),
        ("taschenlampe", {"ergebnis": "aus"}, "ausgeschaltet", "Schalter in der App aus"),
        ("taschenlampe", {"ergebnis": "kann_nicht", "grund": "keine Taschenlampe eingebaut"},
         "kann das nicht: keine Taschenlampe", "Gerät kann es nicht"),
        ("wecker", {"ergebnis": "mitteilung"}, "Mitteilung", "App im Hintergrund -> Mitteilung"),
    ):
        antwort_als.clear(); antwort_als[befehl_name] = inhalt
        args = {"befehl": befehl_name, "an": True, "uhrzeit": "6:30", "richtung": "heller"}
        r, d = await befehl(args)
        pruef(f"Antwort: {name}", r.get("is_error") and erwartet in text(r), text(r))
    antwort_als.clear()
    stumm.add("klingeln")
    r, d = await befehl({"befehl": "klingeln"})
    pruef("keine Antwort -> ehrlich", r.get("is_error") and "nicht geantwortet" in text(r), text(r))
    stumm.clear()

    # --- Geraet ohne Faehigkeit ---------------------------------------------
    r, d = await befehl({"befehl": "taschenlampe", "an": True}, ziel="PC-Weboberfläche")
    pruef("PC spricht -> Befehl geht ans verbundene Handy, Text sagt welches",
          d and not pc_bekam and "(am Gerät „Testhandy“)" in text(r), text(r))
    r, d = await befehl({"befehl": "taschenlampe", "an": False})
    pruef("Handy spricht selbst -> kein Gerätehinweis", "am Gerät" not in text(r), text(r))

    # Ein Handy, das kann_handy meldet, aber nur die Taschenlampe
    await ws.close(); t1.cancel(); await asyncio.sleep(0.2)
    ws_alt, w = await anmelden("probe-alt", ["kann_handy", "handy:taschenlampe"])
    alt_bekam = []
    t3 = asyncio.create_task(handy_laeuft(ws_alt, alt_bekam))
    await asyncio.sleep(0.2)
    anzeige_modul.zielen("Althandy")
    r = await W["handy"]({"befehl": "helligkeit", "richtung": "heller"})
    pruef("Befehl nicht gemeldet -> nicht gesendet, ehrlich", r.get("is_error")
          and "nicht gemeldet" in text(r) and not alt_bekam, text(r))
    r = await W["handy"]({"befehl": "taschenlampe", "an": True})
    pruef("gemeldeter Befehl geht", not r.get("is_error") and alt_bekam, text(r))
    await ws_alt.close(); t3.cancel(); await asyncio.sleep(0.2)

    # Kein Handy mehr verbunden, nur der PC
    anzeige_modul.zielen("PC-Weboberfläche")
    r = await W["handy"]({"befehl": "wecker", "uhrzeit": "6:30"})
    pruef("kein Handy verbunden -> ehrlich + Timer-Angebot", r.get("is_error")
          and "kein Handy" in text(r) and "timer_stellen" in text(r) and not pc_bekam, text(r))

    t2.cancel(); await ws_pc.close(); await s.close(); await ts.close()
    print(f"\n{sum(ok for _, ok in ergebnisse)}/{len(ergebnisse)} bestanden.")

asyncio.run(main())
sys.exit(0 if all(ok for _, ok in ergebnisse) else 1)

"""Prueft Etappe 8 (Musik am Handy) in-process -- seit 06.12.2026.

Echter aiohttp-Endpunkt mit echtem Draht. Simulierte Geraete haengen daran
(dieses Skript): ein "Testhandy" mit kann_medien, das jeden Medienbefehl
beantwortet, eine "PC-Weboberfläche" ohne Faehigkeit und ein "Althandy",
das nur kann_handy meldet. Spotify wird NICHT gerufen: musik._rufen ist
durch eine Attrappe ersetzt, die nur mitschreibt -- sonst wuerde die
Pruefung Saschas echte Musik anhalten.

Der Spotify-Weg wird gegen den Stand VOR Etappe 8 verglichen
(git show 76deb53:sarvis/werkzeuge/musik.py): gleiche Anfragen, gleiche Saetze.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \
        python einsatz/musik_handy_pruefen.py
"""
import asyncio, json, subprocess, sys, time, types
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
from aiohttp import ClientSession
from aiohttp.test_utils import TestServer

from sarvis import anzeige as anzeige_modul, config
from sarvis.netz import geraete, server
from sarvis.netz.traeger import NetzTraeger
from sarvis.werkzeuge import Protokoll, musik, musik_handy as mh

SCHLUESSEL = {"probe-handy": "Testhandy", "probe-pc": "PC-Weboberfläche",
              "probe-alt": "Althandy"}
geraete.pruefen = lambda s: SCHLUESSEL.get(s)
mh.ANTWORT_S = 1.5   # Zeitueberschreitung im Test nicht 5 s abwarten

ergebnisse = []
def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)

def text(r):
    return " | ".join(c.get("text", "") for c in r["content"])


# --- Spotify-Attrappe -------------------------------------------------------
class Spotify:
    def __init__(self):
        self.aufrufe = []
        self.antworten = {}      # (methode, weg) -> (status, dict)

    def __call__(self, methode, weg, **args):
        self.aufrufe.append((methode, weg, json.dumps(args.get("params") or {}, sort_keys=True)))
        return self.antworten.get((methode, weg.split("?")[0]), (204, {}))

SPIELT = {"is_playing": True, "progress_ms": 61000, "shuffle_state": False, "repeat_state": "off",
          "device": {"name": "Rechner", "volume_percent": 50},
          "item": {"name": "Teardrop", "duration_ms": 330000, "artists": [{"name": "Massive Attack"}],
                   "album": {"name": "Mezzanine"}}}


def alte_fassung():
    """musik.py vor Etappe 8, als eigenes Modul geladen."""
    try:
        quelle = subprocess.run(["git", "-C", str(WURZEL), "show", "76deb53:sarvis/werkzeuge/musik.py"],
                                capture_output=True, text=True, check=True).stdout
    except Exception:
        return None
    m = types.ModuleType("sarvis.werkzeuge.musik_alt")
    m.__package__ = "sarvis.werkzeuge"
    exec(compile(quelle, "musik_alt.py", "exec"), m.__dict__)
    return m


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

    sp = Spotify()
    musik._rufen = sp
    musik.bereit = lambda: True

    # --- Werkzeuge bauen ---------------------------------------------------
    W = {t.name: t.handler for t in musik.werkzeuge(Protokoll())}
    pruef("mit Spotify: alle fünf Musik-Werkzeuge", set(W) == {"musik_laeuft", "musik_abspielen",
          "musik_steuern", "musik_geraete", "musik_suchen"}, str(sorted(W)))
    pruef("Stufen unverändert still", all(config.WERKZEUG_STUFEN.get(n) == "still" for n in W))
    musik.bereit = lambda: False
    ohne = [t.name for t in musik.werkzeuge(Protokoll())]
    pruef("ohne Spotify: nur musik_laeuft + musik_steuern", ohne == ["musik_laeuft", "musik_steuern"], str(ohne))
    musik.bereit = lambda: True

    # --- Spotify-Weg ohne Handy: wie vor Etappe 8 --------------------------
    alt = alte_fassung()
    if alt is None:
        pruef("alte Fassung aus git geladen", False, "git show ging nicht")
    else:
        alt._rufen = sp
        A = {t.name: t.handler for t in alt.werkzeuge(Protokoll())}
        faelle = []
        for st, d in ((204, {}), (200, SPIELT), (404, {}), (500, {"x": 1})):
            faelle.append(("musik_laeuft", {}, {("GET", "/me/player"): (st, d)}))
        for was in ("pause", "weiter", "naechster", "vorheriger", "lauter", "leiser",
                    "zufall_an", "wiederholen_aus"):
            faelle.append(("musik_steuern", {"was": was}, {("GET", "/me/player"): (200, SPIELT)}))
            faelle.append(("musik_steuern", {"was": was},
                           {("PUT", "/me/player/pause"): (404, {}), ("PUT", "/me/player/play"): (404, {}),
                            ("POST", "/me/player/next"): (404, {}), ("PUT", "/me/player/shuffle"): (403, {}),
                            ("PUT", "/me/player/repeat"): (404, {}), ("GET", "/me/player"): (200, SPIELT)}))
        gleich = 0
        for name, args, antw in faelle:
            sp.antworten = antw; sp.aufrufe = []
            r_alt = await A[name](dict(args)); auf_alt = list(sp.aufrufe)
            sp.aufrufe = []
            r_neu = await W[name](dict(args)); auf_neu = list(sp.aufrufe)
            if r_alt == r_neu and auf_alt == auf_neu:
                gleich += 1
            else:
                print("   abweichend:", name, args, r_alt, r_neu, auf_alt, auf_neu)
        pruef(f"kein Handy -> Spotify-Weg wie vorher ({gleich}/{len(faelle)} Fälle gleich)",
              gleich == len(faelle))

    # --- Geraete am Draht ---------------------------------------------------
    empfangen = []       # was das Testhandy bekam
    antwort = {}         # befehl -> inhalt (Vorgabe: ok mit laufendem Stand)
    stumm = set()

    async def anmelden(schl, kann):
        ws = await s.ws_connect(basis + "/draht")
        await ws.send_json({"schluessel": schl, "kann": kann})
        return ws, await ws.receive_json()

    def stand_fuer(d):
        jetzt_ms = int(time.time() * 1000)
        st = {"app": "com.google.android.apps.youtube.music", "app_name": "YouTube Music",
              "zustand": "laeuft", "titel": "Teardrop", "interpret": "Massive Attack",
              "album": "Mezzanine", "dauer_ms": 330000, "position_ms": 61000,
              "position_zeit": jetzt_ms, "tempo": 1.0, "lautstaerke_prozent": 40}
        b = d["befehl"]
        if b == "pause":
            st["zustand"] = "pausiert"
        if b == "naechster":
            st.update(titel="Angel", position_ms=0)
        if b == "vorheriger":
            st.update(titel="Risingson", position_ms=0)
        if b == "spulen":
            st["position_ms"] = 61000 + d["versatz_s"] * 1000
        if b == "lauter":
            st["lautstaerke_prozent"] = 47
        if b == "leiser":
            st["lautstaerke_prozent"] = 33
        return st

    async def geraet_laeuft(sock, liste):
        async for m in sock:
            d = json.loads(m.data)
            if d.get("art") != "medien_befehl":
                continue
            liste.append(d)
            if d["befehl"] in stumm:
                continue
            inhalt = antwort.get(d["befehl"]) or {"ergebnis": "ok", "stand": stand_fuer(d)}
            await sock.send_json({"art": "antwort", "nummer": d["nummer"], "inhalt": inhalt})

    ws, w = await anmelden("probe-handy", ["kann_medien", "kann_handy"])
    pruef("Testhandy meldet kann_medien", w.get("art") == "willkommen")
    ws_pc, _ = await anmelden("probe-pc", [])
    pc_bekam = []
    t1 = asyncio.create_task(geraet_laeuft(ws, empfangen))
    t2 = asyncio.create_task(geraet_laeuft(ws_pc, pc_bekam))
    await asyncio.sleep(0.2)

    async def steuern(args, ziel="Testhandy", wz="musik_steuern"):
        anzeige_modul.zielen(ziel)
        vorher = len(empfangen); sp.aufrufe = []
        r = await W[wz](args)
        neu = empfangen[vorher:]
        return r, (neu[-1] if neu else None), list(sp.aufrufe)

    sp.antworten = {("GET", "/me/player"): (200, SPIELT)}

    # --- jeder Befehl ans simulierte Handy ----------------------------------
    for args, befehl, erwartet in (
        ({"was": "pause"}, "pause", "Pausiert: „Teardrop“ von Massive Attack (in YouTube Music am Handy)."),
        ({"was": "weiter"}, "abspielen", "Läuft wieder: „Teardrop“"),
        ({"was": "naechster"}, "naechster", "Jetzt läuft „Angel“ von Massive Attack"),
        ({"was": "vorheriger"}, "vorheriger", "Jetzt läuft „Risingson“"),
        ({"was": "spulen", "sekunden": 30}, "spulen", "30 Sekunden vorgespult (in YouTube Music am Handy), jetzt bei 1:31 von 5:30"),
        ({"was": "spulen", "sekunden": -15}, "spulen", "15 Sekunden zurückgespult"),
        ({"was": "lauter"}, "lauter", "Lauter (in YouTube Music am Handy), jetzt 47 Prozent."),
        ({"was": "leiser"}, "leiser", "jetzt 33 Prozent"),
    ):
        r, d, auf = await steuern(args)
        ok = (d and d["befehl"] == befehl and isinstance(d.get("gesendet"), int)
              and not r.get("is_error") and erwartet in text(r) and not auf)
        if befehl == "abspielen":
            ok = ok and "nur_wenn_laeuft" not in d
        else:
            ok = ok and d.get("nur_wenn_laeuft") is True
        if befehl == "spulen":
            ok = ok and d.get("versatz_s") == args["sekunden"] and "sekunden" not in d
        pruef(f"Handy: {args['was']}{' ' + str(args.get('sekunden')) if 'sekunden' in args else ''}",
              ok, f"{text(r)} {d}")

    r, d, auf = await steuern({"was": "naechster", "wo": "handy", "app": "Audible"})
    pruef("wo=handy + app: ohne nur_wenn_laeuft, app geht mit", d and "nur_wenn_laeuft" not in d
          and d.get("app") == "Audible", str(d))

    # --- was laeuft --------------------------------------------------------
    r, d, auf = await steuern({}, wz="musik_laeuft")
    pruef("was läuft: Handy gefragt, Klartext mit App und Stelle",
          d and d["befehl"] == "stand" and "„Teardrop“ von Massive Attack, aus Mezzanine. Läuft in YouTube Music am Handy, bei 1:01 von 5:30." in text(r)
          and not auf, text(r))

    # App meldet von sich aus -> kein Rundweg
    jetzt_ms = int(time.time() * 1000)
    await ws.send_json({"art": "medien_stand", "stand": {
        "app": "de.podcast", "app_name": "Podcasts", "zustand": "laeuft", "titel": "Folge 12",
        "album": "Lage der Nation", "dauer_ms": 3600000, "position_ms": 600000,
        "position_zeit": jetzt_ms - 10000, "tempo": 1.5, "geheim": "x" * 10}})
    await asyncio.sleep(0.2)
    r, d, auf = await steuern({}, wz="musik_laeuft")
    pruef("gemeldeter Stand: ohne Rückfrage, Stelle hochgerechnet (Tempo 1,5)",
          d is None and "„Folge 12“, aus Lage der Nation. Läuft in Podcasts am Handy, bei 10:15 von 1:00:00." in text(r),
          text(r))
    eintrag = mh._staende.get("Testhandy")
    pruef("nur bekannte Felder gemerkt, kein Verlauf", eintrag and "geheim" not in eintrag[1]
          and len(mh._staende) == 1, str(eintrag and eintrag[1]))

    # Stand null -> am Handy nichts -> Spotify
    await ws.send_json({"art": "medien_stand", "stand": None}); await asyncio.sleep(0.2)
    r, d, auf = await steuern({}, wz="musik_laeuft")
    pruef("gemeldet 'nichts' -> Spotify gefragt", d is None and "Teardrop von Massive Attack" in text(r)
          and "auf Rechner" in text(r) and auf == [("GET", "/me/player", "{}")], text(r))

    # Pausiert am Handy, Spotify nichts -> pausierter Handy-Titel
    await ws.send_json({"art": "medien_stand", "stand": {"app_name": "Audible", "zustand": "pausiert",
                        "titel": "Kapitel 3", "interpret": "Hörbuchsprecher"}})
    await asyncio.sleep(0.2)
    sp.antworten = {("GET", "/me/player"): (204, {})}
    r, d, auf = await steuern({}, wz="musik_laeuft")
    pruef("Handy pausiert + Spotify nichts -> „Pausiert in Audible am Handy“",
          "Pausiert in Audible am Handy" in text(r) and "Kapitel 3" in text(r), text(r))
    sp.antworten = {("GET", "/me/player"): (200, SPIELT)}

    # Veralteter Stand (Titel laut Uhr laengst zu Ende) -> doch fragen
    await ws.send_json({"art": "medien_stand", "stand": {"app_name": "YouTube Music", "zustand": "laeuft",
                        "titel": "Alt", "dauer_ms": 200000, "position_ms": 0,
                        "position_zeit": int(time.time() * 1000) - 3600000}})
    await asyncio.sleep(0.2)
    r, d, auf = await steuern({}, wz="musik_laeuft")
    pruef("veralteter Stand -> Handy wird gefragt", d and d["befehl"] == "stand" and "Teardrop" in text(r), text(r))

    # --- am Handy laeuft nichts -> Spotify ---------------------------------
    mh.vergessen()
    antwort["pause"] = {"ergebnis": "laeuft_nicht", "stand": {"app_name": "YouTube Music", "zustand": "pausiert"}}
    r, d, auf = await steuern({"was": "pause"})
    pruef("Handy spielt nicht -> Pause geht an Spotify", d and d["befehl"] == "pause"
          and ("PUT", "/me/player/pause", "{}") in auf and text(r) == "Erledigt.", f"{text(r)} {auf}")
    sp.antworten = {("PUT", "/me/player/pause"): (404, {}), ("GET", "/me/player"): (204, {})}
    r, d, auf = await steuern({"was": "pause"})
    pruef("nirgends läuft etwas -> ein ehrlicher Satz", "am Handy nicht und auf Spotify auch nicht" in text(r), text(r))
    sp.antworten = {("GET", "/me/player"): (200, SPIELT)}
    r, d, auf = await steuern({"was": "pause", "wo": "handy"})
    pruef("wo=handy, dort nichts -> kein Spotify", r.get("is_error") and "Am Handy läuft gerade nichts" in text(r)
          and not auf, text(r))
    antwort.clear()

    # --- Hindernisse am Handy ----------------------------------------------
    antwort["pause"] = {"ergebnis": "freigabe_fehlt", "gefragt": True}
    r, d, auf = await steuern({"was": "pause"})
    pruef("Zugriff fehlt -> Spotify versucht + Hinweis", ("PUT", "/me/player/pause", "{}") in auf
          and "Zugriff auf Benachrichtigungen" in text(r) and "gerade geöffnet" in text(r), text(r))
    antwort["pause"] = {"ergebnis": "aus"}
    r, d, auf = await steuern({"was": "pause", "wo": "handy"})
    pruef("Schalter aus, wo=handy -> ehrlich, kein Spotify", r.get("is_error") and "ausgeschaltet" in text(r)
          and not auf, text(r))
    antwort["naechster"] = {"ergebnis": "kann_nicht", "grund": "diese App lässt das Überspringen nicht zu"}
    r, d, auf = await steuern({"was": "naechster"})
    pruef("App kann es nicht -> Grund vorlesen, kein Spotify", r.get("is_error")
          and "Überspringen nicht zu" in text(r) and not auf, text(r))
    antwort.clear()
    stumm.add("pause")
    r, d, auf = await steuern({"was": "pause"})
    pruef("keine Antwort -> ehrlich, kein Spotify hinterher", r.get("is_error")
          and "nicht geantwortet" in text(r) and not auf, text(r))
    stumm.clear()

    # --- Abgrenzungen ------------------------------------------------------
    r, d, auf = await steuern({"was": "zufall_an"})
    pruef("Zufall -> nur Spotify, nichts ans Handy", d is None and ("PUT", "/me/player/shuffle?state=true", "{}") in auf, text(r))
    r, d, auf = await steuern({"was": "zufall_an", "wo": "handy"})
    pruef("Zufall am Handy -> ehrlich abgelehnt", r.get("is_error") and "nur bei Spotify" in text(r) and d is None, text(r))
    r, d, auf = await steuern({"was": "spulen"})
    pruef("spulen ohne Sekunden -> Rückfrage, nichts gesendet", r.get("is_error") and d is None, text(r))
    r, d, auf = await steuern({"was": "spulen", "sekunden": 45, "wo": "spotify"})
    pruef("spulen über Spotify (wo=spotify)", d is None and ("PUT", "/me/player/seek", '{"position_ms": 106000}') in auf
          and "1:46 von 5:30" in text(r), f"{text(r)} {auf}")

    # --- Geraete ohne Faehigkeit -------------------------------------------
    r, d, auf = await steuern({"was": "pause"}, ziel="PC-Weboberfläche")
    pruef("PC spricht -> Befehl ans verbundene Handy, Text sagt welches", d and not pc_bekam
          and "am Gerät „Testhandy“" in text(r), text(r))

    await ws.close(); t1.cancel(); await asyncio.sleep(0.2)
    pruef("Verbindung weg -> gemerkter Stand weg", not mh.gemerkter_stand(types.SimpleNamespace(name="Testhandy"))[0]
          and "Testhandy" not in mh._staende)

    ws_alt, _ = await anmelden("probe-alt", ["kann_handy", "handy:lautstaerke"])
    alt_bekam = []
    t3 = asyncio.create_task(geraet_laeuft(ws_alt, alt_bekam))
    await asyncio.sleep(0.2)
    anzeige_modul.zielen("Althandy"); sp.aufrufe = []
    r = await W["musik_steuern"]({"was": "pause"})
    pruef("Handy ohne kann_medien -> nichts gesendet, Spotify wie vorher", not alt_bekam
          and ("PUT", "/me/player/pause", "{}") in sp.aufrufe and text(r) == "Erledigt.", text(r))
    r = await W["musik_steuern"]({"was": "pause", "wo": "handy"})
    pruef("wo=handy ohne fähiges Handy -> ehrlich", r.get("is_error") and "kein Handy" in text(r) and not alt_bekam, text(r))
    # medien_stand von einem Geraet ohne Faehigkeit wird nicht gemerkt
    await ws_alt.send_json({"art": "medien_stand", "stand": {"zustand": "laeuft", "titel": "X"}})
    await asyncio.sleep(0.2)
    pruef("medien_stand ohne kann_medien ignoriert", "Althandy" not in mh._staende)

    musik.bereit = lambda: False
    W2 = {t.name: t.handler for t in musik.werkzeuge(Protokoll())}
    sp.aufrufe = []
    r = await W2["musik_steuern"]({"was": "pause"})
    pruef("weder Handy noch Spotify -> ehrlich, kein Spotify-Aufruf", r.get("is_error")
          and "weder ein Handy" in text(r) and not sp.aufrufe, text(r))

    await ws_alt.close(); t3.cancel(); t2.cancel(); await ws_pc.close()
    await s.close(); await ts.close()
    print(f"\n{sum(ok for _, ok in ergebnisse)}/{len(ergebnisse)} bestanden.")

asyncio.run(main())
sys.exit(0 if all(ok for _, ok in ergebnisse) else 1)

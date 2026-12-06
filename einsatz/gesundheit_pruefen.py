"""Prueft Etappe 11 (Gesundheit und Schlaf) in-process -- seit 06.12.2026.

Echter aiohttp-Endpunkt, ein simuliertes Handy am Draht (dieses Skript), die
echten Werkzeuge, der echte Morgen-Ueberblick und die echten Rueckfrage-Texte.
Alle Werte sind ERFUNDEN; Datenordner, Ablage und Blattverzeichnis werden
nach /tmp umgebogen. Es geht keine Push-Mitteilung raus: "melden" ist hier
eine Liste.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \\
        python einsatz/gesundheit_pruefen.py
"""
import asyncio, json, logging, os, re, shutil, sqlite3, stat, sys, tempfile, time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aiohttp import ClientSession
from aiohttp.test_utils import TestServer

from sarvis import anzeige as anzeige_modul, config, gesundheit as gs, rueckfrage
from sarvis.netz import begleiter, blaetter, geraete, server
from sarvis.netz.traeger import NetzTraeger

TMP = Path(tempfile.mkdtemp(prefix="gesundheit-"))
gs.ORDNER = TMP / "gesundheit"
config.ABLAGE = TMP / "ablage"
blaetter.VERZEICHNIS = TMP / "blaetter.json"
begleiter.anreichern = lambda kennung: {}

SCHLUESSEL = "probe-schluessel"
geraete.pruefen = lambda s: "Testhandy" if s == SCHLUESSEL else None

HEUTE = gs.heute()
T = lambda n: HEUTE - timedelta(days=n)          # noqa: E731

# Mitgeschnitten wird, was das Laufprotokoll ueber Gesundheit sagt.
protokoll = []


class _Mitschnitt(logging.Handler):
    def emit(self, r):
        protokoll.append(r.getMessage())


logging.getLogger("sarvis.gesundheit").addHandler(_Mitschnitt())
logging.getLogger("sarvis.gesundheit").setLevel(logging.INFO)

ergebnisse = []


def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)


def text(r):
    return " | ".join(c.get("text", "") for c in r["content"])


VERBOTEN = [re.compile(r"\b[a-z]+_[a-z_]+\b"), re.compile(r"\bNone\b"),
            re.compile(r"\b(?:id|nummer)\s*\d", re.I), re.compile(r"„“|\s[,?]")]


def lesbar(frage: str) -> bool:
    return not any(m.search(frage) for m in VERBOTEN)


# --- Erfundene Werte, so wie die App sie schickt -------------------------------
# Schritte: sonst 7000, die letzten drei vollen Tage kaum bewegt, heute 3000.
SCHRITTE = {T(i): 7000 for i in range(90)}
SCHRITTE.update({T(3): 1500, T(2): 1200, T(1): 1800, T(0): 3000})


def schlaf_liste():
    raus = []
    for i in range(1, 90):
        d = T(i)
        b = datetime(d.year, d.month, d.day, 23, 0) - timedelta(days=1)
        raus.append({"beginn": b.isoformat() + "+01:00",
                     "ende": (b + timedelta(minutes=420)).isoformat() + "+01:00",
                     "dauer_min": 400, "phasen": {"tief": 70, "leicht": 240, "rem": 90, "wach": 20},
                     "quelle": "com.sec.android.app.shealth", "proben": [1, 2, 3]})
    # Letzte Nacht: 23:12 bis 6:48, 31 Min. wach -> 7 Std. 5 Min. Schlaf.
    b = datetime(T(1).year, T(1).month, T(1).day, 22, 12)   # 22:12 UTC = 23:12 Berlin (Winter)
    raus.append({"beginn": b.isoformat() + "Z", "ende": (b + timedelta(minutes=456)).isoformat() + "Z",
                 "dauer_min": 425, "phasen": {"tief": 85, "leicht": 245, "rem": 95, "wach": 31}})
    # Ein Nickerchen gestern Nachmittag zaehlt nicht als Nacht.
    n = datetime(T(1).year, T(1).month, T(1).day, 14, 0)
    raus.append({"beginn": n.isoformat() + "+01:00",
                 "ende": (n + timedelta(minutes=40)).isoformat() + "+01:00", "dauer_min": 40})
    # Kaputt: Ende vor Beginn.
    raus.append({"beginn": "2026-12-01T08:00:00+01:00", "ende": "2026-12-01T07:00:00+01:00"})
    return raus


PULS = [{"datum": T(i).isoformat(), "ruhe": 58, "tag": {"min": 52, "max": 140, "mittel": 75},
         "nacht": {"min": 48, "max": 80, "mittel": 55}} for i in range(1, 90)]
PULS.append({"datum": HEUTE.isoformat(), "ruhe": 57, "nacht": {"min": 49, "max": 78, "mittel": 56}})
PULS.append({"datum": T(5).isoformat(), "ruhe": 500})          # unmoeglich -> verworfen
GEWICHT = [{"zeit": datetime(T(i).year, T(i).month, T(i).day, 7, 10).isoformat() + "+01:00",
            "kg": round(84.0 - (87 - i) / 3 * 0.05, 2)} for i in range(87, -1, -3)]

VOLL = {"von": T(89).isoformat(), "bis": HEUTE.isoformat(),
        "schritte": [{"datum": d.isoformat(), "anzahl": a} for d, a in SCHRITTE.items()]
                    + [{"datum": T(4).isoformat(), "anzahl": -5}],
        "schlaf": schlaf_liste(), "puls": PULS, "gewicht": GEWICHT}


async def main():
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    echte = anzeige_modul.Anzeige(True, traeger=traeger)
    anzeige_modul.setzen(echte)
    anzeige_modul.zielen("Testhandy")
    gezeigt = []
    echte.blatt = lambda kennung, **k: gezeigt.append((kennung, k))
    gemeldet = []
    gs.einrichten(sagen=None, melden=lambda titel, txt: gemeldet.append((titel, txt)))

    async def zuruf_an(t, g):
        pass
    ep = server.Endpunkt(zuruf_an=zuruf_an)
    app = ep.anwendung(traeger)
    ts = TestServer(app)
    await ts.start_server()
    basis = f"http://127.0.0.1:{ts.port}"
    kopf = {"X-Sarvis-Schluessel": SCHLUESSEL}
    s = ClientSession()

    # --- simuliertes Handy ------------------------------------------------
    empfangen = []
    nachliefern = {"schritte": 4321, "aus": False}
    ws = await s.ws_connect(basis + "/draht")
    await ws.send_json({"schluessel": SCHLUESSEL, "kann": ["kann_gesundheit"]})
    w = await ws.receive_json()
    pruef("Draht-Anmeldung mit kann_gesundheit", w.get("art") == "willkommen")

    async def handy():
        async for m in ws:
            d = json.loads(m.data)
            empfangen.append(d)
            if d.get("art") == "gesundheit_geloescht":
                nachliefern["aus"] = True        # wie die App: Schalter aus
            if d.get("art") == "gesundheit_abgleichen" and nachliefern["aus"]:
                await ws.send_json({"art": "antwort", "nummer": d["nummer"], "inhalt": {"ergebnis": "aus"}})
            elif d.get("art") == "gesundheit_abgleichen":
                # Wie die App: erst abgleichen, dann antworten.
                async with s.post(basis + "/gesundheit/abgleich", headers=kopf, json={
                        "von": HEUTE.isoformat(), "bis": HEUTE.isoformat(),
                        "schritte": [{"datum": HEUTE.isoformat(),
                                      "anzahl": nachliefern["schritte"]}]}) as r:
                    await r.read()
                await ws.send_json({"art": "antwort", "nummer": d["nummer"],
                                    "inhalt": {"ergebnis": "fertig"}})
    handy_t = asyncio.create_task(handy())

    # --- Abgleich ---------------------------------------------------------
    async with s.post(basis + "/gesundheit/abgleich", json=VOLL) as r:
        pruef("/gesundheit/abgleich ohne Schlüssel -> 401", r.status == 401)
    async with s.get(basis + "/gesundheit/stand", headers=kopf) as r:
        st = await r.json()
    pruef("GET /gesundheit/stand vor dem ersten Abgleich: voll_noetig", st.get("voll_noetig") is True, str(st))
    async with s.post(basis + "/gesundheit/abgleich", headers=kopf, json={"schritte": "kaputt"}) as r:
        pruef("kaputte Liste -> 400", r.status == 400)
    async with s.post(basis + "/gesundheit/abgleich", headers=kopf, json=VOLL) as r:
        d = await r.json()
    an = d.get("angenommen", {})
    pruef("voller Abgleich über 90 Tage (Unmögliches verworfen)",
          r.status == 200 and an == {"schritte": 90, "schlaf": 91, "puls": 90, "gewicht": 30}
          and d["verworfen"] == 3, str(d))
    db = gs.ORDNER / "gesundheit.sqlite"
    pruef("Speicher nur für Sarvis lesbar (Ordner 700, Datei 600)",
          stat.S_IMODE(os.stat(gs.ORDNER).st_mode) == 0o700 and stat.S_IMODE(os.stat(db).st_mode) == 0o600,
          f"{oct(stat.S_IMODE(os.stat(gs.ORDNER).st_mode))} / {oct(stat.S_IMODE(os.stat(db).st_mode))}")
    roh = db.read_bytes()
    pruef("nur Tageswerte gespeichert (keine Rohproben, keine Quell-App)",
          b"shealth" not in roh and b"proben" not in roh)
    con = sqlite3.connect(db)
    b = con.execute("SELECT beginn FROM schlaf WHERE nacht=?", (HEUTE.isoformat(),)).fetchone()
    pruef("Zeit mit Z in Berliner Wanduhr umgerechnet", b and b[0].endswith("23:12:00"), str(b))
    con.close()
    async with s.get(basis + "/gesundheit/stand", headers=kopf) as r:
        st = await r.json()
    pruef("GET /gesundheit/stand danach",
          not st["voll_noetig"] and st["arten"]["schritte"]["anzahl"] == 90
          and st["arten"]["gewicht"]["letzter"] == HEUTE.isoformat(), json.dumps(st["arten"]))

    # Ersetzen statt anhaengen: Zeitraum vorgestern bis gestern, Schlaf leer.
    async with s.post(basis + "/gesundheit/abgleich", headers=kopf, json={
            "von": T(2).isoformat(), "bis": T(1).isoformat(), "schlaf": [],
            "schritte": [{"datum": T(2).isoformat(), "anzahl": 1200},
                         {"datum": T(1).isoformat(), "anzahl": 1800}]}) as r:
        d = await r.json()
    st = gs.stand()
    pruef("Abgleich ersetzt den Zeitraum (gelöschter Schlaf verschwindet, nichts doppelt)",
          d["angenommen"] == {"schlaf": 0, "schritte": 2} and st["arten"]["schritte"]["anzahl"] == 90
          and len(gs.naechte(T(2), T(1))) == 0 and len(gs.naechte(HEUTE, HEUTE)) == 1, str(d))
    # Wieder herstellen, wie es war.
    alt = [x for x in schlaf_liste() if gs._schlaf_sauber(x)
           and T(2).isoformat() <= gs._schlaf_sauber(x)["nacht"] <= T(1).isoformat()]
    async with s.post(basis + "/gesundheit/abgleich", headers=kopf, json={
            "von": T(2).isoformat(), "bis": T(1).isoformat(), "schlaf": alt}) as r:
        await r.read()

    # --- Fragen -----------------------------------------------------------
    from sarvis.werkzeuge import gesundheit as gw
    gw.ABGLEICH_WARTEN_S = 3.0
    W = {t.name: t.handler for t in gw.werkzeuge()}

    r = await W["gesundheit"]({"was": "schlaf"})
    t = text(r)
    pruef("„Wie hab ich geschlafen?“ -> Dauer, Uhrzeiten, Phasen, Vergleich zum 7-Nächte-Schnitt",
          "Letzte Nacht: 7 Stunden 5 Minuten geschlafen, von 23:12 bis 6:48 Uhr." in t
          and "Tiefschlaf 1 Stunde 25 Minuten" in t
          and "25 Minuten mehr als dein Schnitt der 7 Nächte davor (6 Stunden 40 Minuten)" in t
          and "Diagnose" in t and gs.ARZT not in t, t)
    pruef("Nickerchen gezählt, aber nicht als Nacht", "Nickerchen" not in t
          and gs.naechte(T(1), T(1))[0]["nickerchen_min"] == 40)

    woche = [a for d, a in SCHRITTE.items() if HEUTE - timedelta(days=HEUTE.weekday()) <= d <= HEUTE]
    r = await W["gesundheit"]({"was": "schritte", "zeitraum": "diese_woche"})
    t = text(r)
    pruef("„Wie viele Schritte diese Woche?“ -> Summe der Woche",
          f"zusammen {gs.zahl(sum(woche))} an {len(woche)} Tag" in t, t)
    r = await W["gesundheit"]({"was": "schritte", "zeitraum": "7_tage", "vergleich": True})
    t = text(r)
    pruef("Schritte 7 Tage mit Vergleich zum Zeitraum davor",
          "In den 7 Tagen davor waren es im Schnitt 7.000 am Tag" in t and "weniger" in t, t)

    r = await W["gesundheit"]({"was": "puls"})
    t = text(r)
    pruef("„Wie war mein Puls in der Nacht?“",
          "Letzte Nacht lag dein Puls im Mittel bei 56, zwischen 49 und 78" in t
          and "Ruhepuls heute: 57" in t and gs.ARZT not in t, t)

    r = await W["gesundheit"]({"was": "gewicht"})
    t = text(r)
    pruef("„Wie hat sich mein Gewicht entwickelt?“ -> erste/letzte Messung, Tendenz",
          "30 Messungen, von 84,0 kg" in t and f"auf {gs.zahl(GEWICHT[-1]['kg'], 1)} kg (heute)" in t
          and "Tendenz: das Gewicht sinkt" in t, t)

    r = await W["gesundheit"]({"was": "schlaf", "zeitraum": "30_tage", "blatt": True})
    t = text(r)
    html = ""
    if gezeigt:
        eintrag = json.loads(blaetter.VERZEICHNIS.read_text())[gezeigt[-1][0]]
        html = Path(eintrag["pfad"]).read_text()
        modus = stat.S_IMODE(os.stat(eintrag["pfad"]).st_mode)
    pruef("Schlaf 30 Tage als Blatt mit Diagramm",
          "30 Nächte erfasst" in t and "Blatt mit Diagramm" in t and gezeigt
          and "<svg" in html and "Schlaf je Nacht" in html and modus == 0o600, t)
    gezeigt.clear()
    r = await W["gesundheit"]({"was": "alles", "zeitraum": "90_tage", "blatt": True})
    html = Path(json.loads(blaetter.VERZEICHNIS.read_text())[gezeigt[-1][0]]["pfad"]).read_text() if gezeigt else ""
    n = html.count('class="diagramm"')
    pruef("alles über 90 Tage als Blatt (Wochenmittel, vier Diagramme)",
          n == 4 and "KW " in html, f"{n} Diagramme")

    # Auffaellige Werte: nur der eine Satz, keine Bewertung.
    async with s.post(basis + "/gesundheit/abgleich", headers=kopf, json={
            "von": T(40).isoformat(), "bis": T(40).isoformat(),
            "puls": [{"datum": T(40).isoformat(), "ruhe": 112, "nacht": {"min": 90, "max": 131, "mittel": 104}}]}) as r:
        await r.read()
    r = await W["gesundheit"]({"was": "puls", "von": T(40).isoformat(), "bis": T(40).isoformat()})
    pruef("auffälliger Wert -> „sprich das ggf. mit deinem Arzt ab“", gs.ARZT in text(r), text(r))

    # Veraltet -> das Handy wird um einen Abgleich gebeten, danach gilt der neue Wert.
    con = sqlite3.connect(db)
    con.execute("UPDATE meta SET wert=? WHERE schluessel='zuletzt'", (str(time.time() - 7200),))
    con.commit()
    con.close()
    empfangen.clear()
    r = await W["gesundheit"]({"was": "schritte"})
    pruef("Daten älter als 30 Min. -> „gesundheit_abgleichen“ ans Handy, frischer Wert",
          any(d.get("art") == "gesundheit_abgleichen" for d in empfangen) and "4.321 Schritte" in text(r), text(r))
    empfangen.clear()
    await W["gesundheit"]({"was": "schritte"})
    pruef("frisch -> keine zweite Bitte ans Handy", not any(d.get("art") == "gesundheit_abgleichen" for d in empfangen))

    # --- Morgen-Ueberblick ------------------------------------------------
    from sarvis.werkzeuge import ueberblick as ue
    pruef("Abschnitt Schlaf im Überblick angemeldet", gw.schlaf_ueberblick in ue.LIEFERANTEN)
    alt_l = list(ue.LIEFERANTEN)
    ue.LIEFERANTEN[:] = [gw.schlaf_ueberblick]
    try:
        u = await ue.erzeugen("morgens", jetzt=datetime(HEUTE.year, HEUTE.month, HEUTE.day, 7, 0))
        pruef("Morgen-Überblick: ein Satz zum Schlaf, auch wenn sonst nichts ansteht",
              "Du hast 7 Stunden 5 Minuten geschlafen, 25 Minuten mehr als im Schnitt der letzten 7 Nächte."
              in u.sprechtext and "steht nichts an" in u.sprechtext and "7:05 h" in u.html
              and "Schlaf" not in u.push_text and "Stunden" not in u.push_text,
              f"{u.sprechtext!r} | Push {u.push_text!r}")
        u = await ue.erzeugen("abends", jetzt=datetime(HEUTE.year, HEUTE.month, HEUTE.day, 21, 0))
        pruef("Abend-Überblick: kein Schlaf", "geschlafen" not in u.sprechtext, repr(u.sprechtext))
        r = await W["gesundheit_einstellen"]({"ueberblick": False})
        u = await ue.erzeugen("morgens", jetzt=datetime(HEUTE.year, HEUTE.month, HEUTE.day, 7, 0))
        pruef("Schlaf-Satz abschaltbar", "aus" in text(r) and "geschlafen" not in u.sprechtext,
              f"{text(r)} | {u.sprechtext!r}")
        await W["gesundheit_einstellen"]({"ueberblick": True})
    finally:
        ue.LIEFERANTEN[:] = alt_l

    # --- Bewegungs-Erinnerung ----------------------------------------------
    um = lambda h, m=0, tag=HEUTE: datetime(tag.year, tag.month, tag.day, h, m)   # noqa: E731
    pruef("Erinnerung standardmäßig aus", gs.einstellungen()["erinnerung"] is False
          and await gs.erinnerung_durchgang(um(10, 5)) is None and not gemeldet)
    r = await W["gesundheit_einstellen"]({"erinnerung": True})
    pruef("Erinnerung per Sprache an", "Bewegungs-Erinnerung: an" in text(r) and "unter 2.000 Schritten" in text(r)
          and "10:00 Uhr" in text(r), text(r))
    pruef("vor der eingestellten Uhrzeit nichts", await gs.erinnerung_durchgang(um(9, 0)) is None and not gemeldet)
    m = await gs.erinnerung_durchgang(um(10, 5))
    pruef("3 Tage unter 2.000 Schritten -> sanfter Anstupser per Mitteilung",
          m is not None and gemeldet and gemeldet[-1][0] == "Kleiner Anstupser"
          and gemeldet[-1][1].startswith("Seit 3 Tagen jeweils unter 2.000 Schritten."), str(gemeldet))
    pruef("am selben Tag kein zweites Mal", await gs.erinnerung_durchgang(um(15, 0)) is None and len(gemeldet) == 1)
    pruef("am nächsten Tag nicht gleich wieder",
          await gs.erinnerung_durchgang(um(10, 5, HEUTE + timedelta(days=1))) is None and len(gemeldet) == 1)
    gs.einstellungen_setzen(letzte_erinnerung=None, letzte_pruefung=None, schwelle=1600)
    pruef("ein Tag über der Schwelle -> keine Erinnerung",
          await gs.erinnerung_durchgang(um(10, 5)) is None and len(gemeldet) == 1)
    r = await W["gesundheit_einstellen"]({"erinnerung": False})
    pruef("Erinnerung per Sprache aus", "Bewegungs-Erinnerung: aus" in text(r))

    # --- Einstellungen und Loeschen ueber HTTP ------------------------------
    async with s.post(basis + "/gesundheit/einstellungen", headers=kopf,
                      json={"erinnerung": True, "schwelle": 3000, "uhrzeit": "18:30"}) as r:
        e = await r.json()
    async with s.get(basis + "/gesundheit/einstellungen", headers=kopf) as r:
        e2 = await r.json()
    pruef("GET/POST /gesundheit/einstellungen",
          e.get("gut") and e2 == {"ueberblick": True, "erinnerung": True, "schwelle": 3000, "tage": 3,
                                  "uhrzeit": "18:30"}, str(e2))
    async with s.post(basis + "/gesundheit/loeschen", headers=kopf, json={"arten": ["gewicht"]}) as r:
        d = await r.json()
    pruef("POST /gesundheit/loeschen nur Gewicht",
          d.get("geloescht") == {"gewicht": 30} and "gewicht" not in gs.stand()["arten"]
          and "schlaf" in gs.stand()["arten"], str(d))
    r = await W["gesundheit"]({"was": "gewicht"})
    pruef("Art ohne Daten -> ehrlich", "keine Daten" in text(r), text(r))

    frage = rueckfrage.formulieren("gesundheit_vergessen", {})
    pruef("Rückfrage zum Vergessen in Klartext", lesbar(frage) and "Gesundheitsdaten" in frage, frage)
    pruef("Vergessen fragt immer, nie per Freigabe auf Zeit",
          config.WERKZEUG_STUFEN["gesundheit_vergessen"] == "fragen"
          and "gesundheit_vergessen" in config.FREIGABE_NIE
          and config.WERKZEUG_STUFEN["gesundheit"] == config.WERKZEUG_STUFEN["gesundheit_einstellen"] == "still")
    empfangen.clear()
    r = await W["gesundheit_vergessen"]({})
    await asyncio.sleep(0.3)
    pruef("„Vergiss meine Gesundheitsdaten“ -> alles weg (auch die Blätter), „gesundheit_geloescht“ ans Handy",
          "gelöscht" in text(r) and not db.exists() and gs.stand()["voll_noetig"]
          and not list(config.ABLAGE.glob("gesundheit-*.html"))
          and any(d.get("art") == "gesundheit_geloescht" for d in empfangen), text(r))
    r = await W["gesundheit"]({"was": "schlaf"})
    pruef("danach: keine Daten mehr", "noch keine Gesundheitsdaten" in text(r), text(r))

    pruef("Laufprotokoll ohne Messwerte",
          protokoll and not any(re.search(r"\b(4321|7000|84[.,]0|58)\b|kg|Stunden", z) for z in protokoll),
          " / ".join(protokoll[:3]))

    handy_t.cancel()
    await ws.close()
    await s.close()
    await ts.close()


try:
    asyncio.run(main())
finally:
    shutil.rmtree(TMP, ignore_errors=True)

gut = sum(1 for _, ok in ergebnisse if ok)
print(f"\n{gut} von {len(ergebnisse)} bestanden.")
sys.exit(0 if gut == len(ergebnisse) else 1)

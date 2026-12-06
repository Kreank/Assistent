"""Prueft Etappe 6 (Kontakte, Anrufen, SMS, Geburtstage) in-process -- seit 06.12.2026.

Echter aiohttp-Endpunkt, ein simuliertes Handy am Draht (dieses Skript), die
echte Erlaubnispruefung (hirn._darf_ich mit vorab-Klaerung) und die echten
Rueckfrage-Texte. Datenordner werden nach /tmp umgebogen. Es geht KEIN Anruf
und KEINE SMS raus: Das "Handy" ist dieses Skript und antwortet nur.

Die Kontakte sind erfunden. Google wird NICHT gefragt -- an seiner Stelle
liefert das Skript einen erfundenen Google-Kontakt, damit das Zusammenlegen
von Handy und Google geprueft ist, ohne Saschas echte Kontakte zu lesen.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \\
        python einsatz/kontakte_pruefen.py
"""
import asyncio, json, os, re, shutil, stat, sys, tempfile, time
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aiohttp import ClientSession
from aiohttp.test_utils import TestServer

from sarvis import anzeige as anzeige_modul, config, kontakte as kt, rueckfrage
from sarvis.netz import geraete, server
from sarvis.netz.traeger import NetzTraeger

TMP = Path(tempfile.mkdtemp(prefix="kontakte-"))
kt.ORDNER = TMP / "kontakte"
config.GEDAECHTNIS = TMP / "gedaechtnis"
(config.GEDAECHTNIS / "personen").mkdir(parents=True)

# Statt Google: ein erfundener Kontakt (dieselbe Form wie _google_laden).
GOOGLE = [{"id": "g:people/c1", "name": "Lisa Schmidt",
           "nummern": [{"roh": "+49 160 9876543", "norm": "491609876543", "art": "mobil", "etikett": ""}],
           "geburtstag": "", "mails": ["lisa@example.org"], "quellen": ["Google"]}]
kt._google_laden = lambda: [dict(k) for k in GOOGLE]

SCHLUESSEL = "probe-schluessel"
geraete.pruefen = lambda s: "Testhandy" if s == SCHLUESSEL else None

HEUTE = date.today()
J = HEUTE.year


def gb(tage_ab_heute: int, jahr: int) -> str:
    d = HEUTE + timedelta(days=tage_ab_heute)
    return f"{jahr:04d}-{d.month:02d}-{d.day:02d}"


# Erfundene Kontakte, so wie die App sie schickt -- mit Feldern, die NICHT
# gespeichert werden duerfen (adresse, mail, notiz, foto).
KONTAKTE = [
    {"id": "k1", "name": "Maria Müller", "geburtstag": gb(1, 1959),
     "nummern": [{"nummer": "+49 171 2345678", "art": "mobil"},
                 {"nummer": "030 1234567", "art": "festnetz"}],
     "adresse": "Musterweg 1", "mail": "maria@example.org", "notiz": "geheim", "foto": "AAAA"},
    {"id": "k2", "name": "Tom Becker", "nummern": [{"nummer": "0172 1111111", "art": "mobil"}]},
    {"id": "k3", "name": "Tom Schulz", "nummern": [{"nummer": "0173 2222222", "art": "mobil"}]},
    {"id": "k4", "name": "Lisa Schmidt", "geburtstag": gb(8, 1992),
     "nummern": [{"nummer": "0160 9876543", "art": "mobil"}]},
    {"id": "k5", "name": "Jens Meier", "geburtstag": "--03-15",
     "nummern": [{"nummer": "0331 765432", "art": "arbeit"}]},
    {"id": "k6", "name": "Ohne Nummer"},
    {"id": "", "name": "kaputt"},
]

ergebnisse = []


def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)


def text(r):
    return " | ".join(c.get("text", "") for c in r["content"])


VERBOTEN = [re.compile(r"\b[a-z]+_[a-z_]+\b"), re.compile(r"\bNone\b"),
            re.compile(r"\b(?:id|nummer)\s*\d", re.I), re.compile(r"„“|\s[,?]"),
            re.compile(r"\+49\d")]


def lesbar(frage: str) -> bool:
    return not any(m.search(frage) for m in VERBOTEN)


async def main():
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    anzeige_modul.zielen("Testhandy")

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
    antwort = {"anruf_starten": {"ergebnis": "gestartet"}, "sms_senden": {"ergebnis": "gesendet", "teile": 1}}
    ws = await s.ws_connect(basis + "/draht")
    await ws.send_json({"schluessel": SCHLUESSEL, "kann": ["kann_anrufen", "kann_sms", "kann_kontakte"]})
    w = await ws.receive_json()
    pruef("Draht-Anmeldung mit kann_anrufen/kann_sms/kann_kontakte", w.get("art") == "willkommen")

    async def handy():
        async for m in ws:
            d = json.loads(m.data)
            empfangen.append(d)
            if d.get("art") in antwort and antwort[d["art"]] is not None:
                await ws.send_json({"art": "antwort", "nummer": d["nummer"], "inhalt": antwort[d["art"]]})
    handy_t = asyncio.create_task(handy())

    # --- Abgleich ---------------------------------------------------------
    async with s.post(basis + "/kontakte/abgleich", json={"voll": True, "kontakte": []}) as r:
        pruef("/kontakte/abgleich ohne Schlüssel -> 401", r.status == 401)
    async with s.get(basis + "/kontakte/stand", headers=kopf) as r:
        st = await r.json()
    pruef("GET /kontakte/stand vor dem ersten Abgleich: voll_noetig", st.get("voll_noetig") is True, str(st))
    async with s.post(basis + "/kontakte/abgleich", headers=kopf,
                      json={"kontakte": KONTAKTE[:1]}) as r:
        d = await r.json()
    pruef("Änderungs-Abgleich ohne vorherigen vollen -> 409 voll_noetig", r.status == 409 and d.get("voll_noetig"), str(d))
    async with s.post(basis + "/kontakte/abgleich", headers=kopf,
                      json={"voll": True, "kontakte": KONTAKTE}) as r:
        d = await r.json()
    pruef("voller Abgleich", r.status == 200 and d["anzahl"] == 6 and d["verworfen"] == 1, str(d))
    datei = kt.ORDNER / "handy.json"
    gespeichert = json.loads(datei.read_text())
    maria = gespeichert["geraete"]["Testhandy"]["kontakte"]["k1"]
    pruef("nur Name, Nummern, Geburtstag gespeichert (keine Adresse/Mail/Notiz/Foto)",
          set(maria) == {"id", "name", "nummern", "geburtstag"}
          and not any(x in datei.read_text() for x in ("Musterweg", "maria@example", "geheim", "AAAA")),
          str(sorted(maria)))
    pruef("Speicher nur für Sarvis lesbar (Ordner 700, Datei 600)",
          stat.S_IMODE(os.stat(kt.ORDNER).st_mode) == 0o700 and stat.S_IMODE(os.stat(datei).st_mode) == 0o600,
          f"{oct(stat.S_IMODE(os.stat(kt.ORDNER).st_mode))} / {oct(stat.S_IMODE(os.stat(datei).st_mode))}")
    async with s.post(basis + "/kontakte/abgleich", headers=kopf, json={
            "kontakte": [{"id": "k3", "name": "Tom Schulz", "nummern": [{"nummer": "0173 3333333", "art": "mobil"}]},
                         {"id": "k7", "name": "Anna Probe", "nummern": ["0174 4444444"]}],
            "geloescht": ["k6"]}) as r:
        d = await r.json()
    pruef("Änderungs-Abgleich (1 geändert, 1 neu, 1 gelöscht)",
          d.get("neu") == 1 and d.get("geaendert") == 1 and d.get("geloescht") == 1 and d["anzahl"] == 6, str(d))
    async with s.get(basis + "/kontakte/stand", headers=kopf) as r:
        st = await r.json()
    pruef("GET /kontakte/stand danach", st.get("anzahl") == 6 and not st.get("voll_noetig"), str(st))

    # --- Suchen, Spitznamen, Gedächtnis -----------------------------------
    from sarvis.werkzeuge import kontakte as kw
    kw.ANRUF_WARTEN_S = 2.0
    kw.SMS_WARTEN_S = 2.0
    W = {t.name: t.handler for t in kw.werkzeuge()}

    r = await W["kontakt_finden"]({"name": "Lisa"})
    t = text(r)
    pruef("kontakt_finden: Handy + Google zusammengelegt (ein Eintrag, Mail von Google, Geburtstag vom Handy)",
          t.count("Lisa Schmidt") == 1 and "lisa@example.org" in t and "Handy und Google" in t and "wird 34" in t, t)
    r = await W["kontakt_finden"]({"name": "Jens Maier"})
    pruef("kontakt_finden verzeiht Hörfehler (Maier -> Meier)", "Jens Meier" in text(r), text(r))
    r = await W["kontakt_finden"]({"name": "Mama"})
    pruef("Spitzname noch unbekannt -> ehrlich + Hinweis", "niemanden" in text(r) and "spitzname_merken" in text(r), text(r))
    r = await W["spitzname_merken"]({"spitzname": "Mama", "kontakt": "Maria Müller"})
    pruef("spitzname_merken Mama -> Maria Müller", "Maria Müller" in text(r) and not r.get("is_error"), text(r))
    r = await W["spitzname_merken"]({"spitzname": "Chef", "kontakt": "Tom"})
    pruef("spitzname_merken bei zwei Toms -> Rückfrage", r.get("is_error") and "Tom Becker" in text(r) and "Tom Schulz" in text(r), text(r))
    akte = list((config.GEDAECHTNIS / "personen").glob("*.md"))
    pruef("Spitzname steht in der Akte (Gedächtnis)", any("„Mama“" in p.read_text() for p in akte), str([p.name for p in akte]))
    (config.GEDAECHTNIS / "personen" / "maria-mueller.md").open("a").write("- 2026-11-01 — mag Tulpen\n")
    r = await W["kontakt_finden"]({"name": "Mama"})
    t = text(r)
    pruef("kontakt_finden Mama -> Kontakt + Spitzname + Gedächtnis",
          "Maria Müller („Mama“)" in t and "mobil: 0171 234 56 78" in t and "Festnetz: 030 123 45 67" in t
          and "mag Tulpen" in t, t)

    # --- Mehrdeutigkeit und Rückfrage-Texte -------------------------------
    from sarvis import hirn
    gefragt = []

    async def nachfragen(werkzeug, eingabe):
        gefragt.append(rueckfrage.formulieren(werkzeug, eingabe))
        return "ja", "ja"
    kopf_hirn = SimpleNamespace(freigaben=None, aufgabe_erlaubt=set(), unbeaufsichtigt=False,
                                nachfragen=nachfragen)

    async def darf(werkzeug, eingabe):
        return await hirn.Hirn._darf_ich(kopf_hirn, f"mcp__sarvis__{werkzeug}", eingabe, None)

    e = await darf("anrufen", {"wen": "Mama"})
    pruef("„Ruf Mama an“ mit zwei Nummern -> Gegenfrage statt Ja-Frage",
          getattr(e, "message", "") and "mobil oder Festnetz?" in e.message and not gefragt,
          getattr(e, "message", ""))
    e = await darf("anrufen", {"wen": "Tom"})
    pruef("„Ruf Tom an“ bei zwei Toms -> „Meinst du Tom Becker oder Tom Schulz?“",
          "Meinst du Tom Becker oder Tom Schulz?" in getattr(e, "message", "") and not gefragt,
          getattr(e, "message", ""))
    e = await darf("anrufen", {"wen": "Kevin"})
    pruef("Unbekannter -> Sarvis soll fragen, wer gemeint ist", "niemanden" in getattr(e, "message", ""), getattr(e, "message", ""))
    e = await darf("anrufen", {"wen": "Jens", "nummernart": "mobil"})
    pruef("Art, die es nicht gibt -> sagt, welche es gibt", "Arbeit" in getattr(e, "message", ""), getattr(e, "message", ""))
    e = await darf("anrufen", {"wen": "Mama", "nummernart": "mobil"})
    frage = gefragt[-1] if gefragt else ""
    pruef("eindeutig -> Rückfrage in Klartext mit Name, Art und Nummer in Gruppen",
          type(e).__name__ == "PermissionResultAllow"
          and frage == "Soll ich Mama (Maria Müller, mobil: 0171 234 56 78) anrufen?" and lesbar(frage), frage)
    e = await darf("sms_senden", {"wen": "Mama", "text": "Meine Adresse ist Musterstraße 5, 10115 Berlin."})
    frage = gefragt[-1] if gefragt else ""
    pruef("SMS ohne Art nimmt die einzige Handynummer, liest Text vor",
          type(e).__name__ == "PermissionResultAllow" and "mobil: 0171 234 56 78" in frage
          and "„Meine Adresse ist Musterstraße 5, 10115 Berlin.“" in frage and lesbar(frage), frage)
    e = await darf("anrufen", {"rufnummer": "0331 765432"})
    frage = gefragt[-1] if gefragt else ""
    pruef("diktierte Nummer -> Kontakt erkannt", "Jens Meier" in frage and "0331 76 54 32" in frage and lesbar(frage), frage)
    e = await darf("anrufen", {"rufnummer": "0151 99887766"})
    frage = gefragt[-1] if gefragt else ""
    pruef("diktierte fremde Nummer -> Nummer in Gruppen", frage == "Soll ich 0151 99 88 77 66 anrufen?", frage)
    pruef("Anruf/SMS nie per Freigabe auf Zeit",
          {"anrufen", "sms_senden"} <= config.FREIGABE_NIE
          and config.WERKZEUG_STUFEN["anrufen"] == config.WERKZEUG_STUFEN["sms_senden"] == "fragen")

    # --- Anruf und SMS ans simulierte Handy --------------------------------
    empfangen.clear()
    r = await W["anrufen"]({"wen": "Mama", "nummernart": "mobil"})
    befehl = [d for d in empfangen if d.get("art") == "anruf_starten"]
    pruef("anrufen -> „anruf_starten“ ans Handy, Rückmeldung „gestartet“",
          befehl and befehl[0]["rufnummer"] == "+49 171 2345678" and befehl[0]["name"] == "Maria Müller"
          and befehl[0]["nummernart"] == "mobil" and "läuft" in text(r) and not r.get("is_error"),
          f"{json.dumps(befehl[:1], ensure_ascii=False)} -> {text(r)}")
    pruef("Draht-Befehl trägt nur Nummer, Name, Art",
          befehl and set(befehl[0]) == {"art", "nummer", "rufnummer", "name", "nummernart"}, str(sorted(befehl[0]) if befehl else ""))
    for ergebnis, erwartet in (("keine_berechtigung", "Erlaubnis"), ("abgelehnt", "abgebrochen"),
                               ("aus", "ausgeschaltet"), ("gewaehlt", "Wählansicht")):
        antwort["anruf_starten"] = {"ergebnis": ergebnis}
        r = await W["anrufen"]({"wen": "Tom Becker"})
        pruef(f"Anruf-Rückmeldung „{ergebnis}“", erwartet in text(r), text(r))
    antwort["anruf_starten"] = None
    r = await W["anrufen"]({"wen": "Tom Becker"})
    pruef("Handy antwortet nicht -> ehrlich", "nicht geantwortet" in text(r) and r.get("is_error"), text(r))
    antwort["anruf_starten"] = {"ergebnis": "gestartet"}

    empfangen.clear()
    r = await W["sms_senden"]({"wen": "Mama", "text": "Meine Adresse ist Musterstraße 5, 10115 Berlin."})
    befehl = [d for d in empfangen if d.get("art") == "sms_senden"]
    pruef("sms_senden -> „sms_senden“ ans Handy, Rückmeldung „gesendet“",
          befehl and befehl[0]["rufnummer"] == "+49 171 2345678"
          and befehl[0]["text"].startswith("Meine Adresse") and "raus" in text(r),
          f"{json.dumps(befehl[:1], ensure_ascii=False)} -> {text(r)}")
    antwort["sms_senden"] = {"ergebnis": "fehlgeschlagen", "grund": "kein Netz"}
    r = await W["sms_senden"]({"wen": "Tom Becker", "text": "Bin gleich da"})
    pruef("SMS-Rückmeldung „fehlgeschlagen“", "kein Netz" in text(r) and r.get("is_error"), text(r))
    antwort["sms_senden"] = None
    r = await W["sms_senden"]({"wen": "Tom Becker", "text": "Bin gleich da"})
    pruef("SMS ohne Antwort -> nicht nochmal senden", "NICHT noch einmal" in text(r), text(r))
    antwort["sms_senden"] = {"ergebnis": "gesendet"}

    empfangen.clear()
    anzeige_modul.zielen("Rechner")
    r = await W["anrufen"]({"wen": "Tom Becker"})
    await asyncio.sleep(0.2)
    pruef("Sascha spricht am Rechner -> kein Anruf übers Handy",
          r.get("is_error") and "nur über das Handy" in text(r)
          and not any(d.get("art") == "anruf_starten" for d in empfangen), text(r))
    anzeige_modul.zielen("Testhandy")

    # --- Geburtstage ------------------------------------------------------
    r = await W["geburtstage"]({"wer": "Lisa"})
    pruef("„Wann hat Lisa Geburtstag?“", "wird 34" in text(r) and "in 8 Tagen" in text(r), text(r))
    r = await W["geburtstage"]({"wer": "Mama"})
    pruef("Geburtstag über Spitzname", "morgen" in text(r) and "wird 67" in text(r), text(r))
    r = await W["geburtstage"]({"tage": 10})
    pruef("Geburtstage der nächsten 10 Tage", "Mama" in text(r) and "Lisa Schmidt" in text(r)
          and "Jens" not in text(r), text(r))

    from sarvis.werkzeuge import ueberblick as ue
    pruef("Abschnitt Geburtstage im Überblick angemeldet", kw.geburtstage_ueberblick in ue.LIEFERANTEN,
          str([getattr(l, "__name__", "?") for l in ue.LIEFERANTEN]))
    alt = list(ue.LIEFERANTEN)
    ue.LIEFERANTEN[:] = [kw.geburtstage_ueberblick]
    try:
        morgen = HEUTE + timedelta(days=1)
        u = await ue.erzeugen("morgens", jetzt=datetime(morgen.year, morgen.month, morgen.day, 7, 0))
        a = next((x for x in u.abschnitte if x.titel == "Geburtstage"), None)
        pruef("Morgen-Überblick: Tag selbst + eine Woche vorher",
              a is not None and "Mama hat heute Geburtstag und wird 67." in u.sprechtext
              and "In einer Woche hat Lisa Schmidt Geburtstag." in u.sprechtext
              and "Geburtstage" in u.html and "Geburtstag: Mama" in u.push_text,
              f"{u.sprechtext!r} | Push {u.push_text!r}")
        u = await ue.erzeugen("abends", jetzt=datetime(HEUTE.year, HEUTE.month, HEUTE.day, 21, 0))
        pruef("Abend-Überblick: morgen hat Mama Geburtstag",
              "Mama hat morgen Geburtstag und wird 67." in u.sprechtext and "Lisa" not in u.sprechtext,
              repr(u.sprechtext))
        leer = HEUTE + timedelta(days=3)
        u = await ue.erzeugen("morgens", jetzt=datetime(leer.year, leer.month, leer.day, 7, 0))
        pruef("Tag ohne Geburtstag -> kein Abschnitt", not any(x.titel == "Geburtstage" for x in u.abschnitte),
              repr(u.sprechtext))
    finally:
        ue.LIEFERANTEN[:] = alt

    # --- Anrufbeantworter kennt Handy-Kontakte -----------------------------
    from sarvis.netz import telefon
    telefon._kontakte.update({"zeit": time.time(), "nummern": {}})
    pruef("Anrufbeantworter: Name zur Nummer aus Handy-Kontakten",
          await telefon.name_zu("+491722222222") == "" and await telefon.name_zu("01721111111") == "Tom Becker")

    # --- Einstellungen, Löschen -------------------------------------------
    async with s.get(basis + "/kontakte/spitznamen", headers=kopf) as r:
        sp = await r.json()
    pruef("GET /kontakte/spitznamen", sp["spitznamen"] and sp["spitznamen"][0]["name"] == "Maria Müller", str(sp))
    async with s.post(basis + "/kontakte/spitznamen/loeschen", headers=kopf, json={"spitzname": "mama"}) as r:
        pruef("POST /kontakte/spitznamen/loeschen", r.status == 200 and not kt.spitznamen())
    async with s.post(basis + "/kontakte/loeschen", headers=kopf, json={}) as r:
        d = await r.json()
    pruef("POST /kontakte/loeschen -> Kopie weg", d.get("geloescht") == 6 and not datei.exists()
          and kt.finden("Tom Becker") == [], str(d))
    async with s.post(basis + "/kontakte/abgleich", headers=kopf, json={"voll": True, "kontakte": KONTAKTE[:2]}) as r:
        pass
    empfangen.clear()
    r = await W["kontakte_loeschen"]({})
    await asyncio.sleep(0.3)
    pruef("kontakte_loeschen per Sprache -> „kontakte_geloescht“ ans Handy",
          "2 Kontakte" in text(r) and any(d.get("art") == "kontakte_geloescht" for d in empfangen), text(r))
    pruef("Rückfrage zum Löschen in Klartext",
          lesbar(rueckfrage.formulieren("kontakte_loeschen", {})), rueckfrage.formulieren("kontakte_loeschen", {}))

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

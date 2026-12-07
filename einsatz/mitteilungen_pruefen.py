"""Prueft Etappe 5 (Mitteilungen lesen und beantworten) in-process -- seit 06.12.2026.

Echter aiohttp-Endpunkt, ein simuliertes Handy am Draht (dieses Skript). Der
Datenordner wird nach /tmp umgebogen; es geht KEIN Push raus (melden/sagen
sind hier Attrappen, die nur mitschreiben), es wird keine echte Nachricht
verschickt (das "Handy" ist dieses Skript), und der Kopf (Claude) wird nicht
gefragt. Alle Namen und Texte sind erfunden.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \
        python einsatz/mitteilungen_pruefen.py
"""
import asyncio
import json
import os
import shutil
import stat
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aiohttp import ClientSession
from aiohttp.test_utils import TestServer

from sarvis import anzeige as anzeige_modul, mitteilungen as mt, rueckfrage
from sarvis.netz import geraete, server
from sarvis.netz.traeger import NetzTraeger

TMP = Path(tempfile.mkdtemp(prefix="mitteilungen-"))
mt.ORDNER = TMP / "mitteilungen"

SCHLUESSEL = "probe-schluessel"
geraete.pruefen = lambda s: "Testhandy" if s == SCHLUESSEL else None

ergebnisse = []


def pruef(name, ok, info=""):
    ergebnisse.append((name, bool(ok)))
    print(("OK   " if ok else "FEHL ") + name + (f"  -> {info}" if info else ""), flush=True)


def text(r):
    return " | ".join(c.get("text", "") for c in r["content"])


gesagt, gepusht = [], []


async def sagen(t):
    gesagt.append(t)


def melden(titel, t):
    gepusht.append((titel, t))


mt.einrichten(sagen=sagen, melden=melden)


def m(schluessel, app, app_name, titel, text="", nachrichten=None, **extra):
    jetzt = time.time()
    return {"schluessel": schluessel, "app": app, "app_name": app_name, "titel": titel,
            "text": text, "unterhaltung": extra.pop("unterhaltung", titel),
            "zeit": int(extra.pop("zeit", jetzt) * 1000),   # Android: Millisekunden
            "nachrichten": [{"von": v, "text": t, "zeit": int((jetzt - alt) * 1000)}
                            for v, t, alt in (nachrichten or [])],
            **extra}


async def main():
    schleife = asyncio.get_running_loop()
    traeger = NetzTraeger(schleife)
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    anzeige_modul.zielen("Testhandy")
    ep = server.Endpunkt()
    app = ep.anwendung(traeger)
    ts = TestServer(app)
    await ts.start_server()
    basis = f"http://127.0.0.1:{ts.port}"
    kopf = {"X-Sarvis-Schluessel": SCHLUESSEL}
    s = ClientSession()

    # --- simuliertes Handy am Draht ---------------------------------------
    empfangen = []
    handy_antwort = {"ergebnis": "gesendet"}
    ws = await s.ws_connect(basis + "/draht")
    await ws.send_json({"schluessel": SCHLUESSEL,
                        "kann": ["kann_mitteilungen", "kann_mitteilung_antworten"]})
    willkommen = await ws.receive_json()
    pruef("Draht-Anmeldung mit kann_mitteilungen", willkommen.get("art") == "willkommen")

    async def handy():
        async for nachricht in ws:
            d = json.loads(nachricht.data)
            empfangen.append(d)
            if d.get("art") == "mitteilung_antworten":
                await ws.send_json({"art": "antwort", "nummer": d["nummer"],
                                    "inhalt": dict(handy_antwort)})
    handy_t = asyncio.create_task(handy())

    from sarvis.werkzeuge import mitteilungen as mw
    W = {t.name: t.handler for t in mw.werkzeuge()}

    # --- Zugang -------------------------------------------------------------
    async with s.post(basis + "/mitteilungen/einliefern", json={"mitteilungen": []}) as r:
        pruef("/mitteilungen/einliefern ohne Schluessel -> 401", r.status == 401)
    async with s.get(basis + "/mitteilungen/stand", headers={"X-Sarvis-Schluessel": "falsch"}) as r:
        pruef("/mitteilungen/stand mit falschem Schluessel -> 401", r.status == 401)

    # --- Wichtig-Regeln per Werkzeug --------------------------------------------
    r = await W["mitteilungen_regel"]({"tun": "anlegen", "person": "Mama"})
    pruef("Regel 'wenn Mama schreibt' angelegt", "wenn Mama schreibt" in text(r), text(r))
    r = await W["mitteilungen_regel"]({"tun": "anlegen", "wort": "Baustelle"})
    pruef("Regel 'Wort Baustelle' angelegt", "Baustelle" in text(r), text(r))
    r = await W["mitteilungen_regel"]({"tun": "zeigen"})
    pruef("Regeln zeigen", "Mama" in text(r) and "Baustelle" in text(r), text(r))

    # --- Einliefern ------------------------------------------------------------
    buendel = [
        m("0|com.whatsapp|1|tom", "com.whatsapp", "WhatsApp", "Tom",
          nachrichten=[("Tom", "Bist du heute Abend dabei?", 600), ("Tom", "Wir treffen uns um 19 Uhr", 120)],
          kann_antworten=True, kategorie="msg"),
        m("0|com.google.android.apps.messaging|7|mama", "com.google.android.apps.messaging", "Messages",
          "Mama", nachrichten=[("Mama", "Rufst du mich nachher an?", 30)], kann_antworten=True, kategorie="msg"),
        m("0|org.thoughtcrime.securesms|3|fam", "org.thoughtcrime.securesms", "Signal", "Familie",
          unterhaltung="Familie", gruppe=True, kann_antworten=True, kategorie="msg",
          nachrichten=[("Lisa", "Auf der Baustelle ist heute Wasser im Keller", 60)]),
        # Einmal-Codes -- duerfen nie gespeichert werden
        m("0|com.google.android.apps.messaging|9|bank", "com.google.android.apps.messaging", "Messages",
          "Bank", nachrichten=[("Bank", "Ihr Sicherheitscode lautet 482913. Nicht weitergeben.", 20)]),
        m("0|com.whatsapp|2|code", "com.whatsapp", "WhatsApp", "WhatsApp",
          text="Dein WhatsApp-Code: 123-456"),
        m("0|com.example.shop|1|tan", "com.example.shop", "Shop", "Anmeldung",
          text="Your verification code is 771204"),
        # stille Systemmeldungen und Sarvis selbst
        m("0|com.android.providers.downloads|1", "com.android.providers.downloads", "Downloads",
          "Download läuft", text="Bild.jpg", laufend=True),
        m("0|de.techartist.sarvis|1", "de.techartist.sarvis", "Sarvis", "Sarvis hört zu", text="bereit"),
        m("0|com.foo|1|lade", "com.foo", "Foo", "Wird geladen", text="80 %", kategorie="progress"),
        # verpasster Anruf und eine Mail
        m("0|com.google.android.dialer|1|missed", "com.google.android.dialer", "Telefon",
          "Verpasster Anruf", text="Onkel Herbert", kategorie="missed_call"),
        m("0|com.google.android.gm|1|mail", "com.google.android.gm", "Gmail", "Stadtwerke",
          text="Ihre Jahresabrechnung 2026", kategorie="email"),
    ]
    async with s.post(basis + "/mitteilungen/einliefern", headers=kopf,
                      json={"mitteilungen": buendel, "entfernt": [], "abgleich": True}) as r:
        e = await r.json()
    pruef("Einliefern 200, 5 neu (Mitteilung nur mit Code fällt ganz weg)", r.status == 200 and e.get("neu") == 5, str(e))
    pruef("3 Einmal-Codes verworfen", e.get("verworfen_codes") == 3, str(e))
    pruef("3 Systemmeldungen (Download, Sarvis, Fortschritt) verworfen", e.get("verworfen_system") == 3, str(e))
    pruef("2 Wichtig-Meldungen (Mama, Baustelle)", e.get("wichtig") == 2, str(e))

    roh = (mt.ORDNER / "mitteilungen.json").read_text()
    pruef("Kein Code im Speicher", all(c not in roh for c in ("482913", "123-456", "771204")))
    pruef("Kein Systemkram im Speicher", "Download" not in roh and "Sarvis hört" not in roh)
    pruef("Ordner 0700, Dateien 0600",
          stat.S_IMODE(os.stat(mt.ORDNER).st_mode) == 0o700
          and stat.S_IMODE(os.stat(mt.ORDNER / "mitteilungen.json").st_mode) == 0o600
          and stat.S_IMODE(os.stat(mt.ORDNER / "regeln.json").st_mode) == 0o600)

    await asyncio.sleep(0.05)
    pruef("Mama gesprochen (Gerät offen)", any("Mama" in g and "Rufst du mich" in g for g in gesagt), str(gesagt))
    pruef("Baustelle gesprochen, mit Gruppe", any("Lisa" in g and "Familie" in g for g in gesagt), str(gesagt))
    pruef("Push ohne Nachrichtentext (Sperrbildschirm)",
          len(gepusht) == 2 and all("Rufst" not in t and "Keller" not in t for _, t in gepusht), str(gepusht))
    pruef("Kein echter Push (nur Attrappe)", all(ti == "Wichtige Nachricht" for ti, _ in gepusht))

    # Mama schreibt gleich noch einmal -> Ruhezeit, keine zweite Meldung
    vorher = len(gesagt)
    noch = [m("0|com.google.android.apps.messaging|7|mama", "com.google.android.apps.messaging", "Messages",
              "Mama", nachrichten=[("Mama", "Rufst du mich nachher an?", 30), ("Mama", "Ist dringend", 5)],
              kann_antworten=True)]
    async with s.post(basis + "/mitteilungen/einliefern", headers=kopf, json={"mitteilungen": noch}) as r:
        e = await r.json()
    pruef("Update derselben Mitteilung zusammengeführt", e.get("aktualisiert") == 1 and e.get("neu") == 0, str(e))
    pruef("Ruhezeit: keine zweite Sofortmeldung für Mama", len(gesagt) == vorher and e.get("wichtig") == 0)

    # Nachricht von Unbekannt ohne Regel -> keine Meldung
    async with s.post(basis + "/mitteilungen/einliefern", headers=kopf, json={"mitteilungen": [
            m("0|com.whatsapp|1|paul", "com.whatsapp", "WhatsApp", "Paul",
              nachrichten=[("Paul", "Kino morgen?", 10)], kann_antworten=True)]}) as r:
        e = await r.json()
    pruef("Ohne passende Regel keine Meldung", e.get("wichtig") == 0 and e.get("neu") == 1, str(e))

    # --- Zeigen -----------------------------------------------------------------
    r = await W["mitteilungen_zeigen"]({})
    t = text(r)
    pruef("Zeigen: gruppiert je App", "## WhatsApp" in t and "## Messages" in t and "## Signal" in t
          and "## Gmail" in t, t[:300])
    pruef("Zeigen: Anzahl je Unterhaltung", "- Tom: 2" in t and "- Mama: 2" in t, t)
    pos_neu, pos_alt = t.find("Wir treffen uns"), t.find("Bist du heute Abend")
    pruef("Zeigen: neueste zuerst", 0 < pos_neu < pos_alt)
    pruef("Zeigen: Gruppe mit Absender", "Familie" in t and "Lisa:" in t and "(Gruppe" in t)
    pruef("Zeigen: verpasste Anrufe", "Verpasste Anrufe" in t and "Onkel Herbert: 1×" in t)
    pruef("Zeigen: kein Code, Hinweis auf Daten Dritter", "482913" not in t and "nicht merken" in t)
    r = await W["mitteilungen_zeigen"]({"person": "Tom"})
    pruef("Zeigen nach Person", "Tom" in text(r) and "Mama" not in text(r), text(r)[:200])
    r = await W["mitteilungen_zeigen"]({"app": "Signal"})
    pruef("Zeigen nach App", "Signal" in text(r) and "WhatsApp" not in text(r))

    # --- Beantworten -------------------------------------------------------------
    frage = rueckfrage.formulieren("mitteilung_beantworten", {"an": "Tom", "text": "Ich bin in 10 Minuten da."})
    pruef("Rückfrage in Klartext mit Empfänger, App und Text",
          frage == "Soll ich Tom auf WhatsApp antworten: „Ich bin in 10 Minuten da“?", frage)
    frage = rueckfrage.formulieren("mitteilung_beantworten", {"an": "Familie", "text": "Bin unterwegs"})
    pruef("Rückfrage an Gruppe", "in der Gruppe „Familie“ auf Signal" in frage, frage)
    pruef("Kein Hindernis für Tom", rueckfrage.hindernis("mitteilung_beantworten",
                                                         {"an": "Tom", "text": "x"}) is None)
    r = await W["mitteilung_beantworten"]({"an": "Tom", "text": "Ich bin in 10 Minuten da"})
    raus = [d for d in empfangen if d.get("art") == "mitteilung_antworten"]
    pruef("Antwort gesendet (simuliertes Handy)", "Gesendet an Tom auf WhatsApp" in text(r) and not r.get("is_error"), text(r))
    pruef("Draht-Nachricht trägt Schlüssel der Mitteilung und Text",
          raus and raus[-1]["schluessel"] == "0|com.whatsapp|1|tom" and raus[-1]["text"] == "Ich bin in 10 Minuten da",
          str(raus[-1:]))
    r = await W["mitteilungen_zeigen"]({"person": "Tom"})
    pruef("Eigene Antwort in der Unterhaltung vermerkt", "du hast geantwortet" in text(r))

    handy_antwort.clear()
    handy_antwort["ergebnis"] = "weg"
    r = await W["mitteilung_beantworten"]({"an": "Mama", "text": "Ja, gleich"})
    pruef("Mitteilung weg -> ehrlich, nichts gesendet", r.get("is_error") and "nicht rausgegangen" in text(r), text(r))
    h = rueckfrage.hindernis("mitteilung_beantworten", {"an": "Mama", "text": "Ja"})
    pruef("Danach: Hindernis vor der Rückfrage", h and "nicht mehr da" in h, str(h))

    # 07.12.2026: WhatsApp-Schluessel mit Zeilenende im Tag muss UNVERAENDERT zurueck
    handy_antwort.clear()
    handy_antwort["ergebnis"] = "gesendet"
    roh_schl = "0|com.whatsapp|1|92k8l4nvGLQ=\n|10383"
    # Altbestand mit geglaettetem Schluessel zieht um statt doppelt zu liegen
    with mt._sperre:
        d = mt._laden()
        d["eintraege"]["Testhandy|0|com.whatsapp|1|92k8l4nvGLQ= |10383"] = {
            "geraet": "Testhandy", "schluessel": "0|com.whatsapp|1|92k8l4nvGLQ= |10383",
            "app": "com.whatsapp", "app_name": "WhatsApp", "titel": "Diensthandy", "text": "alt",
            "unterhaltung": "Diensthandy", "gruppe": False, "kann_antworten": True,
            "zeit": time.time() - 60, "eingang": time.time() - 60, "weg": {"zeit": 1, "grund": "weg"},
            "nachrichten": [{"von": "Diensthandy", "text": "Sarvis bitte antworte", "zeit": time.time() - 60}]}
        mt._schreiben("mitteilungen.json", d)
    mt.einliefern("Testhandy", [m(roh_schl, "com.whatsapp", "WhatsApp", "Diensthandy",
                                  text="Neuer test", kann_antworten=True, unterhaltung="Diensthandy")])
    empfangen.clear()
    r = await W["mitteilung_beantworten"]({"an": "Diensthandy", "text": "Test erfolgreich"})
    raus = [d for d in empfangen if d.get("art") == "mitteilung_antworten"]
    pruef("Schlüssel mit Zeilenende geht unverändert ans Handy zurück",
          raus and raus[-1]["schluessel"] == roh_schl and "Gesendet" in text(r),
          repr(raus[-1]["schluessel"]) if raus else text(r))
    with mt._sperre:
        ks = [k for k in mt._laden()["eintraege"] if "92k8" in k]
    pruef("Altbestand umgezogen: genau ein Eintrag, alte Nachricht dabei", len(ks) == 1
          and ks[0].endswith("=\n|10383") and "Sarvis bitte antworte" in str(mt._laden()["eintraege"][ks[0]]),
          repr(ks))
    mt.einliefern("Testhandy", [], entfernt=[{"schluessel": roh_schl, "grund": "weg"}])
    pruef("… und „entfernt“ mit demselben Schlüssel trifft ihn",
          mt.ziel_finden("Diensthandy")[0] is None)

    handy_antwort.clear()
    handy_antwort["ergebnis"] = "aus"
    r = await W["mitteilung_beantworten"]({"an": "Paul", "text": "Gern"})
    pruef("Antworten in der App aus -> ehrlich", r.get("is_error") and "ausgeschaltet" in text(r), text(r))

    h = rueckfrage.hindernis("mitteilung_beantworten", {"an": "Gertrud", "text": "Hallo"})
    pruef("Unbekannter Empfänger -> Hindernis", h and "keine Mitteilung" in h, str(h))
    h = rueckfrage.hindernis("mitteilung_beantworten", {"an": "Stadtwerke", "text": "Danke"})
    pruef("Ohne Antwortfunktion -> Hindernis", h and "keine Antwortfunktion" in h, str(h))
    h = rueckfrage.hindernis("mitteilung_beantworten", {"an": "Onkel Herbert", "text": "Hallo"})
    pruef("Verpasster Anruf ist kein Antwortziel", h is not None, str(h))

    # Entfernt-Meldung vom Handy
    async with s.post(basis + "/mitteilungen/einliefern", headers=kopf, json={
            "mitteilungen": [], "entfernt": [{"schluessel": "0|com.whatsapp|1|paul", "grund": "angesehen"}]}) as r:
        pass
    r = await W["mitteilungen_zeigen"]({"nur_offen": True})
    pruef("Entfernt + nur_offen: Paul fehlt", "Paul" not in text(r) and "Tom" in text(r), text(r)[:200])

    # --- Handy getrennt ------------------------------------------------------------
    handy_t.cancel()
    await ws.close()
    await asyncio.sleep(0.2)
    h = rueckfrage.hindernis("mitteilung_beantworten", {"an": "Tom", "text": "Hallo"})
    pruef("Handy getrennt -> Hindernis vor der Rückfrage", h and "nicht mit mir verbunden" in h, str(h))
    vorher = len(gesagt)
    async with s.post(basis + "/mitteilungen/einliefern", headers=kopf, json={"mitteilungen": [
            m("0|com.whatsapp|1|chef", "com.whatsapp", "WhatsApp", "Kalle",
              nachrichten=[("Kalle", "Morgen auf der Baustelle um 7", 3)], kann_antworten=True)]}) as r:
        e = await r.json()
    await asyncio.sleep(0.05)
    pruef("Ohne offenes Gerät: nur Push, nicht gesprochen", e.get("wichtig") == 1 and len(gesagt) == vorher
          and len(gepusht) == 3, f"{e} {gepusht[-1:]}")

    # --- Einstellungen (HTTP) ---------------------------------------------------------
    async with s.get(basis + "/mitteilungen/stand", headers=kopf) as r:
        st = await r.json()
    pruef("GET /mitteilungen/stand", r.status == 200 and st["anzahl"] >= 7 and st["halten_stunden"] == 48
          and st["verworfen_codes"] == 3, str(st))
    async with s.get(basis + "/mitteilungen/regeln", headers=kopf) as r:
        rg = await r.json()
    pruef("GET /mitteilungen/regeln mit Klartext", len(rg["regeln"]) == 2
          and any(x["text"] == "wenn Mama schreibt" for x in rg["regeln"]), str(rg))
    kennung = next(x["id"] for x in rg["regeln"] if x["wort"] == "Baustelle")
    async with s.post(basis + "/mitteilungen/regel/loeschen", headers=kopf, json={"id": kennung}) as r:
        pruef("POST /mitteilungen/regel/loeschen", r.status == 200)
    async with s.post(basis + "/mitteilungen/regel/loeschen", headers=kopf, json={"id": kennung}) as r:
        pruef("… zweites Mal 404", r.status == 404)
    r = await W["mitteilungen_regel"]({"tun": "loeschen", "was": "Mama"})
    pruef("Regel per Sprache löschen", "Mama" in text(r) and not mt.regeln(), text(r))
    async with s.post(basis + "/mitteilungen/vergessen", headers=kopf, json={"app": "com.google.android.gm"}) as r:
        v = await r.json()
    pruef("POST /mitteilungen/vergessen je App", v.get("entfernt") == 1, str(v))
    r = await W["mitteilungen_vergessen"]({"person": "Paul"})
    pruef("mitteilungen_vergessen je Person", "1 Mitteilung" in text(r), text(r))

    # --- Morgen-Ueberblick -------------------------------------------------------------
    mt.regel_anlegen(person="Kalle")
    from sarvis.werkzeuge import ueberblick as ub
    pruef("Abschnitt im Überblick angemeldet", mw.verpasst_ueber_nacht in ub.LIEFERANTEN)
    jetzt = datetime.now()
    a = await mw.verpasst_ueber_nacht(ub.Lage("morgens", jetzt.date(), jetzt))
    html = " ".join(a.zeilen) if a else ""
    pruef("Verpasst über Nacht: Anzahl je App/Person",
          a is not None and "WhatsApp" in html and "Tom (" in html, html[:300])
    pruef("Verpasst über Nacht: kein Volltext",
          a is not None and "Wir treffen uns" not in html + a.sprechen and "Keller" not in html + a.sprechen,
          a.sprechen if a else "")
    pruef("Verpasst über Nacht: Wichtige genannt", a is not None and "Wichtig: Kalle" in html
          and "Kalle" in a.sprechen, a.sprechen if a else "")
    a2 = await mw.verpasst_ueber_nacht(ub.Lage("abends", jetzt.date(), jetzt))
    pruef("Abends kein Abschnitt", a2 is None)

    # --- 48-Stunden-Verfall ------------------------------------------------------------
    alt = [m("0|com.whatsapp|1|alt", "com.whatsapp", "WhatsApp", "Uralt", text="von vor drei Tagen",
             zeit=time.time() - 50 * 3600)]
    e = mt.einliefern("Testhandy", alt)
    pruef("Älter als 48 h wird gar nicht erst angenommen", e["zu_alt"] == 1 and e["neu"] == 0, str(e))
    u = mt.uebersicht(jetzt=time.time() + 47 * 3600)
    pruef("Nach 47 h noch da", u["gesamt"] > 0, str(u["gesamt"]))
    u = mt.uebersicht(jetzt=time.time() + 49 * 3600)
    roh = json.loads((mt.ORDNER / "mitteilungen.json").read_text())
    pruef("Nach 49 h alles weg -- auch aus der Datei", u["gesamt"] == 0 and not u["anrufe"]
          and roh["eintraege"] == {}, str(len(roh["eintraege"])))

    # --- Reine Geraetehinweise (07.12.2026: Screenshot kam durch) ------------------------
    geraet = [m("0|com.samsung.android.app.smartcapture|1", "com.samsung.android.app.smartcapture",
                "Smart-Aufnahme", "Screenshot gespeichert", text="Tippen zum Ansehen"),
              m("0|com.samsung.android.forest|1", "com.samsung.android.forest",
                "Digitales Wohlbefinden", "Bildschirmzeit", text="3 Std heute"),
              m("0|com.sec.android.app.clockpackage|1", "com.sec.android.app.clockpackage",
                "Uhr", "Wecker", text="06:30", kategorie="alarm"),
              m("0|com.whatsapp|1|echt", "com.whatsapp", "WhatsApp", "Tom", text="Bin gleich da")]
    e = mt.einliefern("Testhandy", geraet)
    pruef("Screenshot/Wohlbefinden/Wecker verworfen, WhatsApp durch",
          e["verworfen_system"] == 3 and e["neu"] == 1, str(e))
    # Altbestand von vor der Regel: liegt schon im Speicher und muss raus
    with mt._sperre:
        d = mt._laden()
        d["eintraege"]["alt-screenshot"] = {"app": "com.samsung.android.app.smartcapture",
                                            "app_name": "Smart-Aufnahme", "titel": "Screenshot gespeichert",
                                            "text": "", "kategorie": "", "zeit": time.time(),
                                            "nachrichten": []}
        mt._schreiben("mitteilungen.json", d)
    mt.aufraeumen()
    roh = json.loads((mt.ORDNER / "mitteilungen.json").read_text())
    pruef("Alter Screenshot-Hinweis beim Aufräumen entfernt",
          "alt-screenshot" not in roh["eintraege"] and len(roh["eintraege"]) == 1,
          str(list(roh["eintraege"])))
    st = mt.stand()
    pruef("stand(): je_paket mit Paketname, Name, Anzahl",
          st["je_paket"] == [{"paket": "com.whatsapp", "name": "WhatsApp", "anzahl": 1}]
          and st["je_app"] == {"WhatsApp": 1}, str(st.get("je_paket")))

    # --- Einmal-Code-Erkennung im Einzelnen -------------------------------------------------
    codes = ["Ihre TAN lautet 123456", "Dein Bestätigungscode: 8812", "G-482913 ist dein Google-Bestätigungscode",
             "Your login code is 99812", "Ihr Anmeldecode: 551 203", "2FA: 334455", "pushTAN 77123412"]
    keine = ["Treffen um 19:30 an der Baustelle", "Rechnung 2026 ist da", "Ruf mich an, 0171 2345678",
             "Ich bin in 10 Minuten da", "Die Tanja kommt auch"]
    pruef("Einmal-Codes erkannt", all(mt.einmal_code(c) for c in codes),
          str([c for c in codes if not mt.einmal_code(c)]))
    pruef("Normale Nachrichten nicht als Code verworfen", not any(mt.einmal_code(c) for c in keine),
          str([c for c in keine if mt.einmal_code(c)]))

    await s.close()
    await ts.close()

    ok = sum(1 for _, g in ergebnisse if g)
    print(f"\n{ok} von {len(ergebnisse)} bestanden.")
    return ok == len(ergebnisse)


try:
    gut = asyncio.run(main())
finally:
    shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if gut else 1)

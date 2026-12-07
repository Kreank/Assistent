"""Prüfung: Handschrift-Notizen (07.12.2026). Wegwerf-Datenbank, echte Wege.

    docker exec -i -u 1000 -w /srv/storage/projects/sarvis sarvis \\
        python einsatz/handschrift_pruefen.py [schnell]

Teil 1 (immer, ohne Modell): Schnittstelle, Grenzen, Idempotenz, Original,
         Fehlerfall (Modellantwort unlesbar -> Notiz bleibt), 409.
Teil 2 (ohne "schnell"): ECHTES Lesen der Testseiten aus
         einsatz/handschrift_testseiten.py mit dem Lesemodell -- KEINE echte
         Handschrift, sondern Handschrift-Schriften mit Zittern. Misst
         Tabelle, Kästchen, Termin/Erinnerung mit Datum relativ zu `erstellt`,
         Ordner vom Blatt, Frage, Nachricht, Skizze, Weiterschreiben, langes Blatt.
Teil 3 (ohne "schnell"): ECHT ausführen -- Google Kalender, Google Aufgaben,
         Erinnerung (Wecker in der Wegwerf-Ablage), Antwort auf die Frage,
         Nachrichtenentwurf. Testeinträge heißen „Prüfung Handschrift (kann
         weg)“ und werden danach gelöscht. Es wird nichts verschickt.
"""
import asyncio
import base64
import json
import re
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aiohttp import ClientSession                         # noqa: E402
from aiohttp.test_utils import TestServer                 # noqa: E402

from sarvis import ablage, config, gespraeche, handschrift, werkzeuge   # noqa: E402
from sarvis import anzeige as anzeige_modul               # noqa: E402
from sarvis.netz import geraete, server                   # noqa: E402
from sarvis.netz.traeger import NetzTraeger               # noqa: E402
import handschrift_testseiten as testseiten               # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="handschrift-"))
gespraeche.DATEI = TMP / "gespraeche.db"
handschrift.ORT = TMP / "handschrift"
config.TIMER_DATEI = TMP / "timer.json"
SCHLUESSEL = "probe-handschrift"
geraete.pruefen = lambda s: "Testhandy" if s == SCHLUESSEL else None
SCHNELL = "schnell" in sys.argv[1:]
PRUEF_TITEL = "Prüfung Handschrift (kann weg)"
ZONE = handschrift.ZONE
ergebnisse = []
meldungen = []


def pruef(name, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"{'OK  ' if ok else 'FEHL'} {name}" + (f"  -> {info}" if info else ""), flush=True)


def b64(png: bytes) -> str:
    return base64.b64encode(png).decode()


def tabellen(md: str) -> list[tuple[int, int]]:
    """(Zeilen inkl. Kopf, Spalten) je Markdown-Tabelle."""
    raus, zeilen = [], md.split("\n")
    i = 0
    while i < len(zeilen):
        if "|" in zeilen[i] and i + 1 < len(zeilen) and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$",
                                                                  zeilen[i + 1]):
            spalten = len([z for z in zeilen[i].strip().strip("|").split("|")])
            n = 1
            i += 2
            while i < len(zeilen) and "|" in zeilen[i] and zeilen[i].strip():
                n += 1
                i += 1
            raus.append((n, spalten))
            continue
        i += 1
    return raus


def naechster(wochentag: int, bezug: date) -> date:
    vor = (wochentag - bezug.weekday()) % 7
    return bezug + timedelta(days=vor or 7)


async def main():
    gespraeche.oeffnen()
    traeger = NetzTraeger(asyncio.get_running_loop())
    anzeige_modul.setzen(anzeige_modul.Anzeige(True, traeger=traeger))
    anzeige_modul.Anzeige.handschrift = lambda self, d: meldungen.append(dict(d))
    ts = TestServer(server.Endpunkt().anwendung(traeger))
    await ts.start_server()
    basis = f"http://127.0.0.1:{ts.port}"
    kopf = {"X-Sarvis-Schluessel": SCHLUESSEL}
    s = ClientSession()

    async def post(pfad, k, mit=True):
        async with s.post(basis + pfad, headers=kopf if mit else {}, json=k) as r:
            try:
                return r.status, await r.json()
            except Exception:
                return r.status, {}

    async def get(pfad):
        async with s.get(basis + pfad, headers=kopf) as r:
            if r.content_type == "image/png":
                return r.status, await r.read()
            try:
                return r.status, await r.json()
            except Exception:
                return r.status, {}

    async def warten(kennung, sek=420):
        ende = time.monotonic() + sek
        while time.monotonic() < ende:
            st, d = await get(f"/handschrift/{kennung}")
            if d.get("zustand") != "liest":
                return d
            await asyncio.sleep(1.0)
        return d

    try:
        # ------------------------------------------------------------ Teil 1
        print("--- Teil 1: Schnittstelle (ohne Modell)")
        png_a, _ = testseiten.seite("a")
        st, d = await post("/handschrift", {"kennung": "k" * 20, "bild": b64(png_a)}, mit=False)
        pruef("ohne Schlüssel -> 401", st == 401)
        st, d = await post("/handschrift", {"kennung": "k" * 20})
        pruef("Bild fehlt -> 400", st == 400 and d.get("fehler"), str(d))
        st, d = await post("/handschrift", {"kennung": "k" * 20, "bild": "das-ist-kein-bild"})
        pruef("Bild kaputt -> 400", st == 400, str(d))
        st, d = await post("/handschrift", {"kennung": "x", "bild": b64(png_a)})
        pruef("kennung ungültig -> 400", st == 400, str(d))
        gross = {"kennung": "g" * 20, "bild": "A" * (15 * 1024 * 1024)}
        async with s.post(basis + "/handschrift", headers=kopf, data=json.dumps(gross)) as r:
            pruef("zu groß -> 413", r.status == 413, str(r.status))
        async with s.post(basis + "/handschrift", headers=kopf, data="kein json") as r:
            pruef("kein JSON -> 400", r.status == 400)

        # Fehlerfall: das Modell liefert zweimal Unlesbares
        aufrufe = []

        async def kaputt(system, teile, text):
            aufrufe.append(len(teile))
            return "Ich sehe eine Einkaufsliste."
        handschrift.modell_fragen = kaputt
        meldungen.clear()
        kennung = "fehler-0001-abcd"
        st, d = await post("/handschrift", {"kennung": kennung, "bild": b64(png_a),
                                            "erstellt": time.time(), "hintergrund": "liniert"})
        pruef("202 und zustand liest", st == 202 and d["zustand"] == "liest", str(d)[:200])
        schl = d["notiz"]["schluessel"]
        n = ablage.eintrag(schl)
        pruef("Notiz entsteht SOFORT (mit Platzhalter)", n and n["sorte"] == "notiz"
              and handschrift.PLATZHALTER in n["inhalt"], str(n and n["inhalt"])[:80])
        st2, d2 = await post("/handschrift", {"kennung": kennung, "bild": b64(png_a)})
        pruef("gleiche kennung -> 200, nichts doppelt", st2 == 200
              and d2["notiz"]["schluessel"] == schl
              and len(ablage.liste(sorte="notiz")) == 1, str(st2))
        st, roh = await get(f"/ablage/handschrift/{schl}?seite=1")
        pruef("Original als PNG abrufbar", st == 200 and roh[:8] == b"\x89PNG\r\n\x1a\n"
              and roh == png_a, f"{st}, {len(roh)} Bytes")
        st, _ = await get(f"/ablage/handschrift/{schl}?seite=2")
        pruef("Seite 2 gibt es nicht -> 404", st == 404)
        st, d = await post(f"/handschrift/{kennung}/ausfuehren", {"ja": []})
        pruef("ausführen während des Lesens -> 409 oder fertig", st in (409, 200), str(st))
        d = await warten(kennung, 60)
        pruef("unlesbar -> zustand fehler mit Klartext-Hinweis", d["zustand"] == "fehler"
              and "nicht lesen" in d["hinweis"], str(d)[:200])
        pruef("… zwei Versuche", len(aufrufe) == 2, str(aufrufe))
        n = ablage.eintrag(schl)
        pruef("… Notiz bleibt mit Hinweis aufs Original", handschrift.NICHT_LESBAR in n["inhalt"])
        pruef("… Draht: liest, dann fehler",
              [m["zustand"] for m in meldungen if m["kennung"] == kennung][:1] == ["liest"]
              and meldungen[-1]["zustand"] == "fehler", str([m["zustand"] for m in meldungen]))
        st, d = await get("/ablage?sorte=notiz")
        e = [x for x in d["eintraege"] if x["schluessel"] == schl]
        pruef("GET /ablage: handschrift = 1", e and e[0].get("handschrift") == 1, str(e)[:200])
        st, d = await post("/ablage/oeffnen", {"schluessel": schl})
        pruef("/ablage/oeffnen: handschrift = 1", d.get("handschrift") == 1)
        ablage.notiz_anlegen("Normale Notiz", "ohne Stift", "Privat/Test", von="sascha")
        st, d = await get("/ablage?sorte=notiz")
        normal = [x for x in d["eintraege"] if x["titel"] == "Normale Notiz"]
        pruef("normale Notiz ohne Feld handschrift", normal and "handschrift" not in normal[0])
        st, d = await post(f"/handschrift/{kennung}/ausfuehren", {"ja": "v1"})
        pruef("ja keine Liste -> 400", st == 400)
        st, d = await post(f"/handschrift/{kennung}/ausfuehren", {"ja": []})
        pruef("„Nichts davon“ -> 200, leere Ergebnisse", st == 200 and d["ergebnisse"] == [])
        st, d = await post(f"/handschrift/{kennung}/ausfuehren", {"ja": []})
        pruef("zweimal ausführen -> 409 mit alten Ergebnissen", st == 409
              and d.get("ergebnisse") == [], str(d))
        pruef("… Draht: ausgefuehrt", meldungen[-1]["zustand"] == "ausgefuehrt")
        st, d = await get("/handschrift/gibts-nicht-1234")
        pruef("unbekannte kennung -> 404", st == 404)
        st, d = await get("/handschrift?offen=1")
        pruef("GET /handschrift (offene) ohne erledigte", st == 200
              and all(x["kennung"] != kennung for x in d["eintraege"]))
        st, d = await get("/ablage/bild/..%2F..%2Fgespraeche")
        pruef("Bildname mit Pfad -> 404", st == 404, str(st))
        st, d = await get("/ablage/bild/gibts-nicht-1234-s1")
        pruef("unbekanntes Bild -> 404", st == 404, str(st))
        handschrift.modell_fragen = handschrift._claude_mit_bildern

        if SCHNELL:
            return

        # ------------------------------------------------------------ Teil 2
        print("--- Teil 2: echtes Lesen der Testseiten (KEINE echte Handschrift)")
        jetzt = time.time()
        frueher = datetime(2026, 12, 1, 10, 0, tzinfo=ZONE).timestamp()   # Dienstag
        faelle = [("a", jetzt, "liniert", ""), ("c", frueher, "blanko", ""),
                  ("d", jetzt, "kariert", "Privat/Handschrift-Test"), ("lang", jetzt, "liniert", "")]
        gelesen = {}

        async def eine(name, erstellt, hg, ordner, notiz=""):
            png, erwartet = testseiten.seite(name)
            k = f"echt-{name}-{int(time.time() * 1000)}"
            body = {"kennung": k, "bild": b64(png), "erstellt": erstellt, "hintergrund": hg}
            if ordner:
                body["ordner"] = ordner
            if notiz:
                body["notiz"] = notiz
            t0 = time.monotonic()
            st, d = await post("/handschrift", body)
            d = await warten(k)
            return k, d, erwartet, time.monotonic() - t0

        laeufe = await asyncio.gather(*(eine(*f) for f in faelle))
        for (name, erstellt, hg, ordner), (k, d, erwartet, sek) in zip(faelle, laeufe):
            gelesen[name] = (k, d)
            n = ablage.eintrag(d["notiz"]["schluessel"])
            md = n["inhalt"]
            bezug = datetime.fromtimestamp(erstellt, ZONE).date()
            print(f"\n=== Seite {name} ({hg}, erstellt {bezug:%a %d.%m.}) – {sek:.0f} s, "
                  f"Titel „{n['titel']}“, Ordner „{n['ordner']}“")
            print(md)
            print("Vorschläge:", json.dumps(d["vorschlaege"], ensure_ascii=False))
            print("Unsicher:", d["unsicher"], "|", d["hinweis"])
            pruef(f"[{name}] gelesen", d["zustand"] == "fertig", d["zustand"])
            t = tabellen(md)
            pruef(f"[{name}] Tabelle als Tabelle, 3 Zeilen × 3 Spalten", (3, 3) in t, str(t))
            zellen = all(w in md for w in ("Hotel", "Tom", "Bahn", "320", "89"))
            pruef(f"[{name}] Tabelleninhalt vollständig", zellen)
            kasten = re.findall(r"^\s*[-*]\s+\[([ xX])\]", md, re.M)
            pruef(f"[{name}] 4 Kästchen, eines angekreuzt (Brot)", len(kasten) == 4
                  and sum(1 for x in kasten if x.strip()) == 1
                  and re.search(r"\[[xX]\]\s+Brot", md), str(kasten))
            do = naechster(3, bezug).strftime("%d.%m.%Y")
            mo = (bezug + timedelta(days=1)).strftime("%d.%m.%Y")
            intern = json.loads(handschrift._zeile(k)["ergebnis"])["vorschlaege"]
            termin = [v for v in intern if v["art"] == "termin" and "zahnarzt" in v["titel"].lower()]
            pruef(f"[{name}] Termin Zahnarzt am {do} um 14:00", termin and termin[0]["datum"] == do
                  and termin[0]["uhr"] == "14:00", str(termin))
            erin = [v for v in intern if v["art"] == "erinnerung" and "milch" in v["was"].lower()]
            pruef(f"[{name}] Erinnerung Milch am {mo}", erin and erin[0]["datum"] == mo, str(erin))
            einkauf = [v for v in intern if v["art"] == "aufgabe"
                       and v["titel"].lower() in ("milch", "brot", "eier", "kaffee")]
            pruef(f"[{name}] Einkaufsliste nicht als Einzelaufgaben", not einkauf, str(einkauf))
            if ordner:
                pruef(f"[{name}] Ordner aus der Anfrage", n["ordner"] == ordner, n["ordner"])
            else:
                pruef(f"[{name}] eingeordnet (nicht Unsortiert)", bool(n["ordner"]), n["ordner"])
            pruef(f"[{name}] Draht fertig mit Kartentexten",
                  any(m["kennung"] == k and m["zustand"] == "fertig" and m["vorschlaege"]
                      and all(v["text"] for v in m["vorschlaege"]) for m in meldungen))
            st, dd = await get(f"/ablage?suche=Ostsee")
            pruef(f"[{name}] Suche findet den gelesenen Text",
                  any(x["schluessel"] == n["schluessel"] for x in dd["eintraege"]))
        lang_teile = handschrift.vorbereiten(testseiten.seite("lang")[0])[0]
        pruef("[lang] in Teile geschnitten", len(lang_teile) >= 2, str(len(lang_teile)))
        md_lang = ablage.eintrag(gelesen["lang"][1]["notiz"]["schluessel"])["inhalt"]
        pruef("[lang] auch das Ende gelesen", "Lärche" in md_lang and "Belege" in md_lang)

        # Seite b: Stufe 2 (Ordner vom Blatt, Frage, Nachricht, Skizze, Termin Fr)
        ablage.ordner_anlegen("Privat/Auto")
        k_b, d_b, erw_b, sek = await eine("b", jetzt, "kariert", "")
        n_b = ablage.eintrag(d_b["notiz"]["schluessel"])
        print(f"\n=== Seite b – {sek:.0f} s, Titel „{n_b['titel']}“, Ordner „{n_b['ordner']}“")
        print(n_b["inhalt"])
        print("Vorschläge:", json.dumps(d_b["vorschlaege"], ensure_ascii=False))
        pruef("[b] Ordner vom Blatt -> Privat/Auto", n_b["ordner"] == "Privat/Auto", n_b["ordner"])
        arten = [v["art"] for v in d_b["vorschlaege"]]
        pruef("[b] Frage erkannt", "frage" in arten, str(arten))
        pruef("[b] Nachricht an Mama als Entwurf, Haken aus",
              any(v["art"] == "nachricht" and "Mama" in v["text"] and not v["haken"]
                  for v in d_b["vorschlaege"]))
        fr = naechster(4, datetime.fromtimestamp(jetzt, ZONE).date()).strftime("%d.%m.%Y")
        intern_b = json.loads(handschrift._zeile(k_b)["ergebnis"])["vorschlaege"]
        pruef(f"[b] Termin TÜV am {fr} 9:30", any(v["art"] == "termin" and v["datum"] == fr
                                                 and v["uhr"] == "09:30" for v in intern_b),
              str([v for v in intern_b if v["art"] == "termin"]))
        bilder = re.findall(r"sarvis-bild:([A-Za-z0-9_-]+)", n_b["inhalt"])
        pruef("[b] Skizze als Bild im Markdown", bool(bilder), str(bilder))
        if bilder:
            st, roh = await get(f"/ablage/bild/{bilder[0]}")
            pruef("[b] Skizze abrufbar (PNG)", st == 200 and roh[:4] == b"\x89PNG", str(st))
            from PIL import Image
            import io
            b = Image.open(io.BytesIO(roh))
            print(f"     Skizze {b.size[0]}×{b.size[1]} px", flush=True)
            b.save(TMP / "skizze.png")

        # Weiterschreiben: Seite b als zweite Seite an die Notiz von Seite a
        schl_a = gelesen["a"][1]["notiz"]["schluessel"]
        vorher = ablage.eintrag(schl_a)["inhalt"]
        k_w, d_w, _, sek = await eine("b", jetzt, "kariert", "", notiz=schl_a)
        nach = ablage.eintrag(schl_a)
        print(f"\n=== Weiterschreiben – {sek:.0f} s")
        pruef("[weiter] gleiche Notiz, Seite 2", d_w["notiz"]["schluessel"] == schl_a
              and d_w["seite"] == 2)
        pruef("[weiter] alter Text bleibt vorn, neuer unten",
              nach["inhalt"].startswith(vorher.rstrip()[:200]) and "Bauschaum" in nach["inhalt"]
              and nach["inhalt"].index("Bauschaum") > len(vorher) - 5)
        pruef("[weiter] Vorschläge nur vom neuen Teil",
              not any("zahnarzt" in v["text"].lower() for v in d_w["vorschlaege"]),
              str([v["text"] for v in d_w["vorschlaege"]]))
        st, roh = await get(f"/ablage/handschrift/{schl_a}?seite=2")
        pruef("[weiter] Originalseite 2 abrufbar", st == 200 and roh[:4] == b"\x89PNG")
        st, dd = await post("/ablage/oeffnen", {"schluessel": schl_a})
        pruef("[weiter] handschrift = 2", dd.get("handschrift") == 2, str(dd.get("handschrift")))

        # ------------------------------------------------------------ Teil 3
        print("\n--- Teil 3: echt ausführen (Testeinträge, danach gelöscht)")
        from sarvis.werkzeuge import google, zeit
        wecker = zeit.Wecker(sagen=lambda t: None)
        werkzeuge.GEBAUT.clear()
        for w in zeit.werkzeuge(wecker) + (google.werkzeuge() if google.bereit() else []):
            werkzeuge.GEBAUT[w.name] = w
        k_a = gelesen["a"][0]
        z = handschrift._zeile(k_a)
        e = json.loads(z["ergebnis"])
        # Alles eindeutig als Prüfung markieren, bevor es in echte Dienste geht.
        for v in e["vorschlaege"]:
            if v["art"] == "termin":
                v["titel"] = PRUEF_TITEL
            if v["art"] == "erinnerung":
                v["was"] = PRUEF_TITEL
        e["vorschlaege"].append({"id": "v90", "art": "aufgabe", "text": PRUEF_TITEL,
                                 "haken": True, "titel": PRUEF_TITEL, "faellig": None})
        handschrift._setzen(k_a, ergebnis=json.dumps(e, ensure_ascii=False))
        ja = [v["id"] for v in e["vorschlaege"] if v["art"] in ("termin", "erinnerung", "aufgabe")]
        st, d = await post(f"/handschrift/{k_a}/ausfuehren", {"ja": ja})
        print("Ergebnisse:", json.dumps(d, ensure_ascii=False))
        gut = {r["id"]: r for r in d.get("ergebnisse", [])}
        tid = [v["id"] for v in e["vorschlaege"] if v["art"] == "termin"]
        pruef("Termin echt im Google-Kalender eingetragen", tid and gut[tid[0]]["gut"],
              str(gut.get(tid[0] if tid else "")))
        eid = [v["id"] for v in e["vorschlaege"] if v["art"] == "erinnerung"]
        pruef("Erinnerung echt gestellt (Wecker)", eid and gut[eid[0]]["gut"]
              and any(t["was"] == PRUEF_TITEL for t in wecker.alle()), str(gut.get(eid[0] if eid else "")))
        pruef("Aufgabe echt in Google Aufgaben", gut.get("v90", {}).get("gut"), str(gut.get("v90")))
        pruef("Ergebnistexte ohne Nummern/Kennungen",
              all(not re.search(r"\b(v\d+|Timer \d+|nz-|mcp__)", r["text"]) for r in gut.values()),
              str([r["text"] for r in gut.values()]))
        st, d = await post(f"/handschrift/{k_a}/ausfuehren", {"ja": ja})
        pruef("zweites OK -> 409, alte Ergebnisse, nichts doppelt", st == 409
              and len(d.get("ergebnisse", [])) == len(ja))

        # Aufräumen in den echten Diensten
        geloescht = 0
        if google.bereit():
            kal = google._dienst("calendar", "v3")
            von = datetime.now().astimezone()
            for ev in kal.events().list(calendarId="primary", q=PRUEF_TITEL, singleEvents=True,
                                        timeMin=von.isoformat(),
                                        timeMax=(von + timedelta(days=30)).isoformat()
                                        ).execute().get("items", []):
                if ev.get("summary") == PRUEF_TITEL:
                    kal.events().delete(calendarId="primary", eventId=ev["id"]).execute()
                    geloescht += 1
            aufg = google._dienst("tasks", "v1")
            for liste in aufg.tasklists().list().execute().get("items", []):
                for t in aufg.tasks().list(tasklist=liste["id"], maxResults=100
                                           ).execute().get("items", []):
                    if t.get("title") == PRUEF_TITEL:
                        aufg.tasks().delete(tasklist=liste["id"], task=t["id"]).execute()
                        geloescht += 1
        for t in wecker.alle():
            wecker.abbrechen(t["nummer"])
        pruef("Testeinträge in Kalender und Aufgaben wieder gelöscht", geloescht >= 2, str(geloescht))

        # Frage + Nachricht (Seite b)
        e_b = json.loads(handschrift._zeile(k_b)["ergebnis"])
        ja_b = [v["id"] for v in e_b["vorschlaege"] if v["art"] in ("frage", "nachricht")]
        st, d = await post(f"/handschrift/{k_b}/ausfuehren", {"ja": ja_b})
        print("Ergebnisse b:", json.dumps(d, ensure_ascii=False))
        inhalt_b = ablage.eintrag(d_b["notiz"]["schluessel"])["inhalt"]
        print(inhalt_b)
        zeilen = inhalt_b.split("\n")
        fz = next((i for i, x in enumerate(zeilen) if "Bauschaum" in x and "?" in x), -1)
        pruef("Antwort steht direkt unter der Frage", fz >= 0 and fz + 1 < len(zeilen)
              and zeilen[fz + 1].startswith("> **Sarvis:**"), zeilen[fz + 1][:120] if fz >= 0 else "")
        pruef("Nachricht nur als Entwurf in der Notiz", "Entwurf an Mama" in inhalt_b
              and "nicht verschickt" in inhalt_b)
    finally:
        await s.close()
        await ts.close()
        print(f"\n{sum(ergebnisse)}/{len(ergebnisse)} Prüfungen gut  (Daten: {TMP})")


asyncio.run(main())
sys.exit(0 if all(ergebnisse) else 1)

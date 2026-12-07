"""Notizen und die Ablage mit Ordnern -- die Werkzeuge (seit 07.12.2026).

    notiz_anlegen      still   "notier dir …" -> lesbare Notiz in der Ablage
    notiz_ergaenzen    still   an eine Notiz anhängen oder sie ersetzen
    ablage_suchen      still   quer über Titel, Ordner, Notiz-/Blatttext
    ablage_zeigen      still   öffnet die Ablage in der App an der Stelle
    ablage_verschieben still   Saschas Wunsch -> von='sascha', nie mehr umsortiert
    ordner_anlegen     still
    ordner_umbenennen  still
    ordner_loeschen    fragen  Inhalt wandert eine Ebene höher
    ablage_loeschen    fragen  in den Papierkorb (30 Tage)

Die Logik steht in sarvis/ablage.py. Vertrag mit der App:
einsatz/AENDERUNG-APP-ABLAGE-ORDNER-2026-12-07.md.
"""
import asyncio
import logging
import time

from claude_agent_sdk import tool

from .. import ablage as kern
from .. import anzeige as anzeige_modul

log = logging.getLogger("sarvis.notizen")

FAEHIGKEIT = "kann_ablage_zeigen"

SORTE_WORT = {"notiz": "Notiz", "markdown": "Blatt", "html": "Bericht",
              "datei": "Datei", "formular": "Formular"}


def _antwort(text: str, fehler: bool = False) -> dict:
    a = {"content": [{"type": "text", "text": text}]}
    if fehler:
        a["is_error"] = True
    return a


def ort(ordner: str) -> str:
    """'Privat/Auto' -> '„Privat › Auto“', '' -> 'Unsortiert'."""
    return f"„{ordner.replace('/', ' › ')}“" if ordner else "„Unsortiert“"


def _datum(sek) -> str:
    return time.strftime("%d.%m.%Y", time.localtime(float(sek or 0)))


def _zeile(d: dict) -> str:
    z = (f"„{d.get('titel') or d.get('datei') or 'Ohne Titel'}“ "
         f"({SORTE_WORT.get(d['sorte'], d['sorte'])}) in {ort(d.get('ordner') or '')}, "
         f"{_datum(d.get('seit'))}")
    if d.get("auszug") and d["auszug"] != d.get("titel"):
        z += f" — {d['auszug']}"
    return z


def ordner_fuer(roh) -> str | None:
    """Was Sarvis als Ordner nennt -> vorhandener Pfad, oder der geprüfte neue.

    None, wenn es nichts taugt. "Auto" findet "Privat/Auto", wenn es genau
    einen solchen Ordner gibt.
    """
    if not str(roh or "").strip().strip("/"):
        return None
    da = kern.ordner_aufloesen(roh)
    if da:
        return da
    try:
        kern.pfad_teile(roh)
    except kern.AblageFehler:
        return None
    return str(roh).strip().strip("/")


def zeigen_senden(ordner: str, schluessel: str = "") -> bool:
    """Befehl ablage_zeigen -- bevorzugt an das Gerät, mit dem Sascha spricht."""
    a = anzeige_modul.aktuelle()
    felder = {"art": "befehl", "befehl": "ablage_zeigen",
              "ordner": ordner or "", "schluessel": schluessel or ""}
    traeger = a.draht()
    if a.kann_hier(FAEHIGKEIT) and traeger is not None and hasattr(traeger, "senden_gezielt"):
        traeger.senden_gezielt(anzeige_modul.ziel(), felder)
        return True
    if a.kann(FAEHIGKEIT):
        a.befehl("ablage_zeigen", ordner=felder["ordner"], schluessel=felder["schluessel"])
        return True
    return False


def werkzeuge(protokoll=None, leuchten=None) -> list:
    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    def blinken():
        if leuchten:
            leuchten("Dateien")

    @tool(
        "notiz_anlegen",
        "Legt eine NOTIZ in Saschas Ablage an — lesbar und bearbeitbar in der "
        "App, einsortiert in einen Ordner. Für 'notier dir …', 'schreib auf …', "
        "'mach eine Notiz', 'merk dir die Liste …', Einkaufslisten, Ideen, "
        "Maße, Zählerstände. Das ist der Weg für alles, was Sascha "
        "aufgeschrieben haben will (nicht notiz_schreiben, das ist dein "
        "internes Gedächtnis). Gibt es zum Thema schon eine Notiz, nimm "
        "lieber notiz_ergaenzen.\n\n"
        "Ordner: Hauptordner sind Privat, Arbeit, Projekte, Finanzen, "
        "Gesundheit; Unterordner wie 'Privat/Auto' oder 'Projekte/Vaykor'. "
        "Nenne einen, wenn Sascha ihn sagt oder er klar ist; sonst weglassen "
        "— dann sortiert Sarvis selbst ein.\n\n"
        "REGEL ARBEIT: Der Server ist privat. Allgemeine Arbeitsnotizen "
        "(Gedanken, Fachliches, eigene Aufgaben) sind in Ordnung; Kundennamen, "
        "Kundenadressen und Aufträge der Firma legst du NICHT ab — sag "
        "freundlich, dass die nicht auf den privaten Server gehören.\n\n"
        "Nenne Sascha danach den Ordner in Klartext (\"liegt unter Privat, Auto\").",
        {"type": "object", "properties": {
            "titel": {"type": "string", "description": "Kurzer Titel, wenige Wörter."},
            "inhalt": {"type": "string",
                       "description": "Der Text, Markdown erlaubt (Listen, "
                                      "'- [ ]' für Abhak-Punkte)."},
            "ordner": {"type": "string",
                       "description": "Optional, z. B. 'Privat/Auto'. Kein neuer Hauptordner."},
        }, "required": ["titel", "inhalt"]},
    )
    async def notiz_anlegen(args):
        blinken()
        gewuenscht = ordner_fuer(args.get("ordner"))
        try:
            n = await asyncio.to_thread(kern.notiz_anlegen, args.get("titel"),
                                        args.get("inhalt") or "", gewuenscht or "",
                                        "sarvis", kern.TIEFE_AUTO)
        except kern.AblageFehler as f:
            if gewuenscht:
                # Ordner taugt nicht (neuer Hauptordner, zu tief) -> selbst einsortieren.
                try:
                    n = await asyncio.to_thread(kern.notiz_anlegen, args.get("titel"),
                                                args.get("inhalt") or "", "")
                except kern.AblageFehler as f2:
                    return _antwort(f2.text, True)
            else:
                return _antwort(f.text, True)
        ordner = n["ordner"]
        if not ordner:
            ordner = await kern.einsortierer().einen(n["schluessel"]) or ""
        vermerken(f"notiz_anlegen: „{n['titel']}“ in {ordner or 'Unsortiert'}")
        if ordner:
            return _antwort(f"Notiz „{n['titel']}“ liegt in der Ablage unter {ort(ordner)}.")
        return _antwort(f"Notiz „{n['titel']}“ liegt in der Ablage, noch unter "
                        "„Unsortiert“ — Sarvis sortiert sie gleich ein.")

    @tool(
        "notiz_ergaenzen",
        "Ergänzt eine vorhandene Notiz der Ablage: 'schreib noch Milch auf die "
        "Einkaufsliste', 'füg zur Auto-Notiz hinzu …'. Hängt unten an (in "
        "einer Liste als neuer Punkt). Mit ersetzen=true wird der ganze Text "
        "ersetzt — nur, wenn Sascha das ausdrücklich will.",
        {"type": "object", "properties": {
            "was": {"type": "string", "description": "Titel oder Stichwort der Notiz."},
            "text": {"type": "string", "description": "Was dazu soll."},
            "ersetzen": {"type": "boolean", "description": "Ganzen Text ersetzen. Vorgabe: false."},
        }, "required": ["was", "text"]},
    )
    async def notiz_ergaenzen(args):
        blinken()
        treffer = await asyncio.to_thread(kern.finden, args.get("was"), None, "notiz", 5)
        if not treffer:
            return _antwort(f"Eine Notiz zu „{args.get('was')}“ finde ich nicht. "
                            "Soll ich eine neue anlegen (notiz_anlegen)?")
        d = treffer[0]
        try:
            n = await asyncio.to_thread(kern.notiz_ergaenzen, d["schluessel"],
                                        args.get("text"), bool(args.get("ersetzen")))
        except kern.AblageFehler as f:
            return _antwort(f.text, True)
        vermerken(f"notiz_ergaenzen: „{d['titel']}“")
        andere = ""
        if len(treffer) > 1:
            andere = (" (Es gab noch weitere passende Notizen: "
                      + ", ".join(f"„{t['titel']}“" for t in treffer[1:4]) + ".)")
        return _antwort(f"„{d['titel']}“ in {ort(n['ordner'])} ist "
                        + ("ersetzt" if args.get("ersetzen") else "ergänzt")
                        + f". Jetzt steht drin:\n{n['inhalt'][-1500:]}" + andere)

    @tool(
        "ablage_suchen",
        "Sucht in Saschas Ablage — Notizen, Blätter, Berichte, Dateien, "
        "Formulare — über Titel, Ordnername und den Text von Notizen und "
        "Blättern. Für 'wo ist meine Notiz zum Auto?', 'was hatte ich zu den "
        "Reifen aufgeschrieben?', 'hab ich was zu Vaykor abgelegt?'. Mit "
        "ordner nur dort (samt Unterordnern). Ohne was: alles im Ordner.",
        {"type": "object", "properties": {
            "was": {"type": "string", "description": "Stichworte."},
            "ordner": {"type": "string", "description": "Optional, z. B. 'Privat/Auto' oder 'Auto'."},
        }},
    )
    async def ablage_suchen(args):
        blinken()
        was = " ".join(str(args.get("was") or "").split())
        roh = args.get("ordner")
        ordner = kern.ordner_aufloesen(roh) if str(roh or "").strip() else None
        if str(roh or "").strip() and not ordner:
            return _antwort(f"Einen Ordner „{roh}“ gibt es nicht. Vorhanden: "
                            + ", ".join(await asyncio.to_thread(kern.ordner_pfade)))
        try:
            if was:
                treffer = await asyncio.to_thread(kern.finden, was, ordner, "", 10)
            else:
                treffer = await asyncio.to_thread(kern.liste, ordner, True, False,
                                                  "", False, "", 15)
        except kern.AblageFehler as f:
            return _antwort(f.text, True)
        if not treffer:
            return _antwort("In der Ablage finde ich dazu nichts"
                            + (f" (im Ordner {ort(ordner)})" if ordner else "") + ".")
        return _antwort("Gefunden:\n" + "\n".join(f"- {_zeile(d)}" for d in treffer)
                        + "\n(Zum Öffnen in der App: ablage_zeigen mit was oder ordner.)")

    @tool(
        "ablage_zeigen",
        "Öffnet die Ablage in Saschas App genau an einer Stelle: in einem "
        "Ordner oder gleich bei einem Eintrag. Für 'zeig mir meine Notiz zum "
        "Auto', 'öffne den Ordner Vaykor', 'zeig mir die Ablage'. Mit was "
        "wird der beste Treffer geöffnet, mit ordner der Ordner; ohne beides "
        "die Startseite der Ablage.",
        {"type": "object", "properties": {
            "was": {"type": "string", "description": "Titel/Stichwort eines Eintrags."},
            "ordner": {"type": "string", "description": "Ordner, z. B. 'Privat/Auto' oder 'Auto'."},
        }},
    )
    async def ablage_zeigen(args):
        blinken()
        was = " ".join(str(args.get("was") or "").split())
        roh = args.get("ordner")
        ordner = kern.ordner_aufloesen(roh) if str(roh or "").strip() else ""
        if str(roh or "").strip() and not ordner:
            return _antwort(f"Einen Ordner „{roh}“ gibt es nicht. Vorhanden: "
                            + ", ".join(await asyncio.to_thread(kern.ordner_pfade)))
        schluessel, titel = "", ""
        if was:
            treffer = await asyncio.to_thread(kern.finden, was, ordner or None, "", 3)
            if not treffer:
                return _antwort(f"Zu „{was}“ finde ich in der Ablage nichts.")
            d = treffer[0]
            schluessel, titel, ordner = d["schluessel"], d["titel"], d.get("ordner") or ""
        if not zeigen_senden(ordner, schluessel):
            wo = f"„{titel}“ liegt in {ort(ordner)}" if titel else f"Der Ordner ist {ort(ordner)}"
            return _antwort("Gerade ist keine App offen, die die Ablage zeigen kann. "
                            + wo + " — sag Sascha, wo er es findet.")
        if titel:
            return _antwort(f"„{titel}“ ist in der App offen (Ordner {ort(ordner)}).")
        return _antwort(f"Die Ablage ist in der App offen"
                        + (f", Ordner {ort(ordner)}." if ordner else "."))

    @tool(
        "ablage_verschieben",
        "Legt einen Eintrag der Ablage in einen anderen Ordner, weil Sascha es "
        "so will ('leg die Reifen-Notiz nach Auto', 'das gehört zu Vaykor'). "
        "Danach sortiert Sarvis diesen Eintrag nie wieder selbst um. Fehlende "
        "Unterordner entstehen mit; neue Hauptordner nicht. ordner='' heißt "
        "Unsortiert.",
        {"type": "object", "properties": {
            "was": {"type": "string", "description": "Titel/Stichwort des Eintrags."},
            "ordner": {"type": "string", "description": "Ziel, z. B. 'Privat/Auto' oder 'Auto'."},
        }, "required": ["was", "ordner"]},
    )
    async def ablage_verschieben(args):
        blinken()
        treffer = await asyncio.to_thread(kern.finden, args.get("was"), None, "", 3)
        if not treffer:
            return _antwort(f"Zu „{args.get('was')}“ finde ich in der Ablage nichts.")
        d = treffer[0]
        roh = str(args.get("ordner") or "")
        ziel = ordner_fuer(roh) if roh.strip().strip("/") else ""
        if ziel is None:
            return _antwort(f"„{roh}“ taugt nicht als Ordnername.", True)
        try:
            p = await asyncio.to_thread(kern.verschieben, d["schluessel"], ziel, "sascha")
        except kern.AblageFehler as f:
            return _antwort(f.text, True)
        vermerken(f"ablage_verschieben: „{d['titel']}“ nach {p or 'Unsortiert'}")
        return _antwort(f"„{d['titel']}“ liegt jetzt in {ort(p)}.")

    @tool(
        "ordner_anlegen",
        "Legt einen Ordner in der Ablage an, z. B. 'Privat/Garten'. Eltern "
        "entstehen mit. Einen NEUEN HAUPTORDNER (neben Privat, Arbeit, "
        "Projekte, Finanzen, Gesundheit) nur, wenn Sascha das ausdrücklich "
        "sagt — dann haupt=true.",
        {"type": "object", "properties": {
            "ordner": {"type": "string", "description": "Pfad, z. B. 'Privat/Garten'."},
            "haupt": {"type": "boolean",
                      "description": "Nur auf Saschas ausdrücklichen Wunsch: neuer Hauptordner."},
        }, "required": ["ordner"]},
    )
    async def ordner_anlegen(args):
        blinken()
        try:
            p = await asyncio.to_thread(kern.ordner_anlegen, args.get("ordner"),
                                        bool(args.get("haupt")))
        except kern.AblageFehler as f:
            return _antwort(f.text, True)
        vermerken(f"ordner_anlegen: {p}")
        return _antwort(f"Ordner {ort(p)} ist angelegt.")

    @tool(
        "ordner_umbenennen",
        "Benennt einen Ordner der Ablage um oder verschiebt ihn — Inhalt und "
        "Unterordner ziehen mit. neu ohne Schrägstrich = nur neuer Name am "
        "selben Platz; mit Schrägstrich = neuer Pfad ('Projekte/Garten'). "
        "Die Hauptordner bleiben, wie sie sind.",
        {"type": "object", "properties": {
            "ordner": {"type": "string", "description": "Der Ordner, z. B. 'Privat/Auto'."},
            "neu": {"type": "string", "description": "Neuer Name oder neuer Pfad."},
        }, "required": ["ordner", "neu"]},
    )
    async def ordner_umbenennen(args):
        blinken()
        alt = kern.ordner_aufloesen(args.get("ordner")) or args.get("ordner")
        try:
            p = await asyncio.to_thread(kern.ordner_umbenennen, alt, args.get("neu"))
        except kern.AblageFehler as f:
            return _antwort(f.text, True)
        vermerken(f"ordner_umbenennen: {alt} -> {p}")
        return _antwort(f"Der Ordner heißt jetzt {ort(p)}.")

    @tool(
        "ordner_loeschen",
        "Löscht einen Ordner der Ablage. Nichts geht verloren: Inhalt und "
        "Unterordner wandern eine Ebene höher. Hauptordner lassen sich nicht "
        "löschen.",
        {"type": "object", "properties": {
            "ordner": {"type": "string", "description": "Der Ordner, z. B. 'Privat/Auto'."},
        }, "required": ["ordner"]},
    )
    async def ordner_loeschen(args):
        blinken()
        alt = kern.ordner_aufloesen(args.get("ordner")) or args.get("ordner")
        try:
            oben = await asyncio.to_thread(kern.ordner_loeschen, alt)
        except kern.AblageFehler as f:
            return _antwort(f.text, True)
        vermerken(f"ordner_loeschen: {alt}")
        return _antwort(f"Der Ordner {ort(str(alt))} ist weg; sein Inhalt liegt jetzt in {ort(oben)}.")

    @tool(
        "ablage_loeschen",
        "Legt Einträge der Ablage (Notiz, Blatt, Bericht, Datei, Formular) in "
        "den Papierkorb. Dort liegen sie noch 30 Tage und lassen sich in der "
        "App wiederherstellen. Einzeln: nur was. Mehrere auf einmal mit "
        "alle=true: alle Treffer zu was (im ordner, falls angegeben; ohne was "
        "der ganze Ordnerinhalt). behalten=N lässt je gleichem Titel die N "
        "neuesten stehen -- für 'lösch die alten Grundriss-Stände, nur die "
        "neuesten behalten' (alle=true, was='Grundriss', behalten=1).",
        {"type": "object", "properties": {
            "was": {"type": "string", "description": "Titel/Stichwort."},
            "alle": {"type": "boolean", "description": "Alle Treffer statt nur des besten."},
            "ordner": {"type": "string", "description": "Optional: nur in diesem Ordner (samt Unterordnern)."},
            "behalten": {"type": "integer", "description": "Je gleichem Titel so viele neueste stehen lassen."},
        }},
    )
    async def ablage_loeschen(args):
        blinken()
        try:
            weg = await asyncio.to_thread(auswahl_zum_loeschen, args)
        except kern.AblageFehler as f:
            return _antwort(f.text, True)
        if not weg:
            return _antwort(f"Zu „{args.get('was') or args.get('ordner') or ''}“ finde ich in "
                            "der Ablage nichts zum Löschen.")
        kern.stumm(True)
        fehler = 0
        try:
            for d in weg:
                try:
                    if d["schluessel"].startswith("ws-"):
                        from . import werkraum
                        await werkraum.rufen("POST", f"/api/stueck/{d['schluessel'][3:]}/loeschen",
                                             {}, zeit=15)
                    await asyncio.to_thread(kern.loeschen, d["schluessel"])
                except Exception:
                    fehler += 1
        finally:
            kern.stumm(False)
        n = len(weg) - fehler
        vermerken(f"ablage_loeschen: {n} Einträge" if len(weg) > 1 else f"ablage_loeschen: „{weg[0]['titel']}“")
        if len(weg) == 1 and not fehler:
            return _antwort(f"„{weg[0]['titel']}“ liegt im Papierkorb (30 Tage, in der App "
                            "wiederherstellbar).")
        return _antwort(f"{n} Einträge liegen im Papierkorb (30 Tage, in der App "
                        "wiederherstellbar)." + (f" {fehler} gingen nicht." if fehler else ""),
                        bool(fehler and not n))

    return [notiz_anlegen, notiz_ergaenzen, ablage_suchen, ablage_zeigen,
            ablage_verschieben, ordner_anlegen, ordner_umbenennen, ordner_loeschen,
            ablage_loeschen]


def auswahl_zum_loeschen(args: dict) -> list[dict]:
    """Was ablage_loeschen treffen würde -- dieselbe Auswahl für die
    Rückfrage und die Tat. Neueste zuerst."""
    a = args or {}
    was = " ".join(str(a.get("was") or "").split())
    roh = str(a.get("ordner") or "").strip()
    ordner = kern.ordner_aufloesen(roh) if roh else None
    if roh and not ordner:
        raise kern.AblageFehler(f"Einen Ordner „{roh}“ gibt es nicht.")
    if not a.get("alle"):
        return kern.finden(was, ordner, "", 1) if was else []
    if not was and not ordner:
        raise kern.AblageFehler("Für „alles löschen“ brauche ich ein Stichwort oder einen Ordner.")
    treffer = kern.liste(ordner, True, False, was, False, "", 500)
    try:
        behalten = max(0, int(a.get("behalten") or 0))
    except (TypeError, ValueError):
        behalten = 0
    if behalten:
        gezaehlt: dict[str, int] = {}
        rest = []
        for d in sorted(treffer, key=lambda d: d.get("seit") or 0, reverse=True):
            k = (d.get("titel") or d.get("datei") or "").casefold()
            gezaehlt[k] = gezaehlt.get(k, 0) + 1
            if gezaehlt[k] > behalten:
                rest.append(d)
        treffer = rest
    return treffer


def ziel_fuer_rueckfrage(werkzeug: str, eingabe: dict) -> str:
    """Klartext-Rückfrage für die zwei fragenden Werkzeuge (rueckfrage.py).

    Liest die Datenbank nur, wenn sie in diesem Prozess schon offen ist --
    das Prüfskript (einsatz/rueckfragen_pruefen.py) soll keine echte
    Ablage öffnen.
    """
    from .. import gespraeche
    e = eingabe or {}
    offen = gespraeche._bereit
    if werkzeug == "ordner_loeschen":
        roh = str(e.get("ordner") or "").strip().strip("/")
        pfad = (kern.ordner_aufloesen(roh) if offen and roh else None) or roh
        if not pfad:
            return "Soll ich diesen Ordner der Ablage löschen? Der Inhalt wandert eine Ebene höher."
        oben = pfad.rsplit("/", 1)[0] if "/" in pfad else ""
        return (f"Soll ich den Ordner {ort(pfad)} löschen? Der Inhalt wandert nach "
                + (f"{ort(oben)}." if oben else "„Unsortiert“."))
    if werkzeug == "ablage_loeschen":
        was = " ".join(str(e.get("was") or "").split())
        weg = []
        if offen:
            try:
                weg = auswahl_zum_loeschen(e)
            except Exception:
                weg = []
        if e.get("alle"):
            if not offen:
                return ("Soll ich alle passenden Einträge der Ablage in den Papierkorb "
                        "legen? Dort liegen sie noch 30 Tage.")
            if not weg:
                return "Dazu finde ich nichts zum Löschen. Soll ich es trotzdem versuchen?"
            titel = list(dict.fromkeys(d["titel"] or d.get("datei") or "" for d in weg))
            beispiele = ", ".join(f"„{t}“" for t in titel[:3]) + (" …" if len(titel) > 3 else "")
            bleibt = (f" Je Titel {'bleibt der neueste' if int(e.get('behalten') or 0) == 1 else 'bleiben die neuesten'} stehen."
                      if e.get("behalten") else "")
            return (f"Soll ich {len(weg)} Einträge in den Papierkorb legen, darunter "
                    f"{beispiele}?{bleibt} Dort liegen sie noch 30 Tage.")
        titel, wo = was, ""
        if weg:
            titel = weg[0]["titel"] or weg[0].get("datei") or was
            wo = f" aus {ort(weg[0].get('ordner') or '')}"
        if not titel:
            return ("Soll ich diesen Eintrag der Ablage in den Papierkorb legen? "
                    "Dort liegt er noch 30 Tage.")
        return (f"Soll ich „{titel}“{wo} in den Papierkorb legen? Dort liegt es "
                "noch 30 Tage.")
    return ""

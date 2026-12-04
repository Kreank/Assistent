"""Das Archiv: Briefe, Rechnungen, Policen, Vertraege -- ablegen und wiederfinden.

Sascha am 03.12.2026: "Momentan wuerde ich Sarvis einfach alles in den
Rachen werfen (friss oder stirb). Er wuerde es irgendwo ablegen und
vermutlich nach 3 Jahren den Ueberblick verloren haben."

Deshalb liegt die Ordnung NICHT hier, sondern in Paperless-ngx
(/srv/storage/projects/archiv): Texterkennung, Volltextsuche, Absender,
Dokumentart, Schlagworte, Fristfelder. Sarvis ist nur die Tuer davor --
er nimmt an, was Sascha schickt, gibt ihm beim Ablegen Titel, Absender,
Art und Fristen mit und findet es spaeter wieder.

DIE RECHTE

Sarvis' Nutzer im Archiv darf ansehen und hinzufuegen. Aendern und
Loeschen verweigert der Dienst selbst (getestet: 403). Wer Sarvis
kapert, kann das Archiv lesen, aber nichts vernichten. Daher gibt es
hier bewusst kein "archiv_aendern": Fehlerhafte Angaben korrigiert
Sascha in der Paperless-Oberflaeche.

Der Eingang (werkzeuge/eingang.py) ist dagegen ein Durchlauferhitzer:
Er haelt nur die letzten 60 Dateien. Was bleiben soll, gehoert hierher.
"""
import asyncio
import hashlib
import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

import httpx
from claude_agent_sdk import tool

from .. import anzeige as anzeige_modul
from .. import config
from . import eingang

# Wie viele Treffer hoechstens zurueckkommen. Vorgelesen wird ohnehin
# nur der Anfang; wer mehr will, fragt genauer.
TREFFER_MAX = 8

# Die drei Zusatzfelder, die im Archiv angelegt sind (03.12.2026).
FELD_LAEUFT_BIS = "Läuft bis"
FELD_KUENDIGEN_BIS = "Kündigen bis"
FELD_BETRAG = "Betrag"


def _antwort(text: str, fehler: bool = False) -> dict:
    a = {"content": [{"type": "text", "text": text}]}
    if fehler:
        a["is_error"] = True
    return a


def _datum_de(iso) -> str:
    try:
        return date.fromisoformat(str(iso)[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return str(iso or "")


def _datum_iso(wert) -> str | None:
    """'31.12.2027', '2027-12-31' -> '2027-12-31'. Sonst None."""
    text = str(wert or "").strip()
    if not text:
        return None
    for teile in (text.split("."), text.split("-")):
        if len(teile) == 3:
            try:
                if len(teile[0]) == 4:
                    j, m, t = (int(x) for x in teile)
                else:
                    t, m, j = (int(x) for x in teile)
                    if j < 100:
                        j += 2000
                return date(j, m, t).isoformat()
            except ValueError:
                continue
    return None


def _betrag_feld(wert) -> str | None:
    """'412,80' / '1.234,50 €' -> 'EUR412.80' (Paperless-Geldformat)."""
    text = str(wert or "").replace("€", "").replace("EUR", "").strip()
    if not text:
        return None
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return f"EUR{Decimal(text):.2f}"
    except InvalidOperation:
        return None


class _Archiv:
    """Duenner Zugang zur Paperless-Schnittstelle. Liefert (Daten, Fehler)."""

    def __init__(self):
        self.schluessel = config.archiv_schluessel()

    def _klient(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=config.ARCHIV_BASIS + "/api",
            timeout=config.ARCHIV_ZEITGRENZE,
            headers={"Authorization": f"Token {self.schluessel}",
                     "Accept": "application/json; version=9"})

    async def anfrage(self, methode: str, weg: str, **kw):
        if not self.schluessel:
            return None, "Für das Archiv ist kein Zugang hinterlegt."
        try:
            async with self._klient() as k:
                r = await k.request(methode, weg, **kw)
        except httpx.HTTPError as e:
            return None, f"Ich erreiche das Archiv nicht ({type(e).__name__})."
        if r.status_code == 403:
            return None, "Das darf ich im Archiv nicht."
        if r.status_code >= 400:
            return None, f"Das Archiv antwortet mit Fehler {r.status_code}: {r.text[:200]}"
        if r.headers.get("content-type", "").startswith("application/json"):
            return r.json(), ""
        return r.content, ""

    async def alle(self, art: str) -> dict:
        """Name -> Kennung fuer correspondents/document_types/tags/custom_fields."""
        daten, _ = await self.anfrage("GET", f"/{art}/", params={"page_size": 1000})
        return {e["name"]: e["id"] for e in (daten or {}).get("results", [])}

    async def kennung(self, art: str, name: str) -> tuple:
        """Vorhandenen Eintrag treffen oder anlegen. (Kennung, Name)."""
        name = " ".join(str(name or "").split())
        if not name:
            return None, None
        vorhanden = await self.alle(art)
        klein = name.casefold()
        for n, i in vorhanden.items():
            if n.casefold() == klein:
                return i, n
        # "Allianz" soll "Allianz Versicherungs-AG" treffen und umgekehrt --
        # sonst gibt es nach drei Jahren denselben Absender viermal.
        for n, i in vorhanden.items():
            if len(klein) >= 4 and (klein in n.casefold() or n.casefold() in klein):
                return i, n
        daten, fehler = await self.anfrage("POST", f"/{art}/", json={"name": name})
        if fehler:
            return None, None
        return daten.get("id"), name

    async def namen(self) -> dict:
        """Kennung -> Name fuer Absender, Arten, Schlagworte, Felder."""
        erg = {}
        for art in ("correspondents", "document_types", "tags", "custom_fields"):
            erg[art] = {i: n for n, i in (await self.alle(art)).items()}
        return erg


def _beschreiben(d: dict, namen: dict, mit_text: bool = False) -> str:
    teile = [f"Nr. {d['id']}: {d.get('title') or 'ohne Titel'}"]
    absender = namen["correspondents"].get(d.get("correspondent"))
    art = namen["document_types"].get(d.get("document_type"))
    if absender:
        teile.append(f"von {absender}")
    if art:
        teile.append(f"({art})")
    teile.append(f"vom {_datum_de(d.get('created'))}")
    zeile = " ".join(teile)
    felder = []
    for f in d.get("custom_fields") or []:
        name = namen["custom_fields"].get(f.get("field"))
        wert = f.get("value")
        if not name or wert in (None, ""):
            continue
        if name == FELD_BETRAG:
            wert = str(wert).replace("EUR", "").replace(".", ",") + " €"
        elif "bis" in name:
            wert = _datum_de(wert)
        felder.append(f"{name} {wert}")
    schlagworte = [namen["tags"].get(t) for t in d.get("tags") or []]
    if felder:
        zeile += " — " + ", ".join(felder)
    if any(schlagworte):
        zeile += " — Schlagworte: " + ", ".join(s for s in schlagworte if s)
    if mit_text:
        auszug = (d.get("__search_hit__") or {}).get("highlights") or ""
        if not auszug:
            auszug = " ".join((d.get("content") or "").split())[:300]
        else:
            auszug = " ".join(re.sub(r"<[^>]+>", "", str(auszug)).split())[:300]
        auszug = re.sub(r"<[^>]+>", "", auszug)
        if auszug:
            zeile += f"\n   Auszug: {auszug}"
    return zeile


def werkzeuge(protokoll=None, leuchten=None) -> list:
    def blinken():
        if leuchten:
            leuchten("Dateien")

    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    @tool(
        "archiv_ablegen",
        "Legt ein Schriftstück dauerhaft ins Archiv: Brief, Rechnung, "
        "Versicherungspolice, Vertrag, Bescheid, Lohnzettel, Garantie. "
        "Nimm es, wenn Sascha etwas zum Aufheben schickt ('leg das ab', "
        "'heb das auf', 'ins Archiv') oder einfach einen Brief/eine "
        "Rechnung schickt. VORHER mit datei_lesen ansehen und dann die "
        "Angaben mitgeben: kurzer Titel, Absender, Art, Datum des "
        "Schreibens, Vertragsende/Kündigungsfrist und Betrag, wenn "
        "drinstehen. Mehrere Fotos eines Briefs einzeln ablegen ist ok. "
        "Ändern oder löschen kannst du im Archiv nichts — prüfe die "
        "Angaben also vorher. MAILS gehören NICHT hierher: Eine Gmail-Mail "
        "mit dem Label 'Archiv' (mail_einsortieren) holt das Archiv binnen "
        "10 Minuten von selbst — Anhänge einzeln, Mails ohne Anhang als PDF. "
        "Bau dafür also kein PDF nach, das wäre doppelt.",
        {
            "type": "object",
            "properties": {
                "datei": {"type": "string", "description":
                          "Name (oder Teil) der Datei im Eingang."},
                "titel": {"type": "string", "description":
                          "Kurz und wiederfindbar, z. B. 'Kfz-Haftpflicht "
                          "Police 2027' oder 'Rechnung Fernseher'."},
                "absender": {"type": "string", "description":
                             "Firma/Behörde/Person, kurz: 'HUK-Coburg', "
                             "'Finanzamt', 'Vattenfall'."},
                "art": {"type": "string", "description":
                        "Eine von: Rechnung, Vertrag, Versicherung, "
                        "Bescheid, Gerichtsbeschluss, Lohnabrechnung, "
                        "Kontoauszug, Beleg, Kündigung, Bescheinigung, "
                        "Vollmacht, Antrag, Garantie, Brief."},
                "schlagworte": {"type": "array", "items": {"type": "string"},
                                "description": "Wenige Stichworte, z. B. "
                                "['Auto'], ['Wohnung'], ['Steuer 2026']. Vorhandene "
                                "Themen-Schlagworte zuerst nutzen: "
                                "'Privatinsolvenz', 'Arbeit', 'Behörde'."},
                "datum": {"type": "string", "description":
                          "Datum des Schreibens (TT.MM.JJJJ)."},
                "laeuft_bis": {"type": "string", "description":
                               "Vertrags-/Versicherungsende, Garantieende."},
                "kuendigen_bis": {"type": "string", "description":
                                  "Letzter Tag für eine Kündigung."},
                "betrag": {"type": "string", "description":
                           "Rechnungs- oder Jahresbetrag, z. B. '412,80'."},
            },
            "required": ["datei", "titel"],
        },
    )
    async def archiv_ablegen(args):
        pfad, fehler = eingang.datei_finden(str(args.get("datei") or ""))
        if pfad is None:
            return _antwort(fehler, True)
        archiv = _Archiv()
        blinken()

        # Dieselbe Datei zweimal? Paperless 3 nimmt Doppelte an und markiert
        # sie nur -- nach drei Jahren "friss oder stirb" laege jeder Brief
        # dreimal da. Also vorher ueber die Pruefsumme fragen.
        inhalt = await asyncio.to_thread(pfad.read_bytes)
        summe = hashlib.sha256(inhalt).hexdigest()  # Paperless 3: SHA-256
        schon, _f = await archiv.anfrage("GET", "/documents/",
                                         params={"checksum__iexact": summe, "page_size": 1})
        if schon and schon.get("results"):
            d = schon["results"][0]
            return _antwort(f"{pfad.name} liegt schon im Archiv als Nr. {d['id']} "
                            f"»{d.get('title')}« — nicht doppelt abgelegt.")

        formular = {"title": str(args.get("titel") or "").strip()[:120]}
        angaben = []
        iso = _datum_iso(args.get("datum"))
        if iso:
            formular["created"] = iso
        for feld, art in (("absender", "correspondents"), ("art", "document_types")):
            kennung, name = await archiv.kennung(art, args.get(feld))
            if kennung:
                formular["correspondent" if feld == "absender" else "document_type"] = str(kennung)
                angaben.append(name)
        tags = []
        for wort in args.get("schlagworte") or []:
            kennung, _ = await archiv.kennung("tags", wort)
            if kennung:
                tags.append(str(kennung))

        felder = await archiv.alle("custom_fields")
        werte = {}
        for name, wert in ((FELD_LAEUFT_BIS, _datum_iso(args.get("laeuft_bis"))),
                           (FELD_KUENDIGEN_BIS, _datum_iso(args.get("kuendigen_bis"))),
                           (FELD_BETRAG, _betrag_feld(args.get("betrag")))):
            if wert and name in felder:
                werte[str(felder[name])] = wert
                angaben.append(f"{name} {wert.replace('EUR', '').replace('.', ',') + ' €' if name == FELD_BETRAG else _datum_de(wert)}")
        if werte:
            formular["custom_fields"] = json.dumps(werte)

        daten_teile = [(k, (None, v)) for k, v in formular.items()]
        daten_teile += [("tags", (None, t)) for t in tags]
        daten_teile.append(("document", (pfad.name, inhalt)))
        auftrag, fehler = await archiv.anfrage("POST", "/documents/post_document/",
                                               files=daten_teile)
        if fehler:
            return _antwort(f"Ablegen ging nicht: {fehler}", True)
        auftrag = auftrag.decode() if isinstance(auftrag, bytes) else str(auftrag)
        auftrag = auftrag.strip().strip('"')

        # Texterkennung dauert je nach Seitenzahl ein paar Sekunden. Kurz
        # warten, damit Sarvis sagen kann, ob es geklappt hat -- aber nicht
        # das Gespraech aufhalten.
        ergebnis = None
        for _ in range(20):
            await asyncio.sleep(2)
            daten, _f = await archiv.anfrage("GET", "/tasks/", params={"task_id": auftrag})
            liste = daten.get("results", daten) if isinstance(daten, dict) else daten
            if liste and liste[0].get("status") in ("SUCCESS", "FAILURE"):
                ergebnis = liste[0]
                break
        vermerken(f"archiv_ablegen: {pfad.name} -> {formular['title']}")
        zusatz = (" (" + ", ".join(angaben) + ")") if angaben else ""
        if ergebnis is None:
            return _antwort(f"»{formular['title']}« ist angenommen{zusatz}; "
                            "die Texterkennung läuft noch.")
        if ergebnis["status"] == "FAILURE":
            meldung = str(ergebnis.get("result") or "")
            if "duplicate" in meldung.lower() or "already exists" in meldung.lower():
                return _antwort(f"{pfad.name} liegt schon im Archiv — nicht doppelt abgelegt.")
            return _antwort(f"Das Archiv hat {pfad.name} abgelehnt: {meldung[:200]}", True)
        return _antwort(f"»{formular['title']}« liegt im Archiv als Nr. "
                        f"{ergebnis.get('related_document')}{zusatz}.")

    @tool(
        "archiv_suchen",
        "Sucht im Archiv (Briefe, Rechnungen, Policen, Verträge) — im "
        "vollen Text aller Schreiben, auch eingescannter. Für 'wann läuft "
        "meine Kfz-Versicherung aus', 'was zahle ich für die Haftpflicht', "
        "'hab ich die Rechnung vom Fernseher', 'was hat das Finanzamt "
        "geschrieben'. Liefert Nummern, Titel, Absender, Fristen, Beträge "
        "und einen Textauszug; Details liest du aus dem Auszug.",
        {
            "type": "object",
            "properties": {
                "frage": {"type": "string", "description":
                          "Suchwörter, z. B. 'Kfz Versicherung', "
                          "'Fernseher Rechnung'. Leer = die neuesten."},
                "absender": {"type": "string"},
                "art": {"type": "string"},
            },
        },
    )
    async def archiv_suchen(args):
        archiv = _Archiv()
        blinken()
        parameter = {"page_size": TREFFER_MAX, "ordering": "-created"}
        frage = " ".join(str(args.get("frage") or "").split())
        if frage:
            parameter["query"] = frage
            parameter.pop("ordering")
        if args.get("absender"):
            parameter["correspondent__name__icontains"] = args["absender"]
        if args.get("art"):
            parameter["document_type__name__icontains"] = args["art"]
        daten, fehler = await archiv.anfrage("GET", "/documents/", params=parameter)
        if fehler:
            return _antwort(fehler, True)
        treffer = daten.get("results", [])
        if not treffer:
            return _antwort(f"Im Archiv finde ich zu '{frage or 'dieser Suche'}' nichts.")
        namen = await archiv.namen()
        vermerken(f"archiv_suchen: {frage} -> {daten.get('count')} Treffer")
        zeilen = [_beschreiben(d, namen, mit_text=True) for d in treffer]
        kopf = f"{daten.get('count')} Treffer im Archiv"
        if daten.get("count", 0) > len(treffer):
            kopf += f", die {len(treffer)} besten"
        return _antwort(kopf + ":\n" + "\n".join(zeilen))

    @tool(
        "archiv_zeigen",
        "Legt Sascha das ORIGINAL eines Archiv-Schreibens hin (PDF/Foto "
        "zum Ansehen und Herunterladen). Nummer aus archiv_suchen.",
        {
            "type": "object",
            "properties": {"nummer": {"type": "integer"}},
            "required": ["nummer"],
        },
    )
    async def archiv_zeigen(args):
        archiv = _Archiv()
        try:
            nummer = int(args.get("nummer"))
        except (TypeError, ValueError):
            return _antwort("Ich brauche die Nummer des Schreibens.", True)
        info, fehler = await archiv.anfrage("GET", f"/documents/{nummer}/")
        if fehler:
            return _antwort(f"Nr. {nummer}: {fehler}", True)
        inhalt, fehler = await archiv.anfrage(
            "GET", f"/documents/{nummer}/download/", params={"original": "true"},
            follow_redirects=True)
        if fehler or not isinstance(inhalt, (bytes, bytearray)):
            return _antwort(f"Das Original von Nr. {nummer} bekomme ich nicht: {fehler}", True)
        blinken()

        name = str(info.get("original_file_name") or f"archiv-{nummer}.pdf")
        endung = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ".pdf"
        titel = str(info.get("title") or name)
        sauber = eingang._sauberer_dateiname(f"{nummer}-{titel}")[:80] + endung
        config.ARCHIV_ABLAGE.mkdir(parents=True, exist_ok=True)
        ziel = config.ARCHIV_ABLAGE / sauber
        await asyncio.to_thread(ziel.write_bytes, bytes(inhalt))

        from ..netz import begleiter, blaetter
        sorte = "pdf" if endung == ".pdf" else "beliebig"
        kennung = await asyncio.to_thread(blaetter.hinlegen, ziel, sorte, titel,
                                          sauber, blaetter.FRIST_VERSAND_TAGE)
        extra = await asyncio.to_thread(begleiter.anreichern, kennung)
        sicht = anzeige_modul.aktuelle()
        sicht.blatt(kennung, sorte="datei", titel=titel,
                    adresse=blaetter.adresse(kennung), datei=sauber,
                    bytes_=len(inhalt), extra=extra)
        vermerken(f"archiv_zeigen: Nr. {nummer}")
        return _antwort(f"»{titel}« liegt jetzt bei ihm zum Ansehen.")

    @tool(
        "archiv_fristen",
        "Was läuft bald aus oder muss bald gekündigt werden? Liest die "
        "Felder 'Läuft bis' und 'Kündigen bis' aller Archiv-Schreiben. "
        "Für 'welche Fristen stehen an', 'läuft demnächst was aus', "
        "'was muss ich kündigen'.",
        {
            "type": "object",
            "properties": {"tage": {"type": "integer", "description":
                                    "Wie weit vorausschauen, Standard 90."}},
        },
    )
    async def archiv_fristen(args):
        archiv = _Archiv()
        blinken()
        tage = max(1, min(int(args.get("tage") or 90), 3650))
        heute = date.today()
        bis = heute + timedelta(days=tage)
        namen = await archiv.namen()
        gefunden = {}
        for feld in (FELD_KUENDIGEN_BIS, FELD_LAEUFT_BIS):
            abfrage = json.dumps([feld, "range", [heute.isoformat(), bis.isoformat()]])
            daten, fehler = await archiv.anfrage(
                "GET", "/documents/", params={"custom_field_query": abfrage,
                                              "page_size": 50})
            if fehler:
                return _antwort(fehler, True)
            for d in daten.get("results", []):
                gefunden[d["id"]] = d
        if not gefunden:
            return _antwort(f"In den nächsten {tage} Tagen läuft laut Archiv nichts aus "
                            "und keine Kündigungsfrist endet.")

        def frueheste(d):
            werte = [f.get("value") for f in d.get("custom_fields") or []
                     if namen["custom_fields"].get(f.get("field")) in
                     (FELD_LAEUFT_BIS, FELD_KUENDIGEN_BIS) and f.get("value")]
            return min(werte) if werte else "9999"
        liste = sorted(gefunden.values(), key=frueheste)
        vermerken(f"archiv_fristen: {len(liste)} in {tage} Tagen")
        return _antwort(f"Fristen in den nächsten {tage} Tagen:\n"
                        + "\n".join(_beschreiben(d, namen) for d in liste))

    return [archiv_ablegen, archiv_suchen, archiv_zeigen, archiv_fristen]

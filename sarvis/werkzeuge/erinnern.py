"""Gedaechtnis schreiben und lesen.

ZWEI SCHICHTEN, und die Trennung entscheidet, ob das Ding auf Dauer
taugt:

  Schicht 1, immer geladen -- haengt an jedem Zuruf mit dran:
    kern.md         Wenige dauerhafte Fakten (siehe gedaechtnis.py).
    gemerkt.md      Was du ausdruecklich gesagt hast. Gilt als Tatsache.
    beobachtet.md   Was Sarvis geschlossen hat. Gilt als Vermutung.

  Schicht 2, nur auf Nachfrage -- kostet einen Werkzeugaufruf:
    personen/<name>.md        alles ueber einen Menschen
    notizen/JJJJ-MM-TT-*.md   Episodisches, datiert

Schicht 1 ist teuer und deshalb begrenzt (config.GEDAECHTNIS_MAX_
EINTRAEGE). Schicht 2 darf beliebig wachsen -- sie wird nur gelesen,
wenn jemand danach fragt. Ohne Schicht 2 gaebe es fuer alles nur den
teuren Platz, und genau daran kippen Gedaechtnisse: Nicht weil sie zu
viel wissen, sondern weil alles gleich laut ist.

Quer dazu liegt die Trennung nach SICHERHEIT, und die bleibt in
Schicht 1 wie sie war: gemerkt gegen beobachtet. Sie ist nicht
Ordnungsliebe. Eine Vermutung zu speichern ist
harmlos; sie spaeter als Tatsache zu behandeln ist es nicht. Getrennte
Dateien machen den Unterschied nachlesbar -- fuer Sarvis und fuer dich.

Fuer Handlungen nach aussen zaehlt ohnehin keins von beidem: Mail,
Telegram und Termine gehen nur auf ausdruecklichen Zuruf und mit
Rueckfrage.
"""
import functools
import os
import re
import threading
from datetime import date, datetime

from claude_agent_sdk import tool

from .. import config

GESAGT = "gemerkt.md"
BEMERKT = "beobachtet.md"
ENTSCHIEDEN = "entschieden.md"

KOPF = {
    GESAGT: "# Gemerkt\n\nWas du mir ausdrücklich gesagt hast.\n",
    BEMERKT: ("# Beobachtet\n\nWas mir von selbst aufgefallen ist — "
              "**Vermutungen, keine Tatsachen.**\nHier darf falsch stehen, "
              "was ich falsch verstanden habe. Durchsehen und korrigieren\n"
              "ist ausdrücklich vorgesehen.\n"),
    ENTSCHIEDEN: (
        "# Entschieden\n\nWas du entschieden hast — mit Datum und Thema.\n"
        "Keine Vermutung: Eine Entscheidung ist etwas, das du selbst gesagt "
        "hast.\nDeshalb hält Sarvis sie ohne Nachfrage fest.\n\n"
        "Jeder Eintrag trägt ein `[thema: …]`. Kommt später eine neue "
        "Entscheidung\nzum selben Thema, wandert die alte in die Notizen — "
        "es gilt immer die\njüngste. Das entscheidet der Vergleich der "
        "Themen, nicht eine Einschätzung.\n"),
}

# Der Themenschluessel eines Eintrags -- die Angel der Versionierung.
_THEMA = re.compile(r"\[thema:\s*([^\]]{1,60})\]\s*$")

_ABLAUF = re.compile(r"\(gilt bis (\d{1,2})\.(\d{1,2})\.(\d{4})\)")

# Wie oft schon etwas ins Gedaechtnis geschrieben wurde. Braucht der
# Nachhak-Anstupser (siehe entscheidung_verpasst in gedaechtnis.py): Er
# muss unterscheiden koennen, ob Sarvis in diesem Zug etwas festgehalten
# hat oder nicht. Ein Zaehler statt eines Ereignisses, weil er von
# ueberall gelesen werden kann, ohne dass jemand zuhoeren muss.
_geschrieben = 0

# Ein Schloss fuer alles, was eine Gedaechtnisdatei liest, aendert und
# zurueckschreibt. Die App loescht ueber POST /gedaechtnis/vergessen in
# einem Faden, waehrend das Hirn gleichzeitig merken kann -- ohne Schloss
# ging dabei ein frisch Gemerktes verloren (Review 19.11.). RLock, weil
# merken() umschichten() aufruft.
_SCHLOSS = threading.RLock()


def _geschuetzt(f):
    @functools.wraps(f)
    def innen(*a, **k):
        with _SCHLOSS:
            return f(*a, **k)
    return innen


def schreibstand() -> int:
    """Wie oft insgesamt etwas gemerkt wurde -- zum Vorher/Nachher."""
    return _geschrieben


_DATEIEN = {"bemerkt": BEMERKT, "entschieden": ENTSCHIEDEN}


def _datei(art: str):
    return config.GEDAECHTNIS / _DATEIEN.get(art, GESAGT)


def _thema_von(zeile: str) -> str:
    """Der Themenschluessel eines Eintrags, klein und ohne Beiwerk."""
    t = _THEMA.search(zeile.strip())
    return " ".join(t.group(1).lower().split()) if t else ""


def _sauberer_name(text: str, laenge: int = 40) -> str:
    """Aus einem gesprochenen Namen einen Dateinamen machen.

    Gesprochen kommt "Thomas Müller" oder "das Finanzdashboard" -- daraus
    muss ein Name werden, den man auf jedem Dateisystem anlegen kann und
    unter dem man ihn spaeter wiederfindet.
    """
    t = " ".join(str(text or "").split()).lower()
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(alt, neu)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:laenge] or "ohne-namen"


def _falten(text: str) -> str:
    """Umlaute auf beiden Seiten gleich schreiben.

    Dateinamen sind umlautfrei (_sauberer_name), gesprochene Namen nicht.
    Ohne diese Faltung fand "Müller" die Zeile "Müller", aber nie die
    Akte mueller.md -- und "Mueller" umgekehrt nichts von beidem.
    """
    t = str(text or "").lower()
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(alt, neu)
    return t


def _personenordner():
    p = config.GEDAECHTNIS / "personen"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _notizenordner():
    p = config.GEDAECHTNIS / "notizen"
    p.mkdir(parents=True, exist_ok=True)
    return p


def notiz_anlegen(titel: str, inhalt: str) -> str:
    """Eine datierte Notiz in Schicht 2. Gibt den Dateinamen zurueck."""
    ordner = _notizenordner()
    stamm = f"{datetime.now():%Y-%m-%d}-{_sauberer_name(titel)}"
    pfad = ordner / f"{stamm}.md"
    zaehler = 2
    while pfad.exists():          # zwei Notizen am selben Tag, gleicher Titel
        pfad = ordner / f"{stamm}-{zaehler}.md"
        zaehler += 1
    pfad.write_text(
        f"# {' '.join(str(titel).split())}\n\n"
        f"_{datetime.now():%d.%m.%Y %H:%M}_\n\n{inhalt.strip()}\n",
        encoding="utf-8")
    return pfad.name


def _datum_von(zeile: str) -> str:
    """Das fuehrende Datum eines Eintrags -- zum Sortieren nach Alter."""
    t = re.match(r"- (\d{4}-\d{2}-\d{2})", zeile.strip())
    return t.group(1) if t else "0000-00-00"


def _ablegen(art: str, zeilen: list[str]) -> None:
    """Eintraege eine Schicht tiefer legen, statt sie wegzuwerfen.

    EINE Sammeldatei je Monat, nicht eine je Auslagerung. Sonst entstehen
    im Lauf eines Jahres Dutzende Schnipsel mit je zwei Zeilen -- und die
    zu durchsuchen ist muehsamer, als sie wert sind.
    """
    if not zeilen:
        return
    ablage = _notizenordner() / f"{datetime.now():%Y-%m}-ausgelagert-{art}.md"
    if not ablage.exists():
        ablage.write_text(
            f"# Ausgelagert aus {art}\n\n"
            "Diese Einträge standen im immer geladenen Gedächtnis und sind "
            "dort verschwunden — weil zu viele dazukamen oder weil eine "
            "neuere Angabe sie ersetzt hat.\n**Gelöscht ist nichts**, über "
            "gedaechtnis_nachschlagen sind sie weiter zu finden.\n\n",
            encoding="utf-8")
    with open(ablage, "a", encoding="utf-8") as f:
        f.write("\n".join(zeilen) + "\n")


@_geschuetzt
def umschichten(art: str) -> int:
    """Was ueber die Grenze hinausgeht, wandert eine Schicht tiefer.

    Bewusst NICHT loeschen. Was der Nutzer ausdruecklich gesagt hat, darf
    nicht verschwinden, nur weil viel dazugekommen ist -- es steht danach
    in einer datierten Notiz und bleibt ueber gedaechtnis_nachschlagen
    auffindbar. Es haengt nur nicht mehr an jedem einzelnen Zuruf mit
    dran.

    Das Aelteste zuerst: Was lange niemand bestaetigt hat, ist eher eine
    Erinnerung als eine Tatsache.
    """
    pfad = _datei(art)
    zeilen = _zeilen(pfad)
    ueber = len(zeilen) - config.GEDAECHTNIS_MAX_EINTRAEGE
    if ueber <= 0:
        return 0
    zeilen.sort(key=_datum_von)
    raus, bleiben = zeilen[:ueber], zeilen[ueber:]
    _ablegen(art, raus)
    _schreiben(pfad, bleiben)
    print(f"  (Gedächtnis: {len(raus)} alte Einträge in eine Notiz ausgelagert)")
    return len(raus)


def nachschlagen(stichwort: str, hoechstens: int = 6) -> list:
    """Schicht 2 durchsuchen: Personen und Notizen.

    Rueckgabe: Liste von (Datei, passende Zeilen). Bewusst zeilenweise --
    eine ganze Notiz vorzulesen ist unzumutbar, die passende Zeile
    beantwortet die Frage.
    """
    suche = " ".join(str(stichwort or "").lower().split())
    if not suche:
        return []
    # Beim Anlegen wird der Name zum Dateinamen gefaltet ("Thomas Müller"
    # -> thomas-mueller), beim Suchen war er es nicht. "thomas müller" in
    # "thomas-mueller" ist False -- die Akte galt dann nur ueber ihre
    # Ueberschriftzeile als Treffer, und geliefert wurde auch nur die.
    # Sarvis sah eine leere Akte und sagte, er wisse nichts, obwohl alles
    # dastand. Deshalb wird jetzt genauso gefaltet wie beim Schreiben.
    schluessel = _sauberer_name(suche, 80)
    if schluessel == "ohne-namen":
        schluessel = ""       # der Rueckfall von _sauberer_name, kein Treffer
    gefaltet = _falten(suche)
    treffer = []
    for ordner in (_personenordner(), _notizenordner()):
        for datei in sorted(ordner.glob("*.md"), reverse=True):
            if datei.stem == "BEISPIEL":
                continue
            try:
                text = datei.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            stamm = datei.stem.lower()
            passt = gefaltet in stamm or (schluessel and schluessel in stamm)
            zeilen = [z.strip() for z in text.splitlines()
                      if z.strip() and (passt or gefaltet in _falten(z))]
            if zeilen:
                treffer.append((datei.name, zeilen[:8]))
            if len(treffer) >= hoechstens:
                return treffer
    return treffer


def _zeilen(pfad) -> list[str]:
    if not pfad.exists():
        return []
    return [z for z in pfad.read_text(encoding="utf-8").splitlines()
            if z.strip().startswith("- ")]


def _abgelaufen(zeile: str, heute: date) -> bool:
    t = _ABLAUF.search(zeile)
    if not t:
        return False
    try:
        return date(int(t.group(3)), int(t.group(2)), int(t.group(1))) < heute
    except ValueError:
        return False


@_geschuetzt
def aufraeumen(art: str) -> int:
    """Abgelaufene Eintraege entfernen. Gibt zurueck, wie viele.

    Das ist die Stelle, an der die meisten Gedaechtnisse scheitern: Sie
    sammeln, aber vergessen nie. "Ich bin naechste Woche in Hamburg" ist
    in drei Wochen schlicht falsch.
    """
    pfad = _datei(art)
    zeilen = _zeilen(pfad)
    if not zeilen:
        return 0
    heute = date.today()
    bleiben = [z for z in zeilen if not _abgelaufen(z, heute)]
    weg = len(zeilen) - len(bleiben)
    if weg:
        _schreiben(pfad, bleiben)
    return weg


def _fremdtext(pfad) -> list[str]:
    """Zeilen, die weder Eintrag noch Kopf sind -- also von Hand geschrieben.

    Der Kopf von beobachtet.md fordert ausdruecklich zum Korrigieren auf.
    Wer daraufhin einen Satz ohne fuehrenden Strich dazuschreibt, war ihn
    beim naechsten Schreibvorgang los: _zeilen() liest nur '- '-Zeilen,
    und _schreiben() baute die Datei genau daraus neu auf.
    """
    if not pfad.exists():
        return []
    kopf = {z for z in KOPF.get(pfad.name, "").splitlines() if z.strip()}
    return [z for z in pfad.read_text(encoding="utf-8").splitlines()
            if z.strip() and not z.strip().startswith("- ") and z not in kopf]


def _schreiben(pfad, zeilen: list[str]) -> None:
    kopf = KOPF.get(pfad.name, "")
    fremd = _fremdtext(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    text = kopf + "\n"
    if fremd:
        # Vor den Eintraegen, nicht dazwischen: Die urspruengliche Stelle
        # laesst sich nicht sicher wiederfinden, der Satz selbst schon.
        text += "\n".join(fremd) + "\n\n"
    # Ueber eine Nebendatei: wer waehrenddessen liest, sieht die alte oder
    # die neue Fassung, nie eine halbe.
    neu = pfad.with_name(pfad.name + ".neu")
    neu.write_text(text + "\n".join(zeilen) + "\n", encoding="utf-8")
    os.replace(neu, pfad)


@_geschuetzt
def lesen(art: str) -> list[str]:
    aufraeumen(art)
    return _zeilen(_datei(art))


# --- Fuer die App: ansehen und loeschen (seit 13.11.2026) ----------------
#
# GET /gedaechtnis und POST /gedaechtnis/vergessen (DRAHT.md,
# "Gedaechtnis"). Dieselben Dateien wie gedaechtnis_zeigen/vergessen. Die
# Kennung ist ein Hash der Zeile: Die Dateien sind von Hand editierbar,
# eine laufende Nummer waere nach jeder Aenderung eine andere Zeile.

_ART_KUERZEL = {"entschieden": "e", "gesagt": "g", "bemerkt": "b"}


def _kennung(art: str, zeile: str) -> str:
    import hashlib
    return (_ART_KUERZEL[art] + "-"
            + hashlib.sha1(zeile.strip().encode("utf-8")).hexdigest()[:12])


def _seit(zeile: str) -> float:
    try:
        return datetime.strptime(_datum_von(zeile), "%Y-%m-%d").timestamp()
    except ValueError:
        return 0.0


def _ohne_strich(zeile: str) -> str:
    """'- 2026-08-28 — Text' -> 'Text' (das Datum steht in 'seit')."""
    t = re.sub(r"^\s*-\s*", "", zeile).strip()
    return re.sub(r"^\d{4}-\d{2}-\d{2}\s*[—–-]\s*", "", t).strip() or t


def fuer_app() -> dict:
    """Alles, was die App zeigt: drei Zeilenlisten plus Personenakten."""
    aus = {}
    for art, schluessel in (("gesagt", "gemerkt"), ("bemerkt", "beobachtet"),
                            ("entschieden", "entschieden")):
        aus[schluessel] = [{"id": _kennung(art, z), "text": _ohne_strich(z),
                            "seit": _seit(z)} for z in lesen(art)]
    personen = []
    ordner = config.GEDAECHTNIS / "personen"
    if ordner.is_dir():
        for d in sorted(ordner.glob("*.md")):
            # Nur echte Akten: Vorlagen (BEISPIEL.md) tragen Grossbuchstaben,
            # _sauberer_name erzeugt nie welche.
            if not re.fullmatch(r"[a-z0-9-]{1,60}", d.stem):
                continue
            try:
                text = d.read_text(encoding="utf-8")
            except OSError:
                continue
            erste = next((z for z in text.splitlines()
                          if z.strip() and not z.lstrip().startswith("<!--")),
                         d.stem)
            personen.append({"id": "p-" + d.stem,
                             "name": erste.lstrip("# ").strip() or d.stem,
                             "text": text[:4000],
                             "seit": d.stat().st_mtime})
    aus["personen"] = personen
    return aus


@_geschuetzt
def per_kennung_vergessen(kennung: str) -> str | None:
    """Einen Eintrag (oder eine Personenakte) loeschen.

    Gibt den geloeschten Text zurueck, None wenn es ihn nicht gibt.
    """
    # _geschrieben bleibt bewusst unberuehrt: Er misst, ob in einem Zug
    # etwas GEMERKT wurde (gedaechtnis.entscheidung_verpasst).
    kennung = str(kennung or "")
    if kennung.startswith("p-"):
        name = kennung[2:]
        if not re.fullmatch(r"[a-z0-9-]{1,60}", name):
            return None
        d = config.GEDAECHTNIS / "personen" / f"{name}.md"
        if not d.is_file():
            return None
        d.unlink()
        return f"alles über {name}"
    for art in _ART_KUERZEL:
        pfad = _datei(art)
        zeilen = _zeilen(pfad)
        treffer = [z for z in zeilen if _kennung(art, z) == kennung]
        if treffer:
            _schreiben(pfad, [z for z in zeilen if z not in treffer])
            return _ohne_strich(treffer[0])
    return None


def werkzeuge(protokoll=None, leuchten=None) -> list:
    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    def blinken():
        if leuchten:
            leuchten("Gedächtnis")

    @tool(
        "merken",
        "Schreibt etwas ins Langzeitgedächtnis. Drei Arten:\n\n"
        "'entschieden' — der Nutzer hat etwas ENTSCHIEDEN oder angewiesen: "
        "'verwirf das', 'das machen wir nicht mehr', 'ab jetzt immer so', "
        "'lass das liegen'. Das hältst du IMMER fest, ohne zu fragen und "
        "ohne dass er dich darum bittet. Es ist keine Vermutung — er hat es "
        "selbst gesagt. Braucht ein thema.\n\n"
        "'gesagt' — eine dauerhafte Angabe über den Nutzer, die er "
        "ausgesprochen hat: wie er heißt, was er nicht mag, wie er etwas "
        "haben will.\n\n"
        "'bemerkt' — was DU aus dem Gespräch schließt. Nur das: sparsam, "
        "und nur was über den Tag hinaus zählt.\n\n"
        "Die Probe für alle drei: Würde das deine Antwort in einer "
        "ÄHNLICHEN SITUATION in ein paar Wochen ändern? Dann merk es dir. "
        "Sonst nicht — ein laufender Timer ändert nichts, eine verworfene "
        "Arbeit schon.",
        {
            "type": "object",
            "properties": {
                "inhalt": {
                    "type": "string",
                    "description": "Der Sachverhalt, ein Satz, aus sich "
                                   "heraus verständlich. Nicht 'sie heißt "
                                   "Anna', sondern 'Seine Schwester heißt "
                                   "Anna'.",
                },
                "art": {
                    "type": "string",
                    "enum": ["entschieden", "gesagt", "bemerkt"],
                    "description": "'entschieden' = der Nutzer hat es "
                                   "entschieden oder angewiesen (immer "
                                   "festhalten), 'gesagt' = dauerhafte "
                                   "Angabe über ihn, 'bemerkt' = deine "
                                   "eigene Beobachtung.",
                },
                "gilt_bis": {
                    "type": "string",
                    "description": "Optional, TT.MM.JJJJ. Für alles "
                                   "Vergängliche. Danach verschwindet der "
                                   "Eintrag von selbst.",
                    "pattern": r"^\d{1,2}\.\d{1,2}\.\d{4}$",
                },
                "thema": {
                    "type": "string",
                    "description": "Worum es geht, in zwei bis drei Wörtern "
                                   "— 'auftrag lokale-llms', 'projekt "
                                   "finanzdashboard', 'wandfarbe flur'. "
                                   "Daran erkennt Sarvis später, dass eine "
                                   "neue Angabe DIESE hier ablöst. Immer "
                                   "denselben Wortlaut für dieselbe Sache "
                                   "benutzen. Bei 'entschieden' Pflicht, "
                                   "sonst hilfreich.",
                },
            },
            "required": ["inhalt", "art"],
        },
    )
    async def merken(args):
        global _geschrieben
        inhalt = " ".join(str(args.get("inhalt") or "").split())
        if not inhalt:
            return {"content": [{"type": "text", "text":
                    "Da war kein Inhalt."}], "is_error": True}
        art = args.get("art") or "gesagt"
        pfad = _datei(art)
        with _SCHLOSS:   # gegen POST /gedaechtnis/vergessen im Faden
            zeilen = _zeilen(pfad)

            eintrag = f"- {datetime.now():%Y-%m-%d} — {inhalt}"
            if args.get("gilt_bis"):
                eintrag += f"  (gilt bis {args['gilt_bis']})"
            thema = " ".join(str(args.get("thema") or "").lower().split())[:60]
            if thema:
                eintrag += f"  [thema: {thema}]"

            # Widersprueche ersetzen statt anhaeufen: zwei sich widersprechende
            # Eintraege sind schlimmer als keiner.
            #
            # Zwei Wege dahin, und der erste ist der verlaessliche:
            #
            # (1) Ueber das THEMA. Gleicher Schluessel heisst dieselbe Sache,
            #     Punkt -- ein Zeichenvergleich, keine Einschaetzung. Genau
            #     daran scheiterte es vorher: "Projekt X wird verworfen" und
            #     "Projekt X ist in Arbeit" haben keine 20 gemeinsamen
            #     Anfangszeichen und standen deshalb beide im Prompt, als
            #     gaelte beides.
            #
            # (2) Ueber den Wortlaut, wie bisher -- fuer Eintraege ohne Thema.
            #     Erst ab einer Laenge, die wirklich denselben Sachverhalt
            #     meint: Ein kurzer Kern ist Praefix von allem Moeglichen und
            #     frass sonst den genaueren Eintrag ("Ich mag Kaffee" gegen
            #     "Ich mag Kaffee schwarz").
            if thema:
                ersetzt = [z for z in zeilen if _thema_von(z) == thema]
            else:
                kern = inhalt.lower()[:40]
                ersetzt = [z for z in zeilen
                           if len(kern) >= 20 and kern in z.lower()]
            if ersetzt:
                # Aus Schicht 1 nehmen heisst nicht wegwerfen -- dasselbe
                # Versprechen wie in umschichten().
                _ablegen(art, ersetzt)
                zeilen = [z for z in zeilen if z not in ersetzt]
            zeilen.append(eintrag)
            _schreiben(pfad, zeilen)
            umschichten(art)      # Schicht 1 bleibt klein genug, um zu wirken
        _geschrieben += 1

        blinken()
        vermerken(f"merken ({art}): {inhalt}"
                  + (f" (ersetzt {len(ersetzt)})" if ersetzt else ""))
        antwort = "Gemerkt ({}).".format(
            {"bemerkt": "Beobachtung", "entschieden": "Entscheidung"}
            .get(art, "gesagt"))
        if ersetzt:
            antwort += (f" {len(ersetzt)} früherer Eintrag ersetzt"
                        if len(ersetzt) == 1
                        else f" {len(ersetzt)} frühere Einträge ersetzt")
            antwort += " — nachzulesen in den Notizen."
        return {"content": [{"type": "text", "text": antwort}]}

    @tool(
        "person_merken",
        "Schreibt etwas über einen MENSCHEN in dessen eigene Akte — nicht "
        "ins immer geladene Gedächtnis. Für alles, was einen bestimmten "
        "Menschen betrifft: Vorlieben, Geburtstag, Beruf, was zuletzt war. "
        "Solche Angaben müssen nicht bei jedem Zuruf mitgeschleppt werden, "
        "sie werden nachgeschlagen, wenn es um die Person geht.",
        {
            "type": "object",
            "properties": {
                "name": {"type": "string",
                         "description": "Name des Menschen, wie gesagt."},
                "inhalt": {"type": "string",
                           "description": "Was über ihn gilt, ein Satz."},
            },
            "required": ["name", "inhalt"],
        },
    )
    async def person_merken(args):
        name = " ".join(str(args.get("name") or "").split())
        inhalt = " ".join(str(args.get("inhalt") or "").split())
        if not name or not inhalt:
            return {"content": [{"type": "text", "text":
                    "Dafür brauche ich Name und Inhalt."}], "is_error": True}
        pfad = _personenordner() / f"{_sauberer_name(name)}.md"
        if not pfad.exists():
            pfad.write_text(f"# {name}\n\n", encoding="utf-8")
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(f"- {datetime.now():%Y-%m-%d} — {inhalt}\n")
        blinken()
        vermerken(f"person_merken ({name}): {inhalt}")
        return {"content": [{"type": "text", "text":
                f"In der Akte von {name} vermerkt."}]}

    @tool(
        "notiz_schreiben",
        "DEIN INTERNES Gedächtnis (Schicht 2), für Sascha unsichtbar: eine "
        "datierte Notiz für dich selbst — was heute besprochen wurde, wie ein "
        "Problem gelöst wurde, was bei einem Projekt der Stand ist. Es ist "
        "später nachschlagbar, ohne jeden Zuruf zu belasten. Faustregel: "
        "Dauerhafte Eigenschaften des Nutzers -> merken. Ereignisse und "
        "Zwischenstände für dich -> hierher.\n\n"
        "NICHT für 'notier dir …', 'schreib auf …', 'mach eine Notiz': Was "
        "Sascha aufgeschrieben haben will, gehört mit notiz_anlegen in seine "
        "Ablage, wo er es lesen und bearbeiten kann.",
        {
            "type": "object",
            "properties": {
                "titel": {"type": "string",
                          "description": "Worum es geht, wenige Worte."},
                "inhalt": {"type": "string",
                           "description": "Der Text der Notiz."},
            },
            "required": ["titel", "inhalt"],
        },
    )
    async def notiz_schreiben(args):
        global _geschrieben
        _geschrieben += 1
        titel = " ".join(str(args.get("titel") or "").split())
        inhalt = str(args.get("inhalt") or "").strip()
        if not titel or not inhalt:
            return {"content": [{"type": "text", "text":
                    "Dafür brauche ich Titel und Inhalt."}], "is_error": True}
        name = notiz_anlegen(titel, inhalt)
        blinken()
        vermerken(f"notiz_schreiben: {titel}")
        return {"content": [{"type": "text", "text":
                f"Notiert unter {name}."}]}

    @tool(
        "gedaechtnis_nachschlagen",
        "Durchsucht die Akten und deine internen Notizen — also alles, was "
        "NICHT bei jedem Zuruf mitgeladen wird —, dazu die Notizen in Saschas "
        "Ablage. Benutze das, wenn nach einem Menschen gefragt wird ('was "
        "weißt du über Thomas?') oder nach etwas Vergangenem ('was war damals "
        "mit dem Dashboard?'). Für 'wo ist meine Notiz zu …' oder Blätter, "
        "Berichte, Dateien nimm ablage_suchen. Findest du hier nichts, sag "
        "das — rate nicht.",
        {
            "type": "object",
            "properties": {
                "stichwort": {"type": "string",
                              "description": "Name oder Stichwort."},
            },
            "required": ["stichwort"],
        },
    )
    async def gedaechtnis_nachschlagen(args):
        stichwort = str(args.get("stichwort") or "")
        treffer = nachschlagen(stichwort)
        blinken()
        # Seit 07.12.2026 auch Saschas Notizen in der Ablage (sarvis/ablage.py).
        abgelegt = ""
        try:
            from .. import ablage
            from .notizen import _zeile
            notizen_ = ablage.finden(stichwort, None, "notiz", 5)
            if notizen_:
                abgelegt = ("Notizen in Saschas Ablage:\n"
                            + "\n".join(f"  - {_zeile(d)}" for d in notizen_)
                            + "\n  (ganzer Text/öffnen: ablage_suchen bzw. ablage_zeigen)")
        except Exception as fehler:
            print(f"  (Ablage nicht durchsucht: {fehler})")
        if not treffer and not abgelegt:
            return {"content": [{"type": "text", "text":
                    f"Zu {stichwort} steht nichts in den Akten oder Notizen."
                    " Blätter, Berichte und Dateien findet ablage_suchen."}]}
        teile = []
        for datei, zeilen in treffer:
            teile.append(f"{datei}:\n" + "\n".join(f"  {z}" for z in zeilen))
        if abgelegt:
            teile.append(abgelegt)
        return {"content": [{"type": "text", "text": "\n\n".join(teile)}]}

    @tool(
        "gedaechtnis_zeigen",
        "Liest vor, was im Gedächtnis steht. Benutze das, wenn gefragt wird, "
        "was du über den Nutzer weißt oder woher du etwas hast.",
        {
            "type": "object",
            "properties": {
                "art": {
                    "type": "string",
                    "enum": ["entschieden", "gesagt", "bemerkt", "alles"],
                    "description": "Welcher Teil. Vorgabe: alles.",
                }
            },
        },
    )
    async def gedaechtnis_zeigen(args):
        art = args.get("art") or "alles"
        teile = []
        for a, ueberschrift in (("entschieden", "Von dir entschieden"),
                                ("gesagt", "Von dir gesagt"),
                                ("bemerkt", "Von mir bemerkt (Vermutungen)")):
            if art in (a, "alles"):
                zeilen = lesen(a)
                teile.append(
                    f"{ueberschrift}:\n" + ("\n".join(zeilen) if zeilen
                                            else "  (nichts)")
                )
        blinken()
        return {"content": [{"type": "text", "text": "\n\n".join(teile)}]}

    @tool(
        "vergessen",
        "Löscht Einträge aus dem Gedächtnis, die ein Stichwort enthalten. "
        "Benutze das, wenn der Nutzer sagt, dass etwas nicht stimmt oder "
        "weg soll.",
        {
            "type": "object",
            "properties": {
                "stichwort": {
                    "type": "string",
                    "description": "Wort oder Wortfolge, die im Eintrag "
                                   "vorkommt.",
                }
            },
            "required": ["stichwort"],
        },
    )
    async def vergessen(args):
        wort = (args.get("stichwort") or "").strip().lower()
        if not wort:
            return {"content": [{"type": "text", "text":
                    "Ohne Stichwort lösche ich nichts."}], "is_error": True}
        geloescht = []
        with _SCHLOSS:   # gegen POST /gedaechtnis/vergessen im Faden
            for art in ("entschieden", "gesagt", "bemerkt"):
                pfad = _datei(art)
                zeilen = _zeilen(pfad)
                bleiben = [z for z in zeilen if wort not in z.lower()]
                if len(bleiben) != len(zeilen):
                    geloescht += [z for z in zeilen if wort in z.lower()]
                    _schreiben(pfad, bleiben)
        blinken()
        if not geloescht:
            return {"content": [{"type": "text", "text":
                    f"Zu {wort!r} steht nichts im Gedächtnis."}]}
        vermerken(f"vergessen: {len(geloescht)} Eintrag/Einträge zu {wort!r}")
        return {"content": [{"type": "text", "text":
                f"{len(geloescht)} Eintrag/Einträge gelöscht."}]}

    return [merken, gedaechtnis_zeigen, vergessen,
            person_merken, notiz_schreiben, gedaechtnis_nachschlagen]

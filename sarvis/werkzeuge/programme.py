"""Seiten zeigen und Sarvis' eigenen Browser bedienen.

Hier standen bis 28.11.2026 auch programm_starten, programm_suchen und
programm_beenden -- sie liefen ueber PowerShell (Get-StartApps) und
konnten auf dem Server nur scheitern. Programme auf Saschas Rechner
startet programm_am_rechner (werkzeuge/rechner.py) ueber die App. Die
Windows-Fassung liegt im Zweig windows-stand-2026-11-28.
"""
import asyncio
import re

from claude_agent_sdk import tool

from .. import config
from .. import anzeige as anzeige_modul
from ..netz import browser_kopf


# Seiten, die man beim Namen nennt. Der zweite Eintrag ist die Suchform --
# "such auf YouTube nach X" soll direkt bei den Ergebnissen landen und
# nicht auf der Startseite.
SEITEN = {
    "youtube":       ("https://www.youtube.com",
                      "https://www.youtube.com/results?search_query={}"),
    "google":        ("https://www.google.de",
                      "https://www.google.de/search?q={}"),
    "wikipedia":     ("https://de.wikipedia.org",
                      "https://de.wikipedia.org/w/index.php?search={}"),
    "github":        ("https://github.com",
                      "https://github.com/search?q={}"),
    "amazon":        ("https://www.amazon.de",
                      "https://www.amazon.de/s?k={}"),
    "ebay":          ("https://www.ebay.de",
                      "https://www.ebay.de/sch/i.html?_nkw={}"),
    "kleinanzeigen": ("https://www.kleinanzeigen.de",
                      "https://www.kleinanzeigen.de/s-{}/k0"),
    "maps":          ("https://www.google.de/maps",
                      "https://www.google.de/maps/search/{}"),
    "chatgpt":       ("https://chatgpt.com", None),
    "claude":        ("https://claude.ai", None),
    "gmail":         ("https://mail.google.com", None),
    "spotify":       ("https://open.spotify.com",
                      "https://open.spotify.com/search/{}"),
    "netflix":       ("https://www.netflix.com", None),
    "wetter":        ("https://www.wetter.com",
                      "https://www.wetter.com/suche/?q={}"),
}

_SIEHT_AUS_WIE_ADRESSE = re.compile(
    r"^(https?://|www\.)|^[\w-]+\.(de|com|org|net|io|dev|eu|at|ch)(/|$)",
    re.IGNORECASE,
)


def _adresse(ziel: str, suche: str = "") -> tuple[str, str, bool]:
    """Aus 'youtube' + 'Katzen' wird eine fertige Adresse.

    Drittes Rueckgabestueck: ob der Suchbegriff wirklich verwendet wurde.
    Nicht jeder Weg hierdurch kann ihn unterbringen -- und wer ihn
    fallenlaesst, darf hinterher nicht behaupten, er haette gesucht.
    """
    from urllib.parse import quote_plus

    ziel = ziel.strip()
    ohne_vorspann = re.sub(r"^(https?://)?(www\.)?", "", ziel.lower())

    # Eine Adresse MIT Pfad, Query oder Fragment wird gar nicht erst in
    # SEITEN nachgeschlagen. Vorher lief die Namensaufloesung zuerst:
    # aus 'https://github.com/anthropics/claude-code' wurde der
    # Schluessel 'github', geoeffnet hat sich die blosse Startseite --
    # Pfad und Parameter still verworfen, ohne Fehler und ohne Hinweis.
    if (re.search(r"[/?#]", ohne_vorspann.rstrip("/"))
            and _SIEHT_AUS_WIE_ADRESSE.match(ziel)):
        adresse = ziel if ziel.lower().startswith("http") else f"https://{ziel}"
        # Ein Suchbegriff geht hier verloren: In eine fertige Adresse mit
        # eigenem Pfad laesst er sich nicht hineinschreiben. Das meldet
        # der Aufrufer -- lautlos schlucken waere genau der Fehler, der
        # oben gerade behoben wurde.
        return adresse, ziel, False

    schluessel = ohne_vorspann.rstrip("/")
    schluessel = schluessel.split(".")[0] if "." in schluessel else schluessel

    if schluessel in SEITEN:
        start, suchform = SEITEN[schluessel]
        if suche and suchform:
            return (suchform.format(quote_plus(suche)),
                    schluessel.capitalize(), True)
        return start, schluessel.capitalize(), False

    if _SIEHT_AUS_WIE_ADRESSE.match(ziel):
        adresse = ziel if ziel.lower().startswith("http") else f"https://{ziel}"
        return adresse, ziel, False

    # Weder bekannt noch eine Adresse -- dann als Suche behandeln.
    from urllib.parse import quote_plus as q
    begriff = f"{ziel} {suche}".strip()
    return f"https://www.google.de/search?q={q(begriff)}", "Die Suche", True


def werkzeuge(protokoll=None, leuchten=None) -> list:
    def vermerken(text: str):
        if protokoll is not None:
            protokoll.merken(text)

    def blinken():
        if leuchten:
            leuchten("Programme")

    # Ein eigener Draht zur Anzeige. Die Werkzeuge bekommen von aussen nur
    # leuchten() gereicht, und dafuer eine zweite Leitung durch drei
    # Ebenen zu faedeln waere mehr Umbau als Nutzen: Anzeige ist ein
    # zustandsloser UDP-Sender, der nie blockiert und ins Nichts sendet,
    # wenn die Anzeige gar nicht laeuft.
    # Die gemeinsame Anzeige, nicht eine eigene -- sonst sendet dieses
    # Modul im Netzbetrieb weiter per UDP an ein Fenster, das es
    # nicht gibt. Siehe anzeige.aktuelle().
    sicht = anzeige_modul.aktuelle()

    @tool(
        "web_zeigen",
        "Zeigt eine Internetseite. Für 'geh auf YouTube', 'mach mal Amazon "
        "auf', 'zeig mir meinen Kalender als Monatsansicht', 'zeig mir die "
        "Seite'. Bekannte Seiten kennt es beim Namen, sonst nimmt es die "
        "Adresse. Die Seite erscheint in Sarvis' eigenem Fenster; es lässt "
        "sich größer ziehen und schließt mit Escape. "
        "extern=true NUR, wenn der Nutzer einen Browser als SEINEN "
        "bezeichnet: 'in meinem Browser', 'in meinem Chrome', 'im "
        "richtigen Browser', 'im normalen Browser'. Das bloße Wort "
        "'Browser' reicht NICHT — 'öffne im Browser' und 'mach den "
        "Browser auf' meinen Sarvis' Fenster, denn das IST der Browser. "
        "Im Zweifel ohne extern: Dort kann Sarvis die Seite hinterher "
        "lesen und bedienen, im fremden Browser nicht.",
        {
            "type": "object",
            "properties": {
                "ziel": {
                    "type": "string",
                    "description": "Name einer bekannten Seite (youtube, "
                                   "google, github, amazon, ebay, wikipedia, "
                                   "chatgpt, spotify, maps, gmail, "
                                   "kleinanzeigen) oder eine vollständige "
                                   "Adresse.",
                },
                "suche": {
                    "type": "string",
                    "description": "Optional: wonach dort gesucht werden "
                                   "soll. Nur bei den bekannten Seiten.",
                },
                "extern": {
                    "type": "boolean",
                    "description": "Im Standardbrowser des Nutzers öffnen "
                                   "statt in Sarvis' Fenster. Nur wenn er "
                                   "das ausdrücklich sagt.",
                },
            },
            "required": ["ziel"],
        },
    )
    async def web_zeigen(args):
        """Eine Seite zeigen -- hier, oder auf Wunsch im eigenen Browser.

        Frueher waren das ZWEI Werkzeuge, web_oeffnen und web_zeigen, und
        das Modell musste sich zwischen zwei fast gleichen Beschreibungen
        entscheiden. Gemessen an acht Zurufen: Es nahm fuenfmal von fuenf
        das falsche -- auch bei "zeig mir meinen Kalender als
        Monatsansicht", wo es die richtige Monatsadresse baute und sie
        dann im Standardbrowser oeffnete.

        Jetzt gibt es nichts zu entscheiden: einen Weg, und die Ausnahme
        kommt vom Nutzer. Das ist auch der Grund, warum der Engine-Browser
        der Normalfall ist und nicht umgekehrt -- Lesen, Klicken und
        Herunterladen gehen nur dort. In einem Chrome-Fenster daneben
        waere "und jetzt klick auf das erste Video" nicht mehr moeglich.
        """
        ziel = (args.get("ziel") or "").strip()
        suche = (args.get("suche") or "").strip()
        extern = bool(args.get("extern"))
        if not ziel:
            return {"content": [{"type": "text", "text":
                    "Welche Seite denn?"}], "is_error": True}

        adresse, name, gesucht = _adresse(ziel, suche)

        # "extern" hiess auf dem Dev-PC: im richtigen Browser statt im
        # eingebauten Fensterchen. Diesen Unterschied gibt es nicht mehr
        # -- die Oberflaeche IST der richtige Browser. Der Parameter
        # bleibt im Schema stehen, damit ein alter Aufruf nicht
        # fehlschlaegt; er aendert nur nichts mehr.
        sicht.browser(adresse)

        if leuchten:
            leuchten("Websuche")
        vermerken(f"web_zeigen{' (extern)' if extern else ''}: {adresse}")

        wo = "ist offen" if extern else "steht in der Anzeige"
        # Eine Suche, die nicht lief, wird nicht behauptet.
        if suche and not gesucht:
            schluss = (f" {wo}. Nach {suche} habe ich nicht gesucht -- in "
                       "eine fertige Adresse passt kein Suchbegriff.")
        elif gesucht and suche:
            schluss = f" {wo}, Suche nach {suche}."
        else:
            schluss = f" {wo}."

        # Der Hinweis auf die eigene Anmeldung faellt genau einmal: beim
        # ersten Mal, wenn es das Profil noch nicht gibt. Danach waere er
        # Geschwaetz -- und beim ersten Mal ist er der Unterschied
        # zwischen "kaputt" und "einmal anmelden".
        if not extern and not config.BROWSER_PROFIL.exists():
            schluss += (" Das ist ein eigener Browser, nicht dein Chrome -- "
                        "bei angemeldeten Seiten musst du dich dort einmal "
                        "anmelden.")
        return {"content": [{"type": "text", "text": name + schluss}]}

    @tool(
        "route_zeigen",
        "Öffnet eine Route in Google Maps — von wo nach wo, mit Verkehrs"
        "mittel. Für 'wie komme ich von Hamburg nach Berlin' oder 'zeig mir "
        "den Weg zum Bahnhof'. Mit losfahren=true startet stattdessen die "
        "NAVIGATION auf dem Gerät, von dem gerade gesprochen wird — für "
        "unterwegs im Auto.",
        {
            "type": "object",
            "properties": {
                "von": {"type": "string",
                        "description": "Startpunkt. Leer lassen für den "
                                       "aktuellen Standort. Wird bei "
                                       "losfahren=true ignoriert."},
                "nach": {"type": "string", "description": "Ziel."},
                "mittel": {
                    "type": "string",
                    "enum": ["auto", "oepnv", "fuss", "rad"],
                    "description": "Verkehrsmittel. Vorgabe: auto.",
                },
                "losfahren": {
                    "type": "boolean",
                    "description":
                        "true = Navigation SOFORT starten, ab dem "
                        "aktuellen Standort, nur auf dem Gerät des "
                        "Sprechers. Nimm das bei 'bring mich nach', "
                        "'navigier mich', 'fahr los', 'ich sitze im "
                        "Auto'. false oder weggelassen = die Route nur "
                        "anzeigen, auf allen Bildschirmen.",
                },
            },
            "required": ["nach"],
        },
    )
    async def route_zeigen(args):
        from urllib.parse import quote_plus

        nach = (args.get("nach") or "").strip()
        if not nach:
            return {"content": [{"type": "text", "text":
                    "Wohin denn?"}], "is_error": True}
        von = (args.get("von") or "").strip()
        mittel = {"auto": "driving", "oepnv": "transit",
                  "fuss": "walking", "rad": "bicycling"}.get(
                      args.get("mittel") or "auto", "driving")

        losfahren = bool(args.get("losfahren"))

        adresse = ("https://www.google.com/maps/dir/?api=1"
                   f"&destination={quote_plus(nach)}"
                   f"&travelmode={mittel}")
        if losfahren:
            # DER UNTERSCHIED ZWISCHEN "ROUTE" UND "NAVI".
            #
            # Ohne dir_action zeigt die Maps-App die Routenuebersicht --
            # man muss noch auf "Starten" tippen. Genau das geht am
            # Steuer nicht, und damit waere die ganze Sprachbedienung
            # sinnlos: Der Sinn ist, das Handy NICHT anzufassen.
            #
            # Mit dir_action=navigate faengt sie sofort an zu navigieren.
            # Auf einem Rechner wirkt der Zusatz nicht -- dort bleibt es
            # die Uebersicht im Browser, was dort auch richtig ist.
            adresse += "&dir_action=navigate"
            # KEIN origin: Wer losfaehrt, faehrt von hier. Ein
            # mitgegebener Startpunkt macht aus der Navigation wieder
            # eine Vorschau, weil Maps dann nicht weiss, ob es beim
            # Nutzer losgehen soll.
            von = ""
        if von:
            adresse += f"&origin={quote_plus(von)}"

        # Frueher: Start-Process, also "mach das auf MEINEM Bildschirm
        # auf". Das setzte voraus, dass Sarvis und der Bildschirm
        # derselbe Rechner sind -- auf dem Server gibt es keinen, und
        # der Aufruf scheiterte mit FileNotFoundError: powershell.exe.
        #
        # Jetzt geht die Adresse an die OBERFLAECHEN. Der Nutzer sitzt
        # ohnehin vor einem Browser; ihm den Link zu schicken ist nicht
        # nur das, was hier moeglich ist, sondern auch das Bessere: Er
        # sieht die echte Karte, kann hineinzoomen und weitersuchen.
        # Ein Screencast aus einem unsichtbaren Browser auf dem Server
        # koennte nichts davon.
        #
        # Und es geht an ALLE, die zusehen -- Handy und Rechner
        # gleichzeitig. Das ging vorher gar nicht.
        gezielt = False
        if losfahren:
            # AN EIN GERAET, NICHT AN ALLE -- dieselbe Ueberlegung wie
            # beim Radio (werkzeuge/lesen.py). Wer im Auto sagt "bring
            # mich nach Hamburg", meint das Handy in seiner Hand. Ginge
            # es an alle, spraenge auf dem Rechner daheim ein Maps-Tab
            # auf, den niemand sieht und niemand zumacht.
            traeger = sicht.draht()
            if traeger is not None and hasattr(traeger, "senden_gezielt"):
                traeger.senden_gezielt(anzeige_modul.ziel(),
                                       {"art": "browser",
                                        "adresse": adresse})
                gezielt = True
        if not gezielt:
            # Frueher: Start-Process, also "mach das auf MEINEM
            # Bildschirm auf". Das setzte voraus, dass Sarvis und der
            # Bildschirm derselbe Rechner sind -- auf dem Server gibt es
            # keinen, und der Aufruf scheiterte mit FileNotFoundError:
            # powershell.exe.
            #
            # Jetzt geht die Adresse an die OBERFLAECHEN, und zwar an
            # alle, die zusehen -- Handy und Rechner gleichzeitig. Das
            # ging vorher gar nicht.
            sicht.browser(adresse)

        if leuchten:
            leuchten("Websuche")
        wie = {"driving": "mit dem Auto", "transit": "mit Bus und Bahn",
               "walking": "zu Fuß", "bicycling": "mit dem Rad"}[mittel]
        if losfahren:
            return {"content": [{"type": "text", "text":
                    f"Navigation nach {nach} läuft {wie}. Sag dem Nutzer "
                    "kurz, dass es losgeht — er sitzt vermutlich am "
                    "Steuer und soll nicht auf den Bildschirm sehen."}]}
        return {"content": [{"type": "text", "text":
                f"Die Route {wie} " + (f"von {von} " if von else "")
                + f"nach {nach} liegt jetzt auf deinem Bildschirm."}]}

    # --- Die Seite lesen und bedienen -------------------------------------
    #
    # Frueher sprachen diese Werkzeuge mit dem ANZEIGEPROZESS: Dort lebte
    # der Qt-Browser, und sicht.fragen() schickte ein Datagramm hinueber
    # und wartete auf Antwort. Auf dem Server gibt es diesen Prozess
    # nicht -- die Oberflaeche ist eine Webseite im Browser des Nutzers,
    # und die kann nicht in fremden Seiten lesen.
    #
    # Jetzt laeuft der Browser HIER, im selben Prozess: ein headless
    # Chrome, den netz/browser_kopf.py ueber CDP steuert. Damit faellt
    # der ganze Umweg weg -- kein Datagramm, kein Faden, kein Zeitlimit
    # auf eine Anzeige, die vielleicht nicht laeuft.
    #
    # ABGRENZUNG, und die ist wichtig: web_zeigen und route_zeigen
    # schicken eine Adresse an die Oberflaechen des Nutzers. Sie machen
    # NICHTS in diesem Browser hier. Der Browser hier ist fuer das, was
    # Sarvis selbst tun muss -- eine Seite lesen, ein Formular
    # ausfuellen, einen Preis nachschlagen. Zwei Browser, zwei Zwecke,
    # und der Nutzer sieht immer den seinen.

    def _browser():
        """Der Kopfbrowser -- und beim ersten Griff auch der Rueckkanal.

        rueckkanal_starten muss aus der laufenden Schleife heraus
        geschehen (es merkt sie sich, um spaeter aus einem Faden heraus
        Fragen hineinzureichen). werkzeuge() laeuft moeglicherweise vor
        der Schleife, also hier und nicht dort. Mehrfach zu rufen ist
        billig und harmlos.
        """
        browser_kopf.rueckkanal_starten(asyncio.get_running_loop())
        return browser_kopf.hol()

    @tool(
        "web_schliessen",
        "Macht die Seite zu, die Sarvis gerade offen hat. Für 'mach das "
        "zu', 'brauch ich nicht mehr'. Betrifft NICHT das, was beim "
        "Nutzer auf dem Bildschirm steht.",
        {"type": "object", "properties": {}},
    )
    async def web_schliessen(args):
        # Zumachen heisst hier wirklich zumachen: Auf dem Dev-PC wurde
        # nur ein Fenster versteckt und Chromium lief weiter. Hier sieht
        # niemand ein Fenster, also gibt es keinen Grund, den Prozess zu
        # behalten -- die 300 bis 500 MB sind damit zurueck.
        await _browser().schliessen()
        vermerken("web_schliessen: Browser zu")
        return {"content": [{"type": "text", "text": "Zu."}]}

    @tool(
        "web_lesen",
        "Liest eine Internetseite — Sarvis macht sie dafür in seinem "
        "eigenen, unsichtbaren Browser auf. Für 'was steht auf der Seite', "
        "'schau mal auf …', 'was kostet das dort'. MIT adresse wird die "
        "Seite geladen und gelesen; OHNE adresse wird die zuletzt "
        "geöffnete noch einmal gelesen (etwa nach einem Klick). Das ist "
        "auch der Einstieg fürs Bedienen: erst hier aufmachen, dann "
        "web_elemente.",
        {
            "type": "object",
            "properties": {
                "adresse": {
                    "type": "string",
                    "description": "Vollständige Adresse. Weglassen, um "
                                   "die schon offene Seite zu lesen.",
                },
            },
        },
    )
    async def web_lesen(args):
        """Eine Seite lesen -- und bei Bedarf vorher aufmachen.

        Das "adresse" ist neu und musste sein. Frueher lud web_zeigen die
        Seite in den eingebauten Browser, und web_lesen las, was dort
        stand. web_zeigen schickt die Adresse jetzt an den Bildschirm des
        Nutzers -- damit haette web_lesen nie wieder etwas zu lesen
        gehabt.

        Ein zweites Werkzeug "web_oeffnen" waere der naheliegende Weg
        gewesen und der falsche: Genau diese Aufteilung gab es schon
        einmal, und das Modell griff gemessen fuenfmal von fuenf zum
        falschen der beiden. Also eine Tuer statt zwei -- lesen SCHLIESST
        das Aufmachen ein.
        """
        browser = _browser()
        adresse = (args.get("adresse") or "").strip()
        if adresse:
            ergebnis = await browser.oeffnen(adresse)
            if not ergebnis.get("ok"):
                return {"content": [{"type": "text", "text":
                        ergebnis.get("grund") or "Die Seite kam nicht."}],
                        "is_error": True}
            vermerken(f"web_lesen: {ergebnis.get('adresse') or adresse}")
        elif not browser.offen:
            return {"content": [{"type": "text", "text":
                    "Ich habe gerade keine Seite offen. Sag mir die "
                    "Adresse, dann mache ich sie auf."}], "is_error": True}
        if leuchten:
            leuchten("Websuche")
        return {"content": [{"type": "text",
                             "text": await browser.text_holen()}]}

    @tool(
        "web_elemente",
        "Zählt auf, was auf der offenen Seite anklickbar oder beschreibbar "
        "ist — nummeriert. Diese Nummern brauchen web_klicken und "
        "web_tippen. Vor jedem Klick einmal aufrufen: Nummern von vorhin "
        "können auf eine andere Seite zeigen.",
        {"type": "object", "properties": {}},
    )
    async def web_elemente(args):
        browser = _browser()
        if not browser.offen:
            return {"content": [{"type": "text", "text":
                    "Es ist keine Seite offen — erst mit web_lesen eine "
                    "Adresse aufmachen."}], "is_error": True}
        elemente = await browser.elemente_holen()
        if not elemente:
            return {"content": [{"type": "text", "text":
                    "Auf der Seite ist nichts zu bedienen."}]}
        zeilen = []
        for e in elemente:
            teile = [f"{e.get('nummer')}. {e.get('art')}: "
                     f"{e.get('text') or '(ohne Beschriftung)'}"]
            # Was die Rueckfrage spaeter auffangen wird, steht hier schon
            # dabei -- dann weiss das Modell vorher, dass es nicht der
            # harmlose Weg ist, und muss nicht raten.
            if e.get("absenden"):
                teile.append("(schickt das Formular ab)")
            elif e.get("im_formular"):
                teile.append("(im Formular)")
            zeilen.append(" ".join(teile))
        if leuchten:
            leuchten("Websuche")
        return {"content": [{"type": "text", "text": "\n".join(zeilen)}]}

    @tool(
        "web_klicken",
        "Klickt ein Element auf der offenen Seite an — die Nummer kommt "
        "aus web_elemente. Vorher web_elemente aufrufen, sonst stimmt die "
        "Nummer womöglich nicht mehr.",
        {
            "type": "object",
            "properties": {
                "nummer": {"type": "integer",
                           "description": "Nummer aus web_elemente."},
            },
            "required": ["nummer"],
        },
    )
    async def web_klicken(args):
        e = await _browser().klicken(int(args.get("nummer") or 0))
        if not e.get("geklickt"):
            return {"content": [{"type": "text", "text":
                    e.get("grund") or "Das ging nicht."}], "is_error": True}
        if leuchten:
            leuchten("Websuche")
        vermerken(f"web_klicken: {e.get('text')!r}")
        satz = f"Geklickt: {e.get('text') or 'das Element'}."
        if e.get("neues_fenster"):
            # Unter Qt stand hier "es ist nichts passiert" -- QWebEnginePage
            # machte bei target=_blank kein zweites Fenster auf. Chrome
            # macht es wirklich auf, und die neue Seite ist jetzt die
            # offene. Aus einer Entschuldigung ist eine Auskunft geworden.
            satz += (" Der Link hat eine neue Seite aufgemacht — die ist "
                     "jetzt die offene, die alte ist zu.")
        elif e.get("navigiert"):
            satz += " Die Seite hat gewechselt."
        return {"content": [{"type": "text", "text": satz}]}

    @tool(
        "web_tippen",
        "Schreibt Text in ein Eingabefeld der offenen Seite. Die Nummer "
        "kommt aus web_elemente. Abgeschickt wird dabei NICHT — dafür "
        "danach den Absende-Knopf mit web_klicken.",
        {
            "type": "object",
            "properties": {
                "nummer": {"type": "integer",
                           "description": "Nummer aus web_elemente."},
                "text": {"type": "string",
                         "description": "Was hineingeschrieben werden soll."},
            },
            "required": ["nummer", "text"],
        },
    )
    async def web_tippen(args):
        e = await _browser().tippen(int(args.get("nummer") or 0),
                                    str(args.get("text") or ""))
        if not e.get("getippt"):
            return {"content": [{"type": "text", "text":
                    e.get("grund") or "Das ging nicht."}], "is_error": True}
        if leuchten:
            leuchten("Websuche")
        return {"content": [{"type": "text", "text":
                f"Eingetragen: {e.get('wert_danach') or e.get('text')}."}]}

    @tool(
        "web_ansehen",
        "Schickt ein Bild der offenen Seite auf den Bildschirm des "
        "Nutzers. Für 'zeig mal, was du da machst', 'wie sieht die Seite "
        "aus' — und immer dann, wenn etwas hakt und der Nutzer sehen "
        "können soll, woran. Nicht nach jedem Klick: Das wäre ein "
        "Screencast und kostet unnötig Leitung.",
        {"type": "object", "properties": {}},
    )
    async def web_ansehen(args):
        """Ein Blick auf die Seite, die sonst niemand sieht.

        Der Browser laeuft unsichtbar auf dem Server. Fuellt Sarvis ein
        Formular aus oder bleibt er irgendwo haengen, steht der Nutzer
        sonst im Dunkeln -- er kann die Seite nicht selbst aufmachen, denn
        sein Browser ist ein anderer und ist dort nicht angemeldet.

        Bewusst ein WERKZEUG und kein Automatismus. Nach jedem Klick ein
        Bild zu schicken waere ein Screencast durch die Hintertuer: Bei
        einem Formular mit acht Feldern sind das acht Bilder, von denen
        sieben niemanden interessieren.

        Es geht als eigene Ereignisart hinaus, nicht als Kachel: Kacheln
        tragen Datenpunkte, keine Bilder.
        """
        bild = await _browser().bild()
        if not bild.get("ok"):
            return {"content": [{"type": "text", "text":
                    bild.get("grund") or "Das Bild ging nicht."}],
                    "is_error": True}
        sicht._senden(art="web_bild", daten=bild["daten"],
                      adresse=bild.get("adresse", ""),
                      titel=bild.get("titel", ""),
                      breite=bild.get("breite", 0),
                      hoehe=bild.get("hoehe", 0))
        if leuchten:
            leuchten("Websuche")
        vermerken(f"web_ansehen: {bild.get('adresse')}")
        kb = max(1, int(bild.get("bytes", 0)) // 1024)
        return {"content": [{"type": "text", "text":
                f"Das Bild von {bild.get('titel') or 'der Seite'} liegt "
                f"auf deinem Bildschirm ({kb} KB)."}]}

    @tool(
        "web_downloads",
        "Sagt, was von den gelesenen Seiten heruntergeladen wurde und wo "
        "es liegt. Für 'wo ist die Datei hin', 'hast du das "
        "runtergeladen'.",
        {"type": "object", "properties": {}},
    )
    async def web_downloads(args):
        dateien = _browser().downloads()
        if not dateien:
            return {"content": [{"type": "text", "text":
                    "Von der Seite wurde nichts heruntergeladen."}]}
        zeilen = [f"{d.get('name')} ({d.get('zustand')}) — {d.get('pfad')}"
                  for d in dateien[-6:]]
        return {"content": [{"type": "text", "text":
                f"{len(dateien)} Datei(en):\n" + "\n".join(zeilen)}]}

    # WEB_ZOOM HAT KEINEN NACHFOLGER, UND ZWAR MIT ABSICHT.
    #
    # Zoom war eine Einstellung fuer ein AUGE. Im Overlay sass der Nutzer
    # vor der Seite und sagte "mach das groesser"; setZoomFactor machte
    # die Schrift groesser, und er konnte lesen.
    #
    # Hier sieht diese Seite niemand. Ein Zoom auf einem unsichtbaren
    # Browser aendert nichts, was irgendwer wahrnehmen koennte -- er
    # aendert nur, wie viel in das gedachte 1280er Fenster passt, und
    # damit hoechstens, welche Elemente die Sichtbarkeitspruefung
    # bestehen. Das ist keine Funktion, das ist eine Nebenwirkung.
    #
    # Ein Werkzeug zu bauen, das "Auf 1,5 gestellt" antwortet, ohne dass
    # sich irgendetwas aendert, waere die schlechteste der drei
    # Moeglichkeiten: Sarvis wuerde etwas behaupten. Also faellt es weg.
    # Wer die Seite groesser sehen will, bekommt sie mit web_ansehen als
    # Bild und kann darin hineinzoomen -- an seinem eigenen Bildschirm,
    # wo Zoom auch hingehoert.
    #
    # Der Eintrag "web_zoom" in config.WERKZEUG_STUFEN bleibt stehen und
    # stoert nicht: Was nicht in dieser Liste zurueckgegeben wird, sieht
    # das Modell nicht.

    return [web_zeigen, web_schliessen, route_zeigen,
            web_lesen, web_elemente, web_klicken, web_tippen,
            web_ansehen, web_downloads]

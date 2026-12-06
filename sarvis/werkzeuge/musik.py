"""Spotify -- suchen, abspielen, wissen was laeuft. Und seit 06.12.2026
(Etappe 8) jede Musik-App am Handy.

DAS HANDY ALS ERSTES ZIEL

musik_laeuft und musik_steuern schauen zuerst aufs Handy (Media Session,
jede App, siehe musik_handy.py): Spielt dort etwas, gilt der Befehl dort.
Sonst geht es wie bisher an Spotify Connect -- ohne verbundenes Handy mit
kann_medien Zeichen fuer Zeichen wie vorher (geprueft gegen die alte
Fassung in einsatz/musik_handy_pruefen.py). Ohne Spotify-Zugang gibt es
nur diese zwei Werkzeuge; abspielen, suchen und Geraete brauchen Spotify.

WARUM ES DIE MEDIENTASTEN NICHT TUN

`musik_am_rechner` drueckt die virtuellen Medientasten am Rechner des
Nutzers. Das reicht fuer Pause und weiter und braucht kein Konto -- das
Signal geht ans Betriebssystem, und wer gerade Ton macht, reagiert.

Was es nicht kann: irgendetwas Bestimmtes abspielen. "Spiel mir das
neue Album von X" braucht jemanden, der weiss, welches Album das ist.
Und "von wem ist das gerade?" braucht jemanden, der die Wiedergabe
sieht. Beides kann nur der Dienst selbst.

SPOTIFY CONNECT IST DER EIGENTLICHE GEWINN

Die API steuert nicht "den Spotify-Client auf diesem Rechner", sondern
das Konto. Damit laesst sich vom Handy aus die Musik am Rechner
starten, vom Rechner aus die Box im Wohnzimmer -- und Sarvis muss dafuer
auf keinem der Geraete laufen. Er sagt dem Dienst, was passieren soll,
und der Dienst sagt es dem Geraet.

Der Preis: Es muss irgendwo ein Geraet WACH sein. Spotify kann keins
aufwecken, das aus ist, und die API antwortet dann mit 404 "kein
aktives Geraet". Das wird hier nicht als Fehler durchgereicht, sondern
als Satz, der sagt, was zu tun ist -- ein Assistent, der "HTTP 404"
sagt, hilft niemandem.

WAS AN ZUGAENGEN NOETIG IST

    SPOTIFY_CLIENT_ID       aus dem Developer-Portal
    SPOTIFY_CLIENT_SECRET   ebenda
    /srv/data/sarvis/spotify_token.json   entsteht bei der Anmeldung

Die Anmeldung laeuft einmal ueber den Browser (siehe netz/spotify.py);
danach haelt sich der Zugang mit dem Auffrischtoken selbst am Leben.

Ohne Client-ID werden diese Werkzeuge gar nicht erst gebaut -- lieber
keine als sechs, die nur "kein Zugang" sagen koennen. Das ist dieselbe
Entscheidung wie bei den Finanz-Werkzeugen.
"""
import asyncio
import json
import time

import httpx
from claude_agent_sdk import tool

from .. import config
from . import musik_handy

API = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"

# Was Sarvis darf. Bewusst nicht mehr: Kein Loeschen von Playlists, kein
# Folgen/Entfolgen, kein Zugriff auf die Bibliothek als Ganzes. Was er
# nicht braucht, soll er auch nicht duerfen -- ein Zugang, der weniger
# kann, ist im Verlustfall weniger wert.
RECHTE = " ".join((
    "user-read-playback-state",
    "user-modify-playback-state",
    "user-read-currently-playing",
    "playlist-read-private",
    "playlist-modify-private",
))

ZEITGRENZE = 15.0


def _token_datei():
    return config.DATEN / "spotify_token.json"


def zugang() -> tuple[str, str] | None:
    """(client_id, client_secret) aus der .env, oder None."""
    werte = config._env_werte()
    kennung = werte.get("SPOTIFY_CLIENT_ID")
    geheim = werte.get("SPOTIFY_CLIENT_SECRET")
    return (kennung, geheim) if kennung and geheim else None


def bereit() -> bool:
    """Zugangsdaten UND eine abgeschlossene Anmeldung."""
    return zugang() is not None and _token_datei().exists()


def _token_laden() -> dict:
    try:
        with _token_datei().open(encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _token_sichern(d: dict) -> None:
    datei = _token_datei()
    datei.parent.mkdir(parents=True, exist_ok=True)
    neben = datei.with_suffix(".json.neu")
    with neben.open("w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    neben.chmod(0o600)
    neben.replace(datei)


def _frisches_token() -> str | None:
    """Ein gueltiges Zugriffstoken -- notfalls neu geholt.

    Spotify-Zugriffstoken gelten eine Stunde. Das Auffrischtoken bleibt
    dabei gueltig und wird NICHT ersetzt (anders als bei manchen anderen
    Diensten) -- deshalb ist hier auch kein Kopier-Problem moeglich wie
    bei der Claude-Anmeldung.
    """
    d = _token_laden()
    if not d:
        return None
    if d.get("laeuft_ab", 0) > time.time() + 60:
        return d.get("access_token")

    paar = zugang()
    auffrischen = d.get("refresh_token")
    if not paar or not auffrischen:
        return None
    kennung, geheim = paar
    try:
        with httpx.Client(timeout=ZEITGRENZE) as c:
            a = c.post(TOKEN_URL, data={
                "grant_type": "refresh_token",
                "refresh_token": auffrischen,
                "client_id": kennung,
                "client_secret": geheim,
            })
        if a.status_code != 200:
            return None
        neu = a.json()
    except httpx.HTTPError:
        return None
    d["access_token"] = neu.get("access_token")
    d["laeuft_ab"] = time.time() + int(neu.get("expires_in") or 3600)
    # Spotify schickt ein neues Auffrischtoken nur manchmal mit.
    if neu.get("refresh_token"):
        d["refresh_token"] = neu["refresh_token"]
    _token_sichern(d)
    return d["access_token"]


def _rufen(methode: str, weg: str, **args) -> tuple[int, dict]:
    """Ein API-Aufruf. (status, inhalt) -- inhalt notfalls leer."""
    token = _frisches_token()
    if not token:
        return 401, {}
    kopf = {"Authorization": f"Bearer {token}"}
    try:
        with httpx.Client(timeout=ZEITGRENZE) as c:
            a = c.request(methode, f"{API}{weg}", headers=kopf, **args)
        if a.status_code >= 400:
            # Warum das in die Konsole geht und nicht nur in die Antwort:
            # Am Morgen des 03.09. meldete Sarvis zweimal "das ging
            # nicht", waehrend die Musik tat, was sie sollte. Im
            # Protokoll stand nur sein Satz -- welchen Code Spotify
            # geschickt hatte, war nicht mehr feststellbar. Eine Zeile
            # hier haette die halbe Suche erspart.
            grund = ""
            try:
                grund = str((a.json().get("error") or {}).get("message", ""))
            except ValueError:
                pass
            print(f"  (Spotify {methode} {weg}: {a.status_code}"
                  + (f" — {grund}" if grund else "") + ")")
        if a.status_code == 204 or not a.content:
            return a.status_code, {}
        return a.status_code, a.json()
    except (httpx.HTTPError, ValueError) as e:
        print(f"  (Spotify {methode} {weg}: {type(e).__name__} — {e})")
        return 0, {}


def _kein_geraet() -> dict:
    """Der haeufigste Fehlschlag, als Satz statt als Zahl.

    Spotify kann kein Geraet aufwecken, das aus ist. Wer "404" liest,
    sucht den Fehler bei Sarvis; wer diesen Satz hoert, macht Spotify
    auf und es geht.
    """
    return {"content": [{"type": "text", "text":
            "Es läuft gerade auf keinem Gerät Spotify. Mach es "
            "irgendwo auf — auf dem Rechner, dem Handy oder einer Box —, "
            "dann kann ich dort abspielen."}], "is_error": True}


# WARUM HIER NACHGESEHEN WIRD, STATT DEM STATUSCODE ZU GLAUBEN
#
# Gemessen am Morgen des 03.09.: "Mach die Musik aus" hat die Musik
# ausgemacht -- Sarvis meldete "das ging nicht". Beim Wiedereinschalten
# dasselbe umgekehrt: "Spotify meldet einen Fehler", waehrend die Musik
# schon lief. Sascha musste ihm sagen, dass es geklappt hatte.
#
# Spotify ist mit Fehlercodes grosszuegig. Ein Geraet, das ueber Connect
# nicht sauber als "aktiv" gemeldet ist, fuehrt den Befehl trotzdem aus
# und antwortet mit 404 oder 403. Wer dem Code glaubt, sagt das Gegenteil
# dessen, was der Nutzer gerade hoert -- und das ist der teuerste Fehler,
# den ein Assistent machen kann: Er widerspricht der Wirklichkeit im Raum.
#
# Deshalb: Bei jeder Fehlermeldung wird EINMAL nachgesehen, wie es
# wirklich steht. Der Zustand entscheidet, nicht die Zahl.
_ZIELZUSTAND = {
    "pause":           ("is_playing", False),
    "weiter":          ("is_playing", True),
    "zufall_an":       ("shuffle_state", True),
    "zufall_aus":      ("shuffle_state", False),
    "wiederholen_an":  ("repeat_state", ("context", "track")),
    "wiederholen_aus": ("repeat_state", ("off",)),
}


async def _hat_gewirkt(was: str) -> bool | None:
    """Ist trotz Fehlermeldung passiert, was passieren sollte?

    True/False, oder None wenn es sich nicht feststellen laesst -- etwa
    bei "naechster Titel", wo ohne den Zustand von vorher kein Vergleich
    moeglich ist. None heisst: bei der ehrlichen Fehlermeldung bleiben.
    """
    ziel = _ZIELZUSTAND.get(was)
    if ziel is None:
        return None
    feld, soll = ziel
    # Spotify braucht einen Moment, bis der neue Zustand ueberall steht.
    # Ohne diese Pause liest man den alten und meldet einen Fehlschlag,
    # der gerade dabei ist, keiner zu sein.
    await asyncio.sleep(0.6)
    stand, d = _rufen("GET", "/me/player")
    if stand != 200 or not d:
        return None
    ist = d.get(feld)
    if ist is None:
        return None
    return (ist in soll) if isinstance(soll, tuple) else (bool(ist) is soll)


def _dauer(ms) -> str:
    try:
        s = int(ms) // 1000
        return f"{s // 60}:{s % 60:02d}"
    except (TypeError, ValueError):
        return ""


def _titelzeile(t: dict) -> str:
    wer = ", ".join(k.get("name", "") for k in (t.get("artists") or []))
    return f"{t.get('name', '?')} von {wer}" if wer else t.get("name", "?")


def _text(t: str) -> dict:
    return {"content": [{"type": "text", "text": t}]}


def _fehler(t: str) -> dict:
    return {"content": [{"type": "text", "text": t}], "is_error": True}


async def _spotify_laeuft() -> dict:
    """Der Spotify-Weg von musik_laeuft -- unveraendert seit 09/2026."""
    stand, d = _rufen("GET", "/me/player")
    if stand == 204 or not d:
        return {"content": [{"type": "text", "text":
                "Gerade läuft nichts."}]}
    if stand != 200:
        return _kein_geraet() if stand == 404 else {
            "content": [{"type": "text", "text":
                         "Spotify antwortet nicht."}], "is_error": True}
    t = d.get("item") or {}
    geraet = (d.get("device") or {}).get("name", "?")
    wo = _dauer(d.get("progress_ms"))
    ganz = _dauer(t.get("duration_ms"))
    laeuft = "läuft" if d.get("is_playing") else "pausiert"
    album = (t.get("album") or {}).get("name", "")
    return {"content": [{"type": "text", "text":
            f"{_titelzeile(t)}"
            + (f", vom Album {album}" if album else "")
            + f". {laeuft} auf {geraet}"
            + (f", bei {wo} von {ganz}" if wo and ganz else "") + "."}]}


async def _spotify_steuern(was: str, sekunden=None) -> dict:
    """Der Spotify-Weg von musik_steuern -- unveraendert seit 09/2026,
    plus spulen (06.12.2026)."""
    if was == "spulen":
        # Spotify kennt nur absolute Positionen: jetzt + Sekunden.
        stand, d = _rufen("GET", "/me/player")
        if stand != 200 or not d:
            return _kein_geraet()
        ziel = max(0, int(d.get("progress_ms") or 0) + int(sekunden or 0) * 1000)
        ganz = (d.get("item") or {}).get("duration_ms")
        if ganz:
            ziel = min(ziel, int(ganz) - 1000)
        stand, _ = _rufen("PUT", "/me/player/seek", params={"position_ms": ziel})
        if stand not in (200, 202, 204):
            return _kein_geraet() if stand == 404 else {
                "content": [{"type": "text", "text": "Ging nicht."}], "is_error": True}
        return {"content": [{"type": "text", "text":
                f"Gespult, jetzt bei {_dauer(ziel)}"
                + (f" von {_dauer(ganz)}" if ganz else "") + "."}]}

    if was in ("lauter", "leiser"):
        stand, d = _rufen("GET", "/me/player")
        jetzt = ((d.get("device") or {}).get("volume_percent")
                 if d else None)
        if jetzt is None:
            return _kein_geraet()
        neu = max(0, min(100, jetzt + (15 if was == "lauter" else -15)))
        stand, _ = _rufen("PUT", "/me/player/volume",
                          params={"volume_percent": neu})
        return {"content": [{"type": "text", "text":
                f"Lautstärke auf {neu} Prozent."}]}

    weg, methode = {
        "pause":            ("/me/player/pause", "PUT"),
        "weiter":           ("/me/player/play", "PUT"),
        "naechster":        ("/me/player/next", "POST"),
        "vorheriger":       ("/me/player/previous", "POST"),
        "zufall_an":        ("/me/player/shuffle?state=true", "PUT"),
        "zufall_aus":       ("/me/player/shuffle?state=false", "PUT"),
        "wiederholen_an":   ("/me/player/repeat?state=context", "PUT"),
        "wiederholen_aus":  ("/me/player/repeat?state=off", "PUT"),
    }.get(was, (None, None))
    if weg is None:
        return {"content": [{"type": "text", "text":
                f"{was} kenne ich nicht."}], "is_error": True}

    stand, _ = _rufen(methode, weg)
    if stand not in (200, 202, 204):
        if await _hat_gewirkt(was):
            return {"content": [{"type": "text", "text": "Erledigt."}]}
        if stand == 404:
            return _kein_geraet()
        return {"content": [{"type": "text", "text":
                "Ging nicht."}], "is_error": True}
    return {"content": [{"type": "text", "text": "Erledigt."}]}


def werkzeuge(protokoll, leuchten=None):

    def vermerken(was: str) -> None:
        if protokoll is not None:
            protokoll.merken(was)

    def leuchte() -> None:
        if leuchten:
            leuchten("Musik")

    # --- Was läuft ------------------------------------------------------

    @tool(
        "musik_laeuft",
        "Was gerade läuft: Titel, Interpret, Album, wie weit, in welcher "
        "App und wo. Schaut zuerst aufs Handy (jede App: YouTube Music, "
        "Spotify, Podcasts, Hörbücher …), sonst auf Spotify auf allen "
        "Geräten. Auch nützlich, um zu prüfen, ob überhaupt irgendwo "
        "etwas spielt. wo='handy' oder 'spotify' nur, wenn Sascha das "
        "ausdrücklich sagt.",
        {"type": "object", "properties": {
            "wo": {"type": "string", "enum": ["automatisch", "handy", "spotify"],
                   "description": "Vorgabe automatisch."},
        }},
    )
    async def musik_laeuft(args):
        leuchte()
        wo = (args or {}).get("wo") or "automatisch"
        pausiert_am_handy = None
        if wo != "spotify":
            erg, h_stand, o = await musik_handy.stand_holen()
            if erg == "ok" and musik_handy.laeuft(h_stand):
                return _text(musik_handy.laeuft_text(h_stand, o))
            if erg == "ok" and h_stand:
                pausiert_am_handy = musik_handy.laeuft_text(h_stand, o)
            if wo == "handy":
                if erg == "kein_geraet":
                    return _fehler("Gerade ist kein Handy verbunden, auf dem ich "
                                   "nachsehen kann.")
                if erg == "keine_antwort":
                    return _fehler("Das Handy hat nicht geantwortet.")
                if erg in ("aus", "freigabe_fehlt", "kann_nicht", "fehler"):
                    return _fehler(musik_handy.hindernis_text({"ergebnis": erg}))
                return _text(pausiert_am_handy or "Am Handy läuft gerade nichts.")
        if not bereit():
            return _text(pausiert_am_handy or "Gerade läuft nichts.")
        ergebnis = await _spotify_laeuft()
        if pausiert_am_handy:
            sp = ergebnis["content"][0]["text"]
            if ergebnis.get("is_error") or sp == "Gerade läuft nichts.":
                return _text(pausiert_am_handy)
        return ergebnis

    # --- Abspielen ------------------------------------------------------

    @tool(
        "musik_abspielen",
        "Etwas Bestimmtes auf Spotify abspielen. Sag, was gesucht werden "
        "soll — ein Titel, ein Album, ein Interpret oder eine Playlist. "
        "Ohne Suchbegriff wird die pausierte Wiedergabe fortgesetzt.",
        {
            "type": "object",
            "properties": {
                "was": {"type": "string",
                        "description": "z.B. 'Bohemian Rhapsody', "
                                       "'Album Random Access Memories', "
                                       "'Playlist Entspannen'"},
                "art": {"type": "string",
                        "enum": ["titel", "album", "interpret", "playlist"],
                        "description": "Was gesucht werden soll. Ohne "
                                       "Angabe: Titel."},
                "geraet": {"type": "string",
                           "description": "Optional: Name des Geräts, "
                                          "z.B. 'Wohnzimmer'"},
            },
        },
    )
    async def musik_abspielen(args):
        was = (args.get("was") or "").strip()
        leuchte()

        ziel_id = None
        if args.get("geraet"):
            stand, d = _rufen("GET", "/me/player/devices")
            gesucht = args["geraet"].strip().lower()
            for g in (d.get("devices") or []):
                if gesucht in (g.get("name") or "").lower():
                    ziel_id = g.get("id")
                    break
            if ziel_id is None:
                namen = ", ".join(g.get("name", "?")
                                  for g in (d.get("devices") or []))
                return {"content": [{"type": "text", "text":
                        f"Ein Gerät namens {args['geraet']} finde ich nicht."
                        + (f" Da sind: {namen}." if namen
                           else " Es ist gerade gar keines wach.")}],
                        "is_error": True}

        weg = "/me/player/play" + (f"?device_id={ziel_id}" if ziel_id else "")

        if not was:
            stand, _ = _rufen("PUT", weg)
            if stand not in (200, 202, 204):
                if not await _hat_gewirkt("weiter"):
                    return (_kein_geraet() if stand == 404 else
                            {"content": [{"type": "text", "text":
                             "Das Fortsetzen ging nicht."}],
                             "is_error": True})
            return {"content": [{"type": "text", "text": "Läuft wieder."}]}

        sorte = {"titel": "track", "album": "album",
                 "interpret": "artist", "playlist": "playlist"}.get(
                     args.get("art") or "titel", "track")
        stand, d = _rufen("GET", "/search",
                          params={"q": was, "type": sorte, "limit": 1})
        treffer = ((d.get(sorte + "s") or {}).get("items") or [])
        if not treffer:
            return {"content": [{"type": "text", "text":
                    f"Zu {was} finde ich nichts."}], "is_error": True}
        erster = treffer[0]

        # Ein einzelner Titel geht als "uris", alles andere als
        # "context_uri" -- Spotify unterscheidet das, und mit dem
        # falschen Feld passiert schlicht nichts.
        koerper = ({"uris": [erster["uri"]]} if sorte == "track"
                   else {"context_uri": erster["uri"]})
        stand, _ = _rufen("PUT", weg, json=koerper)
        if stand == 404:
            return _kein_geraet()
        if stand not in (200, 202, 204):
            return {"content": [{"type": "text", "text":
                    "Das Abspielen ging nicht. Braucht Spotify Premium?"}],
                    "is_error": True}

        name = (_titelzeile(erster) if sorte == "track"
                else erster.get("name", was))
        vermerken(f"musik_abspielen: {name}")
        return {"content": [{"type": "text", "text":
                f"Läuft: {name}"
                + (f" auf {args['geraet']}" if args.get("geraet") else "")
                + "."}]}

    # --- Steuern --------------------------------------------------------

    @tool(
        "musik_steuern",
        "Die laufende Wiedergabe steuern: pausieren, fortsetzen, nächster "
        "oder vorheriger Titel, spulen, Lautstärke, Zufall, Wiederholen. "
        "Wirkt automatisch dort, wo gerade etwas spielt: zuerst am Handy "
        "(jede App – YouTube Music, Spotify, Podcasts, Hörbücher …), sonst "
        "über Spotify auf dem Gerät, wo Spotify läuft. 'weiter' heißt "
        "fortsetzen (nicht nächster Titel). Zufall und Wiederholen gibt es "
        "nur bei Spotify. Für Ton im Browser am PC ist musik_am_rechner da.",
        {
            "type": "object",
            "properties": {
                "was": {"type": "string",
                        "enum": ["pause", "weiter", "naechster", "vorheriger",
                                 "spulen", "lauter", "leiser", "zufall_an",
                                 "zufall_aus", "wiederholen_an",
                                 "wiederholen_aus"]},
                "sekunden": {"type": "integer",
                             "description": "Nur bei spulen: vor (positiv) oder "
                                            "zurück (negativ), z. B. 30 oder -15."},
                "wo": {"type": "string", "enum": ["automatisch", "handy", "spotify"],
                       "description": "Vorgabe automatisch. handy/spotify nur, wenn "
                                      "Sascha das ausdrücklich sagt."},
                "app": {"type": "string",
                        "description": "Optional, nur am Handy: welche App gemeint "
                                       "ist, wenn Sascha sie nennt, z. B. 'Audible'."},
            },
            "required": ["was"],
        },
    )
    async def musik_steuern(args):
        was = args.get("was") or ""
        wo = args.get("wo") or "automatisch"
        leuchte()
        felder: dict = {}
        if was == "spulen":
            try:
                sek = int(args.get("sekunden"))
            except (TypeError, ValueError):
                return _fehler("Zum Spulen brauche ich Sekunden, z. B. 30 oder -15.")
            if sek == 0 or abs(sek) > musik_handy.SPULEN_MAX_S:
                return _fehler("Spulen geht zwischen einer Sekunde und einer Stunde.")
            felder["sekunden"] = sek
        app = (args.get("app") or "").strip()

        am_handy_nichts = False
        hinweis = ""
        if wo != "spotify" and was in musik_handy.AUS_STEUERN:
            befehl = musik_handy.AUS_STEUERN[was]
            # Automatisch: nur ausfuehren, wenn am Handy wirklich etwas
            # spielt -- sonst ist das "Pause" fuer Spotify am PC gedacht.
            # Fortsetzen trifft dagegen das zuletzt Pausierte am Handy.
            if wo == "automatisch" and befehl != "abspielen":
                felder["nur_wenn_laeuft"] = True
            if app:
                felder["app"] = app[:60]
            inhalt, o = await musik_handy.schicken(befehl, **dict(felder))
            if o is not None:
                if inhalt is None:
                    return _fehler("Das Handy hat nicht geantwortet "
                                   f"({int(musik_handy.ANTWORT_S)} Sekunden) – ich weiß "
                                   "nicht, ob es geklappt hat.")
                erg = str(inhalt.get("ergebnis") or "")
                if erg == "ok":
                    return _text(musik_handy.ergebnis_text(
                        befehl, felder, musik_handy._sauber(inhalt.get("stand")), o))
                if erg in ("laeuft_nicht", "keine_wiedergabe"):
                    am_handy_nichts = True
                    if wo == "handy" or app:
                        return _fehler(("In {} läuft am Handy gerade nichts.".format(app))
                                       if app else "Am Handy läuft gerade nichts.")
                elif erg == "kann_nicht" or wo == "handy":
                    return _fehler(musik_handy.hindernis_text(inhalt))
                else:
                    # aus / freigabe_fehlt / fehler: das Handy faellt aus,
                    # Spotify darf es versuchen. Ob es dort klappt, sagt
                    # der Spotify-Weg; der Hinweis kommt dazu.
                    hinweis = musik_handy.hindernis_text(inhalt)
            elif wo == "handy":
                return _fehler("Gerade ist kein Handy verbunden, das Musik steuern kann.")
        elif wo == "handy":
            return _fehler("Zufall und Wiederholen gehen am Handy nicht, nur bei Spotify.")

        if not bereit():
            if am_handy_nichts:
                return _text("Gerade läuft nichts, das ich anhalten oder weiterschalten kann.")
            return _fehler(hinweis or "Gerade ist weder ein Handy verbunden, das Musik "
                           "steuern kann, noch Spotify eingerichtet.")
        ergebnis = await _spotify_steuern(was, felder.get("sekunden"))
        if am_handy_nichts and ergebnis.get("is_error") and \
                ergebnis["content"][0]["text"] == _kein_geraet()["content"][0]["text"]:
            return _text("Gerade läuft nichts – am Handy nicht und auf Spotify auch nicht.")
        if hinweis:
            ergebnis["content"][0]["text"] += " " + hinweis
        return ergebnis

    # --- Geräte ---------------------------------------------------------

    @tool(
        "musik_geraete",
        "Welche Spotify-Geräte gerade wach sind und auf welchem die "
        "Wiedergabe läuft.",
        {"type": "object", "properties": {}},
    )
    async def musik_geraete(args):
        stand, d = _rufen("GET", "/me/player/devices")
        leuchte()
        geraete = d.get("devices") or []
        if not geraete:
            return {"content": [{"type": "text", "text":
                    "Es ist gerade kein Gerät wach."}]}
        zeilen = []
        for g in geraete:
            zeilen.append(g.get("name", "?")
                          + (" (aktiv)" if g.get("is_active") else ""))
        return {"content": [{"type": "text", "text":
                "Wach sind: " + ", ".join(zeilen) + "."}]}

    # --- Suchen ohne abzuspielen ---------------------------------------

    @tool(
        "musik_suchen",
        "Auf Spotify suchen, ohne etwas abzuspielen. Für Fragen wie "
        "'auf welchem Album ist das?' oder wenn mehrere Treffer zur "
        "Auswahl stehen sollen.",
        {
            "type": "object",
            "properties": {
                "was": {"type": "string"},
                "art": {"type": "string",
                        "enum": ["titel", "album", "interpret", "playlist"]},
                "anzahl": {"type": "integer",
                           "description": "Höchstens 10, Vorgabe 5"},
            },
            "required": ["was"],
        },
    )
    async def musik_suchen(args):
        sorte = {"titel": "track", "album": "album", "interpret": "artist",
                 "playlist": "playlist"}.get(args.get("art") or "titel",
                                             "track")
        wie_viele = max(1, min(10, int(args.get("anzahl") or 5)))
        stand, d = _rufen("GET", "/search",
                          params={"q": args.get("was") or "", "type": sorte,
                                  "limit": wie_viele})
        leuchte()
        treffer = ((d.get(sorte + "s") or {}).get("items") or [])
        if not treffer:
            return {"content": [{"type": "text", "text": "Nichts gefunden."}]}
        zeilen = []
        for t in treffer:
            if sorte == "track":
                album = (t.get("album") or {}).get("name", "")
                zeilen.append(_titelzeile(t)
                              + (f" (Album {album})" if album else ""))
            elif sorte == "album":
                wer = ", ".join(k.get("name", "")
                                for k in (t.get("artists") or []))
                zeilen.append(f"{t.get('name')} von {wer}")
            else:
                zeilen.append(t.get("name", "?"))
        return {"content": [{"type": "text", "text": "; ".join(zeilen) + "."}]}

    if not bereit():
        # Ohne Spotify-Zugang: nur die zwei, die auch das Handy bedienen.
        return [musik_laeuft, musik_steuern]
    return [musik_laeuft, musik_abspielen, musik_steuern, musik_geraete,
            musik_suchen]

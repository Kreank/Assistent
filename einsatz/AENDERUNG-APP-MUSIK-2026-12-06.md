# Änderung Server → App: Musik am Handy – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 20:05.**

**Stand: Server gebaut und getestet (Branch `etappe-musik`), noch NICHT live.** Sobald der Server
eingespielt ist, kommt hier ein Nachtrag. Bis dahin schickt der laufende Server kein
`medien_befehl` und ignoriert `medien_stand` (unbekannte Art, wird still übergangen).
Fahrplan: Etappe 8 in `FAHRPLAN-FUNKTIONEN-2026-12-06.md`. Server-Teil:
`sarvis/werkzeuge/musik_handy.py` + `sarvis/werkzeuge/musik.py`, Prüfung
`einsatz/musik_handy_pruefen.py` (37/37).

## Worum es geht

Sascha sagt „Pause“, „weiter“, „nächstes Lied“, „zurück“, „spul 30 Sekunden vor“, „lauter“,
„was läuft gerade?“ – und das wirkt auf **jede** Musik-, Podcast- oder Hörbuch-App am Handy
(YouTube Music, Spotify, Pocket Casts, Audible, ARD Audiothek …). Die App bekommt die laufende
Wiedergabe über die **Media Session**; den Zugriff darauf gibt es über den
**Benachrichtigungszugriff aus Etappe 5**. Der Listener ist schon so gebaut, dass Medien als
zweiter „Verbraucher“ dazukommen (siehe `AENDERUNG-APP-MITTEILUNGEN-2026-12-06.md`, Abschnitt 1).

**Wohin ein Befehl geht, entscheidet der Server:** Spielt am Handy etwas, gilt „Pause“ dort.
Spielt am Handy nichts, geht der Befehl wie bisher an Spotify (Connect, z. B. Musik am PC oder
auf der Box). Die App muss dafür nur ehrlich sagen, ob bei ihr gerade etwas läuft.

Alles wirkt nur am eigenen Handy und ist sofort zu hören. Sarvis fragt vorher **nicht** nach.

## Berechtigung – erst bei der ersten Nutzung

| Was | Berechtigung | Wann fragen |
|---|---|---|
| Wiedergabe sehen und steuern | Benachrichtigungszugriff (`BIND_NOTIFICATION_LISTENER_SERVICE`) – **derselbe** wie für Mitteilungen | beim ersten Medienbefehl, falls er fehlt |

`MediaSessionManager.getActiveSessions(ComponentName des Listeners)` geht nur, solange der Listener
in der Systemeinstellung „Gerätezugriff auf Benachrichtigungen“ freigegeben ist. Ist er schon
freigegeben (weil Mitteilungen an sind), fragt die App nichts.

**Fehlt der Zugriff**, antwortet die App sofort `ergebnis: "freigabe_fehlt"` (siehe Antworten) und
zeigt **beim ersten Mal** den Hinweis mit „Einstellung öffnen“:

> „Damit Sarvis deine Musik anhalten und weiterschalten kann, braucht die App Zugriff auf deine
> Benachrichtigungen – darüber sieht sie, was in anderen Apps spielt. Mitteilungen werden dafür
> nicht weitergegeben.“

darunter klein wie bei Mitteilungen: „Android zeigt gleich eine deutliche Warnung. Du kannst den
Zugriff jederzeit wieder ausschalten.“ Sprung wie in Etappe 5
(`ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS` mit eigener `ComponentName`, sonst
`ACTION_NOTIFICATION_LISTENER_SETTINGS`), dann `gefragt: true` in der Antwort. Hat Sascha den
Hinweis schon einmal weggeklickt: nicht erneut zeigen, `freigabe_fehlt` ohne `gefragt`.

**Wichtig:** Der Zugriff für Musik heißt **nicht**, dass Mitteilungen eingeliefert werden. Ist der
Schalter „Mitteilungen an Sarvis“ aus, bleibt der Listener gebunden, aber der
Mitteilungs-Verbraucher liefert nichts. Umgekehrt dasselbe.

## Einstellungen → neuer Abschnitt „Musik steuern“

| Schalter | Vorgabe | Wirkung |
|---|---|---|
| Musik steuern | **an** | Medienbefehle ausführen. Aus → Antwort `ergebnis: "aus"` |
| Laufenden Titel melden | **an** | `medien_stand` von sich aus schicken (siehe unten). Aus → nichts schicken; Sarvis fragt dann bei „was läuft?“ nach |

Darunter der Stand des Zugriffs: „Zugriff auf Benachrichtigungen: erteilt“ bzw. „fehlt – antippen“.
Darstellung im Hausstil wie die anderen Abschnitte (keine Standardliste).

## Anmeldung am Draht

In `kann` kommt **`kann_medien`** dazu – **immer, wenn der Schalter „Musik steuern“ an ist**, auch
wenn der Zugriff noch fehlt (sonst käme der erste Befehl nie an und die App könnte nie fragen).
Schalter aus → `kann_medien` nicht melden (dann gehen Befehle gar nicht erst ans Handy, und
Spotify übernimmt). Ändert sich der Schalter, verbindet die App neu.

```json
{ "schluessel": "…", "kann": ["kann_ort", "kann_handy", "handy:lautstaerke", "kann_mitteilungen",
  "kann_medien"] }
```

**Welches Gerät:** das, über das Sascha gerade spricht, wenn es `kann_medien` meldet. Spricht er
am PC, geht der Befehl an das verbundene Handy mit `kann_medien`; Sarvis sagt dann „am Gerät
‚…‘“ dazu.

## 1. Welche Session gemeint ist

`getActiveSessions(...)` liefert die Sessions nach Vorrang (zuletzt aktive zuerst). Die App wählt:

1. Ist `app` im Befehl gesetzt: nur Sessions, deren Paketname oder App-Name (Label) `app`
   enthält (Groß-/Kleinschreibung egal). Keine passende → `keine_wiedergabe`.
2. Die erste Session mit `PlaybackState.STATE_PLAYING` oder `STATE_BUFFERING` → **„läuft“**.
3. Sonst die erste Session überhaupt (pausiert/gestoppt) → **„läuft nicht“**.
4. Keine Session → `keine_wiedergabe`.

**Ausnehmen:** die eigene Session der Sarvis-App (`de.techartist.sarvis`, z. B. Radio oder
Sprachausgabe) – die steuert der Server selbst.

**Achtung, Sarvis' eigener Audiofokus:** Während Sarvis zuhört oder spricht, nimmt die App den
Audiofokus, und viele Musik-Apps pausieren dann von selbst. Kommt in diesem Moment „Pause“, wäre
die Musik scheinbar schon pausiert – der Befehl ginge an Spotify, und nach Sarvis' Antwort liefe
die Musik am Handy weiter. Deshalb:

- Merke dir beim Anfordern des Audiofokus, welche Session gerade **spielte**.
- Bis **5 Sekunden nach** dem Zurückgeben des Fokus gilt diese Session als **„läuft“** (auch
  wenn ihr `PlaybackState` gerade pausiert ist). Im `stand` dann `zustand: "laeuft"` und
  `unterbrochen: true`.
- „Pause“ auf so eine Session: `transportControls.pause()` ganz normal aufrufen. Die Musik-Apps
  merken sich das und setzen nach Fokus-Rückgabe **nicht** fort (geprüft bei ExoPlayer-basierten
  Apps; bitte am echten Gerät mit YouTube Music und Spotify gegenprüfen).
- Nach „weiter“, „nächster“ usw. setzt die App die Wiedergabe nach Sarvis' Antwort fort, wie es
  der Fokus ohnehin tut.

## 2. Nachricht Server → App: `medien_befehl`

```json
{ "art": "medien_befehl", "nummer": "a1b2c3d4e5f6", "befehl": "pause",
  "gesendet": 1796620000, "nur_wenn_laeuft": true }
```

| Feld | Bedeutung |
|---|---|
| `befehl` | einer aus der Tabelle unten |
| `gesendet` | Unix-Sekunden. Kommt der Befehl **mehr als 30 s** später an (Funkloch): nicht ausführen, nicht antworten – der Server hat nach 5 s aufgegeben und Sascha gesagt, dass er nicht weiß, ob es geklappt hat |
| `nur_wenn_laeuft` | `true`: nur ausführen, wenn die gewählte Session **läuft** (Regel 1.2, inkl. Audiofokus-Regel). Läuft nichts → **nichts tun** und `ergebnis: "laeuft_nicht"` (mit `stand` der pausierten Session, falls es eine gibt). Fehlt das Feld: auf die gewählte Session wirken, auch wenn sie pausiert ist |
| `versatz_s` | nur bei `spulen`: Sekunden vor (positiv) oder zurück (negativ), höchstens ±3600 |
| `app` | optional: nur diese App (Regel 1.1), z. B. `"Audible"` |

Unbekannte Felder ignorieren, unbekannte `befehl`-Werte mit `kann_nicht` beantworten.

### Die Befehle

| `befehl` | Ausführen (über `MediaController.getTransportControls()`) |
|---|---|
| `stand` | nichts tun, nur `stand` melden |
| `abspielen` | `play()` – setzt die gewählte (meist pausierte) Session fort |
| `pause` | `pause()` |
| `naechster` | `skipToNext()`. Fehlt `ACTION_SKIP_TO_NEXT` in `PlaybackState.actions` → `kann_nicht`, `grund: "diese App lässt das Überspringen nicht zu"` |
| `vorheriger` | `skipToPrevious()`, sonst wie oben |
| `spulen` | `seekTo(max(0, aktuelle Position + versatz_s·1000))`, bei bekannter Dauer höchstens bis 1 s vor Ende. Fehlt `ACTION_SEEK_TO` → `kann_nicht`, `grund: "diese App lässt das Spulen nicht zu"`. Aktuelle Position: `position + (elapsedRealtime − lastPositionUpdateTime) · playbackSpeed` |
| `lauter` / `leiser` | `MediaController.adjustVolume(ADJUST_RAISE/LOWER, FLAG_SHOW_UI)` **zweimal** (wie bei „Handy steuern“). So wirkt es auch, wenn die Session auf einer Box oder einem Chromecast spielt (`PlaybackInfo.playbackType == REMOTE`) |

Nach einem Befehl **bis zu 1 Sekunde** auf den neuen Stand warten (`MediaController.Callback`:
`onPlaybackStateChanged` / `onMetadataChanged`), dann antworten. Bei `naechster`/`vorheriger`
ist der neue Titel das, was Sarvis vorliest („Jetzt läuft …“). Kommt in der Sekunde nichts:
trotzdem `ok` mit dem Stand, der gerade da ist.

## 3. Antwort App → Server

Über den gewohnten Weg, **sofort** (Server wartet 5 s):

```json
{ "art": "antwort", "nummer": "a1b2c3d4e5f6",
  "inhalt": { "ergebnis": "ok", "stand": { … } } }
```

| `ergebnis` | wann | was Sarvis sagt |
|---|---|---|
| `ok` | ausgeführt (bzw. bei `stand`: gelesen) | z. B. „Pausiert: ‚Teardrop‘ von Massive Attack (in YouTube Music am Handy).“ |
| `laeuft_nicht` | `nur_wenn_laeuft` und nichts spielt | nichts – der Server versucht es bei Spotify |
| `keine_wiedergabe` | keine (passende) Session | wie `laeuft_nicht`; bei `app` „In Audible läuft am Handy gerade nichts.“ |
| `freigabe_fehlt` | Benachrichtigungszugriff fehlt (`SecurityException` bei `getActiveSessions`); `gefragt: true`, wenn die App gerade den Hinweis gezeigt hat | Spotify wird versucht, dazu der Hinweis auf den fehlenden Zugriff |
| `aus` | Schalter „Musik steuern“ aus (falls doch ein Befehl kommt) | Spotify wird versucht; bei „am Handy“ „In der App ist ‚Musik steuern‘ ausgeschaltet.“ |
| `kann_nicht` | die Musik-App bietet die Aktion nicht an | „Die App am Handy kann das nicht: …“ – `grund` ist **ein kurzer deutscher Satz**, wird so vorgelesen |
| `fehler` | alles andere | „Am Handy hat es nicht geklappt: …“ – `grund` in Klartext, keine Ausnahmetexte |

### `stand` – nur Felder, die die App wirklich kennt, alle optional

```json
{ "app": "com.google.android.apps.youtube.music", "app_name": "YouTube Music",
  "zustand": "laeuft", "titel": "Teardrop", "interpret": "Massive Attack", "album": "Mezzanine",
  "dauer_ms": 330000, "position_ms": 61000, "position_zeit": 1796620000123, "tempo": 1.0,
  "lautstaerke_prozent": 40, "fern": false, "ausgabe": "", "unterbrochen": false }
```

| Feld | woher |
|---|---|
| `app`, `app_name` | `MediaController.packageName`, Label über den `PackageManager` |
| `zustand` | `laeuft` (PLAYING) · `puffert` (BUFFERING, CONNECTING) · `pausiert` (PAUSED) · `gestoppt` (STOPPED, NONE, ERROR) – plus Audiofokus-Regel aus Abschnitt 1 |
| `titel`, `interpret`, `album` | `MediaMetadata`: `METADATA_KEY_TITLE` (sonst `DISPLAY_TITLE`), `ARTIST` (sonst `ALBUM_ARTIST`, `DISPLAY_SUBTITLE`), `ALBUM`. Bei Podcasts steht oft der Sendungsname im Album – so lassen |
| `dauer_ms` | `METADATA_KEY_DURATION`, nur wenn > 0 (Livestreams: weglassen) |
| `position_ms`, `position_zeit` | Position wie beim Spulen berechnet und **die Wanduhrzeit in Millisekunden** (`System.currentTimeMillis()`), zu der diese Position galt. Der Server rechnet damit selbst weiter |
| `tempo` | `PlaybackState.playbackSpeed` (Hörbücher 1,5 …) |
| `lautstaerke_prozent` | `PlaybackInfo.currentVolume / maxVolume · 100`, gerundet |
| `fern`, `ausgabe` | `playbackType == REMOTE`; `ausgabe` = Name des Ausgabegeräts, wenn bekannt (`MediaRouter2`/Cast) |
| `unterbrochen` | `true`, wenn die Session nur wegen Sarvis' Audiofokus pausiert ist |

**Keine** Bilder (Cover), keine Warteschlange, keine Liste anderer Sessions.

## 4. Von sich aus: `medien_stand` (Schalter „Laufenden Titel melden“)

Damit „was läuft gerade?“ ohne Rundweg geht, meldet die App den Stand der **gewählten Session**
(Regel 1.2/1.3), sobald sich **Titel oder Zustand** ändern:

```json
{ "art": "medien_stand", "stand": { … wie oben … } }
{ "art": "medien_stand", "stand": null }
```

- Auslöser: `MediaSessionManager.OnActiveSessionsChangedListener`, `onMetadataChanged`,
  `onPlaybackStateChanged` – **aber nur**, wenn sich `app`, `titel`, `interpret` oder `zustand`
  geändert haben. **Keine** Meldung für Positionsfortschritt oder Lautstärke. Spulen durch Sascha
  am Handy darf eine Meldung auslösen (Position springt), höchstens eine je 10 s.
- Entprellen: **1 Sekunde** nach der letzten Änderung, höchstens eine Meldung je Sekunde.
- `stand: null`, wenn keine Session mehr da ist.
- Nach jedem `willkommen` am Draht einmal den aktuellen Stand schicken (auch `null`).
- Nur, wenn die Verbindung steht. **Nicht** puffern und nachreichen – ein alter Stand ist wertlos.
- Schalter aus oder Zugriff fehlt → nichts schicken.

Der Server merkt sich **nur den letzten** Stand, nur im Speicher und nur solange das Handy
verbunden ist. Kein Verlauf, kein Protokoll mit Titeln. Meldet die App nicht (Schalter aus), fragt
der Server bei „was läuft?“ einfach mit `befehl: "stand"` nach.

Wichtig für die Hochrechnung: `position_zeit` muss zur Position passen. Läuft ein Titel laut
Rechnung länger als seine Dauer, hält der Server den gemeldeten Stand für veraltet und fragt nach
– also bitte keinen Titelwechsel auslassen.

## Fehlerfälle auf einen Blick

| Lage | Verhalten |
|---|---|
| Zugriff fehlt | `freigabe_fehlt` (+ `gefragt` beim ersten Mal); Server versucht Spotify und sagt dazu, was fehlt |
| Musik-App ohne Media Session (selten, z. B. manche Browser-Tabs) | taucht nicht auf → `keine_wiedergabe`/`laeuft_nicht` |
| Sarvis spricht gerade, Musik ist dadurch pausiert | Audiofokus-Regel: gilt als „läuft“ |
| App im Hintergrund, Bildschirm aus | geht – es wird nichts geöffnet, nur `TransportControls` aufgerufen; Draht läuft im Vordergrunddienst |
| Befehl kommt > 30 s zu spät | verwerfen, nicht antworten |
| Handy offline | Server fragt nicht; Spotify-Weg wie bisher |

## Ohne Server (offline)

Wenn die App eine Spracherkennung auf dem Gerät hat (siehe „Handy steuern“, Abschnitt „Ohne
Server“), darf sie „Pause“, „weiter“, „nächstes Lied“, „zurück“, „lauter“, „leiser“ offline selbst
ausführen – gleicher Schalter, gleiche Session-Wahl (ohne `nur_wenn_laeuft`), Rückmeldung über die
Android-Stimme. Nichts davon muss später gemeldet werden.

## Prüfen (am echten Gerät)

1. YouTube Music spielt, „Pause“ → pausiert; „weiter“ → läuft wieder; Sarvis nennt Titel und App.
2. „Nächstes Lied“, „zurück“ → Sarvis sagt den neuen Titel.
3. Podcast-App oder Audible: „spul 30 Sekunden zurück“, „was läuft gerade?“ (mit Stelle).
4. „Lauter“, „leiser“ → Regler sichtbar, Sarvis nennt die Prozent.
5. Musik läuft am Handy, Sascha sagt per Weckwort „Pause“ → **die Musik bleibt aus**, auch nachdem
   Sarvis geantwortet hat (Audiofokus-Regel).
6. Am Handy läuft nichts, Spotify spielt am PC: „Pause“ vom Handy aus → Spotify am PC pausiert.
7. Zugriff in der Systemeinstellung entziehen → erster Befehl zeigt den Hinweis, Sarvis sagt, was
   fehlt.
8. Schalter „Laufenden Titel melden“ an: Titel am Handy wechseln, dann „was läuft?“ → stimmt
   sofort (Server-Protokoll zeigt keinen `medien_befehl` `stand`).
9. Chromecast/Box aus YouTube Music: „lauter“ wirkt auf die Box.

Antwort bitte wie gewohnt als `ANTWORT-APP-MUSIK-2026-12-06.md`.

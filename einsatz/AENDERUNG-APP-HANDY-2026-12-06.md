# Änderung Server → App: Handy steuern – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 19:53.**

**Stand: Server gebaut und getestet (Branch `etappe-handy`), noch NICHT live.** Sobald der
Server eingespielt ist, kommt hier ein Nachtrag. Fahrplan: Etappe 7 in
`FAHRPLAN-FUNKTIONEN-2026-12-06.md`. Server-Teil: `sarvis/werkzeuge/handy_steuern.py`,
Draht über `sarvis/netz/handy.py`, Prüfung `einsatz/handy_pruefen.py` (41/41).

## Worum es geht

Sascha sagt Sarvis, was das Handy tun soll:

| Sascha sagt | Was am Handy passiert |
|---|---|
| „Taschenlampe an/aus“ | Taschenlampe schaltet. |
| „Weck mich um 6:30“, „Wecker morgen 7 Uhr mit Namen Arbeit“, „Wecker werktags 6 Uhr“ | **Echter Wecker in der Uhr-App** (klingelt auch ohne Netz und ohne Sarvis). |
| „Zeig meine Wecker“ | Weckerliste der Uhr-App geht auf (Löschen/Ändern macht Sascha dort). |
| „Nicht stören bis 14 Uhr“, „Nicht stören aus“ | „Nicht stören“ an (Wecker klingeln weiter) bzw. aus. |
| „Lauter“, „leiser“, „stumm“, „Ton wieder an“, „Klingelton auf 60 Prozent“ | Klingel- und/oder Medienlautstärke. |
| „Bildschirm heller/dunkler“, „Helligkeit automatisch“ | Bildschirmhelligkeit. |
| „WLAN an“, „Bluetooth aus“, „mobile Daten“, „Flugmodus“ | Android lässt Apps das **nicht** schalten. Die App öffnet den System-Schalter, Sascha tippt selbst. Sarvis sagt das ehrlich. |
| „Wo ist mein Handy?“ (z. B. vom PC aus) | Handy klingelt laut, bis es berührt wird (höchstens 30 s). |
| „Ist Nicht stören an?“, „Wie laut ist das Handy?“ | Die App meldet den Stand. |

**Abgrenzung zum Sarvis-Timer:** „Timer“, „in 10 Minuten“, „erinnere mich …“ bleiben wie
bisher Sarvis' eigene Timer (klingeln über Sarvis, stehen unter „Geplant“). „Wecker“ und
„weck mich“ gehen in die Uhr-App. Daran ändert die App nichts – das entscheidet der Server.

Alles wirkt nur am eigenen Handy, ist dort sofort zu sehen oder zu hören und lässt sich mit
einem Handgriff zurücknehmen. Deshalb fragt Sarvis vorher **nicht** nach.

## Berechtigungen – erst bei der ersten Nutzung

| Was | Berechtigung | Art | Wann fragen |
|---|---|---|---|
| Taschenlampe | keine (`CameraManager.setTorchMode` braucht keine Kamera-Berechtigung) | – | nie |
| Wecker, Weckerliste | `com.android.alarm.permission.SET_ALARM` | **normale** Berechtigung: nur ins Manifest, **kein** Dialog | nie |
| Lautstärke lauter/leiser/Prozent, Medien stumm | keine | – | nie |
| Klingelton **lautlos** | Zugriff auf „Nicht stören“ (`ACCESS_NOTIFICATION_POLICY`) | Sonderzugriff in den Einstellungen | beim ersten „stumm“; ohne ihn: Vibration (siehe unten) |
| Nicht stören | Zugriff auf „Nicht stören“ | Sonderzugriff | beim ersten „Nicht stören“ |
| Helligkeit | „Systemeinstellungen ändern“ (`WRITE_SETTINGS`) | Sonderzugriff | beim ersten „heller/dunkler“ |
| Schnellschalter | keine | – | nie |
| Klingeln | keine; **mit** „Nicht stören“-Zugriff klingelt es auch, wenn „Nicht stören“ an ist | – | nie eigens (nutzt den Zugriff, falls schon da) |

**Wecker ohne Extra-Berechtigung – geprüft:** `SET_ALARM` ist eine *normale* Berechtigung
(Schutzstufe „normal“), sie wird bei der Installation erteilt und erscheint in keinem Dialog.
Sie muss aber im Manifest stehen, sonst lehnt die Uhr-App den Intent ab. Seit Android 11
zusätzlich die Sichtbarkeit der Uhr-App erklären:

```xml
<uses-permission android:name="com.android.alarm.permission.SET_ALARM" />
<uses-permission android:name="android.permission.ACCESS_NOTIFICATION_POLICY" />
<uses-permission android:name="android.permission.WRITE_SETTINGS" />
<queries>
  <intent><action android:name="android.intent.action.SET_ALARM" /></intent>
  <intent><action android:name="android.intent.action.SHOW_ALARMS" /></intent>
</queries>
```

**So wird gefragt** (Grundsatz 1 im Fahrplan): Beim ersten Befehl, der eine fehlende Freigabe
braucht, zeigt die App einen Ein-Satz-Hinweis mit „Einstellung öffnen“ und öffnet dann die
Systemseite:

- „Nicht stören“: *„Damit Sarvis ‚Nicht stören‘ und lautlos für dich schalten kann, braucht die
  App diesen Zugriff. Sie ändert nur, was du ihr sagst.“* → `Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS`
- Helligkeit: *„Damit Sarvis die Helligkeit für dich ändern kann, braucht die App die Erlaubnis,
  Systemeinstellungen zu ändern. Sie ändert damit nur die Helligkeit.“* →
  `Settings.ACTION_MANAGE_WRITE_SETTINGS` mit `package:`-Uri

Die App **wartet nicht** auf Sascha, sondern antwortet sofort mit `freigabe_fehlt` und
`gefragt: true` (siehe Antworten). Sarvis sagt dann: „Ich habe dir die Einstellung geöffnet –
sag's nochmal, wenn du sie erteilt hast.“ Hat Sascha den Hinweis schon einmal abgelehnt, fragt
die App nicht bei jedem Befehl neu, sondern antwortet `freigabe_fehlt` ohne `gefragt`; erteilen
kann er sie dann unter Einstellungen → „Handy steuern“.

## Einstellungen → „Handy steuern“

| Schalter | Vorgabe |
|---|---|
| Taschenlampe | an |
| Wecker in der Uhr-App | an |
| Nicht stören | an |
| Lautstärke | an |
| Helligkeit | an |
| Schnellschalter (WLAN, Bluetooth …) | an |
| Handy klingeln lassen („Wo ist mein Handy?“) | an |

Darunter der Stand der zwei Freigaben („Nicht stören“-Zugriff, Systemeinstellungen ändern) mit
je einem Knopf „Erteilen“ bzw. „Ist erteilt“.

Ein ausgeschalteter Schalter nimmt den Befehl **nicht** aus `kann` (siehe unten), sondern die
App antwortet `ergebnis: "aus"`. So muss beim Umschalten nicht neu angemeldet werden, und
Sarvis kann ehrlich sagen, warum es nicht geht.

## Anmeldung am Draht

In `kann` kommt `kann_handy` dazu und **je Befehl, den die App wirklich ausführen kann**, ein
Eintrag `handy:<befehl>`:

```json
{ "schluessel": "…", "kann": ["kann_ort", "kann_kamera", "kann_handy",
  "handy:taschenlampe", "handy:wecker", "handy:wecker_zeigen", "handy:nicht_stoeren",
  "handy:lautstaerke", "handy:helligkeit", "handy:schnellschalter", "handy:klingeln",
  "handy:zustand"] }
```

Melde nur, was gebaut ist (Regel aus `DRAHT.md`: nicht auf Vorrat). Einen Befehl, der nicht
gemeldet ist, schickt der Server nie; Sarvis sagt dann „das kann das Handy (noch) nicht“.
`handy:taschenlampe` nur melden, wenn das Gerät eine Taschenlampe hat
(`FEATURE_CAMERA_FLASH`), `handy:wecker`/`handy:wecker_zeigen` nur, wenn eine Uhr-App den
Intent annimmt (`resolveActivity`).

**Welches Gerät bekommt den Befehl:** das, über das Sascha gerade spricht, wenn es den Befehl
gemeldet hat. Spricht er über die Weboberfläche am PC („wo ist mein Handy?“), geht der Befehl
an das verbundene Handy, und Sarvis sagt dazu, an welches Gerät. Ist kein Handy verbunden, sagt
Sarvis das ehrlich (beim Wecker bietet er einen Sarvis-Timer als Ersatz an).

## Nachricht Server → App

```json
{ "art": "handy_befehl", "nummer": "a1b2c3d4e5f6", "befehl": "<befehl>", "gesendet": 1796620000, … }
```

- `gesendet` (Unix-Sekunden): Kommt ein Befehl **mehr als 30 s** nach `gesendet` an
  (Funkloch, Wiederverbindung), **nicht ausführen** und nicht antworten – der Server hat nach
  8 s ohnehin aufgegeben und Sascha gesagt, dass nichts passiert ist.
- Unbekannte Felder ignorieren, unbekannte `befehl`-Werte mit `kann_nicht` beantworten.
- Ausführen auch bei ausgeschaltetem Bildschirm, solange der Draht steht (der Draht läuft im
  Vordergrunddienst der App).

### Die Befehle und ihre Felder

| `befehl` | Felder | Ausführen |
|---|---|---|
| `taschenlampe` | `an` (bool) | `CameraManager.setTorchMode(id, an)` mit der ersten Kamera mit Blitz. Belegte Kamera (`CameraAccessException`) → `kann_nicht`, `grund: "die Kamera ist gerade belegt"`. |
| `wecker` | `stunde` (0–23), `minute`, optional `name` (≤ 60 Zeichen), optional `wochentage` (Liste aus `mo di mi do fr sa so`), bei einmaligen Weckern `klingelt` (Unix-Sekunden, nur zur Kontrolle) | `Intent(AlarmClock.ACTION_SET_ALARM)` mit `EXTRA_HOUR`, `EXTRA_MINUTES`, `EXTRA_MESSAGE` = `name` (ohne Namen: „Sarvis“), `EXTRA_SKIP_UI = true`; bei `wochentage` zusätzlich `EXTRA_DAYS` als `ArrayList<Int>` mit `Calendar.MONDAY` … `Calendar.SUNDAY`. Kein `EXTRA_DAYS` = einmalig, die Uhr-App nimmt das nächste Mal dieser Uhrzeit – genau das hat der Server vorher geprüft. |
| `wecker_zeigen` | – | `Intent(AlarmClock.ACTION_SHOW_ALARMS)`. |
| `nicht_stoeren` | `an` (bool); bei `an` optional `bis` („14:00“) und `bis_zeit` (Unix-Sekunden) | An: `NotificationManager.setInterruptionFilter(INTERRUPTION_FILTER_ALARMS)` – **nur Wecker kommen durch**, damit der Wecker von eben weiter klingelt. Mit `bis_zeit`: Ende per `AlarmManager` planen – `setExactAndAllowWhileIdle`, wenn `canScheduleExactAlarms()`, sonst `setWindow` mit 10 min Fenster und in der Antwort `ende_genau: false`. **Nicht** eigens `SCHEDULE_EXACT_ALARM` anfragen. Am Ende nur ausschalten, wenn noch der Filter gilt, den die App gesetzt hat (hat Sascha inzwischen selbst umgestellt, nichts anfassen). Aus: `INTERRUPTION_FILTER_ALL`, geplantes Ende verwerfen. Ohne Zugriff → `freigabe_fehlt`, `freigabe: "nicht_stoeren"`. Hinweis Android 15: Bei Ziel-API 35 legt das System dafür eine eigene „Nicht stören“-Regel der App an; das ist in Ordnung, Hauptsache der Zustand stimmt und `zustand` meldet ihn. |
| `lautstaerke` | `ziel` (`klingel` · `medien` · `beide`), `richtung` (`lauter` · `leiser` · `stumm` · `ton_an` · `setzen`), bei `setzen` `prozent` (0–100) | `klingel` = `STREAM_RING`, `medien` = `STREAM_MUSIC`. `lauter`/`leiser`: zwei Stufen `adjustStreamVolume(…, ADJUST_RAISE/LOWER, FLAG_SHOW_UI)` – Sascha sieht den Regler. `setzen`: `setStreamVolume(round(prozent/100 × max))`. `stumm`: Medien `ADJUST_MUTE`; Klingel mit „Nicht stören“-Zugriff `RINGER_MODE_SILENT`, **ohne** Zugriff `RINGER_MODE_VIBRATE` (kein Fehler – `stand.klingelmodus: "vibration"` meldet das, Sarvis sagt es). `ton_an`: Medien `ADJUST_UNMUTE`, Klingel `RINGER_MODE_NORMAL`. `SecurityException` (Klingel bei aktivem „Nicht stören“ ohne Zugriff) → `freigabe_fehlt`, `freigabe: "nicht_stoeren"`. |
| `helligkeit` | `richtung` (`heller` · `dunkler` · `setzen` · `automatisch`), bei `setzen` `prozent` | Braucht `Settings.System.canWrite()`, sonst `freigabe_fehlt`, `freigabe: "einstellungen_aendern"`. `automatisch`: `SCREEN_BRIGHTNESS_MODE_AUTOMATIC`. Sonst erst `…_MANUAL`, dann `SCREEN_BRIGHTNESS` (0–255): `heller`/`dunkler` ± 20 Prozentpunkte, `setzen` auf `prozent`. Prozent ist der Anteil an 255; nichtlineare Kurven einzelner Hersteller sind egal. |
| `schnellschalter` | `was` (`wlan` · `bluetooth` · `mobile_daten` · `flugmodus`) | **Nicht schalten** (Android verbietet es seit Android 10 bzw. 13). Öffnen: `wlan` → `Settings.Panel.ACTION_WIFI`, `mobile_daten` → `Settings.Panel.ACTION_INTERNET_CONNECTIVITY`, `bluetooth` → `Settings.ACTION_BLUETOOTH_SETTINGS`, `flugmodus` → `Settings.ACTION_AIRPLANE_MODE_SETTINGS`. `ok` heißt hier: **geöffnet**, nicht geschaltet – Sarvis sagt das so. |
| `klingeln` | `dauer_s` (30) | Im Vordergrunddienst den Wecker-Ton (`RingtoneManager.TYPE_ALARM`) mit `AudioAttributes.USAGE_ALARM` abspielen, `STREAM_ALARM` vorher auf Maximum, danach auf den alten Wert zurück. Wecker-Ton klingt auch bei lautlos. Ist „Nicht stören“ so an, dass auch Wecker stumm sind, und die App hat den Zugriff: für die Dauer auf `INTERRUPTION_FILTER_ALARMS` und danach zurück. Hat sie ihn nicht, trotzdem versuchen und `trotz_lautlos: false` melden. Dazu eine Mitteilung „Sarvis sucht dein Handy – tippen zum Beenden“. Stoppen bei Berühren der Mitteilung, Entsperren, Lautstärketaste oder nach `dauer_s`. Sofort `ok` antworten, nicht erst nach dem Klingeln. |
| `zustand` | – | Nur lesen und in `stand` melden (siehe unten). |

### App im Hintergrund

Seit Android 10 darf eine App aus dem Hintergrund **keine Bildschirme öffnen**. Das betrifft den
Wecker (die Uhr-App nimmt den Intent als Activity an, auch mit `EXTRA_SKIP_UI`),
`wecker_zeigen`, `schnellschalter` und das Öffnen der Freigabe-Seiten. Ist die App nicht im
Vordergrund:

- eine Mitteilung mit hoher Wichtigkeit, Text in Klartext („Wecker 6:30 ‚Arbeit‘ stellen – tippen“,
  „WLAN-Schalter öffnen – tippen“), deren Antippen den Befehl ausführt (`PendingIntent`),
- Antwort `ergebnis: "mitteilung"`. Sarvis sagt dann: „Tipp kurz auf die Mitteilung, dann ist es
  erledigt.“

Taschenlampe, „Nicht stören“, Lautstärke, Helligkeit und Klingeln öffnen nichts und gehen auch
im Hintergrund direkt.

## Antwort App → Server

Über den gewohnten Weg, **sofort** (Server wartet 8 s):

```json
{ "art": "antwort", "nummer": "a1b2c3d4e5f6",
  "inhalt": { "ergebnis": "ok", "stand": { "klingel_prozent": 60, "medien_prozent": 35 } } }
```

| `ergebnis` | wann | weitere Felder | was Sarvis sagt |
|---|---|---|---|
| `ok` | ausgeführt (beim Schnellschalter: geöffnet) | `stand` (optional), `ende_genau` (nur `nicht_stoeren` mit `bis`), `trotz_lautlos` (nur `klingeln`) | was passiert ist, bei Lautstärke/Helligkeit mit neuem Stand |
| `mitteilung` | App im Hintergrund, Mitteilung liegt | – | „Tipp auf die Mitteilung“ |
| `freigabe_fehlt` | Zugriff fehlt | `freigabe`: `nicht_stoeren` · `einstellungen_aendern`; `gefragt: true`, wenn die App die Einstellung gerade geöffnet bzw. dafür eine Mitteilung gelegt hat | welche Freigabe fehlt, in Klartext |
| `aus` | Schalter in den App-Einstellungen aus | – | „In der App ist das ausgeschaltet“ |
| `kann_nicht` | Gerät kann es nicht (keine Taschenlampe, Kamera belegt, keine Uhr-App, unbekannter Befehl) | `grund`: **ein kurzer deutscher Satz in Klartext** – wird so vorgelesen | „Das Handy kann das nicht: …“ |
| `fehler` | alles andere | `grund` (Klartext, keine Ausnahmetexte/Stacktraces) | „Am Handy hat es nicht geklappt: …“ |

**`stand`** – nur Felder, die die App wirklich kennt, alle optional:

| Feld | Typ |
|---|---|
| `taschenlampe` | bool (per `registerTorchCallback` mitverfolgt) |
| `nicht_stoeren` | bool (`currentInterruptionFilter != ALL`) |
| `nicht_stoeren_bis` | „14:00“, wenn die App das Ende geplant hat |
| `klingel_prozent`, `medien_prozent` | 0–100 |
| `klingelmodus` | `normal` · `vibration` · `lautlos` |
| `helligkeit_prozent` | 0–100 |
| `helligkeit_automatisch` | bool |

Bei `ok` für `lautstaerke` und `helligkeit` bitte den neuen Stand mitschicken, bei `zustand`
alles Bekannte.

## Ohne Server (offline)

Was die App selbst tut, hängt nicht am Server: Ein gestellter Wecker klingelt aus der Uhr-App,
ein geplantes „Nicht stören“-Ende kommt vom `AlarmManager`, die Taschenlampe bleibt an. Ohne
Netz kommt aber kein Befehl vom Server.

**Erwartung (App-Sache, kein Server-Teil):** Wenn die App ein Weckwort am Gerät und eine
Spracherkennung auf dem Gerät hat, darf sie dieselben Befehle für feste, einfache Sätze offline
selbst ausführen – „Taschenlampe an/aus“, „Weck mich um …“, „Nicht stören an/aus“, „lauter“,
„leiser“, „stumm“, „heller“, „dunkler“. Gleiche Schalter, gleiche Freigaben, gleiche
Ausführung wie oben; die Rückmeldung spricht die Android-Stimme. Was nicht sicher erkannt wird,
wird **nicht** geraten, sondern mit „Dafür brauche ich gerade das Netz“ beantwortet. „Wo ist
mein Handy?“ gibt es offline nicht (die Frage kommt ja von einem anderen Gerät). Nichts davon
muss später an den Server gemeldet werden.

## Prüfen (am echten Gerät)

1. Taschenlampe an/aus per Sprache, auch bei ausgeschaltetem Bildschirm.
2. „Weck mich um <in 3 Minuten>“ bei offener App → Wecker steht in der Uhr-App mit Namen
   „Sarvis“, klingelt. Dasselbe mit App im Hintergrund → Mitteilung, Antippen stellt ihn.
3. „Wecker werktags 6 Uhr mit Namen Arbeit“ → wiederkehrender Wecker Mo–Fr „Arbeit“.
4. „Nicht stören bis <in 5 Minuten>“ → erst Freigabe-Hinweis (beim ersten Mal), dann an; nach
   etwa 5 Minuten wieder aus; ein Wecker in der Zeit klingelt trotzdem.
5. „Stumm“ ohne und mit „Nicht stören“-Zugriff (Vibration bzw. lautlos), „Ton wieder an“.
6. „Heller“ → Freigabe beim ersten Mal, danach sichtbar heller; „Helligkeit automatisch“.
7. „WLAN aus“ → das WLAN-Panel geht auf, Sarvis sagt, dass Sascha tippen muss.
8. Vom PC aus „Wo ist mein Handy?“ bei lautlosem Handy → klingelt, Berühren beendet es.
9. Schalter „Taschenlampe“ aus → Sarvis sagt, dass es in der App ausgeschaltet ist.
10. Handy kurz offline, Befehl vom PC, dann wieder online → der alte Befehl wird **nicht**
    nachträglich ausgeführt.

Antwort bitte wie gewohnt als `ANTWORT-APP-HANDY-2026-12-06.md`.

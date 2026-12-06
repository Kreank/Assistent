# Änderung Server → App: Gesundheit und Schlaf (Health Connect) – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 20:34.**

**Stand: Server gebaut und getestet (Branch `etappe-gesundheit`), noch NICHT live.** Sobald der
Server eingespielt ist, kommt hier ein Nachtrag. Bis dahin antwortet der laufende Server auf die
neuen Wege mit 404 und schickt die neuen Draht-Arten nicht. Fahrplan: Etappe 11 in
`FAHRPLAN-FUNKTIONEN-2026-12-06.md`.

## Worum es geht

- **„Wie hab ich geschlafen?“**, **„Wie viele Schritte diese Woche?“**, **„Wie war mein Puls in
  der Nacht?“**, **„Wie hat sich mein Gewicht entwickelt?“** Sarvis antwortet aus den Werten der
  Galaxy Watch, auf Wunsch mit einem Blatt samt Diagramm.
- Im **Morgen-Überblick** steht ein Satz zum Schlaf: „Du hast 7 Stunden 5 Minuten geschlafen,
  25 Minuten mehr als im Schnitt der letzten 7 Nächte.“ Er ist abschaltbar und steht nie in der
  Push-Mitteilung (Sperrbildschirm).
- Auf Wunsch kommt eine **sanfte Erinnerung**: „Seit 3 Tagen jeweils unter 2.000 Schritten.
  Vielleicht heute eine kleine Runde an die frische Luft?“ Sie ist standardmäßig **aus** und wird
  per Sprache oder per Schalter eingeschaltet. Der Server schickt sie als Web-Push wie andere
  Meldungen, für die App ist dabei nichts Neues zu bauen.

Die Samsung-Uhr schreibt über **Samsung Health** in **Health Connect**. Die App liest
**nur lesend** aus Health Connect und schickt **Tageswerte** an den eigenen Server, keine Rohdaten
im Sekundentakt. Samsung Health selbst wird nicht angesprochen, und es gibt kein Konto bei Dritten.

## Grundregeln

1. **Nur an den eigenen Server, nur Tageswerte.** Je Art genau die Felder unten, sonst nichts:
   keine einzelnen Pulsmessungen, keine Quell-App, keine Geräte-IDs, kein Standort.
2. **Jede Art einzeln freigebbar.** Schritte, Schlaf, Puls und Gewicht haben je einen Schalter
   und je eine eigene Health-Connect-Berechtigung.
3. **Berechtigung erst bei der ersten Nutzung**, mit einem Satz, wofür (Tabelle unten). Vorher
   fragt die App nichts. Lehnt Sascha ab, fragt die App nicht bei jeder Gelegenheit neu. Im
   Schalter steht dann „Berechtigung fehlt – antippen“.
4. **Kein Wort darüber in andere Bereiche der App.** Gesundheitswerte erscheinen nur im Gespräch
   (Sarvis' Antwort), im Blatt und im Morgen-Überblick, nie in Mitteilungen auf dem
   Sperrbildschirm.

## Einstellungen: neuer Abschnitt „Gesundheit“

| Schalter | Vorgabe | Health-Connect-Berechtigung | Satz beim ersten Mal |
|---|---|---|---|
| Schritte | aus | `android.permission.health.READ_STEPS` | „Damit Sarvis dir sagen kann, wie viel du unterwegs warst, schickt die App deine Schritte je Tag an deinen Server.“ |
| Schlaf | aus | `android.permission.health.READ_SLEEP` | „Damit Sarvis dir sagen kann, wie du geschlafen hast, schickt die App Beginn, Ende, Dauer und Schlafphasen jeder Nacht an deinen Server.“ |
| Puls | aus | `android.permission.health.READ_HEART_RATE` + `READ_RESTING_HEART_RATE` | „Damit Sarvis dir deinen Puls in der Nacht und den Ruhepuls nennen kann, schickt die App je Tag Mittel-, Tiefst- und Höchstwert an deinen Server.“ |
| Gewicht | aus | `android.permission.health.READ_WEIGHT` | „Damit Sarvis dir zeigen kann, wie sich dein Gewicht entwickelt, schickt die App jede Messung mit Datum an deinen Server.“ |

Dazu, nur wenn mindestens eine Art an ist, einmalig mit der ersten Art:

| Berechtigung | wofür | Satz |
|---|---|---|
| `android.permission.health.READ_HEALTH_DATA_HISTORY` | Werte **älter als 30 Tage** vor der ersten Freigabe lesen (ohne sie liefert Health Connect nur 30 Tage rückwirkend) | „Damit Sarvis auch die letzten drei Monate kennt, darf die App einmal ältere Werte lesen.“ |
| `android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND` | der tägliche Abgleich per WorkManager, während die App nicht offen ist | „Damit der tägliche Abgleich auch läuft, wenn die App zu ist.“ |

Beide nur anfragen, wenn Health Connect sie kennt:
`healthConnectClient.features.getFeatureStatus(HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_HISTORY)`
bzw. `FEATURE_READ_HEALTH_DATA_IN_BACKGROUND` == `FEATURE_STATUS_AVAILABLE`. Fehlt die
Hintergrund-Berechtigung, gleicht die App nur beim Start und auf `gesundheit_abgleichen` ab
(Vordergrund). Fehlt die History-Berechtigung, schickt sie, was sie lesen kann (30 Tage).

Darunter zwei Schalter, die der Server speichert (siehe 4.):

| Schalter | Vorgabe | Weg |
|---|---|---|
| Schlaf im Morgen-Überblick | an | `ueberblick` |
| Bewegungs-Erinnerung | aus | `erinnerung`, dazu „unter … Schritten“ (Vorgabe 2.000), „… Tage hintereinander“ (Vorgabe 3), „um … Uhr“ (Vorgabe 10:00) |

Ganz unten der Knopf **„Gesundheitsdaten auf dem Server löschen“** (mit „Rückgängig“-Leiste 3 s,
danach `POST /gesundheit/loeschen {}`). Danach stehen alle vier Art-Schalter auf aus.

Darüber eine Zeile mit dem Stand aus `GET /gesundheit/stand`, z. B. „Abgeglichen heute 7:14 ·
Schlaf seit 8. September“. Keine Werte in dieser Zeile.

## Health Connect: Pflichten im Manifest (sonst erscheint kein Berechtigungsdialog)

Health Connect zeigt den Dialog nur, wenn die App eine **Datenschutzerklärung** anzeigen kann.
Ohne diese Einträge schlägt `PermissionController.createRequestPermissionResultContract()` still
fehl.

```xml
<!-- Berechtigungen, nur lesend -->
<uses-permission android:name="android.permission.health.READ_STEPS"/>
<uses-permission android:name="android.permission.health.READ_SLEEP"/>
<uses-permission android:name="android.permission.health.READ_HEART_RATE"/>
<uses-permission android:name="android.permission.health.READ_RESTING_HEART_RATE"/>
<uses-permission android:name="android.permission.health.READ_WEIGHT"/>
<uses-permission android:name="android.permission.health.READ_HEALTH_DATA_HISTORY"/>
<uses-permission android:name="android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND"/>

<!-- Health Connect muss sichtbar sein (Android 13 und älter, eigene App) -->
<queries>
    <package android:name="com.google.android.apps.healthdata"/>
</queries>

<!-- Android 13 und älter: Datenschutzerklärung -->
<activity android:name=".gesundheit.DatenschutzActivity" android:exported="true">
    <intent-filter>
        <action android:name="androidx.health.ACTION_SHOW_PERMISSIONS_RATIONALE"/>
    </intent-filter>
</activity>

<!-- Android 14 und neuer: dieselbe Seite über ein activity-alias -->
<activity-alias
    android:name="ViewPermissionUsageActivity"
    android:exported="true"
    android:targetActivity=".gesundheit.DatenschutzActivity"
    android:permission="android.permission.START_VIEW_PERMISSION_USAGE">
    <intent-filter>
        <action android:name="android.intent.action.VIEW_PERMISSION_USAGE"/>
        <category android:name="android.intent.category.HEALTH_PERMISSIONS"/>
    </intent-filter>
</activity-alias>
```

**`DatenschutzActivity`** ist eine einfache Seite im Hausstil (Glas, keine Standardliste). Inhalt
sinngemäß:

> **Was Sarvis aus Health Connect liest:** je nach deiner Freigabe Schritte je Tag, Schlaf (Beginn,
> Ende, Dauer, Phasen), Puls (Ruhepuls sowie Tiefst-, Höchst- und Mittelwert je Tag und Nacht) und
> Gewicht (jede Messung). Sarvis liest nur und schreibt nichts in Health Connect.
>
> **Wohin es geht:** nur an deinen eigenen Sarvis-Server, verschlüsselt (HTTPS). Keine Weitergabe
> an Dritte, keine Werbung, kein Verkauf. Auf dem Server liegen die Werte in einer eigenen Datei,
> die nur Sarvis lesen kann.
>
> **Wofür:** damit Sarvis deine Fragen zu Schlaf, Bewegung, Puls und Gewicht beantworten kann,
> für einen Satz zum Schlaf im Morgen-Überblick (abschaltbar) und, wenn du sie einschaltest, für
> eine Bewegungs-Erinnerung. Sarvis bewertet nichts und stellt keine Diagnosen.
>
> **Löschen:** in den Einstellungen unter „Gesundheit“ oder per Sprache („vergiss meine
> Gesundheitsdaten“). In Health Connect und Samsung Health bleiben deine Daten unberührt.

Die Seite ist zusätzlich aus Einstellungen → Gesundheit erreichbar („Datenschutz“).

**Vorbedingungen prüfen**, bevor ein Schalter angeboten wird:

- `HealthConnectClient.getSdkStatus(context)`: `SDK_AVAILABLE` → weiter.
  `SDK_UNAVAILABLE_PROVIDER_UPDATE_REQUIRED` → im Abschnitt „Health Connect muss aktualisiert
  werden – antippen“ (Play-Store-Link `market://details?id=com.google.android.apps.healthdata&url=healthconnect%3A%2F%2Fonboarding`).
  `SDK_UNAVAILABLE` → Abschnitt ausgegraut: „Health Connect gibt es auf diesem Gerät nicht.“
- Ein Hinweis unter dem Abschnitt, einmalig: „Damit die Werte der Uhr hier ankommen, muss in
  Samsung Health unter Einstellungen → Health Connect der Abgleich eingeschaltet sein.“ Kommt beim
  ersten Lesen gar nichts zurück (alle Listen leer), zeigt die App diesen Hinweis erneut.

Bibliothek: `androidx.health.connect:connect-client` (aktuelle stabile Version).

## Anmeldung am Draht

In der Liste `kann` (siehe `DRAHT.md`, „Anmelden“) kommt eine Fähigkeit dazu:

| Fähigkeit | bedeutet | melden, wenn |
|---|---|---|
| `kann_gesundheit` | „Ich gleiche Gesundheitswerte ab und beantworte `gesundheit_abgleichen`.“ | mindestens eine Art an **und** ihre Berechtigung erteilt |

Nicht auf Vorrat melden. Ändert sich ein Schalter, verbindet die App neu.

## 1. Abgleichen: `POST /gesundheit/abgleich`

```
POST /gesundheit/abgleich
X-Sarvis-Schluessel: <Geräteschlüssel>
{
  "von": "2026-09-08",
  "bis": "2026-12-06",
  "schritte": [ { "datum": "2026-12-05", "anzahl": 8423 } ],
  "schlaf":   [ { "beginn": "2026-12-05T23:12:00+01:00",
                  "ende":   "2026-12-06T06:48:00+01:00",
                  "dauer_min": 425,
                  "phasen": { "tief": 85, "leicht": 245, "rem": 95, "wach": 31 } } ],
  "puls":     [ { "datum": "2026-12-06", "ruhe": 57,
                  "tag":   { "min": 52, "max": 141, "mittel": 74 },
                  "nacht": { "min": 49, "max": 78,  "mittel": 56 } } ],
  "gewicht":  [ { "zeit": "2026-12-06T07:10:00+01:00", "kg": 82.4 } ]
}
```

**Ersetzen statt anhängen.** Mit `von`/`bis` ersetzt der Server je **mitgeschickter** Art alles
in diesem Zeitraum. Das gilt auch für eine leere Liste: `"schlaf": []` heißt „in diesem Zeitraum
gibt es keinen Schlaf“. Eine Art, deren Schalter aus ist, schickt die App **gar nicht** mit (kein
Schlüssel), dann bleibt sie auf dem Server, wie sie ist. So verschwindet, was in Health Connect
gelöscht oder nachträglich korrigiert wurde, und ein doppelter Abgleich zählt nichts doppelt.

| Feld | Inhalt / Herkunft in Health Connect |
|---|---|
| `von`, `bis` | `JJJJ-MM-TT`, lokale Tage (Europe/Berlin bzw. Gerätezeitzone), beide einschließlich |
| `schritte[].datum`, `.anzahl` | `aggregateGroupByPeriod` mit `StepsRecord.COUNT_TOTAL`, `timeRangeSlicer = Period.ofDays(1)`, Zeitraum als `LocalDateTime` (lokale Tage). Die Aggregation entfernt Doppelzählungen von Uhr und Handy selbst; **nicht** selbst Records aufsummieren. Tage ohne Wert weglassen (nicht 0 schicken) |
| `schlaf[].beginn`, `.ende` | `SleepSessionRecord.startTime`/`endTime` mit `startZoneOffset`/`endZoneOffset` als ISO-8601 **mit** Versatz |
| `schlaf[].dauer_min` | Schlafzeit **ohne** Wachphasen: (Ende − Beginn) − Summe der Stufen `STAGE_TYPE_AWAKE`, `AWAKE_IN_BED`, `OUT_OF_BED`. Ohne Stufen: Ende − Beginn |
| `schlaf[].phasen` | Minuten je Stufe aus `SleepSessionRecord.stages`: `STAGE_TYPE_DEEP` → `tief`, `LIGHT` → `leicht`, `REM` → `rem`, `AWAKE`/`AWAKE_IN_BED`/`OUT_OF_BED` → `wach`. `SLEEPING`/`UNKNOWN` nicht aufführen. Ohne Stufen: `phasen` weglassen |
| `puls[].datum` | lokaler Tag |
| `puls[].ruhe` | `RestingHeartRateRecord.beatsPerMinute` dieses Tages; bei mehreren der letzte. Fehlt: weglassen |
| `puls[].tag` | `aggregateGroupByPeriod` über den Kalendertag mit `HeartRateRecord.BPM_MIN`, `BPM_MAX`, `BPM_AVG` (gerundet) |
| `puls[].nacht` | `aggregate` mit denselben drei Metriken über die Zeit der **Schlafsitzung, die an diesem Tag endet** (die längste, falls mehrere). Ohne Schlafsitzung: weglassen |
| `gewicht[].zeit`, `.kg` | `WeightRecord.time` (+ `zoneOffset`) als ISO-8601 mit Versatz, `weight.inKilograms` |

Ein Nickerchen ist eine eigene `schlaf`-Sitzung wie jede andere; der Server erkennt es selbst (kurz
und am Tag begonnen) und zählt es nicht als Nacht.

`readRecords` liefert seitenweise: `pageToken` bis zum Ende abarbeiten. Höchstens **2000 Einträge
je Art und Anfrage** (90 Tage sind weit darunter); eine Anfrage höchstens 4 MB.

Der Server verwirft stillschweigend Unmögliches (Schritte < 0 oder > 150.000, Puls außerhalb 20–250,
Gewicht außerhalb 20–350 kg, Schlaf mit Ende vor Beginn oder über 24 h) und zählt es in
`verworfen`.

Antworten:

| Antwort | Bedeutung | App tut |
|---|---|---|
| `200 {"gut": true, "angenommen": {"schritte": 90, "schlaf": 91, "puls": 90, "gewicht": 30}, "verworfen": 0, "stand": 1796584513.4}` | übernommen | Zeitpunkt des letzten erfolgreichen Abgleichs je Art merken |
| `400 {"fehler": "…"}` | Körper kaputt (keine Liste, `von` > `bis`, zu viele Einträge) | Fehler ins eigene Log, beim nächsten Lauf neu |
| `401` | wie überall | wie überall |

### Wann abgleichen

- **Erstes Mal** (direkt nach der ersten erteilten Berechtigung) und immer, wenn
  `GET /gesundheit/stand` `voll_noetig: true` meldet: **90 Tage rückwirkend**
  (`von` = heute − 89, `bis` = heute), alle eingeschalteten Arten.
- **Wird eine weitere Art eingeschaltet:** für diese Art einmal 90 Tage (nur ihr Schlüssel im
  Körper).
- **Täglich** per WorkManager (`PeriodicWorkRequest` 24 h, Netz-Bedingung `CONNECTED`, möglichst
  morgens nach 7 Uhr ansetzen): die **letzten 7 Tage** (`von` = heute − 6). Die Uhr synchronisiert
  manchmal verspätet; das Fenster fängt Nachträge ein.
- **Beim App-Start**, wenn der letzte Abgleich älter als 1 Stunde ist: ebenfalls die letzten 7 Tage.
- **Auf Bitte des Servers** (`gesundheit_abgleichen`, siehe 2.).

Vor dem täglichen Lauf `GET /gesundheit/stand` fragen:

```
GET /gesundheit/stand
→ { "zuletzt": 1796584513.4, "voll_noetig": false,
    "arten": { "schlaf": { "anzahl": 91, "erster": "2026-09-08", "letzter": "2026-12-06" }, … } }
```

`voll_noetig: true` (Server hat nichts, z. B. nach dem Löschen) → 90 Tage, außer alle Schalter
sind aus.

## 2. Frische Werte auf Zuruf: `gesundheit_abgleichen`

Fragt Sascha „Wie hab ich geschlafen?“ und der letzte Abgleich ist älter als 30 Minuten, bittet
der Server das Handy vorher um einen Abgleich. Gefragt wird das Gerät, mit dem Sascha spricht,
sonst das erste verbundene mit `kann_gesundheit`:

```json
{ "art": "gesundheit_abgleichen", "nummer": "58e62eb7c4d4" }
```

Ausführen: den normalen 7-Tage-Abgleich (Abschnitt 1) **vollständig** schicken, **dann** antworten:

```json
{ "art": "antwort", "nummer": "58e62eb7c4d4", "inhalt": { "ergebnis": "fertig" } }
```

| `ergebnis` | Bedeutung |
|---|---|
| `fertig` | POST ist durch (200) |
| `aus` | alle Schalter aus |
| `keine_berechtigung` | Berechtigungen entzogen (Sarvis sagt das) |
| `fehlgeschlagen` | Ausnahme, optional `"grund": "…"` (kurz, ohne Werte) |

**Zeit:** Der Server wartet **25 Sekunden** und antwortet danach mit dem, was er hat. Liest die
App im Hintergrund und Health Connect verweigert das (fehlende Hintergrund-Berechtigung), ist das
`keine_berechtigung`.

## 3. Löschen

```
POST /gesundheit/loeschen  { }                        → { "gut": true, "geloescht": { "schritte": 90, … } }
POST /gesundheit/loeschen  { "arten": ["gewicht"] }   → nur diese Art(en)
```

- Schaltet Sascha **eine Art aus**, ruft die App `POST /gesundheit/loeschen` mit dieser Art auf.
  So liegt auf dem Server nie etwas, das nicht mehr freigegeben ist.
- Knopf „Gesundheitsdaten auf dem Server löschen“ → `{}`, danach alle Schalter aus.
- Per Sprache („vergiss meine Gesundheitsdaten“) fragt Sarvis vorher in Klartext nach („Soll ich
  alle deine Gesundheitsdaten auf dem Server löschen – Schlaf, Schritte, Puls und Gewicht? …“),
  löscht nach dem Ja selbst und schickt an alle Geräte:

```json
{ "art": "gesundheit_geloescht" }
```

  Die App stellt dann **alle vier Art-Schalter auf aus** (sonst wäre beim nächsten Start alles
  wieder da), meldet `kann_gesundheit` nicht mehr und zeigt kurz „Deine Gesundheitsdaten auf dem
  Server sind gelöscht“. Health Connect selbst bleibt unberührt; die Berechtigungen muss die App
  nicht entziehen.

## 4. Einstellungen, die der Server hält

```
GET  /gesundheit/einstellungen
→ { "ueberblick": true, "erinnerung": false, "schwelle": 2000, "tage": 3, "uhrzeit": "10:00" }

POST /gesundheit/einstellungen  { "erinnerung": true, "schwelle": 3000, "uhrzeit": "18:30" }
→ { "gut": true, …alle fünf Felder… }   · 400 bei unverständlicher Uhrzeit
```

Nur die Felder schicken, die sich ändern. Dieselben Einstellungen ändert Sascha auch per Sprache
(„erinner mich, wenn ich mich kaum bewege“, „kein Schlaf mehr im Überblick“). Die App liest sie
deshalb beim Öffnen des Abschnitts neu und hält sie nicht nur lokal. Grenzen: `schwelle`
100–30.000, `tage` 1–14, `uhrzeit` `HH:MM`.

Die Erinnerung prüft einmal am Tag ab `uhrzeit` die **vollen** Vortage. Fehlt ein Tag ganz
(Uhr nicht getragen), erinnert sie nicht. Danach ruht sie mindestens `tage` Tage.

## 5. Sichtbar machen

- Antworten kommen wie jede andere Antwort ins Gespräch. Mit „zeig mir …“ kommt ein **Blatt** mit
  Diagramm (Säulen für Schlaf/Schritte, Linie für Puls/Gewicht; über 40 Tage als Wochenmittel). Es
  ist ein ganz normales HTML-Blatt (`blatt`, Sorte `html`), für die App ist nichts Neues zu bauen.
- Der Morgen-Überblick hat einen Abschnitt „Schlaf“ und oben eine Kennzahl („7:05 h · Schlaf ·
  +25 min zum Schnitt“). Auch hier ist für die App nichts zu bauen.

## Was ohne App-Änderung schon geht

Nichts außer den Einstellungen per Sprache: Ohne Werte von der App sagt Sarvis „Ich habe noch
keine Gesundheitsdaten“ und verweist auf Einstellungen → Gesundheit.

## Fehlerfälle auf einen Blick

| Lage | Verhalten |
|---|---|
| Health Connect fehlt oder ist zu alt | Abschnitt ausgegraut bzw. Hinweis mit Play-Store-Link, `kann_gesundheit` nicht melden |
| Samsung Health schreibt nicht in Health Connect | Listen leer → Hinweis auf Samsung Health → Health Connect |
| Art-Berechtigung entzogen (Health-Connect-Einstellungen) | Schalter zeigt „Berechtigung fehlt – antippen“, Art nicht mehr mitschicken, auf dem Server löschen (`arten`) |
| History-Berechtigung fehlt | erster Abgleich nur 30 Tage, kein Fehler |
| Hintergrund-Berechtigung fehlt | kein WorkManager-Lauf; Abgleich nur beim Start und auf `gesundheit_abgleichen`, wenn die App vorne ist |
| Server hat die Werte verloren oder gelöscht | `stand.voll_noetig` → 90 Tage (außer alle Schalter aus) |
| „vergiss meine Gesundheitsdaten“ | `gesundheit_geloescht` → alle Schalter aus |
| Health Connect drosselt (Quota) | Lauf abbrechen, WorkManager wiederholt mit Backoff; nichts Halbes schicken (der Ersatz-Abgleich würde sonst Lücken als „kein Wert“ übernehmen) |

Wichtig zum letzten Punkt: Eine Art nur dann mitschicken, wenn sie **für den ganzen Zeitraum**
gelesen werden konnte. Sonst ersetzt der Server echte Werte durch eine Lücke.

## Prüfen

Server-Test (in-process, echter Endpunkt, simuliertes Handy am Draht, erfundene Werte, keine
echte Mitteilung): `einsatz/gesundheit_pruefen.py` → 41 von 41 bestanden am 06.12.2026. Dazu
`einsatz/rueckfragen_pruefen.py` → 0 unlesbare Rückfragen. Fürs Feld: einmal mit der echten Uhr
abgleichen, dann „Wie hab ich geschlafen?“ am Handy fragen und den Satz im nächsten
Morgen-Überblick ansehen.

Bitte mit einer `ANTWORT-APP-GESUNDHEIT-<datum>.md` bestätigen oder Fragen stellen.

# Änderung Server → App: Standort, Ortserinnerungen, Losgeh-Warnung – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 19:5x (zusammengeführt und neu gestartet).**

**Stand: Server gebaut und getestet (Branch `etappe-sehen`), noch NICHT live.** Sobald der
Server eingespielt ist, kommt hier ein Nachtrag. Bis dahin antwortet der laufende Server auf die
neuen Wege mit 404 und schickt die neuen Draht-Arten nicht. Fahrplan: Etappe 3 in
`FAHRPLAN-FUNKTIONEN-2026-12-06.md`.

## Worum es geht

- Wetter, Wege und „was ist hier in der Nähe“ ohne Ortsangabe.
- **Ortserinnerungen:** „Erinnere mich an Milch, wenn ich beim Edeka bin“, „… wenn ich zu
  Hause bin“, „… wenn ich von der Arbeit gehe“. Das Handy löst selbst aus, **auch ohne Netz
  und bei geschlossener App**.
- **Losgeh-Warnung:** Vor Terminen mit Adresse kommt „In 10 Minuten los zu „Zahnarzt“ um
  14:30: 24 Minuten Fahrt, Stau auf der A100 …“.

## Grundregeln (gelten für alles unten)

1. **Der Ort geht nur an den eigenen Server**, nie an Dritte, und nur **grob**: Breite und Länge
   auf **3 Nachkommastellen gerundet** (rund 100 m). Der Server rundet zur Sicherheit noch
   einmal.
2. **Kein Bewegungsprotokoll.** Die App schickt den Ort nie im Takt. Es gibt genau drei
   Anlässe: Der Server fragt (`ort_frage`), Sascha legt einen Ort „hier“ an (läuft auch über
   `ort_frage`), oder es ist ein Losgeh-Fenster offen (siehe unten). Der Server hält nur den
   letzten Punkt im Arbeitsspeicher, 15 Minuten lang, und schreibt keine Koordinaten ins
   Protokoll.
3. **Berechtigung erst bei der ersten Nutzung**, mit einem Satz, wofür (Texte unten). Vorher
   fragt die App nichts.
4. **Je Funktion ein Schalter** in den Einstellungen, Abschnitt „Standort“:

| Schalter | Vorgabe | Braucht | Satz beim ersten Mal |
|---|---|---|---|
| Standort bei Fragen | an | `ACCESS_COARSE_LOCATION` reicht, Vordergrund | „Sarvis braucht deinen ungefähren Standort, um dir Wetter, Wege und Läden in deiner Nähe zu sagen.“ |
| Ortserinnerungen | an | `ACCESS_FINE_LOCATION` + `ACCESS_BACKGROUND_LOCATION` („Immer erlauben“) | „Damit dich Sarvis an einem Ort erinnern kann, auch wenn die App zu ist, braucht sie den Standort im Hintergrund. Er bleibt auf dem Handy.“ |
| Losgeh-Warnung mit aktuellem Standort | an | wie „Standort bei Fragen“, im Hintergrund wie „Ortserinnerungen“ | „Für die Losgeh-Warnung schickt Sarvis in den zwei Stunden vor einem Termin ungefähr alle 15 Minuten deinen groben Standort an deinen Server.“ |

   Ist ein Schalter aus, bleibt die Berechtigung ungenutzt, und die App antwortet entsprechend
   mit `"abgelehnt": "aus"`. Lehnt Sascha die Berechtigung ab, fragt die App nicht bei jeder
   Gelegenheit neu. Sie zeigt im Schalter „Berechtigung fehlt – antippen“.

## Anmeldung am Draht

In der Liste `kann` (siehe `DRAHT.md`, „Anmelden“) kommen zwei Fähigkeiten dazu:

| Fähigkeit | bedeutet | melden, wenn |
|---|---|---|
| `kann_ort` | „Ich beantworte `ort_frage`.“ | Schalter „Standort bei Fragen“ an |
| `kann_geofence` | „Ich überwache Ortserinnerungen.“ | Schalter „Ortserinnerungen“ an |

Nicht auf Vorrat melden. Ändert sich ein Schalter, verbindet die App neu, damit der Server den
neuen Stand kennt. Ohne `kann_ort` fragt der Server nicht und nimmt den gemerkten Ort „Zuhause“
bzw. den Heimatort, und er sagt das auch dazu („ab zu Hause gerechnet“).

## 1. Ort auf Anfrage: `ort_frage`

Server → App, nur an das Gerät, mit dem Sascha gerade spricht:

```json
{ "art": "ort_frage", "nummer": "3f9c0a1b2c4d", "zweck": "wetter" }
```

`zweck` ist einer von `frage`, `wetter`, `naehe`, `fahrzeit`, `ortserinnerung`, `ort_merken`,
`losgehen`. Er dient der Anzeige (siehe unten). Bei `ort_merken` muss der Punkt **frisch** sein
(höchstens 2 Minuten alt), denn Sascha sagt dann „merk dir, **hier** ist zu Hause“.

App → Server, über den Draht wie jede andere Antwort:

```json
{ "art": "antwort", "nummer": "3f9c0a1b2c4d",
  "inhalt": { "lat": 52.522, "lon": 13.413, "genau_m": 35, "alter_s": 4 } }
```

| Feld | Bedeutung |
|---|---|
| `lat`, `lon` | auf 3 Nachkommastellen gerundet |
| `genau_m` | Genauigkeit des Fixes in Metern (Android `accuracy`), ganzzahlig |
| `alter_s` | wie alt der Fix ist, in Sekunden |

Oder, wenn es nicht geht:

```json
{ "art": "antwort", "nummer": "3f9c0a1b2c4d", "inhalt": { "abgelehnt": "aus" } }
```

`abgelehnt`: `aus` (Schalter aus) · `keine_berechtigung` · `kein_fix` (kein Ort zu bekommen).

**Zeit:** Der Server wartet **8 Sekunden**. Empfehlung: `getLastLocation()`, wenn höchstens 2
Minuten alt (bei `ort_merken`: höchstens 30 s), sonst `getCurrentLocation()` mit
`PRIORITY_BALANCED_POWER_ACCURACY` und 6 s Zeitlimit. Keine Antwort in der Zeit zählt für den
Server wie `kein_fix`.

**Berechtigung beim ersten Mal:** Ist die App sichtbar, fragt sie jetzt (Satz aus der Tabelle)
und antwortet danach. Dauert der Dialog länger als 8 s, ist das egal: Die Antwort kommt dann zu
spät, aber beim nächsten Mal klappt es. Ist die App nicht sichtbar, kommt sofort
`keine_berechtigung`.

**Sichtbar machen:** Wenn der Ort rausgeht, zeigt die App im Gespräch für 3 Sekunden einen
kleinen Hinweis „Standort an Sarvis geschickt“ mit Ortssymbol. Er wird nicht gespeichert.

## 2. Ortserinnerungen: Geofences auf dem Handy

### Abholen

```
GET /standort/geofences
X-Sarvis-Schluessel: <Geräteschlüssel>
```

```json
{
  "stand": 7,
  "zonen": [
    { "id": "oe3a9c1f20d1-1", "erinnerung": "oe3a9c1f20d1",
      "name": "EDEKA Christ", "lat": 52.41541, "lon": 13.34788, "radius_m": 120,
      "ausloesen": "ankommen", "text": "Milch kaufen", "titel": "Du bist bei EDEKA Christ" }
  ],
  "erinnerungen": [
    { "id": "oe3a9c1f20d1", "text": "Milch kaufen", "ort": "Edeka", "wann": "ankommen",
      "einmalig": true, "angelegt": 1796582078.8, "orte": 8 }
  ],
  "ort_fenster": [ { "von": 1796590800.0, "bis": 1796598000.0 } ]
}
```

- Eine **Erinnerung** hat eine oder mehrere **Zonen**. „Edeka“ sind die bis zu 8 nächsten
  Filialen (Quelle OpenStreetMap), „Zuhause“ ist eine Zone.
- `ausloesen`: `ankommen` → `GEOFENCE_TRANSITION_ENTER`, `verlassen` → `GEOFENCE_TRANSITION_EXIT`.
- `radius_m`: 100 bis 2000. Der Server schickt nie unter 100.
- Höchstens 90 Zonen insgesamt (Android erlaubt 100 je App). Mehr schickt der Server nicht.
- `ort_fenster`: siehe Abschnitt 3.

**Wann abholen:** beim Start der App, nach jedem `willkommen`, wenn am Draht
`{"art": "geofences", "stand": N}` kommt und `N` vom gespeicherten Stand abweicht, und einmal
täglich per WorkManager (mit Netz-Bedingung). **Die letzte Liste bleibt auf dem Handy
gespeichert.** Ohne Netz gilt sie weiter.

### Einrichten (nativ)

- `GeofencingClient.addGeofences` mit `NEVER_EXPIRE`, `setInitialTrigger(0)`. Wer „wenn ich zu
  Hause bin“ zu Hause sagt, soll nicht sofort erinnert werden.
- `setNotificationResponsiveness(120_000)` (2 min) schont den Akku und reicht.
- Bei jeder neuen Liste: alle eigenen Geofences entfernen und die Liste neu eintragen
  (Request-ID = `zone.id`).
- Neu eintragen nach Neustart (`BOOT_COMPLETED`), nach App-Update
  (`MY_PACKAGE_REPLACED`) und wenn Google-Play-Dienste die Geofences verworfen haben
  (`GEOFENCE_NOT_AVAILABLE`, Standort aus und wieder an).
- Ist der Schalter „Ortserinnerungen“ aus oder fehlt „Immer erlauben“: keine Geofences, und in
  der Liste der Ortserinnerungen steht oben „Ortserinnerungen sind ausgeschaltet“.

### Auslösen (offline zuerst)

Beim Ereignis (BroadcastReceiver, die App kann zu sein):

1. **Sofort eine lokale Mitteilung zeigen**, ohne den Server: Titel = `zone.titel`, Text =
   `zone.text`, Kanal „Ortserinnerungen“ (wichtig, mit Ton). Antippen öffnet Sarvis.
2. Bei `einmalig: true`: **alle Zonen derselben Erinnerung** sofort lokal entfernen, sonst
   meldet die nächste Filiale dieselbe Milch noch einmal.
3. Dem Server Bescheid geben, in einer WorkManager-Aufgabe mit Netz-Bedingung und Wiederholung
   (offline wird nachgereicht):

```
POST /standort/ausgeloest
X-Sarvis-Schluessel: <Geräteschlüssel>
{ "zone": "oe3a9c1f20d1-1", "erinnerung": "oe3a9c1f20d1", "art": "ankommen", "zeit": 1796590000.0 }
```

**Kein Ort in dieser Meldung.** Welche Zone es war, reicht.

| Antwort | Bedeutung | Was die App tut |
|---|---|---|
| `200 {"gut": true, "schon": false, "text": "Milch kaufen", "titel": "…", "bleibt": false}` | erledigt (einmalige ist jetzt gelöscht) | nichts weiter, die Mitteilung steht schon |
| `200 {"gut": true, "bleibt": true, …}` | „jedes Mal“-Erinnerung, bleibt bestehen | nichts |
| `200 {"gut": true, "schon": true, …}` | war schon erledigt (zweite Filiale, doppelt gemeldet) | nichts, keine zweite Mitteilung |
| `404 {"gut": false, "fehler": "…"}` | die Erinnerung gibt es nicht mehr | Zonen der Erinnerung lokal löschen, Liste neu holen |
| `409` | `art` passt nicht zur Erinnerung | Liste neu holen |
| `401` | wie überall | wie überall |

Der Server schickt **keinen** zusätzlichen Push für eine ausgelöste Ortserinnerung. Die lokale
Mitteilung ist die Meldung, und eine zweite wäre doppelt.

### Ansehen und löschen (Einstellungen → Standort)

```
GET  /standort/orte                 → { "orte": [ {"name": "Zuhause", "adresse": "", "radius_m": 150,
                                          "lat": …, "lon": …} ], "erinnerungen": [ … wie oben ], "stand": 7 }
POST /standort/erinnerung/loeschen  { "id": "oe3a9c1f20d1" } → { "gut": true, "stand": 8 } · 404
POST /standort/orte/loeschen        { "name": "Arbeit" }     → { "gut": true } · 404
```

Darstellung im Hausstil, keine Standardliste. Je Erinnerung eine Karte mit Text groß, darunter
Ort, „wenn du ankommst / gehst“, „einmal / jedes Mal“ und bei Ketten „8 Filialen“. Löschen per
Wischen mit „Rückgängig“-Leiste (3 s), erst danach der POST. Das ist Saschas eigene Handlung in
seiner App und braucht deshalb keine Rückfrage. Eigene Orte zeigen nur Name und Adresse,
**keine Karte mit dem Punkt** und keine Koordinaten.

Angelegt wird per Sprache („merk dir, hier ist zu Hause“, „erinnere mich …“). Ein eigenes
Formular in der App ist nicht nötig.

## 3. Losgeh-Warnung

Der Server prüft alle 5 Minuten die Google-Termine der nächsten 4 Stunden, die eine Adresse
haben. Er rechnet Fahrzeit mit dem Auto (OpenStreetMap-Routing), dazu Stau und Sperrungen der
Autobahn GmbH auf der Strecke und 10 Minuten Puffer. 10 Minuten vor der Losgehzeit kommt die
Warnung, einmal je Termin:

- als **Web Push** wie bisher (`DRAHT.md`, „Benachrichtigungen“), `titel: "Losgehen"`,
  `art: "meldung"`;
- gesprochen, wenn ein Gerät verbunden ist.

**Für die App neu ist nur der Ort im Hintergrund.** Ist der Draht offen, fragt der Server in den
zwei Stunden vor dem Termin selbst per `ort_frage` mit `zweck: "losgehen"`. Ist die App zu
(Draht weg), gilt:

- In den Zeiträumen aus `ort_fenster` (Epoch-Sekunden, aus `GET /standort/geofences`) schickt
  die App **höchstens alle 15 Minuten** einen groben Ort, per WorkManager. Voraussetzungen:
  Schalter „Losgeh-Warnung mit aktuellem Standort“ an und Hintergrund-Standort erlaubt.
- Außerhalb dieser Fenster **nie**.

```
POST /standort/ort
X-Sarvis-Schluessel: <Geräteschlüssel>
{ "lat": 52.522, "lon": 13.413, "genau_m": 40, "alter_s": 30, "zweck": "losgehen" }
→ 200 { "gut": true, "gilt_bis": 1796591000.0 }
→ 400 { "fehler": "lat/lon fehlen oder sind ungültig" } · 401
```

Ohne aktuellen Ort rechnet der Server ab dem gemerkten Ort „Zuhause“ und sagt das in der Warnung
(„ab zu Hause gerechnet“).

Optional, für den Schalter in den Einstellungen: `POST /standort/ort/vergessen` (leer) verwirft
den letzten Ort auf dem Server sofort. Die App ruft das auf, wenn Sascha einen der drei Schalter
ausschaltet.

## Was ohne App-Änderung schon geht

Sobald der Server live ist, funktioniert per Sprache auch ohne Standort in der App: „Wie lange
brauche ich nach Potsdam?“ (ab Zuhause bzw. Heimatort), „Merk dir: Arbeit ist Rathausstraße 15“,
„Wann muss ich los?“, „Welche Orte kennst du?“. Ortserinnerungen werden angelegt, lösen aber erst
aus, wenn die App sie überwacht. Sarvis sagt das beim Anlegen dazu, solange kein Gerät
`kann_geofence` meldet.

## Fehlerfälle auf einen Blick

| Lage | Verhalten |
|---|---|
| App zu, Sascha fragt am Rechner „Wetter?“ | Server fragt das Handy nicht (Frage geht nur an das sprechende Gerät) → Heimatort |
| Schalter aus | `abgelehnt: "aus"`, Sarvis nimmt Zuhause/Heimatort und sagt es |
| kein GPS im Keller | `abgelehnt: "kein_fix"` oder letzter Fix mit ehrlichem `alter_s` |
| offline beim Laden | lokale Mitteilung kommt trotzdem, `ausgeloest` wird nachgereicht |
| Erinnerung inzwischen per Sprache gelöscht | `404` → lokal löschen |
| mehr als 90 Zonen | Server lehnt das Anlegen ab und sagt Sascha, er soll eine löschen |

## Prüfen

Server-Test (in-process, echter Endpunkt, simuliertes Handy am Draht):
`einsatz/standort_kamera_pruefen.py` → 41 von 41 bestanden am 06.12.2026. Fürs Feld gilt der
Fahrplan: Eine Ortserinnerung löst am echten Laden aus, und eine Losgeh-Warnung kommt vor einem
echten Termin.

Bitte mit einer `ANTWORT-APP-STANDORT-<datum>.md` bestätigen oder Fragen stellen.

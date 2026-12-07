# Änderung Server → App: Mitteilungen lesen und beantworten – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 19:56.**

**Stand: Server gebaut und getestet (Branch `etappe-mitteilungen`), noch NICHT live.** Sobald der
Server eingespielt ist, kommt hier ein Nachtrag. Bis dahin antwortet der laufende Server auf die
neuen Wege mit 404 und schickt `mitteilung_antworten` nicht. Fahrplan: Etappe 5 in
`FAHRPLAN-FUNKTIONEN-2026-12-06.md`.

## Worum es geht

- **„Was hab ich verpasst?“** Sarvis fasst WhatsApp, SMS, Signal, Telegram, Mails, verpasste
  Anrufe usw. zusammen: wer, wie viele, worum es geht.
- **„Antworte Tom, ich bin in 10 Minuten da.“** Sarvis liest Empfänger und Text vor. Nach „ja“
  geht die Antwort über die **Antwortfunktion der Mitteilung** (RemoteInput) raus, ohne die
  fremde App zu öffnen. Ist die Mitteilung weg, sagt Sarvis das ehrlich.
- **Wichtig-Regeln per Sprache:** „Sag mir sofort, wenn Mama schreibt“, „… wenn das Wort
  Baustelle vorkommt“. Der Server prüft das und meldet sich sofort (spricht, wenn ein Gerät
  offen ist, und schickt einen Push).
- **Morgen-Überblick:** neuer Abschnitt „Verpasst über Nacht“ mit Anzahl je App und Person und
  den wichtigen Absendern, **ohne** Nachrichtentext. Für die App ändert sich daran nichts.

## Grundregeln (gelten für alles unten)

1. **Sascha hat alle Apps freigegeben.** Die App liefert grundsätzlich jede Mitteilung ein,
   außer den Ausnahmen unten. Sascha kann in den Einstellungen einzelne Apps ausnehmen
   (Abschnitt 5).
2. **Nie eingeliefert werden** (die App filtert, der Server filtert zur Sicherheit noch einmal):
   - **Einmal-Codes**: TAN, 2FA, Anmelde-, Bestätigungs- und Sicherheitscodes. Erkennung auf
     dem Handy, Regel in Abschnitt 2. Solche Mitteilungen verlassen das Handy nie, auch nicht
     gekürzt.
   - **Sarvis' eigene Mitteilungen** (`de.techartist.sarvis`).
   - **Stille Systemmeldungen**: `FLAG_ONGOING_EVENT` oder `FLAG_FOREGROUND_SERVICE` (laufende
     Dienste, Navigation, Medienwiedergabe), Gruppen-Sammelmeldungen
     (`FLAG_GROUP_SUMMARY`), Kategorien `progress`, `service`, `transport`, `sys`, `status`,
     `navigation`, `stopwatch`, `workout`, `location_sharing`, Kanäle mit Wichtigkeit
     `IMPORTANCE_MIN` und die Pakete `android`, `com.android.systemui`,
     `com.android.providers.downloads`, `com.android.vending`, `com.google.android.gms`,
     `com.android.settings` (Laden, Downloads, Updates, USB …).
3. **Daten Dritter.** Der Server hält Mitteilungen **höchstens 48 Stunden** und übernimmt sie
   nie ins Gedächtnis, außer Sascha sagt es ausdrücklich. Die App speichert nur, was für
   Nachreichen und Antworten nötig ist (Abschnitt 3), und nichts länger als 48 Stunden.
4. **Nur an den eigenen Server**, über HTTPS mit dem Geräteschlüssel (`X-Sarvis-Schluessel`),
   wie `/standort` und `/kamera`. Nie an Dritte.
5. **Berechtigung erst bei der ersten Nutzung**, mit einem Satz, wofür. Vorher fragt die App
   nichts.
6. **Je Funktion ein Schalter** in den Einstellungen, neuer Abschnitt „Mitteilungen“:

| Schalter | Vorgabe | Braucht | Satz beim ersten Mal |
|---|---|---|---|
| Mitteilungen an Sarvis | aus (fragt Sascha vorher „Was hab ich verpasst?“, sagt Sarvis, dass der Zugriff in der App noch fehlt) | Benachrichtigungszugriff (`BIND_NOTIFICATION_LISTENER_SERVICE`, Systemeinstellung „Gerätezugriff auf Benachrichtigungen“) | „Damit Sarvis dir sagen kann, was du verpasst hast, braucht er Zugriff auf deine Benachrichtigungen. Sie gehen nur an deinen Server und werden dort nach 48 Stunden gelöscht; Einmal-Codes wie TANs bleiben auf dem Handy.“ |
| Antworten über Sarvis | an (wirkt nur, wenn der erste Schalter an ist) | – (kommt mit dem Zugriff) | – (Sarvis fragt vor jeder Antwort laut nach) |

   **Android warnt bei dieser Berechtigung deutlich.** Das ist normal, denn sie ist mächtig.
   Die App zeigt **vor** dem Sprung in die Systemeinstellung den Satz oben und darunter
   klein: „Android zeigt gleich eine deutliche Warnung. Du kannst den Zugriff jederzeit hier
   wieder ausschalten.“ Der Sprung: `Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS`
   mit der eigenen `ComponentName` (ab Android 11), sonst
   `Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS`.

   Ist ein Schalter aus, bleibt die Berechtigung ungenutzt. Schaltet Sascha „Mitteilungen an
   Sarvis“ aus, ruft die App `POST /mitteilungen/vergessen` (alles löschen, Abschnitt 5) und
   meldet `kann_mitteilungen` nicht mehr. Fehlt der Zugriff in der Systemeinstellung, steht im
   Schalter „Zugriff fehlt – antippen“.

## Anmeldung am Draht

In der Liste `kann` (siehe `DRAHT.md`, „Anmelden“) kommen zwei Fähigkeiten dazu:

| Fähigkeit | bedeutet | melden, wenn |
|---|---|---|
| `kann_mitteilungen` | „Ich liefere Mitteilungen ein.“ | Schalter „Mitteilungen an Sarvis“ an **und** Zugriff erteilt |
| `kann_mitteilung_antworten` | „Ich beantworte `mitteilung_antworten`.“ | zusätzlich Schalter „Antworten über Sarvis“ an |

Nicht auf Vorrat melden. Ändert sich ein Schalter oder der Zugriff, verbindet die App neu.
Ohne `kann_mitteilung_antworten` sagt Sarvis vor der Rückfrage, dass Antworten gerade nicht
geht, und fragt gar nicht erst.

## 1. Der Listener (nativ)

`NotificationListenerService`, eigener Dienst, eingetragen im Manifest mit
`android.permission.BIND_NOTIFICATION_LISTENER_SERVICE` und dem Intent-Filter
`android.service.notification.NotificationListenerService`.

- `onNotificationPosted(sbn)`: filtern (Grundregeln 1 und 2), dann in die Ausgangsschlange.
- `onNotificationRemoved(sbn, rankingMap, reason)`: als `entfernt` einreihen, mit Grund (Tabelle
  in Abschnitt 2).
- `onListenerConnected()`: einmal **Abgleich** (Abschnitt 2, `abgleich: true`) mit
  `getActiveNotifications()`.
- **Für Etappe 8 (Musik) jetzt schon so bauen**, dass derselbe Dienst später die laufende
  Wiedergabe liefern kann: `MediaSessionManager.getActiveSessions(ComponentName dieses
  Listeners)` braucht genau diesen Benachrichtigungszugriff. Den Listener also als eigene,
  wiederverwendbare Komponente mit getrennten „Verbrauchern“ anlegen (Mitteilungen jetzt,
  Medien später). **Medien-Steuerung jetzt nicht bauen.** Medien-Mitteilungen
  (`CATEGORY_TRANSPORT`, `MediaStyle`) werden für Etappe 5 weiter verworfen.

## 2. Einliefern: `POST /mitteilungen/einliefern`

```
POST /mitteilungen/einliefern
X-Sarvis-Schluessel: <Geräteschlüssel>
Content-Type: application/json
```

```json
{
  "mitteilungen": [
    {
      "schluessel": "0|com.whatsapp|1|tom@s.whatsapp.net|10123",
      "app": "com.whatsapp",
      "app_name": "WhatsApp",
      "kategorie": "msg",
      "titel": "Tom",
      "text": "Wir treffen uns um 19 Uhr",
      "unterhaltung": "Tom",
      "gruppe": false,
      "kann_antworten": true,
      "zeit": 1796583000000,
      "nachrichten": [
        { "von": "Tom", "text": "Bist du heute Abend dabei?", "zeit": 1796582500000 },
        { "von": "Tom", "text": "Wir treffen uns um 19 Uhr", "zeit": 1796583000000 }
      ]
    }
  ],
  "entfernt": [ { "schluessel": "0|com.whatsapp|1|paul@…", "grund": "angesehen" } ],
  "abgleich": false
}
```

| Feld | woher | Pflicht |
|---|---|---|
| `schluessel` | `sbn.key` (eindeutig je Mitteilung; Updates derselben Mitteilung haben denselben) | ja |
| `app` | `sbn.packageName` | ja |
| `app_name` | `PackageManager.getApplicationLabel` | ja |
| `kategorie` | `notification.category` (z. B. `msg`, `email`, `missed_call`, `call`, `social`), sonst leer | nein |
| `titel` | `EXTRA_TITLE` (bzw. `EXTRA_TITLE_BIG`) | ja |
| `text` | `EXTRA_TEXT` (bzw. `EXTRA_BIG_TEXT`), bei Mails Betreff + Anfang | nein |
| `unterhaltung` | `MessagingStyle.conversationTitle`, sonst `EXTRA_CONVERSATION_TITLE`, sonst `titel` | ja |
| `gruppe` | `MessagingStyle.isGroupConversation` bzw. `EXTRA_IS_GROUP_CONVERSATION` | nein |
| `kann_antworten` | es gibt eine `Notification.Action` mit `RemoteInput` (`getRemoteInputs() != null`, `allowFreeFormInput`) | ja |
| `zeit` | `sbn.postTime` (Millisekunden; der Server nimmt auch Sekunden) | ja |
| `nachrichten` | `MessagingStyle.messages` (bzw. `EXTRA_MESSAGES`), höchstens die **letzten 12**, je `von` (`sender.name`), `text`, `zeit` (ms) | nein |
| `laufend`, `still` | nur falls die App etwas ausnahmsweise doch schickt: dann `true` – der Server verwirft es | nein |

**Grenzen:** höchstens 200 Mitteilungen je Bündel, 1 MB je Anfrage, 2000 Zeichen je Text (der
Server kürzt). Bilder, Sprachnachrichten und Anhänge gehen **nicht** mit; die App schickt den
Platzhaltertext der fremden App („📷 Foto“, „Sprachnachricht (0:12)“).

**Einmal-Codes auf dem Handy erkennen** (vor dem Einreihen, je Nachricht und für Titel/Text):
Ein Text ist ein Code, wenn er **ein Codewort** und **eine Zahl mit 4 bis 8 Ziffern** enthält
(auch getrennt wie `123-456`, `551 203` oder mit Vorsatz wie `G-482913`).
Codewörter, Groß-/Kleinschreibung egal, als ganzes Wort:
`TAN`, `mTAN`, `smsTAN`, `pushTAN`, `photoTAN`, `chipTAN`, `OTP`, `2FA`, `PIN`, `Passcode`,
`Code`, `Einmalpasswort`, `Einmalcode`, und Zusammensetzungen aus `Bestätigungs-`,
`Sicherheits-`, `Verifizierungs-`, `Verifikations-`, `Anmelde-`, `Login-`, `Zugangs-`,
`Freigabe-`, `Authentifizierungs-`, `Aktivierungs-`, `Autorisierungs-`, `Prüf-`,
`Registrierungs-` mit `-code`, `-nummer`, `-pin`, `-kennwort`, `-passwort`; englisch
`verification/security/login/sign-in/one-time/confirmation/authentication/access/auth` +
`code/pin/password/passcode`. Eine Mitteilung, die **nur** aus Codes besteht, geht gar nicht
raus. Der Server prüft mit derselben Regel noch einmal (`sarvis/mitteilungen.einmal_code`);
lieber einmal zu viel verworfen als eine TAN auf dem Server.

**`entfernt[].grund`** aus `onNotificationRemoved(…, reason)`:

| reason | grund |
|---|---|
| `REASON_CLICK` | `angesehen` |
| `REASON_CANCEL`, `REASON_CANCEL_ALL` | `weggewischt` |
| `REASON_APP_CANCEL`, `REASON_APP_CANCEL_ALL`, `REASON_GROUP_SUMMARY_CANCELED` | `von_app` (z. B. auf dem PC gelesen) |
| sonst | `weg` |

Der Server behält entfernte Mitteilungen (für „was hab ich verpasst?“), weiß aber, dass man
auf sie nicht mehr antworten kann.

**`abgleich: true`**: Das Bündel ist **alles**, was gerade auf dem Handy steht
(`getActiveNotifications()`, gefiltert). Der Server markiert dann alles von diesem Gerät, was
nicht dabei ist, als „auf dem Handy weg“. Senden bei `onListenerConnected()`, nach jedem
`willkommen` am Draht und wenn Sascha den Schalter einschaltet. Bei mehr als 200 aktiven
Mitteilungen: die neuesten 200.

**Wann senden:** Gesammelt, **2 Sekunden** nach der letzten Änderung (Entprellen; WhatsApp
schickt pro Nachricht mehrere Updates), höchstens alle 2 Sekunden ein Bündel. Nicht länger
warten: Die Wichtig-Regeln sollen sofort greifen. Ohne Netz bleibt die Schlange auf dem Handy
(WorkManager, Netz-Bedingung, Wiederholung mit Backoff) und wird nachgereicht. Einträge, die
älter als 48 Stunden sind, verwirft die App ungesendet (der Server würde sie ohnehin
ablehnen).

**Antworten:**

| Antwort | Bedeutung | Was die App tut |
|---|---|---|
| `200 {"gut": true, "neu": 5, "aktualisiert": 0, "verworfen_codes": 0, "verworfen_system": 0, "zu_alt": 0, "wichtig": 1}` | angenommen | Bündel aus der Schlange löschen |
| `400 {"fehler": "…"}` | Aufbau falsch | Bündel verwerfen, Fehler ins App-Protokoll (ohne Inhalte) |
| `413` | zu groß | in kleinere Bündel teilen |
| `401` | wie überall | wie überall |

`verworfen_codes > 0` heißt: Die Code-Erkennung auf dem Handy hat etwas durchgelassen. Die
App schreibt das ins eigene Protokoll (nur die Zahl), damit wir die Regel nachschärfen.

## 3. Antworten: `mitteilung_antworten` am Draht

Server → App, **nur an das Gerät, das die Mitteilung eingeliefert hat**, und erst, nachdem
Sascha die laut vorgelesene Rückfrage („Soll ich Tom auf WhatsApp antworten: „Ich bin in 10
Minuten da“?“) bejaht hat:

```json
{ "art": "mitteilung_antworten", "nummer": "74c62c6fe525",
  "schluessel": "0|com.whatsapp|1|tom@s.whatsapp.net|10123",
  "text": "Ich bin in 10 Minuten da" }
```

Die App:

1. sucht die Mitteilung mit diesem `schluessel` unter `getActiveNotifications()`;
2. nimmt die Action mit `RemoteInput` (bei mehreren die mit `SEMANTIC_ACTION_REPLY`, sonst die
   erste mit freiem Text);
3. füllt den Text per `RemoteInput.addResultsToIntent(...)` in **alle** RemoteInputs der Action
   (Ergebnisschlüssel = `resultKey`), setzt `RemoteInput.setResultsSource(intent,
   RemoteInput.SOURCE_FREE_FORM_INPUT)` und ruft `action.actionIntent.send(context, 0, intent)`;
4. antwortet über den Draht wie jede andere Antwort:

```json
{ "art": "antwort", "nummer": "74c62c6fe525", "inhalt": { "ergebnis": "gesendet" } }
```

| `ergebnis` | wann | was Sarvis sagt |
|---|---|---|
| `gesendet` | `send()` ging ohne Fehler durch | „Gesendet an Tom auf WhatsApp: …“ |
| `weg` | Mitteilung nicht mehr aktiv oder keine Antwort-Action mehr da | „… ist auf dem Handy inzwischen weg – die Antwort ist nicht rausgegangen.“ |
| `aus` | Schalter „Antworten über Sarvis“ aus | „Antworten über Sarvis ist in der App ausgeschaltet.“ |
| `fehler` (+ `"grund": "…"`, kurz, ohne Inhalte) | `PendingIntent.CanceledException` o. Ä. | „Das Handy konnte nicht antworten …“ |

**Zeit:** Der Server wartet **12 Sekunden**. Keine Antwort → Sarvis sagt ehrlich, dass er nicht
weiß, ob die Antwort raus ist.

**Nicht** selbst eine eigene Mitteilung „Antwort gesendet“ zeigen; viele Messenger
aktualisieren ihre Mitteilung danach selbst. Die App zeigt im Gespräch 3 Sekunden einen kleinen
Hinweis „Antwort an Tom gesendet“.

**Was die App dafür aufhebt:** je aktiver Mitteilung nur, was `getActiveNotifications()` ohnehin
liefert. Keine eigene Kopie der Actions, keine Nachrichtentexte auf Vorrat.

## 4. Wichtig-Meldungen

Die Regeln legt Sascha per Sprache an („sag mir sofort, wenn Mama schreibt“), der Server prüft
jede neu eingelieferte Nachricht. Bei einem Treffer:

- **Push** wie bisher (`DRAHT.md`, „Benachrichtigungen“): `titel: "Wichtige Nachricht"`,
  `text: "Mama hat dir auf WhatsApp geschrieben."`, `art: "meldung"`. **Ohne Nachrichtentext**
  (Sperrbildschirm).
- **Gesprochen**, wenn ein Gerät verbunden ist, über den üblichen Weg „von selbst“
  („Mama schreibt dir auf WhatsApp: „Rufst du mich nachher an?““).
- Je Unterhaltung höchstens eine Meldung in 2 Minuten; ältere Nachrichten (Abgleich nach dem
  Verbinden) lösen nichts aus.

Für die App heißt das nur: **schnell einliefern** (2 s Entprellen). Nichts weiter zu bauen.

## 5. Einstellungen → Mitteilungen

```
GET  /mitteilungen/stand    → { "anzahl": 7, "je_app": {"WhatsApp": 3, "Messages": 2},
                                "je_paket": [ {"paket": "com.whatsapp", "name": "WhatsApp", "anzahl": 3}, … ],  (seit 07.12.)
                                "letzte_einlieferung": 1796583168.9, "verfaellt_ab": 1796755968.7,
                                "halten_stunden": 48, "verworfen_codes": 0, "regeln": 2 }
POST /mitteilungen/vergessen  {}                       → { "gut": true, "entfernt": 7 }
POST /mitteilungen/vergessen  { "app": "com.whatsapp" } → { "gut": true, "entfernt": 3 }
GET  /mitteilungen/regeln   → { "regeln": [ { "id": "6d213215", "person": "Mama", "wort": "",
                                "app": "", "angelegt": 1796583168.7, "text": "wenn Mama schreibt" } ] }
POST /mitteilungen/regel/loeschen  { "id": "6d213215" } → { "gut": true } · 404
```

Alle mit `X-Sarvis-Schluessel`. Darstellung im Hausstil, keine Standardliste:

- **Kopf**: die zwei Schalter (Tabelle oben) und darunter eine Zeile „Auf dem Server: 7
  Mitteilungen der letzten 48 Stunden“ mit Knopf **„Jetzt löschen“** (→ `vergessen` ohne
  `app`, mit „Rückgängig“-Leiste 3 s, erst danach der POST).
- **Apps ausnehmen**: Karte „Ausgenommene Apps“ mit den Apps, die in den letzten 48 h
  Mitteilungen hatten (aus `je_app` + lokal bekannte Paketnamen), je mit Schalter. Wird eine
  App ausgenommen, liefert die App von ihr nichts mehr ein und ruft `POST
  /mitteilungen/vergessen {"app": "<paket>"}`. Die Liste lebt **auf dem Handy** (der Server
  sieht ausgenommene Apps ohnehin nie).
- **Wichtig-Regeln**: je Regel eine Karte mit dem `text` groß („wenn Mama schreibt“), Löschen
  per Wischen mit „Rückgängig“-Leiste (3 s), dann `regel/loeschen`. Angelegt wird per Sprache;
  ein Formular ist nicht nötig. Leere Liste: „Sag zum Beispiel: Sag mir sofort, wenn Mama
  schreibt.“
- Klein darunter: „Einmal-Codes (TAN, Anmeldecodes) bleiben immer auf dem Handy.“

## Fehlerfälle auf einen Blick

| Lage | Verhalten |
|---|---|
| Zugriff in der Systemeinstellung entzogen | `kann_mitteilungen` nicht melden, Schalter zeigt „Zugriff fehlt – antippen“ |
| offline | Schlange auf dem Handy, nachreichen; Einträge > 48 h verwerfen |
| Mitteilung inzwischen weggewischt | `ergebnis: "weg"`; meist weiß es der Server schon vorher aus `entfernt` und fragt gar nicht erst |
| Sascha spricht am Rechner, Handy verbunden | Antwort geht trotzdem an das Handy mit der Mitteilung (nicht an das sprechende Gerät) |
| Handy nicht verbunden | Server fragt nicht, sagt „nicht verbunden“ |
| Code rutscht durch | Server verwirft ihn, `verworfen_codes` in der Antwort > 0 |
| Messenger ohne Antwortfunktion (z. B. manche Mail-Apps) | `kann_antworten: false` → Sarvis sagt, dass es dort nicht geht |

## Prüfen

Server-Test (in-process, echter Endpunkt, simuliertes Handy am Draht, keine echten Pushes):
`einsatz/mitteilungen_pruefen.py` → 60 von 60 bestanden am 06.12.2026 (einliefern, Codes und
Systemmeldungen verworfen, Wichtig-Regel spricht bzw. pusht ohne Text, zeigen gruppiert,
beantworten mit „gesendet“/„weg“/„aus“, Hindernis vor der Rückfrage, Verfall nach 48 h,
Überblick-Abschnitt ohne Volltext). Fürs Feld: eine echte WhatsApp von Sascha an sich selbst
über ein zweites Gerät, „Was hab ich verpasst?“, „Antworte …“, und eine Wichtig-Regel.

Bitte mit einer `ANTWORT-APP-MITTEILUNGEN-<datum>.md` bestätigen oder Fragen stellen.

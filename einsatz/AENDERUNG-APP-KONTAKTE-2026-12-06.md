# Änderung Server → App: Kontakte, Anrufen, SMS, Geburtstage – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 19:57.**

**Stand: Server gebaut und getestet (Branch `etappe-kontakte`), noch NICHT live.** Sobald der
Server eingespielt ist, kommt hier ein Nachtrag. Bis dahin antwortet der laufende Server auf die
neuen Wege mit 404 und schickt die neuen Draht-Arten nicht. Fahrplan: Etappe 6 in
`FAHRPLAN-FUNKTIONEN-2026-12-06.md`.

## Worum es geht

- **„Ruf Mama an“**: Das Handy startet den Anruf. Vorher fragt Sarvis in Klartext nach („Soll ich
  Mama (Maria Müller, mobil: 0171 234 56 78) anrufen?“). Hat Mama zwei Nummern, fragt er zuerst
  „Mama hat zwei Nummern: mobil oder Festnetz?“.
- **„Schick Tom per SMS meine Adresse“**: Sarvis liest Empfänger und Text vor, nach „ja“ sendet
  das Handy die SMS.
- **„Wann hat Lisa Geburtstag?“** Geburtstage kommen außerdem in den Morgen-Überblick: am Tag
  selbst und eine Woche vorher.
- Sarvis kennt Personen aus den Handy-Kontakten und verbindet sie mit seinem Gedächtnis.
  Spitznamen wie „Mama“ lernt er per Sprache („Mama ist Maria Müller“).

WhatsApp gehört **nicht** hierher, sondern zu Etappe 5 (Benachrichtigungen). Hier geht es nur um
SMS und Anrufe.

## Grundregeln

1. **Nur an den eigenen Server, nur drei Felder.** Je Kontakt gehen Name, Nummern (mit Art) und
   Geburtstag raus, sonst nichts: keine Adressen, Mails, Fotos, Notizen, Firmen, Gruppen. Der
   Server verwirft alles andere, schick es trotzdem gar nicht erst.
2. **Berechtigung erst bei der ersten Nutzung**, mit einem Satz, wofür (Tabelle unten). Vorher
   fragt die App nichts.
3. **Je Funktion ein Schalter** in den Einstellungen, neuer Abschnitt „Kontakte und Telefon“:

| Schalter | Vorgabe | Braucht | Satz beim ersten Mal |
|---|---|---|---|
| Kontakte abgleichen | an | `READ_CONTACTS` | „Damit Sarvis weiß, wen du mit „Mama“ oder „Tom“ meinst, schickt die App Namen, Telefonnummern und Geburtstage deiner Kontakte an deinen Server.“ |
| Anrufen | an | `CALL_PHONE` | „Damit Sarvis auf Zuruf jemanden für dich anrufen kann, braucht die App die Erlaubnis für Anrufe.“ |
| SMS senden | an | `SEND_SMS` | „Damit Sarvis nach deinem Ja eine SMS für dich schicken kann, braucht die App die Erlaubnis für SMS.“ |

   Die Berechtigung wird **im Moment der ersten Nutzung** angefragt: `READ_CONTACTS` beim ersten
   Öffnen des Abschnitts „Kontakte und Telefon“ oder beim ersten `anruf_starten`/`sms_senden`
   (dann braucht Sarvis die Kontakte ohnehin), `CALL_PHONE` beim ersten `anruf_starten`,
   `SEND_SMS` beim ersten `sms_senden`. Lehnt Sascha ab, fragt die App nicht bei jeder
   Gelegenheit neu. Im Schalter steht dann „Berechtigung fehlt – antippen“.
4. **Kein zweites Nachfragen am Handy.** Sarvis hat schon laut gefragt und ein Ja bekommen. Die
   App startet den Anruf bzw. sendet die SMS direkt.

## Anmeldung am Draht

In der Liste `kann` (siehe `DRAHT.md`, „Anmelden“) kommen drei Fähigkeiten dazu:

| Fähigkeit | bedeutet | melden, wenn |
|---|---|---|
| `kann_anrufen` | „Ich führe `anruf_starten` aus.“ | Schalter „Anrufen“ an (auch wenn die Berechtigung noch fehlt, dann fragt die App beim ersten Mal) |
| `kann_sms` | „Ich führe `sms_senden` aus.“ | Schalter „SMS senden“ an |
| `kann_kontakte` | „Ich gleiche die Kontakte ab.“ | Schalter „Kontakte abgleichen“ an und Berechtigung erteilt |

Nicht auf Vorrat melden. Ändert sich ein Schalter, verbindet die App neu. **Der Server schickt
Anruf und SMS nur an das Gerät, mit dem Sascha gerade spricht**, und nur, wenn es die Fähigkeit
gemeldet hat. Spricht Sascha am Rechner, sagt Sarvis „Anrufen geht nur über das Handy“.

## 1. Kontakte abgleichen

### Vollständig beim ersten Mal, danach nur Änderungen

```
POST /kontakte/abgleich
X-Sarvis-Schluessel: <Geräteschlüssel>
{
  "voll": true,
  "kontakte": [
    { "id": "0r1-2E4C3A",
      "name": "Maria Müller",
      "nummern": [ { "nummer": "+49 171 2345678", "art": "mobil" },
                   { "nummer": "030 1234567", "art": "festnetz", "etikett": "" } ],
      "geburtstag": "1959-12-07" }
  ],
  "geloescht": []
}
```

| Feld | Inhalt |
|---|---|
| `id` | `ContactsContract.Contacts.LOOKUP_KEY` (stabil über Zusammenführungen). Nur zum Wiederfinden, wird Sascha nie gezeigt |
| `name` | `DISPLAY_NAME_PRIMARY` |
| `nummern[].nummer` | `Phone.NUMBER`, so wie im Telefonbuch. Genau diese Zeichenfolge kommt beim Anruf zurück |
| `nummern[].art` | aus `Phone.TYPE`: `TYPE_MOBILE` → `mobil`, `TYPE_HOME` → `festnetz`, `TYPE_WORK`/`TYPE_WORK_MOBILE` → `arbeit`, alles andere → `sonst` |
| `nummern[].etikett` | optional, bei `TYPE_CUSTOM` das `Phone.LABEL` („Oma Garten“) |
| `geburtstag` | aus `Event.TYPE_BIRTHDAY`, `Event.START_DATE`: `JJJJ-MM-TT`, oder `--MM-TT` ohne Jahr. Kein Geburtstag: Feld weglassen |

Höchstens 10 Nummern je Kontakt, höchstens 10 000 Kontakte. Gleiche Nummern eines Kontakts
(dieselbe Nummer aus zwei Konten) einmal schicken.

- **`"voll": true`** ersetzt alles, was der Server von **diesem Gerät** hat.
- **`"voll": false`** (oder weglassen): `kontakte` sind neue oder geänderte (immer der ganze
  Kontakt mit allen Nummern), `geloescht` sind `id`s, die es nicht mehr gibt.
- Größe: Eine Anfrage darf höchstens 4 MB haben. Bei sehr vielen Kontakten den ersten Teil mit
  `voll: true` schicken, die weiteren mit `voll: false`.

Antworten:

| Antwort | Bedeutung | App tut |
|---|---|---|
| `200 {"gut": true, "anzahl": 312, "neu": 3, "geaendert": 1, "geloescht": 0, "verworfen": 0, "stand": 1796583245.6}` | übernommen | `stand` und Zeitpunkt merken |
| `409 {"gut": false, "voll_noetig": true, …}` | Server kennt dieses Gerät nicht (z. B. nach Löschen) | sofort vollständig abgleichen |
| `413 {"gut": false, "fehler": "…"}` | zu viele Kontakte | nichts, im Schalter „zu viele Kontakte“ zeigen |
| `400` | Liste kaputt | Fehler ins eigene Log |
| `401` | wie überall | wie überall |

`verworfen` zählt Einträge ohne `id` oder `name`.

### Wann abgleichen

- Erster Abgleich: direkt nach erteilter `READ_CONTACTS`-Berechtigung, vollständig.
- Danach: beim App-Start und einmal täglich per WorkManager (mit Netz-Bedingung), plus ein
  `ContentObserver` auf `ContactsContract.Contacts.CONTENT_URI`, entprellt auf 30 s.
- Änderungen finden: `Contacts.CONTACT_LAST_UPDATED_TIMESTAMP` > letzter Abgleich; gelöschte
  über `ContactsContract.DeletedContacts` (`CONTACT_DELETED_TIMESTAMP` > letzter Abgleich). Die
  App merkt sich, welche `id`s sie geschickt hat. Gelöschte, die nicht mehr in `DeletedContacts`
  stehen (Android hält sie 30 Tage), fallen beim täglichen Lauf durch den Mengenvergleich auf.
- Vor dem Abgleich `GET /kontakte/stand` fragen. Kommt `voll_noetig: true`, vollständig
  abgleichen:

```
GET /kontakte/stand   → { "anzahl": 312, "zuletzt": 1796583245.6, "voll_noetig": false }
```

### Löschen

```
POST /kontakte/loeschen  { }                          → { "gut": true, "geloescht": 312 }
POST /kontakte/loeschen  { "spitznamen": true }       → auch die gemerkten Spitznamen
POST /kontakte/loeschen  { "alle_geraete": true }     → die Kopien aller Geräte
```

- Schaltet Sascha „Kontakte abgleichen“ aus, ruft die App `POST /kontakte/loeschen` mit `{}`
  auf und meldet `kann_kontakte` nicht mehr.
- In den Einstellungen gibt es zusätzlich den Knopf **„Kopie auf dem Server löschen“** (mit
  „Rückgängig“-Leiste 3 s, danach der POST mit `{"spitznamen": true}`). Danach steht der
  Schalter auf aus.
- Per Sprache („lösch meine Kontakte vom Server“) löscht Sarvis nach Rückfrage selbst und
  schickt an alle Geräte:

```json
{ "art": "kontakte_geloescht" }
```

  Die App stellt dann den Schalter „Kontakte abgleichen“ auf **aus** (sonst wäre die Kopie beim
  nächsten Start wieder da) und zeigt kurz „Die Kontakt-Kopie auf dem Server ist gelöscht“.

### Spitznamen ansehen (Einstellungen → Kontakte und Telefon)

```
GET  /kontakte/spitznamen          → { "spitznamen": [ { "spitzname": "Mama", "name": "Maria Müller", "seit": 1796583245.6 } ] }
POST /kontakte/spitznamen/loeschen   { "spitzname": "Mama" } → { "gut": true } · 404
```

Darstellung im Hausstil, keine Standardliste: je Spitzname eine kleine Karte, groß
„Mama“, darunter „Maria Müller“. Löschen per Wischen mit „Rückgängig“-Leiste (3 s), erst danach
der POST. Angelegt wird per Sprache („Mama ist Maria Müller“), ein Formular braucht es nicht.
Darüber steht eine Zeile „312 Kontakte abgeglichen, zuletzt heute 9:14“ (aus `GET /kontakte/stand`).

## 2. Anruf starten: `anruf_starten`

Server → App, nur an das Gerät, mit dem Sascha gerade spricht, **nach** Saschas Ja:

```json
{ "art": "anruf_starten", "nummer": "58e62eb7c4d4",
  "rufnummer": "+49 171 2345678", "name": "Maria Müller", "nummernart": "mobil" }
```

`nummer` ist wie immer die Kennung der Frage (für die Antwort), **`rufnummer`** ist die zu
wählende Nummer, genau so, wie sie im Telefonbuch steht (oder diktiert wurde). `name` kann leer
sein (diktierte fremde Nummer).

Ausführen:

1. Schalter „Anrufen“ aus → `aus`.
2. `CALL_PHONE` fehlt: Ist die App sichtbar, jetzt fragen (Satz aus der Tabelle). Erteilt →
   weiter mit 3. Abgelehnt oder App nicht sichtbar → **Wählansicht öffnen** (`ACTION_DIAL` mit
   `tel:`-Uri, braucht keine Berechtigung) und `gewaehlt` antworten.
3. `TelecomManager.placeCall(Uri.fromParts("tel", rufnummer, null), Bundle())`. Das geht auch,
   wenn die App im Hintergrund ist (anders als `startActivity(ACTION_CALL)`, das Android 10+ aus
   dem Hintergrund blockt). → `gestartet`.
4. **Sarvis sofort still:** laufende Wiedergabe stoppen (`ton_stopp` lokal), Mikrofon für den
   Dauerstrom freigeben, solange das Telefonat läuft (`TelephonyManager`-Rückruf
   `CALL_STATE_OFFHOOK` → horchen aus, `CALL_STATE_IDLE` → wieder an). Sonst spricht Sarvis ins
   Gespräch oder hört es mit.

App → Server:

```json
{ "art": "antwort", "nummer": "58e62eb7c4d4", "inhalt": { "ergebnis": "gestartet" } }
```

| `ergebnis` | Bedeutung | Sarvis sagt |
|---|---|---|
| `gestartet` | Anruf läuft (`placeCall` ohne Ausnahme) | nichts oder ein Wort |
| `gewaehlt` | Wählansicht offen, Sascha muss nur noch tippen | „Tipp nur noch auf Anrufen.“ |
| `abgelehnt` | Sascha hat am Handy abgebrochen (z. B. im Berechtigungsdialog „Abbrechen“ und auch die Wählansicht verworfen) | „Abgebrochen.“ |
| `aus` | Schalter aus | wo er es einschaltet |
| `keine_berechtigung` | Berechtigung fehlt und keine Wählansicht möglich | dass die App beim nächsten Mal fragt |
| `fehlgeschlagen` | Ausnahme, optional `"grund": "…"` (kurz, ohne Nummer) | den Grund |

**Zeit:** Der Server wartet **15 Sekunden**. Antworte, sobald `placeCall` zurückkehrt, nicht
erst, wenn abgenommen wird.

## 3. SMS senden: `sms_senden`

Server → App, nur an das sprechende Gerät, **nach** Saschas Ja:

```json
{ "art": "sms_senden", "nummer": "312a2c8a74ed",
  "rufnummer": "+49 171 2345678", "name": "Maria Müller",
  "text": "Meine Adresse ist Musterstraße 5, 10115 Berlin." }
```

`text` ist höchstens 1500 Zeichen lang.

Ausführen:

1. Schalter „SMS senden“ aus → `aus`.
2. `SEND_SMS` fehlt: Ist die App sichtbar, jetzt fragen. Abgelehnt oder nicht sichtbar → SMS als
   **Entwurf** öffnen (`ACTION_SENDTO` mit `smsto:`-Uri und `sms_body`, braucht keine
   Berechtigung) und `entwurf` antworten.
3. `SmsManager` (Standard-SIM bzw. `SubscriptionManager.getDefaultSmsSubscriptionId()`),
   `divideMessage` + `sendMultipartTextMessage` mit `sentIntents`. Auf das Ergebnis **aller
   Teile** warten (höchstens 20 s), dann antworten: alle `RESULT_OK` → `gesendet`, sonst
   `fehlgeschlagen` mit `grund` (`kein Netz` bei `RESULT_ERROR_NO_SERVICE`, `Flugmodus` bei
   `RESULT_ERROR_RADIO_OFF`, sonst `Fehler <Code>`).
4. Die SMS soll im Verlauf der SMS-App des Handys erscheinen. Ab Android 4.4 schreibt das System
   sie bei Nicht-Standard-Apps selbst in den Verlauf. Prüfen und nichts zusätzlich schreiben.

App → Server:

```json
{ "art": "antwort", "nummer": "312a2c8a74ed", "inhalt": { "ergebnis": "gesendet", "teile": 1 } }
```

| `ergebnis` | Bedeutung |
|---|---|
| `gesendet` | alle Teile vom Netz bestätigt (`teile` = Anzahl) |
| `entwurf` | Berechtigung fehlt, die SMS liegt fertig in der SMS-App, Sascha muss nur noch senden |
| `abgelehnt` | Sascha hat am Handy abgebrochen |
| `aus` | Schalter aus |
| `keine_berechtigung` | Berechtigung fehlt, kein Entwurf möglich |
| `fehlgeschlagen` | mit `grund` |

**Zeit:** Der Server wartet **25 Sekunden**. Kommt in der Zeit nichts, sagt Sarvis „ob die SMS
raus ist, weiß ich nicht“ und sendet **nicht** noch einmal. Die App sendet eine einmal
angestoßene SMS deshalb auch nie von selbst ein zweites Mal.

Hinweis: Die App wird per APK installiert, nicht über den Play Store. Die Play-Regeln für
`SEND_SMS`/`CALL_PHONE` greifen daher nicht. Trotzdem gilt: Die App sendet SMS und startet Anrufe
**nur** auf diese zwei Draht-Arten hin, nie von sich aus.

## 4. Sichtbar machen

- Nach `gestartet`/`gesendet` zeigt das Gespräch eine kleine Zeile mit Telefon- bzw.
  Briefsymbol: „Anruf an Maria Müller gestartet“ / „SMS an Maria Müller gesendet“. Die Zeile
  wird nicht gespeichert, der Verlauf hat ohnehin Sarvis' Satz.
- Die Rückfrage („Soll ich Mama … anrufen?“) kommt wie jede andere als Karte mit Ja/Nein
  (`DRAHT.md`, Rückfrage). Bei langen SMS steht der ganze Text auf der Karte („Ganzer Text: …“).

## 5. Geburtstage

Für die App gibt es hier nichts zu bauen. Die Geburtstage stehen im Überblick als eigener
Abschnitt „Geburtstage“ (am Tag selbst und eine Woche vorher, abends für morgen). Die
Push-Mitteilung nennt sie („Geburtstag: Mama“). Quelle sind die abgeglichenen Handy-Kontakte und
Saschas Google-Kontakte.

## Was ohne App-Änderung schon geht

Sobald der Server live ist: „Wann hat Lisa Geburtstag?“, „Welche Nummer hat Tom?“ und die
Geburtstage im Überblick, allerdings nur aus den **Google**-Kontakten. Auch „Mama ist Maria
Müller“ geht schon. Anruf und SMS sagen ehrlich „geht nur über das Handy“, bis die App
`kann_anrufen`/`kann_sms` meldet. Der Anrufbeantworter erkennt Anrufer zusätzlich an den
Handy-Kontakten, sobald diese abgeglichen sind.

## Fehlerfälle auf einen Blick

| Lage | Verhalten |
|---|---|
| Sascha spricht am Rechner: „Ruf Mama an“ | Server schickt nichts ans Handy. Sarvis: „Anrufen geht nur über das Handy …“ |
| zwei Toms | Sarvis fragt „Meinst du Tom Becker oder Tom Schulz?“, erst danach die Ja-Frage |
| Mama mobil + Festnetz | Sarvis fragt „Mama hat zwei Nummern: mobil oder Festnetz?“ |
| SMS an jemanden mit Handy- und Festnetznummer | geht ohne Gegenfrage an die Handynummer |
| `CALL_PHONE` abgelehnt | Wählansicht (`gewaehlt`) |
| `SEND_SMS` abgelehnt | Entwurf (`entwurf`) |
| kein Netz beim SMS-Senden | `fehlgeschlagen`, `grund: "kein Netz"` |
| Server hat die Kopie verloren oder gelöscht | `409 voll_noetig` bzw. `stand.voll_noetig` → voll abgleichen (außer der Schalter ist aus) |
| Kontakt ohne Nummer | Sarvis sagt es, kein Draht-Befehl |

## Prüfen

Server-Test (in-process, echter Endpunkt, simuliertes Handy am Draht, erfundene Kontakte, kein
echter Anruf, keine echte SMS): `einsatz/kontakte_pruefen.py` → 49 von 49 bestanden am
06.12.2026. Dazu `einsatz/rueckfragen_pruefen.py` → 0 unlesbare Rückfragen. Fürs Feld gilt der
Fahrplan: ein echter Anruf und eine echte SMS an Sascha selbst, vom Handy aus per Sprache.

Bitte mit einer `ANTWORT-APP-KONTAKTE-<datum>.md` bestätigen oder Fragen stellen.

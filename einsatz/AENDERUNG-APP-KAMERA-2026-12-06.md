# Änderung Server → App: Kamera mit Verstand – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 19:5x (zusammengeführt und neu gestartet).**

**Stand: Server gebaut und getestet (Branch `etappe-sehen`), noch NICHT live.** Sobald der
Server eingespielt ist, kommt hier ein Nachtrag. Fahrplan: Etappe 4 in
`FAHRPLAN-FUNKTIONEN-2026-12-06.md`.

## Worum es geht

Sascha hält das Handy auf etwas und fragt:

| Frage | Was passiert |
|---|---|
| „Was ist das?“ | Sarvis sieht das Foto an und erklärt. |
| „Lies mir das vor“ | Sarvis liest den Text vor. Offline liest die App selbst (ML Kit + Android-Stimme). |
| „Übersetz das“ | Die Übersetzung liegt **über dem Foto**, je Textblock an seiner Stelle, und Sarvis sagt den Kern. |
| Typenschild | Gerät, Baujahr, dazu ein Blatt mit Links zu Anleitung und Ersatzteilen. Auf Wunsch legt Sarvis das Gerät mit Foto an einem Objekt (Raumscan) ab, aber nur nach Rückfrage. |
| Brief | Sarvis nennt Absender und Inhalt und fragt, ob er ihn ins Archiv legen soll. |

**Ein Bild geht nur mit einer Frage an den Server.** Wird nichts gefragt, bleibt es auf dem
Handy. Auch die App speichert Fotos nicht in der Galerie, außer Sascha tippt „Speichern“. Auf
dem Server liegt ein Foto nur im Arbeitsspeicher und ist nach **10 Minuten weg**. Dauerhaft
gespeichert wird es nur, wenn Sascha die Ablage bestätigt.

## Berechtigung und Schalter

- Die Kamera-Berechtigung ist schon da. Fehlt sie, fragt die App beim ersten Öffnen der
  Kamera-Ansicht: „Sarvis braucht die Kamera, damit du ihm Dinge zeigen kannst. Fotos gehen nur
  an deinen eigenen Server und nur, wenn du etwas fragst.“
- Einstellungen → „Kamera“, zwei Schalter:

| Schalter | Vorgabe | bedeutet |
|---|---|---|
| Kamera auf Zuruf | an | Sarvis darf die Kamera-Ansicht öffnen und auslösen, wenn Sascha „schau mal“ sagt (`kamera_ausloesen`, siehe unten). Aus → die App antwortet `abgelehnt: "aus"`. |
| Text auf dem Handy erkennen | an | ML Kit läuft in der Kamera-Ansicht mit, für Offline-Vorlesen und für die Übersetzung über dem Foto. |

## Anmeldung am Draht

In `kann` kommt `kann_kamera` dazu. Die App meldet es, wenn „Kamera auf Zuruf“ an ist. Ohne
diese Fähigkeit löst der Server nie aus, sondern sagt Sascha, er soll die Kamera in der App
öffnen.

## 1. Kamera-Ansicht

- **Einstieg:** Kamera-Knopf neben dem Eingabefeld im Gespräch. Außerdem öffnet sie sich von
  selbst bei `kamera_ausloesen`, wenn die App sichtbar ist.
- **Vollbild-Vorschau** (CameraX) mit großem Auslöser unten. Darüber drei Schnellknöpfe: **Was
  ist das?**, **Vorlesen**, **Übersetzen**. Dazu das Mikrofon wie im Gespräch und ein kleines
  Textfeld.
- **Auslösen** per Knopf, per Schnellknopf (löst aus **und** schickt die Frage) oder auf
  Zuruf (Abschnitt 3).
- Nach dem Auslösen bleibt das **Foto stehen**, eingefroren, statt der Vorschau. Darauf
  erscheinen später die Übersetzung und das Ergebnis. „Neu“ geht zurück zur Vorschau, „Fertig“
  schließt.
- **Hausstil:** dunkles Glas, die Schnellknöpfe als Chips, kein Standard-Kameralayout.

### Texterkennung auf dem Gerät (ML Kit)

- `com.google.mlkit:text-recognition` (lateinische Schrift, **gebündelt**, nicht über die
  Play-Dienste). Damit läuft die Texterkennung offline.
- Erkannt wird auf dem **ausgelösten Foto**, nicht auf jedem Vorschaubild, das schont den Akku.
- Daraus entstehen zwei Felder für den Server (Abschnitt 2): `text` (der ganze Text) und
  `bloecke`, die ML-Kit-`TextBlock`s mit ihrem Rahmen.
- **Offline-Vorlesen:** Ist der Server nicht erreichbar oder tippt Sascha „Vorlesen“, ohne dass
  Netz da ist, liest die App `text` mit der Android-Sprachausgabe (`TextToSpeech`, `de-DE`, bei
  englischem Text `en`) selbst vor. Mit Netz geht „Vorlesen“ an Sarvis (seine Stimme), und
  `text` wird mitgeschickt.

## 2. Foto schicken: `POST /kamera`

```
POST /kamera
X-Sarvis-Schluessel: <Geräteschlüssel>
Content-Type: multipart/form-data

bild     (Datei, Pflicht)  JPEG, längste Kante höchstens 2048 px, Qualität 85
frage    (optional)        "Was ist das?" – getippt oder vom Schnellknopf
nummer   (optional)        nur als Antwort auf kamera_ausloesen
text     (optional)        ML-Kit-Text, höchstens 8000 Zeichen
bloecke  (optional)        JSON: [{"text": "NOTICE TO ALL VISITORS", "box": [x, y, b, h]}, …]
```

- `box` ist **relativ zum geschickten Bild** (0 bis 1, nach dem Drehen): links, oben, Breite,
  Höhe. Höchstens 80 Blöcke.
- **EXIF entfernen**, vor allem den GPS-Punkt. Der Server kodiert ohnehin neu und wirft EXIF
  weg, aber ein Foto vom Brief soll nicht einmal unterwegs verraten, wo es aufgenommen wurde.
- Grenze: **12 MB** (sonst `413`). JPEG, PNG oder WebP. HEIC nimmt der Server nicht.

Drei Fälle, je nach Feldern:

| Fall | Was der Server tut |
|---|---|
| `frage` gesetzt | Die Frage geht wie ein getippter Zuruf ins Gespräch (sie erscheint als Saschas Zeile). Sarvis sieht, dass ein Foto da ist, und holt es sich. Die Antwort kommt wie jede andere über den Draht (Text, Ton, ggf. Blatt). |
| `nummer` gesetzt | Antwort auf `kamera_ausloesen`. Das wartende Werkzeug bekommt das Bild sofort. |
| keins von beiden | Das Foto liegt 3 Minuten als „Foto von eben“ bereit. Die Frage kommt gleich als Sprache über den Draht (Abschnitt 3). |

Antworten:

| Antwort | Bedeutung |
|---|---|
| `200 {"gut": true, "bild": "k4ddf410e05", "bis": 1796582837.5, "frage_gestellt": true}` | Frage ist im Gespräch |
| `200 {…, "angenommen": true}` | Antwort auf `kamera_ausloesen` angekommen |
| `200 {…, "angenommen": false, "spaet": true}` | `nummer` kam zu spät (Sarvis hat nach 45 s aufgegeben). Das Foto liegt trotzdem als „Foto von eben“ bereit. |
| `200 {…, "wartet_auf_frage": true}` | Fall 3 |
| `400` | kein Feld `bild`, kein multipart, `bloecke` kein JSON |
| `413 {"fehler": "zu gross", "hoechstens": 12582912}` | zu groß |
| `415 {"fehler": "…"}` | kein Bild bzw. HEIC |
| `401` | wie überall |

`bild` merkt sich die App für die Überlagerung (Abschnitt 4) und fürs Verwerfen.

**Verwerfen:** Schließt Sascha die Ansicht mit „Fertig“, schickt die App
`POST /kamera/verwerfen {"bild": "<kennung>"}` → `{"gut": true, "verworfen": 1}`. Dann ist das
Foto auch vor Ablauf der 10 Minuten vom Server weg, außer Sascha hat vorher „ablegen“
bestätigt.

## 3. „Schau mal“ – auslösen auf Zuruf

Zwei Wege, beide nötig:

**a) Die Kamera-Ansicht ist offen, Sascha spricht.** Die App löst in dem Moment aus, in dem er
die Sprechtaste drückt bzw. das Weckwort fällt. Dann schickt sie **zuerst** das Foto ohne
`frage` (Fall 3) und **danach** die Aufnahme wie gewohnt als `sprache` über den Draht. Der
Server verbindet beides: Das Foto liegt bereit, wenn die Frage ankommt.

**b) Sarvis will sehen.** Sagt Sascha „schau mal“ oder „was ist das“, ohne dass ein Foto da
ist, schickt der Server an das sprechende Gerät:

```json
{ "art": "kamera_ausloesen", "nummer": "d6c6824ab48d", "grund": "Halt die Kamera auf das Typenschild" }
```

Die App:

1. Schalter „Kamera auf Zuruf“ aus → Draht-Antwort
   `{"art": "antwort", "nummer": "…", "inhalt": {"abgelehnt": "aus"}}`.
2. App nicht sichtbar (Android erlaubt die Kamera im Hintergrund nicht) →
   `{"abgelehnt": "nicht_sichtbar"}`.
3. Sonst: Kamera-Ansicht öffnen, `grund` als Hinweis oben einblenden, **3-Sekunden-Countdown**
   (Ton „tick“) zum Zielen, dann auslösen. Tippen auf den Auslöser löst sofort aus.
4. Foto per `POST /kamera` mit `nummer` (Text/Blöcke wie immer dazu).
5. „Abbrechen“ → `{"abgelehnt": "abgebrochen"}`; Kamera belegt → `{"abgelehnt": "beschaeftigt"}`;
   Berechtigung fehlt und Sascha lehnt ab → `{"abgelehnt": "keine_berechtigung"}`.

Der Server wartet **45 Sekunden** und sagt danach ehrlich, dass kein Foto kam.

## 4. Übersetzung über dem Foto

Hat die App `bloecke` mitgeschickt und Sascha will eine Übersetzung, kommt am Draht:

```json
{ "art": "kamera_ueberlagerung", "bild": "k4ddf410e05", "sprache": "Deutsch",
  "bloecke": [ { "box": [0.08, 0.12, 0.7, 0.08], "text": "HINWEIS AN ALLE BESUCHER",
                 "original": "NOTICE TO ALL VISITORS" } ] }
```

Die App legt jeden übersetzten Text **in seinen Rahmen** auf das eingefrorene Foto: dunkles
Glas, weißer Text, Schriftgröße so, dass er in den Rahmen passt (notfalls zweizeilig und
kleiner). Ein Tipp auf einen Block zeigt kurz das Original. Gehört `bild` nicht zum gerade
gezeigten Foto, verwirft die App die Nachricht.

Ohne `bloecke` (z. B. am Rechner oder mit ausgeschalteter Texterkennung) kommt die Übersetzung
als normales Markdown-Blatt, ohne App-Änderung.

## 5. Ablegen – nur nach Rückfrage

Läuft vollständig über das Gespräch, **die App muss nichts bauen.** Sarvis fragt in Klartext
über die vorhandene Rückfrage, zum Beispiel:

- „Soll ich das Foto von eben als „Brief Finanzamt Grundsteuer 2027“ ins Archiv legen?“
- „Soll ich das Typenschild „Vaillant ecoTEC plus VC 206/5-5“ mit Foto bei „Borussiastr 62a“,
  Keller ablegen?“

Erst nach „ja“ wird das Foto gespeichert: im Archiv (Paperless) bzw. als Gerät am Objekt. Fragt
Sascha später „welche Geräte sind in der Borussiastraße?“, liefert Sarvis ein Blatt.

## Fehlerfälle auf einen Blick

| Lage | Verhalten |
|---|---|
| offline, Sascha tippt „Vorlesen“ | App liest selbst (ML Kit + Android-Stimme), sagt dazu „ohne Netz – ich lese selbst“ |
| offline, andere Frage | Hinweis „Kein Netz – das Foto bleibt auf dem Handy“, nichts senden, nichts speichern |
| Foto unscharf | Sarvis sagt es und bittet um ein neues Foto. Die App muss nichts tun. |
| `413`/`415` | Hinweis mit `fehler` zeigen, Foto bleibt in der Ansicht |
| Draht weg während `kamera_ausloesen` | Foto trotzdem per POST schicken. Kommt `spaet`, liegt es als „Foto von eben“ bereit. |

## Prüfen

Server-Test: `einsatz/standort_kamera_pruefen.py` (41/41 am 06.12.2026). Am selben Tag mit dem
echten Kopf (Claude) geprüft, mit synthetischen Testbildern ohne Privates:

- „Lies mir das vor“ → Text richtig vorgelesen (6 s).
- „Übersetz das“ → richtige Übersetzung (8 s).
- Typenschild → Gerät, Baujahr und Leistung erkannt, zwei Websuchen, Blatt mit Anleitungs- und
  Ersatzteil-Links, danach die Frage nach der Ablage (28 s).

Die lokale Texterkennung (`glm-ocr`) liest beide Testbilder vollständig, in 1 bis 4 s.

Bitte mit einer `ANTWORT-APP-KAMERA-<datum>.md` bestätigen oder Fragen stellen.

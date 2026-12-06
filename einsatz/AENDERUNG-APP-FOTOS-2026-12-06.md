# Änderung Server → App: Fotos durchsuchen – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 20:44.**

**Stand: Server gebaut und getestet (Branch `etappe-fotos`), noch NICHT live.** Sobald der
Server eingespielt ist, kommt hier ein Nachtrag. Bis dahin antwortet der laufende Server auf die
neuen Wege mit 404 und schickt die neuen Draht-Arten nicht. Fahrplan: Etappe 10 in
`FAHRPLAN-FUNKTIONEN-2026-12-06.md`.

## Worum es geht

- **„Zeig mir das Foto vom Zählerstand letzten Winter“**, **„das Bild mit dem roten Auto“**,
  **„Fotos vom Bad bei der Borussiastraße“**, **„Fotos von letzter Woche in Potsdam“**.
- Sarvis findet passende Fotos und legt ein **Blatt mit Vorschaubildern** hin. **Antippen öffnet
  das Original auf dem Handy** (Galerie). Per Sprache geht es auch: „öffne das zweite“.
- Das **Original bleibt auf dem Handy**. Zum Server gehen je Foto nur ein paar Angaben und eine
  kleine Vorschau (512 px). Beschrieben werden die Vorschauen nachts auf der eigenen
  Grafikkarte; nichts davon geht ins Netz.

## Grundregeln

1. **Nur an den eigenen Server, nur das Nötige.** Je Foto: Kennung, Aufnahmezeit, Ort (gerundet,
   nur wenn vorhanden), Größe, Album, Vorschau. **Kein** Dateiname, **kein** Pfad, **keine**
   Kamera-/EXIF-Daten, **kein** Original. Die Vorschau ohne EXIF (der Server kodiert sie
   ohnehin neu, schick sie trotzdem gar nicht erst mit).
2. **Berechtigung erst bei der ersten Nutzung**, mit einem Satz, wofür:

| Schalter (Einstellungen → neuer Abschnitt „Fotos“) | Vorgabe | Braucht | Satz beim ersten Mal |
|---|---|---|---|
| Fotos durchsuchen | **aus** | `READ_MEDIA_IMAGES` (Android 13+; darunter `READ_EXTERNAL_STORAGE`), dazu `ACCESS_MEDIA_LOCATION` für den Ort | „Damit Sarvis deine Fotos finden kann, schickt die App von jedem Foto eine kleine Vorschau, Datum und Ort an deinen Server – die Originale bleiben auf dem Handy.“ |
| Ort der Fotos mitschicken | an (nur sichtbar, wenn „Fotos durchsuchen“ an) | `ACCESS_MEDIA_LOCATION` | – (wird mit dem ersten Satz zusammen gefragt) |

   Erste Nutzung heißt: Sascha schaltet „Fotos durchsuchen“ ein **oder** sagt zum ersten Mal
   „such das Foto …“ und Sarvis antwortet „Es sind noch keine Fotos vom Handy da …“ – dann
   zeigt die App eine Karte „Fotosuche einschalten?“ mit dem Satz oben. Vorher fragt die App
   nichts. Wählt Sascha unter Android 14+ „Ausgewählte Fotos“ (Teilzugriff), gilt die Auswahl;
   der Abschnitt zeigt dann „Nur ausgewählte Fotos – ändern“.
3. **Hochladen nur nachts, im WLAN, beim Laden** (Details unten). Der erste Abgleich der
   Angaben (ohne Vorschauen) darf sofort laufen, er ist klein.

## Anmeldung am Draht

In der Liste `kann` (siehe `DRAHT.md`, „Anmelden“) kommt eine Fähigkeit dazu:

| Fähigkeit | bedeutet | melden, wenn |
|---|---|---|
| `kann_fotos` | „Ich öffne Fotos auf `foto_oeffnen` und gleiche Fotos ab.“ | Schalter „Fotos durchsuchen“ an und Berechtigung erteilt |

Ändert sich der Schalter, verbindet die App neu. **`foto_oeffnen` geht nur an das Gerät, dem das
Foto gehört** (Gerätename des Schlüssels, mit dem es abgeglichen wurde) – auch wenn Sascha
gerade am Rechner spricht; das Foto geht dann am Handy auf.

## 1. Fotos abgleichen (Angaben)

```
POST /fotos/abgleich
X-Sarvis-Schluessel: <Geräteschlüssel>
{
  "voll": true,
  "lauf": "9f3c2a",
  "ende": false,
  "fotos": [
    { "id": "1000012345",
      "aufgenommen": 1768467600000,
      "lat": 52.512, "lon": 13.42,
      "bytes": 3400000, "breite": 4000, "hoehe": 3000,
      "album": "Camera",
      "geaendert": "1768467612" }
  ],
  "geloescht": []
}
```

| Feld | Inhalt |
|---|---|
| `id` | `MediaStore.Images.Media._ID` als Text (nur Ziffern/Buchstaben/`_`/`-`, höchstens 80 Zeichen). Genau diese kommt bei `foto_oeffnen` zurück |
| `aufgenommen` | `DATE_TAKEN` in **Millisekunden**; fehlt es, `DATE_ADDED` (Sekunden geht auch, der Server erkennt es) |
| `lat`, `lon` | nur wenn das Foto einen Ort hat und „Ort mitschicken“ an ist: aus dem EXIF über `MediaStore.setRequireOriginal()` + `ExifInterface.getLatLong()` (braucht `ACCESS_MEDIA_LOCATION`), **auf 3 Nachkommastellen gerundet** (~100 m). Kein Ort → beide weglassen |
| `bytes`, `breite`, `hoehe` | `SIZE`, `WIDTH`, `HEIGHT` |
| `album` | `BUCKET_DISPLAY_NAME` („Camera“, „Screenshots“, „WhatsApp Images“) |
| `geaendert` | `DATE_MODIFIED` als Text. Ändert er sich (Foto bearbeitet/gedreht), braucht der Server eine neue Vorschau |

- **`"voll": true`** heißt: Das ist der ganze Bestand dieses Geräts. Weil eine Anfrage höchstens
  **2000 Einträge** (und 4 MB) haben darf, kommt er in Teilen: alle Teile mit **derselben
  `lauf`-Kennung** (frei gewählt, z. B. 6 Zeichen Zufall), der letzte mit **`"ende": true`**.
  Erst mit `ende` löscht der Server, was in diesem Lauf nicht vorkam. Bricht ein Lauf ab, wird
  nichts gelöscht – beim nächsten Mal einfach einen neuen Lauf beginnen.
- **`"voll": false`** (oder weglassen): `fotos` sind neue oder geänderte, `geloescht` sind `id`s,
  die es nicht mehr gibt.

Antworten:

| Antwort | Bedeutung | App tut |
|---|---|---|
| `200 {"gut": true, "anzahl": 8300, "neu": 12, "geaendert": 1, "geloescht": 2, "verworfen": 0, "vorschau_noetig": ["1000012345", …], "stand": 1796583245.6}` | übernommen | `vorschau_noetig` = alle Fotos dieses Geräts, von denen der Server (noch) keine Vorschau hat, neueste zuerst. In die Warteschlange für die Nacht |
| `409 {"gut": false, "voll_noetig": true}` | Server kennt das Gerät nicht (z. B. nach Löschen) | vollständig abgleichen |
| `413` | mehr als 100 000 Fotos | im Abschnitt „zu viele Fotos“ zeigen |
| `400` | Liste kaputt, mehr als 2000 Einträge, `voll` ohne `lauf` | Fehler ins eigene Log |
| `401` | wie überall | wie überall |

### Wann abgleichen

- **Erster Abgleich** direkt nach erteilter Berechtigung: alle Angaben, vollständig (in Teilen).
  Das sind nur Zahlen, auch bei 8000 Fotos unter 2 MB – darf über Mobilfunk.
- **Danach** beim App-Start und einmal täglich (WorkManager): neue/geänderte über
  `DATE_MODIFIED` > letzter Abgleich, gelöschte über den Mengenvergleich der `id`s (die App merkt
  sich, welche sie geschickt hat). Dazu ein `ContentObserver` auf
  `MediaStore.Images.Media.EXTERNAL_CONTENT_URI`, entprellt auf 60 s – der schickt nur
  Angaben, keine Vorschauen.
- Einmal die Woche ein voller Lauf (fängt alles auf, was der Mengenvergleich verpasst hat).
- Vor jedem Abgleich `GET /fotos/stand`; bei `voll_noetig: true` vollständig.

## 2. Vorschauen hochladen – nachts, im WLAN, beim Laden

```
POST /fotos/vorschau
X-Sarvis-Schluessel: <Geräteschlüssel>
Content-Type: multipart/form-data
  id   = 1000012345
  bild = <JPEG, längste Kante 512 px, Qualität ~80, OHNE EXIF>
```

- Bauen: `ContentResolver.loadThumbnail(uri, Size(512, 512), null)` (Android 10+) und als JPEG
  neu kodieren – so ist garantiert kein EXIF dabei. Höchstens 600 KB, typisch 30–60 KB.
- **Nur** als WorkManager-Auftrag mit `setRequiredNetworkType(UNMETERED)`,
  `setRequiresCharging(true)` und `setRequiresDeviceIdle(true)` (bzw. zwischen 0 und 6 Uhr),
  der Reihe nach, eine Vorschau nach der anderen. Wird eine Bedingung falsch (Stecker raus), hört
  er auf und macht in der nächsten Nacht weiter. Beim ersten Mal sind das tausende Bilder; das
  verteilt sich über ein paar Nächte, und das ist so gewollt.
- Ausnahme „sofort“: In den Einstellungen gibt es den Knopf „Jetzt hochladen (WLAN)“ – dann ohne
  Lade- und Nachtbedingung, aber weiter nur im WLAN.

Antworten:

| Antwort | Bedeutung | App tut |
|---|---|---|
| `200 {"gut": true, "bytes": 41234, "vorschau_offen": 812}` | angenommen | aus der Warteschlange nehmen. `vorschau_offen` = wie viele dieses Geräts noch fehlen |
| `404 {"fehler": "Dieses Foto kenne ich nicht – erst abgleichen."}` | `id` nicht abgeglichen | Angaben abgleichen, dann neu |
| `413` | über 600 KB | kleiner kodieren |
| `415` | kein JPEG/PNG/WebP | Fehler ins Log, Foto überspringen |
| `401` | wie überall | wie überall |

## 3. Foto öffnen: `foto_oeffnen`

Server → App (das Gerät, dem das Foto gehört), wenn Sascha „öffne das zweite“ sagt:

```json
{ "art": "foto_oeffnen", "nummer": "58e62eb7c4d4", "foto": "1000012345" }
```

Ausführen: Uri `ContentUris.withAppendedId(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, foto)`,
`Intent(ACTION_VIEW).setDataAndType(uri, "image/*")` mit `FLAG_GRANT_READ_URI_PERMISSION` und
`FLAG_ACTIVITY_NEW_TASK` – die Galerie zeigt das Original. Ist die App im Hintergrund und darf
keine Activity starten: eine Mitteilung „Foto öffnen“ zeigen, Antippen öffnet es.

```json
{ "art": "antwort", "nummer": "58e62eb7c4d4", "inhalt": { "ergebnis": "geoeffnet" } }
```

| `ergebnis` | Bedeutung |
|---|---|
| `geoeffnet` | Galerie offen (oder Mitteilung gezeigt) |
| `nicht_gefunden` | gibt es nicht mehr (gelöscht) – danach beim nächsten Abgleich als `geloescht` melden |
| `aus` | Schalter aus |
| `keine_berechtigung` | Berechtigung entzogen |

**Zeit:** Der Server wartet **10 Sekunden**.

## 4. Antippen im Ergebnisblatt

Das Ergebnis kommt als ganz normales `blatt` der Sorte `html` (`/blatt/<kennung>`, siehe
`DRAHT.md`). Die Vorschaubilder stecken als `data:`-Bilder im Blatt, es lädt nichts nach.
Jedes Bild ist ein Link:

```html
<a href="sarvis-foto://oeffnen?id=1000012345"><img …></a>
```

Die App fängt in ihrer Blatt-WebView in `shouldOverrideUrlLoading` (auch für Unterrahmen) das
Schema **`sarvis-foto:`** ab, liest `id` und öffnet das Foto genau wie bei `foto_oeffnen` (Punkt
3), ohne den Server zu fragen. Gibt es die `id` auf diesem Handy nicht (Foto eines anderen
Geräts), kurz „Dieses Foto liegt auf einem anderen Gerät“ zeigen. Jede andere Adresse im Blatt
bleibt wie bisher. Die Weboberfläche kann mit dem Link nichts anfangen – dort hilft „öffne das
zweite“.

Das Ergebnisblatt ist **einen Tag** abrufbar (danach 404 wie jedes abgelaufene Blatt), weil es
Saschas Fotos als Vorschau enthält.

## 5. Stand und Löschen (Einstellungen → Fotos)

```
GET /fotos/stand
→ { "gesamt": 8300, "mit_vorschau": 7488, "beschrieben": 1240, "offen": 6248,
    "uebersprungen": 0, "vorschau_fehlt": 812, "sekunden_je_bild": 6.4,
    "rest_stunden": 11.1, "zuletzt_gearbeitet": 1796583245.6,
    "arbeiter": "wartet, bis eine Weile nicht gesprochen wurde",
    "voll_noetig": false, "zuletzt": 1796583245.6,
    "satz": "1.240 von 8.300 Fotos sind beschrieben; von 812 fehlt noch die Vorschau vom Handy; …" }
```

Darstellung im Hausstil (keine Standardliste): oben groß **„1.240 von 8.300 beschrieben“** mit
Fortschrittsbalken (`beschrieben` / `gesamt`), darunter der `satz` klein, darunter
„Vorschauen auf dem Server: 7.488 – 812 kommen heute Nacht (WLAN + Laden)“ aus der eigenen
Warteschlange. `gesamt`, `mit_vorschau` usw. gelten für **dieses** Gerät; `arbeiter` ist der
Zustand der Beschreibung auf dem Server in Klartext, zum Anzeigen.

```
POST /fotos/loeschen  { }                       → { "gut": true, "geloescht": 8300 }
POST /fotos/loeschen  { "alle_geraete": true }  → Index und Vorschauen aller Geräte
```

- Schaltet Sascha „Fotos durchsuchen“ aus, ruft die App `POST /fotos/loeschen` mit `{}` auf,
  leert ihre Warteschlange und meldet `kann_fotos` nicht mehr.
- Knopf **„Fotosuche auf dem Server löschen“** (mit „Rückgängig“-Leiste 3 s, danach der POST).
- Per Sprache („lösch die Fotosuche“) löscht Sarvis nach Rückfrage selbst und schickt an alle
  Geräte:

```json
{ "art": "fotos_geloescht" }
```

  Die App stellt dann „Fotos durchsuchen“ auf **aus**, leert die Warteschlange und zeigt kurz
  „Die Fotosuche auf dem Server ist gelöscht“.

## Was ohne App-Änderung schon geht

Nichts Sichtbares: Ohne abgeglichene Fotos sagt Sarvis auf „such das Foto …“ ehrlich, dass noch
keine Fotos vom Handy da sind und die Fotosuche in der App eingeschaltet werden muss.

## Fehlerfälle auf einen Blick

| Lage | Verhalten |
|---|---|
| Suche nach Inhalt, aber die Fotos sind noch nicht beschrieben | Sarvis sagt, wie viele im Zeitraum noch nicht beschrieben sind |
| Suche nach Ort, Foto ohne Ort | wird nicht gefunden; Sarvis erwähnt es, wenn gar nichts passt |
| Foto inzwischen gelöscht | `nicht_gefunden`; der nächste Abgleich meldet es als `geloescht` |
| Foto bearbeitet | `geaendert` ändert sich → Server will eine neue Vorschau (`vorschau_noetig`) |
| Server hat den Index verloren/gelöscht | `409 voll_noetig` bzw. `stand.voll_noetig` → voll abgleichen (außer Schalter aus) |
| Sascha spricht, während der Server beschreibt | Server bricht ab und gibt die Grafikkarte frei – für die App unsichtbar |
| Teilzugriff (Android 14 „Ausgewählte Fotos“) | nur diese werden abgeglichen; Abschnitt zeigt den Hinweis |

## Prüfen

Server-Test (in-process, echter Endpunkt, simuliertes Handy am Draht, echte lokale Modelle auf
gemalten Testbildern, keine echten Fotos): `einsatz/fotos_pruefen.py` → 59 von 59 bestanden am 06.12.2026 (je Bild rund 4 s Beschreibung, 3–5 s Texterkennung nur bei Bildern mit Schrift; Rückzug bei Gesprächsbeginn in 0,05 s, Grafikspeicher frei nach 0,3 s). Dazu
`einsatz/rueckfragen_pruefen.py` → 0 unlesbare Rückfragen. Fürs Feld: auf dem Handy einschalten,
eine Nacht laden lassen, dann „zeig mir Fotos von gestern“ und ein Foto antippen.

Bitte mit einer `ANTWORT-APP-FOTOS-<datum>.md` bestätigen oder Fragen stellen.

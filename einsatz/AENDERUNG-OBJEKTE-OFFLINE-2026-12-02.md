# Auftrag App: Raumaufnahme komplett offline – der Kern läuft auf dem Handy (2.12.2026)

**Server-Seite ist fertig, geprüft und live** (Dienst objekte, Repo `Kreank/objekte`, Branch `main`).

## Warum

Sascha: „Offline fähig ist ein absolutes Muss! Es gibt genug Wohnungen in Berlin, wo der
Empfang mehr als schlecht ist! Keller will ich gar nicht anfangen!“ und: „Wir machen alles
offline auf dem Handy. Handy macht quasi jetzt genau das, was der Server alles macht. Wenn
der User der Meinung ist, jetzt ist alles aufgenommen (die Wohnung zum Beispiel), erst dann
drückt er den Knopf zum Server schicken.“

Heute schickt die App jede Aufnahme und jede Änderung sofort an den Server, und die
Einzeichnen-Seite (Möbel, Stränge, Entnahmestellen …) liegt auf dem Server. Ohne Netz
geht davon nichts.

## Der Weg: derselbe Python-Kern in der App (Chaquopy)

Der Server-Code ist so umgebaut, dass er **unverändert auf dem Handy läuft**: Grundriss
rechnen, Türen verbinden, Wohnung/Haus zusammensetzen, Stränge nummerieren, Geschossplan,
Strangschema, Einzeichnen- und Anordnen-Seiten. Kein Nachbau in Kotlin, also eine
Rechenlogik für beide Seiten.

Er spricht **dieselbe HTTP-API wie der Server**, nur lokal auf `127.0.0.1`. Die App ruft
dann statt `https://sarvis.tech-artist.de/…` einfach `http://127.0.0.1:<port>/…` auf.

### 1. Chaquopy einbinden (Pflicht)

- **Python 3.10.** Chaquopy bietet `scipy` und `shapely` nur für 3.10 an (geprüft am 2.12.
  auf chaquo.com/pypi-13.1: cp310 arm64_v8a). Der Kern ist unter 3.10 durchgetestet.
- `pip`: `numpy`, `scipy`, `shapely`, `pillow`, mit den Chaquopy-Fassungen 1.26.2 / 1.8.1 / 1.8.5 / 11.0.0
  (der Server prüft den Kern genau damit, siehe ANTWORT-APP-OBJEKTE-OFFLINE-2026-12-02.md). Mehr nicht. aiohttp wird **nicht**
  gebraucht, der Kern bringt einen Ersatz aus der Standardbibliothek mit (`webklein.py`).
- ABI: `arm64-v8a` (Xiaomi 14) reicht.
- Den Kern einbinden: Ordner `objekte/` (nur die `*.py`) aus `Kreank/objekte` (`main`) als
  Python-Paket `objekte` in die App, z. B. als Git-Submodul und Chaquopy-`srcDir`, oder per
  Kopier-Schritt im Build. Hauptsache, `import objekte.handy` geht.
- Die App wird dadurch spürbar größer (einige Dutzend MB). Das ist so in Ordnung.

### 2. Kern beim App-Start starten (Pflicht)

```kotlin
val py = Python.getInstance()
// optional vorher: nachgeladene Fassung vorn in sys.path (siehe Punkt 7)
val info = py.getModule("objekte.handy").callAttr("starten", File(filesDir, "objekte").path, gemerkterPort, festerSchluessel)
val port = info.callAttr("get", "port").toInt()
val schluessel = info.callAttr("get", "schluessel").toString()
```

- **Fester Schlüssel und fester Port** (beides in der App dauerhaft ablegen): Erzeugte Blätter enthalten
  Links mit Port. Ersten freien Port merken, danach immer wieder mitgeben, Rückfall auf `0`, wenn belegt.
- Danach `GET /handy/stand` → `{stand, python, numpy, scipy, shapely, pillow}`: Kern antwortet, Fassung anzeigen.
- `starten(ordner, port, schluessel)` kehrt sofort zurück, der Kern läuft in eigenen Threads. `0` heißt
  freier Port. Ein zweiter Aufruf liefert dieselben Werte zurück, er startet nichts doppelt.
- Datenordner = `filesDir/objekte` (bleibt, nicht Cache).
- Protokoll des Kerns: `filesDir/objekte/objekte.log`.

### 3. Alle Raum- und Objekt-Aufrufe gehen an den lokalen Kern (Pflicht)

Alles aus den bisherigen Verträgen
(`AENDERUNG-RAUMSCAN-GRUNDRISS`, `-VORWAND`, `AENDERUNG-OBJEKTE-HAUS`, `-HAUSTECHNIK`,
`-VERWALTEN`, `-TUEREN`, `-PLAENE`) bleibt gleich, **nur das Ziel ändert sich**:

| bisher (Server über Sarvis) | jetzt (lokal) |
|---|---|
| `https://sarvis…/raumscan`, `/objekte…`, `/raumplan/…` | `http://127.0.0.1:<port>/…` (gleiche Pfade) |
| Kopf `X-Sarvis-Schluessel: <Gerät>` | Kopf `X-Objekte-Schluessel: <schluessel aus starten()>` |
| (Sarvis setzte die selbst) | **selbst setzen:** `X-Objekte-Wer: <Gerätename, URL-kodiert>` und `X-Objekte-Basis: http://127.0.0.1:<port>` |

- **Aufnahme hochladen** (`POST /raumscan`, multipart, Feld `paket`) geht jetzt lokal. Das
  ist sofort fertig, ohne Netz, und die Antwort enthält wie bisher `einrichten_url`. Der
  WorkManager-Upload zum Server entfällt für Aufnahmen.
- **Einzeichnen, Haustechnik, Räume anordnen:** die URLs (`einrichten_url`, `technik_url`,
  `anordnen_url`) zeigen jetzt auf `127.0.0.1` und öffnen wie gewohnt in der WebView.
  Die Seiten sind unverändert und laufen offline.
- `/raumplan/…`-Seiten prüfen ihren eigenen Link-Schlüssel (`?s=`), dafür ist kein Kopf
  nötig.
- WebView: `http://127.0.0.1` als Klartext erlauben (`network_security_config`:
  `cleartextTrafficPermitted` nur für `127.0.0.1`).

### 4. Was der Server bisher über Sarvis gemeldet hat → Meldungsliste (Pflicht)

Bisher legte Sarvis die Pläne hin und sagte „Die Zeichnung ist fertig …“. Offline gibt es
kein Sarvis. Der Kern schreibt stattdessen eine Liste:

`GET /handy/meldungen?seit=<letzte nr>` (Kopf `X-Objekte-Schluessel`)
→ `{"meldungen": [{"nr", "zeit", "satz", "kopf", "blaetter": [{"pfad", "typ": "html", "titel"}]}]}`

- Etwa alle 2 s abfragen, solange die Raumaufnahme oder die Objektansicht offen ist, und
  zusätzlich nach jedem Speichern. Die zuletzt gesehene `nr` merken.
- `satz` kurz anzeigen (Snackbar oder Benachrichtigung). Vorlesen mit dem eingebauten
  Android-TTS (Deutsch, offline) ist optional, aber gern gesehen.
- Ein Blatt öffnet man so: `http://127.0.0.1:<port>/handy/datei?pfad=<pfad>&schluessel=<schluessel>`
  in der WebView. Das ist eine fertige HTML-Seite (Grundriss, Geschossplan, Strangschema).
  **Pinch-Zoom an** (`builtInZoomControls`, `displayZoomControls=false`), das ist der
  interaktive Plan. Gleichartige Blätter (gleicher `titel`) ersetzen das vorige: immer die
  neueste Fassung zeigen.
- Die bisherigen Knöpfe („Plan“, „Alle Pläne“, „Geschossplan“, „Strangschema“) rufen wie
  bisher `POST /objekte/…` auf, jetzt lokal. Das Blatt kommt danach über die
  Meldungsliste.

### 5. PDF erzeugt das Handy selbst (Pflicht)

Der Kern druckt keine PDFs mehr (auf dem Server macht das Chrome). Die Blätter sind für
den Druck vorbereitet (`@media print`, A4). In der Blatt-Ansicht kommt ein Knopf
**„Als PDF teilen“**:
`webView.createPrintDocumentAdapter(titel)` → PDF-Datei. Das geht entweder über
`PrintManager` („Als PDF speichern“, auch offline) oder direkt in eine Datei mit
anschließendem Teilen-Dialog. Saschas Regel gilt weiter: **PDF und Zeichnung sind
identisch**, also dieselbe Seite drucken.

### 6. Knopf „An den Server schicken“ (Pflicht)

In der Objektansicht (Wohnung/Haus) ein deutlicher Knopf **„An den Server schicken“**.
Erst wenn Sascha den drückt, geht etwas raus.

1. Lokal einpacken: `POST http://127.0.0.1:<port>/objekte/<id>/abholen` `{}` → ZIP
   (`application/zip`). Ja, „abholen“ beim lokalen Kern heißt: das Objekt als Paket geben.
2. Zum Server: `POST https://sarvis.tech-artist.de/objekte/<id>/einspielen`, Körper = das
   ZIP, `Content-Type: application/zip`, Kopf `X-Sarvis-Schluessel`.
   → `{"gut": true, "text": "„Borussiastr 62a“ ist angekommen: 9 Räume.", "raeume", "objekt"}`
   · 400 `{"gut": false, "text": …}` bei kaputtem Paket.
3. **Ohne Netz:** das ZIP in einen Ausgang legen und per WorkManager senden, sobald Netz da
   ist (Backoff wie beim alten Upload). Pakete erst nach HTTP 200 löschen, **nie nach einer
   Frist**. Die bisherige 7-Tage-Löschung bitte überall entfernen.
4. Beim Senden die `fassung` des Objekts (aus `GET /objekte`) merken. Danach zeigt die Objektansicht „Gesendet: <Datum Uhrzeit>“. Weicht die lokale `fassung` davon ab,
   heißt es „Geändert seit dem Senden“, und der Knopf ist wieder aktiv.
5. Erneutes Senden ersetzt die Fassung auf dem Server. Die alte geht dort in den Papierkorb
   (30 Tage), es geht also nichts verloren.

Auf dem Server rechnet danach nichts neu. Er erneuert nur Geschossplan und Strangschema,
und Sarvis sagt „ist angekommen“. Das 3D-Haus gibt es nur auf dem Server (Knopf „Haus in
3D“ ruft wie bisher den **Server** auf, nur online, offline ausgegraut mit Hinweis).

### 7. Neue Kern-Fassung holen, wenn Netz da ist (Pflicht)

Damit Verbesserungen ohne neue App ankommen:

- Beim App-Start, wenn online:
  `POST https://sarvis…/objekte/kern/stand` `{}` →
  `{"gut", "stand": "a1b2…", "python": "3.10", "braucht": ["numpy","scipy","shapely","pillow"], "dateien"}`
- Antwort hat zusätzlich `"mindestens": {"numpy": "1.26", …}`.
- Ist `stand` neu: `POST …/objekte/kern/paket` `{}` → ZIP mit `objekte/*.py` + `kern.json`.
  Entpacken nach `filesDir/kern/<stand>/`.
- **Übernehmen nur, wenn** `python == "3.10"` ist und alle Einträge in `braucht` in der App
  enthalten sind und jede mindestens die Fassung aus `mindestens` hat. Sonst die alte Fassung behalten und „App-Update nötig“ melden.
- Wirksam erst beim **nächsten** Start des Kerns (nie mitten in der Arbeit tauschen): vor
  `getModule("objekte.handy")` den Ordner vorn in `sys.path` setzen
  (`py.getModule("sys")["path"].callAttr("insert", 0, ordner)`).
- Scheitert der Start mit der neuen Fassung: diese als kaputt merken und mit der im APK
  eingebauten Fassung starten.
- Höchstens die letzten 2 Fassungen aufheben.

### 8. Bestehende Objekte vom Server holen (einmalig + bei Bedarf)

Auf dem Server liegen schon Objekte (z. B. Borussiastr 62a). In der Objektliste, wenn
online, ein Bereich **„Auf dem Server“**: `GET https://sarvis…/objekte` wie bisher. Je
Objekt, das es lokal nicht gibt, oder das auf dem Server neuer ist (Server-`fassung` ≠ lokale und
Server-`geaendert` > lokales `geaendert`), ein Knopf **„Aufs
Handy holen“**:

1. `POST https://sarvis…/objekte/<id>/abholen` `{}` → ZIP
2. `POST http://127.0.0.1:<port>/objekte/<id>/einspielen` mit dem ZIP → lokal da (eine
   vorhandene lokale Fassung geht lokal in den Papierkorb).

**Regel:** Solange ein Objekt auf dem Handy in Arbeit ist, gilt das Handy. Wer am Server
weitermachen will, schickt erst. Wer am Handy weitermachen will, holt erst.

## Was offline NICHT geht (so ist es gewollt)

- 3D-Modell (baut der Werkmeister auf dem Server)
- automatische Möbelerkennung aus den Fotos (Modell bleibt auf dem Server; im Grundriss-Modus
  zeichnet Sascha Möbel ohnehin von Hand ein, dort hatte sie 0 Funde)
- Sarvis per Sprache (Server)

## Prüfen

- Flugmodus an → Raum aufnehmen → Stränge, Heizkörper, Möbel einzeichnen → „Fertig“ →
  Plan erscheint, PDF lässt sich teilen. Alles ohne Netz.
- Zweite Wohnung im Flugmodus mit neuen Strängen: Die Nummern vergibt das Haus selbst
  („H?“ wird zu H1, H2 …). Das ist seit 2.12. auch auf dem Server so.
- Flugmodus aus → „An den Server schicken“ → Sarvis sagt „ist angekommen“.
- App beenden, Kern-Stand auf dem Server ändert sich (sagt Server-Agent) → App-Start holt
  die neue Fassung, der nächste Start nutzt sie.

Server-Seite: `objekte/handy.py`, `objekte/webklein.py`, `objekte/austausch.py`,
README-Abschnitt „Handy-Kern“, Prüfstände `pruef/handy_test.sh`, `pruef/handy310_test.sh`,
`pruef/austausch_test.py` (Austausch Handy↔Server, kaputte Pakete, Kern laden und daraus
starten). Fragen oder Wünsche bitte als `WUNSCH-APP-OBJEKTE-OFFLINE-<datum>.md` auf diesen
Branch.

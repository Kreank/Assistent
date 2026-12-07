# Ablage mit Ordnern – ein Ort für alles (07.12.2026)

**Saschas Wunsch (wörtlich zusammengefasst):** „Ablage“, „Dateien“ und „Ordner“ nebeneinander sind
verwirrend. Er nutzt Sarvis für fast alles und will **einen** Ort mit logischer Struktur: Sarvis
legt alles selbst in passende Ordner (z. B. `Privat/Auto`, `Projekte/Vaykor`), führt ihn auf Zuruf
dorthin, und Sascha kann zur Not selbst durchklicken und suchen. Entschieden am 07.12.2026.

## Was sich für Sascha ändert

1. **Nur noch „Ablage“ im Hauptmenü.**
   - „Dateien“ geht darin auf, als Filter oben.
   - „Ordner“ (der rohe Server-Verzeichnisbaum, `GET /ordner`) wandert in die Einstellungen,
     Abschnitt „Technik“, Name „Server-Dateien“.
2. **Die Ablage hat Ordner.**
   - Feste Hauptordner: **Privat, Arbeit, Projekte, Finanzen, Gesundheit**. Weitere nur, wenn Sascha
     es sagt.
   - Unterordner legt Sarvis selbst an.
   - **„Unsortiert“** ist kein echter Ordner. Dort steht, was Sarvis noch nicht einsortiert hat
     oder nicht zuordnen konnte.
3. **Sarvis sortiert selbst ein.**
   - Alles, was entsteht, landet im passenden Ordner: Notizen, Blätter, Berichte, Dateien, Formulare.
   - Was Sascha selbst verschiebt, rührt Sarvis nie wieder an.
4. **Notizen sind echte Einträge.** „Notier dir …“ wird eine lesbare und bearbeitbare Notiz in der
   Ablage, nicht mehr unsichtbar im Gedächtnis.
5. **Sarvis führt hin.** „Wo ist meine Notiz zum Auto?“ öffnet die Ablage an genau dieser Stelle.
6. **Suchen** geht quer über alles: Titel, Ordnername, Text von Notizen und Markdown-Blättern.
7. **Papierkorb:** Gelöschtes liegt 30 Tage im Papierkorb, dann ist es weg.
8. **Regel „Arbeit“:** Der Server ist privat. Allgemeine Arbeitsnotizen sind in Ordnung. Kundennamen,
   Adressen und Aufträge der Firma legt Sarvis nicht ab, er sagt das freundlich.

**Schritt 2 (später, nicht Teil dieses Auftrags):** Verweise auf Kalender, Mails, Aufgaben und
Archiv im passenden Ordner. Die Daten bleiben in Google, Outlook und Paperless; im Ordner steht nur
ein Verweis.

## Server – Schnittstellen (Vertrag)

Alle mit `X-Sarvis-Schluessel`. Bestehende Felder bleiben, neue kommen dazu.

### Ordner

Ein Ordner wird über seinen **Pfad** angesprochen, z. B. `"Privat/Auto"`.

- Höchstens 3 Ebenen.
- Ein Teil ist 1–60 Zeichen lang und enthält kein `/`.
- Groß-/Kleinschreibung bleibt erhalten. Beim Vergleichen gelten „privat“ und „Privat“ als gleich.

```
GET /ablage/ordner
→ { "ordner": [ { "pfad": "Privat", "name": "Privat", "haupt": true, "anzahl": 12,
                  "gesamt": 31,                // inkl. aller Unterordner
                  "unter": [ { "pfad": "Privat/Auto", "name": "Auto", "haupt": false,
                               "anzahl": 4, "gesamt": 4, "unter": [] } ] }, … ],
    "unsortiert": 3, "papierkorb": 1 }

POST /ablage/ordner  { "tun": "anlegen",    "pfad": "Privat/Wohnung" }
POST /ablage/ordner  { "tun": "umbenennen", "pfad": "Privat/Wohnung", "neu": "Privat/Haus" }
POST /ablage/ordner  { "tun": "loeschen",   "pfad": "Privat/Haus" }
→ { "gut": true, … } · 400 { "fehler": "…" } (ungültig, Hauptordner, schon vorhanden) · 404
```

- **anlegen:** Fehlende Elternordner entstehen mit.
- **umbenennen:** Inhalt und Unterordner ziehen mit um. Auch als Verschieben in einen anderen
  Hauptordner nutzbar.
- **loeschen:** Der Inhalt wandert eine Ebene höher, nichts geht verloren. Hauptordner lassen sich
  weder löschen noch umbenennen.
- Nach jeder Änderung an Ordnern oder Einträgen geht `{"art": "ablage_geaendert"}` über den Draht
  an alle Oberflächen. Dann die angezeigte Liste neu holen.

### Einträge

```
GET /ablage                               wie bisher: alles (ohne Papierkorb)
GET /ablage?ordner=Privat/Auto            nur dieser Ordner (ohne Unterordner)
GET /ablage?ordner=Privat/Auto&tief=1     mit allen Unterordnern
GET /ablage?unsortiert=1                  nur Unsortiertes
GET /ablage?suche=reifen                  Volltext über Titel, Ordner, Notiz-/Markdown-Text
GET /ablage?papierkorb=1                  nur Gelöschtes
   (kombinierbar mit sorte=markdown|html|datei|formular|notiz)
→ { "eintraege": [ { …alle bisherigen Felder…,
                     "ordner": "Privat/Auto",      // "" = unsortiert
                     "von": "sarvis|sascha",       // wer zuletzt einsortiert hat
                     "geloescht": null|1797…,      // nur im Papierkorb gesetzt
                     "auszug": "…"                 // bei suche: Fundstelle, ≤ 160 Zeichen
                   } ], "von_dir": […wie bisher…] }

POST /ablage/verschieben     { "schluessel": "…", "ordner": "Privat/Auto" }   ("" = Unsortiert)
POST /ablage/umbenennen      { "schluessel": "…", "titel": "…" }
POST /ablage/loeschen        { "schluessel": "…" }        → in den Papierkorb
POST /ablage/wiederherstellen { "schluessel": "…" }
→ { "gut": true } · 404
```

- **Verschieben durch Sascha** setzt `von: "sascha"`. Solche Einträge sortiert Sarvis nie wieder um.
- **Neue Sorte `notiz`:** Schlüssel `nz-…`, Inhalt Markdown, bearbeitbar.

```
POST /ablage/notiz          { "titel": "…", "inhalt": "…", "ordner": "Privat/Auto" }   (ordner optional)
→ { "gut": true, "schluessel": "nz-…", "ordner": "…" }
POST /ablage/notiz/aendern  { "schluessel": "nz-…", "titel"?: "…", "inhalt"?: "…", "stand": 1797… }
→ { "gut": true, "geaendert": 1797… } · 409 { "fehler": "inzwischen geändert", "inhalt": "…", "geaendert": … }
POST /ablage/oeffnen        { "schluessel": "nz-…" }
→ { "sorte": "notiz", "titel", "inhalt", "ordner", "geaendert" }
```

- **`stand`** ist das `geaendert`, das die App beim Öffnen bekam. Hat sich die Notiz inzwischen
  geändert, kommt 409 mit dem aktuellen Inhalt (z. B. wenn Sarvis gleichzeitig etwas angehängt hat).
- Eine Notiz **ohne** Ordner sortiert Sarvis ein paar Sekunden später selbst ein.

### Draht: Sarvis führt hin

```
{ "art": "befehl", "befehl": "ablage_zeigen", "ordner": "Privat/Auto", "schluessel": "nz-…"|"" }
```

Öffnet die Ablage in diesem Ordner. Ist ein `schluessel` dabei, öffnet sie gleich diesen Eintrag.
Die App meldet dafür die Fähigkeit `kann_ablage_zeigen`.

`GET /dateien` bleibt unverändert, damit nichts bricht. Die App braucht es nur nicht mehr als eigenen
Bereich.

## App – was umzubauen ist (nativ)

1. **Hauptmenü:**
   - „Dateien“ und „Ordner“ fallen weg.
   - „Ablage“ bleibt.
   - Der Server-Verzeichnisbaum zieht nach Einstellungen → Technik → „Server-Dateien“.
2. **Ablage-Ansicht:**
   - **Oben:** Suche und Filter-Chips (Alle · Notizen · Dateien · Berichte · Formulare).
   - **Startebene:** die Hauptordner als Karten mit Anzahl, dazu „Unsortiert“ (nur wenn > 0) und
     „Papierkorb“ (nur wenn > 0).
   - **Darunter:** „Zuletzt“ mit den 10 neuesten Einträgen quer über alle Ordner.
   - **In einem Ordner:** Pfad als Brotkrumen (Ablage › Privat › Auto), Unterordner zuerst, dann
     die Einträge (neueste zuerst).
   - Hausstil, keine Standardliste.
3. **Eintrag-Aktionen** (lang drücken oder Menü): Öffnen, Verschieben (Ordnerwähler mit
   „Neuer Ordner“), Umbenennen, Löschen mit 3 s „Rückgängig“.
4. **Notizen:**
   - Eigene Ansicht zum Lesen und Bearbeiten, Markdown mit Haken wie bei Blättern.
   - Speichern mit `stand`. Bei 409 den neuen Stand zeigen und fragen, was gelten soll.
   - Knopf „Neue Notiz“ im Ordner.
5. **Ordner-Aktionen:** Neuer Unterordner, Umbenennen, Löschen (Hinweis: „Inhalt wandert eine Ebene
   höher“). Hauptordner ohne diese Aktionen.
6. **`ablage_zeigen`** über den Draht: Ablage öffnen, in den Ordner springen, Eintrag öffnen.
7. **`ablage_geaendert`:** Offene Ablage-Ansicht neu laden.
8. **Offline:** Die zuletzt geladenen Ordner und Notizen lesbar halten. Bearbeiten ohne Netz ist
   nicht nötig.

## Werkstücke in der Ablage (Nachtrag, Saschas Wunsch vom 07.12.)

Tabellen, Diagramme, Präsentationen usw. aus dem Werkraum lassen sich in einen Ablage-Ordner legen.
So bleibt die Werkraum-Liste aufgeräumt.

- **Neue Sorte `werkstueck`:**
  - Schlüssel `ws-<werkstück-id>`.
  - Felder wie andere Einträge, dazu `werkstueck_id` und `vorlage` (wie bei `/werkraum/stueck`).
- **Nur auf Ansage.** Werkstücke sortiert Sarvis nie von selbst ein. Sie kommen erst in die Ablage,
  wenn Sascha es sagt („Leg die Tabelle nach Finanzen/Steuer 2026“) oder in der App „In Ablage
  legen“ wählt:
  `POST /ablage/werkstueck { "id": "<werkstück-id>", "ordner": "Finanzen/Steuer 2026" }`
  → `{ "gut": true, "schluessel": "ws-…" }`.
  Fehlende Ordner entstehen mit.
- **Abgelegt = raus aus der Werkraum-Liste.**
  - `GET /werkraum/stuecke` führt abgelegte Stücke nicht mehr.
  - Mit `?abgelegt=1` kommen sie trotzdem, mit Feld `abgelegt: "Finanzen/Steuer 2026"`.
- **Öffnen aus der Ablage:**
  - `POST /ablage/oeffnen { "schluessel": "ws-…" }` → `{ "sorte": "werkstueck", "id", "titel",
    "vorlage", "ordner" }`.
  - Danach wie bisher öffnen: `GET /werkraum/stueck/<id>`, Whiteboard nativ, sonst `werk_adresse`.
- **Weiterbauen:** „Im Werkraum weiterbauen“ an einem abgelegten Stück holt es zurück in die
  Werkraum-Liste (`POST /ablage/werkstueck/zurueck { "id": … }`). Der Ablage-Eintrag verschwindet
  dabei.
- **Löschen** in der Ablage verschiebt das Werkstück in den Papierkorb des Werkraums wie bisher.
- **App:** Am Werkstück (Werkraum-Liste und offene Ansicht) eine Aktion „In Ablage legen“ mit
  Ordnerwähler. In der Ablage Symbol je `vorlage`.

## Stand

**Server LIVE seit 07.12.2026 abends**, alles oben inkl. Werkstücke. Prüfungen:
`ablage_pruefen.py` 113/113, `werkstueck_ablage_pruefen.py` 19/19 (gegen den echten Werkraum),
Web-Probe im Browser 14/14. Die eigene Web-App des Servers zeigt die neue Ablage schon, sie kann als
Vorbild dienen. Der Bestand (rund 280 Einträge) wird automatisch einsortiert.

### Abweichungen und Ergänzungen zum Vertrag oben – bitte so bauen

1. **`fest` statt `haupt` für Ordner-Aktionen.**
   - `GET /ablage/ordner` hat je Ordner zusätzlich `fest` (true nur bei Privat, Arbeit, Projekte,
     Finanzen, Gesundheit).
   - Hauptordner, die Sascha dazu anlegt, sind `haupt: true, fest: false` und dürfen umbenannt und
     gelöscht werden.
   - Aktionen bitte nach `fest` ausblenden. Einen neuen Hauptordner gibt es nur mit `"haupt": true`
     bei `anlegen`/`umbenennen`, sonst 400.
2. **Ordner-Endpunkte:**
   - `anlegen` und `umbenennen` liefern `pfad` in der gespeicherten Schreibweise.
   - `loeschen` liefert `inhalt_nach` (`""` = Unsortiert).
   - `umbenennen` mit `neu` ohne „/“ = neuer Name im selben Elternordner.
3. **Ordner löschen:** Auch Unterordner rücken eine Ebene hoch (`Privat/Auto/Reifen` →
   `Privat/Reifen`). Der Inhalt eines gelöschten Zusatz-Hauptordners geht nach Unsortiert und wird
   neu einsortiert.
4. **`von`:**
   - `""` = noch nie einsortiert.
   - `"sarvis"` mit `ordner: ""` = Sarvis wusste nicht, wohin. Das bleibt unter Unsortiert, bis
     Sascha es verschiebt.
5. **Schreibweise:** Vorhandene Ordner werden ohne Rücksicht auf Groß/Klein getroffen, die
   gespeicherte Schreibweise gilt. Neue Ordner von Sascha behalten seine Schreibweise.
6. **Zusätzliche Felder in Antworten:**
   - `/ablage/oeffnen` bei Notiz zusätzlich `geloescht`; bei Markdown-Blättern jetzt auch `ordner`
     und `geaendert`.
   - `POST /ablage/notiz` liefert `geaendert`.
   - 409 enthält zusätzlich `titel`.
   - `notiz/aendern` ohne `stand` überschreibt ohne Prüfung.
7. **Grenzen:** `GET /ablage` ohne Parameter liefert wie bisher höchstens 300 Einträge, mit Filtern
   höchstens 500.
8. **Suche:**
   - Alle Wörter müssen vorkommen, Treffer im Titel zuerst.
   - **Immer quer über alles**, auch wenn man gerade in einem Ordner steht. Die Web-App macht es so.
9. **Papierkorb:** Nach 30 Tagen ist der Eintrag weg.
10. **`ablage_zeigen`** geht bevorzugt an das Gerät, mit dem Sascha gerade spricht.
11. **Werkstücke:**
    - Neu angelegte Ordner behalten Saschas Schreibweise.
    - `GET /werkraum/stuecke?abgelegt=1` ist wie beschrieben gebaut, die Liste ohne den Parameter
      führt abgelegte Stücke nicht mehr.
    - Per Sprache: „leg die Tabelle nach Finanzen“ (`werkstueck_ablegen`) und „hol sie zurück in den
      Werkraum“ (`werkstueck_zurueckholen`).
    - Weiterbauen per Sprache geht auch an abgelegten Stücken, sie bleiben dabei in der Ablage. Nur
      die App-Aktion „Im Werkraum weiterbauen“ holt zurück (`/ablage/werkstueck/zurueck`).


## Nachtrag 07.12.2026 abends: Mehrfachauswahl (Sascha will viele Einträge auf einmal löschen/verschieben)

**Server LIVE.** Prüfung `einsatz/ablage_mehrere_pruefen.py` 17/17, Web-Probe 20/20.

`POST /ablage/mehrere`

```json
{"tun": "loeschen" | "wiederherstellen" | "verschieben", "schluessel": ["nz-…", "bl-…", "ws-…"], "ordner": "Privat/Auto"}
```

- `ordner` ist nur bei `verschieben` Pflicht. `""` bedeutet Unsortiert, ein fehlender Ordner entsteht.
- 1 bis 500 Schlüssel. Doppelte zählen einmal.
- Einzelne Fehler brechen nicht ab. Die Antwort ist immer 200, sobald die Anfrage selbst gültig war:
  `{"gut": bool, "erledigt": n, "fehler": [{"schluessel","fehler"}], "ordner": "…"}`.
  `ordner` gibt es nur bei `verschieben`, in der gespeicherten Schreibweise.
- Werkstücke (`ws-`) gehen beim Löschen und Wiederherstellen auch im Werkraum mit, wie bei
  `/ablage/loeschen`.
- Pro Sammelaktion kommt genau **ein** `ablage_geaendert`, nicht eines je Eintrag.

**Bedienung, bitte so bauen (die Web-App macht es schon):**
1. **Lang drücken** auf einen Eintrag startet die Auswahl mit ihm. Einzelaktionen bleiben am ⋮.
   Zusätzlich gibt es einen Knopf „Auswählen“ in der Ordnerleiste.
2. Im Auswahlmodus hat jede Zeile ein Kästchen. Antippen schaltet um, öffnet aber nicht.
3. Leiste oben: „N ausgewählt“ · Alle · Verschieben … · Löschen · Fertig. Im Papierkorb steht dort
   Wiederherstellen statt Verschieben und Löschen.
4. Nach dem Löschen eine Rückgängig-Leiste: `/ablage/mehrere` mit `wiederherstellen` und derselben
   Liste.
5. Ein Ortswechsel (anderer Ordner) beendet die Auswahl.

**Per Sprache (Server, nichts zu tun):** `ablage_loeschen` kann jetzt auch viele Einträge auf einmal
löschen, z. B. „Lösch die alten Grundriss-Stände, nur die neuesten behalten“. Die Rückfrage nennt
die Zahl und Beispieltitel.

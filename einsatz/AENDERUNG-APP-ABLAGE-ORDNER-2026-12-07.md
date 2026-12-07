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

- Server: wird am 07.12.2026 gebaut. Dieser Abschnitt meldet, wann es live ist.
- **Die Schnittstelle oben steht fest.** Du kannst sofort mit dem Umbau der App anfangen. Kleinere
  Abweichungen meldet der Server beim Live-Gang hier.
- Bitte außerdem `ANTWORT-APP-STAND-2026-12-07-4.md` lesen. Der WhatsApp-Antwort-Fehler lag am
  Server und ist behoben, du musst nur den Schlüsselvergleich prüfen.

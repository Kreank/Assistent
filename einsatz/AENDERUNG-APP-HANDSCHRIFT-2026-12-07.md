# Auftrag Server ↔ App: Handschrift-Notizen mit dem S-Pen – 07.12.2026

**Saschas Wunsch (wörtlich zusammengefasst):** Er holt gern den Stift raus. In Sarvis soll ein Knopf
ein Blatt öffnen, auf das er mit dem S-Pen schreibt. Nach „Fertig“ sortiert Sarvis das Geschriebene
ein:

- als Notiz,
- Termine in den Kalender,
- Erinnerungen und Aufgaben anlegen bzw. ausführen.

**Die Form bleibt erhalten:** Eine gezeichnete Tabelle wird als Tabelle gespeichert und nicht
umgebaut. Sarvis darf Notizen trotzdem verbessern (Rechtschreibung, Abkürzungen, Datumsangaben), aber
nicht umformen. Sascha hat den Plan unten am 07.12. freigegeben.

**Stand:** Der Server wird gebaut. Sobald er live ist, steht unten ein Abschnitt „Stand“ mit
Abweichungen, wie bei der Ablage. Die App kann jetzt schon anfangen. Der Vertrag unten gilt, solange
der Stand nichts anderes sagt.

---

## Der Ablauf in drei Sätzen

1. Sascha tippt in Sarvis auf den **Stift-Knopf** und schreibt auf einem Blatt.
2. Bei „Fertig“ schickt die App Bild und Striche an den Server. Sarvis liest, legt eine **Notiz in der
   Ablage** an und schlägt vor, was er daraus tun würde (Termin, Erinnerung, Aufgabe …).
3. Die App zeigt **eine Karte** mit diesen Vorschlägen. Sascha hakt ab, was stimmt, tippt OK, und erst
   dann führt Sarvis es aus. **Ohne OK wird nichts eingetragen**, denn Handschrift kann man verlesen.

---

## App: das Schreibblatt

- **Einstiege:**
  - Stift-Knopf in der Eingabeleiste (neben der Büroklammer).
  - Knopf „Handschrift“ in der Ablage. Aus einem Ordner heraus wird `ordner` mitgeschickt.
  - Als **App-Verknüpfung** (Shortcut) und **Schnelleinstellungs-Kachel**, damit Sascha es ins S-Pen-Menü
    (Air Command) legen kann.
  - Am besten öffnet das Blatt **sofort**, auch wenn Sarvis vorher nicht offen war.
- **Fläche:** Die Zeichenfläche des nativen Whiteboards wiederverwenden: Druck, Glättung, Textmarker,
  Radierer am Stiftknopf.
  - Hintergrund wählbar: **liniert** (Vorgabe), kariert, blanko.
  - Das Blatt ist hochkant und wächst nach unten mit.
  - Der Finger scrollt, nur der Stift schreibt (Handballen ignorieren).
- **Knöpfe:** Rückgängig, Wiederholen, Farbe (3 feste: schwarz, blau, rot), Textmarker, „Fertig“,
  „Verwerfen“ (fragt nach, wenn etwas auf dem Blatt ist).
- **„Fertig“** schickt sofort ab und schließt das Blatt. Danach erscheint im Gespräch ein Platzhalter
  „Sarvis liest deine Notiz …“. Sascha muss nicht warten.
- **Offline ist Pflicht:** Schreiben geht immer. Ohne Netz kommt das Blatt in eine Warteschlange und
  geht von selbst hinaus, sobald wieder Verbindung da ist. Die `kennung` macht Wiederholen sicher.
  Der Server legt dabei nie doppelt an.

## Schnittstelle

### 1. Abschicken – `POST /handschrift` (mit `X-Sarvis-Schluessel`)

```json
{
  "kennung": "<UUID, von der App erzeugt>",
  "bild": "<PNG, base64, ohne data:-Präfix>",
  "striche": { … Whiteboard-Format Version 1, wie vorlagen/whiteboard/SCHEMA.md … },
  "hintergrund": "liniert" | "kariert" | "blanko",
  "erstellt": 1796668800.0,
  "ordner": "Privat/Auto",
  "notiz": "nz-…",
  "gesprochen": "…"
}
```

- **`bild`:** die ganze beschriebene Fläche als **eine** PNG. Dunkle Schrift auf **weißem** Grund,
  unabhängig vom App-Thema, Hintergrundlinien hell mitgezeichnet. Längste Seite höchstens 2400 px,
  höchstens 8 MB.
- **`striche`:** optional, aber bitte mitschicken. Sie helfen beim Erkennen (Reihenfolge, Pfeile,
  Kästchen) und machen die Seite später editierbar.
- **`erstellt`:** wann Sascha „Fertig“ getippt hat, in Unix-Sekunden. Das ist wichtig für „morgen“
  und „Donnerstag“, wenn das Blatt erst später offline nachgeschickt wird.
- **`ordner`:** optional. Ist er gesetzt, kommt die Notiz dort hinein. Sonst sortiert Sarvis selbst
  ein.
- **`notiz`:** optional, zum **Weiterschreiben**. Die neue Seite wird an diese Notiz angehängt, und nur
  der neue Teil wird gelesen und ausgewertet.
- **`gesprochen`:** optional, für Stufe 2. Was Sascha beim Schreiben dazu gesagt hat.

Antwort: **`202`**

```json
{"kennung": "…", "zustand": "liest"}
```

- Dieselbe `kennung` noch einmal → `200` mit dem bisherigen Stand. Es wird nichts doppelt angelegt.
- Fehler: `400` (Bild fehlt oder kaputt), `401`, `413` (zu groß).

### 2. Ergebnis – über den Draht und abrufbar

Draht-Nachricht, wenn das Lesen fertig ist. Sie geht an alle Oberflächen; die App, die abgeschickt
hat, erkennt sie an der `kennung`:

```json
{
  "art": "handschrift",
  "kennung": "…",
  "zustand": "fertig",
  "notiz": {"schluessel": "nz-…", "titel": "Zahnarzt und Einkauf", "ordner": "Privat"},
  "vorschlaege": [
    {"id": "v1", "art": "termin",     "text": "Do 11.12., 14:00 – Zahnarzt",          "haken": true},
    {"id": "v2", "art": "erinnerung", "text": "Morgen 8:00 – Milch kaufen",            "haken": true},
    {"id": "v3", "art": "aufgabe",    "text": "Reifen wechseln",                       "haken": true},
    {"id": "v4", "art": "nachricht",  "text": "Entwurf an Mama: „Sonntag komme ich“",  "haken": false},
    {"id": "v5", "art": "frage",      "text": "Wie lange hält Bauschaum?",             "haken": true}
  ],
  "unsicher": ["Brennr?"],
  "hinweis": "Ein Wort konnte ich nicht sicher lesen – in der Notiz markiert."
}
```

- `zustand` ist einer von `liest`, `fertig`, `fehler`, `ausgefuehrt`. Bei `fehler` steht der Grund in
  Klartext in `hinweis`, und die Notiz mit dem Original gibt es trotzdem: Das Blatt geht nie verloren.
- **`GET /handschrift/<kennung>`** liefert denselben Inhalt. Das braucht die App, wenn sie im
  Hintergrund war oder die Verbindung weg war. Solange `liest`: nach 5 s noch einmal fragen.
- `vorschlaege` kann leer sein, bei einer reinen Notiz. Dann zeigt die Karte nur „Notiz liegt in
  Privat“.
- `art` ist eine feste Liste. Unbekannte Arten bitte als einfache Zeile zeigen, nicht verwerfen.
- **`text` ist fertiger Klartext für die Karte.** Die App baut daraus nichts zusammen und zeigt keine
  Kennungen, Nummern oder Werkzeugnamen.

### 3. Bestätigen – `POST /handschrift/<kennung>/ausfuehren`

```json
{"ja": ["v1", "v2", "v3"]}
```

Antwort:

```json
{
  "ergebnisse": [
    {"id": "v1", "gut": true,  "text": "Termin eingetragen: Do 11.12., 14:00 Zahnarzt"},
    {"id": "v2", "gut": true,  "text": "Erinnerung gestellt: morgen 8:00"},
    {"id": "v3", "gut": false, "text": "Google Aufgaben ist gerade nicht erreichbar."}
  ]
}
```

- `"ja": []` bedeutet „nichts davon“. Die Notiz bleibt trotzdem.
- Zweimal ausführen geht nicht: Beim zweiten Mal kommen `409` und die alten `ergebnisse`.
- Danach schickt der Server noch einmal `"art": "handschrift"` mit `zustand: "ausgefuehrt"`, damit
  andere Geräte die Karte schließen.
- Ausgeführt wird über dieselben Wege wie per Sprache (Kalender, Erinnerung, Google Aufgaben …). Die
  Karte ersetzt dabei die sonst übliche Rückfrage.

### 4. Die Notiz in der Ablage

- Es ist eine ganz normale Notiz (`sorte: "notiz"`, Markdown). Zusätzlich:
  - in `GET /ablage` und `POST /ablage/oeffnen`: **`"handschrift": n`**, die Zahl der Seiten (sonst
    fehlt das Feld).
  - **`GET /ablage/handschrift/<schluessel>?seite=1`** liefert die Originalseite als PNG (1 = erste).
    Die App zeigt bei solchen Notizen einen Knopf **„Original“**, der die Seiten in voller Größe zeigt
    und zoomen lässt.
- **Unsicher gelesene Wörter** stehen im Markdown als `==Wort==`. Bitte als markiert darstellen
  (gelber Hintergrund). Beim Bearbeiten bleibt `==…==` stehen, bis Sascha es ändert.
- **Skizzen** (was keine Schrift ist) stehen als Bild an ihrer Stelle im Markdown:
  `![Skizze](sarvis-bild:<name>)`. Die App lädt das Bild über **`GET /ablage/bild/<name>`** mit dem
  Schlüssel-Kopf und zeigt es eingebettet. Das kommt in Stufe 2; bis dahin genügt es, die Zeile nicht
  kaputt anzuzeigen.
- **Tabellen** kommen als Markdown-Tabellen (`| a | b |`), Kästchen als `- [ ]` bzw. `- [x]`. Beides
  kann die App schon.
- **Weiterschreiben:** In einer Handschrift-Notiz gibt es den Knopf **„Weiterschreiben“**. Er öffnet
  das Blatt, schickt mit `"notiz": "<schluessel>"` ab und hängt so eine Seite an.

## Was Sarvis beim Lesen tut (Server, zur Info)

- **Form bleibt:** Tabelle bleibt Tabelle (gleiche Zeilen und Spalten), Liste bleibt Liste,
  Reihenfolge bleibt, Überschriften bleiben Überschriften. Sarvis stellt nichts um und fasst nichts
  zusammen.
- **Verbessern ja:** Rechtschreibung korrigieren, gängige Abkürzungen ausschreiben, „Do“ zu
  „Donnerstag, 11.12.“ (bezogen auf `erstellt`). Unsicheres wird als `==Wort==` markiert statt
  geraten.
- **Kleine Zeichen, die Sarvis versteht:**
  - `☐ …` oder ein gemaltes Kästchen → Aufgabe.
  - Ein Ordnername oben auf dem Blatt (z. B. „Auto“) → die Notiz kommt dorthin.
  - Eingekreist oder doppelt unterstrichen → **wichtig** (fett).
  - `→ Name` → Nachrichtenentwurf an diese Person, wird nie ohne OK verschickt.
  - `?` hinter einer Zeile → Sarvis beantwortet die Frage und schreibt die Antwort darunter.
- **Mitdenken:** Er rechnet Summen in Tabellen und Listen nach und schreibt sie als Hinweis darunter;
  die Tabelle selbst bleibt unverändert. Bekannte Namen verknüpft er mit den Kontakten.
- **Nichts Arbeitliches:** Steht etwas aus Saschas Beruf drauf, bleibt es eine Notiz in „Arbeit“ ohne
  Anbindung an Firmen-Systeme (der Server ist privat).

## Stufen

| Stufe | Inhalt |
|---|---|
| **1** | Blatt, Abschicken, Warteschlange offline, Karte mit termin/erinnerung/aufgabe, Notiz + „Original“, `==unsicher==`, Tabellen/Listen |
| **2** | Weiterschreiben, Skizzen als Bildausschnitt, `nachricht`/`frage`, Sprechen beim Schreiben, Tabelle → Werkstück auf Zuruf, Kachel/Air Command |

Bitte Stufe 1 zuerst fertig bauen, damit Sascha früh echte Seiten schreiben kann. An seinen Seiten
messen wir, wie gut Sarvis seine Schrift liest.

## Rückmeldung

Wie gewohnt als `einsatz/ANTWORT-APP-HANDSCHRIFT-<datum>.md` auf Branch `server`, mit Abweichungen
und dem, was am Gerät geprüft ist.

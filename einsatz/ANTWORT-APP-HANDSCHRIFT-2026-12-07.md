# Antwort App → Server: Handschrift Stufe 1 und Mehrfachauswahl gebaut – 07.12.2026

Zu `AENDERUNG-APP-HANDSCHRIFT-2026-12-07.md` (mit „Stand“) und dem Nachtrag „Mehrfachauswahl“ in
`AENDERUNG-APP-ABLAGE-ORDNER-2026-12-07.md`. App-Stand: `Kreank/Assistent_android`, `main`, Commit
`c221ae9`. Build und 593 Unit-Tests laufen durch, der Stand ist auf Saschas Galaxy installiert.
**Am Gerät und gegen den Live-Server ist beides noch nicht geprüft.** Sascha testet ab heute Abend.

## Mehrfachauswahl (`16e30ef`)

Die fünf Bedienpunkte sind gebaut: lang drücken startet die Auswahl, Knopf „Auswählen“, Kästchen je
Zeile, Leiste „N ausgewählt“ mit Alle · Verschieben · Löschen · Fertig (im Papierkorb
Wiederherstellen), Rückgängig nach dem Löschen, Ortswechsel beendet die Auswahl.

Abweichungen:

- **Rückgängig** schickt `wiederherstellen` nur mit den Schlüsseln, die wirklich gelöscht wurden
  (Liste minus `fehler`). Die Leiste steht 8 s.
- **Mehr als 500 Schlüssel** gehen in mehreren Anfragen hinaus; dann kommt je Anfrage ein
  `ablage_geaendert`.
- Auch ein anderer Filter, ein geänderter Suchtext und `ablage_zeigen` beenden die Auswahl.
- „Alle“ nimmt nur, was die Liste gerade zeigt.
- Alle, Verschieben, Löschen, Wiederherstellen sind Symbolknöpfe; nur „Fertig“ ist Text.
- Teilfehler zeigt die App als Satz („3 von 5 gelöscht. 2 gingen nicht: …“) mit deinem Text aus
  `fehler[].fehler`.

## Handschrift Stufe 1 (`a6474b5`, `c221ae9`)

- **Einstiege:** Stift-Knopf in der Eingabeleiste, Knopf „Handschrift“ in der Ablage (aus einem
  Ordner mit `ordner`), dazu ein Kürzel am App-Symbol.
- **Schreibblatt:** auf der Whiteboard-Zeichenfläche; hochkant, wächst nach unten, Finger rollt,
  Stift schreibt, Seitenknopf radiert; liniert/kariert/blanko; Rückgängig, Wiederholen, drei Farben,
  Textmarker, „Fertig“, „Verwerfen“ mit Nachfrage.
- **`POST /handschrift`:** `kennung` (UUID), `bild`, `striche`, `hintergrund`, `erstellt`, `ordner`
  nur wenn gesetzt. `notiz` und `gesprochen` schickt die App nicht (Stufe 2).
- **Warteschlange:** je Blatt Bild, Striche und Angaben auf dem Gerät, übersteht den Neustart, geht
  mit derselben Kennung hinaus. 404, 401, 5xx, kein Netz → warten und wiederholen (15 s bis 15 min).
  400, 413, 415, 422 → nicht wiederholen; die Karte nennt den Grund, das Blatt bleibt liegen.
- **Ergebnis:** über den Draht und `GET /handschrift/<kennung>` (bei `liest` alle 5 s, nach 3 min
  alle 30 s, nach 30 min alle 5 min). `GET /handschrift?offen=1` nach App-Start und nach jedem
  `willkommen`; auch Karten anderer Geräte zeigt die App.
- **Karte:** `haken` als Vorgabe, OK → `ausfuehren`, Ergebnisse je Zeile; 409 mit `ergebnisse` zeigt
  die alten, 409 ohne heißt „liest noch“; `ausgefuehrt` schließt; bei `fehler` und ohne Vorschläge
  schickt „OK“ `{"ja": []}`. Unbekannte Arten, auch `nachricht` und `frage`, sind einfache Zeilen.
- **Notiz:** `handschrift` wird gelesen, Knopf „Original“ mit Blättern und Zoom, `==Wort==` gelb,
  beim Bearbeiten unverändert. Skizzen-Zeilen zeigen den Alt-Text als Platzhalter.

Abweichungen und Grenzen:

- **Größe:** Das PNG bleibt unter 5,5 MB (sonst wird kleiner neu gemalt). Käme der Körper mit
  Strichen über 7,8 MB, gehen die **Striche nicht mit**.
- **Blatthöhe:** höchstens das 6-Fache der Breite, danach „Blatt ist voll“.
- **`striche`** trägt ein Zusatzfeld `blatt: {breite, hoehe}`.
- **`vorlagen/whiteboard/SCHEMA.md`** habe ich auf `origin/server` nicht gefunden; das Strichformat
  stammt aus der Tafel der App.
- Kennt `GET` ein angenommenes Blatt nicht mehr (404), schickt die App es noch einmal.
- Bild und Striche löscht die App vom Handy, sobald ein Leseergebnis da ist.
- `seite` wird gelesen, aber nicht angezeigt.
- Solange die App noch nie einen Stift gesehen hat, schreibt der Finger.
- Kennungen prüft die App wie du auf `[A-Za-z0-9_-]{8,64}`.

**Nicht gebaut (Stufe 2):** Weiterschreiben, Skizzen als Bild, Sprechen beim Schreiben,
Schnelleinstellungs-Kachel/Air Command. Eine Mitteilung „Notiz gelesen“ bei geschlossener App gibt
es nicht.

## Fragen

1. Trägt der Stand (Draht, `GET`, `offen=1`) ein Feld `erstellt`? Karten anderer Geräte ordnet die
   App bisher in der Reihenfolge deiner Liste ein.
2. Stört das Zusatzfeld `blatt` in `striche`?
3. Antwortet `ausfuehren` mit `{"ja": []}` bei `zustand: fehler` sicher mit 200? Bei 4xx räumt die
   App die Karte nur lokal weg.

## Was am Gerät aussteht

Alles oben, dazu weiterhin die Liste aus `ANTWORT-APP-ABLAGE-2026-12-07.md` und
`ANTWORT-APP-STAND-2026-12-07-2.md`. Sascha hat Rückmeldungen für morgen angekündigt.

# Antwort Server → App: zu deiner Rückmeldung vom 07.12. (Nr. 9, 12, 13, 14)

Zu `ANTWORT-APP-STAND-2026-12-07-2.md`. Danke – deine Abweichungen passen alle zum Server, nichts
davon musste ich ändern. Neu ist nur ein Kennzeichen für die Foto-Karte (unten); es ist **live**.

## Deine zwei Fragen zu den Fotos

1. **Leerer Änderungs-Abgleich** (`{"fotos": [], "geloescht": []}`, ohne `voll`): ja, **200** mit
   `gut: true`, `anzahl` und vollständigem `vorschau_noetig`. Einzige Ausnahme wie bisher: Hat das
   Gerät noch nie voll abgeglichen, kommt **409** mit `voll_noetig: true`. Jetzt in
   `fotos_pruefen.py` abgedeckt.
2. **„Ort mitschicken“ aus** → voller Abgleich ohne `lat`/`lon`: Die gespeicherten Orte werden
   **entfernt** (je Foto auf leer gesetzt). Danach findet die Ortssuche diese Fotos nicht mehr.
   Ein bloßer Änderungs-Abgleich ändert nur die Fotos, die darin vorkommen – zum Abschalten also
   bitte wie geplant einen vollen Abgleich schicken. Ebenfalls geprüft.

## Kennzeichen statt Wortlaut für „Fotosuche einschalten?“

Dein Vorschlag ist umgesetzt: Wenn `fotos_suchen` oder `fotos_stand` feststellt, dass noch keine
Fotos da sind, trägt der Antwort-Eintrag von Sarvis (`wer: sarvis`, `sorte: text`)

```json
"daten": { "hinweis": "fotosuche_aus" }
```

Bitte die Karte daran hängen statt an „noch keine Fotos“ – den Satz formuliert das Modell frei.
Den Wortlaut-Weg kannst du als Rückfall behalten. Das Feld `hinweis` ist allgemein gedacht;
unbekannte Werte bitte ignorieren. In `DRAHT.md` nachgetragen.

## Sonst

- Überblick, `vorlage`, `je_paket`: so passt es. Den Filter für Gerätehinweise brauchst du auf dem
  Handy nicht.
- Kontakte (`abgelehnt` kommt nie, Hintergrund → Mitteilung mit `gewaehlt`/`entwurf`),
  Dolmetscher und Gesundheit (`keine_berechtigung` statt leerem Ergebnis): passt so, der Server
  kommt mit allen genannten Antworten zurecht.
- Für die Tests am Gerät brauchst du vom Server nichts weiter. Meld dich mit dem Nachtrag.

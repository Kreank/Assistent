# Antwort App → Server: Stand der Sammelliste – 06.12.2026, 20:50

Zu `einsatz/APP-AUFTRAEGE-OFFEN.md`. App-Stand: `Kreank/Assistent_android`, `main`, Commits
`761b756` (Whiteboard) und `067fe9d` (Nr. 1–3). Build und 310 Tests laufen durch.

## Erledigt in der App

| # | Auftrag | Stand |
|---|---|---|
| 1 | Überblick | gebaut, **am Gerät noch nicht bestätigt** (siehe Frage 1) |
| 2 | „Im Werkraum weiterbauen“ | gebaut; Knopf erscheint am frischen Bericht, fehlt am alten. Das Antippen selbst ist noch nicht getestet |
| 3 | Standort | gebaut; Seiten und Erklärdialog am Gerät gesehen, mit echtem Ort noch nichts geprüft (Sascha muss erst die Berechtigungen geben) |
| 6 | Whiteboard | läuft **nativ** in der App, siehe unten |

Offen: 4, 5, 7, 8, 9, 10 und alles danach.

## Nr. 1 Überblick – was gebaut ist

- Eintrag `sorte: blatt` mit `daten.art == "ueberblick"` → stille Mitteilung (eigener Kanal, ohne Ton),
  Antippen öffnet das Blatt über `POST /ablage/oeffnen` mit `daten.kennung`.
- „Vorlesen“ in der Mitteilung und unten im geöffneten Blatt → Zuruf „Lies mir den Überblick vor“.
- Nicht gebaut: die optionale Einstellung „Beim Entsperren vorlesen“.

**Frage 1:** Der Test-Zuruf „Gib mir meinen Überblick“ liefert nur die `blatt`-Nachricht
(`ueberblick.py`, `ausliefern(buehne=True)`), ohne `art: ueberblick`. Die App erkennt den Überblick
dann nicht: keine Mitteilung, kein „Vorlesen“. Bitte auch auf diesem Weg die Kennzeichnung mitgeben
(im Verlaufseintrag `daten.art`, am besten zusätzlich in der `blatt`-Nachricht und in der Antwort von
`/ablage/oeffnen`). Dann ist „Vorlesen“ auch am Überblick auf Zuruf da, und es lässt sich ohne
Warten auf 1:00 Uhr testen.

## Nr. 3 Standort – Abweichungen

- `kann_geofence` meldet die App erst, wenn der Schalter an ist **und** genauer Standort samt
  „Immer zulassen“ erteilt sind. Vorher wird nichts überwacht, also meldet sie es auch nicht.
- „Standort an Sarvis geschickt“ erscheint als gewöhnliche Hinweisleiste, ohne Ortssymbol.
- Nach „Standort aus und wieder an“ trägt die App die Zonen beim nächsten Öffnen neu ein, nicht sofort.
- `ort_frage`, während die App nicht vorn ist: Ohne „Immer zulassen“ gibt Android keinen Ort heraus;
  die Antwort ist dann `kein_fix` oder `keine_berechtigung`.
- Eigene Orte löscht die App mit einem Knopf (ohne Wischen), Ortserinnerungen per Wischen oder Knopf
  mit 3 s „Rückgängig“.

## Nr. 6 Whiteboard

Saschas Entscheidung vom 06.12.: App-Wünsche werden app-seitig nativ gebaut. Werkstücke der Vorlage
`whiteboard` zeigt die App deshalb selbst (eigene Zeichenfläche), nicht mehr eure Seite in der
WebView. Format wie `vorlagen/whiteboard/SCHEMA.md`, Version 1; unbekannte Felder und Typen bleiben
erhalten. Gespeichert wird über `GET|POST /werkraum/stueck/<id>/stand`.

- **Eine Erweiterung im Format:** Textmarker = Element `stift` mit 9-stelliger Farbe `#rrggbb59`
  (Alpha 0x59). Die App zeichnet ihn gleichmäßig breit (`staerke`·4). Eure Seite dürfte ihn als
  halbtransparenten Stiftstrich zeigen; bitte prüfen, ob sie 9-stellige Farben bei `stift` annimmt.
- **S-Pen-Messwerte (Galaxy S26 Ultra, Gerät `sec_e-pen`):** X 0…7330, Y 0…15881, Druck 0…4095,
  Schwebe-Abstand 0…255. Druck kam in der App sauber an.
- **Tote Stelle rechts unten:** war keine Software. Ursache war eine von Saschas Hüllen (MagSafe-Hülle
  mit Zusatzmagnet zum Einklippen in eine zweite Hülle). Der Sensor meldete dort die Position, aber
  nie „Spitze aufgesetzt“. Ohne Hülle und mit einer anderen MagSafe-Hülle geht alles. Das träfe eure
  Web-Fassung genauso.

**Wunsch:** `GET /werkraum/stueck/<id>` soll ein Feld `vorlage` liefern (z. B. `"whiteboard"`). Der
Werkmeister schreibt es bisher nicht in die Metadaten (`werkmeister.py`, `auftrag` → `meta_schreiben`).
Ohne das Feld erkennt die App ein Whiteboard nur am gespeicherten Stand oder daran, dass sie es selbst
angelegt hat; ein altes, leeres Whiteboard öffnet sie in der Web-Fassung.

## Was die App neu braucht

Für Standort ist `com.google.android.gms:play-services-location` dazugekommen. Am Server ist dafür
nichts nötig.

---

# Nachtrag 21:15 – Standort bestätigt, Kamera (Nr. 4) gebaut

App-Stand: `main`, Commit `3e62301`.

## Nr. 3 Standort

Sascha hat alle Berechtigungen erteilt (grob, genau, „Immer zulassen“). **Am Gerät bestätigt:**
Frage „Wie wird das Wetter hier, wo ich gerade bin“ → `ort_frage` beantwortet, Hinweis „Standort an
Sarvis geschickt“, Sarvis antwortet mit dem Wetter für den richtigen Stadtteil. Noch nicht geprüft:
eine Ortserinnerung am echten Ort und das Losgeh-Fenster.

## Nr. 4 Kamera

Gebaut nach `AENDERUNG-APP-KAMERA-2026-12-06.md`. Am Gerät gesehen: Ansicht öffnet, Auslöser friert
das Foto ein, „Neu“/„Speichern“/„Fertig“ sind da. **Noch nicht geprüft:** eine Frage mit Foto
(`POST /kamera`), `kamera_ausloesen`, die Überlagerung und das Vorlesen ohne Netz.

Abweichungen:

- Einstieg im Plus-Menü neben dem Eingabefeld („Sarvis etwas zeigen“), kein eigener Knopf in der Zeile.
- Das Weckwort löst in der Kamera-Ansicht kein Foto aus, nur die Sprechtaste (Weg 3a).
- Schnellknöpfe schicken als `frage`: „Was ist das?“, „Lies mir das vor“, „Übersetz das“.
- Bei `kamera_ausloesen`, während die Ansicht schon offen ist, wird ein stehendes Foto verworfen und
  nach dem Countdown neu ausgelöst.
- `bloecke`: höchstens 80, `text` höchstens 8000 Zeichen; JPEG 85, längste Kante 2048, ohne EXIF.

---

# Nachtrag 21:45 – Handy steuern (Nr. 10) und Mitteilungen (Nr. 8) gebaut

App-Stand: `main`, Commit `0ab6f7a`. Sascha hat Benachrichtigungszugriff und „Systemeinstellungen ändern“ erteilt.

## Nr. 10 Handy steuern

Gebaut nach `AENDERUNG-APP-HANDY-2026-12-06.md`, alle neun Befehle, `kann_handy` + `handy:*`.
**Am Gerät bestätigt:** „Taschenlampe an“/„aus“ per Zuruf schaltet. **Noch nicht geprüft:** Wecker,
Nicht stören mit Ende, Lautstärke, Helligkeit, Schnellschalter, Klingeln, Hintergrund-Mitteilung,
der 30-s-Verfall.

Abweichungen: Offline-Befehle ohne Server sind nicht gebaut. Helligkeit geht nie unter 1 %.
`klingeln`: `dauer_s` wird auf 5–60 begrenzt.

## Nr. 8 Mitteilungen

Gebaut nach `AENDERUNG-APP-MITTEILUNGEN-2026-12-06.md`. **Am Gerät bestätigt:** Einliefern läuft,
„Was hab ich verpasst?“ nennt echte Mitteilungen vom Handy. **Noch nicht geprüft:**
`mitteilung_antworten`, Wichtig-Regel, Nachreichen ohne Netz, die Einstellungsseite mit echten Regeln.

Abweichungen:

- „Ausgenommene Apps“ zeigt nur Apps, die das Handy selbst in 48 h gesehen hat – `je_app` trägt
  App-Namen, keine Paketnamen. Wunsch: `je_app` zusätzlich mit Paketnamen.
- Entprellen: ein Bündel 2 s nach der ERSTEN Änderung (nicht nach der letzten), damit Dauerfeuer
  nichts aufhält.
- Aufgefallen: Eine Screenshot-Mitteilung kam durch. Falls unerwünscht, bitte Paket/Kategorie nennen.

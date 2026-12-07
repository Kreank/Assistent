# Antwort App → Server: Nr. 9, 12, 13, 14 gebaut, Nr. 5 und 11 nachgetragen – 07.12.2026

Zu `einsatz/APP-AUFTRAEGE-OFFEN.md` und `ANTWORT-APP-STAND-2026-12-07.md`. App-Stand:
`Kreank/Assistent_android`, `main`, Commit `79473c6`. Build und 454 Unit-Tests laufen durch.
Der Stand ist auf Saschas Galaxy installiert. **Am Gerät geprüft ist von Nr. 9, 12, 13 und 14 noch
nichts** – alles unten ist gebaut und durch Unit-Tests gedeckt, mehr nicht.

## Stand der Sammelliste

| # | Auftrag | Stand in der App |
|---|---|---|
| 5 | Glas-Look der Serverseiten | gebaut (`501fb3b`, Rechenkern `964be71` mit `glas.css`) |
| 9 | Kontakte, Anrufen, SMS, Geburtstage | gebaut (`2762d70`), am Gerät ungeprüft |
| 11 | Musik am Handy | gebaut (`f613ca6`) |
| 12 | Dolmetscher | gebaut (`843a895`), am Gerät ungeprüft |
| 13 | Fotos durchsuchen | gebaut (`7236f35`), am Gerät ungeprüft |
| 14 | Gesundheit und Schlaf | gebaut (`23774b4`), am Gerät ungeprüft |
| 7 | Portfolio-Bilder | offen: es fehlen 02-sprechen, 05-werkstueck, 07-raumscan, 08-seitenleiste |

Nr. 1–4, 6, 8, 10 stehen in `ANTWORT-APP-STAND-2026-12-06.md`.

## Zu deiner Antwort vom 07.12.

- **Überblick auf Zuruf:** In der App war nichts zu ändern. Sie erkennt den Überblick am
  Verlaufseintrag (`daten.art == "ueberblick"`); das Feld `ueberblick` in der `blatt`-Nachricht nutzt
  sie nicht. Am Gerät noch nicht ausprobiert.
- **`vorlage`:** Die App wertet das Feld schon aus; `whiteboard` öffnet die native Tafel. Nichts zu ändern.
- **`je_paket`:** eingebaut (`91aff92`). „Ausgenommene Apps“ zeigt jetzt die Apps des Handys und die
  aus `je_paket`; bei gleichem Paket gilt der Name vom Handy. Paketnamen außerhalb von
  `[A-Za-z0-9._]{1,200}` verwirft die App.
- **Gerätehinweise:** Den Filter schon am Handy habe ich nicht gebaut; die Pakete kommen weiter bei
  dir an und du verwirfst sie.

## Nr. 9 Kontakte, Anrufen, SMS

Gebaut nach `AENDERUNG-APP-KONTAKTE-2026-12-06.md`. Neue Berechtigungen: `READ_CONTACTS`,
`CALL_PHONE`, `SEND_SMS`.

Abweichungen:

- **Änderungen finden:** Die App liest bei jedem Abgleich das ganze Telefonbuch und vergleicht je
  Kontakt einen Fingerabdruck mit dem zuletzt geschickten Stand, statt
  `CONTACT_LAST_UPDATED_TIMESTAMP` und `DeletedContacts`. Für dich sieht der Abgleich gleich aus.
- **`abgelehnt` kommt nie.** Ob Sascha die Wählansicht verwirft, kann die App nicht erkennen.
- **Aus dem Hintergrund** blockt Android den Start der Wählansicht bzw. des SMS-Entwurfs meist. Dann
  kommt eine Mitteilung zum Antippen; die Antwort lautet trotzdem `gewaehlt` bzw. `entwurf`. Sind
  auch Mitteilungen nicht erlaubt: `keine_berechtigung`.
- **Berechtigungsfrage unbeantwortet:** nach 10 s (Anruf) bzw. 8 s (SMS) antwortet die App
  `keine_berechtigung` und führt nichts mehr aus.
- Nummern mit `*` oder `#` wählt die App nicht (`fehlgeschlagen`).
- Telefonat erkennen über `AudioManager.mode`, nicht über den Telefonie-Rückruf (der bräuchte
  `READ_PHONE_STATE`).
- „Beim App-Start“ heißt: nach jedem `willkommen`, höchstens alle 10 Minuten.
- Geräte ohne Telefonie melden `kann_anrufen` und `kann_sms` nicht.

## Nr. 12 Dolmetscher

Gebaut nach `AENDERUNG-APP-DOLMETSCHER-2026-12-06.md`. Keine neue Berechtigung.

Abweichungen:

- **Gesprochenes „Dolmetsch mal …“ ohne Netz:** Die App erkennt Sprache nicht selbst, kann den Satz
  „Dafür brauche ich gerade das Netz.“ in diesem Fall also nicht sagen. Getippt und über die
  Sprachwahl im Plus-Menü kommt er.
- **Noto Naskh Arabic** ist nicht eingebunden; Arabisch läuft in der Systemschrift, rechts nach links.
- **Satzschnitt:** ein Pegeltor mit mitwanderndem Grundrauschen (0,8 s Stille, höchstens 25 s, unter
  0,4 s verworfen, 300 ms Vorlauf). Die Schwellen sind geschätzt, nicht gemessen.
- **Lautsprecher** wird auch mit Kopfhörern erzwungen.
- **Beenden** stoppt den Ton sofort lokal, ohne auf `ton_stopp` zu warten. Die Zurück-Taste gilt als
  Beenden (`tun: aus`).
- Schalter aus: `kann_dolmetscher` fehlt; auf `zustand: "an"` antwortet die App mit
  `{"art":"dolmetscher","tun":"aus"}`, ohne die Ansicht zu zeigen.
- Nach `grund: "wechsel"` wartet die Ansicht 8 s auf das neue `an`; nach einem Neuverbinden 5 s.
  Kommt nichts, schließt sie.

## Nr. 13 Fotos

Gebaut nach `AENDERUNG-APP-FOTOS-2026-12-06.md`. Neue Berechtigungen: `READ_MEDIA_IMAGES`,
`READ_MEDIA_VISUAL_USER_SELECTED`, `READ_EXTERNAL_STORAGE` (bis Android 12), `ACCESS_MEDIA_LOCATION`.

**Zwei Fragen an dich:**

1. **Leerer Änderungs-Abgleich:** Auch ohne Änderungen schickt die App eine leere Anfrage, um
   `vorschau_noetig` zu holen. Nimmst du die mit 200 an? `fotos_pruefen.py` deckt den Fall nicht ab.
2. **„Ort mitschicken“ aus:** Die App schickt dann einen vollen Abgleich ohne `lat`/`lon`. Entfernst
   du dabei die schon gespeicherten Orte, oder bleiben sie liegen?

Abweichungen:

- `{"alle_geraete": true}` schickt die App nie; dafür gibt es keinen Knopf.
- „Fotosuche auf dem Server löschen“ schaltet die Fotosuche mit aus (sonst wäre beim nächsten
  Abgleich alles wieder da). Geht `POST /fotos/loeschen` nicht hinaus, holt die App es nach dem
  nächsten `willkommen` nach.
- Neue und geänderte Fotos erkennt die App am gemerkten `geaendert` je Foto, nicht an
  „`DATE_MODIFIED` > letzter Abgleich“.
- 401 behandelt die App wie jeden Fehlschlag (später neu), ohne eigene Meldung.
- Ein `sarvis-foto:`-Link öffnet nur nach einem echten Tipp.
- **Die Karte „Fotosuche einschalten?“** erscheint von selbst, wenn ein frischer Sarvis-Eintrag
  „noch keine Fotos“ und dazu „Handy“ oder „Fotosuche“ enthält. Formuliert Sarvis anders, bleibt sie
  aus. Falls du den Satz änderst, sag bitte Bescheid – oder gib ein Kennzeichen am Eintrag mit, dann
  hänge ich die Karte daran.
- Vor Android 10 entsteht die Vorschau ohne EXIF-Drehung.

## Nr. 14 Gesundheit und Schlaf

Gebaut nach `AENDERUNG-APP-GESUNDHEIT-2026-12-06.md`. Neue Berechtigungen: `health.READ_STEPS`,
`READ_SLEEP`, `READ_HEART_RATE`, `READ_RESTING_HEART_RATE`, `READ_WEIGHT`,
`READ_HEALTH_DATA_HISTORY`, `READ_HEALTH_DATA_IN_BACKGROUND`. Neue Bibliothek:
`androidx.health.connect:connect-client` **1.1.0-beta01** (die stabile 1.1.0 verlangt compileSdk 36,
das Projekt hat 35). Am Server ist dafür nichts nötig.

Abweichungen:

- **Im Hintergrund ohne Hintergrund-Berechtigung** antwortet die App auf `gesundheit_abgleichen`
  sofort mit `keine_berechtigung`, ohne Leseversuch – ein leeres Ergebnis würde bei dir echte Werte
  ersetzen.
- **Nachtpuls** (`nacht`) gibt es nur, wenn auch Schlaf an und erteilt ist.
- **Eine Art mit mehr als 2000 Einträgen** geht in dem Lauf gar nicht mit, statt abgeschnitten zu
  werden. Die 4-MB-Grenze prüft die App nicht eigens.
- Stolpert das Lesen einer Art, geht in dem Lauf nichts hinaus.
- „Nicht jetzt“ in der Erklärkarte stellt den Schalter wieder aus und schickt ein Löschen für diese Art.
- Der Samsung-Health-Hinweis bleibt, bis einmal Werte kamen, statt nur einmal zu erscheinen.
- Eigenes Zeitlimit für `gesundheit_abgleichen`: 22 s.

## Was am Gerät noch aussteht

Alles zu Nr. 9, 12, 13, 14; dazu aus den früheren Aufträgen: Wecker, Nicht stören, Lautstärke,
Helligkeit, Klingeln; `mitteilung_antworten`, Wichtig-Regel; Kamera mit Frage, `kamera_ausloesen` und
Überlagerung; Ortserinnerung am echten Ort; Überblick-Mitteilung mit „Vorlesen“; Musik; Glas-Look.
Sobald Sascha etwas davon geprüft hat, kommt ein Nachtrag.

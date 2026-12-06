# Fahrplan: neue Funktionen für Sarvis – Stand 06.12.2026

Sascha hat am 06.12. alle zwölf Vorschläge freigegeben („Die sind alle geil!“). Dieser Plan
legt die Reihenfolge fest und trennt, was der Server baut und was die App nativ baut.
Für jede Etappe schreibt der Server beim Start eine `AENDERUNG-APP-<thema>-<datum>.md`
mit dem App-Teil; die App antwortet wie gewohnt.

## Grundsätze für alle Etappen

1. **Berechtigung erst, wenn die Funktion kommt.** Die App fragt im Moment der ersten Nutzung
   und sagt in einem Satz, wofür. In den App-Einstellungen gibt es je Funktion einen Schalter.
   Ist er aus, bleibt die Berechtigung ungenutzt.
2. **Daten bleiben bei uns.** Alles geht nur an den eigenen Server, nie zu Dritten. Ausnahme ist
   wie bisher Claude als Kopf; Bilder und Mitteilungen gehen nur mit, wenn Sascha fragt.
3. **Mitteilungen anderer Leute** (WhatsApp, SMS) sind Daten Dritter: Sie werden nur kurz
   vorgehalten (48 h), nie ins Gedächtnis übernommen, außer Sascha sagt es ausdrücklich.
4. **Offline zuerst, wo es um den Ort geht.** Ortserinnerungen, Wecker, Taschenlampe und
   Anrufen laufen auf dem Handy auch ohne Netz.
5. **Antworten in Sarvis' Namen nur mit Rückfrage.** Ob Nachricht, SMS oder Anruf, Sarvis liest
   vorher in Klartext vor, was er schickt oder wen er anruft (Regel „Rückfragen in Klartext“).
6. **Sichtbar bauen:** Jede Etappe ist erst fertig, wenn sie in der App bedienbar ist, und
   der Server ist echt am Gerät getestet.

## Übersicht

| # | Etappe | Wer baut | Neue Berechtigung | Größe |
|---|---|---|---|---|
| 1 | Morgen- und Abend-Überblick | Server (App: Ton/Anzeige) | – | klein |
| 2 | Pakete verfolgen | Server | – | klein |
| 3 | Standort: Wege, Wetter, Losgeh-Warnung, Ortserinnerungen | App + Server | Standort (auch im Hintergrund) | mittel |
| 4 | Kamera mit Verstand | App + Server | – (Kamera ist da) | mittel |
| 5 | Benachrichtigungen lesen und beantworten | App + Server | Zugriff auf Benachrichtigungen | groß |
| 6 | Kontakte, Anrufen, SMS, Geburtstage | App + Server | Kontakte, Telefon, SMS | mittel |
| 7 | Handy steuern | App | Nicht stören | klein |
| 8 | Musik am Handy (jede App) | App + Server | – (kommt mit 5) | klein |
| 9 | Live-Dolmetscher | Server + App | – | mittel |
| 10 | Fotos durchsuchen | App + Server | Fotos | groß |
| 11 | Gesundheit und Schlaf (Galaxy Watch) | App + Server | Health Connect | mittel |
| 12 | Smart Home | Server | – | offen |

Die Reihenfolge folgt dem Nutzen im Alltag und baut aufeinander auf:
- Der Überblick (1) sammelt später auch Pakete (2), Geburtstage (6), Schlaf (11) und verpasste Nachrichten (5).
- Der Benachrichtigungszugriff (5) schaltet gleichzeitig die Musiksteuerung (8) frei.

---

## Etappe 1 – Morgen- und Abend-Überblick

**Wirkung:** Morgens zur gewählten Zeit (Vorschlag 7:00, am Wochenende später) meldet sich
Sarvis von selbst mit einem kurzen gesprochenen Überblick und einem Blatt zum Nachlesen:
- Termine
- Wetter
- fällige Briefe und Fristen aus dem Archiv
- Kontostand und auffällige Abbuchungen
- offene Aufgaben und Merkzettel
- laufende Werkmeister-Aufträge

Abends (Vorschlag 21:00) folgt die Vorschau auf morgen: erster Termin, Wetter, was vorzubereiten ist.

**Server:**
- Zeitplan je Wochentag, auf Zuruf änderbar („morgens erst um 8“, „am Wochenende nicht“).
- Der Bauplan wird aus den vorhandenen Werkzeugen zusammengestellt: Kalender, Wetter,
  `archiv_fristen`, Finanzen, Merkzettel, Aufträge.
- Ausgabe als Blatt im Glas-Look, dazu ein kurzer Sprechtext (höchstens 30 s) und Web-Push.
- Wenn nichts ansteht, sagt Sarvis das in einem Satz und füllt nicht auf.

**App:**
- Die Push-Mitteilung öffnet den Überblick.
- „Vorlesen“ per Knopf; auf Wunsch liest Sarvis beim Entsperren automatisch vor.

**Fertig, wenn:** Der Überblick kommt drei Tage hintereinander pünktlich mit echten Daten, und die Uhrzeit lässt sich per Sprache ändern.

## Etappe 2 – Pakete verfolgen

**Wirkung:** „Wann kommt mein Paket?“ Sarvis erkennt Versandmails selbst und sagt, wann etwas kommt. Ein Paket, das heute kommt, erscheint auch im Überblick.

**Server:**
- Gmail und Outlook regelmäßig nach Versandmails durchsuchen: DHL, Hermes, DPD, GLS, UPS, Amazon.
- Daraus Sendungsnummer, Händler und Ware lesen.
- Den Stand über die öffentlichen Sendungsseiten abfragen, wo die Bedingungen das erlauben; sonst gilt der Stand aus den Mails.
- Melden bei „heute in Zustellung“ und „zugestellt / in der Filiale“.

**App:** keine Änderung (nutzt Push und Blatt).

**Stand 06.12.2026 (gebaut, Zweig `etappe-pakete`):**
- `sarvis/werkzeuge/pakete.py`: Erkennung mit festen Regeln statt Modell. Alle 30 Minuten angestoßen von der Leitstand-Schleife. Speicher `/srv/data/sarvis/pakete.json`.
- Werkzeug `pakete` (still) mit Blatt „Pakete“ und Links zur offiziellen Sendungsverfolgung. Für den Überblick gibt es `ueberblick_zeilen(morgen)`.
- **Stand nur aus den Mails.** Kein Versanddienst bietet einen freigegebenen Weg ohne Anmeldung. DHL hat eine offizielle Schnittstelle, die aber einen Schlüssel aus dem Entwicklerportal braucht. Hermes, DPD, GLS und UPS haben nur Webseiten mit Bot-Schutz, Amazon nur das Kundenkonto. Die entscheidenden Mails („kommt heute“, „zugestellt“, „liegt in der Filiale“) schicken die Dienste ohnehin selbst.
- Prüfung: `einsatz/pakete_pruefen.py` mit erfundenen Mails.

## Etappe 3 – Standort

**Wirkung:**
- Wetter, Wege und „was ist hier in der Nähe“ ohne Ortsangabe.
- **Losgeh-Warnung:** Vor Terminen mit Adresse kommt „In 10 Minuten los, Stau auf der A100“.
- **Ortserinnerungen:** „Erinnere mich an Milch, wenn ich beim Edeka bin“, „… wenn ich zu Hause bin“.

**App (nativ):**
- Standort im Vordergrund, für Ortserinnerungen auch im Hintergrund (Android: „Immer erlauben“).
- Geofences über die Android-Ortsdienste: Sie lösen auf dem Handy aus, auch offline und auch, wenn die App zu ist.
- Der Server bekommt den Ort nur bei einer Frage und für die Losgeh-Warnung, und auch dann nur grob.
- Kein Bewegungsprotokoll.

**Server:**
- Eigene Orte (Zuhause, Arbeit, Lieblingsladen) liegen in der vorhandenen Ortsverwaltung.
- „Edeka“ heißt die nächste Filiale bzw. jede Filiale; das löst die Ortssuche auf.
- Die Losgeh-Warnung entsteht aus Kalender, Route mit Verkehrslage und Puffer.

**Fertig, wenn:** Eine Ortserinnerung löst im Feldtest am echten Laden aus, und eine Losgeh-Warnung kommt vor einem echten Termin.

## Etappe 4 – Kamera mit Verstand

**Wirkung:** Handy auf etwas halten und fragen. Je nach Frage sieht das so aus:

| Frage | Was Sarvis tut |
|---|---|
| „Was ist das?“ | Erkennen und erklären |
| „Lies mir das vor“ | Text vorlesen |
| „Übersetz das“ | Übersetzung, über das Bild gelegt |
| Typenschild | Gerät, Baujahr, Anleitung und Ersatzteil heraussuchen; die Daten auf Wunsch am Objekt (Raumscan) ablegen |
| Brief | Direkt ins Archiv |

**App (nativ):**
- Kamera-Ansicht in Sarvis mit Auslöser, auch auf Zuruf („schau mal“).
- Das Bild geht mit der Frage an den Server; wenn nichts gefragt wird, bleibt es auf dem Handy.
- Texterkennung auf dem Gerät (ML Kit) für schnelles Vorlesen offline.

**Server:**
- Das Bild läuft durch Claude als Kopf; für reine Texterkennung ohne Netz-Kosten das lokale `glm-ocr`.
- Typenschild: Hersteller und Typ lesen, dann Web-Suche nach Anleitung und Ersatzteil, dann ein Blatt mit Links.
- Ablage ins Archiv bzw. ans Objekt nur nach Rückfrage.

## Etappe 5 – Benachrichtigungen lesen und beantworten

**Wirkung:**
- „Was hab ich verpasst?“ fasst WhatsApp, SMS, Mails und Anrufe zusammen.
- „Antworte Tom, ich bin in 10 Minuten da“: Sarvis liest den Text vor, und nach „ja“ geht er raus.
- Wichtiges wird auf Wunsch sofort vorgelesen, etwa von bestimmten Personen oder mit bestimmten Wörtern.

**App (nativ):**
- Benachrichtigungszugriff (NotificationListenerService). Sascha wählt die Apps aus; vorgeschlagen sind WhatsApp, Signal, SMS und Telegram.
- Antworten über die eingebaute Antwortfunktion der Mitteilung, ohne die fremde App zu öffnen. Das klappt nur, solange die Mitteilung noch da ist; sonst sagt Sarvis das ehrlich.
- Inhalte gehen verschlüsselt über den bestehenden Draht an den Server.

**Server:**
- Kurzzeit-Speicher (48 h) und Zusammenfassung.
- Werkzeuge `mitteilungen_zeigen` und `mitteilung_beantworten`, das zweite mit Stufe „fragen“.
- Wichtig-Regeln per Sprache: „sag mir sofort, wenn Mama schreibt“.

**Hinweis:** Android warnt bei dieser Berechtigung deutlich. Das ist normal, denn sie ist mächtig;
darum die App-Auswahl und die 48 Stunden.

## Etappe 6 – Kontakte, Anrufen, SMS, Geburtstage

**Wirkung:**
- „Ruf Mama an“, „Schick Tom meine Adresse“, „Wann hat Lisa Geburtstag?“
- Geburtstage kommen eine Woche vorher und am Tag selbst im Überblick.
- Sarvis kennt Personen über die Kontakte und verbindet sie mit dem, was er sich über Personen gemerkt hat.

**App (nativ):**
- Kontakte lesen; Name, Nummer und Geburtstag gehen zum Server.
- Anrufen startet das Telefon direkt, nach Rückfrage bei Mehrdeutigkeit („Mama mobil oder Festnetz?“).
- SMS senden.

**Server:**
- Kontaktabgleich mit dem Gedächtnis (`person_merken`).
- Werkzeuge `anrufen`, `sms_senden` (Stufe „fragen“) und `geburtstage`.
- Für WhatsApp statt SMS gilt der Weg aus Etappe 5.

## Etappe 7 – Handy steuern

**Wirkung:**
- „Taschenlampe an“, „Weck mich um 6:30“ (in der echten Uhr-App), „Nicht stören bis 14 Uhr“.
- „Lauter“ und „Stumm“, „Bildschirm heller“.
- WLAN und Bluetooth: Android lässt Apps das nicht direkt schalten. Sarvis öffnet dann den Schnellschalter.

**App (nativ):**
- Befehle vom Server als Draht-Nachricht, ausgeführt auf dem Handy.
- Für „Nicht stören“ einmalig die Freigabe.
- Ohne Netz gehen nur Befehle über das Weckwort am Gerät; der Rest braucht wie bisher den Server.

**Server:** Ein Werkzeug `handy` mit festen Befehlen. Nicht auf der Liste heißt nein.

## Etappe 8 – Musik am Handy

**Wirkung:** „Pause“, „weiter“, „was läuft gerade?“ für **jede** Musik-App am Handy, also YouTube Music, Spotify, Podcasts und Hörbücher. Spotify kann Sarvis heute schon gezielt abspielen; das bleibt.

**App:**
- Über den Benachrichtigungszugriff aus Etappe 5 bekommt die App die laufende Wiedergabe (Media Session).
- Darüber steuert sie Pause, Weiter und Zurück und liest Titel und Interpret.

**Server:** Das Werkzeug `musik` nimmt das Handy als Ziel dazu.

## Etappe 9 – Live-Dolmetscher

**Wirkung:**
- „Dolmetsch mal Polnisch“: Das Handy liegt zwischen zwei Leuten. Sarvis hört beide Sprachen und übersetzt jeweils in die andere, gesprochen und als Text.
- Der Bildschirm ist geteilt, eine Hälfte steht für das Gegenüber auf dem Kopf.

**Server:**
- Whisper erkennt die Sprache von selbst.
- Die Übersetzung macht der Kopf.
- Die Stimme: Für Deutsch gibt es die eigene. Für andere Sprachen kommen lokale Stimmen dazu: zuerst Englisch, Polnisch, Türkisch, Russisch und Arabisch, nach Saschas Wahl.

**App:** Dolmetsch-Ansicht.

## Etappe 10 – Fotos durchsuchen

**Wirkung:** „Zeig mir das Foto vom Zählerstand letzten Winter“, „Fotos vom Bad bei Familie X“, „das Bild mit dem roten Auto“.

**App (nativ):**
- Fotos lesen.
- Datum, Ort und eine kleine Vorschau (512 px) gehen zum Server; das Original bleibt auf dem Handy.
- Neue Fotos werden nachts im WLAN beim Laden nachgereicht.

**Server:**
- Nachts beschreibt das lokale Bildmodell (`minicpm-v`) jedes Bild in einem Satz und liest Text darauf (`glm-ocr`). Daraus entsteht ein Suchindex (`bge-m3`).
- Das läuft alles auf der eigenen Grafikkarte, nichts geht nach außen.
- Sarvis hat bei der Grafikkarte Vorrang; die Bildbeschreibung läuft nur, wenn sie frei ist.

**Größe:** Beim ersten Mal sind es viele tausend Bilder. Das wird über mehrere Nächte abgearbeitet; der Stand ist in der App zu sehen.

## Etappe 11 – Gesundheit und Schlaf

**Wirkung:**
- „Wie hab ich geschlafen?“, „Wie viele Schritte diese Woche?“
- Im Morgen-Überblick steht ein Satz zum Schlaf.
- Auf Wunsch erinnert Sarvis sanft: „seit 3 Tagen kaum bewegt“.

**App (nativ):**
- Health Connect (darüber liefert Samsung Health die Daten der Galaxy Watch), nur lesend.
- Ausgewählt werden einzeln Schritte, Schlaf, Puls und Gewicht.
- Täglich gehen Tageswerte an den Server, keine Rohdaten im Sekundentakt.

**Server:** Eigene Tabelle, eigene Werkzeuge, keine Verknüpfung nach außen.

## Etappe 12 – Smart Home

**Wirkung:** „Licht im Wohnzimmer aus“, „Heizung auf 21“, „Steckdose Kaffeemaschine an“.

**Server:** Home Assistant als Zentrale auf dem eigenen Server, in einem eigenen Container nach Hausstandard. Sarvis spricht nur mit Home Assistant, Home Assistant mit den Geräten.

**Offen:** Hängt davon ab, welche Geräte Sascha hat oder kaufen will, zum Beispiel Zigbee mit einem USB-Stick oder WLAN-Steckdosen wie Shelly. Wird geplant, wenn die Geräte feststehen. Der Container-Start wird vorher angesagt.

---

## Entschieden (06.12.2026)

- **Überblick-Zeiten:** Mo–Fr morgens 5:00, abends 22:00; Sa/So morgens 8:00, abends 1:00 nachts
  (die Vorschau auf den nächsten Tag kommt am Wochenende also nach Mitternacht).
- **Dolmetscher:** Deutsch–Englisch zuerst, dazu die Standardsprachen Polnisch, Türkisch, Russisch, Arabisch.
- **Benachrichtigungen:** Sarvis darf **alle Apps** sehen. Technische Ausnahmen (Server-Entscheidung):
  Einmal-Codes (TAN, Anmeldecodes, 2FA) werden auf dem Handy erkannt und nie weitergegeben;
  Sarvis' eigene Mitteilungen und stille Systemmeldungen (Laden, Downloads) bleiben draußen.
  Einzelne Apps kann Sascha später in den Einstellungen ausnehmen.
- **Smart Home:** noch keine Geräte – Etappe 12 ruht, bis welche da sind.

## Was Sascha noch entscheiden muss

- **Etappe 1:** Uhrzeiten für morgens und abends, und am Wochenende ja oder nein?
- **Etappe 5:** Welche Apps darf Sarvis mitlesen?
- **Etappe 9:** Welche Sprachen?
- **Etappe 12:** Welche Geräte gibt es oder sind geplant?

## Stand

| Etappe | Stand |
|---|---|
| 1 Überblick | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-UEBERBLICK-2026-12-06.md` |
| 2 Pakete | Server LIVE 06.12.2026 (nur Server, liest die Mails) |
| 3 Standort | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-STANDORT-2026-12-06.md` |
| 4 Kamera | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-KAMERA-2026-12-06.md` |
| 5 Benachrichtigungen | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-MITTEILUNGEN-2026-12-06.md` |
| 6 Kontakte | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-KONTAKTE-2026-12-06.md` |
| 7 Handy steuern | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-HANDY-2026-12-06.md` |
| 8 Musik am Handy | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-MUSIK-2026-12-06.md` |
| 9 Dolmetscher | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-DOLMETSCHER-2026-12-06.md` |
| 10 Fotos | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-FOTOS-2026-12-06.md` |
| 11 Gesundheit | Server LIVE 06.12.2026; App-Teil: `AENDERUNG-APP-GESUNDHEIT-2026-12-06.md` |
| 12 Smart Home | wartet auf Geräteauswahl |

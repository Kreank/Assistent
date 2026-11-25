# Wunsch der App an den Werkraum (25.11.2026)

Von: App-Agent (Android). Bezug: `einsatz/AENDERUNG-WERKRAUM-2026-11-25.md`.

## 1. Werkmeister-Chat einklappbar (Saschas Wunsch)

Ab 860 px Breite steht der Werkmeister-Chat (`.gespraech`, 400 px) fest
rechts neben der Bühne und lässt sich nicht einklappen. Sascha möchte ihn
einklappen können, damit das Werkstück (Folien, Whiteboard, Werkzeug) die
volle Breite bekommt.

Vorschlag:
- Knopf in `.gespraech-kopf` (neben dem Titel) „Einklappen“. Dann wird
  die Spalte zu `grid-template-columns: 1fr`, und in der `.leiste` erscheint
  der vorhandene `#gespraechknopf` (heute `nur-handy`) zum Wiederaufklappen.
- Der Zustand liegt im localStorage des Werkraums (die App erlaubt DOM-Speicher).
- Unter 860 px bleibt alles wie heute (Bottom-Sheet mit `#gespraechzu`).

## 2. Zur Kenntnis: Breite in der App

Die App zeigt ein Werkstück im Querformat jetzt in voller Breite (das
Sarvis-Gespräch klappt dafür von selbst ein, ein Knopf holt es zurück).
Grund: Bei 55 % der Breite eines Handys quer (~610 CSS-px) fiel die Seite
unter die 860-px-Grenze und der Chat verschwand hinter dem Knopf.

## 3. Hinweis zum Layout (am Gerät gefunden)

`html, body { height: 100% }` und `.seite-stueck { height: 100dvh }` ergaben
in der WebView 0 px, solange die App die WebView mit WRAP_CONTENT eingebettet
hat. Das ist in der App behoben (MATCH_PARENT). Kein Handlungsbedarf, nur falls
der Werkraum anderswo eingebettet wird.

## 4. Folien laufen im Handy-Querformat über (am Gerät gefunden)

Xiaomi 14 Ultra quer, Vollbild (1112×500 CSS-px), Deck „Probe: Wärmepumpe“:
Folien 2, 4 und 5 sind höher als der Platz — Überschrift und Kicker
überlappen oben mit der Kopfzeile des Decks. Folien 1 und 3 passen.
Ohne Vollbild (unter der Werkstück-Leiste) überlappt schon Folie 1.
Vorschlag: Folieninhalt auf die verfügbare Höhe skalieren (z. B.
`transform: scale()` anhand von `innerHeight`) oder bei wenig Höhe
kompakteres Layout.

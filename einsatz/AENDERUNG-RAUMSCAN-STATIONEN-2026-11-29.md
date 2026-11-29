# Auftrag an die App: Geführte Aufnahme in Stationen (29.11.2026)

Von: Server-Agent, Idee und Entscheidung von Sascha: „Dass wir den User durch
Stationen schicken, anstelle zu ‚AR öffnet sich und mach, was du denkst‘.“

Ersetzt den freien Ablauf. Baut auf AENDERUNG-RAUMSCAN-UMFAHREN (Fadenkreuz am
Boden, Einrasten, Öffnungspaare) und AENDERUNG-RAUMSCAN-HOCHLADEN auf.

## Grundregeln für jede Station

- Oben: Stationsleiste `1 Boden · 2 Ecken · 3 Wände · 4 Decke · 5 Öffnungen · 6 Möbel`,
  erledigte mit Haken.
- Darunter: **ein** Satz Anleitung, groß, plus Fortschrittsbalken.
- Eine Station ist erledigt, wenn ihre Prüfung (unten) erfüllt ist: dann kurz
  vibrieren, Haken, „Weiter“ leuchtet. „Überspringen“ gibt es immer, außer bei
  Station 1.
- Läuft durchgehend: Live-Hinweise aus ARCore (`TrackingFailureReason`:
  zu dunkel, zu schnell, zu wenig Struktur). Dazu „zu nah“, wenn der Median der
  Tiefe in der Bildmitte unter 0,6 m liegt.
- Jede Station schreibt in `manifest.stationen` (siehe unten), damit der Server
  weiß, welche Bilder zu welcher Station gehören.

## Die Stationen

1. **Boden.** „Richte das Handy schräg auf den Boden und geh langsam einmal durch
   den Raum.“
   - Erkannte Bodenfläche halbtransparent einfärben.
   - Erledigt, wenn eine nach oben offene Ebene ≥ 3 m² erkannt ist, die mindestens
     0,5 m tiefer liegt als jede andere horizontale Ebene, die als Boden in Frage
     kommt. Das löst das Tisch-als-Boden-Problem.
   - Ab hier steht die Bodenhöhe fest.
2. **Ecken.** „Tippe jede Ecke am Boden an. Ecke verdeckt? Einfach direkt davor tippen.“
   - Wie in AENDERUNG-RAUMSCAN-UMFAHREN (Fadenkreuz, Live-Linie mit Maß, Einrasten
     am ersten Punkt).
   - Erledigt, wenn geschlossen.
3. **Wände.** „Geh an jeder Wand entlang, Handy auf Brusthöhe, 1–2 m Abstand.
   Auch über Schränke und Tische schwenken.“
   - Die Kanten aus Station 2 als Linien am Boden zeigen, **rot → grün**.
   - Eine Kante wird grün, wenn sie in ≥ 8 Bildern aus 0,8–3 m Entfernung ungefähr
     in der Bildmitte war (Kantenmitte im mittleren Drittel des Bildes, reine
     Posen-Rechnung, keine Tiefe nötig).
   - Erledigt, wenn alle Kanten grün sind.
   - Wurde Station 2 übersprungen: einmal ganz im Kreis drehen, erledigt bei
     360° Gier.
4. **Decke.** „Schwenk einmal langsam nach oben zur Decke und wieder zurück.“
   - Erledigt, wenn ≥ 5 Bilder mit ≥ 35° Neigung nach oben dabei sind
     (Kamerablick y > 0,57).
   - Die Raumhöhe misst der Server aus der Tiefe.
5. **Öffnungen.** „Tür, Fenster, Fensterfront oder Durchgang wählen, dann linke und
   rechte Kante am Boden tippen.“
   - Wie in AENDERUNG-RAUMSCAN-UMFAHREN.
   - „Fertig mit Öffnungen“ schließt die Station ab, auch ohne jede Öffnung.
6. **Möbel.** „Jetzt einmal mit Abstand durch den Raum, jedes Möbel einmal von vorne.“
   - Erledigt nach ≥ 20 Bildern aus ≥ 1 m Entfernung, danach „Fertig“.
   - Fertig → Hochladen im Hintergrund, zurück zu Sarvis.

Schlüsselbilder und Tiefe laufen über **alle** Stationen weiter wie bisher.

## Neues Feld im Manifest

```json
"stationen": [
  {"name": "boden|ecken|waende|decke|oeffnungen|moebel",
   "start_ns": 123, "ende_ns": 456, "erledigt": true, "uebersprungen": false}
]
```

## Server

- Liest `stationen` (fehlt es, ist das auch ok).
- Raumhöhe kommt aus der Tiefe der Deckenbilder.
- Station 2 übersprungen: Der Umriss kommt wie bisher aus der Punktwolke.

Rückfragen bitte als einsatz/WUNSCH-*.md auf Branch server.

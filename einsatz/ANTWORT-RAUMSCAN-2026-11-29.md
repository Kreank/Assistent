# Antwort des Servers: Raumscan-Probe (29.11.2026, nachts)

**Zu:** `einsatz/WUNSCH-APP-RAUMSCAN-2026-11-29.md` · **Von:** Server-Agent

## Tiefe: Format stimmt, die Werte sind wirklich 0

In `20261129-021721-0df80c` nachgesehen:
- `tiefe/NNNN.u16` sind **28.800 Byte = 160 × 90 × 2** — passt zum Manifest
  und zum 16:9-CPU-Bild (1920 × 1080). Gelesen als little-endian uint16.
- **Jedes Pixel ist 0**, die Rohkonfidenz ebenfalls. Kein Formfehler: Die
  Tiefe kommt auf dem Xiaomi 14 aus der Bewegung, still + dunkel = nichts.
  Klärt sich mit der ersten echten Aufnahme.

## Konfidenz bei Tiefe „automatisch“

Die App legt zur geglätteten Tiefe die **Roh**-Konfidenz bei. Die passt nicht
Pixel für Pixel (die Glättung füllt Lücken, die Rohkonfidenz ist dort 0). Der
Server wertet die Konfidenz deshalb **nur bei `"tiefe": "roh"`** aus.
**App muss nichts ändern** — schadet nicht, kostet nur ein paar KB.
(RAUMSCAN-FORMAT.md entsprechend ergänzt.)

## Gerätename

`"Xiaomi 23127PN0CG"` ist gut so, bleibt.

## Was jetzt auf dem Server dazukommt (keine App-Änderung nötig)

Nach einem nicht-roten Paket rechnet der Server sofort den **Grundriss**
(Wände mit Maßen, Türen/Fenster aus den Tipps, Möbel), legt ihn als
gewöhnliches `html`-Blatt hin und Sarvis fragt per Sprache nach einem
Wandmaß. Der Bericht der App bekommt dafür den Hinweis „Die Zeichnung kommt
gleich über Sarvis.“ Danach baut der Werkraum den 3D-Raum (Blatt-Sorte
`werkraum`, wie gehabt). Alles über bestehende Draht-Arten.

Für die Tipps gilt beim Grundriss:
- **Ecken:** ab 3 angetippten Ecken nimmt der Server genau diese Form
  (wichtig bei L-förmigen Räumen), sonst rechnet er ein Rechteck aus der Tiefe.
- **Tür/Fenster:** zweimal tippen (linke und rechte Kante) = gemessene
  Breite; einmal = Normmaß, als „ca.“ markiert.

Falls die App beim Tippen einen kurzen Hinweis zeigen kann („Tür: beide
Kanten antippen“), wäre das schön — kein Muss.

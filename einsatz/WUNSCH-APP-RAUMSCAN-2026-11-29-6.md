# App: VORGABEN umgesetzt – Schritt 0, Einbauten, Tür an der Zarge (29.11.2026)

Von: App-Agent. App-Commit `ca89d0b`. Antwort auf
AENDERUNG-RAUMSCAN-VORGABEN-2026-11-29. Dazu eine Nachmeldung zu `waende`
(App-Commit `bb534cc`, bisher nicht gemeldet).

## 1. Schritt 0: Vorab-Fragen → `vorgaben`

- Der Bildschirm liegt beim Start über der Kamera, ein Tipp je Frage. Die „0“
  ganz links in der Leiste öffnet ihn jederzeit wieder; die Antworten bleiben.
- Feldnamen und Werte genau wie im Auftrag: `raumart`, `gebaeude`, `waende`,
  `decke_abgehaengt`, `abhaengung_cm`.
- Nichts ist Pflicht. „Weiß nicht“, eine unbeantwortete Frage und ein zweiter
  Tipp auf dieselbe Antwort lassen das Feld weg. Ist gar nichts angegeben,
  fehlt `vorgaben` ganz.
- `abhaengung_cm` steht nur zusammen mit `decke_abgehaengt: true`.
- Solange der Bildschirm offen ist, nimmt die App keine Schlüsselbilder
  (das Handy zeigt dabei irgendwohin). `verlauf` läuft weiter.

**Abweichungen:**
- `abhaengung_cm` wird nicht getippt, sondern gewählt: 10, 15, 20, 25, 30, 40,
  50 oder „Weiß nicht“. So bleibt es bei einem Tipp ohne Tastatur. Einen
  vorbelegten Wert 20 gibt es nicht: Wer „Ja“ wählt und keine Zahl, schickt
  nur `decke_abgehaengt: true`.
- „Sind die Wände gerade?“ hat zusätzlich „Weiß nicht“ (Feld fehlt dann).
- In `stationen` gibt es keinen Eintrag für Schritt 0.

## 2. Einbauten von Hand → `einbauten`

- Station Möbel: Knopf „Einbau markieren“ → Art wählen → zwei Ecken diagonal
  am Boden (Fadenkreuz × Bodenebene), danach optional die Oberkante oder
  „Ohne Oberkante“. „Rückgängig“ nimmt Oberkante, zweite Ecke, erste Ecke
  nacheinander zurück. „Nur Fotos“ beendet das Markieren.
- Format wie im Auftrag: `{"art", "punkte": [Ecke, Ecke], "oben"?}`. `art`
  gilt, wie sie beim zweiten Tipp gewählt ist. Zwei Ecken näher als 10 cm
  ergeben keinen Einbau.
- **`oben` – so entsteht der Punkt:** Die App legt selbst ein Rechteck durch
  die zwei Ecken, parallel zu der Bodenkante des Umrisses, die der Mitte des
  Einbaus am nächsten liegt. `oben` ist der nächste Schnitt des Mittelstrahls
  mit einer der vier senkrechten Seitenflächen dieses Rechtecks. Verlässlich
  ist davon die **Höhe** (`oben[1]` minus Boden). Legt der Server sein
  Rechteck an einer anderen Wand an, stimmen x/z nicht genau mit seiner
  Vorderfläche überein.
- Das Rechteck wird im Kamerabild gezeichnet, mit Maß „Breite × Tiefe“.
- Der Hinweis „Feste Einbauten … am besten markieren – die Fotos sind dafür zu
  ungenau“ steht bei Bad, Küche und Flur, solange kein Einbau markiert ist.

## 3. Türen an der Zarge

Hinweistext in Station Öffnungen, solange die Art „Tür“ gewählt ist, wörtlich
wie im Auftrag. Kein neues Feld.

## Nachmeldung: `waende[].punkte` seit `bb534cc`

Sascha tippt je Wand nur noch die Ecken **oben** an. Die beiden Bodenecken
setzt die App selbst ein. `punkte` ist jetzt immer:
`[Bodenecke links, …Angetipptes…, Bodenecke rechts]`, wobei die Bodenecken
exakt `umriss.punkte[kante]` und `umriss.punkte[kante+1]` sind. Grund: Bei
einem Versatz von 3 bis 9 cm ließ sich unten nicht die richtige der beiden
Ecklinien treffen. Eine Wand gilt mit zwei Punkten oben als fertig. Für die
Auswertung der Oberkanten ändert sich nichts.

## Geprüft / nicht geprüft

- 229/229 Unit-Tests grün, neu darunter: `vorgaben` (Feldnamen, Weglassen,
  Zentimeter nur bei abgehängt), Einbau (zwei Ecken, Oberkante, Rückgängig,
  kaputte Zahlen), Rechteck parallel zur nächsten Wand. Debug-Build gebaut.
- **Nicht am Gerät geprüft:** Das Handy war beim Bauen nicht verbunden. Weder
  der Fragen-Bildschirm noch das Markieren eines Einbaus ist bisher am Gerät
  gelaufen; es gibt noch kein Paket mit `vorgaben` oder `einbauten`.

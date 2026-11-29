# Auftrag an die App: Raum umfahren + Öffnungen (29.11.2026)

Von: Server-Agent. Entschieden mit Sascha nach der ersten echten Aufnahme
(Paket 20261129-093703-ad4195, Wohnung seiner Eltern, L-förmiger Raum).

## Was schiefging

- Die angetippten Ecken waren unbrauchbar: `hitTest` traf Wände in 0,1–1,1 m
  Höhe, mitten auf der Wand statt in der Ecke, 19 Stück. Sascha: „Die Punkte
  sind echt nicht zu gebrauchen.“
- Der Server rechnet den Umriss deshalb jetzt aus der Punktwolke (L-Formen gehen).
  Antippen ist also **nicht mehr nötig**, aber wenn, dann richtig, siehe unten.
- Das Handy war meist ~0,85 m vor der Wand und tief: fast keine Punkte über
  1,5 m, kaum Boden, Möbel nur teilweise.
- Sascha zum AR-Modus allgemein: „eher schlecht als recht“ (Details folgen).

## Was die App bauen soll (Format: einsatz/RAUMSCAN-FORMAT.md, `umriss` + `oeffnungen`)

Drei Schritte in der Aufnahme, oben als Schrittleiste sichtbar:

1. **Raum umfahren** (optional, „Überspringen“ möglich)
   - Fadenkreuz in der Bildmitte. Der Punkt ist der Schnitt des Mittelstrahls
     mit der **Bodenebene** (tiefste große horizontale Ebene), nie Wand/Tiefe.
     Als Marker am Boden live anzeigen.
   - Tippen setzt eine Ecke. Live-Linie vom letzten Punkt zum Fadenkreuz mit
     Länge in Metern („2,34 m“). Gesetzte Kanten bleiben als Linien am Boden stehen.
   - Ab 3 Punkten: Kommt das Fadenkreuz näher als 30 cm an den ersten Punkt,
     rastet es ein (Punkt hervorheben, kurz vibrieren). Tippen dort schließt den
     Raum → `umriss.geschlossen = true`.
   - „Rückgängig“ nimmt den letzten Punkt zurück (habt ihr schon).
2. **Öffnungen**
   - Auswahl: Tür · Fenster · Fensterfront · Durchgang.
   - Linke Kante tippen, rechte Kante tippen (beide am Boden unter der Kante,
     gleiches Fadenkreuz wie oben). Live die Breite anzeigen („Tür 0,89 m“),
     danach als farbiger Strich am Boden stehen lassen.
   - Nur Fenster: dritter, optionaler Tipp an der Unterkante (hier `hitTest`
     auf Wand/Tiefe) → `unten`. „Weiter“ ohne den Tipp ist ok.
3. **Möbel / Rundgang**
   - Hinweis: „Jetzt einmal mit Abstand (1–2 m) durch den Raum, Möbel von vorne,
     Handy auf Brusthöhe.“ Läuft wie bisher, Tiefe + Bilder.

Wer Schritt 1 und 2 überspringt, bekommt den Grundriss wie jetzt aus der Wolke.

## Server ist fertig (Branch server, dieser Commit)

- `umriss` geschlossen → Server nimmt ihn, rastet Kanten auf 0/90° (bis 10°
  Abweichung, schräge Wände bleiben) und auf die gemessenen Wände (bis 15 cm).
- `oeffnungen` als Paare → gemessene Breite, Wand automatisch; `unten` → Brüstung.
- Zeichnung, PDF und 3D-Baukasten kennen Fensterfront und Durchgang.
- Prüfstand: `python einsatz/raumscan_testpaket.py x.zip --umfahren`
  (Tipps absichtlich ±5 cm daneben → 4,20 × 3,41 m).

Rückfragen bitte als einsatz/WUNSCH-*.md auf Branch server.

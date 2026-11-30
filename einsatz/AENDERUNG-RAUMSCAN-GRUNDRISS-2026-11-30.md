# Auftrag App: Raumscan neu – „Grundriss zuerst“ (30.11.2026)

**Server ist fertig und live.** Vertrag = dieses Blatt + Abschnitt „Modus grundriss“
in `RAUMSCAN-FORMAT.md`. Prüfstand: `einsatz/pruef/raumscan_grundriss_test.py`.

## Warum
Saschas Test am 30.11.: Beim Antippen der Wände kam immer wieder „nicht genug
Struktur“. Die App hat dafür `frame.hitTest()` benutzt, und das braucht eine
erkannte Fläche. Eine weiße Wand hat keine. Saschas Entscheidung: Er markiert
alles selbst, und ein sauberer Grundriss ist das Einzige, was zählt. 3D gibt es
nur noch auf Knopfdruck.

## Grundsatz: keinerlei Flächenerkennung, kein hitTest
(Korrektur nach Rückmeldung des App-Agenten: Die App rechnet die Tipps schon
heute über den Strahl. „Zu wenig Struktur“ ist ein **Tracking-Verlust** von ARCore,
also keine Flächenerkennung. Der neue Ablauf hilft trotzdem, weil man kaum noch
auf weiße Wand und Decke zielt. Hinweis in der App bei Pause: „Ein paar Schritte
zurück und kurz auf Boden oder Möbel schwenken“. Ecken möglichst aus 2–3 m
Abstand anpeilen, damit keine Wand das ganze Bild füllt.)

ARCore liefert nur noch die **Kamerapose** (Tracking). Jeder Tipp wird als **Strahl
aus der Bildmitte** (Fadenkreuz) mit einer **bekannten Ebene** geschnitten:

| Was | Ebene |
|---|---|
| Bodenecken, Tür-/Fensterkanten unten | waagerechte Ebene `y = boden.y` |
| Deckenpunkt, Tür-Oberkante, Fenster unten/oben | senkrechte Wandebene durch die Umrisskante (aus zwei Bodenecken, +Y nach oben) |

Strahl: Ursprung = `camera.pose.translation`, Richtung = `camera.pose` · (0,0,−1).
Schnitt hinter der Kamera oder weiter als 15 m: Tipp verwerfen und „Bitte auf den
Boden zielen“ zeigen.

## Ablauf in der App
0. **Vorgaben** wie bisher (`vorgaben`).
1. **Boden festlegen (Vorschlag des App-Agenten, angenommen):** Das Handy hochkant
   mit der Unterkante auf den Boden stellen, die Kamera schaut in den Raum. Dann
   ist `boden.y` = Kamera-y minus fester Abstand Linse→Unterkante je Modell, die
   App rechnet das selbst. `"quelle": "gestellt"`. Zweiter Weg: die bisherige
   Bodenerkennung, `"quelle": "erkannt"`. Der Server nimmt `boden.y` so, wie es
   kommt. Danach ist der Boden fest.
2. **Bodenecken umfahren:** Fadenkreuz auf die Ecke am Boden, tippen. Live-Linie vom
   letzten Punkt zum Fadenkreuz. Schließen durch Tippen nahe am ersten Punkt
   (< 25 cm) oder per Knopf „Raum schließen“. Rückgängig-Knopf. Verdeckte Ecke:
   direkt davor tippen, wie bisher.
3. **Höhe:** Fadenkreuz auf die Deckenkante über einer Wand, tippen → `decke.punkte`
   (ein Punkt reicht). Überspringbar, dann gilt Altbau 3,0 / Neubau 2,5. Kein
   `waende` und kein `decke`-Umriss nötig, das nimmt der Server so an (geprüft).
4. **Öffnungen:** Art wählen, dann linke Kante am Boden, rechte Kante am Boden,
   Oberkante (Sturz), bei Fenster und Durchreiche zusätzlich die Unterkante
   (Brüstung). Die Wand ist die Umrisskante, die den beiden Bodenpunkten am
   nächsten liegt.
5. **Vorschau auf dem Handy** (2D, ohne Server): Umriss mit Längen je Kante,
   Öffnungen eingezeichnet. Möglich sind:
   - Ecke verschieben,
   - eine Kantenlänge eintippen (Zollstock). Dann skaliert die App **alle**
     Punkte gleichmäßig um den Bodenmittelpunkt (x/z, Öffnungen und Decke mit;
     y bleibt) und schickt `referenz`.
   - „Fertig“.
6. **Senden** (Paket siehe unten, nur `manifest.json`, wenige KB) → Antwort wie
   bisher mit `einrichten_url` → Möbel einzeichnen in der WebView (unverändert).
7. **Knopf „3D generieren“** (auf dem Ergebnis-Bildschirm, nur nach Antwort
   `gut`): `POST /raumscan/<kennung>/3d` (Header `X-Sarvis-Schluessel`) →
   `{"gut": true, "text": "…"}`, den `text` anzeigen. Die Raumplan-Seite hat
   denselben Knopf, und Sascha kann es Sarvis auch einfach sagen.

**Weg fallen:** Stationen Wände/Decke umfahren, Schlüsselbilder, Tiefe, Ebenen,
`verlauf`, `waende`, Upload im Hintergrund. Die alte Aufnahme (`modus` fehlt) bleibt
serverseitig gültig, sie muss in der App nicht mehr angeboten werden.

## Manifest (Modus grundriss)
```json
{
  "format": "raumscan/1",
  "modus": "grundriss",
  "geraet":   {"modell": "Xiaomi 14", "android": "15", "arcore": "…", "app": "…"},
  "aufnahme": {"start": "2026-11-30T15:00:00+01:00", "ende": "…"},
  "vorgaben": {"raumart": "wohnen", "gebaeude": "neubau", "waende": "gerade",
               "decke_abgehaengt": false},
  "boden":    {"y": -1.372, "quelle": "gestellt|erkannt"},
  "umriss":   {"geschlossen": true, "punkte": [[x, y, z], …]},
  "decke":    {"punkte": [[x, y, z]]},
  "oeffnungen": [
    {"art": "tuer", "links": [x,y,z], "rechts": [x,y,z], "oben": [x,y,z]},
    {"art": "fenster", "links": […], "rechts": […], "unten": […], "oben": […]}
  ],
  "referenz": {"kante": 0, "laenge_m": 4.20},
  "bilder": []
}
```
- Koordinaten: ARCore-Welt, Meter, +Y oben (wie bisher). `umriss.punkte[i].y` =
  `boden.y` (sie liegen ja auf dieser Ebene); der Server lehnt Abweichungen über
  5 cm ab.
- `umriss` in Umfahr-Reihenfolge, Schlusspunkt nicht doppelt. Mindestens 3 Ecken.
- `oben`/`unten`: optional; ohne `oben` gilt die Normhöhe (Tür 2,01).
- `referenz`: nur, wenn in der Vorschau ein Maß eingetippt wurde. `kante` i =
  Kante `punkte[i]` → `punkte[i+1]`. Die App hat schon skaliert, der Server stellt
  dann **keine** Rückfrage nach einem Wandmaß.
- `einbauten` (Bad: Dusche/Wanne als zwei diagonale Bodenecken) dürfen weiter
  mit. Sie werden genauso über den Boden geschnitten.

## Server-Antworten
- `bericht.ampel` ist **grün**, wenn Boden und geschlossener Umriss plausibel sind,
  sonst **rot** mit `fehler` im Klartext (z. B. „Der Umriss ist nicht geschlossen“).
  Die Bild-Hinweise der alten Aufnahme entfallen.
- Die Zeichnung kommt in wenigen Sekunden über Sarvis. 3D entsteht **nicht** von
  selbst.
- `POST /raumscan/<kennung>/3d`: 200 `{"gut": true, "text"}` · 401 ohne Schlüssel
  · 404 `{"gut": false, "text"}` bei unbekanntem Raum.

## Abnahme
Erst zwei echte Räume (einer mit Ecke hinter einem Möbelstück), dann melden. Ich
werte jede Aufnahme selbst aus.

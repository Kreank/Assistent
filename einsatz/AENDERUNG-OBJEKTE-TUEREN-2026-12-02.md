# Auftrag App: „Welche Tür vom Flur?“ – Türen im Flur benennen (2.12.2026)

**Server ist fertig und live** (objekte, Prüfstand `pruef/tueren_test.py`).
Ergänzt `AENDERUNG-OBJEKTE-HAUS-2026-11-30.md`; alles dort bleibt gültig.

## Warum
Sascha: „Ich sitz oft da und überlege: welche Tür ist das denn jetzt vom Flur? Bis
jetzt war es immer nur Glück, dass ich die richtige genommen habe.“ Im Bad sagt
„Flur – Tür 86er, Wand D, 150 cm vom Wandanfang“ niemandem etwas, und im Flur sind
fast alle Türen gleich breit. **Im Flur** weiß man aber genau, dass diese Tür ins Bad
geht. Deshalb wird dort gefragt, und der Server verbindet später selbst.

## 1. Beim Aufnehmen jeder Tür: „Wohin führt die Tür?“ (Schritt 4)
Die Auswahl wird erweitert. Reihenfolge der Knöpfe:
1. **Schon aufgenommene Räume** (wie bisher, siehe 2.), falls welche passen.
2. **Raum dahinter (noch nicht aufgenommen) – NEU:** Schnellknöpfe Bad, WC, Küche,
   Wohnzimmer, Schlafzimmer, Kinderzimmer, Arbeitszimmer, Abstellraum, Flur,
   Treppenhaus, Waschküche, Heizungsraum, dazu ein Feld „Eigener Name“
   (z. B. „Kinderzimmer Lea“). Ergebnis:
   `"fuehrt_zu": {"name": "Bad", "raumart": "bad"}`. Bei WC und eigenem Namen nur
   `name`. `raumart` stammt aus der bekannten Liste (bad, kueche, wohnen, schlafen,
   kinder, buero, abstellraum, flur, treppenhaus, waschkueche, heizung …).
3. „Nach draußen / Treppenhaus“ → `{"aussen": true}` (wie bisher).
4. „Weiß ich nicht“ → kein Feld (wie bisher „noch nicht aufgenommen“).

Der Server verbindet selbst, sobald ein Raum mit passendem Namen (oder passender
Raumart, wenn sie eindeutig ist) im selben Objekt und Geschoss ankommt. Im Bad muss
man dann **nichts mehr auswählen**: einfach „Weiß ich nicht“ oder überspringen.
Sarvis sagt nach der Aufnahme an: „Ich habe die Türen selbst zugeordnet: Flur Tür 1
↔ Bad Tür 2.“

## 2. Wenn doch gewählt wird: Bild statt Text
`GET /objekte` liefert jetzt je Raum zusätzlich:
- `umriss` (Plan, Meter) und `tueren_svg` (fertiges kleines Bild: Raum mit
  **nummerierten** Türen; frei = orange, verbunden = grau),
- je Tür zusätzlich `nummer` (1…n einmal rund um den Raum, dieselbe Nummer wie
  im Bild und auf der Einzeichnen-Seite), `von`/`bis` (Endpunkte im Plan), `ziel`
  (`{"name"?,"raumart"?}` oder `{"aussen":true}` oder null), `ziel_text` („Bad“).
- `beschriftung` ist jetzt z. B. „Tür 2 · → Bad · 86er · Wand B“ bzw.
  „Tür 1 · verbunden mit Küche · 73er · Wand B“.

**App:** Bei „Wohin führt die Tür?“ → schon aufgenommener Raum → das Raumbild zeigen
(`tueren_svg` im WebView/Coil-SVG oder selbst zeichnen aus `umriss` + `von`/`bis` +
`nummer`). Man tippt die Tür **im Bild** an. Freie Türen, deren `ziel_text` zum
aktuellen Raumnamen passt, sind vorausgewählt. Gesendet wird wie bisher
`fuehrt_zu: {"raum", "oeffnung"}`.

## 3. Nachträglich ändern (ohne App-Bau schon da)
- **Einzeichnen-Seite (WebView):** Jede Tür hat einen Kreis mit Nummer und „→ Ziel“.
  Antippen öffnet „Tür N führt zu …“ (schon aufgenommene Räume, Raum dahinter,
  eigener Name, nach draußen, leeren). Eine falsche Verbindung („Glück“) wird dabei
  gelöst, und die richtige entsteht von selbst.
- **API** (für einen späteren Knopf in der Objektansicht):
  `POST /objekte/raeume/tuer_ziel`
  `{"kennung", "oeffnung", "ziel": {"name"?, "raumart"?} | {"raum": kennung} | {"aussen": true} | null}`
  → `{"gut": true, "objekt", "meldungen": ["Flur Tür 1 ↔ Bad Tür 2", …]}`.

## Gegenprobe (Server)
Automatisch verbunden wird nur, wenn der Zielraum eindeutig ist, die Breite passt
(±6 cm) und sich dabei keine Räume überdecken. Sonst bleibt die Tür offen und
erscheint in den Plan-Problemen. Bei mehreren gleich breiten freien Türen entscheidet
die Überdeckungsprobe.

## Abnahme
Sascha nimmt den Flur auf und benennt alle Türen, danach die Räume ohne Auswahl.
Der Geschossplan muss stimmen. Ich werte die Aufnahmen selbst aus.

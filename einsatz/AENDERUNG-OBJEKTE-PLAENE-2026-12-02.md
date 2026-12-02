# Auftrag App: Pläne ansehen – jeder Raum einzeln und die ganze Wohnung (2.12.2026)

**Server ist fertig und live.** Sascha: „Natürlich will man sich später alles einzeln
oder in der Gesamtansicht ansehen!“ In der Objektansicht gibt es bisher nur
„Geschossplan“ je Geschoss. Den Plan eines **einzelnen Raums** kann man dort nicht
aufrufen.

## 1. Je Raum ein Knopf „Plan“ (Objektansicht, Zeile neben „Möbel“ / „Haustechnik“)
`POST /objekte/raeume/plan` `{"kennung": "<raum>"}` (Header `X-Sarvis-Schluessel`)
→ `{"gut": true, "offen": bool, "text": "Der Plan „Bad“ liegt in Sarvis."}`
· 404 `{"gut": false, "text": …}`, wenn es keine Zeichnung gibt.
Der Plan (Zeichnung + PDF, identisch) kommt wie der Geschossplan als Blatt über
Sarvis. Gleiches Verhalten wie dort: kurz „Rechnet …“, dann `text` anzeigen und das
Blatt öffnen.

## 2. Oben bei „Pläne“ ein Knopf „Alle Pläne“ (Gesamtansicht)
`POST /objekte/<id>/plaene` `{}` → `{"gut": true, "geschosse": [{"geschoss", "name",
"raeume", "flaeche_m2", "probleme": [Klartext]}], "text": …}`
Legt die Geschosspläne aller Geschosse mit Räumen hin, also bei einer Wohnung den
Wohnungsplan. Die `probleme` je Geschoss unter dem Knopf anzeigen, wie beim
Geschossplan.

## 3. Unverändert da
„Geschossplan“ je Geschoss, „Strangschema“, „Haus in 3D“, „Lage im Haus prüfen“.

Per Sprache geht schon alles: „Zeig mir das Bad“ (Sarvis-Werkzeug `raum_zeigen` mit
Namen, seit 2.12.), „Zeig mir die Wohnung / das Erdgeschoss“ (`objekt_plan`).

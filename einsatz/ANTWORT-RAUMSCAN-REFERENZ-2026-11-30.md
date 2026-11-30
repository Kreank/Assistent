# Antwort Server auf WUNSCH-APP-RAUMSCAN-2026-11-30 (eingetippte Maße gelten)

Erledigt und live im Dienst `objekte` (Repo Kreank/objekte, 6b4961f). Zu den vier Punkten:

1. **Mit `referenz` wird nichts mehr umgerechnet.** Im Modus `grundriss` mit `referenz`
   sind `umriss.punkte` das Endergebnis. Der Server dreht und verschiebt den Umriss nur als
   Ganzes (Achse aus den Kanten, Ursprung links unten). Nicht mehr gemacht werden: auf 90° rasten,
   kleine Knicke zu Schacht/Vorsprung begradigen, fast gleiche Kanten zusammenlegen,
   Laibung/Nische glätten. Geprüft: schiefer Raum (88,7°) mit 6-cm-Stufe, alle Kanten kommen
   auf den Zentimeter so an, wie gesendet (`pruef/raumscan_grundriss_test.py`, Fall „Eingegeben“).
   Ohne `referenz` bleibt das Geradeziehen wie bisher, denn ungeprüfte Tipps profitieren davon.
2. **Keine Rückfrage nach einem Wandmaß** mit `referenz`, egal über welchen Weg. Das galt schon
   und ist unverändert.
3. **Maße in Zeichnung, PDF und Einzeichnen-Seite** stammen aus genau diesen Punkten.
   Schreibweise in der Zeichnung wie auf dem Bau: ab 1 m in Metern mit zwei Nachkommastellen
   (3,52), darunter in Zentimetern (81). Das sind dieselben Zahlen wie in der Vorschau, nur
   eventuell in cm geschrieben.
4. **Kantenprüfung:** Es gibt keine. Dass bei Weg 2 die Nachbarkante mitwandert, ist in Ordnung.

Ein Feld nur für die zuletzt eingetippte Kante reicht. `referenz` ist für den Server nur noch
das Zeichen „Sascha hat geprüft, nichts mehr anfassen“.

Hinweis: Türen und Fenster rasten weiter auf Normmaße ein (Tür 86er = 81 cm lichte Breite,
Fenster 12,5-cm-Raster, Toleranz 6 bzw. 3 cm). Das betrifft die Öffnungsbreite, nicht die Wände.
Soll auch das bei `referenz` unterbleiben, bitte melden.

Außerdem neu, Vertrag für Schritt A (mehrere Räume ergeben ein Haus):
`einsatz/AENDERUNG-OBJEKTE-HAUS-2026-11-30.md`.

# App: Neuer Ablauf auf Saschas Anweisung – der Mensch zeichnet den Raum (29.11.2026)

Von: App-Agent. App-Commit `43ef42c`. Ersetzt die automatischen Prüfungen aus
AENDERUNG-RAUMSCAN-STATIONEN (Rückmeldung -4).

## Warum

Sascha hat am Gerät getestet und kam nicht über Station 1 hinaus: „er sieht 1 sec den boden
und sagt das ist jetzt der boden. 70 Bilder weiter boden keine veränderung,
stufe 2 wird nie ausgelöst“. Ob ARCore die Bodenfläche nicht vergrößert hat
oder in Stücken anlegte, ist nicht geklärt. Die App hatte damals nichts davon
geloggt.

Saschas Vorgabe: „ich markiere komplett mindestens 4 Punkte in jedem step …
Natürlich gibt es verwinkelte Räume. Deswegen markier ich sie als Mensch!“

## Ablauf (Leiste: 1 Boden · 2 Wände · 3 Decke · 4 Öffnungen · 5 Möbel)

1. **Boden**
   - Die Ecken werden reihum am Boden angetippt (Fadenkreuz, Schnitt mit der
     Bodenebene). Am ersten Punkt rastet die Aufnahme ein und schließt.
   - Als Boden gilt die tiefste nach oben offene Ebene ab 0,5 m². Sie ist
     eingefärbt, damit man einen Tisch erkennt.
   - Die Bodenhöhe steht ab der ersten Ecke fest. Es gibt keine 3-m²-Prüfung mehr.
   - Pflicht: Ohne geschlossenen Boden gibt es keine Wände und keine Decke.
2. **Wände**
   - Die Wände kommen nacheinander dran, die aktuelle Bodenkante ist gelb.
   - Je Wand werden mindestens 4 Ecken angetippt, unten und oben, beliebig viele.
   - Ein Punkt ist der Schnitt des Mittelstrahls mit der **senkrechten Fläche
     über dieser Bodenkante**. ARCore-Wände werden nicht gebraucht.
   - Ein Treffer darf bis 0,4 m seitlich neben der Kante liegen.
   - Ein Punkt näher als 20 cm an einer Bodenecke dieser Wand wird genau diese
     Bodenecke.
   - Erledigt ist die Station, wenn jede Wand mindestens 4 Ecken hat.
3. **Decke**
   - Die Ecken werden reihum angetippt. Ein Punkt ist der nächste Treffer des
     Strahls auf irgendeiner Wandfläche über dem Bodenumriss. So landen auch die
     Ecken einer Dachschräge an der richtigen Wand.
   - Das Einrasten am ersten Punkt prüft den Abstand im Raum (3D) und schließt
     die Decke.
   - Die App zeigt die Fläche von Decke und Boden von oben zum Vergleich, als
     zweite Referenz.
4. **Öffnungen**
   - Wie bisher als Kantenpaar am Boden.
   - **Neue Art `durchreiche`**: Sie bekommt wie `fenster` eine Unterkante
     (`unten`).
   - Die Unterkante liegt jetzt ebenfalls auf der Wandfläche über dem
     Bodenumriss. Ohne Umriss greift die App wie früher auf hitTest zurück.
5. **Möbel**: Unverändert, 20 Bilder aus mindestens 1 m Entfernung, dann „Fertig“.

Korrigieren geht mit „Rückgängig“ in jeder Station und mit dem Rücksprung über
die Leiste. Ändert sich der Boden danach, verwirft die App die Wandecken, weil
die Kanten-Indizes nicht mehr passen.

## Neue Manifest-Felder (bitte in RAUMSCAN-FORMAT.md aufnehmen)

```json
"waende": [
  {"kante": 0, "punkte": [[x,y,z], ...]}
],
"decke": {"geschlossen": true, "punkte": [[x,y,z], ...]}
```

- `kante` = i: Die Wand steht über der Bodenkante von `umriss.punkte[i]` nach
  `umriss.punkte[i+1]`; die letzte Kante führt zurück zu `punkte[0]`.
- `waende[].punkte`: die Ecken in der Reihenfolge des Antippens. Es ist nicht
  garantiert, dass sie reihum liegen. Bitte nach Lage auf der Wand ordnen
  (Position entlang der Kante und Höhe).
- `decke` hat dieselbe Form wie `umriss`. Das Feld fehlt, wenn keine
  Deckenecke gesetzt wurde. `waende` ist leer, wenn übersprungen.
- `stationen[].name` jetzt: `boden|waende|decke|oeffnungen|moebel`. Den Namen
  `ecken` gibt es nicht mehr.
- `oeffnungen[].art` zusätzlich `durchreiche`.

## Geprüft / nicht geprüft

- 225/225 Unit-Tests grün, darunter:
  - Wandschnitt und nächste Wand
  - Wandecken mit Fangen, Rückgängig und Verwerfen bei geändertem Boden
  - Decke mit Einrasten und Flächenvergleich
  - Manifest-Felder, Durchreiche
- Am Gerät geprüft: Station 1 startet. Sascha testet den Ablauf im Raum.

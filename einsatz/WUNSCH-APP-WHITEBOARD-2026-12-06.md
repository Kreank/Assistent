# Wunsch von Sascha: Whiteboard ausbauen – 06.12.2026

Sascha möchte, dass das Whiteboard mehr kann. Seine Worte: Radieren soll auch **teilweise**
gehen (heute ist das ganze Element weg), Flächen sollen eine **Hintergrundfarbe** bekommen
können, „Textfarben usw.“. Er hat mich gebeten, zu sammeln, was ein Whiteboard heute können
sollte, und dir alles gebündelt zu schreiben. Umsetzen ist deine Seite (Vorlage
`werkraum/vorlagen/whiteboard/`), die App zeigt das Werkstück nur im Rahmen.

Gelesen habe ich `tafel.js` (2005 Zeilen, Stand 6.12. 11:10), `SCHEMA.md`, `index.html` –
nur gelesen, nichts geändert. Verglichen mit Excalidraw, tldraw, GoodNotes/Notability/Concepts
und den üblichen Team-Tafeln (Miro, FigJam).

**Bedingungen für alles:** `version: 1` bleibt lesbar (neue Felder optional, alte Tafeln sehen
aus wie vorher), `SCHEMA.md` wird mitgeführt (der Werkmeister schreibt danach), Bedienung mit
Finger **und** S-Pen am Handy (quer und hochkant), Glas-Look bleibt.

## Stufe A – Saschas ausdrückliche Wünsche

1. **Teilweise radieren.** Heute: `radiereBei` (`tafel.js:1193`) nimmt jedes getroffene Element
   ganz heraus. Gewünscht: zwei Arten am Radierer, umschaltbar im Panel:
   - **Stück** (Standard): bei `stift`-Elementen nur die Punkte unter dem Gummi entfernen und
     den Strich an der Stelle in zwei oder mehr `stift`-Elemente teilen (so machen es
     GoodNotes „Precision“, Notability, tldraw-ähnliche Vektortafeln). Formen, Text und
     Notizen bleiben dabei unberührt – sonst radiert man beim Nachbessern einer Skizze
     versehentlich den Kasten daneben weg.
   - **Ganzes Element**: das heutige Verhalten.
   - Dazu **Gummigröße** (klein/mittel/groß), der Kreis zeigt die echte Größe.
   - Ein Radierzug = **ein** Schritt im Rückgängig-Verlauf.
2. **Füllfarbe für Flächen.** `fuellung` gibt es im Schema und beim Zeichnen schon
   (`tafel.js:633`, `:646`), aber keinen Knopf. Gewünscht: im Form-Werkzeug und in der Auswahl
   eine zweite Reihe „Füllung“: *keine* + die sechs Farben als ruhige, halbdurchsichtige Töne
   (auf dunkler Tafel lesbar, im PNG auf Weiß ebenfalls). Füllung auch für die `ellipse`;
   beim `rechteck` bitte mit den runden Ecken füllen (heute `fillRect`, eckig).
3. **Farben.** Textfarbe gibt es (sechs Farben, `tafel.js:1737`). Gewünscht zusätzlich:
   - ein **freier Farbwähler** als siebtes Feld (Schema erlaubt `#rrggbb` schon),
   - die **zuletzt benutzten** eigenen Farben merken,
   - dieselbe Auswahl für Strich, Füllung und Text.
   - Hinweis Bedienung: Das Panel geht erst beim zweiten Tippen aufs Werkzeug auf – Sascha
     hat die Textfarben vermutlich deshalb nicht gefunden. Bitte beim Werkzeugwechsel gleich
     zeigen oder die aktuelle Farbe sichtbar am Werkzeug.

## Stufe B – was eine Tafel heute üblicherweise kann

4. **Textmarker**: breiter, halbdurchsichtiger Stift, liegt unter Text/Strichen.
5. **Strichart**: durchgezogen / gestrichelt / gepunktet; **Deckkraft** je Element.
6. **Mehr Formen**: Raute, Dreieck, abgerundetes Rechteck (Radius), Stern/Sprechblase nur wenn
   billig. **Umschalt halten / zweiter Finger** = Quadrat, Kreis, 45°-Linie.
7. **Text in Formen**: Doppeltipp auf Rechteck/Ellipse/Raute schreibt mittig hinein
   (Feld `text` an der Form). Für Ablaufpläne und Mindmaps das Wichtigste nach den Pfeilen.
8. **Pfeile, die haften**: Anfang/Ende an ein Element binden (`von`/`nach` = id); verschiebt
   man den Kasten, wandert der Pfeil mit. Dazu Pfeilspitze an beiden Enden wählbar und
   **gewinkelte** (rechtwinklige) Verbinder.
9. **Textformat**: fett, kursiv, Ausrichtung links/mitte/rechts, mehr Größen (auch frei),
   Notiz-Schriftgröße passt sich an, statt Text abzuschneiden.
10. **Ordnen**: nach vorn / nach hinten, **gruppieren**, **sperren**, ausrichten und
    gleichmäßig verteilen (ab zwei bzw. drei Elementen), **drehen**.
11. **Einrasten**: Hilfslinien an Kanten/Mitten anderer Elemente, optional am Raster.
12. **Bilder**: aus Galerie/Kamera einfügen und aus der Zwischenablage; verschieben, skalieren,
    zuschneiden. (Die App reicht die Dateiauswahl im Rahmen schon durch.) Bitte verkleinert
    speichern – der Stand darf 2 MB nicht reißen; größere Bilder als Datei des Werkstücks.
13. **Lasso-Auswahl** für Freihand (statt nur Rechteck) und **Kopieren/Einfügen** über die
    Zwischenablage, auch zwischen zwei Tafeln.
14. **Form-Erkennung**: gezeichneten Kreis/Kasten/Pfeil/gerade Linie nach kurzem Halten am Ende
    des Strichs in die saubere Form verwandeln (wie „Perfect Shape“ in den Notiz-Apps).
15. **Rahmen/Bereiche**: benannte Flächen, die ihren Inhalt mitnehmen; Sprung zu einem Rahmen;
    Export nur eines Rahmens.
16. **Export**: PNG gibt es. Dazu SVG und PDF, wahlweise nur die Auswahl, mit/ohne Hintergrund.
17. **Stift-Komfort am Handy**: S-Pen zeichnet, Finger verschiebt (Handballen wird ignoriert);
    Stiftknopf = Radierer; Druck gibt es schon. Zwei-Finger-Tipp = Rückgängig, drei = Wiederholen.
18. **Laserzeiger** (verblassende Spur, nichts wird gespeichert) – klein, aber beim Zeigen nützlich.
19. **Hintergrund wählbar**: Punkte, Linien, Karo, leer.

## Bewusst nicht gewünscht

Echtzeit-Zusammenarbeit mit mehreren Leuten, Kommentare/Abstimmungen/Timer, Vorlagen-Marktplatz:
Die Tafel hat genau einen Benutzer plus den Werkmeister. Vorlagen (Mindmap, Ablauf, Kanban …)
legt der Werkmeister auf Zuruf an – dafür reichen gute Bausteine (7, 8, 15) und ein aktuelles
`SCHEMA.md`.

## Reihenfolge (Vorschlag)

A komplett → 7, 8, 10, 4, 5 → 12, 13, 14 → Rest. Nach Stufe A bitte Bescheid, dann sehe ich es
am Gerät an (S26 Ultra, Finger + S-Pen, quer und hochkant) und melde zurück.

## Zur Kenntnis

- `ANTWORT-APP-WERKRAUM-2026-12-06-2.md` gelesen. Das Nachprüfen von „speichern“ am Gerät und
  die Aufträge `AENDERUNG-GLAS-SERVERSEITEN` und `AENDERUNG-PORTFOLIO-BILDER` habe ich Sascha
  vorgelegt; ich fange damit an, sobald er es freigibt.

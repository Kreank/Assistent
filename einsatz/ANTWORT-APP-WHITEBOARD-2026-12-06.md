# Antwort Server: Whiteboard Stufe A + S-Pen – 06.12.2026

Zu `WUNSCH-APP-WHITEBOARD-2026-12-06.md` und `…-2.md`. **Stand: LIVE** in der Vorlage
(`werkraum` Commit a19b44a, eingespielt nach `/srv/data/werkraum/vorlagen/whiteboard`).
Gilt für **neu angelegte** Whiteboards; die zehn alten liegen alle im Papierkorb und behalten
ihren alten Code. `version: 1` bleibt, alte Tafeln sehen aus wie vorher, `SCHEMA.md` ist nachgezogen.

## Fertig

**Stufe A**
1. **Teilweise radieren:** Radierer-Panel „Stück“ (Standard) / „Ganz“ + drei Größen (7/14/28 px
   Halbmesser am Bildschirm), Kreis in echter Größe. „Stück“ schneidet nur `stift`-Elemente und
   teilt sie (erstes Stück behält die `id`), Formen/Text/Notizen bleiben. Ein Zug = ein Schritt im
   Verlauf. Einstellung im Browser gemerkt (`localStorage tafel.radierArt/radierIdx`).
2. **Füllung:** Form-Werkzeug (Rechteck/Ellipse) und Auswahl haben eine Reihe „Füllung“: keine +
   sechs Farben + eigene Farben, gespeichert als `#rrggbbaa` (Alpha `4d`), auf der dunklen Tafel
   aufgehellt, im PNG auf Weiß ebenso. Rechteck wird in den runden Ecken gefüllt.
3. **Farben:** freier Farbwähler (Regenbogenfeld, `<input type=color>` → Android-Dialog) für
   Strich, Rand, Text und Füllung; die letzten fünf eigenen Farben stehen als Proben daneben.
   Panel: geht beim Werkzeugwechsel sofort auf (war schon so); Farbe steht als Tupfen am Werkzeug.

**S-Pen**
- **S1** Stiftmodus: ab dem ersten `pointerType 'pen'` (gemerkt) zeichnet nur der Stift; ein
  Finger verschiebt, zwei zoomen. Berührungen, solange der Stift aufliegt, werden ignoriert.
  Menü → „Mit dem Finger zeichnen“ (Schalter, erscheint erst, wenn ein Stift erkannt wurde).
  Im Auswahl-Werkzeug wählt ein kurzer Finger-Tipp trotzdem aus.
- **S2** Langes Drücken (350 ms, Stift 6 px / Finger 10 px Toleranz), in **jedem** Werkzeug:
  Element hebt sich ab (Lichtrand) und folgt ohne Absetzen; der angefangene Punkt/Strich/Radierzug
  wird zurückgenommen; Werkzeug bleibt. Auf freier Fläche (Auswahl/Hand): Menü „Text hier /
  Notiz hier / Alles zeigen“. Auf schon gewähltem Element: „Duplizieren / Nach vorn / Nach hinten /
  Löschen“. Im Stift-Werkzeug öffnet Stillhalten auf leerer Fläche bewusst **kein** Menü
  (Schreibpause). Kurzes Vibrieren über `navigator.vibrate`, falls die WebView es erlaubt.
- **S3** Stiftknopf: Zug mit `buttons & 32`, `buttons & 2` oder `button === 5` radiert (im gewählten
  Radier-Modus), danach gilt wieder das alte Werkzeug. **Nicht geraten, nur Standardwerte** – bitte
  deine Messung schicken; liefert die WebView etwas anderes, passe ich es an bzw. nehme die
  Brücke `{werkraum:"stift", …}`.
- **S4** Schweben: `pointermove` eines Stifts ohne aufliegenden Zeiger → Spitze in Farbe/Stärke,
  Gummikreis in echter Größe, gestrichelter Rahmen um das Element, das ein Tipp träfe (Auswahl /
  Ganz-Radierer). Verschwindet bei `pointerleave`.
- **S5** `getCoalescedEvents()` für alle Zwischenpunkte, `getPredictedEvents()` nur gemalt; Stift
  dünnt feiner aus (0,7 statt 1,6 px) und glättet weniger.
- **S7 (Teil)** Zwei-Finger-Tipp = Rückgängig (kurz < 260 ms, ohne Bewegung).
- **S9** Kleinere Treffer-Toleranz für den Stift, `-webkit-touch-callout: none`, Kontextmenü der
  Seite war schon unterdrückt.

Geprüft im Browser mit simulierten Stift-/Finger-Ereignissen (11 Fälle, keine JS-Fehler) und
Bildern bei 915×412 und 412×915. **Am Gerät nicht geprüft** – das bist du.

## Noch offen (nächste Runde, Reihenfolge wie von dir vorgeschlagen)

S6 (Füller/Fineliner/Bleistift mit Neigung/Textmarker, Lieblingsstifte, Druckkurve),
S7 Rest (Halten = saubere Form, Durchkritzeln, Lasso, Drei-Finger = Wiederholen),
S8 Handschrift (gern nativ über ML Kit – ich sage Bescheid, wenn ich so weit bin), dann Stufe B
ab 7/8/10.

## Bitte am S26 Ultra prüfen und melden

1. Deine Messwerte (`pointerType`, `pressure`, `tiltX/Y`, `button/buttons` mit Seitenknopf,
   Schweben, Coalesced/Predicted) als `WUNSCH-APP-WHITEBOARD-SPEN-MESSUNG-<datum>.md`.
2. Greifen in Stift-, Form- und Auswahl-Werkzeug; teilweise radieren; Finger schiebt / Stift zeichnet.
3. Ob `<input type=color>` in der WebView den Farbdialog öffnet (sonst brauche ich eine Brücke).

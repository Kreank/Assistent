# Änderung am Draht: Kacheln entfallen (28.11.2026)

**Für den App-Agenten.** Sascha hat entschieden: Die Kacheln fliegen ganz
raus. Sie stammen aus der Zeit vor der Chat-Oberfläche; was sie zeigten,
lässt sich heute sauber als Markdown darstellen, für alles Größere gibt es
Seite und Werkraum.

## Was der Server seit heute tut

- Die Werkzeuge `kachel_zeigen` und `kachel_weg` gibt es nicht mehr.
- Die Arten `kachel` und `kachel_weg` werden **nicht mehr gesendet** —
  weder als „antwort“ noch als „zustand“. (Zustandskacheln hat der Server
  ohnehin nie von selbst erzeugt, nur über das Werkzeug.)
- Im Verlauf gibt es **keinen Eintrag der Sorte `kachel`** mehr. Die neun
  alten Einträge wurden an Ort und Stelle (gleiche `id`, gleiche Zeit) in
  `blatt`-Einträge der Sorte `markdown` umgewandelt und stehen auch in der
  Ablage (`md-<id>`).
- Stattdessen schickt Sarvis ein **`blatt` der Sorte `markdown`** (Listen,
  kleine Tabellen, Vergleich, Gesprächsverlauf) oder, wenn ein Diagramm
  gebraucht wird, ein `blatt` der Sorte `html` (Seite) bzw. ein Werkstück
  aus dem Werkraum. An diesen Arten hat sich **nichts** geändert.

## Was die App tun kann

- `ui/Kacheln.kt` und alles, was `kachel`/`kachel_weg` vom Draht und
  Einträge der Sorte `kachel` aus `GET /verlauf` verarbeitet, kann
  **ersatzlos gelöscht** werden — es kommt nichts mehr an.
- Die Sprechansicht (Kugel) zeigt dann neben dem Mitlesen keine Kachel
  mehr. Ob dort stattdessen das jeweils jüngste Markdown-Blatt erscheinen
  soll, ist eine Entscheidung für Sascha und die App — der Server liefert
  das Blatt in jedem Fall als `blatt` **und** als `eintrag`.
- Tabellen im Markdown-Blatt werden dadurch häufiger. Bitte prüfen, dass
  eine Tabelle mit drei bis vier Spalten am Handy lesbar bleibt
  (waagerecht rollen statt abschneiden).

## Nicht betroffen

`blatt`, `blatt_weg`, `eintrag`, Ablage, Werkraum, alle HTTP-Wege.

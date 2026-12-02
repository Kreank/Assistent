# Auftrag App: Vorwand / Ablage / Küchenzeile (2.12.2026)

**Server ist fertig und live** (objekte, Prüfstand `pruef/vorwand_test.py`).
Vertrag = dieses Blatt + Absatz `vorwaende` in `RAUMSCAN-FORMAT.md` (Modus grundriss).

## Warum
Saschas Bad: hinter WC und Waschtisch steht eine 40–50 cm tiefe Vorwand, die nur
bis etwa 1,10 m reicht und oben als Ablage dient. Die Bodenecke dahinter sieht man
nicht. Zielt man auf die Fuge Ablage/Wand (Brusthöhe), schneidet die App den Strahl
mit der **Bodenebene**, und die liegt erst Meter hinter der Wand. Aus 2,5–3 m wurden
so 4–5 m. In Bädern (Vorwand) und Küchen (Arbeitsplatte) kommt das fast immer vor.
Lässt man die Vorwand dagegen einfach weg, fehlt ihre Fläche im Raum, und genau dort
sitzt die Haustechnik (WC-/WT-Anschlüsse, Stränge).

## Grundsatz
Weiter **nur bekannte Ebenen**, kein hitTest. Neu ist eine dritte Ebene: die
**waagerechte Ablage-Ebene** `y = oben.y`.

## Ablauf in der App

**Beim Umfahren (Schritt 2) unverändert:** An der Vorwand tippt man die Ecken **am
Fuß der Vorwand**, also vorne, wo sie auf den Boden trifft. Bei einer Vorwand, die
nur über einen Teil der Wand geht, gehört die Stufe mit in den Umriss (Wandfuß →
Vorwandseite → Vorwandfront → Vorwandseite → Wandfuß). Hinweis beim Umfahren, solange
die Raumart `bad` oder `kueche` ist: „Vorwand oder Küche vor der Wand? Am Fuß
tippen, die Tiefe kommt danach.“

**Neuer Schritt „Vorwand / Ablage“ (nach dem Umfahren, vor der Höhe; überspringbar):**
1. Art wählen: **Vorwand/Ablage** (gemauert, gehört zum Bau) oder **Küchenzeile**
   (Möbel, später verschiebbar).
2. Die Kante antippen, an der sie steht: das ist die Umrisskante an der Vorwand-Front.
   Sie wird in der Vorschau hervorgehoben.
3. **Vorderkante der Ablage** oben anpeilen und tippen → `oben`. Die App schneidet
   den Strahl mit der **senkrechten Ebene durch diese Kante** (genau wie die
   Tür-Oberkante). Daraus ergibt sich die Höhe.
4. **Fuge hinten** (wo Ablage und Wand sich treffen) anpeilen und tippen → `hinten`.
   Die App schneidet den Strahl mit der **waagerechten Ebene `y = oben.y`**. Live-Linie
   von der Kante zum Fadenkreuz mit Maß in cm, damit man sieht, ob es passt
   (realistisch 15–70 cm).
   - Strahl trifft die Ebene nicht (fast waagerecht), liegt hinter der Kamera oder
     ergibt mehr als 1,5 m: verwerfen und „Etwas von oben auf die Fuge zielen“ zeigen.
5. **Alternativ** statt 3./4.: „Tiefe eintippen“ (Zollstock, cm) → `tiefe_m`, und
   optional die Höhe → `hoehe_m`.
6. Weitere Vorwand oder „Fertig“. Eine Kante kann nur eine Vorwand haben. Bei einer
   Eck-Vorwand (L-Form) markiert man beide Kanten einzeln.

**Vorschau (Schritt 5):** Die Vorwand als hell schraffiertes Rechteck (Kante + Tiefe
nach außen). Die Umrisslinie darf die App schon nach hinten setzen, muss aber nicht:
Der Server rechnet aus den unveränderten Fuß-Punkten. **Wichtig: `umriss.punkte`
bleiben die Fuß-Punkte**, die App verschiebt sie nicht selbst.
Wird in der Vorschau ein Maß eingetippt (`referenz`), skaliert die App `oben` und
`hinten` wie alle anderen Punkte mit. `tiefe_m`/`hoehe_m` (eingetippt) bleiben, wie
sie sind.

## Manifest (zusätzlich, Modus grundriss)
```json
"vorwaende": [
  {"kante": 3, "art": "vorwand",
   "oben":   [x, y, z],
   "hinten": [x, y, z]},
  {"kante": 1, "art": "kuechenzeile", "tiefe_m": 0.62, "hoehe_m": 0.91}
]
```
- `kante` i = Umrisskante `punkte[i]` → `punkte[i+1]` (wie bei `referenz`).
- `art`: `vorwand` (Vorgabe) oder `kuechenzeile`.
- Tiefe: `hinten` **oder** `tiefe_m` (0,05–1,50 m). Ohne beides wird die Vorwand nicht
  eingerechnet (Hinweis im Bericht).
- Höhe: `oben` **oder** `hoehe_m`. Ohne Höhe gelten Vorwand 1,12 m und Küche 0,90 m.

## Was der Server daraus macht (live)
- Die Kante rückt um die Tiefe auf die **Rohwand**. Der Boden reicht also bis zur Wand
  dahinter. Bei einer Teil-Vorwand fallen die Seitenstücke weg, und die Wand ist
  wieder durchgehend.
- Vorwand → Bauteil `vorsprung`/`vorwand_bad` (Länge, Tiefe, Höhe, Wand) im Plan
  (hell schraffiert, gestrichelt), in der Tabelle („161 × 44 cm, 112 hoch (Ablage)“),
  im 3D (geflieste Vorwand mit Ablage) und auf der Einzeichnen-Seite. **Haustechnik
  kann in die Vorwand gesetzt werden.**
- Küchenzeile → Möbel „Küchenzeile“ (auf der Einzeichnen-Seite verschiebbar).

## Abnahme
Saschas Bad aufnehmen (Vorwand mit Fuge getippt) und, falls zur Hand, eine Küche.
Ich werte jede Aufnahme selbst aus.

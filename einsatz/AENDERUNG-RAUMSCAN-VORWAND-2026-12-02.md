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

## Nachtrag 2.12. mittags: nur ein Abschnitt der Kante (Server live)
Saschas Küche: Die Zeile geht nicht über die ganze Wand, daneben ist eine Tür in
**derselben** Wand. Man umfährt an der Zeilenfront quer durch (die Wand ist gerade),
belegt ist aber nur ein Abschnitt.

**In der App, im Schritt „Vorwand / Ablage“ nach Kante + Tiefe:** Knopf „Geht nicht
über die ganze Wand“ → zwei Punkte **am Boden** an den Enden der Front tippen
(Sockel-Ecke links und rechts, Ebene `y = boden.y` wie beim Umfahren) →
`"start": [x,y,z], "ende": [x,y,z]`. Reihenfolge egal. Alternativ in der Vorschau
eintippen: `"von_m"`, `"bis_m"` = Abstand in m ab dem Anfang der Kante
(`punkte[kante]`). In der Vorschau dann nur den Abschnitt als Block zeichnen.

```json
{"kante": 2, "art": "kuechenzeile", "oben": [...], "hinten": [...],
 "start": [x,y,z], "ende": [x,y,z]}
```

**Server:** Die Wand rückt weiter auf ganzer Länge um die Tiefe zurück. Die
Küchenzeile oder Vorwand belegt nur `start`..`ende`, und die Tür daneben bleibt
frei in derselben Wand. Liegt ein Ende bis 5 cm an der Ecke, gilt es als Ecke.
Fehlen beide, gilt wie bisher die ganze Kante. Eine Küchenzeile lässt sich außerdem
auf der Einzeichnen-Seite in Länge und Lage verändern (sie ist ein Möbel).

## Nachtrag 2.12. nachmittags: Möbel vor der Wand (Server live)
Sascha umfährt Räume ohne die Möbel, also an der Möbelfront. Als „Vorwand“ markiert,
meldete die App bei der Höhe „kein gültiges Ablagemaß“. Auf einen hohen Schrank kann
man nicht von oben auf die Fuge schauen, deshalb braucht es eine eigene Art:

**Art `moebel` im Schritt „Vorwand / Ablage“** (dritter Knopf „Möbel davor“):
1. Möbel wählen: Schnellknöpfe Kleiderschrank, Schrank, Regal, Bücherregal, Kommode,
   Sideboard, Schuhschrank, Garderobe, Vitrine, sonst die Katalogliste
   (`katalog`-Schlüssel wie auf der Einzeichnen-Seite) → `"typ"`.
2. Kante antippen (wie gehabt). Optional den Abschnitt `start`/`ende` (Nachtrag
   mittags), wenn das Möbel nicht über die ganze Wand geht. Das ist fast immer so.
3. **Tiefe:** Vorschlag aus dem Katalog (z. B. Kleiderschrank 60 cm) vorbelegt und
   änderbar → `tiefe_m`. Bei niedrigen Möbeln geht auch weiter der Fugen-Tipp
   (`oben` + `hinten`). Nichts angegeben = Katalogtiefe, der Server meldet „angenommen“.
4. **Höhe: optional, keine Prüfung als Ablagemaß.** Vorbelegt aus dem Katalog, änderbar →
   `hoehe_m`, oder `oben` tippen (bis 3,0 m erlaubt).
   **Die Meldung „kein gültiges Ablagemaß“ darf es für Möbel nicht geben.** Auch bei
   Vorwand/Küchenzeile soll statt eines Abbruchs „Höhe eintippen“ angeboten werden.

```json
{"kante": 0, "art": "moebel", "typ": "kleiderschrank",
 "start": [x,y,z], "ende": [x,y,z], "tiefe_m": 0.60}
```

**Server:** Die Wand rückt um die Tiefe zurück wie bei Vorwand und Küchenzeile. Das
Möbel wird als echtes Möbel (Katalogtyp, Name, Maße) eingetragen und lässt sich auf
der Einzeichnen-Seite verschieben und in cm ändern. Gilt für alle Raumarten.

## Abnahme
Saschas Bad aufnehmen (Vorwand mit Fuge getippt) und, falls zur Hand, eine Küche.
Ich werte jede Aufnahme selbst aus.

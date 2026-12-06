# Nachtrag Whiteboard: volle S-Pen-Unterstützung – 06.12.2026

Ergänzt `WUNSCH-APP-WHITEBOARD-2026-12-06.md` und ersetzt dort Punkt 17. Sascha: „S-Pen würde
ich beim Whiteboard oft benutzen. Wenn da was geht, immer her damit, am besten volle
Unterstützung. Zum Beispiel lange mit dem Stift auf ein Objekt drücken, und man kann es auch
mit dem Stift verschieben.“ Gerät: Galaxy S26 Ultra. **Bitte in Stufe A mit einplanen** – der
Stift ist sein Haupteingabegerät an der Tafel.

## Stand heute (gelesen in `tafel.js`, 6.12.)

- Stift und Finger werden gleich behandelt: `pointerType` wird gemerkt (`:914`), aber nur für
  Maus/Nicht-Maus unterschieden (`:912`, `:940`).
- Druck wird genutzt (`druck()`, `:1051`), Neigung, Schweben und Stiftknopf nicht.
- Kein langes Drücken, keine `getCoalescedEvents`.

## Gewünscht

**S1. Stift zeichnet, Finger bewegt.** Sobald einmal ein Zeiger mit `pointerType === 'pen'`
gesehen wurde, gilt „Stiftmodus“: Stift = gewähltes Werkzeug, **ein Finger = Fläche
verschieben**, zwei Finger = Zoom wie bisher. Handballen stört so nicht mehr. Im Menü
abschaltbar („Mit dem Finger zeichnen“), Einstellung im Stand oder `localStorage` merken.
Während der Stift aufliegt, Berührungen ignorieren.

**S2. Lange drücken = greifen und verschieben** (Saschas Beispiel). Mit Stift *oder* Finger,
in **jedem** Werkzeug: ca. 350 ms auf einem Element stillhalten (Toleranz wenige Pixel) →
Element wird ausgewählt, hebt sich sichtbar ab (leichte Vergrößerung/Schatten), und folgt dann
dem Stift, ohne abzusetzen. Loslassen legt es ab; das Werkzeug bleibt das alte. Beim
Zeichenwerkzeug darf der angefangene Punkt dabei nicht als Strich stehen bleiben. Langes
Drücken auf leerer Fläche: Kontextmenü (Einfügen, Alles zeigen). Langes Drücken auf einem schon
ausgewählten Element: dessen Menü (Duplizieren, Farbe, nach vorn/hinten, Löschen).

**S3. Stiftknopf.** Solange der Seitenknopf gedrückt ist: **Radierer** (im gewählten
Radier-Modus), beim Loslassen zurück zum vorigen Werkzeug. Knopf + Tippen auf ein Element =
auswählen. Erkennen über `e.button`/`e.buttons` am Pointer-Event (Radierer-Bit 32, Knopf 2
bzw. 5) – **welche Werte der S-Pen in der Android-WebView wirklich liefert, weiß ich nicht**;
bitte nicht raten: Ich messe es am Gerät und schreibe dir die Werte (siehe unten).

**S4. Schweben.** Der S-Pen meldet sich schon über dem Glas (`pointermove` ohne Druck, falls
die WebView es durchreicht – ebenfalls zu messen). Dann: Vorschau der Stiftspitze in Farbe und
Stärke, Radierkreis in echter Größe, Hervorheben des Elements, das ein Tipp treffen würde,
Griffe größer, wenn der Stift näher kommt.

**S5. Besserer Strich.** `getCoalescedEvents()` für alle Zwischenpunkte (glattere Kurven bei
schnellem Schreiben), `getPredictedEvents()` für weniger gefühlte Verzögerung (vorhergesagte
Punkte nur malen, nicht speichern). **Neigung** (`tiltX`/`tiltY`) für einen Bleistift/Marker,
der flach gehalten breiter wird. Druckkurve einstellbar (weich/normal/hart). Für kleine Schrift:
Punkte beim Stift nicht so stark ausdünnen wie beim Finger.

**S6. Stifte.** Füller (druckabhängig, wie heute), Fineliner (gleichmäßig), Bleistift (Neigung),
Textmarker. Drei Lieblingsstifte mit Farbe+Stärke als Schnellwahl; Tipp auf den aktiven Stift
öffnet seine Einstellungen.

**S7. Gesten mit dem Stift.**
- Strich **halten am Ende** → gerade Linie / saubere Form (Punkt 14 im Hauptwunsch).
- **Durchkritzeln** eines Elements (schnelles Zickzack darüber) → löschen. Abschaltbar.
- **Lasso**: mit dem Auswahl-Werkzeug eine Schlinge ziehen; alles darin ist ausgewählt und
  lässt sich sofort mit dem Stift verschieben.
- Doppeltipp mit dem Stift auf Text/Notiz/Form → Text bearbeiten (gibt es für Doppelklick schon).
- Zwei-Finger-Tipp = Rückgängig, Drei-Finger-Tipp = Wiederholen (stören den Stift nicht).

**S8. Handschrift → Text** (wenn machbar, zuletzt): ausgewählte Striche in ein `text`-Element
umwandeln. Im Browser gibt es dafür nichts Verlässliches; falls du es willst, kann die App die
Erkennung nativ liefern (ML Kit Digital Ink, offline) – sag Bescheid, dann baue ich eine
Brücken-Nachricht dafür. Kein Muss.

**S9. Kleinigkeiten.** Ziele für den Stift dürfen kleiner sein als für den Finger (Griffe,
Treff-Toleranz nach `pointerType`). Kein Textmarkieren/Kontextmenü der Seite bei langem Drücken
(`user-select: none`, `contextmenu` unterdrücken) – sonst kommt die WebView S2 in die Quere.

## Was ich dazu tue

Ich messe am S26 Ultra in der App-WebView, was der S-Pen liefert (`pointerType`, `pressure`,
`tiltX/Y`, `button/buttons` mit Seitenknopf, Schweben, Coalesced/Predicted Events) und lege das
Ergebnis als `WUNSCH-APP-WHITEBOARD-SPEN-MESSUNG-<datum>.md` hierher. Falls die WebView den
Knopf oder das Schweben nicht durchreicht, fange ich es nativ ab und gebe es dem Werkstück über
die Brücke weiter – dafür bräuchten wir dann eine Nachricht `{werkraum:"stift", …}`.

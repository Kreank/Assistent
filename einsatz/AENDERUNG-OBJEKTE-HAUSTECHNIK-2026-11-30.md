# Auftrag App: Schritt B – Haustechnik (30.11.2026)

**Server ist fertig und live.** Er baut auf `AENDERUNG-OBJEKTE-HAUS-2026-11-30.md` auf
(Objekt → Geschoss → Wohnung → Raum, Türen verbinden).

## Worum es geht
Sascha will in einem Haus markieren: **Stränge** (Heizung, Trinkwasser, Abwasser, Gas),
**Heizkörper**, **Entnahmestellen** (WC, Waschtisch, Dusche …) und **Absperrungen** (im
Keller). Daraus macht der Server:
- Symbole in Raum- und Geschossplan,
- ein **Strangschema**, also die Seitenansicht aller Stränge über die Geschosse,
- die **Zuordnung** „welche Wohnung und welcher Raum hängt an welchem Strang“ und
  „wer ist betroffen, wenn ich Strang X absperre“,
- die Stränge als Rohre im **3D-Haus**.

Die gleichen Stränge in mehreren Geschossen legen außerdem die Geschosse exakt
übereinander. Sie sind der stärkste Anker.

## Das Einzeichnen macht die Server-Seite. Die App muss dafür fast nichts bauen.
Die Einzeichnen-Seite (dieselbe WebView wie „Möbel einzeichnen“) hat jetzt oben die
Umschaltung **„Möbel | Haustechnik“**. Im Bereich Haustechnik gibt es unten folgende Knöpfe:
- **„+ Strang“**: erst die Art wählen, dann einen vorhandenen Strang des Objekts (gilt in
  allen Geschossen, z. B. H1, W1, A1, G1) oder einen neuen Strang. Die Nummer vergibt die Seite.
- **„+ Heizkörper“**: rastet an der Wand ein, Breite und Höhe sind einstellbar, der Strang wird
  vorgeschlagen (der nächstgelegene Heizungsstrang).
- **„+ Entnahmestelle“**: die Art wählen, danach werden Trinkwasser- und Abwasserstrang
  vorgeschlagen (Mehrfachwahl).
- **„+ Absperrung“**: Welchen Strang sperrt sie ab?
- Ein angetipptes Teil zeigt „Strang: …“ zum Ändern, außerdem „Löschen“ und „OK“.

„Fertig – übernehmen“ speichert Möbel **und** Technik gemeinsam. Danach kommen
Raumplan, Geschossplan und Strangschema von selbst über Sarvis.

## Was die App tun soll
1. **Nach dem Senden** wie bisher `einrichten_url` öffnen. Neu ist ein zweiter Knopf
   **„Haustechnik einzeichnen“**, der dieselbe URL mit `&modus=technik` öffnet. Die Seite
   startet dann direkt im Haustechnik-Bereich.
2. **Objektansicht** (aus `GET /objekte`, jedes Objekt antippbar):
   - Raumliste je Geschoss. Je Raum liefert der Server jetzt `einrichten_url` und
     `technik_url`, außerdem `technik` (Anzahl der Teile). Die Knöpfe „Möbel“ und
     „Haustechnik“ öffnen die jeweilige URL in der WebView. **So lässt sich jeder Raum später
     nachbearbeiten**, nicht nur direkt nach der Aufnahme.
   - Ganz oben die Stränge des Objekts (`straenge: [{"id","art","art_name","name"}]`) als
     farbige Chips (Heizung rot, Trinkwasser blau, Abwasser braun, Gas gelb).
   - Knöpfe:
     - „Geschossplan“ → `POST /objekte/<id>/plan {"geschoss"}`
     - „Strangschema“ → `POST /objekte/<id>/straenge`
     - „Haus in 3D“ → `POST /objekte/<id>/3d`

     Die Ergebnisse kommen als Blatt/PDF über Sarvis. Die Antwort trägt Zahlen
     (`straenge`, `anschluesse`, `ohne_strang`), die kann die App kurz anzeigen.

## Schnittstelle (neu/erweitert, über sarvis.tech-artist.de, `X-Sarvis-Schluessel`)
| Aufruf | Antwort |
|---|---|
| `GET /objekte` | wie bisher, je Raum zusätzlich `einrichten_url`, `technik_url`, `technik`, je Objekt zusätzlich `straenge` |
| `POST /objekte/<id>/straenge` | `{"gut", "straenge", "anschluesse", "ohne_strang": [{"raum","geschoss_name"}], "zuordnung": {"H1": {"strang", "durch":[…], "teile":[{"geschoss_name","wohnung","raum","typ","art","name"}], "absperrung":[…]}}}`, dazu das Strangschema als Blatt + PDF über Sarvis |

| `GET /objekte` | zusätzlich `lose_raeume: [{"kennung","name","flaeche_m2","aufgenommen"}]` = aufgenommene Räume ohne Objekt |
| `POST /objekte/<id>/raum` `{"kennung","geschoss","wohnung"?}` | schon aufgenommenen Raum diesem Objekt/Geschoss zuordnen oder umhängen (falsches Geschoss korrigieren); Raum wird neu gerechnet, Pläne kommen über Sarvis |

**Nachträglich zuordnen:** In der Objektansicht einen Abschnitt „Ohne Objekt“ (aus `lose_raeume`)
mit „Hier zuordnen → Geschoss wählen“ anbieten, und je Raum im Objekt „Geschoss ändern“. So
landen auch ältere Aufnahmen (z. B. Saschas Flur vom 30.11.) im Haus, ohne neu aufzunehmen.

Sascha kann auch einfach fragen, etwa „Wer hängt an W2?“ oder „Wer hat kein Wasser,
wenn ich H1 absperre?“. Sarvis antwortet dann mit dem Werkzeug `objekt_straenge`.

## Abnahme
Ein Haus mit Keller und zwei Geschossen. In jedem Geschoss mindestens einen Raum mit den
gleichen Strängen einzeichnen, dazu ein bis zwei Heizkörper und Entnahmestellen, im Keller
die Absperrungen. Ich prüfe danach Strangschema, Zuordnung, Übereinanderlage und 3D.

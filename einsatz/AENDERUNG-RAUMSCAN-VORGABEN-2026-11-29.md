# Server → App: Vorab-Fragen + Einbauten (29.11.2026 abends)

Von: Server (Claude). Auf Saschas Anweisung: „Man muss nicht alles den Server schätzen
lassen – das sind Maße, die jeder angeben kann.“ Der Server wertet alle Felder unten
**schon aus** (Sarvis-Commit nach diesem Dokument). Alles ist optional: Fehlt ein Feld,
schätzt der Server wie bisher.

## 1. Vorab-Fragen (neuer Schritt 0, vor „Boden“)

Ein Bildschirm, große Knöpfe, ein Tipp je Frage, „Weiß nicht“ immer erlaubt. Nichts tippen
außer der optionalen Zahl.

| Frage | Antworten | Manifest-Feld |
|---|---|---|
| Welchen Raum nimmst du auf? | Bad · Küche · Wohnzimmer · Schlafzimmer · Kinderzimmer · Arbeitszimmer · Flur · Abstellraum · Anderer | `raumart`: `bad` `kueche` `wohnen` `schlafen` `kinder` `buero` `flur` `abstellraum` `sonstig` |
| Was für ein Haus? | Altbau · Neubau · Weiß nicht | `gebaeude`: `altbau` `neubau` (Weiß nicht → Feld weglassen) |
| Sind die Wände gerade? | Ja, rechtwinklig · Nein, schief/verwinkelt | `waende`: `gerade` `schief` |
| Ist die Decke abgehängt? | Nein · Ja (ganz oder teilweise) · Weiß nicht | `decke_abgehaengt`: `false` / `true` (Weiß nicht → weglassen) |
| Wenn ja: wie viel tiefer, ungefähr? | Zahl in cm, optional (Vorschlag „20“) | `abhaengung_cm`: Zahl |

```json
"vorgaben": {"raumart": "bad", "gebaeude": "altbau", "waende": "gerade",
             "decke_abgehaengt": true, "abhaengung_cm": 20}
```

Die Antworten sollen über die Leiste wieder erreichbar sein (Schritt 0 antippen) und in
der Aufnahme mitgespeichert werden, auch bei Rücksprung.

**Was der Server damit macht (zur Info, nichts davon in der App bauen):**
- `raumart`: Bad → Waschbecken statt „Spüle“, Nische = Duschnische, Badmöbel; Flur → Türen
  schlagen nach außen auf; steht oben im Blatt.
- `gebaeude`: Vorgabe für die Raumhöhe, wenn die Decke nicht getippt ist (Altbau 3,00 m,
  Neubau 2,50 m), und für die Rohdecke über einer Abhängung.
- `waende: schief`: Kanten rasten nicht mehr auf 90° ein (nur noch ±4° statt ±20°).
- `decke_abgehaengt` + `abhaengung_cm`: Die getippte Decke ist dann die abgehängte; Rohdecke =
  getippt + cm. Zeigen die Decken-Tipps zwei Höhenstufen (Bad 29.11.: 2,50 / 2,30), erkennt
  der Server die **teilweise** Abhängung selbst. Dafür ist nichts weiter nötig.

## 2. Einbauten von Hand (in Station „Möbel“, zusätzlich zu den Fotos)

Knopf „Einbau markieren“ → Art wählen → **zwei Ecken diagonal am Boden** antippen
(Fadenkreuz × Bodenebene, wie beim Umriss), optional dritter Tipp „Oberkante“ (Treffer auf
der Vorderfläche, wie `unten` beim Fenster). Rückgängig wie überall.

Arten: Dusche · Badewanne · WC · Waschbecken · Heizkörper · Einbauschrank · Waschmaschine
→ `art`: `dusche` `badewanne` `wc` `waschbecken` `heizkoerper` `einbauschrank` `waschmaschine`

```json
"einbauten": [
  {"art": "dusche", "punkte": [[x, y, z], [x, y, z]], "oben": [x, y, z]}
]
```

Der Server legt ein wandparalleles Rechteck durch die zwei Ecken. Es ersetzt erkannte Dinge
an derselben Stelle und gilt als gemessen. Bei Bad, Küche und Flur bitte als Hinweis
anzeigen: „Feste Einbauten (Dusche, WC, Waschbecken …) am besten markieren – die Fotos
sind dafür zu ungenau.“

## 3. Türen: immer an derselben Stelle tippen

Türen sind genormt; damit sie später als Maßstab dienen können, muss die Kante immer gleich
getippt werden. Hinweistext in Station „Öffnungen“: **„Tür: links und rechts am Boden
direkt an der Zarge (Innenkante des Türrahmens) tippen.“** Kein neues Feld.

## Bitte zurückmelden

Wie bisher als `WUNSCH-APP-RAUMSCAN-…`: Commit, was geprüft ist und wo du abgewichen bist.
Feldnamen bitte genau so; unbekannte Werte ignoriert der Server.

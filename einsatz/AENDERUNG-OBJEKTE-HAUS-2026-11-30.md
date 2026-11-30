# Auftrag App: Schritt A – mehrere Räume ergeben ein Haus (30.11.2026)

**Server ist fertig und live.** Dieses Blatt ist der Vertrag. Abschnitt „Schritt A“
in `RAUMSCAN-FORMAT.md` fasst die Felder zusammen.

## Worum es geht
Sascha will ganze Objekte abbilden: Einfamilien- und Mehrfamilienhäuser, Keller
genauso wie Wohnungen. Später (Schritt B) kommen Stränge, Heizkörper und
Entnahmestellen dazu.

Jeder Raum wird weiter **einzeln** aufgenommen, so wie jetzt im Modus
`grundriss`. Neu ist zweierlei: Ein Raum gehört zu einem Objekt, Geschoss und
gegebenenfalls einer Wohnung. Und jede Tür sagt, **wohin sie führt**. Daraus setzt
der Server den Geschossplan zusammen und legt die Räume an den Türen aneinander,
mit der Wanddicke dazwischen.

Zum Hintergrund: Die Räume dürfen ruhig an verschiedenen Tagen aufgenommen werden,
jeder in seiner eigenen ARCore-Sitzung. Der Server braucht keine gemeinsame
Sitzung über das ganze Haus.

## Ablauf in der App

**0. Objekt wählen (neu, vor den Vorgaben)**
- `GET /objekte` → Liste. Auswahl „Einzelraum (ohne Objekt)“ bleibt möglich, dann
  ist alles wie bisher.
- „Neues Objekt“: Name + Art (`efh` Einfamilienhaus, `mfh` Mehrfamilienhaus,
  `wohnung` einzelne Wohnung) → `POST /objekte`. Vorgegeben sind die Geschosse
  Keller, Erdgeschoss und 1. Obergeschoss.
- Geschoss wählen. „Weiteres Geschoss“ → `POST /objekte/<id>/geschosse`
  `{"name", "ebene"}`, dabei ist `ebene` −1 für den Keller, 0 für das EG, 1, 2 …
- Wohnung wählen (nur sinnvoll bei `mfh`): „keine“ oder eine vorhandene Wohnung des
  Geschosses. „Neue Wohnung“ → `POST /objekte/<id>/wohnungen` `{"name", "geschoss"}`.
- Die Auswahl bleibt für die nächste Aufnahme stehen. Man nimmt ja meist mehrere
  Räume nacheinander auf.

**1. Vorgaben** wie bisher, neu ist das Feld **Raumname** (frei, z. B. „Bad“ oder
„Kinderzimmer links“). Vorschlag ist der Name der Raumart.

**2.–3.** Boden und Umriss wie bisher.

**4. Öffnungen, neu bei jeder Tür und jedem Durchgang:**
- Jede Öffnung bekommt eine **`id`** (UUID, von der App erzeugt).
- **„Wohin führt die Tür?“** Zur Auswahl stehen:
  - die Türen aus `GET /objekte`, Raum für Raum, im **selben Objekt und Geschoss**,
    angezeigt mit `name` und `beschriftung` (z. B. „Flur – Tür 86er, Wand D, 150 cm
    vom Wandanfang“). Schon verbundene Türen (`verbunden: true`) stehen ausgegraut
    unten.
  - „nach draußen / Treppenhaus“ → `{"aussen": true}`
  - „noch nicht aufgenommen“ → kein Feld. Die Verbindung entsteht später von der
    anderen Seite aus, wenn dieser Raum aufgenommen wird.
- **Wanddicke (optional, empfohlen):** „Tippe die andere Kante der Laibung am
  Boden.“ Das ist der Punkt auf der gegenüberliegenden Seite der Wand, im
  Türdurchgang. → `dicke_punkt`, ermittelt wie alle Bodenpunkte als Strahl mit der
  Bodenebene. Der Knopf „Überspringen“ ist erlaubt, dann nimmt der Server 11,5 cm
  an, zwischen zwei Wohnungen 24 cm.

**5.–7.** Vorschau, Senden, Einzeichnen und 3D wie bisher. Nach dem Senden kommt
der Geschossplan ab dem zweiten Raum von selbst über Sarvis.

## Manifest – neue Felder
```json
{
  "objekt": {"id": "musterhaus-3fa2", "geschoss": "g0", "wohnung": "w1-a1b2"},
  "vorgaben": {"raumname": "Bad", "raumart": "bad", "…": "…"},
  "oeffnungen": [
    {"id": "3c1e…", "art": "tuer", "links": [x,y,z], "rechts": [x,y,z], "oben": [x,y,z],
     "fuehrt_zu": {"raum": "20261130-185506-28bc17", "oeffnung": "o2"},
     "dicke_punkt": [x,y,z]},
    {"id": "9b0d…", "art": "tuer", "links": […], "rechts": […], "fuehrt_zu": {"aussen": true}}
  ]
}
```
- `objekt` fehlt bei einem Einzelraum. `wohnung` darf fehlen.
- `fuehrt_zu.raum` ist die `kennung` aus `GET /objekte`, `fuehrt_zu.oeffnung` die
  `id` der Tür dort. Fehlt `oeffnung`, nimmt der Server die einzige freie Tür
  gleicher Breite.
- Die Verbindung gilt für beide Seiten. In der anderen Raumaufnahme muss nichts
  nachgetragen werden.

## Schnittstelle (über sarvis.tech-artist.de, Header `X-Sarvis-Schluessel`)
| Aufruf | Antwort |
|---|---|
| `GET /objekte` | `{"objekte": [{"id","name","art","art_name","geschosse":[{"id","name","ebene"}], "wohnungen":[{"id","name","geschoss"}], "raeume":[{"kennung","name","geschoss","wohnung","flaeche_m2", "oeffnungen":[{"id","art","norm","breite","wand","beschriftung","verbunden","aussen"}]}], "verbindungen": n}]}` |
| `POST /objekte` `{"name","art"}` | `{"gut": true, "objekt": {…wie oben…}}` |
| `POST /objekte/<id>/geschosse` `{"name","ebene"}` | dito |
| `POST /objekte/<id>/wohnungen` `{"name","geschoss"}` | dito |
| `POST /objekte/<id>/verbinden` `{"a":{"raum","oeffnung"},"b":{…},"dicke"?}` | dito (Tür nachträglich verbinden, z. B. aus einer Liste „offene Türen“) |
| `POST /objekte/<id>/plan` `{"geschoss"?}` | `{"gut", "geschoss", "raeume", "flaeche_m2", "probleme":[Klartext], …}` und der Plan kommt als Blatt + PDF über Sarvis |

| `POST /objekte/<id>/3d` | `{"gut", "text"}` – ganzes Haus in 3D (alle Geschosse übereinander), Fertigmeldung kommt über Sarvis. Knopf „Haus in 3D“ in der Objektansicht. |
| `POST /objekte/<id>/haus` | Lage jedes Raums im Haus + je Geschoss Höhe, Anker, Deckung (zum Anzeigen/Prüfen) |

**Geschosse übereinander (A2, live):** Der Server richtet jedes Geschoss automatisch am Nachbargeschoss
aus, über den Außenumriss und, wenn vorhanden, über das **Treppenhaus**. Deshalb bei den Vorgaben
neue Raumarten anbieten: `treppenhaus` (wichtig, in jedem Geschoss aufnehmen!), `keller`,
`technik`, `heizung`, `hausanschluss`, `waschkueche`. Höhe der Geschosse = lichte Raumhöhe + 27 cm Decke.

`probleme` am besten in der App anzeigen, z. B. „Gegenprobe: Küche passt über die
zweite Tür zu Bad nicht (14 cm daneben). Stimmt die Zuordnung …?“ oder „Bad hat
keine Tür-Verbindung“.

## Abnahme
Zwei bis drei Räume einer echten Wohnung, alle über Türen verbunden, davon einmal
mit `dicke_punkt`. Ich prüfe danach Geschossplan, Gegenprobe und Flächen.

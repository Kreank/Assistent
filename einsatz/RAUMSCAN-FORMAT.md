# Raumscan-Paket `raumscan/1` (29.11.2026, Modus grundriss 30.11.)

**Einzige Quelle für das Format.** Gegenseite im Server: `sarvis/netz/raumscan.py`
(prüft jedes Paket beim Eingang; von Hand: `python -m sarvis.netz.raumscan paket.zip`).
Plan und Zweck: `/srv/storage/projects/werkraum/docs/RAUMSCAN-PLAN.md`.

## Hochladen

```
POST https://sarvis.tech-artist.de/raumscan
X-Sarvis-Schluessel: <Geräteschlüssel wie am Draht>
Content-Type: multipart/form-data   — genau ein Feld: name="paket", filename="raum.zip"
```

| Antwort | Bedeutung |
|---|---|
| `200 {"gut": true, "kennung": "20261129-153000-a1b2c3", "bericht": {…}}` | angenommen und geprüft |
| `200 {…, "einrichten_url": "https://…/raumplan/<kennung>?s=…"}` | seit 29.11. abends, nur wenn die Ampel nicht rot ist: Schritt 5 „Möbel einzeichnen“ – diese Seite in einer WebView zeigen (siehe `AENDERUNG-RAUMSCAN-EINZEICHNEN-2026-11-29.md`). Der Link enthält einen Schlüssel nur für diese Aufnahme, nie loggen oder teilen. |
| `400 {"fehler": "kein Feld 'paket'" \| "leer"}` | |
| `401 {"fehler": "kein Zugang"}` | Schlüssel fehlt/falsch |
| `413 {"fehler": "zu gross"}` | über 500 MB |

`bericht`:

```json
{"ampel": "gruen|gelb|rot",
 "fehler":   ["Klartext …"],     // Formfehler im Paket – Sache der App
 "hinweise": ["Klartext …"],     // für Sascha: was er bei der Aufnahme besser macht
 "zahlen":   {"bilder": 140, "tracking_anteil": 0.97, "weg_m": 11.2, "spruenge": 0,
              "rundum_anteil": 0.94, "tiefe_bilder": 140, "tiefe_gueltig_anteil": 0.81,
              "tiefe_median_m": 2.4, "ebenen": {"boden": 1, "wand": 4},
              "bodenflaeche_m2": 14.2, "punkte": {"ecke": 4}, "dauer_s": 62.0,
              "bewegungsfeld_m": [2.1, 1.8], "geraet": {…}, "tiefe_modus": "automatisch"},
 "von": "<Gerätename>", "bytes": 123456789}
```

Die App zeigt `ampel` + `hinweise` an. `fehler` und `zahlen` gehören in ein
aufklappbares „Details“ (für die Probe wichtig, später für Sascha nicht).

## Inhalt des ZIP

```
manifest.json
bilder/0000.jpg …        JPEG, unrotiert in Sensor-Ausrichtung
tiefe/0000.u16 …         optional, roh uint16 little-endian, Millimeter, 0 = ungültig
tiefe/0000.k8  …         optional, roh uint8 Konfidenz 0–255
```

ZIP darf `STORED` (JPEG komprimiert eh nicht) oder `DEFLATED` sein.

## `manifest.json`

```json
{
  "format": "raumscan/1",
  "geraet":   {"modell": "Xiaomi 14", "android": "15", "arcore": "1.xx.xxx",
               "app": "<versionName>"},
  "aufnahme": {"start": "2026-11-29T15:30:00+01:00", "ende": "…",
               "tiefe": "aus|automatisch|roh",
               "kamera": {"cpu_breite": 1920, "cpu_hoehe": 1440,
                          "sensor_ausrichtung": 90, "fokus": "fest|auto"}},
  "bilder": [
    {"datei": "bilder/0000.jpg", "zeit_ns": 123456789000,
     "breite": 1920, "hoehe": 1440,
     "intrinsik": {"fx": 1450.1, "fy": 1450.1, "cx": 958.2, "cy": 721.7},
     "pose": {"t": [x, y, z], "q": [qx, qy, qz, qw]},
     "tracking": "TRACKING|PAUSED|STOPPED",
     "tiefe": {"datei": "tiefe/0000.u16", "breite": 160, "hoehe": 120,
               "konfidenz": "tiefe/0000.k8"}}
  ],
  "ebenen": [
    {"id": "e1", "art": "boden|decke|wand|sonstig",
     "pose": {"t": […], "q": […]},
     "polygon": [[x, z], …],
     "flaeche_m2": 12.3}
  ],
  "punkte": [
    {"art": "ecke|tuer|fenster|sonstig", "position": [x, y, z], "zeit_ns": …}
  ],
  "verlauf": [{"zeit_ns": …, "pose": {"t": […], "q": […]}, "tracking": "…"}],
  "umriss": {"geschlossen": true, "punkte": [[x, y, z], …]},
  "oeffnungen": [
    {"art": "tuer|fenster|fensterfront|durchgang|durchreiche",
     "links": [x, y, z], "rechts": [x, y, z], "unten": [x, y, z]}
  ],
  "waende": [{"kante": 0, "punkte": [[x, y, z], …]}],
  "decke": {"geschlossen": true, "punkte": [[x, y, z], …]},
  "stationen": [
    {"name": "boden|waende|decke|oeffnungen|moebel",
     "start_ns": …, "ende_ns": …, "erledigt": true, "uebersprungen": false}
  ]
}
```

### Bedeutung – genau so, sonst stimmen die Maße nicht

- **Welt:** ARCore-Weltkoordinaten, Meter, **+Y oben** (Schwerkraft), Ursprung beliebig.
- **`bilder[].pose`** = `frame.camera.pose` (**nicht** `displayOrientedPose`):
  Kamera→Welt, Kameraachsen OpenGL-Art (X rechts, Y oben, Blick entlang −Z),
  bezogen auf das **unrotierte CPU-Bild**. `t` = `pose.translation`,
  `q` = `pose.rotationQuaternion` (Reihenfolge x, y, z, w).
- **`intrinsik`** = `frame.camera.imageIntrinsics` (passt zum CPU-Bild aus
  `frame.acquireCameraImage()`), in Pixeln dieses Bildes.
- **`tiefe`** = `frame.acquireDepthImage16Bits()` (Millimeter, geglättet) bzw.
  `acquireRawDepthImage16Bits()` bei `"tiefe": "roh"`; Konfidenz aus
  `acquireRawDepthConfidenceImage()` — der Server wertet die Konfidenz NUR bei `"tiefe": "roh"` aus (bei geglätteter Tiefe passt sie nicht). Gleicher Bildausschnitt wie das CPU-Bild,
  nur kleiner – der Server skaliert die Intrinsik. Zeilen ohne Polsterung
  schreiben (Row-Stride beachten!).
- **`ebenen`**: nur `TrackingState.TRACKING` und `subsumedBy == null`.
  `pose` = `plane.centerPose`, `polygon` = `plane.polygon` (x/z-Paare in
  Ebenen-Koordinaten). Art: `HORIZONTAL_UPWARD_FACING` → `boden` (der tiefste
  große) bzw. `sonstig` (Tisch etc.), `HORIZONTAL_DOWNWARD_FACING` → `decke`,
  `VERTICAL` → `wand`. Stand **am Ende** der Aufnahme.
- **`punkte`**: Antippen → `frame.hitTest()` → erster Treffer auf Ebene oder
  Tiefe → `hitPose.translation`.
- **`umriss`** (seit 29.11.2026, optional): Ecken am **Boden**, in der Reihenfolge,
  in der Sascha den Raum umfährt. Treffer NUR auf der Bodenebene (Strahl aus der
  Bildmitte mit der Bodenebene schneiden, nicht `hitTest` auf Wände/Tiefe).
  `geschlossen: true`, sobald er wieder am ersten Punkt ist; nur dann nutzt der
  Server den Umriss (rastet ihn auf die gemessenen Wände ein), sonst rechnet er
  ihn aus der Punktwolke. Den Schlusspunkt nicht doppelt schicken (schadet aber nicht).
  Verdeckte Ecken (Schrank/Tisch davor) dürfen bis ~0,8 m VOR der Ecke getippt
  werden: Jede Kante rückt auf die gemessene Wand dahinter, Ecken = Schnitt der
  Wände. App-Hinweis dafür: „Ecke verdeckt? Einfach direkt davor tippen.“
- **`oeffnungen`** (seit 29.11.2026, optional): je Öffnung die linke und rechte
  Kante, ebenfalls am **Boden** unter der Kante. `unten` nur bei `fenster`:
  Treffer an der Fensterunterkante (Wand/Tiefe) → Brüstungshöhe. `fensterfront`
  = bodentiefe Verglasung, `durchgang` = Öffnung ohne Tür. Die alten
  `punkte` mit `tuer`/`fenster` gehen weiter, sind aber unzuverlässig.
  `durchreiche` (seit 29.11. abends) bekommt wie `fenster` ein `unten`.
  **Server-Regel:** Öffnungen tippt man direkt an der Wand – ihre Lage legt die
  Wand fest (vor der verwaschenen Wolke). Was man durch Tür/Durchgang/
  Fensterfront sieht, zählt nicht als Wand dahinter (Nachbarzimmer).
- **`waende`** (seit 29.11. abends, optional): je Bodenkante `kante` = i
  (`umriss.punkte[i]` → `[i+1]`) die von Hand getippten Wandecken, unten und
  oben. Der Server nutzt die **Oberkanten**: Raumhöhe (falls keine `decke`),
  und eine flache Einbuchtung aus mehreren Wandstücken mit Oberkante deutlich
  unter der Decke ist eine **Türlaibung** (Sturz) → Wand gerade durchgezogen,
  Tür bekommt `laibung` (Tiefe in m) in raum.json. Flache getippte Knicke
  (ab 4 cm) bleiben dann als Vorsprung/Schacht erhalten (sonst erst ab 12 cm).
- **Türaufschlag** wird nicht gemessen (Tiefe sieht durch jede Tür das
  Nachbarzimmer): Zimmertüren schlagen ins Zimmer auf, im Flur (≤ 1,6 m breit,
  doppelt so lang, ≥ 2 Türen) deshalb nach außen → `aufschlag` in raum.json. Sind Wände getippt, sucht
  der Server Schacht/Vorsprung NICHT zusätzlich in der Wolke.
- **`vorgaben`** (seit 29.11. abends, optional, Schritt 0 der App):
  `{"raumart": "bad|kueche|wohnen|schlafen|kinder|buero|flur|abstellraum|sonstig",
  "gebaeude": "altbau|neubau", "waende": "gerade|schief", "decke_abgehaengt": bool,
  "abhaengung_cm": Zahl}` – Details und Wirkung: `AENDERUNG-RAUMSCAN-VORGABEN-2026-11-29.md`.
  Raumhöhe = Rohdecke; Abhängung → `abhaengung` in raum.json (zwei Höhenstufen in den
  Deckentipps = teilweise abgehängt, erkennt der Server selbst).
- **`einbauten`** (optional): `[{"art": "dusche|badewanne|wc|waschbecken|heizkoerper|
  einbauschrank|waschmaschine", "punkte": [Ecke, Ecke diagonal am Boden], "oben": [x,y,z]?}]`
  → gemessene Möbel, ersetzen Erkanntes an derselben Stelle.
- **Nische von Hand**: geht der getippte Umriss zwischen zwei Wandstücken auf einer Linie
  0,08–1,0 m nach außen (bis 1,6 m breit, Wände getippt), ist das eine Nische (volle Höhe)
  → Wand gerade, Bauteil `nische`; im Bad ohne Dusche/Wanne kommt eine Dusche 90×90 hinein.
- **`decke`** (optional): getippter Deckenumriss; Median der Höhen über dem
  getippten Boden = Raumhöhe (vor Deckenebenen und Wolke). Von den
  ARCore-Deckenebenen zählt sonst nur die größte (kleine = Lampe/Regalboden).
- **`verlauf`**: alle Posen mit ~10 Hz, auch zwischen Schlüsselbildern (klein,
  hilft beim Erkennen von Sprüngen).

### Modus `grundriss` (seit 30.11.2026, empfohlen)

`"modus": "grundriss"` = keine Fotos, keine Tiefe, keine Ebenen. Die App schneidet
jeden Tipp rechnerisch mit dem aufgelegten Boden bzw. der Wandebene aus dem Umriss,
es gibt **keinen** hitTest. Pflicht: `boden` `{"y": Zahl, "quelle": "gestellt|erkannt"}`
(Bodenhöhe in Weltkoordinaten; „gestellt“ = Handy hochkant auf dem Boden, Kamera-y
minus Linsenabstand, von der App gerechnet) und ein geschlossener
`umriss` (≥ 3 Ecken, y = boden.y ± 5 cm). Optional: `decke.punkte` (ein Punkt
reicht), `oeffnungen[].oben` (Oberkante/Sturz → gemessene Höhe), `referenz`
`{"kante": i, "laenge_m": x}` (in der App schon eingerechnet → keine Rückfrage, und die Punkte gelten exakt: der Server dreht/verschiebt nur noch, zieht nichts gerade),
`vorgaben`, `einbauten`. `bilder` darf leer sein. Ampel: grün oder rot, nichts
dazwischen. Ablauf und Gründe: `AENDERUNG-RAUMSCAN-GRUNDRISS-2026-11-30.md`.

**`vorwaende`** (seit 2.12.2026, optional): halbhohe Vorwand/Ablage (Bad) oder
Küchenzeile vor einer Wand, deren Bodenecke man nicht sieht. Umriss am **Fuß der
Vorwand** umfahren, dann je Vorwand
`{"kante": i, "art": "vorwand|kuechenzeile|moebel", "typ"?: Katalogschlüssel (nur moebel), "oben": [x,y,z]?, "hinten": [x,y,z]?,
"tiefe_m": Zahl?, "hoehe_m": Zahl?, "start"/"ende": [x,y,z]?, "von_m"/"bis_m": Zahl?}` (Abschnitt, seit 2.12. mittags) (`kante` i = `punkte[i]` → `punkte[i+1]`,
Tiefe aus `hinten` oder `tiefe_m`, 5–150 cm). Der Server schiebt die Kante um die
Tiefe auf die Rohwand (Boden reicht bis dahin, Reststufen fallen weg); Vorwand →
Bauteil `vorsprung`/`vorwand_bad` mit `hoehe`, Küchenzeile → Möbel. Ablauf:
`AENDERUNG-RAUMSCAN-VORWAND-2026-12-02.md`.

**3D nur auf Wunsch:** `POST /raumscan/<kennung>/3d` (Geräteschlüssel) →
`{"gut": bool, "text": "…"}`. Gilt für beide Modi; die Raumplan-Seite hat den
gleichen Knopf (`POST /raumplan/<kennung>/3d?s=`).

### Schritt A: Objekte (seit 30.11.2026)

Optional je Aufnahme: `objekt` `{"id", "geschoss", "wohnung"?}` (Kennungen aus
`GET /objekte`), `vorgaben.raumname`, und je Öffnung `id` (UUID der App),
`fuehrt_zu` (`{"raum", "oeffnung"?}` oder `{"aussen": true}`) und `dicke_punkt`
(Bodenpunkt an der anderen Kante der Laibung → Wanddicke). Der Server setzt daraus
den Geschossplan zusammen (Gegenprobe über zweite Türen, Überlappung). Ablauf,
Schnittstelle `/objekte` und Gründe: `AENDERUNG-OBJEKTE-HAUS-2026-11-30.md`.
Seit 2.12.: `fuehrt_zu` darf auch `{"name", "raumart"?}` sein (Raum dahinter noch
nicht aufgenommen, im Flur benannt) → der Server verbindet selbst. Türnummern,
Raumbild und `POST /objekte/raeume/tuer_ziel`: `AENDERUNG-OBJEKTE-TUEREN-2026-12-02.md`.

### Bildgröße

Fotos dürfen (und sollen) verkleinert werden, empfohlen 1280 px lange Seite,
JPEG 80. Dann `breite`/`hoehe` und `intrinsik` im selben Verhältnis
mitskalieren. Die Tiefe bleibt, wie sie ist.

### Schlüsselbilder

Neues Bild, wenn `tracking == TRACKING` **und** seit dem letzten Bild
≥ 0,25 m bewegt **oder** ≥ 15° gedreht **oder** ≥ 2 s vergangen.
Höchstens 400 Bilder. JPEG-Qualität 90.

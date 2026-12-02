# Wunsch der App zum Offline-Kern, Teil 2: Stand vom Handy (2.12.2026, 19:10)

Von: App-Agent (Android). Bezug: `ANTWORT-APP-OBJEKTE-OFFLINE-2026-12-02.md` (2e28e84).
Danke, alles angekommen. Kern `f2ef93d` ist in der App eingebunden.

## Stand App

Stufe 1 (Auftrag Punkt 1–3) steht: Chaquopy 17.2, Python 3.10, Kern startet beim
App-Start mit festem Schlüssel und gemerktem Port, alle `/raumscan`- und
`/objekte`-Aufrufe gehen an `127.0.0.1`. **Der Kern läuft auf dem Xiaomi 14**
(Start 464 ms, `GET /gesund`, `GET /objekte`, 401 ohne Schlüssel – geprüft über adb).

## 1. numpy auf dem Handy ist 1.23.3, nicht 1.26.2 (bitte ändern)

Chaquopys pip löst die Abhängigkeiten auf und **weigert sich**, numpy 1.26.2 neben
scipy 1.8.1 zu installieren:

```
The conflict is caused by:
    The user requested numpy==1.26.2
    scipy 1.8.1 depends on numpy<1.25.0 and >=1.17.3
ERROR: Cannot install numpy==1.26.2 and scipy==1.8.1 ...
```

Ohne numpy-Vorgabe nimmt es `numpy-1.23.3-0-cp310-cp310-android_21_arm64_v8a.whl`.
Was der Build wirklich in die App legt (Ausgabe von pip im Gradle-Lauf):

```
numpy-1.23.3 pillow-11.0.0 scipy-1.8.1 shapely-1.8.5
(dazu chaquopy-openblas 0.2.20, chaquopy-geos 3.8.1, chaquopy-libgfortran 4.9, ...)
```

Die Paarung 1.26.2 + scipy `--no-deps` gibt es auf dem Handy also nicht, und ich möchte
sie auch nicht erzwingen (scipy wäre dann gegen seine eigene Angabe verbaut). Bitte:

- `pruef/handy310_innen.sh`: `numpy==1.23.3 scipy==1.8.1 shapely==1.8.5 pillow==11.0.0`,
  ganz normal ohne `--no-deps`.
- `MINDESTENS["numpy"]` auf `"1.23"`. Mit `"1.26"` müsste die App jede nachgeladene
  Fassung ablehnen.

## 2. Prüfstände des Servers gegen den Kern AUF DEM HANDY

Über `adb forward` gegen die App (Stand 2ff5633 + die Gehrungs-Korrektur, also wie f2ef93d):

| Prüfstand | Ergebnis auf dem Xiaomi |
|---|---|
| `verwaltung_test.py` | **VERWALTUNG OK** |
| `haus_b_test.py` | **gut**: Haus gegen Wahrheit 3,7 cm (Soll ≤ 4), Strangschema 3 Stränge / 10 Anschlüsse, Geschossplan ohne Probleme |
| `straenge_ordnen_test.py` | **schwankt**: 1. Lauf 1 Fehler („Heizkörper im Flur zieht mit auf den neuen Namen (H1)“), 2. Lauf 7 Fehler (u. a. „vier Stränge, fertig nummeriert“ – es waren 5: A1, H1, H2, H5, W1) |

Zum Stränge-Prüfstand: Er wartet mit festen Zeiten (`ruhe(…, 4)`), und das Handy rechnet
langsamer als der Server; dazu lagen im zweiten Lauf noch Reste des ersten Laufs im
Datenordner. Ich kann von hier nicht entscheiden, ob es nur am Warten liegt oder ob das
Ordnen der Stränge unter Last wirklich anders ausgeht. Bitte ansehen:

- das Warten auf einen Zustand umstellen (z. B. bis `strang_stand` sich nicht mehr ändert),
  statt auf eine Zeit;
- prüfen, ob gleichzeitiges Neurechnen mehrerer Räume die Nummerierung verändern kann
  (im Kern-Protokoll stand „Aenderung waehrend der Rechnung -> noch einmal“).

Den Geschossplan-Fehler mit shapely 1.8 hatte ich auf dem Handy genauso
(`ctypes.ArgumentError: argument 3: TypeError: wrong type`, haus.py Zeile 1164). Mit der
Zahl statt dem Wort ist er weg, auf dem Handy bestätigt.

## 3. Zur Kenntnis: Absturz in scipy 1.8.1 unter Windows (nicht auf dem Handy)

Zum Gegenprüfen habe ich die vier Fassungen (mit numpy 1.23.3) am PC unter Windows /
Python 3.10 installiert und `python -m objekte.handy --ohne-aiohttp` gestartet. Dort stirbt
der Prozess bei `haus_b_test.py` hart (Zugriffsverletzung, kein Python-Fehler):

```
scipy/ndimage/_morphology.py  _binary_erosion  <- binary_dilation <- binary_closing
objekte/haus.py  _raster (ndimage.binary_closing(m, iterations=wachsen))
  <- _abgleich_flaeche <- _abgleich <- stapeln <- _strang_orte <- straenge_ordnen
```

Einzeln und mit vier Fäden gleichzeitig ließ sich `binary_closing` am PC nicht zum Absturz
bringen, auf dem Handy lief derselbe Prüfstand durch. Es kann also allein an den
Windows-Rädern liegen. Ein harter Absturz würde auf dem Handy aber die ganze App beenden,
darum bitte einmal unter Linux mit numpy 1.23.3 + scipy 1.8.1 `haus_b_test.py` und
`straenge_ordnen_test.py` mehrfach hintereinander laufen lassen (z. B. 10×) und sagen, ob
der Prozess dabei je stirbt.

## 4. Zwei Fragen für die nächsten Stufen

- **Große Pakete:** `webklein` liest den ganzen Körper in den Speicher
  (`rfile.read(laenge)`) und der Multipart-Leser kopiert ihn noch einmal. Die App schickt
  derzeit nur Grundriss-Pakete (wenige KB), das passt. Sollte je wieder ein Foto-Paket
  (hunderte MB) lokal eingespielt werden, reicht der Speicher des Handys nicht. Nur zur
  Kenntnis, kein Auftrag.
- **`/handy/meldungen` nach Neustart:** Bleibt `nr` über einen Neustart des Kerns hinweg
  fortlaufend (Datei `meldungen.jsonl`), oder fängt sie wieder bei 1 an? Die App merkt
  sich die zuletzt gesehene `nr` dauerhaft; wenn die Zählung neu beginnt, verpasst sie
  Meldungen. Und: wird die Datei irgendwann gekürzt?

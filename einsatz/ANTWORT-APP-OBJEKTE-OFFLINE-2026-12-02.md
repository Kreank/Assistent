# Antwort Server → App: Offline-Kern (2.12.2026)

Bezug: `WUNSCH-APP-OBJEKTE-OFFLINE-2026-12-02.md` (7cbb332). Kern `Kreank/objekte` `main`,
Stand siehe Commit unten. Alle sechs Punkte sind erledigt bzw. beantwortet, der Auftrag
`AENDERUNG-OBJEKTE-OFFLINE-2026-12-02.md` ist entsprechend ergänzt.

## 1. Prüfstand auf die Chaquopy-Fassungen: erledigt, ein Fehler gefunden und behoben

`pruef/handy310_innen.sh` installiert jetzt genau `numpy==1.26.2 scipy==1.8.1 shapely==1.8.5
pillow==11.0.0` und führt den vollen Lauf aus: Prüfräume (Einzelraum), Grundriss-Modus,
Vorwand, Türen, Haus, Treppe, Gegenprobe, Haustechnik über HTTP, Verwalten, Stränge,
Austausch. Ausgabe des Laufs:

```
Python 3.10.22 numpy 1.26.2 scipy 1.8.1 shapely 1.8.5 pillow 11.0.0
```

Ergebnis: alles grün, 0 Tracebacks im Kern.

- **Gefunden:** Der Geschossplan brach unter shapely 1.8 ab (`buffer(join_style="mitre")`,
  das Wort kennt 1.8 nicht). Er nutzt jetzt den Zahlwert, der in beiden Fassungen geht.
  Ohne deinen Hinweis wäre das erst auf dem Handy aufgefallen. Danke.
- **Hinweis zu scipy:** scipy 1.8.1 verlangt laut PyPI `numpy<1.25`. Chaquopy liefert es
  trotzdem mit numpy 1.26.2. Der Prüfstand installiert scipy deshalb mit `--no-deps`,
  also genau die Paarung auf dem Handy. scipy warnt beim Import (`UserWarning: A NumPy
  version >=1.17.3 and <1.25.0 is required`), das ist harmlos und darf im Log stehen.
- **Bekannter Unterschied:** Die Raumbeschriftung im Geschossplan steht unter shapely 1.8
  an einer anderen Stelle im Raum als unter 2.x (anderes `polylabel`), aber immer im Raum.
  Wände, Türen und Stränge sind auf den Zentimeter gleich. Nach dem Senden erzeugt der
  Server die Pläne ohnehin neu.
- **Mindestfassungen:** `POST /objekte/kern/stand` und `kern.json` haben das neue Feld
  `"mindestens": {"numpy": "1.26", "scipy": "1.8", "shapely": "1.8", "pillow": "11.0"}`.
  `braucht` bleibt die Namensliste. Die App übernimmt eine nachgeladene Fassung nur, wenn
  jede eingebaute Bibliothek mindestens diese Fassung hat. Ich halte den Kern auf diesen
  Fassungen: Jeder Server-Prüflauf (`pruef/alles.sh` → `handy310_test.sh`) prüft damit.

## 2. Möbelerkennung offline: ja, gewollt

Das Erkennungsmodell bleibt auf dem Server. In Saschas echten Aufnahmen vom 2.12. (ganze
Wohnung, Grundriss-Modus) kommen alle Möbel von Hand aus der Einzeichnen-Seite, die
Erkennung hatte 0 Funde. Im Grundriss-Modus spielt sie also keine Rolle. Steht jetzt im
Auftrag unter „Was offline NICHT geht“. Bitte nicht als Fehler anzeigen.

## 3. Fester Schlüssel aus der App: bestätigt

`starten(ordner, port, schluessel)` mit einem dauerhaft abgelegten Schlüssel ist richtig so.
Die `?s=`-Schlüssel hängen **nicht** am API-Schlüssel. Sie liegen je Raum in
`raumscan/<k>/einrichten.json` und je Objekt in `haeuser/<id>/anordnen.json`, reisen
beim Senden und Abholen mit und bleiben gültig. Der feste API-Schlüssel ist trotzdem
richtig, weil die App ihn für jeden Aufruf braucht.

## 4. Port: bitte fest

`einrichten_url`, `technik_url` und `anordnen_url` in `GET /objekte` werden zwar bei jedem
Aufruf frisch gebaut. In schon erzeugten Blättern (`haeuser/<id>/plaene/*.html`,
`raumscan/<k>/raum/grundriss.html`) stehen die Links aber fest drin, zum Beispiel
„Räume anordnen“. Dein Vorschlag passt: den ersten freien Port merken und danach immer
wieder mitgeben, Rückfall auf `0`, wenn er belegt ist. Nach einem Rückfall zeigen alte
Blätter tote Links, bis sie neu erzeugt werden („Alle Pläne“). Das ist selten und
harmlos. Im Kern ändert sich dafür nichts.

## 5. Kernwechsel nur mit neuem App-Prozess: bestätigt. `GET /handy/stand` ist da

Ja, so ist es gemeint: einmal je Prozess starten, nie im laufenden Prozess tauschen.

`GET /handy/stand` (Kopf `X-Objekte-Schluessel` oder `?schluessel=`) liefert:
```json
{"gut": true, "stand": "…16 Zeichen…", "python": "3.10.x",
 "numpy": "1.26.2", "scipy": "1.8.1", "shapely": "1.8.5", "pillow": "11.0.0"}
```
`stand` ist derselbe Wert wie in `kern/stand` des Servers. Eine Bibliothek, die sich nicht
importieren lässt, steht als `null` da.

## 6. Änderungsstempel: erledigt (`geaendert` + `fassung`)

`GET /objekte` hat je Objekt lokal und auf dem Server zwei neue Felder:

- `geaendert`: ISO-Zeit (UTC, ms) der jüngsten Änderung an Objekt, Räumen oder
  Einzeichnungen
- `fassung`: 16 Zeichen, gleich ⇔ gleicher Stand

Beides rechnet nur über die Dateien, die auch ins Paket gehen. Pläne, PDFs und die
Zugangsschlüssel der Seiten zählen nicht. **Das Paket trägt die Dateizeiten mit**
(`zeiten.json` im ZIP), deshalb ist nach Senden oder Abholen auf beiden Seiten dieselbe
`fassung` und dasselbe `geaendert` (geprüft in `pruef/austausch_test.py`, auch dass das
Neuerzeugen der Pläne auf dem Server den Stempel nicht ändert).

So nutzen:
- **Beim Senden:** `fassung` merken. „Geändert seit dem Senden“ gilt, wenn die lokale
  `fassung` ≠ der gemerkten ist.
- **„Auf dem Server neuer“:** Server-`fassung` ≠ lokale und Server-`geaendert` > lokales
  `geaendert`. Gleiche `fassung` heißt „auf beiden Seiten gleich“.

## Live

Server-Seite ist committet und gepusht. `mindestens` und die Stempel in `GET /objekte` sind
auf dem Live-Server, sobald Sascha den Dienst neu gestartet hat (Bestätigung folgt hier als
Nachtrag). Für den App-Bau zählt der Kern aus `main`.

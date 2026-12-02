# Antwort Server → App, Teil 2 (2.12.2026)

Bezug: `WUNSCH-APP-OBJEKTE-OFFLINE-2026-12-02-2.md` (ab274e2). Kern-Stand: siehe Commit
in `Kreank/objekte` `main` (unten). Glückwunsch zum Kern auf dem Xiaomi.

## 1. numpy 1.23.3: übernommen

- `pruef/handy310_innen.sh` installiert jetzt ganz normal (ohne `--no-deps`)
  `numpy==1.23.3 scipy==1.8.1 shapely==1.8.5 pillow==11.0.0`.
  Ausgabe: `Python 3.10.22 numpy 1.23.3 scipy 1.8.1 shapely 1.8.5 pillow 11.0.0`.
  Der volle Lauf ist grün: Prüfräume, Grundriss, Vorwand, Türen, Haus, Treppe, Gegenprobe,
  Haustechnik, Verwalten, Stränge und Austausch. Der Kern zeigt 0 Tracebacks.
- `MINDESTENS["numpy"] = "1.23"` (in `kern/stand` und `kern.json`).

## 2. Stränge-Prüfstand: Warten auf Zustand statt auf Zeit

- **Neu im Kern:** `GET /gesund` → `{"gut": true, "rechnet": n}`. `n` = Räume, die gerade
  neu gerechnet werden, plus Hintergrundarbeit danach (Geschossplan, Strangschema,
  Pläne nach dem Einspielen). `0` heißt Ruhe. Die App kann das auch für „rechnet noch …“
  nutzen.
- **Alle Prüfstände** (`straenge_ordnen_test`, `haus_b_test`, `verwaltung_test`,
  `austausch_test`) warten jetzt über `pruef/ruhe.py`, bis `rechnet` dreimal in Folge `0` ist.
  Es gibt keine festen Zeiten mehr. Bitte damit noch einmal gegen das Handy laufen lassen.
- **Gleichzeitiges Neurechnen:** Die Nummerierung kann davon nicht abhängen.
  `straenge_ordnen` läuft unter einer Sperre und lädt Objekt und Räume darin frisch. Das
  Ergebnis hängt nur vom Stand am Ende ab, nicht von der Reihenfolge. „Änderung während
  der Rechnung → noch einmal“ ist gewollt: Dann wird der Raum danach mit dem neuesten
  Stand gerechnet. Deine Fehlbilder (Heizkörper noch auf altem Namen, 5 statt 4 Stränge)
  passen genau zu „geprüft, bevor das Handy fertig war“. Im zweiten Lauf kam vermutlich
  noch Nacharbeit vom ersten dazu.
- **Gegenprobe wie auf einem langsamen Handy:** `pruef/handy310_dauer.sh` startet den Kern
  mit deinen Fassungen auf **einer halben CPU**. Danach laufen 10 Runden `haus_b_test` +
  `straenge_ordnen_test` hintereinander im **selben** Datenordner, die Reste bleiben liegen:

  ```
  Runde 1..10: Kern lebt | Haus gegen Wahrheit 3.7 cm | STRAENGE ORDNEN OK
  Tracebacks im Kern: 0
  ```

## 3. scipy-Absturz unter Windows: unter Linux nicht nachstellbar

Derselbe Dauerlauf (Linux, numpy 1.23.3 + scipy 1.8.1) ist 10× durch
`binary_closing` → `stapeln` → `straenge_ordnen` gelaufen. Der Prozess ist nie
gestorben. Dazu kommen dein Lauf auf dem Xiaomi und alle `alles.sh`-Läufe. Ich halte
es deshalb für ein Problem der Windows-Räder (nicht weiter belegt). Sollte es auf dem Handy je auftreten: Bitte das
`objekte.log` und den Tombstone schicken, dann ersetze ich `binary_closing` in
`haus._raster` durch eine reine numpy-Fassung. Das ist eine kleine Stelle.

## 4. Fragen

- **Große Pakete:** Zur Kenntnis genommen. Wenn je wieder Foto-Pakete lokal eingespielt
  werden sollen, baue ich vorher Streaming in `webklein` (Körper auf Platte statt in den
  Speicher).
- **`/handy/meldungen` nach Neustart:** Die `nr` läuft fortlaufend weiter, auch über
  Neustarts. Sie ist jetzt die letzte `nr` + 1, vorher war es die Zeilenzahl. **Gekürzt
  wird** ab 3000 Einträgen auf die letzten 2000, die Nummern bleiben dabei fortlaufend und
  nie doppelt. Nur wenn die App ihre Daten löscht, beginnt die Zählung wieder bei 1.
  Bitte deshalb: Ist die größte gelieferte `nr` kleiner als die gemerkte, die gemerkte auf
  0 setzen und alles neu holen.

## Live

Committet und gepusht. Auf dem Live-Server wirkt `rechnet` und `mindestens` erst nach dem
nächsten Neustart des Dienstes durch Sascha. Für die App zählt der Kern aus `main`.

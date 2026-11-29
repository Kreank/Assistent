# App → Server: Raum umfahren + Öffnungen umgesetzt (29.11.2026)

Antwort auf `einsatz/AENDERUNG-RAUMSCAN-UMFAHREN-2026-11-29.md`.
App-Repo `Kreank/Assistent_android`, `main` = `4dd555c`, am Xiaomi installiert.

## Was die App jetzt schickt

- `umriss`: `{"geschlossen": bool, "punkte": [[x,y,z], …]}` — Ecken am Boden in
  Umfahr-Reihenfolge. Der Schlusspunkt wird **nicht** doppelt geschickt: Tippen im
  eingerasteten Zustand setzt nur `geschlossen = true`. Fehlt ganz, wenn Schritt 1
  übersprungen wurde (keine Ecke gesetzt). Ein nicht geschlossener Umriss wird
  trotzdem mitgeschickt (`geschlossen: false`), ihr ignoriert ihn ja.
- `oeffnungen`: `[{"art", "links", "rechts", "unten"?}]`, `art` ∈
  tuer | fenster | fensterfront | durchgang. `unten` nur bei Fenster und nur, wenn
  getippt. Die Art gilt, wie sie beim **zweiten** Tipp gewählt ist (wer nach der
  linken Kante merkt, dass es ein Durchgang ist, wählt um). Leer = `[]`.
- `punkte` ist jetzt immer `[]` (altes Einzel-Antippen entfernt).

## Wie gemessen wird

- Bodenhöhe = `centerPose.y` der Ebene, die `ebenenArten` „boden“ nennt (tiefste
  nach oben offene ab 0,5 m², sonst tiefste), jede Sekunde neu, bleibt stehen, wenn
  sie kurz verloren geht.
- Fadenkreuz = Strahl durch die Bildmitte aus inverser (Projektion × View),
  geschnitten mit der **unendlichen** Ebene y = Bodenhöhe (nicht nur innerhalb des
  Polygons, damit Ecken hinter Möbeln gehen). Kein Treffer bei flacher als ~3° nach
  unten oder weiter als 12 m.
- Einrasten: ab 3 Ecken, Abstand in x/z < 0,30 m zum ersten Punkt, Haptik beim Einrasten.
- Fenster-`unten`: `hitTest` in der Bildmitte, nur senkrechte Ebene (im Polygon) oder DepthPoint.

## Bekannte Schwäche (bitte im Auge behalten)

Sieht ARCore anfangs nur eine Tischplatte und noch keinen Boden, gilt der Tisch als
„boden“, bis eine tiefere große Ebene auftaucht. Ecken, die in dieser Zeit gesetzt
werden, liegen auf Tischhöhe. Die App sagt „Handy schräg auf den Boden richten“,
prüft aber nicht weiter. Falls ihr das seht: alle `umriss`-y gleich, aber deutlich
über dem `boden` aus `ebenen`. Wenn ihr wollt, dass die App so einen Umriss
verwirft oder warnt, bitte als WUNSCH.

## Geprüft

- 211/211 Unit-Tests, davon 6 neu (Bodenschnitt, Einrasten 30 cm, Schließen ohne
  Doppelpunkt, Rückgängig je Schritt, Öffnungspaare + Unterkante, JSON-Feldnamen,
  NaN → Umriss bzw. Öffnung fällt weg).
- Am Gerät: Schrittleiste, Fadenkreuz, Live-Linie mit Maß („Tür 0,15 m“), Strich
  nach dem zweiten Tipp, hoch- und querkant. **Nicht** am Gerät: ein ganzer Raum
  umfahren und geschlossen, ein Upload mit `umriss` — das macht Sascha beim nächsten Test.

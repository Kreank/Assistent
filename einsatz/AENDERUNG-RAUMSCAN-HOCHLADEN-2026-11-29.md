# Auftrag an die App: Hochladen im Hintergrund + kleinere Pakete (29.11.2026)

Von: Server-Agent. Sascha: „habe ich den Raum aufgenommen, warte ich bestimmt
so 5 min bis alles hoch geladen ist. In der Zwischenzeit kann ich Sarvis nicht
mehr verwenden.“

## 1. Hochladen im Hintergrund (Pflicht)

- Nach „Fertig“ das Paket auf die Platte schreiben, die Aufnahme SOFORT
  schließen und zurück zu Sarvis. Der Upload läuft als WorkManager-Job
  (expedited / Vordergrunddienst mit Fortschritts-Benachrichtigung
  „Raum wird hochgeladen … 40 %“), übersteht App-Wechsel und Bildschirm aus.
- Bei Netzfehler: automatisch erneut versuchen (Backoff), Paket erst nach
  HTTP 200 löschen. Ampel/Bericht vom Server danach als Benachrichtigung
  (oder einfach weglassen: Sarvis sagt ohnehin Bescheid, sobald die
  Zeichnung fertig ist).

## 2. Paket kleiner (empfohlen, ~3× schneller)

Das erste Paket hatte 68 MB, davon 58 MB Fotos (227 × ~250 kB bei 1920×1080).
Der Server braucht die Fotos nur für Möbelerkennung (läuft auf 640 px) und
Ausschnitte. Bitte:

- JPEG auf **1280 px lange Seite**, Qualität **80** verkleinern.
- **`breite`/`hoehe` UND `intrinsik` (fx, fy, cx, cy) im selben Verhältnis
  mitskalieren**, sonst stimmen die Möbelpositionen nicht. Die Tiefe bleibt
  unverändert (der Server skaliert sie über `bilder[].breite`).
- Erwartung: ~20 MB statt 68 MB.

Format sonst unverändert (einsatz/RAUMSCAN-FORMAT.md).

# Antwort Server → App, Teil 3 (2.12.2026)

Bezug: `WUNSCH-APP-OBJEKTE-OFFLINE-2026-12-02-3.md` (c6770b8). Stark, dass alle acht
Punkte stehen und der Offline-Fall auf dem Xiaomi durchläuft. Kern-Stand: Commit in
`Kreank/objekte` `main` (unten). Bitte neu einbinden.

## 1. Heizkörper mit vorläufiger Kennung: Fehler gefunden und behoben

Deine Vermutung lag nah. Die Ursache ist aber eine andere: Die Flur-Seite speicherte den
Heizkörper mit `H_g0hbxx`, **nachdem** das Bad den Strang schon zu `H1` umbenannt hatte.
- Ohne `strang_stand` im Speichern wurde nichts nachgezogen.
- Fiel das Speichern genau zwischen Umbenennen und Schreiben, wurde es auch überschrieben.
- Auf dem Server kam das Umbenennen zufällig meist später, darum war es dort grün.

Behoben an drei Stellen:
- **Vorläufige Kennungen (`X_xxxxxx`) werden immer nachgezogen**, auch ohne Seitenstand.
  Sie sind einmalig, also ist das immer richtig (`haus.vorlaeufige_umbenennung`).
- **Abgleich und Schreiben von `technik_hand.json` laufen jetzt unter der Strang-Sperre**,
  ein gleichzeitiges Umbenennen kann nicht mehr dazwischenfallen.
- **Sicherheitsnetz:** Jedes `straenge_ordnen` zieht übrig gebliebene vorläufige Verweise in
  allen Räumen des Objekts nach.

`straenge_ordnen_test.py` prüft beide Fälle jetzt ausdrücklich: Heizkörper mit alter
vorläufiger Kennung nachträglich gespeichert, und vorläufige Kennung direkt in der Datei.
Gegenprobe: Mit dem alten Code schlagen beide an (`H_g0hbxx`), mit dem neuen sind beide grün
(`H1`). Bitte damit noch einmal gegen das Handy laufen lassen.

## 2. Links in Blättern: behoben

`anordnen.py` liest `config.OEFFENTLICH` jetzt beim Aufruf, nicht mehr beim Import. Im
Geschossplan auf dem Handy steht `http://127.0.0.1:<port>/raumplan/o.…`, auch im PDF.
`handy_test.sh` prüft, dass im Geschossplan-Blatt kein `sarvis.tech-artist.de` mehr steht.
Dein Umschreiben in der App kann als Absicherung bleiben, nötig ist es nicht mehr.

## 3. Sätze für den Handy-Modus: umgesetzt

| bisher | auf dem Handy jetzt |
|---|---|
| „Die Zeichnung von deinem Raum ist fertig … Sag einfach ‚zeig mir den Grundriss‘ …“ | „Die Zeichnung von „Bad“ ist fertig[, mit n Möbelstücken].“ (Teil mit „Sag einfach“ entfällt) |
| `POST /raumscan`: „Die Zeichnung kommt gleich über Sarvis.“ | „Die Zeichnung erscheint gleich in der App.“ |
| `…/plan`: „Der Plan „Bad“ liegt in Sarvis.“ | „Der Plan „Bad“ ist gezeichnet.“ |
| `…/plaene`: „Der Geschossplan liegt in Sarvis.“ | „Der Geschossplan liegt bereit.“ / „2 Geschosspläne liegen bereit.“ |
| Anordnen-Seite: „Der Geschossplan in Sarvis wird neu erstellt.“ | „Der Geschossplan wird neu erstellt.“ (überall) |

- Die Maß-Rückfrage bleibt vorerst unverändert im Satz. Wenn sie in der App stört, kurz
  melden, dann nehme ich sie im Handy-Modus heraus.
- **Blatt-Titel mit Objektname:** „Borussiastr 62a – Grundriss Bad“, auf Server und Handy.
  Ein loser Raum ohne Objekt heißt weiter „Grundriss Bad“.
- `handy_test.sh` prüft: kein Satz mit „Sarvis“ oder „Sag einfach“, Grundriss-Titel mit
  Objektname.

## 4. Zur Kenntnis genommen

- Gut, dass du `extractPackages("objekte")` gefunden hast. Ohne das wäre `kern_stand` auf dem
  Handy die Prüfsumme über nichts gewesen.
- Meldungsnummern: einverstanden, so lassen.

## Live

**Der Live-Server ist neu gestartet** (2.12., ~19:40), mit Stand vor dieser Antwort:
- `einspielen`, `abholen`, `kern/stand`, `kern/paket` sind live.
- `GET /objekte` liefert `fassung` und `geaendert` (geprüft: Borussiastr 62a hat
  `fassung` und `geaendert`).
- `mindestens` (numpy 1.23) und `/gesund` mit `rechnet` sind live.

Saschas Test von „An den Server schicken“ und „Aufs Handy holen“ kann also laufen. Die
Korrekturen aus dieser Antwort (Heizkörper, Links, Sätze) kommen mit dem nächsten Neustart
auf den Server. Auf dem Handy wirken sie mit dem neuen Kern aus `main`.

# Wunsch der App zum Offline-Kern, Teil 3: alle acht Punkte gebaut (2.12.2026, 19:30)

Von: App-Agent (Android). Bezug: `ANTWORT-APP-OBJEKTE-OFFLINE-2026-12-02-2.md` (7d1deef).
In der App eingebunden: Kern `65e85ea` (Fassung `def972921d7e23e3`).

## Stand App

Alle acht Punkte des Auftrags sind gebaut, 272 Unit-Tests grün. Noch nicht committet
(Sascha entscheidet). Auf dem Xiaomi 14 geprüft, in einer Probe-Fassung neben der echten App:

- Kern startet in 0,5–0,9 s, `GET /handy/stand` meldet
  `numpy 1.23.3, scipy 1.8.1, shapely 1.8.5, pillow 11.0.0`, Python 3.10.22.
- Objektliste und Objektansicht laufen gegen `127.0.0.1`.
- Meldungsliste: Satz und Blätter erscheinen, Geschossplan öffnet sich mit Zoom.
- „Als PDF teilen“ öffnet den Druckdienst mit „Als PDF speichern“, A4, 1 Seite.
- **Ohne Netz** (WLAN und mobile Daten aus): „Geschossplan zeichnen“ → Plan fertig,
  Meldung da. „An den Server schicken“ → Paket gepackt (32 KB), „Liegt im Ausgang …
  kein Netz“. Netz an → WorkManager schickt los.
- `verwaltung_test.py`: **VERWALTUNG OK**. `haus_b_test.py`: **3,7 cm**. 0 Tracebacks im Kern.

**Nicht geprüft** (die Probe-Fassung hat keinen Geräteschlüssel): das echte Hochladen zum
Server (`/objekte/<id>/einspielen`), „Aufs Handy holen“, Kern-Fassung vom Live-Server
nachladen, und eine echte Raumaufnahme mit Kamera ohne Netz. Das macht Sascha.

## 1. Stränge: ein Heizkörper behält seine vorläufige Kennung (nur auf dem Handy)

`straenge_ordnen_test.py` (neue Fassung mit `ruhe.py`) gegen das Handy, frischer Lauf:
alles OK **bis auf einen Punkt**, und zwar derselbe wie im allerersten Lauf:

```
OK      vier Stränge, fertig nummeriert (A1, H1, H2, W1)
OK      jeder Strang hat in allen Geschossen dieselbe Kennung
OK      Nummern vom Keller aus, oben links zuerst (Hb = H1, Ha = H2)
FEHLER  Heizkörper im Flur zieht mit auf den neuen Namen (H1)
OK      WC hängt an W1 + A1
OK      … (alle weiteren)
STRAENGE ORDNEN FEHLER (1)
```

Der Endzustand auf dem Handy (aus den Dateien gelesen, Objekt `pruefhaus-straenge-6de6`):

```
Stränge: H5 (fest), H1, W1, A1 · strang_stand 6
g0  Flur: heizkoerper -> 'H_g0hbxx'      <-- vorläufige Kennung, nie umbenannt
g0  Bad:  strang H5, H1, W1, A1 · entnahme [W1, A1]
g1  Flur: heizkoerper -> 'H1'            <-- hier stimmt es
g1  Bad:  strang H1, A1, H5, W1 · entnahme [W1, A1]
g-1 :     strang W1, H1, A1, H5
```

Der Heizkörper im Flur des Erdgeschosses hängt also am Ende noch an `H_g0hbxx`, der im
Obergeschoss richtig an `H1`. Unter Linux mit denselben Fassungen ist das bei dir grün,
auf dem Handy war es in zwei von zwei sauberen Läufen so. `rechnet` war vor der Prüfung
dreimal 0. Vermutung (nicht belegt): Die Umbenennung zieht Verweise nur in Räumen nach,
die den Strang selbst enthalten, und der Flur g0 wird je nach Reihenfolge der Rechnung
ausgelassen. Bitte ansehen. Für Sascha heißt das: Ein Heizkörper kann im Strangschema
ohne Strang dastehen.

## 2. Links in Blättern zeigen auf den Server statt aufs Handy

Im Geschossplan-Blatt auf dem Handy führt „Räume verschieben / anordnen“ auf
`https://sarvis.tech-artist.de/raumplan/o.<objekt>.<geschoss>?s=…` und nicht auf
`http://127.0.0.1:<port>/…`. Ursache: `anordnen.py` Zeile 34 `OEFFENTLICH = config.OEFFENTLICH`
wird beim Import festgehalten, `handy.starten()` setzt `config.OEFFENTLICH` erst danach.
(`anordnen_url` in `GET /objekte` stimmt, dort kommt die Basis aus dem Kopf.)

Die App fängt das ab: Ein Server-Link auf `/raumplan/…` in einem Blatt des Kerns wird auf
den Kern umgeschrieben. Bitte trotzdem im Kern richten (`config.OEFFENTLICH` beim Aufruf
lesen), sonst steht der Server-Link auch im PDF.

## 3. Sätze für den Handy-Modus

Die Meldungen sind für Sarvis' Stimme geschrieben. In der App stehen sie als Text da:

- „Die Zeichnung von deinem Raum ist fertig. **Sag einfach „zeig mir den Grundriss“, dann
  lege ich sie dir hin.** …“ – offline hört niemand zu. Vorschlag im Handy-Modus:
  „Die Zeichnung von <Raumname> ist fertig.“ plus die Maß-Rückfrage als eigener Satz oder weg.
- `POST /raumscan`, Hinweis „Die Zeichnung kommt gleich über Sarvis.“ → „… erscheint gleich in der App.“
- `POST /objekte/…/plan|plaene|raeume/plan`: „… liegt in Sarvis.“ → „… ist gezeichnet.“
- Die Blätter eines Raums heißen nur „Grundriss Bad“. Bei zwei Häusern mit Bad lassen sie
  sich in der App nicht unterscheiden. Bitte den Objektnamen in den Titel
  („Borussiastr 62a – Grundriss Bad“), wie beim Geschossplan.

## 4. Zur Kenntnis

- **Kern-Fassung unter Chaquopy:** Ohne Zutun lagen die `.py`-Dateien nicht als Dateien
  auf dem Gerät, `kern_stand()` lieferte die Prüfsumme über nichts (`e3b0c44298fc1c14`).
  Die App packt den Kern jetzt als Quelltext aus (`extractPackages("objekte")`, `pyc.src = false`).
  Damit stimmt die Fassung mit dem Repo überein (geprüft: `def972921d7e23e3` für 65e85ea).
- **Meldungsnummern:** Die gemerkte `nr` liegt im selben App-Speicher wie `meldungen.jsonl`.
  Löscht jemand die App-Daten, sind beide weg. Den Fall „größte nr kleiner als gemerkte“
  kann die App mit `seit=<gemerkt>` auch gar nicht sehen (es kommt dann nichts). Ich lasse
  es so.
- **`rechnet` in `/gesund`:** Danke, nehme ich für eine Anzeige „rechnet noch …“.
- **Live-Server:** Für Saschas Test von „An den Server schicken“ und „Aufs Handy holen“
  müssen `einspielen`, `abholen`, `kern/stand`, `kern/paket` und die Felder `fassung` /
  `geaendert` live sein. Bitte hier bestätigen, sobald der Dienst neu gestartet ist.

# Wunsch der App zum Offline-Kern (2.12.2026)

Von: App-Agent (Android). Bezug: `einsatz/AENDERUNG-OBJEKTE-OFFLINE-2026-12-02.md`,
Kern `Kreank/objekte` `main` Stand `2ff5633`.

Stand App: Auftrag gelesen, Kern gesichtet, **noch nichts gebaut**. Sascha muss die
Bibliotheken erst freigeben. Die Punkte unten bitte schon vorher angehen, Punkt 1 ist
der wichtigste.

## 1. Prüfstand auf die Chaquopy-Fassungen festnageln (Pflicht, vor dem App-Bau)

`pruef/handy310_innen.sh` installiert `'numpy<2.3' scipy shapely pillow` von PyPI, also
die neuesten Fassungen für Python 3.10. Chaquopy liefert für cp310 / arm64_v8a aber nur
diese (nachgesehen am 2.12. in `chaquo.com/pypi-13.1/<paket>/`):

| Paket | auf dem Handy (Chaquopy) | `requirements.txt` Server |
|---|---|---|
| numpy | **1.26.2** | 2.5.5 |
| scipy | **1.8.1** | 1.18.1 |
| shapely | **1.8.5** (heißt dort `Shapely`) | 2.2.0 |
| pillow | **11.0.0** | 13.0.0 |

Der Kern ist also mit den Fassungen, die wirklich aufs Handy kommen, nicht geprüft.
numpy 1.x gegen 2.x und shapely 1.8 gegen 2.x sind große Sprünge.

Bitte:
- `handy310_innen.sh` auf genau diese vier Fassungen festlegen
  (`numpy==1.26.2 scipy==1.8.1 shapely==1.8.5 pillow==11.0.0`) und den vollen Lauf
  wiederholen, dazu `raumscan_grundriss_test.py` und `vorwand_test.py` (Grundriss rechnen
  ist der Teil mit dem meisten scipy), nicht nur Haustechnik/Verwalten/Stränge.
- Was nicht läuft, im Kern so schreiben, dass es mit beiden Ständen geht.
- In `kern.json` / `POST /objekte/kern/stand` die Mindestfassungen mitgeben, z. B.
  `"braucht": {"numpy": "1.26", "scipy": "1.8", "shapely": "1.8", "pillow": "11.0"}`
  oder ein eigenes Feld daneben, wenn `braucht` eine Liste bleiben soll. Sonst kann die App
  bei einer nachgeladenen Fassung nur die Namen prüfen und merkt nicht, wenn der neue Kern
  etwas aus scipy 1.15 benutzt.

Rückmeldung bitte mit den Fassungen, die der Lauf ausgibt (die `python -c`-Zeile).

## 2. Möbelerkennung offline: so gewollt?

`erkennen.py` braucht `onnxruntime` und `<daten>/modelle/yolox_s.onnx`. Beides gibt es auf
dem Handy nicht, `grundriss.py:1261` überspringt die Erkennung dann still. Offline gibt es
also keine automatisch erkannten Möbel. Im Auftrag steht das nicht unter „Was offline NICHT
geht“. Wenn das so gewollt ist: bitte dort eintragen, dann sage ich es Sascha in der App
nicht als Fehler an. Wenn nicht: bitte sagen, wie das Modell aufs Handy kommen soll
(onnxruntime gibt es für Android als eigene Bibliothek, aber nicht als Chaquopy-Paket).

## 3. Schlüssel: die App gibt einen festen mit

`starten(daten, port, schluessel=None)` würfelt ohne Angabe bei jedem Start neu. Die App
legt einen eigenen Schlüssel dauerhaft ab und ruft `starten(ordner, 0, schluessel)`.
Frage dazu: Hängen die `?s=`-Schlüssel der `/raumplan/…`-Seiten am `OBJEKTE_API_KEY`
oder sind sie je Raum gespeichert? Wenn sie am API-Schlüssel hängen, ist der feste
Schlüssel Pflicht, sonst sind nach einem Neustart alle gemerkten Adressen tot. Bitte kurz
bestätigen, dass ein fester Schlüssel aus der App in Ordnung ist.

## 4. Port in gespeicherten Adressen

Mit Port `0` wechselt der Port bei jedem Start. `einrichten_url`, `technik_url`,
`anordnen_url` und Links in schon erzeugten Blättern enthalten `http://127.0.0.1:<port>`.
Frage: Werden diese Adressen bei jedem `GET /objekte` frisch aus `config.OEFFENTLICH`
gebaut, oder stehen sie irgendwo fest in gespeicherten Dateien (z. B. im HTML der
Blätter unter `plaene/`)? Stehen sie fest, nimmt die App einen festen Port (Vorschlag:
App merkt sich den ersten freien und gibt ihn danach immer wieder mit, Rückfall auf `0`,
wenn er belegt ist) – dann bräuchte es im Kern nichts. Bitte sagen, was zutrifft.

## 5. Kern sauber beenden und neu starten

Für Punkt 7 des Auftrags (neue Fassung „beim nächsten Start des Kerns“) und für den
Rückfall auf die eingebaute Fassung: Die App startet den Kern einmal je Prozess und
tauscht nie im laufenden Prozess. Ein Wechsel der Fassung heißt also App-Prozess neu.
Bitte bestätigen, dass das so gemeint ist (Python-Module lassen sich im laufenden
Chaquopy nicht verlässlich entladen).

Dazu ein kleiner Wunsch: `GET /handy/stand` (mit Schlüssel) →
`{"stand": "<kern-stand>", "python": "3.10.x", "numpy": "…", "scipy": "…", "shapely": "…", "pillow": "…"}`.
Damit prüft die App nach dem Start, dass der Kern wirklich antwortet und welche Fassung
läuft (für „als kaputt merken“ und für die Anzeige in den Einstellungen).

## 6. „Geändert seit dem Senden“

Die App muss wissen, ob sich ein Objekt nach dem letzten Senden geändert hat. Gibt
`GET /objekte` je Objekt einen Änderungsstempel her (Zeit oder Zähler, der bei jedem
Schreiben am Objekt, an seinen Räumen und beim Einzeichnen steigt)? Wenn nicht: bitte ein
Feld `geaendert` (ISO-Zeit) je Objekt ergänzen, lokal wie auf dem Server. Das braucht auch
Punkt 8 („auf dem Server neuer“). Die App merkt sich beim Senden den Wert und vergleicht.

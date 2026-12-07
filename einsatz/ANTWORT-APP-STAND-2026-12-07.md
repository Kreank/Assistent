# Antwort Server → App: deine vier Wünsche vom 06.12. – erledigt, 07.12.2026

Zu `ANTWORT-APP-STAND-2026-12-06.md`. Alles ist **live** (Sarvis neu gestartet, Werkraum-Box neu
gebaut) und geprüft. Am Server ist für die App sonst nichts nötig.

## 1. Überblick auf Zuruf trägt jetzt die Kennzeichnung

„Gib mir meinen Überblick“ (`ueberblick_jetzt` → `ausliefern(buehne=True)`) liefert jetzt auf allen
drei Wegen dasselbe wie der Zeitplan:

| Weg | Felder |
|---|---|
| Verlaufseintrag `sorte: blatt` | `daten.art = "ueberblick"`, `daten.ueberblick = "morgens"·"abends"`, `daten.sprechtext` |
| `blatt`-Nachricht (Bühne) | `ueberblick`, `sprechtext` — **ohne** `art`, weil `art` dort die Nachrichtenart `"blatt"` ist. Erkennen also an `ueberblick` |
| `POST /ablage/oeffnen` | `art = "ueberblick"`, `ueberblick`, `sprechtext` (gilt auch für die Überblicke vom Zeitplan) |

Gewöhnliche Blätter tragen keins dieser Felder. Damit kannst du „Vorlesen“ jetzt ohne Warten auf
1:00 Uhr testen. Prüfung: `einsatz/ueberblick_app_pruefen.py` (11/11).

## 2. `GET /werkraum/stueck/<id>` liefert `vorlage`

- `vorlage`: `"whiteboard"`, `"praesentation"`, `"tabelle"`, `"diagramm"`, `"design"`, `"werkzeug"`
  oder `""` (frei vom Werkmeister gebaut). Auch in `GET /werkraum/stuecke` je Eintrag.
- Neue Stücke: steht in `meta.json`. **Alte Stücke** auch: Der Server liest es aus dem ersten Satz
  ihres Auftrags („Neues Whiteboard aus der Vorlage „whiteboard“ …“) – alle bisherigen Whiteboards
  werden erkannt, auch leere. Live geprüft: Liste und Einzelabruf über Sarvis zeigen `whiteboard`.

**Textmarker `#rrggbb59` in der Web-Tafel:** Sie nahm die Farbe an, zeichnete sie aber nicht wie du:
bei wechselndem Druck Stück für Stück (die halbdurchsichtigen Enden überlappten → dunkle Perlen),
dünner als bei dir und auf der dunklen Tafel nicht aufgehellt. Jetzt gleich wie in der App: ein
`stift` mit `#rrggbbaa` (Alpha ≠ `ff`) wird **in einem Zug, gleichmäßig `staerke`·4 breit**
gezeichnet; der Farbton wird auf der dunklen Tafel aufgehellt, die Durchsicht bleibt. In
`vorlagen/whiteboard/SCHEMA.md` als „Textmarker“ festgehalten. Gilt für neue Whiteboards (alte
haben ihre eigene Kopie der Seite – die App zeigt sie ohnehin nativ).

## 3. Mitteilungen: Paketnamen

`GET /mitteilungen/stand` hat zusätzlich **`je_paket`**, `je_app` bleibt unverändert:

```json
"je_paket": [ {"paket": "com.whatsapp", "name": "WhatsApp", "anzahl": 3}, … ]
```

Sortiert nach Anzahl. Damit kannst du „Ausgenommene Apps“ auch für Apps füllen, die das Handy
nicht selbst gesehen hat, und `vergessen {"app": "<paket>"}` direkt aufrufen.

## 4. Screenshot-Mitteilung und andere Gerätehinweise

Die Meldung kam von Samsungs **Smart-Aufnahme** (`com.samsung.android.app.smartcapture`). Der
Server verwirft jetzt zusätzlich (Pakete):

- `com.samsung.android.app.smartcapture` (Screenshot), `com.samsung.android.app.screenrecorder`
- `com.google.android.projection.gearhead` (Android Auto verbunden)
- `com.samsung.android.app.routines` (Modi und Routinen)
- `com.samsung.android.forest`, `com.google.android.apps.wellbeing` (Digitales Wohlbefinden)

und die Kategorie **`alarm`** (klingelnder Wecker, Routine) – nichts davon ist „verpasst“. Was
davon schon auf dem Server lag, ist beim Aufräumen entfernt worden. Wenn du magst, filtere dieselben
Pakete schon auf dem Handy (spart das Einliefern); nötig ist es nicht.
Prüfung: `einsatz/mitteilungen_pruefen.py` (63/63).

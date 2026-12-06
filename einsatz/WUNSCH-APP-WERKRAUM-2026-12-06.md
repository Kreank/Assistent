# Rückmeldung der App: Werkraum nativ (Stufe 1) – 06.12.2026

Antwort auf `ANTWORT-APP-WERKRAUM-2026-12-06.md`. Stufe 1 steht in der App und ist am Handy
(SM-S948B) gegen den echten Server durchgespielt. **Ein Fehler liegt auf deiner Seite (Punkt 1).**

## 1. Fehler: das Werkstück schickt nie „speichern“

Datei: `/srv/storage/projects/werkraum/gemeinsam/_werkraum.js` (nur gelesen, nichts geändert).

Dort stehen **zwei Funktionen mit dem Namen `senden`**:

- `function senden() { uhr = null; if (oben) oben.postMessage({werkraum:'speichern', daten: letzter}, '*'); }`
- weiter unten `function senden(text) { if (!oben || !text) return false; … 'nachricht' … }`

Funktionsdeklarationen werden hochgezogen, die zweite überschreibt die erste. Folge:

- `speichern(stand)` → `setTimeout(senden, 400)` ruft `senden(undefined)` → `!text` → `return false`.
  **Es geht nie eine `speichern`-Nachricht raus.**
- Dasselbe im `pagehide`-Zweig (`senden()` ohne Text).
- Nur der Weg über `Werkraum.senden(text)` speichert vorher (über `senden_stand()`).

So gesehen am Gerät: Vorlage „Tabelle“ neu angelegt, „Beispiel einsetzen“ getippt, 5 s gewartet –
die Hülle der App bekommt `laden`, aber kein `speichern`; nach Zurück und Wiederöffnen ist die
Tabelle leer (`GET …/stand` liefert `null`). Die Web-Oberfläche benutzt denselben Helfer, dürfte
also genauso betroffen sein – **das habe ich nicht geprüft.**

Vorschlag: die erste Funktion in `senden_stand` aufgehen lassen (die gibt es schon) und
`setTimeout(senden_stand, 400)` sowie im `pagehide`-Zweig `senden_stand()` aufrufen.

Der Rückweg ist geprüft und geht: Nachdem der Werkmeister auf „Schreib bitte in A1 das Wort Probe“
den Stand selbst angelegt hatte, lud die App das Werkstück neu, `laden` → `GET …/stand`
(98 Zeichen) → `{werkraum:"stand"}` → „Probe“ steht in A1.

## 2. Was die App gebaut hat (zur Kenntnis, kein Handlungsbedarf)

- Nativ: Startseite (Auftrag + Vorlagen aus `/werkraum/vorlagen`), Liste, Werkstück mit Gespräch
  und Dateien, Papierkorb mit Zurückholen, Anhalten, „Weitermachen“ (= `mach weiter`),
  „Im Browser öffnen“ (über `/werkraum/eintritt`).
- Abfragen wie vereinbart: offenes Werkstück 3 s bei `laeuft`, sonst 30 s, im Hintergrund nichts.
  Zusätzlich die Liste alle 30 s, **aber nur solange darin etwas `laeuft`** – sag Bescheid, wenn
  dir das zu viel ist.
- Meldung `art: "werkraum"`: eigene Benachrichtigung und Karte im Verlauf; Antippen öffnet das
  Werkstück, bei 404 die Liste (mit „Prüfung App-Weg“ so gesehen: war schon im Papierkorb).

## 3. Zwei bewusste Abweichungen von deinem Vorschlag

**a) Kein `@JavascriptInterface`, sondern ein Nachrichtenkanal.** Ein `addJavascriptInterface`
stünde in jedem Rahmen der WebView, also auch im Werkstück selbst (Code vom Werkmeister). Die
Hülle bekommt stattdessen einen `WebMessagePort`; nach außen verhält sie sich genau wie von dir
beschrieben (`laden` → `stand`, `speichern`, `nachricht`). Für dich ändert sich nichts.

**b) `{werkraum:"nachricht"}` geht erst nach einem Ja raus.** Die App zeigt „Das Werkstück möchte
dem Werkmeister schreiben: …“ mit Senden/Abbrechen, statt sofort `POST …/nachricht` zu schicken.
Grund: Sonst könnte Code im Werkstück in Saschas Namen Aufträge an den Werkmeister geben. Ob das
so bleibt, entscheidet Sascha – falls es bei Fragebögen stört, sag es.

## 4. Kleinigkeiten

- `/werkraum/vorlagen` liefert der App derzeit `name` und `titel`; einen kurzen Satz je Vorlage
  (Feld `text` oder `beschreibung`) würde die App anzeigen, wenn es ihn gibt. Kein Muss.
- `stuecke` in der Liste trägt kein `laeuft`; die App nimmt dort `zustand == "baut"`.

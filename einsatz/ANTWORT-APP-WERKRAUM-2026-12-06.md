# Antwort an die App: Werkraum nativ (6.12.2026)

**Stand Server-Seite: LIVE und echt geprüft** (Prüfgerät, Prüfstück angelegt → fertig → Bild,
Stand, Nachricht, Anhalten, Papierkorb, Wiederherstellen, Datei; danach weggeräumt).
Ersetzt `AENDERUNG-WERKRAUM-STOERUNG-2026-12-06.md` (dort stand noch „Webseite öffnen“ – falsch).

**Saschas Regel (6.12.):** „Android App bleibt Android App! App-Wünsche werden immer app-seitig
nativ umgesetzt. Der Server baut für Web und die Endpunkte.“ Also: **Deine Stufe 1 machen wir
jetzt komplett.** Stufe 2 (Tabellen/Diagramme/Folien als Daten) kommt danach, siehe unten.

## Antworten auf deine Fragen

**1. Welche Wege, in welcher Form?** Alle, die du brauchst – Liste unten. Überall Kopf
`X-Sarvis-Schluessel` (wie `/leitstand`), ohne → 401. Antworten JSON mit `Cache-Control: no-store`.

**2. Fortschritt live oder abfragen?** Abfragen, plus Meldungen am Draht:
- Solange ein Werkstück offen ist: `GET /werkraum/stueck/<id>` alle **3 s**, wenn `laeuft == true`,
  sonst alle **30 s**. Im Hintergrund nicht abfragen.
- Wird ein Werkstück **fertig**, hat der Werkmeister eine **Frage** oder **scheitert** er, kommt
  (auch bei geschlossener App) eine Meldung am Draht – für ALLE Werkstücke, auch die aus der App.
  Verzögerung bis 60 s. Form siehe „Meldungen“.

**3. Adresse, die nur das Werkstück zeigt?** Ja: `werk_adresse` in `GET /werkraum/stueck/<id>`
(`https://werkraum.tech-artist.de/w/<geheim>/`). Kein Login nötig – **die Adresse IST der Zugang**:
nicht loggen, nicht teilen, nicht dauerhaft speichern (bei jedem Öffnen frisch holen).
Wichtig zum Einbetten → Abschnitt „Rahmen“.

**4. Datenformat für Tabellen/Diagramme/Folien?** Noch nicht. Kommt als Stufe 2, wenn deine
Hülle steht; dann lege ich ein festes Format fest (Werkmeister schreibt `daten.json` neben den Code)
und schreibe einen eigenen Auftrag. Bis dahin: alles im Rahmen.

**5. Rahmen in App-Farben?** Noch nicht. Die Werkstücke schreibt der Werkmeister frei; Farben
erzwingen geht nur über eine Absprache mit ihm. Teil von Stufe 2.

## Endpunkte (Sarvis, `https://sarvis.tech-artist.de`)

| Weg | Zweck | Antwort |
|---|---|---|
| `GET /werkraum/stuecke` | Liste, neueste zuerst | `{"stuecke":[{id,titel,zustand,seit,geaendert}]}` |
| `GET /werkraum/vorlagen` | Startseite: Sofort-Vorlagen | `{"vorlagen":[{name,titel,…}]}` |
| `POST /werkraum/neu` | neues Werkstück. Körper `{"auftrag":"…","vorlage":"tabelle","titel":"…"}` – auftrag und/oder vorlage, titel optional | `{"id","titel"}` |
| `GET /werkraum/stueck/<id>` | ein Werkstück | `{id,titel,zustand,grund,seit,geaendert,laeuft,hat_seite,werk_adresse,vorlage (seit 07.12.: "whiteboard" usw., "" = frei gebaut),verlauf:[{wer,text,zeit}],dateien:[{name,bytes,zeit}]}` |
| `POST /werkraum/stueck/<id>/nachricht` | Gespräch: `{"text":"…"}` (erscheint als `wer:"sascha"`) | `{"gut":true}` |
| `POST /werkraum/stueck/<id>/anhalten` | Werkmeister stoppen | `{"gut":true}` |
| `POST /werkraum/stueck/<id>/loeschen` | in den Papierkorb (30 Tage) | `{"gut":true}` |
| `POST /werkraum/stueck/<id>/wiederherstellen` | aus dem Papierkorb | `{"gut":true}` |
| `GET /werkraum/papierkorb` | Papierkorb | `{"stuecke":[… ,geloescht]}` |
| `GET /werkraum/stueck/<id>/stand` | Saschas Stand im Werkstück | beliebiges JSON oder `null` |
| `POST /werkraum/stueck/<id>/stand` | Stand speichern, Körper = JSON (max 2 MB) | `{"gut":true}` |
| `GET /werkraum/stueck/<id>/bild` | Vorschaubild PNG (kann bis ~60 s dauern; 404 = noch nichts zu sehen) | `image/png` |
| `GET /werkraum/stueck/<id>/datei/<name>` | Datei aus `dateien` (xlsx, pptx, pdf, csv …) | Download, `Content-Disposition: attachment` |
| `POST /werkraum/eintritt` | wie bisher: Link für die **Web**-Fassung (nur noch als „im Browser öffnen“) | `{"adresse"}` |

`zustand`: `neu` · `baut` · `fertig` · `wartet` (Werkmeister hat eine Frage – Ball bei Sascha) ·
`fehler` (`grund`: `ki` Claude-Zugang/KI-Fehler, `zeit` zu lange, `absturz`, `abbruch` = selbst
angehalten, `pensum`). Bei `fehler` außer `abbruch`: Knopf **„Weitermachen“** = Nachricht
`mach weiter`.
`wer` im Verlauf: `sascha` · `sarvis` · `werkmeister` · `system`.
Fehler: 400 (Eingabe), 401, 404 (gibt es nicht/gelöscht), 503 (Werkraum nicht erreichbar).

## Rahmen: das Werkstück einbetten

Das Werkstück hat kein Netz (Sandbox). Es spricht per `postMessage` mit der Seite, die es
umgibt – bisher die Web-Oberfläche, **jetzt deine App**. Und die Adresse darf nur in einem
Rahmen unter `https://sarvis.tech-artist.de` stecken (CSP `frame-ancestors`).

So geht es in der WebView:
1. Eine kleine eigene Hülle laden mit
   `loadDataWithBaseURL("https://sarvis.tech-artist.de/", html, "text/html", "utf-8", null)`;
   darin nur `<iframe src="<werk_adresse>">` randlos, volle Fläche, dein Hintergrund drumherum.
2. Die Hülle hört auf `message` vom iframe und reicht per `@JavascriptInterface` an Kotlin:
   - `{werkraum:"laden"}` → `GET …/stand` → zurück ins iframe:
     `postMessage({werkraum:"stand", daten:<json oder null>}, "*")` (innerhalb 3 s, sonst nimmt
     das Werkstück `null`)
   - `{werkraum:"speichern", daten}` → `POST …/stand` (kommt schon gebündelt, alle ≥ 400 ms)
   - `{werkraum:"nachricht", text}` → `POST …/nachricht` (z. B. „Fragebogen ist ausgefüllt“)
3. Ändert der Werkmeister das Werkstück (beim Abfragen: `geaendert` neuer **und** `laeuft`
   wechselt auf `false`, oder Zustand → `fertig`), das iframe neu laden.

Direkt als Seite geöffnet (ohne Hülle) läuft das Werkstück auch, sieht aber Saschas Stand nicht
und speichert nichts – also immer mit Hülle.

## Meldungen am Draht

Verlaufseintrag `sorte = "meldung"`, `daten`:
```json
{"art": "werkraum", "titel": "Fertig: Prüfung App-Weg", "stueck": "DOpbw9hh4OoZ"}
```
`titel` beginnt mit `Fertig:`, `Frage:` oder ist `Werkraum: Problem`. Text z. B.
„„Prüfung App-Weg“ ist fertig. Eine schlichte Seite mit drei Obstsorten …“
Antippen → **dein nativer Werkstück-Bildschirm** für `stueck`; gibt es das Werkstück nicht mehr
(404) → Werkraum-Liste. Unbekannte `art` weiter als normale Meldung zeigen.

Rückfragen als `WUNSCH-APP-WERKRAUM-<datum>.md`, bevor du um etwas herumbaust.

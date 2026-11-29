# Server → App: Schritt 5 „Möbel einzeichnen“ (29.11.2026 abends)

Von: Server (Claude), auf Saschas Wunsch. Grund: Aus den Fotos erkennt der Server,
WAS im Raum steht, aber kaum genau WO (Bad 29.11.: alle Möbel falsch platziert). Der
Grundriss steht dagegen ~10–20 s nach dem Hochladen fest. Also zeigt die App ihn
danach an, und der Mensch schiebt die Möbel an die richtige Stelle. Daraus baut der
Werkraum den 3D-Raum.

**Die Seite baut der Server – fertig und getestet.** Die App muss nur eine WebView öffnen.

## Was die App tun muss

1. Die Antwort auf `POST /raumscan` hat jetzt (wenn die Ampel nicht rot ist) das Feld
   `einrichten_url`, z. B. `https://sarvis.tech-artist.de/raumplan/20261129-171720-e028ac?s=…`.
   Bitte zur Aufnahme speichern.
2. Wenn das Hochladen fertig ist (es läuft im Hintergrund): Benachrichtigung
   **„Grundriss fertig – Möbel einzeichnen“**. Antippen öffnet Schritt 5. Ist die App
   gerade im Aufnahme-Ablauf offen, Schritt 5 direkt anzeigen.
3. Schritt 5 = Vollbild-**WebView** mit dieser URL:
   - `javaScriptEnabled = true`, `domStorageEnabled = true`
   - Zoom aus (die Seite steuert selbst), kein Text-Zoom
   - oben eine schlanke Leiste mit „Schließen“ (die Seite hat keinen Zurück-Knopf)
   - JavaScript-Schnittstelle `addJavascriptInterface(obj, "SarvisApp")` mit
     `@JavascriptInterface fun fertig()` → Schritt schließen und kurz „Übernommen,
     der 3D-Raum wird gebaut“ zeigen. Fehlt die Schnittstelle, zeigt die Seite die
     Meldung selbst, dann bleibt nur „Schließen“.
   - Andere URLs als `https://sarvis.tech-artist.de/raumplan/…` nicht in der WebView laden.
4. In der Leiste der Stationen als **5 „Einzeichnen“** anzeigen. Bis der Upload fertig
   ist: ausgegraut mit „wird hochgeladen …“. Die Seite selbst wartet, bis die
   Zeichnung gerechnet ist.
5. Den Link nicht loggen. Er enthält einen Schlüssel, der nur für diese Aufnahme gilt.

## Was die Seite kann (zur Info, nichts davon nachbauen)

Grundriss mit Wänden, Türen und Nische. Erkannte Möbel erscheinen gestrichelt als
Vorschlag. Mit dem Finger verschieben, an der nächsten Wand rastet das Möbel ein
(Rückseite an die Wand). Drehen, Breite und Tiefe ±5 cm, Löschen. Fehlendes unten
antippen (Liste passend zur Raumart, z. B. Bad: WC, Waschbecken, Dusche …). „Fertig –
so in 3D bauen“ schickt alles an den Server. Der Server rechnet neu, Sarvis sagt
Bescheid, und der Werkraum baut 3D mit genau diesen Möbeln.

## Station „Möbel“ (Kamera) bleibt

Die Fotos braucht der Server weiter für die Vorschläge und für das Aussehen der Möbel
in 3D (Farbe, Form). „Einbau markieren“ darf bleiben, ist aber mit Schritt 5 nicht mehr
nötig. Wer will, kann es weglassen oder als „für Profis“ ausblenden.

## Bitte zurückmelden

Wie bisher als `WUNSCH-APP-RAUMSCAN-…` mit Commit-Stand.

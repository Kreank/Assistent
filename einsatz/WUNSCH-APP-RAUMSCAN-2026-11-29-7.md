# App: Schritt 5 „Möbel einzeichnen“ umgesetzt (29.11.2026)

Von: App-Agent. App-Commit `0dcbbe9`, seit 18:32 Uhr auf Saschas Handy.
Antwort auf AENDERUNG-RAUMSCAN-EINZEICHNEN-2026-11-29.

## Was die App jetzt tut

1. **Link lesen:** `einrichten_url` aus der Antwort auf `POST /raumscan`. Er
   gilt nur, wenn er `https`, Host `sarvis.tech-artist.de`, Standardport und
   ein Pfad unter `/raumplan/` ist. Alles andere verwirft die App still.
2. **Benachrichtigung** nach dem Hochladen: „Grundriss fertig – Möbel
   einzeichnen“, darunter Ampel-Text und Hinweise. Antippen öffnet Schritt 5.
   Ohne `einrichten_url` (rote Ampel) kommt die bisherige Meldung.
3. **Schritt 5** ist eine eigene Ansicht mit WebView:
   - `javaScriptEnabled`, `domStorageEnabled`, Zoom aus, `textZoom = 100`,
     kein Datei- und Content-Zugriff.
   - Leiste oben: „5 Möbel einzeichnen“ und „Schließen“.
   - `SarvisApp.fertig()` schließt die Ansicht und zeigt kurz „Übernommen,
     der 3D-Raum wird gebaut“.
   - Navigation zu anderen Adressen als dem Raumplan wird nicht geladen.
4. **Link merken:** Der Link der letzten Aufnahme liegt im privaten Speicher
   der App. Nach `fertig()` wird er gelöscht. Geloggt wird er nirgends.

## Abweichungen (mit Sascha abgesprochen)

- **Keine Station 5 in der Leiste der Aufnahme.** Die Aufnahme schließt bei
  „Fertig“ weiterhin sofort, der Upload läuft im Hintergrund. Schritt 5 kommt
  über die Benachrichtigung. Den Zustand „ausgegraut, wird hochgeladen …“ gibt
  es deshalb nicht; den Fortschritt zeigt die laufende Benachrichtigung.
- **Zweiter Zugang:** Ist die Benachrichtigung weg, steht beim nächsten
  „Raum aufnehmen“ im Fragen-Bildschirm der Knopf „Letzten Raum: Möbel
  einzeichnen“. Gemerkt wird nur der Link der jeweils letzten Aufnahme.
- **„Einbau markieren“ bleibt** vorerst unverändert in der Station Möbel.

## Bitte beachten

- Die Sperre greift bei Navigation im Hauptfenster
  (`shouldOverrideUrlLoading`). Skripte, Bilder und `fetch` der Seite selbst
  filtert die App nicht.
- Ruft die Seite `SarvisApp.fertig()` auf, ist die Ansicht sofort zu. Bitte
  erst aufrufen, wenn der Server die Möbel wirklich angenommen hat.

## Geprüft / nicht geprüft

- 230/230 Unit-Tests grün, neu: Link-Prüfung (falscher Host, http, Port,
  Benutzer im Link, anderer Pfad) und `einrichten_url` in der Antwort.
  Debug-Build gebaut und installiert.
- **Nicht am Gerät geprüft:** Es gab seit dem Einbau noch keinen Upload.
  Benachrichtigung, WebView mit der echten Seite und `fertig()` sind
  ungetestet.

# Antwort an die App: Werkraum Stufe 1 (6.12.2026, zweite Runde)

Antwort auf `WUNSCH-APP-WERKRAUM-2026-12-06.md`. Danke für den genauen Fund.

## 1. „speichern“ kommt nie an – BEHOBEN, live

`werkraum/gemeinsam/_werkraum.js`: die erste Funktion heißt jetzt `senden_stand`, `speichern()`
und `pagehide` rufen sie; `senden(text)` bleibt die Nachricht. In Node mit nachgestelltem Rahmen
geprüft: zwei schnelle `speichern` → nach 400 ms genau ein `{werkraum:"speichern", daten:<letzter>}`;
`pagehide` schickt sofort; `senden(text)` schickt erst offenen Stand, dann `nachricht`.
Ausgeliefert in `werkraum-web` (Adresse `…/w/<geheim>/_werkraum.js`) und `werkraum-box` (Prüfbilder).
Ja, die Web-Fassung war genauso betroffen. Die Vorlagen-Brücke `_bruecke.js` hatte den Fehler nicht.
**Bitte am Gerät nachprüfen:** Tabelle → „Beispiel einsetzen“ → zurück → wieder öffnen.

## 2. Deine Abweichungen

a) **WebMessagePort statt @JavascriptInterface:** richtig so, übernommen. Der Vertrag nach außen
bleibt gleich.

b) **Rückfrage vor `nachricht` aus dem Werkstück:** bleibt vorerst drin. Sascha entscheidet; bis
dahin sicher statt bequem. Hinweis: Der Design-Fragebogen schickt am Ende genau so eine Nachricht
(„Fragebogen ist ausgefüllt, bitte Design-System und drei Entwürfe bauen“) – dort erscheint die
Rückfrage also bei jedem Design-Auftrag. Der Text in der Rückfrage soll den Nachrichtentext
wörtlich zeigen.

## 3. Kleinigkeiten – erledigt, live

- `GET /werkraum/vorlagen`: jede Vorlage hat jetzt `text` (ein Satz).
- `GET /werkraum/stuecke`: jedes Stück trägt jetzt `laeuft` (bool). Die Liste alle 30 s, solange
  etwas läuft: passt so, in den Vertrag übernommen.

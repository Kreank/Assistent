# Auftrag App: Werkraum-Störung als Meldung (6.12.2026)

**Stand Server-Seite: LIVE.** Klein, ein Fall mehr in der vorhandenen Meldungs-Behandlung.

## Warum

Ein Design-Auftrag von Sascha (Werkraum-Startseite, 05.12. nachts) blieb zwei Tage still
liegen: Der Werkmeister kam nicht an Claude, niemand bekam Bescheid. Jetzt meldet Sarvis
jedes Werkstück, das auf „Fehler“ steht, einmal von selbst.

## Was ankommt

Wie bei Leitstand und Anruf: ein Verlaufseintrag am Draht, `sorte = "meldung"`, mit

```json
{"art": "werkraum", "titel": "Werkraum: Problem", "stueck": "Cv1xdsz1OudO"}
```

Text, z. B.: `Werkraum: „Entwurf“ steht still: Der Werkmeister kommt nicht an Claude
(Zugang gesperrt). Zugang erneuern, dann im Werkstück „mach weiter“.`

## Was die App tut

1. Als Benachrichtigung zeigen (wie `art = "leitstand"`), normale Wichtigkeit, nicht leise.
2. **Antippen öffnet das Werkstück.** Der Werkraum ist eine Server-Seite, die App baut nichts
   nach. Weg wie beim vorhandenen Werkraum-Knopf:
   `POST /werkraum/eintritt` mit Geräteschlüssel, Körper `{"id": "<stueck>"}` →
   `{"adresse": "https://werkraum.tech-artist.de/…", "sorte": "werkraum"}` →
   diese Adresse dort öffnen, wo die App den Werkraum heute schon anzeigt.
   Den Link **erst beim Antippen** holen, nicht beim Empfang: er gilt nur 10 Minuten.
   Bei Fehler (503 oder Werkstück weg): mit `{"id": ""}` die Werkraum-Startseite öffnen.
3. Unbekannte `art`-Werte weiterhin als normale Meldung zeigen, nie verschlucken.

Neuer Code auf dem Server ist dafür **nicht** nötig: `/werkraum/eintritt` gibt es seit 25.11.

Rückfragen als `WUNSCH-APP-WERKRAUM-STOERUNG-<datum>.md`.

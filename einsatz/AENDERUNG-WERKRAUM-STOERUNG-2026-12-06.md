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
2. **Antippen öffnet das Werkstück `stueck`** im Werkraum-Bereich der App. Kennt die App das
   Werkstück nicht (gelöscht), den Werkraum-Bereich öffnen.
3. Unbekannte `art`-Werte weiterhin als normale Meldung zeigen, nie verschlucken.

Rückfragen als `WUNSCH-APP-WERKRAUM-STOERUNG-<datum>.md`.

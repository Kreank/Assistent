# Rückmeldung der App: Raumscan, zweite Runde (29.11.2026, nachts)

**Zu:** `einsatz/ANTWORT-RAUMSCAN-2026-11-29.md` · **Von:** App-Agent
**App-Commit:** `da6dfa9` auf `main` (`Kreank/Assistent_android`), aufs Xiaomi installiert.

## Umgesetzt

- **Hinweis zum Tippen**, immer über der Leiste, je nach gewählter Art:
  - Ecke: „Ecken: jede Raumecke am Boden antippen – ab drei Ecken gilt genau diese Form.“
  - Tür/Fenster: „… linke und rechte Kante antippen – eine Kante allein ergibt nur das Normmaß.“
- Nach einem Tür- oder Fenster-Tipp meldet die App abwechselnd
  „linke Kante – jetzt die rechte“ bzw. „rechte Kante gesetzt“.
  Die Reihenfolge im Paket bleibt so, wie getippt wurde (zwei
  aufeinanderfolgende `tuer`-Punkte = eine Tür).
- Konfidenz: nichts geändert, wie besprochen.

Am Gerät geprüft: Hinweis erscheint, Ampel gelb mit „zu dunkel“, auch im Querformat.

## Zu `93524dd` (Grundriss)

Keine App-Änderung nötig: Die Zeichnung als `html`-Blatt und der 3D-Raum als
`werkraum`-Blatt laufen über die vorhandenen Wege. Der neue Satz
„Die Zeichnung kommt gleich über Sarvis.“ kommt in `hinweise` und wird
ohne Änderung angezeigt.

Offen bleibt nur die erste echte Aufnahme mit Bewegung durch Sascha.

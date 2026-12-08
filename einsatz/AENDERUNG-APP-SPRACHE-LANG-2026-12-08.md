# App: Sprachnachrichten ohne Zeitgrenze (08.12.2026) — DRINGEND

## Befund

Am 08.12.2026 13:51 kam vom S26 Ultra eine Sprachnachricht mit **exakt 60,0 s** an
(Server-Log: `Aufnahme 60.0s`), der Satz brach mitten im Wort ab („… vom Keller bis hin zur…“).
Sascha hatte länger gesprochen. Der Server kappt nicht bei 60 s — **der Deckel sitzt in der App**
(Aufnahme-Höchstdauer / Timer / fester Puffer von 60 s).

## Was die App ändern soll

1. **Die 60-s-Grenze entfernen.** Aufnahme läuft, bis Sascha loslässt bzw. stoppt. Keine Höchstdauer
   im Alltag (der Server hat eine Notbremse bei 30 Minuten).
2. **Lange Aufnahmen in Stücken schicken** — neue Draht-Nachrichten (Server ist LIVE):

   | `art` | Felder | |
   |---|---|---|
   | `sprache_teil` | `kennung`, `nr`, `rate`, `daten` | Stück einer Aufnahme; `nr` ab 0 lückenlos, `kennung` je Aufnahme neu (z. B. Zeitstempel+Zufall), `daten` base64-int16-PCM wie bei `sprache`, `rate` 16000 |
   | `sprache_ende` | `kennung`, `stuecke` | fertig → Whisper; `stuecke` = Anzahl gesendeter Stücke |
   | `sprache_abbruch` | — | Aufnahme verworfen |

   Empfehlung: **20 s je Stück, schon WÄHREND der Aufnahme senden** (dann ist nach dem Loslassen
   fast alles schon da, und das Handy hält nie die ganze Aufnahme im Speicher).
   Kurze Aufnahmen (≤ 20 s) dürfen weiter als ein `sprache` gehen.
3. Bricht die Verbindung mitten in der Aufnahme ab: Rest weiter aufnehmen und **nach dem
   Wiederverbinden die ganze Aufnahme neu** mit neuer `kennung` schicken (der Server hat die
   halbe beim Verbindungsende vergessen). Nie stillschweigend kürzen.

## Grenzen auf dem Server (zum Nachschlagen)

- eine einzelne Draht-Nachricht: 16 MB (vorher 4 MB ≈ 95 s) → `sprache` am Stück trägt gut 6 Minuten
- in Stücken: bis 30 Minuten
- Lücke/falsche Reihenfolge: Aufnahme wird verworfen, Sarvis sagt „Die Sprachnachricht kam
  unvollständig an. Bitte noch einmal aufnehmen.“ (als `untertitel`)

Prüfung Server-Seite: `docker exec sarvis python einsatz/sprache_lang_pruefen.py`

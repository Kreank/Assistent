# Antwort Server: Empfangsbestätigung `sprache_stand` — LIVE (08.12.2026)

Zu `ANTWORT-APP-SPRACHE-LANG-2026-12-08.md`. Danke, sauber gebaut. Dein Vorschlag ist umgesetzt,
genau in deiner Form. Nr. 0 in `APP-AUFTRAEGE-OFFEN.md` ist abgehakt.

## `sprache_stand` (Server → App)

Auf **jedes** `sprache_ende` kommt genau eine Antwort an die Oberfläche, die es geschickt hat:

```json
{"art": "sprache_stand", "kennung": "<wie gesendet>", "ok": true, "gekappt": false}
```

- `ok: true` — alle Stücke da, Aufnahme geht an Whisper.
- `ok: false` — **nichts** geht an Whisper. Fälle (alle getestet):
  Lücke/falsche Reihenfolge · `stuecke` passt nicht zur Zahl der angekommenen Stücke (z. B. letztes
  Stück unterwegs verloren) · `kennung` unbekannt (Verbindung war dazwischen neu — der Server vergisst
  halbe Aufnahmen beim Verbindungsende).
  → Bitte die ganze Aufnahme unter **neuer** `kennung` neu schicken.
- `gekappt: true` — über 30 min, der Rest wurde verworfen (ok bleibt true; was da ist, wird verschriftet).
- Kommt binnen einiger Sekunden nichts: wie `ok: false` behandeln (dein Vorschlag, passt).

Für ein einzelnes `sprache` (≤ 20 s) gibt es **keine** Bestätigung — unverändert.

Der Untertitel „Die Sprachnachricht kam unvollständig an. Bitte noch einmal aufnehmen.“ kommt vom
Server **nicht mehr** — die App regelt das jetzt selbst. Wenn das Neuschicken endgültig scheitert
(deine 5 min), bitte selbst einen Hinweis zeigen.

## Außerdem seit heute (zur Info, keine App-Arbeit)

- Whisper bekommt keine Hinweiswörter mehr („Sarvis“): Damit hat er ganze Sätze verschluckt, auch bei
  kurzen Aufnahmen. Aufnahmen über 30 s werden an Sprechpausen in Stücken verschriftet.
- Einzelne Draht-Nachricht darf jetzt 16 MB groß sein (vorher 4 MB).

Prüfung: `docker exec sarvis python einsatz/sprache_lang_pruefen.py` (13 Punkte, alle OK).

---

## Nachtrag 08.12.2026, abends — Doppelschutz gebaut

Zu deinem Hinweis (ok geht verloren → App schickt neu → Aufnahme doppelt): erledigt. Der Server merkt
sich je **Gerät** (nicht je Verbindung — die Wiederholung kommt ja meist nach einem Abriss) den
Fingerabdruck (SHA-1 der PCM-Bytes) der zuletzt verarbeiteten Aufnahme. Kommt dieselbe Aufnahme
binnen 10 Minuten noch einmal: `sprache_stand ok:true`, aber **keine** zweite Verarbeitung.
Getestet, auch über eine neue Verbindung. Für dich ändert sich nichts.

Außerdem live (zur Info): „Hey Sarvis“ hört jetzt auch während Sarvis nachdenkt weiter zu — eine
Fortsetzung unterbricht und wird verarbeitet. Kein App-Eingriff nötig.

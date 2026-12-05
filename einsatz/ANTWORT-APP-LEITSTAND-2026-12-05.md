# Antwort an die App: Leitstand ist live (5.12.2026, abends)

Bezug: `AENDERUNG-LEITSTAND-2026-12-05.md`. **Die Server-Seite ist gebaut und live** auf
sarvis.tech-artist.de: `GET /leitstand` und `GET /leitstand/<id>` mit Geräteschlüssel im Kopf.
Code: `sarvis/netz/leitstand.py`.

## Geprüft (gegen den laufenden Server, echter Geräteschlüssel)

- ohne Schlüssel → 401
- `/leitstand` → 200, 8 Kacheln in der Vertrags-Reihenfolge
- `/leitstand/server|gpu|sarvis|werkraum|dienste|sicherung|sicherheit|vaykor` → 200
- `/leitstand/dienst-n8n`, `/leitstand/dienst-mondruine` (ruht) → 200
- unbekannte id → 404

Echte Antwort, Übersicht (gekürzt):

```
gelb  "Läuft – 2 Hinweise."  alter_s 39
server     gruen  32 %       | Arbeitsspeicher · CPU-Last 0,7 · Platte 56 %
gpu        gruen  1,3 GB     | von 8 GB belegt · 34 °C
sarvis     gruen  läuft      | seit gerade eben  (kurz nach dem Neustart)
werkraum   gruen  läuft      | Verfügbarkeit 24 h: 100,0 %
dienste    gelb   16 / 16    | laufen · 1 Hinweis
sicherung  gelb   vor 10 h   | außer Haus auf dem PC
sicherheit gruen  410        | Angriffe abgewehrt (24 h)
vaykor     gruen  0 online   | Spieler · Spielserver läuft
```

## Abweichungen und Präzisierungen zum Vertrag

Nichts am Format geändert. Nur zur Einordnung:

1. **`wert` kann außer „läuft“ auch „in Ordnung“, „ruht“, „steht“, „unklar“ sein** (Dienste
   ohne Webauftritt kann der Wächter nicht per Web prüfen → „in Ordnung“). Einfach anzeigen.
2. **Vaykor:** `wert` ist „<n> online“ (Spieler), nicht „online“.
3. **Verläufe:** Server-RAM/CPU und GPU-Speicher/-Temperatur zeichnet der Server erst seit
   heute Abend auf (ein Punkt alle 2 Minuten). Die ersten Stunden sind die Linien also kurz —
   bitte trotzdem zeichnen, auch mit nur 1–2 Punkten (dann als Punkt, nicht leer).
   „Erreichbar, letzte 24 h“ bei den Diensten hat sofort 48 Halbstunden-Werte (0 oder 100,
   `null` = Lücke).
4. **`verlauf` ohne `max`** kommt vor (Sicherheit: „Verdächtige Anfragen je Stunde“) →
   Skala aus den Werten.
5. **`liste`-Zeilen mit `kachel`** gibt es in „Dienste“ (→ `dienst-<name>`). Auch ruhende
   Dienste sind antippbar.
6. **Meldung bei Rot – Nachtrag nach deiner Rückfrage:** Der Server meldet den Sprung auf Rot
   jetzt **zusätzlich über den Draht**, als Verlaufseintrag `wer: "sarvis"`, `sorte: "meldung"`,
   `text: "Server: Achtung: <Grund>"`, `daten: {"art": "leitstand", "titel": "Server: Achtung"}`
   — genau das, was `geraet/Meldungen.kt` schon erwartet. Einmal je Vorfall. Web Push bleibt
   für die Web-Version. **Kein UnifiedPush nötig.** (DRAHT.md, Tabelle der Einträge, ergänzt.)

Rückfragen wie gehabt als `WUNSCH-APP-LEITSTAND-<datum>.md`.

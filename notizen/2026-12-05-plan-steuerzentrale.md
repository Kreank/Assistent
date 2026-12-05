# Plan: Übersicht in Sarvis („Leitstand“)

Stand: 05.12.2026 — Planung, noch kein Code.

**Saschas Wunsch (sinngemäß):** Ein fester Ort direkt in der Sarvis-App, auf den er tippt
und alles Wichtige sieht — Ampel, Auslastung, ob Sarvis und der Werkraum laufen. Antippen öffnet
Detailansichten. **Steuern ist Nebensache** („so viel gibt es bei mir nicht, was man steuern
könnte oder sollte“). Also: ein Dashboard zum Nachsehen, kein Schaltpult.

Verworfen: Shortcut-Apps (HTTP Shortcuts/MacroDroid/n8n-Webhooks), Wake on LAN für den Dev-PC
(ist täglich 4–12 h an, reicht der Sicherung — nie aus der Ferne wecken).

## Wer baut was

Sascha nutzt Sarvis zu 99 % über die **native Android-App**, nicht die Web-Version.
- **Server (ich):** Host-Sammler, Endpunkt mit allen Werten (hinter dem Geräteschlüssel),
  Sarvis-Werkzeug zum Vorlesen, Push bei Rot. Danach Auftrag
  `einsatz/AENDERUNG-LEITSTAND-<datum>.md` mit Endpunkt, Beispielantwort und Bildbeschreibung.
- **App-Agent (Android):** baut den Bereich nativ in der App (Kacheln, Detailansichten).
- Web-Version höchstens schlicht nachziehen.

## Wie es aussieht

- Fester Eintrag in der App (neben Unterhaltung/Werkraum/Objekte), immer erreichbar.
- **Oben eine große Ampel**: grün / gelb / rot für den ganzen Server, mit einem Satz darunter
  („Alles läuft“ / „Sicherung seit 2 Tagen nicht gelaufen“).
- **Darunter Kacheln**, jede mit Kurzwert und eigener Farbe. Antippen → Detailansicht.
- Aktualisiert sich selbst, solange es offen ist (kein Neuladen nötig).
- Sarvis kann dieselben Daten vorlesen („Wie geht's dem Server?“) — eine Quelle, zwei Wege.

## Kacheln und ihre Detailansichten

| Kachel | Kurzwert auf der Kachel | Detailansicht beim Antippen |
|---|---|---|
| **Server** | CPU, Arbeitsspeicher, Platten in % | Verlauf der letzten 24 h, Platten einzeln, Temperatur |
| **Grafikkarte / KI** | GPU-Speicher belegt | welche Modelle geladen sind (Whisper, qwen …), wer gerade rechnet |
| **Sarvis** | läuft / steht, seit wann | Werkzeuge, letzte Fehler, Antwortzeit |
| **Werkraum** | läuft / steht, Aufträge offen | laufender Auftrag, letzte Werkstücke |
| **Weitere Dienste** | „8 von 8 laufen“ | Liste: Objekte, Archiv, Finanz-Dienst, Vaykor, Orbitum, n8n, Vaultwarden … je mit Status |
| **Sicherung** | zuletzt gesichert vor … | letzte Läufe, Größe, ob der PC erreichbar war |
| **Sicherheit** | aus dem Wächter: Türsteher, Sperren | gesperrte Adressen, auffällige Zugriffe (Wächter-Daten) |
| **Vaykor** | Spieler online | Serverzustand, Spieler |
| **Telefon** | (sobald gebaut) Anrufe heute | letzte Anrufe mit Notiz |

Lieber wenige Kacheln, die stimmen, als viele halbe. Weitere nur auf Zuruf.

## Wie es technisch zusammenhängt

**Sarvis läuft im Container ohne Docker-Socket — und das bleibt so** (Socket = root auf dem
Server, siehe `sarvis/werkzeuge/system.py`). Deshalb **liest das Dashboard nur Dateien**, die
Sammler auf dem Host schreiben:

- `/srv/data/waechter/zustand.json` (Ampel, Tools, Türsteher) — gibt es schon
- `/srv/data/sarvis/inventar/inventar.json` (Dienste, Container, Ports) — gibt es schon
- **neu:** ein kleiner Host-Sammler (Cron, ohne sudo) schreibt Auslastung, GPU/Ollama,
  Sicherungsstand, Vaykor-Spieler in eine Datei; kurzer Takt (≈ 1 min) für die Kurzwerte,
  Verlauf 24 h für die Detailansicht.

Nach außen ändert sich nichts: steckt hinter dem bestehenden Sarvis-Login, kein neuer Port,
keine neue Domain. Nur lesend — das Dashboard kann nichts kaputt machen.

**Steuern (später, nur falls gewünscht):** höchstens „Sicherung jetzt“ und ein Neustart für
Vaykor/Werkraum/Objekte mit Klartext-Rückfrage — über einen Host-Dienst mit fester Aktionsliste.
Wird erst gebaut, wenn Sascha es wirklich vermisst.

## Stufen

1. **Ampel + Kacheln mit Kurzwerten** aus den vorhandenen Daten (Wächter, Inventar).
   Erfolg: Sascha tippt in der App drauf und sieht auf einen Blick, ob alles läuft.
2. **Host-Sammler** für Auslastung, GPU, Sicherung, Vaykor → Kacheln vollständig.
3. **Detailansichten** je Kachel, mit 24-h-Verlauf.
4. **Sarvis liest vor** („Wie geht's dem Server?“) aus denselben Daten.
5. **Hinweis aufs Handy**, wenn die Ampel rot wird (Web Push gibt es schon).

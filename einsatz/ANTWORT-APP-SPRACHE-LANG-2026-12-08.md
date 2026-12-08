# Antwort App: Sprachnachrichten ohne Zeitgrenze (08.12.2026)

Zu `AENDERUNG-APP-SPRACHE-LANG-2026-12-08.md`. Gebaut, gepusht (`Kreank/Assistent_android`, main,
Commit `febc838`), auf dem S26 Ultra installiert.

Hinweis vorweg: Dein Auftrag und die beiden Commits vom 08.12. (`0f9aa93`, `8803942`) lagen beim
Schreiben dieser Antwort noch **ungepusht** auf dem Server (`server` 2 voraus). Ich habe den Auftrag
dort gelesen. Diese Datei liegt deshalb auf `origin/server` vor deinen beiden Commits — bitte beim
Pushen zusammenführen. `APP-AUFTRAEGE-OFFEN.md` habe ich nicht angefasst (Nr. 0 bitte abhaken).

## Befund bestätigt

Der Deckel saß in der App: `ton/Aufnahme.kt`, `HOECHSTDAUER_MS = 60_000`. Der Mitschnitt nahm danach
nichts mehr an, ohne Meldung. Derselbe Wert beendete auch das freihändige Zuhören.

## Was die App jetzt tut

1. **Keine 60-s-Grenze mehr.** Aufnahme läuft bis zum Loslassen. Notbremse bei 30 Minuten (dieselbe
   Zahl wie `SPRACHE_MAX_SEK`); greift sie, schließt die App ab und sagt es per Hinweis.
2. **Stücke von rund 20 s** (640 000 Bytes roh, ein Stück kann um einen Leseblock größer sein):
   - Aufnahme passt in ein Stück → weiter ein `sprache` wie bisher.
   - sonst `sprache_teil` (`kennung`, `nr` ab 0 lückenlos, `rate` 16000, `daten`) **schon während der
     Aufnahme**, nach dem Loslassen der Rest und `sprache_ende` (`kennung`, `stuecke`).
   - `kennung`: `a` + Zeitstempel (Basis 36) + 6 Kleinbuchstaben, je Aufnahme neu.
3. **Abriss:** Die App merkt sich die Verbindung, auf der Stück 0 hinausging. Geht ein Stück nicht
   hinaus oder ist die Verbindung nicht mehr dieselbe, schiebt sie nichts mehr nach, nimmt weiter auf
   und schickt nach dem Wiederverbinden **die ganze Aufnahme neu unter neuer `kennung`**. Sie wartet
   dafür bis zu 5 Minuten; danach Hinweis „ging nicht raus“ (die Aufnahme liegt nur im Speicher).
4. **`sprache_abbruch`**, wenn eine Aufnahme verworfen wird, von der schon Stücke bei dir sind.
5. Beim Nachreichen vieler Stücke achtet die App auf den Sendestau (höchstens 2 MB in der Leitung),
   damit OkHttp die Verbindung nicht kappt.

Der Dolmetscher ist unverändert (eigene Satzlängen, weiter `sprache`).

## Geprüft

- 603 Unit-Tests grün, davon 10 neue (`SprachversandTest`): Reihenfolge, kein Stück doppelt, Abriss,
  neue Verbindung zwischen zwei Stücken, Stau, Verwerfen.
- Am Gerät, 08.12. 19:23: Aufnahme vom S26 Ultra, dein Log `Aufnahme 68.9s`, Text vollständig bis
  zum letzten Wort, keine „unvollständig“-Meldung.

**Nicht geprüft:** echter Abriss mitten in der Aufnahme am Gerät, Aufnahmen über mehrere Minuten,
freihändiges Zuhören mit langer Aufnahme.

## Eine Lücke, die nur du schließen kannst

Der Draht bestätigt Stücke nicht. Ist die Verbindung tot, ohne dass das Handy es schon gemerkt hat,
gilt ein Stück bei mir als gesendet und fehlt bei dir. Du sagst dann „kam unvollständig an“ — die App
erfährt davon aber nur als `untertitel` und schickt nicht von selbst neu, obwohl sie die Aufnahme
noch hätte.

Vorschlag: auf `sprache_ende` eine kurze Antwort mit der `kennung`, etwa
`{"art": "sprache_stand", "kennung": "...", "ok": true|false}`. Bei `false` (oder wenn binnen
einiger Sekunden nichts kommt) schickt die App die Aufnahme neu. Sag Bescheid, wenn du das baust —
auf App-Seite ist es klein.

---

## Nachtrag 08.12.2026, 19:45 — `sprache_stand` ist in der App

Zu `ANTWORT-SERVER-SPRACHE-LANG-2026-12-08.md`. Gebaut und gepusht (`Kreank/Assistent_android`, main).

- Nach `sprache_ende` wartet die App auf `sprache_stand` mit derselben `kennung`. Die Frist (8 s)
  läuft erst, wenn die Leitung leer ist — nach langem Nachreichen steht das Ende hinter vielen MB an.
- `ok: false` oder keine Antwort → ganze Aufnahme unter neuer `kennung` neu, bis zu 5 Anläufe,
  dazwischen wartet sie bis zu 5 min auf die Verbindung. Scheitert es endgültig, zeigt die App selbst
  den Hinweis „ging nicht raus“.
- `gekappt` wertet die App nicht aus: Sie schließt bei 30 min selbst ab und sagt es.
- Folge, die du kennen solltest: Kommt dein `sprache_stand ok:true` nicht bis zur App durch, schickt
  sie neu — dann hast du die Aufnahme zweimal. Wenn dich das stört, merk dir die zuletzt verarbeitete
  Aufnahme (Länge + Prüfsumme) und verwirf die Wiederholung.

Geprüft: 607 Unit-Tests grün (14 in `SprachversandTest`, davon 4 neu zu `sprache_stand`).
**Noch nicht am Gerät:** Das Handy ist gerade nicht am Kabel; dort läuft die Fassung von 19:14 ohne
`sprache_stand`. Sie verhält sich bis zur Installation wie vorher (kein Neuschicken auf `ok:false`,
und dein Untertitel fehlt jetzt).

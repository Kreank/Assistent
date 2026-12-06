# Änderung Server → App: Live-Dolmetscher – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 20:34.**

**Stand: Server gebaut und getestet (Branch `etappe-dolmetscher`), noch NICHT live.** Sobald der
Server eingespielt ist, kommt hier ein Nachtrag. Fahrplan: Etappe 9 in
`FAHRPLAN-FUNKTIONEN-2026-12-06.md`. Server-Teil: `sarvis/dolmetscher.py` (Kern),
`sarvis/werkzeuge/dolmetscher.py` (Werkzeug), Prüfung `einsatz/dolmetscher_pruefen.py`.

## Worum es geht

Sascha sagt „Dolmetsch mal Englisch“ (oder Polnisch, Türkisch, Russisch, Arabisch). Das Handy
liegt zwischen ihm und seinem Gegenüber. Sarvis hört zu, erkennt bei jedem Satz, welche der
beiden Sprachen gesprochen wurde, und übersetzt in die andere – **gesprochen und als Text**.
Zwischen den Sätzen braucht es kein Weckwort. Beendet wird mit „Dolmetscher aus“ / „danke,
fertig“ (auch in der Fremdsprache, z. B. „stop translating“), mit dem Knopf, oder nach
3 Minuten ohne einen Satz.

Die App macht daraus eine **Dolmetsch-Ansicht mit geteiltem Bildschirm**: Die obere Hälfte steht
auf dem Kopf und gehört dem Gegenüber, die untere gehört Sascha.

Was der Server macht und die App **nicht** machen muss: Spracherkennung (Whisper, auf das Paar
beschränkt), Übersetzung, Stimme (Deutsch: Sarvis' eigene; die anderen Sprachen: lokale
Piper-Stimmen), Endbefehl erkennen, Stille-Grenze, Verlaufseintrag.

Sprachen und Stimmen:

| Kürzel | Sprache | Stimme (Server) |
|---|---|---|
| `de` | Deutsch (Saschas Seite, immer) | Sarvis' eigene |
| `en` | Englisch | ja |
| `pl` | Polnisch | ja |
| `tr` | Türkisch | ja |
| `ru` | Russisch | ja |
| `ar` | Arabisch (**rechts nach links**) | ja |

Fehlt am Server für eine Sprache die Stimme, meldet er `stimme: false` – dann kommt nur Text,
kein Ton. Die App zeigt das in der Hälfte an („nur Text“).

## Berechtigungen

**Keine neue.** Das Mikrofon hat die App schon. Es gelten die gewohnten Regeln: kein Dialog, wenn
der Schalter aus ist.

## Einstellungen → „Dolmetscher“

| Schalter | Vorgabe | Wirkung |
|---|---|---|
| Dolmetscher | an | aus → die App meldet `kann_dolmetscher` **nicht**; startet Sarvis ihn trotzdem (z. B. vom PC aus), zeigt die App die Ansicht nicht und antwortet auf `dolmetscher` an mit `{"art":"dolmetscher","tun":"aus"}` |
| Lautsprecher laut | an | im Modus Medienlautstärke auf mindestens 80 %, danach zurück auf den alten Wert |
| Bildschirm anlassen | an | `FLAG_KEEP_SCREEN_ON`, solange die Ansicht offen ist |

## Anmeldung am Draht

In `kann` zusätzlich:

```json
{ "schluessel": "…", "kann": ["…", "kann_dolmetscher"] }
```

## Nachrichten Server → App

### `dolmetscher` – der Zustand

```json
{ "art": "dolmetscher", "zustand": "an",
  "paar": ["de", "en"],
  "namen": { "de": "Deutsch", "en": "English" },
  "namen_deutsch": { "de": "Deutsch", "en": "Englisch" },
  "stimme": { "de": true, "en": true },
  "rtl": { "de": false, "en": false },
  "hinweis": { "de": "Der Dolmetscher läuft. Sprich einfach, ich übersetze. Beenden mit „Dolmetscher aus“.",
               "en": "Hello. I am Sarvis, and I will interpret. Please speak English, I will translate into German." },
  "seit": 1765046400, "saetze": 0, "stille_s": 180 }
```

- `zustand: "an"` → Dolmetsch-Ansicht **sofort öffnen**, egal auf welchem Bildschirm die App
  gerade ist (sie ist im Vordergrund, weil Sascha gerade mit ihr gesprochen hat). Kommt die
  Nachricht im Hintergrund: Mitteilung „Dolmetscher läuft – tippen zum Öffnen“.
- `namen[x]` ist der Name **in der eigenen Sprache** (für die Kopfzeile jeder Hälfte),
  `hinweis[x]` steht als erster Text in der jeweiligen Hälfte, bis der erste Satz kommt. Den
  fremdsprachigen Gruß spricht der Server auch.
- `rtl[x]: true` → diese Hälfte rechts nach links setzen (`layoutDirection = RTL`, Text
  `textDirection = RTL`).
- Verbindet sich die App neu, während der Modus läuft, schickt der Server diese Nachricht noch
  einmal (mit aktuellem `saetze`).

```json
{ "art": "dolmetscher", "zustand": "aus", "grund": "befehl", "saetze": 12 }
```

`grund`: `befehl` (gesagt), `knopf`, `werkzeug` (Sarvis hat ihn beendet), `stille` (3 Minuten
nichts), `wechsel` (andere Sprache gestartet – gleich danach kommt ein neues `an`). Die App
schließt die Ansicht, stellt Lautstärke und Bildschirm zurück und zeigt kurz „Dolmetscher
beendet – 12 Sätze“. Ein `aus` mit Feld `fehler` (statt `grund`) ist die Antwort auf einen
Start aus der App, der nicht ging (Text in Klartext, so anzeigen).

### `dolmetscher_satz` – ein Satz, in zwei Stufen

```json
{ "art": "dolmetscher_satz", "nummer": 3, "stufe": "erkannt",
  "von": "en", "nach": "de", "richtung": "fremd_zu_de",
  "original": "Yes, he lives on the second floor." }
```

```json
{ "art": "dolmetscher_satz", "nummer": 3, "stufe": "uebersetzt",
  "von": "en", "nach": "de", "richtung": "fremd_zu_de",
  "original": "Yes, he lives on the second floor.",
  "uebersetzung": "Ja, er wohnt im zweiten Stock.", "ton": true }
```

```json
{ "art": "dolmetscher_satz", "nummer": 4, "stufe": "fehler", "von": "de", "nach": "en",
  "richtung": "de_zu_fremd", "original": "…",
  "fehler": "Keine Übersetzung bekommen – bitte nochmal sagen." }
```

- `erkannt` kommt sofort nach der Spracherkennung (rund 0,4 s): Original zeigen, darunter
  „…“, in der Hälfte **des Sprechers**.
- `uebersetzt` ersetzt denselben Satz (gleiche `nummer`). Die **Übersetzung groß** in der Hälfte
  des **Zuhörers** (bei `nach: "de"` unten bei Sascha, sonst oben beim Gegenüber), das Original
  klein in der Hälfte des Sprechers.
- `ton: false` → kein Ton kommt für diesen Satz, nur Text.
- `fehler` → Satz in der Sprecher-Hälfte mit dem Fehlertext markieren (der Text ist Deutsch;
  in der Gegenüber-Hälfte reicht ein Symbol ⟳).
- Es gibt keine Nummerlücken außer bei verworfenen Echos (dann kommt gar keine Nachricht).

### Ton

Ganz normal über `ton` / `ton_stopp` mit `runde` (DRAHT.md „Ton abspielen“). Zwei Abweichungen
im Dolmetsch-Modus:

1. **Lautsprecher, nicht Hörer.** Ausgabe über den Lautsprecher (`AudioAttributes.USAGE_MEDIA`,
   kein Kommunikationsmodus), laut (siehe Schalter).
2. **Regel 3 aus DRAHT.md gilt hier NICHT** („wer selbst zu reden anfängt → Ton sofort
   stoppen“). Im Modus hört das Mikrofon den eigenen Ton – würde die App dann stoppen, bräche
   jede Übersetzung nach einer Silbe ab. Stattdessen: **Halbduplex** (unten).

`rate` immer aus dem Feld lesen: Deutsch 24000 (Pocket), die anderen Sprachen 22050 (Piper).

## Nachrichten App → Server

### Sprache: Mikrofon offen, Satz für Satz

Solange die Ansicht offen ist, ist das **Mikrofon offen**, ohne Weckwort und ohne Taste:

- Lokale Sprach-Erkennung (VAD, wie schon fürs Weckwort am Gerät) schneidet Sätze: Ende nach
  **0,8 s Stille**, höchstens 25 s je Satz (dann schneiden und weiter), kürzer als 0,4 s
  verwerfen. 300 ms Vorlauf aus dem Ringpuffer mitschicken.
- Jeder Satz geht als gewohnte **`sprache`**-Nachricht (16 kHz, mono, int16, base64). Der Server
  weiß selbst, dass der Modus läuft – kein Zusatzfeld nötig.
- **Halbduplex:** Während `ton` spielt **und 300 ms danach** nimmt die App nichts auf (Puffer
  verwerfen). Sonst hört Sarvis seine eigene Übersetzung und übersetzt sie zurück. Der Server
  hat zusätzlich einen Echo-Filter, aber der greift erst nach Whisper.
- Echo-Unterdrückung **an** (`AcousticEchoCanceler`), Verstärkungsautomatik **aus** – wie
  immer.
- Wer statt dessen den Dauerstrom (`strom`) schickt, geht auch: Der Server schneidet dann selbst
  und hält ihn während des Tons per `horchen` an. Für die App ist der Weg über `sprache` besser
  (kein Datenstrom in Pausen).

### `dolmetscher` – Knopf, Start, Tippen

```json
{ "art": "dolmetscher", "tun": "aus" }
{ "art": "dolmetscher", "tun": "an", "sprache": "pl" }
{ "art": "dolmetscher", "tun": "text", "sprache": "en", "text": "Where is the station?" }
```

- **`aus`** – der Beenden-Knopf. Der Server stoppt sofort den Ton (`ton_stopp`) und schickt
  `zustand: "aus"`.
- **`an`** – optional ein Start aus der App (Menüpunkt „Dolmetscher“ mit Sprachauswahl
  `en`/`pl`/`tr`/`ru`/`ar`). Antwort: `dolmetscher` an, oder `aus` mit `fehler`.
- **`text`** – je Hälfte ein kleines Tastatur-Symbol: Wer nicht sprechen will (laut, leise,
  undeutlich), tippt. `sprache` = die Sprache der Hälfte. Wird übersetzt und gesprochen wie ein
  gesagter Satz. (Eine gewöhnliche getippte Zeile `zuruf` während des Modus gilt als Saschas
  Seite, also Deutsch.)

## Die Ansicht

```
┌──────────────────────────────┐
│  (auf dem Kopf, 180° gedreht) │  ← Gegenüber
│  English · 🔊                  │
│  Übersetzung GROSS             │
│  sein Original klein           │
├──────[  ■ Beenden / End  ]────┤  ← Knopf in der Mitte, groß, rot
│  Deutsch · 🔊                  │  ← Sascha
│  Übersetzung GROSS             │
│  sein Original klein           │
└──────────────────────────────┘
```

- Obere Hälfte mit `rotation = 180f` (ganzes Layout, nicht nur der Text). Der Knopf in der Mitte
  ist von beiden Seiten lesbar beschriftet: „Beenden“ unten, `namen` der Fremdsprache + „End“
  bzw. ein Stopp-Symbol oben – das Gegenüber darf ihn auch drücken.
- Jede Hälfte zeigt die letzten Sätze als kurze Liste (neuester groß, ältere klein und blasser,
  automatisch scrollen). Kein Speichern: Schließt die Ansicht, ist der Text weg. **Nichts davon
  in den Gesprächsverlauf, nichts in Mitteilungen, nichts in den App-Speicher** – es ist ein
  Gespräch Dritter. (Der Server schreibt am Ende selbst einen Eintrag ohne Inhalt in den Verlauf:
  „Dolmetscher, Deutsch–Englisch, 12 Sätze“.)
- Pegelanzeige je Hälfte (wer gerade spricht, ist erst nach `erkannt` bekannt – bis dahin ein
  gemeinsamer Ring in der Mitte), „hört zu“ / „übersetzt …“ / „spricht“ als Zustand.
- Schrift groß (mind. 28 sp für die Übersetzung), hoher Kontrast, Glas-Look wie sonst.
- Arabisch: `rtl` beachten, Schrift mit arabischen Glyphen (Noto Naskh Arabic). Der Server
  schickt Arabisch **mit Vokalzeichen**; normal darstellen.

## Fehlerfälle

| Fall | Was die App tut |
|---|---|
| Verbindung weg | Ansicht bleibt offen, Banner „Verbindung weg – Dolmetscher wartet“, Mikrofon pausiert. Nach dem Neuverbinden schickt der Server `dolmetscher` an erneut (läuft er noch) – Banner weg. Kam stattdessen nichts innerhalb von 5 s: Ansicht schließen. |
| `zustand: "aus"` kommt | Ansicht schließen, Lautstärke/Bildschirm zurück |
| `dolmetscher_satz` mit `stufe: "fehler"` | wie oben; Mikrofon bleibt offen |
| `ton: false` | nur Text, Hinweis „nur Text“ in der Kopfzeile der Hälfte |
| Schalter „Dolmetscher“ aus | `kann_dolmetscher` nicht melden; auf `zustand: "an"` mit `tun: "aus"` antworten |
| Anruf kommt rein | Mikrofon pausieren, nach dem Anruf weiter (der Server beendet nach 3 Minuten Stille selbst) |

## Offline

Der Dolmetscher braucht den Server (Whisper, Übersetzung, Stimmen). Ohne Netz sagt die App bei
„Dolmetsch mal …“ in der Android-Stimme: „Dafür brauche ich gerade das Netz.“ Kein Ersatz auf
dem Gerät (ML Kit Translate wäre möglich, ist aber ausdrücklich nicht Teil dieses Auftrags).

## Gemessen am Server (06.12.2026, synthetische Sätze, simuliertes Handy)

Zeit vom Abschicken der Aufnahme bis zum ersten Ton am simulierten Handy
(`einsatz/dolmetscher_pruefen.py`, 58/58 grün; Testsätze von den eigenen Piper-Stimmen gesprochen):

| Richtung | erster Ton | davon Whisper | davon Übersetzung |
|---|---|---|---|
| de → en | 1,43–2,96 s | 0,36–1,81 s | 0,98–1,06 s |
| en → de | 2,02–2,99 s | 0,35–0,37 s | 1,06–2,00 s |
| pl/tr/ru/ar → de | 2,02–2,12 s (einmal 5,9 s) | 0,37–0,88 s | 1,05–1,28 s |
| de → pl/tr/ru/ar | 2,30–3,59 s | 0,36–0,39 s | 1,80–3,14 s |

Ziel war unter 3 s; die Ausreißer fielen in eine Zeit, in der parallel andere Prüfungen
Karte und Prozessor belegten. Übersetzung: Claude Sonnet mit offener Sitzung (Haiku war
schneller, übersetzte aber eine türkische Frage nicht, sondern beantwortete sie).

## Prüfen (am echten Gerät)

1. „Hey Sarvis, dolmetsch mal Englisch“ → Sarvis bestätigt auf Deutsch, die Ansicht geht auf,
   oben auf dem Kopf steht der englische Gruß und wird gesprochen.
2. Deutsch sprechen → unten erscheint das Original, oben die englische Übersetzung groß, sie
   wird laut gesprochen. Danach Englisch sprechen → umgekehrt.
3. Während der Ton läuft, nichts sagen: kein Satz wird zurückübersetzt (Halbduplex greift).
4. Tastatur-Symbol oben, englischen Satz tippen → wird auf Deutsch gesprochen.
5. „Danke, fertig“ → Ansicht schließt, Lautstärke wie vorher, im Verlauf steht nur „Dolmetscher,
   Deutsch–Englisch, N Sätze“.
6. Dasselbe mit „Dolmetsch mal Arabisch“ → obere Hälfte rechts nach links.
7. Beenden-Knopf mitten in einer Übersetzung → Ton bricht sofort ab, Ansicht zu.
8. 3 Minuten nichts sagen → Sarvis sagt „Dolmetscher aus – drei Minuten war Ruhe.“
9. WLAN kurz aus und wieder an während des Modus → Ansicht bleibt, läuft weiter.

Antwort bitte wie gewohnt als `ANTWORT-APP-DOLMETSCHER-2026-12-06.md`.

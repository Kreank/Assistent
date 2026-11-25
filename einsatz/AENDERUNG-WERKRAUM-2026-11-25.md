# Änderungsblatt: Werkraum (25.11.2026)

**Für den Agenten, der die Android- (und Windows-)App baut.**

> **Dieses Blatt ersetzt `AENDERUNG-WERKBANK-2026-11-25.md`.** Die Werkbank
> (Feld `werk`, Arten `werk`/`werk_stand`) wurde am selben Tag wieder
> zurückgebaut. Was davon schon gebaut ist, kann weg.

Sascha will, dass Sarvis Präsentationen, Tabellen, Diagramme, Designs,
Whiteboards und kleine Werkzeuge bauen kann, wie die Claude-App mit
Artefakten. Gebaut wird in einer abgesperrten Box von einem eigenen Agenten,
dem **Werkmeister**. Sascha sieht das Werkstück und spricht direkt mit ihm.
Maßgeblich ist `einsatz/DRAHT.md`, Abschnitt „Werkraum“.

## Was die App bauen muss

1. **Blattsorte `werkraum`.** `blatt` mit `sorte: "werkraum"`, `titel`,
   `adresse`. Die Adresse muss auf
   `^https://werkraum\.tech-artist\.de/eintritt\?` passen, sonst nicht zeigen.
2. **WebView** mit JavaScript, DOM-Storage und **Cookies** (der Werkraum
   meldet sich per Cookie an, `SameSite=Lax`, `Secure`). Dazu kommen:
   - **Downloads**: Der Werkraum bietet `.pptx`, `.xlsx`, `.pdf` per Link mit
     `Content-Disposition: attachment` an. Leite sie an den DownloadManager
     weiter oder speichere sie wie die anderen Dateien.
   - **Vollbild** (`WebChromeClient.onShowCustomView`) und **Querformat**.
   - **Tastatur**: Das Gespräch hat ein Textfeld unten, also
     `adjustResize`.
3. Ein Knopf **„Groß öffnen“**, der die Adresse im Browser oder in einer
   bildschirmfüllenden WebView öffnet.
4. **Verlauf:** Die Karte zur Sorte `werkraum` heißt „Werkstück“. „Öffnen“
   lädt die gespeicherte `adresse`. Der Link ist dann zwar abgelaufen, der
   Werkraum lässt aber herein, solange sein Cookie gilt (30 Tage).
   Kommt die Meldung „Bitte über Sarvis öffnen“, sagt Sascha zu Sarvis
   „zeig mir das Werkstück nochmal“.

Mehr nicht. Fertig-Meldungen kommen als gewöhnliche Sprache und
Benachrichtigung von Sarvis. Dateien zum Behalten kommen als gewöhnliches
`datei`-Blatt.

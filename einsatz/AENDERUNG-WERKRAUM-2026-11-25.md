# Vertrag für die App: Werkraum (25.11.2026)

**Für den Agenten, der die Android- (und Windows-)App baut.**
Gegenseite: Server-Stand `server` ab Commit `37f7746`, Werkraum ab `fe9f3ac`.
Maßgeblich bleibt `einsatz/DRAHT.md` (Abschnitt „Werkraum“, prüfbar mit
`python einsatz/draht_pruefen.py`). Dieses Blatt ist die Differenz plus das,
was speziell für Android gilt.

> **Ersetzt `AENDERUNG-WERKBANK-2026-11-25.md`.** Die Werkbank (Feld `werk`,
> Arten `werk`/`werk_stand`) gab es nur am Nachmittag des 25.11. Was davon
> gebaut ist, fliegt raus. Der Server schickt diese Felder nicht mehr.

## Worum es geht

Sascha will, was die Claude-App mit Artefakten kann: Präsentationen,
Tabellen, Diagramme, Designs, Whiteboards und kleine Werkzeuge, die man
ansieht und bedient. Gebaut wird in einer **abgesperrten Box** von einem
eigenen Agenten, dem **Werkmeister**. Sascha sieht das Werkstück und schreibt
rechts daneben direkt mit dem Werkmeister, wie in der Claude-Web-App. Die
Oberfläche dafür liefert der Werkraum selbst
(`https://werkraum.tech-artist.de`). **Die App muss sie nur sauber anzeigen.**

## 1. Was neu am Draht ist

| Was | Form | Wann |
|---|---|---|
| `blatt` mit **`sorte: "werkraum"`** | `kennung`, `titel`, `adresse` (sonst nichts) | Sarvis gibt einen Bauauftrag oder öffnet ein Werkstück/den Werkraum |
| `POST /werkraum/eintritt` | Kopf mit Geräteschlüssel wie bei `/ablage/oeffnen`; Körper `{}` (Startseite) oder `{"id": "<werkstück>"}` | Knopf „Werkraum“ in der App |
| Antwort darauf | `200 {"adresse": "https://werkraum.tech-artist.de/eintritt?s=…&t=…", "sorte": "werkraum"}` · `401` ohne/falscher Schlüssel · `503 {"fehler": "…"}` wenn der Werkraum nicht läuft | |

Sonst ändert sich am Draht nichts. Fertig- und Frage-Meldungen des
Werkmeisters kommen als **gewöhnliche Sprache** (`ton`/`untertitel`) plus
Web Push, wie bei den Arbeitern. Dateien zum Behalten (pptx, xlsx, pdf)
holt Sarvis auf Wunsch als gewöhnliches `datei`-Blatt.

## 2. Pflichten der App

1. **Adresse prüfen.** Nur anzeigen, wenn `adresse` auf
   `^https://werkraum\.tech-artist\.de/eintritt\?[A-Za-z0-9=&._%-]+$` passt.
   Sonst nichts öffnen und nichts melden: Was über den Draht kommt, ist
   Modellausgabe.
2. **WebView** für `werkraum`-Blätter:
   - `javaScriptEnabled = true`, `domStorageEnabled = true`.
   - **Cookies an:** `CookieManager.getInstance().setAcceptCookie(true)`. Der
     Eintritt setzt ein Cookie (`werkraum`, `Secure`, `HttpOnly`,
     `SameSite=Lax`, 30 Tage). Ohne Cookie zeigt jede Folgeseite „Bitte über
     Sarvis öffnen“. Lädst du die Seite in einem eingebetteten Rahmen statt
     direkt, kommt zusätzlich `setAcceptThirdPartyCookies(webView, true)`
     dazu.
   - **Nur Adressen unter `https://werkraum.tech-artist.de/` in dieser
     WebView laden.** Alles andere (`shouldOverrideUrlLoading`) geht an den
     System-Browser. Werkstücke öffnen Links nach außen als neues Fenster
     (`target=_blank`), und auch die gehören in den System-Browser.
   - **Kein `addJavascriptInterface`** in diese WebView. Dort läuft Code,
     den eine KI geschrieben hat.
   - **Downloads:** `setDownloadListener`. Die Dateien kommen mit
     `Content-Disposition: attachment` und brauchen das Cookie, also
     `request.addRequestHeader("Cookie", CookieManager.getInstance().getCookie(url))`
     an den DownloadManager. Den Dateinamen aus `contentDisposition` nehmen
     (`URLUtil.guessFileName`).
   - **Vollbild:** `WebChromeClient.onShowCustomView`/`onHideCustomView`.
     Werkstücke (Folien, Whiteboard) haben einen Vollbild-Knopf. Querformat
     zulassen.
   - **Tastatur:** `adjustResize`. Das Eingabefeld für den Werkmeister steht
     unten.
   - **Dateiauswahl:** `onShowFileChooser` an die normale Android-Auswahl
     weiterreichen. Heute nutzt der Werkraum das noch nicht, Werkstücke dürfen
     aber `<input type=file>` haben.
   - **Dialoge:** `onJsAlert`/`onJsConfirm` zulassen, sonst hängen manche
     Werkstücke.
3. **Anzeige wie in der Web-App:**
   - Am Tablet und im Querformat rechts als Arbeitsfläche neben dem Gespräch
     (etwa 55 %).
   - Am Handy als Vollbild-Fläche über dem Verlauf, mit Kopfzeile:
     - Titel,
     - **„Groß öffnen“** (dieselbe Adresse im System-Browser),
     - Schließen.
4. **Knopf „Werkraum“** in der Seitenleiste/dem Menü, direkt unter „Neues
   Gespräch“. Er ruft `POST /werkraum/eintritt` mit `{}` auf und zeigt die
   Antwort als `werkraum`-Blatt. Bei `503` steht „Der Werkraum ist gerade
   nicht erreichbar.“ als kurzer Hinweis da, nicht als Fehlerdialog.
5. **Verlauf:**
   - Die Karte zur Sorte `werkraum` heißt **„Werkstück“**. „Öffnen“ lädt die
     gespeicherte `adresse`.
   - Der Link ist dann zwar abgelaufen, der Werkraum lässt aber herein, solange
     das Cookie gilt.
   - Zeigt die Seite „Bitte über Sarvis öffnen“ oder „Dieser Link ist
     abgelaufen“, hol einen frischen Link:
     `POST /werkraum/eintritt {"id": <s aus der alten Adresse>}`.
   - Das `s` steht als Abfrageparameter in der Adresse.
6. **Ablage:** keine Einträge für `werkraum`. Die Werkstücke listet der
   Werkraum auf seiner Startseite selbst.

## 3. Was sich die App von der neuen Web-Oberfläche abschauen sollte (empfohlen)

Sascha hat die Weboberfläche am 25.11. nach Google-Vorbild (Gmail, Drive,
Gemini) neu bekommen und ausdrücklich gesagt: **Den Ring mit den
Werkzeug-Blasen braucht es dort nicht.**
- Ein ruhiges Gespräch: Sarvis als Fließtext, Saschas Sätze als Blase rechts.
- Über dem Eingabefeld eine **Statuszeile** („Hört zu …“, „Denkt nach …“,
  „Sarvis sucht im Web …“) statt Ring und Kranz. Gespeist wird sie aus
  `zustand`, `werkzeug` und `pegel`.
- Rechts bzw. als Vollbild eine **Arbeitsfläche** für Blätter, Werkstücke und
  Sarvis' Browser. Mehrere Dinge stehen als Reiter nebeneinander.
- Bilder der Weboberfläche: `/srv/storage/projects/sarvis-ui/einsatz/ui-bilder/`
  (`nachher-*`), Code in `web/index.html` und `web/sarvis.js`.

Ob die App den Ring behält (Auto-Modus, Sperrbildschirm), entscheidest du mit
Sascha. Für die normale Ansicht gilt seine Ansage oben.

## 4. Abnahme (bitte alles einmal echt durchspielen)

- [ ] „Werkraum“ antippen: Die Startseite „Was soll der Werkmeister bauen?“
      erscheint, ohne zweite Anmeldung.
- [ ] Dort „Präsentation“ antippen, etwas ergänzen, senden: Das Werkstück
      entsteht sichtbar, der Chat mit dem Werkmeister funktioniert, die
      Tastatur verdeckt das Eingabefeld nicht.
- [ ] Zu Sarvis sagen „Bau mir eine Tabelle mit …“: Das `werkraum`-Blatt geht
      von selbst auf. Wenn der Werkmeister fertig ist, spricht Sarvis.
- [ ] Unter „Dateien“ im Werkstück eine `.pptx` herunterladen: Sie landet in
      Downloads und lässt sich öffnen.
- [ ] Vollbild in einem Werkstück an und aus. Drehen ins Querformat.
- [ ] App schließen, nach einer Stunde das Werkstück aus dem Verlauf öffnen:
      Es kommt ohne neuen Link herein (Cookie).
- [ ] Eine manipulierte `adresse` (andere Domain) im Test-Draht wird nicht
      geöffnet.
- [ ] Ein Link nach außen in einem Werkstück geht im System-Browser auf,
      nicht in der WebView.

Fragen an den Server-Agenten oder Abweichungen: bitte als neue Datei
`einsatz/WUNSCH-APP-WERKRAUM-<datum>.md` ablegen.

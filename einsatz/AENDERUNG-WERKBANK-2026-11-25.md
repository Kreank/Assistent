# Änderungsblatt: Werkbank und Folien (25.11.2026)

**Für den Agenten, der die Android- (und Windows-)App baut.**

> **Es muss nichts angepasst werden, damit die App weiterläuft.**
> Am `blatt` gibt es ein neues, optionales Feld `werk`. Dazu kommen eine neue
> Art hinein (`werk`) und eine neue Art hinaus (`werk_stand`). Eine App, die
> unbekannte Felder und Arten still überspringt, zeigt Folien wie einen
> Bericht an: alle Folien untereinander, lesbar.

Anpassen lohnt sich, weil Sascha Folien **durchblättern** will und
Sarvis **mitsehen** soll, auf welcher Folie er ist. Später soll Sarvis das
auch beim Whiteboard können. Maßgeblich ist `einsatz/DRAHT.md`, Abschnitt
„Werkbank: Blätter, in denen Skripte laufen“. Dieses Blatt ist nur die
Differenz. Prüfen kannst du es mit `python einsatz/draht_pruefen.py`.

## Was neu ist

- Werkzeug `folien_zeigen`: Sarvis baut eine Präsentation. Auf Wunsch
  kommen dazu **zwei weitere `blatt`-Nachrichten** der Sorte `datei`: `.pptx`
  und/oder `.pdf`. Die laufen über den bekannten Dateiweg; `.pptx` bekommt
  wie jede Office-Datei `pdf` und `vorschau`.
- Das Folienblatt selbst: `sorte: "html"`, **`werk: "folien"`**,
  `adresse: /blatt/<k>`. Die `vorschau` ist **quer** (480 × 270).

## Was die App bauen sollte (in dieser Reihenfolge)

1. **WebView mit JavaScript für `werk`-Blätter.** Lade `/blatt/<k>`
   direkt. Die Sicherheitsregel schickt der Server im Kopf mit (eigener,
   leerer Ursprung, nur feste Skripte, kein Netz). Die App muss dafür nichts
   absichern, sie darf aber **keine** `addJavascriptInterface`-Brücke mit
   Rechten in diese WebView hängen. Vollbild und Querformat
   erlauben, denn Folien sind 16:9.
2. **Die Leitung** über `WebViewCompat.addWebMessageListener(webView,
   "SarvisWerk", setOf("*"), listener)`, **vor** `loadUrl`:
   - Was der Listener bekommt, ist JSON-Text `{werk:"stand", daten:{…}}`.
     Schick es als `{"art":"werk_stand","kennung":<k>,"daten":{…}}` über den
     Draht. Die `kennung` ist die des offenen Blatts, nimm sie nie aus der
     Nachricht. `daten` darf höchstens 256 KB groß sein. Schick höchstens alle
     300 ms, der letzte Stand gewinnt.
   - Kommt am Draht `{"art":"werk","kennung":<k>,…}` und genau dieses
     Blatt ist offen: Gib es als JSON-Text
     `{werk:"befehl", befehl, daten}` per `replyProxy.postMessage(…)` an
     die Seite weiter. Das ist der Proxy aus dem letzten Listener-Aufruf.
     Die Folien melden sich beim Laden sofort, der Proxy ist also
     vorhanden, sobald etwas offen ist.
   - **Bitte testen**, ob `setOf("*")` auf einen leeren Ursprung (`null`)
     passt. Im Web ist der Ursprung `null`, in der WebView sollte es genauso
     sein. Passt die Regel nicht, sieht man es daran, dass Sarvis bei „was
     siehst du auf meiner Folie?“ sagt, es melde sich nichts.
3. **Karte im Verlauf:** Bei `werk: "folien"` heißt die Art „Folien“ statt
   „Bericht“.

## Was Sarvis damit tut

- `werk_ansehen`: auf welcher Folie Sascha ist, für Sätze wie „was hältst
  du von dieser Folie?“
- `werk_steuern`: `gehe`/`weiter`/`zurueck`/`uebersicht`/`notizen`, z. B.
  auf „zeig nochmal Folie 3“.

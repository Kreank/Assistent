# Änderung Server → App: Knopf „Im Werkraum weiterbauen“ – 06.12.2026

**Stand: Server LIVE** (Sarvis neu gestartet 06.12., 19:17). Bitte nativ nachziehen.

## Worum es geht

Ein Bericht (Blatt-Sorte `html`, gebaut von `seite_zeigen`) ist die schnelle Antwort zum
Ansehen. Hat er ein Diagramm oder eine Tabelle, soll Sascha mit einem Tipp daraus ein
bearbeitbares Werkstück im Werkraum machen können. Sascha hat das am 06.12. so gewünscht.

## Draht

Die `blatt`-Nachricht eines solchen Berichts trägt zusätzlich `"weiterbauen": true`.
Das Feld steht neben `mime`, `vorschau` und `bytes`, also bei den Begleitfeldern. Auch
`POST /ablage/oeffnen` liefert es mit, wenn der Bericht aus der Ablage geöffnet wird. Fehlt
es oder ist es `false`, gibt es keinen Knopf. Alte Berichte haben es nicht.

## Knopf

Unter bzw. in der Kopfleiste des Berichts: **„Im Werkraum weiterbauen“**. Er ist zweitrangig
neben „Herunterladen“, also mit Kontur statt gefüllt.

Ein Tipp schickt:

```
POST /blatt/weiterbauen
X-Sarvis-Schluessel: <Geräteschlüssel>
{"schluessel": "<kennung des Blatts>"}
```

Mögliche Antworten:

| Antwort | Bedeutung | Was die App tut |
|---|---|---|
| `200 {"gut": true, "text": "Der Werkmeister baut „…“ …"}` | Der Werkmeister hat übernommen. Das Werkstück kommt kurz danach als eigenes Blatt (`sorte: werkraum`); fertig meldet sich Sarvis wie bei jedem Auftrag. | Knopf auf „Werkmeister baut“, nicht mehr tippbar |
| `404 {"fehler": "…"}` | Zu diesem Bericht gibt es keine Zahlen mehr, weil er zu alt ist. | `fehler` als Hinweis zeigen, Knopf wieder freigeben |
| `502 {"fehler": "…"}` | Der Werkraum antwortet nicht. | `fehler` als Hinweis zeigen, Knopf wieder freigeben |
| `401` | wie überall | wie überall |

Während der Anfrage zeigt der Knopf „Geht an den Werkmeister …“ und ist gesperrt. Die
Anfrage dauert bis zu einigen Sekunden.

## Sprache

Ohne App-Änderung funktioniert schon: „Bau das im Werkraum weiter“, „Mach mir das
bearbeitbar“. Sarvis nimmt dann den letzten Bericht (Werkzeug `im_werkraum_weiterbauen`).

## Weboberfläche

Ist schon so gebaut (`web/sarvis.js`, `weiterbauen()`). Bitte daran angleichen, was Text und
Verhalten angeht.

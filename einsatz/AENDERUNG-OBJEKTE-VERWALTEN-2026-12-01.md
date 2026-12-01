# Auftrag App: Objekte und Räume verwalten (01.12.2026)

**Server ist fertig und live** (Dienst objekte 868fc7b, Prüfstand `pruef/verwaltung_test.py`
grün). Baut auf `AENDERUNG-OBJEKTE-HAUS-2026-11-30.md` und
`AENDERUNG-OBJEKTE-HAUSTECHNIK-2026-11-30.md` auf.

## Worum es geht
Sascha: „Alles, was ein User standardmäßig von einer App erwartet.“ Bisher konnte man Objekte
und Räume nur anlegen. Jetzt kommen Umbenennen, Löschen, Lösen und ein Papierkorb dazu.

**Gelöscht wird nie endgültig.** Alles kommt erst in den Papierkorb. Dort bleibt es 30 Tage
und lässt sich wiederherstellen, danach räumt der Server es selbst weg. Wird ein **Objekt**
gelöscht, bleiben seine Räume erhalten und erscheinen unter `lose_raeume`.

## Was die App zeigen soll (übliches App-Verhalten)

**Objektliste / Objektansicht**, je Objekt ein Menü (⋮ oder langes Drücken):
- **Umbenennen** (Textfeld, vorbelegt)
- **Löschen**, mit Bestätigung: „„<Name>“ löschen? Die Räume darin bleiben erhalten. Du kannst
  es 30 Tage lang aus dem Papierkorb zurückholen.“

**Geschosse und Wohnungen** in der Objektansicht, je Eintrag ein Menü:
- **Umbenennen**
- **Löschen**, mit Bestätigung. Geschoss: „Die Räume darin werden lose (bleiben erhalten).“
  Wohnung: „Die Räume bleiben im Geschoss, nur ohne Wohnung.“

**Räume**, im Objekt und unter „lose Räume“, je Raum ein Menü:
- **Öffnen / Möbel / Haustechnik** über `einrichten_url` / `technik_url`. Lose Räume liefern
  diese URLs jetzt auch.
- **Umbenennen**. Der neue Name gilt in Zeichnung, PDF und Geschossplan. Der Server rechnet
  dafür neu, das dauert ein paar Sekunden.
- **Einem Objekt zuordnen / umhängen**. Das gibt es schon: `POST /objekte/<id>/raum`.
- **Aus dem Objekt nehmen** (nur bei Räumen in einem Objekt). Der Raum bleibt erhalten und wird lose.
- **Löschen**, mit Bestätigung, 30 Tage im Papierkorb.

**Türen** in der Raumliste eines Objekts: Bei verbundenen Türen steht jetzt `verbunden_mit`
(Kennung des Raums auf der anderen Seite). Anzeige z. B. „Tür 86er → Bad“, Menü:
**„Verbindung lösen“**. Die Verbindung bleibt gelöst, auch wenn der Raum neu gerechnet wird.

**Papierkorb**: ein eigener Eintrag (z. B. unten in der Objektliste), mit Zähler aus
`GET /objekte` → `papierkorb`. Liste mit Name, Art (Objekt/Raum), „gelöscht am“, „noch N Tage“.
Je Eintrag: **Wiederherstellen** und **Endgültig löschen** (mit Bestätigung).

**Rückgängig-Snackbar** (empfohlen): Nach jedem Löschen kurz „„<Name>“ gelöscht –
Rückgängig“ anzeigen. Rückgängig ruft `papierkorb/wiederherstellen` mit dem `eintrag` aus der
Lösch-Antwort.

Nach jeder Aktion `GET /objekte` neu laden.

## Schnittstelle
Alles über `sarvis.tech-artist.de` mit Header `X-Sarvis-Schluessel`, wie bisher. Alles ist
**POST mit JSON-Körper**, auch die Raum- und Papierkorb-Aktionen. Sie hängen an den
Pseudo-Objekten `raeume` und `papierkorb`, damit sie durch die bestehende Weiterleitung
`/objekte/<oid>/<aktion>` laufen.

| Aufruf | Körper | Antwort |
|---|---|---|
| `GET /objekte` | – | wie bisher, **neu:** `papierkorb` (Anzahl), je Tür `verbunden_mit`, je loser Raum `einrichten_url`/`technik_url` |
| `POST /objekte/<id>/umbenennen` | `{"name"}` | `{"gut", "objekt"}` |
| `POST /objekte/<id>/loeschen` | `{}` | `{"gut", "eintrag", "name", "raeume_lose"}` |
| `POST /objekte/<id>/geschoss_umbenennen` | `{"geschoss", "name"}` | `{"gut", "objekt"}` |
| `POST /objekte/<id>/geschoss_loeschen` | `{"geschoss"}` | `{"gut", "objekt"}` |
| `POST /objekte/<id>/wohnung_umbenennen` | `{"wohnung", "name"}` | `{"gut", "objekt"}` |
| `POST /objekte/<id>/wohnung_loeschen` | `{"wohnung"}` | `{"gut", "objekt"}` |
| `POST /objekte/<id>/verbindung_loesen` | `{"raum", "oeffnung"}` (Kennung + Tür-`id` einer Seite) | `{"gut", "objekt"}` |
| `POST /objekte/raeume/umbenennen` | `{"kennung", "name"}` | `{"gut", "name"}` |
| `POST /objekte/raeume/loesen` | `{"kennung"}` | `{"gut"}` |
| `POST /objekte/raeume/loeschen` | `{"kennung"}` | `{"gut", "eintrag", "name"}` |
| `POST /objekte/papierkorb/liste` | `{}` | `{"gut", "eintraege": [{"eintrag", "art": "objekt"\|"raum", "name", "geloescht", "raeume", "endgueltig_in_tagen"}]}` |
| `POST /objekte/papierkorb/wiederherstellen` | `{"eintrag"}` | `{"gut", "art", "name", …}` (Objekt: `raeume` = wieder zugeordnete Räume; Raum: `im_objekt`) |
| `POST /objekte/papierkorb/endgueltig` | `{"eintrag"}` | `{"gut"}` |

Fehler: HTTP 400/404 mit `{"gut": false, "text": "…"}`. Den `text` kann die App so anzeigen,
er ist für Menschen geschrieben (z. B. „Der Name darf nicht leer sein.“).

## Sarvis kann es auch per Sprache
Neue Werkzeuge: `objekt_loeschen`, `raum_loeschen` (beide mit Rückfrage),
`raum_objekt_umbenennen` und `raum_papierkorb`. Sascha kann also auch sagen „lösch das Objekt
Familie Richter“ oder „hol den Flur zurück“. Für die App ändert das nichts.

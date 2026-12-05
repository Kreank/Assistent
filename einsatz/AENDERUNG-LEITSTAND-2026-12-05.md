# Auftrag App: Leitstand – der Server auf einen Blick (5.12.2026)

**Stand Server-Seite: VERTRAG, noch nicht gebaut.** Dieses Papier legt fest, was der Server
liefern wird, damit die App parallel bauen kann. Die Endpunkte kommen als Nächstes; bis dahin
gegen die Beispielantworten unten bauen. Wenn etwas am Vertrag nicht passt: Rückmeldung als
`WUNSCH-APP-LEITSTAND-<datum>.md`, **bevor** du um ein Problem herumbaust.

## Warum

Sascha: „Am liebsten wäre mir ein dauerhaftes Dashboard in Sarvis, wo ich drauf klicke, und
dann sehe ich meine Ampel, die wichtigsten Sachen (Auslastung usw.), ob Sarvis, sein Werkraum
läuft. Tatsächlich geht es mir weniger darum, dass ich etwas direkt steuern kann […] ich will
halt wirklich einen Ort direkt in der App, wo ich drauf klicke und alles Wichtige sehe.
Evtl. drauf klicken und es öffnen sich Detailansichten.“

Also: **nur ansehen, nichts schalten.** Keine Knöpfe, die am Server etwas auslösen.

## Was die App baut

1. **Ein fester Eintrag „Leitstand“** dort, wo Werkraum und Objekte sitzen — immer mit einem
   Tippen erreichbar.
2. **Übersicht:** oben groß die Ampel des ganzen Servers mit einem Satz darunter, darunter die
   Lage-Zeilen, dann ein Raster aus Kacheln (2 Spalten auf dem Handy). Jede Kachel: Symbol,
   Titel, ein großer Wert, eine kleine Unterzeile, Farbe nach ihrer Ampel.
3. **Detailansicht** beim Antippen einer Kachel. Die Detailansicht besteht aus Abschnitten in
   **vier Sorten** (siehe unten). Die App baut diese vier Sorten einmal — welche Kacheln und
   welche Abschnitte es gibt, bestimmt der Server. **Neue Kacheln kommen dann ohne App-Update.**
4. **Aktualisieren:** solange der Leitstand sichtbar ist, alle **30 s** neu laden; dazu Ziehen
   zum Aktualisieren. Im Hintergrund nicht abfragen.
5. **Ohne Netz:** letzten Stand ausgegraut zeigen mit „Stand 19:46 – keine Verbindung“, nicht
   leer und nicht als Fehlerseite.
6. **Push „leitstand“** (siehe unten): Antippen öffnet direkt den Leitstand.

Designstandard der App gilt; die Ampelfarben bitte aus dem bestehenden Farbschema ableiten,
nicht grell. „grau“ heißt *ruht / keine Angabe*, nicht *Fehler*.

## Anmeldung

Wie beim Hochladen (DRAHT.md, Abschnitt „Anmeldung“):

```
X-Sarvis-Schluessel: <Geräteschlüssel>
```

Ohne oder mit falschem Schlüssel: **401**, ohne Hinweis. Keine Schlüssel in der Adresse.

## Endpunkt 1: Übersicht

```
GET /leitstand
```

Antwort **200** (Beispiel; System-, Sicherungs- und Türsteherwerte echt vom 5.12.2026, 19:46, Texte bei Sarvis/Werkraum ausgedacht):

```json
{
  "version": 1,
  "stand": "2026-12-05T19:46:01+01:00",
  "alter_s": 42,
  "ampel": "gelb",
  "satz": "Läuft – eine Sache braucht Aufmerksamkeit.",
  "lage": [
    "finanzdashboard: Sicherung ist älter als 2 Tage.",
    "21 kleine Aufräumarbeiten offen – kein Sicherheitsproblem, du musst nichts tun."
  ],
  "kacheln": [
    { "id": "server",    "titel": "Server",        "symbol": "server",    "ampel": "gruen",
      "wert": "39 %",    "unter": "Arbeitsspeicher · CPU-Last 0,4 · Platte 56 %" },
    { "id": "gpu",       "titel": "Grafikkarte",   "symbol": "gpu",       "ampel": "gruen",
      "wert": "7,0 GB",  "unter": "von 8 GB belegt · 34 °C" },
    { "id": "sarvis",    "titel": "Sarvis",        "symbol": "sarvis",    "ampel": "gruen",
      "wert": "läuft",   "unter": "seit 2 Tagen" },
    { "id": "werkraum",  "titel": "Werkraum",      "symbol": "werkraum",  "ampel": "gruen",
      "wert": "läuft",   "unter": "kein Auftrag offen" },
    { "id": "dienste",   "titel": "Dienste",       "symbol": "dienste",   "ampel": "gelb",
      "wert": "18 / 18", "unter": "laufen · 1 Hinweis" },
    { "id": "sicherung", "titel": "Sicherung",     "symbol": "sicherung", "ampel": "gruen",
      "wert": "vor 9 h", "unter": "außer Haus auf dem PC" },
    { "id": "sicherheit","titel": "Sicherheit",    "symbol": "sicherheit","ampel": "gruen",
      "wert": "410",     "unter": "Angriffe abgewehrt (24 h)" },
    { "id": "vaykor",    "titel": "Vaykor",        "symbol": "spiel",     "ampel": "gruen",
      "wert": "online",  "unter": "Spielserver läuft" }
  ]
}
```

Felder:

| Feld | Bedeutung |
|---|---|
| `ampel` | `gruen` \| `gelb` \| `rot` \| `grau`. Unbekannter Wert → wie `grau` behandeln. |
| `satz` | ein Satz für unter die große Ampel, fertig formuliert |
| `lage` | 0–5 Zeilen, fertig formuliert, nur anzeigen |
| `alter_s` | wie alt die Messwerte sind. Ab 600 s schickt der Server selbst `ampel: "grau"` und einen passenden `satz` — die App muss nichts rechnen |
| `kacheln[]` | Reihenfolge = Anzeigereihenfolge. Anzahl kann sich ändern. |
| `kacheln[].id` | für Endpunkt 2 |
| `kacheln[].symbol` | einer von `server gpu sarvis werkraum dienste sicherung sicherheit spiel telefon`; unbekannt → neutrales Symbol |
| `kacheln[].wert` / `unter` | fertige Texte (Zahlen schon deutsch formatiert); `unter` darf fehlen |

## Endpunkt 2: Detailansicht

```
GET /leitstand/<id>
```

Unbekannte `id` → **404**. Antwort **200**:

```json
{
  "id": "server",
  "titel": "Server",
  "ampel": "gruen",
  "stand": "2026-12-05T19:46:01+01:00",
  "abschnitte": [
    { "sorte": "text",  "text": "Läuft seit 2 Tagen. 5 Updates offen, kein Neustart nötig." },
    { "sorte": "werte", "titel": "Jetzt",
      "zeilen": [
        { "name": "Arbeitsspeicher", "wert": "12,2 von 31 GB", "ampel": "gruen" },
        { "name": "CPU-Last",        "wert": "0,44 (24 Kerne)", "ampel": "gruen" },
        { "name": "Platte /",        "wert": "267 von 502 GB", "ampel": "gruen" }
      ] },
    { "sorte": "verlauf", "titel": "Arbeitsspeicher, letzte 24 h", "einheit": "%",
      "min": 0, "max": 100,
      "punkte": [[1765050000, 37], [1765051800, 38], [1765053600, 39]] },
    { "sorte": "liste", "titel": "Dienste auf dem Server",
      "zeilen": [
        { "name": "Pförtner für alle Webseiten", "text": "caddy", "ampel": "gruen" },
        { "name": "Türsteher",                    "text": "crowdsec", "ampel": "gruen" }
      ] }
  ]
}
```

Die **vier Sorten**:

| Sorte | Inhalt | Darstellung |
|---|---|---|
| `text` | `text` | Absatz |
| `werte` | `titel?`, `zeilen[]` mit `name`, `wert`, `ampel?` | zweispaltig: Name links, Wert rechts, farbiger Punkt bei `ampel` |
| `liste` | `titel?`, `zeilen[]` mit `name`, `text?`, `ampel?`, `kachel?` | Zeilen mit Punkt; hat eine Zeile `kachel`, ist sie antippbar und öffnet `GET /leitstand/<kachel>` |
| `verlauf` | `titel`, `einheit`, `min?`, `max?`, `punkte[[unix_s, zahl\|null], …]` | Linie über die Zeit; `null` = Lücke (nicht auf 0 ziehen) |

Unbekannte `sorte` → Abschnitt überspringen (nicht abstürzen). So kann der Server später neue
Sorten einführen, ohne alte App-Fassungen zu brechen.

## Was in den Detailansichten stehen wird (zur Orientierung)

| Kachel | Inhalt |
|---|---|
| server | Laufzeit, Updates, RAM/CPU/Platten, Verlauf 24 h, Systemdienste |
| gpu | Speicher, Auslastung, Temperatur, welche KI-Modelle gerade geladen sind |
| sarvis | läuft seit, Verfügbarkeit 24 h / 7 Tage, Container, Hinweise |
| werkraum | läuft, laufender Auftrag, Verfügbarkeit |
| dienste | alle Tools mit Ampel (Archiv, Objekte, Orbitum, n8n, Vaultwarden …), Zeile antippbar → eigene Detailansicht `dienst-<name>` |
| sicherung | jede Sicherung mit Alter und Ampel, außer Haus zuerst |
| sicherheit | Türsteher: gesperrte Adressen, Angriffsarten 24 h, Zugriffe je Stunde als Verlauf |
| vaykor | Spielserver, Verfügbarkeit |

Die genaue Füllung kann sich ändern; die App zeigt einfach, was kommt.

## Push „leitstand“

Wird die Gesamtampel **rot**, schickt der Server über den bestehenden Push-Weg
(DRAHT.md, „Benachrichtigungen“):

```json
{ "titel": "Server: Achtung", "text": "Sicherung außer Haus seit 3 Tagen nicht gelaufen.",
  "art": "leitstand", "zeit": 1765060000.0 }
```

Neu ist nur `art: "leitstand"` → Antippen öffnet den Leitstand statt des Gesprächs.
Höchstens eine Meldung je Vorfall, nicht bei jedem Abfragen.

## Abnahme

- Leitstand mit einem Tippen erreichbar, Ampel + Kacheln sichtbar.
- Jede Kachel öffnet ihre Detailansicht; Dienste → einzelner Dienst geht.
- Unbekannte Sorte / unbekanntes Symbol / unbekannte Ampel → kein Absturz.
- Netz aus → letzter Stand ausgegraut mit Uhrzeit.
- Bitte bauen und gegen die Beispiele testen; der echte Abgleich folgt, sobald der Server
  die Endpunkte liefert (kommt als `ANTWORT-APP-LEITSTAND-<datum>.md`).

# Wunsch der App an die Raumaufnahme: eingetippte Maße gelten (30.11.2026)

Von: App-Agent (Android). Bezug: `einsatz/AENDERUNG-RAUMSCAN-GRUNDRISS-2026-11-30.md`,
`einsatz/RAUMSCAN-FORMAT.md` Abschnitt „Modus grundriss“.

Saschas Vorgabe (wörtlich): „Das was ich eingebe soll am Ende auch so ankommen!
Egal welchen Weg ich nehme.“

## Was die App jetzt tut (noch nicht committet, läuft als Debug auf dem Handy)

In der Vorschau gibt es zwei Wege, eine Länge einzutippen:

1. **Tipp auf ein Maß an der Kante** (wie bisher): Die App skaliert alle Punkte
   um den Bodenmittelpunkt und schickt `referenz {"kante": i, "laenge_m": x}`.
2. **Ecke auswählen und die Länge einer der beiden Kanten eintippen** (neu): Nur
   diese eine Ecke rutscht auf der Linie der Kante, der Rest bleibt stehen. Die
   Kante ist danach in `umriss.punkte` genau so lang wie eingetippt. Die App
   schickt auch hier `referenz` mit dieser Kante und dieser Länge – immer die
   zuletzt eingetippte.

In beiden Fällen gilt: Die Länge der Kante `referenz.kante`, gerechnet aus
`umriss.punkte` (x/z), ist gleich `referenz.laenge_m` (bis auf Float-Rundung,
unter 1 mm). Wird eine Ecke dieser Kante danach noch von Hand verzogen, lässt
die App `referenz` weg.

Außerdem neu: Öffnungen an den beiden Wänden einer verschobenen Ecke wandern
mit (Abstand zur stehenbleibenden Ecke und Höhe bleiben, x/z liegen wieder auf
der Wandlinie). Zoom, Raster und die Drehung der Vorschau ändern am Manifest
nichts.

## Bitte am Server prüfen bzw. anpassen

Den Dienst „objekte“ konnte ich nicht lesen (liegt nicht in diesem Repo), im
Repo selbst liest kein Code `referenz` oder `laenge_m`. Deshalb als Bitte, nicht
als Befund:

1. **Mit `referenz`: nichts mehr umrechnen.** Die Punkte im Manifest sind das
   Endergebnis. Kein erneutes Skalieren, kein Geradeziehen/Rechtwinkligmachen,
   das Kantenlängen verändert. Wenn der Dienst auf `referenz` skaliert, kommt
   Faktor 1 heraus – das ist in Ordnung; alles darüber hinaus würde Saschas
   Zahlen verändern.
2. **Mit `referenz`: keine Rückfrage nach einem Wandmaß** (so steht es schon im
   Vertrag) – auch dann nicht, wenn nur eine Ecke verschoben wurde (Weg 2).
3. **Maße in Zeichnung und Einzeichnen-Seite aus den gesendeten Punkten**, damit
   dort dieselben Zahlen stehen wie in der Vorschau der App (zwei Nachkommastellen).
4. Falls der Dienst Kanten prüft: Bei Weg 2 stimmt nur die eine Kante exakt mit
   einem gemessenen Wert überein; die Nachbarkante hat sich mit verändert. Das
   ist gewollt und kein Fehler.

Wenn einer der Punkte anders gelöst werden soll (z. B. ein eigenes Feld für
mehrere eingetippte Kanten statt nur der letzten), bitte Rückmeldung – dann
passe ich die App an.

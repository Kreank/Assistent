# Sarvis-Glas – Stilregeln für alles, was der Server rendert

Quelle: `einsatz/stil/glas.css` (Token + Bausteine). Diese Datei wird **nie** in einem Projekt
von Hand geändert; Projekte legen ihren Eigenanteil in eine eigene CSS-Datei DARÜBER.

## Haltung
Sascha 06.12.2026: Die App ist „komplett umgekrempelt: mehr Transparenz, mehr Glaseffekt,
aufgeräumter. Mehr Richtung OpenAI, Claude, Gemini, Samsung.“ Alles, was der Server rendert und
in der App erscheint, soll sich anfühlen wie ein Teil dieser App – nicht wie eine fremde Webseite.

## Regeln
1. **Aufgeräumt vor dekoriert.** Weniger Rahmen, weniger Linien, weniger Farbe. Hierarchie über
   Größe, Gewicht, Abstand und Grautöne. Leere Fläche ist gewollt.
2. **Eine Signalfarbe** (`--akzent`, Sarvis-Cyan). Zustände (`--gut/--warn/--fehler`) nur für
   Zustände. Diagramme: `--reihe-1…6`.
3. **Glas** = `.glas-flaeche`: halbtransparent, `backdrop-filter` Unschärfe, 1-px-Lichtkante oben,
   große Rundung. Kein Glas im Glas im Glas – höchstens zwei Ebenen.
4. **Grund** = ruhiges Dunkel mit zwei weichen Farbschimmern (`body.glas`). Keine Muster, kein Rauschen.
5. **Schrift** = Systemschrift (auf Samsung: SamsungOne). Fließtext 16 px, Beschriftungen 12–13 px,
   Titel kräftig mit leicht negativer Laufweite. Zahlen tabellarisch.
6. **Handy zuerst** (412 px breit, WebView in der App). Tippziele ≥ 44 px. Nichts läuft seitlich
   aus dem Bild außer bewusst scrollbaren Tabellen.
7. **Hell und dunkel** über `prefers-color-scheme`; `?thema=hell|dunkel` bzw. `data-thema`
   erzwingt. Beide müssen gut aussehen.
8. **Ruhige Bewegung**: kurze Übergänge (180 ms), keine Dauer-Animationen, `prefers-reduced-motion`.
9. **Druck/PDF**: hell, ohne Glas (in glas.css schon geregelt).
10. **Keine fremden Schriften/CDNs** nötig; wo eine Seite ohne Netz läuft (Werkstück-Sandbox),
    die CSS einbetten oder vom eigenen Server liefern.

## Prüfen
Bildschirmfoto in Handygröße, beide Themen:
`google-chrome --headless=new --hide-scrollbars --window-size=412,915 --screenshot=/pfad/bild.png "URL oder file://…"`
(hell: `--force-prefers-color-scheme`… geht nicht zuverlässig → `?thema=hell` bzw. data-thema setzen).

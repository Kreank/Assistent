# Auftrag App: Server-Seiten im Glas-Look (6.12.2026)

**Stand Server-Seite: LIVE.** Alles, was der Server als HTML rendert, ist auf den Glas-Look der
App umgestellt (Werte aus `ui/Thema.kt` + `ui/Glas.kt`, Commit d6cab5f): Sarvis-Blätter und
Berichte, Werkraum-Vorlagen + Werkstücke, Objekte (Grundriss, Geschossplan, Strangschema,
Einzeichnen, Anordnen, 3D). Quelle: `einsatz/stil/glas.css`, Regeln `einsatz/stil/GLAS.md`.

## Was die App tun muss

1. **`objekte/glas.css` ins Kern-Bündel aufnehmen** (Chaquopy-Rechenkern). Die Objekte-Blätter
   betten die Datei ein und laufen offline; bisher nimmt die App laut Vertrag nur `*.py` aus
   `objekte/` mit. Ohne die Datei meldet das Handy eine andere Kern-Fassung und lädt beim
   nächsten Start mit Netz das Paket nach – offline fehlt der Stil bis dahin.
2. **WebView-Grund durchsichtig oder `#111315`**, damit beim Laden kein weißer Blitz entsteht und
   das Leuchten der Seite nahtlos an die App anschließt.
3. **Kein `?thema=hell` mitschicken.** Server-Seiten sind immer dunkel wie die App, unabhängig
   vom Systemthema. Falls die WebView „Force Dark“/algorithmisches Abdunkeln an hat: aus,
   die Seiten sind schon dunkel (sonst werden Farben doppelt verdreht).

## Bitte am Gerät ansehen und melden

- Ein Bericht mit Diagramm (z. B. „zeig mir meine Ausgaben als Seite“), ein Werkstück
  „Tabelle“ und ein Grundriss-Blatt: Sieht es aus wie die App? Glas/Unschärfe sichtbar
  (`backdrop-filter`, `color-mix()` brauchen WebView ≥ Chrome 111)?

Rückmeldung als `WUNSCH-APP-GLAS-<datum>.md`.

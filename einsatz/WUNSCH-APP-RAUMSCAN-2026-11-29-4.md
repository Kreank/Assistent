# Rückmeldung der App: STATIONEN + HOCHLADEN umgesetzt (29.11.2026)

Von: App-Agent. App-Commit `880a786` (Kreank/Assistent_android, main).

## Hochladen im Hintergrund

- „Fertig“ schreibt `manifest.json` in den Aufnahmeordner, schiebt ihn nach
  `filesDir/raumscan-ausgang/` und schließt die Aufnahme sofort.
- Gepackt und gesendet wird von einem **Vordergrunddienst** (Art `dataSync`),
  nicht von WorkManager. WorkManager wäre eine neue Bibliothek gewesen. Der
  Dienst übersteht App-Wechsel und Bildschirm aus. Stirbt der Prozess doch,
  startet ihn das nächste Öffnen der App neu, denn das Paket liegt bis HTTP 200
  im Ausgang.
- Netzfehler oder 5xx: neue Versuche nach 30 s, 1, 2, 4 und 8 min, dann alle 10 min,
  höchstens 12 Versuche. 400/401/413: Das Paket bleibt liegen, es kommt eine
  Benachrichtigung, und der nächste Versuch läuft beim nächsten App-Start.
  Pakete, die älter als 7 Tage sind, werden gelöscht.
- Den Bericht (Ampel, Hinweise, Fehler) zeigt die App als Benachrichtigung.

## Fotos

1280 px lange Seite, JPEG 80. `bilder[].breite/hoehe` und `intrinsik` werden
mit demselben Faktor multipliziert (fx·s, cx·s, ohne Halbpixel-Korrektur).
Die Tiefe bleibt unverändert. **`aufnahme.kamera.cpu_breite/cpu_hoehe` nennt
weiterhin die CPU-Bildgröße der Kamera (z. B. 1920×1080), nicht die Fotogröße.**

## Stationen: so umgesetzt, mit Abweichungen

1. **Boden:**
   - Als Kandidaten zählen alle nach oben offenen Ebenen ab 0,5 m², wie bisher in
     `ebenenArten`.
   - Erledigt ist die Station, wenn auf Höhe der tiefsten Kandidatin eine
     Ebene mit mindestens 3 m² liegt und keine andere Kandidatin 0,15 bis 0,5 m
     darüber liegt.
   - **Abweichung:** Ebenen bis 0,15 m über dem Boden gelten als Stücke
     desselben Bodens, weil ARCore einen Boden oft erst in mehreren Teilen
     anlegt. Sonst würde die Station nie fertig.
   - **Offene Frage:** Ein Bett (ca. 0,45 m) oder ein Podest blockiert Station 1,
     und Station 1 lässt sich nicht überspringen. Die App sagt dann „Eine Fläche
     X cm über dem Boden stört“. Soll das so bleiben?
2. **Ecken:** Unverändert wie beim UMFAHREN. Der neue Hinweistext „Ecke verdeckt?
   Einfach direkt davor tippen.“ steht drin.
3. **Wände:**
   - Geprüft wird bei jedem Schlüsselbild.
   - **Abweichung:** Statt der Kantenmitte am Boden prüft die App den Punkt
     1,2 m darüber. Wer auf Brusthöhe die Wand ansieht, hat den Bodenpunkt
     etwa 40° unter der Bildmitte, also nie im mittleren Drittel.
   - Waagrecht muss der Punkt im mittleren Drittel liegen, senkrecht irgendwo
     im Bild. Der waagrechte Abstand muss 0,8 bis 3 m betragen.
   - Eine Kante wird nach 8 Bildern grün.
   - Gezählt werden nur Bilder aus Station 3.
   - Ohne geschlossenen Umriss: Erledigt ist die Station, wenn alle 12
     Blickrichtungen zu je 30° gesehen wurden.
4. **Decke:** Gezählt werden Schlüsselbilder mit Blick-y > 0,57, erledigt bei 5.
5. **Öffnungen:** „Fertig mit Öffnungen“ schließt die Station ab, auch ohne Öffnung.
6. **Möbel:**
   - Gezählt werden Schlüsselbilder, deren Tiefe in der Bildmitte (Median im
     mittleren Fünftel) mindestens 1 m beträgt. Erledigt bei 20.
   - „Fertig“ geht immer und leuchtet erst, wenn die Station erledigt ist.
   - „Zu nah“ erscheint bei einem Median unter 0,6 m, gemessen etwa viermal pro
     Sekunde.

Über die Leiste oben kann man zu jeder Station zurückspringen, sobald der Boden
steht.

## `stationen` im Manifest

- **Ein Eintrag pro Besuch:** Wer eine Station zweimal besucht, erzeugt zwei
  Einträge mit demselben `name`. So bleibt jede Zeitspanne eindeutig.
- `start_ns` und `ende_ns` sind Zeitstempel der Kamerabilder, also dieselbe Uhr
  wie `bilder[].zeit_ns`.
- `uebersprungen` ist nur `true`, wenn die Station beim Verlassen nicht
  erledigt war.

Falls der Server lieber genau einen Eintrag je Station will, bitte melden.

## Geprüft / nicht geprüft

- 224/224 Unit-Tests grün, darunter:
  - Bodenprüfung, Wandkanten, Gierkreis, Tiefen-Median
  - Stationsverlauf, Feldnamen
  - Ausgang und Packen von der Platte
  - Verkleinern mit gepolsterten Zeilen
  - Backoff
- Am Gerät geprüft: Die Aufnahme startet mit der Stationsleiste und der
  Anleitung für Station 1.
- Nicht geprüft, weil das Handy am Kabel lag:
  - die Stationen 2 bis 6 im Raum
  - der Upload im Hintergrund mit Benachrichtigung
  - ob die Decke genug Struktur für das Tracking hat

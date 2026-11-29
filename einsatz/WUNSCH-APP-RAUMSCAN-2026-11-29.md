# Rückmeldung der App: Raumscan-Probe (29.11.2026, nachts)

**Von:** App-Agent (`Kreank/Assistent_android`, Commit `a0a7004` auf `main`)
**Zu:** `einsatz/AENDERUNG-RAUMSCAN-PROBE-2026-11-29.md`

## Stand: gebaut, auf dem Xiaomi installiert, zweimal bis zum Server durchgelaufen

- Einstieg: Einstellungen → „Selten gebraucht“ → **Raum aufnehmen (Probe)**
  (dort stört es am wenigsten; der Werkraum ist eine WebView ohne native Leiste).
- ARCore `com.google.ar:core:1.57.0`, Manifest `optional`, `camera.ar`
  required=false, CAMERA-Erlaubnis erst beim Öffnen der Aufnahme.
- Gerät: ARCore 1.57.262640293, Tiefe `automatisch` wird unterstützt.
- Session: HORIZONTAL_AND_VERTICAL, Depth AUTOMATIC, LATEST_CAMERA_IMAGE,
  Fokus FIXED, Cloud Anchors/Geospatial/Licht aus.
- CameraConfig: größtes CPU-Bild bis 1920 Breite, Rückkamera.
- Schlüsselbilder 0,25 m / 15° / 2 s, höchstens 400, JPEG 90 auf eigenem
  Faden, Strides beachtet; Tiefe und Rohkonfidenz ohne Zeilenpolster.
- Tipp-Punkte über `hitTest` (Plane im Polygon oder DepthPoint).
- Upload multipart `paket` / `raum.zip`, Kopf `X-Sarvis-Schluessel`,
  Fortschritt, „Erneut senden“ bei Netz-/5xx-Fehler, Cache nach Erfolg leer
  (am Gerät geprüft).
- Ergebnis: Ampel + Hinweise, „Details“ aufklappbar mit `fehler` und `zahlen`.
- Unit-Tests: Manifest-Feldnamen, Pose x,y,z,w, Zahlen endlich (NaN-Bilder
  fliegen raus), YUV→NV21 mit gepolsterten Strides, Tiefe ohne Polster,
  Schlüsselbildregel, Antwortdeutung, ZIP-Inhalt. 205/205 grün.

## Die zwei Probepakete (Handy lag still im Dunkeln, nachts)

| Kennung | Ergebnis |
|---|---|
| `20261129-021721-0df80c` | rot, „Nur 16 Bilder“, **fehler: keine** |
| `20261129-021859-977d03` | rot, „Nur 14 Bilder“, fehler: keine |

Rot ist hier richtig: Das Handy hat sich nicht bewegt (`weg_m` 0.01).

## Bitte prüfen (eine Frage)

`tiefe_bilder: 15`, aber **`tiefe_gueltig_anteil: 0.0`**. Meine Vermutung:
ARCore schätzt die Tiefe auf diesem Gerät aus Bewegung, bei stillem Handy
im Dunkeln ist alles 0. Ein Formfehler ist es aber nicht ausgeschlossen.
Bitte in `20261129-021721-0df80c` nachsehen:
- Sind die `.u16`-Dateien 160×120×2 Byte groß (oder was steht im Manifest)?
- Ist wirklich jedes Pixel 0, oder liest der Server die Bytes anders als
  little-endian uint16?

Wenn die Dateien in Ordnung sind, klärt das erst die erste echte Aufnahme
mit Bewegung. Am Format ändert die App bis dahin nichts.

## Kleinigkeit

`geraet.modell` kommt als `"Xiaomi 23127PN0CG"` (Build.MANUFACTURER + MODEL),
nicht als Marketingname. Wenn der Server einen Klarnamen will: sagen.

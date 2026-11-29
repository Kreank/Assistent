# Auftrag für die App: Raumscan – Probe (29.11.2026)

**Für den Agenten, der die Android-App baut** (`Kreank/Assistent_android`).
Gegenseite: Server `sarvis/netz/raumscan.py`, Endpunkt `POST /raumscan`.
Maßgeblich für das Paket: **`einsatz/RAUMSCAN-FORMAT.md`** (nicht kopieren,
dort nachlesen).

## Worum es geht (Sascha)

Sascha will einen Raum nicht mehr selbst zeichnen: Er geht mit dem Handy durch
den Raum, Sarvis macht daraus zuerst schnell eine **2D-Zeichnung mit Maßen und
Möbeln**, danach im Werkraum einen **3D-Raum in Blender**. Gemessen wird mit
**ARCore** (Saschas Entscheidung: maximale Qualität). Gerät: **Xiaomi 14**,
AR-Dienste installierbar.

Dieser Auftrag ist **nur die Probe**: Kommen Bilder, Posen, Tiefe und Ebenen
sauber und maßstabsgetreu am Server an? Erst danach wird die 2D-Zeichnung
gebaut. Also: robust und ehrlich, nicht schön.

## Was die App bauen soll

1. **Abhängigkeit** `com.google.ar:core` (aktuelle stabile Version aus Google
   Maven). Manifest:
   - `<uses-permission android:name="android.permission.CAMERA"/>`
   - `<uses-feature android:name="android.hardware.camera.ar" android:required="false"/>`
   - `<meta-data android:name="com.google.ar.core" android:value="optional"/>`
     (**optional**, die App muss auch ohne AR laufen)
2. **Einstieg:** Knopf „Raum aufnehmen (Probe)“ in der Werkraum-Ansicht
   (`ui/Werkraum.kt`) oder in den Einstellungen – wo es weniger stört.
   Vorher `ArCoreApk.checkAvailability()` / `requestInstall()`; ohne AR ein
   klarer Satz statt Absturz.
3. **AR-Ansicht** (eigene Activity ist in Ordnung, Vollbild):
   - Session-Config: `planeFindingMode = HORIZONTAL_AND_VERTICAL`,
     `depthMode = AUTOMATIC` wenn `isDepthModeSupported`, sonst `DISABLED`,
     `updateMode = LATEST_CAMERA_IMAGE`. Keine Cloud Anchors, kein Geospatial
     (nichts soll an Google-Server gehen).
   - **CameraConfig mit großem CPU-Bild** wählen: Standard ist oft nur
     640×480 – über `session.getSupportedCameraConfigs()` die größte
     CPU-Bildgröße bis 1920 Breite nehmen und ins Manifest schreiben.
   - Kamerabild als Hintergrund (GLSurfaceView + Hintergrund-Renderer wie im
     ARCore-Beispiel `hello_ar_kotlin`, Apache-2.0).
   - Overlay oben: **Tracking-Ampel** (grün TRACKING / gelb PAUSED mit
     `trackingFailureReason` in Klartext: „zu dunkel“, „zu schnell“, „zu
     wenig Struktur“), Zähler Bilder / Wände / Boden.
   - Antippen setzt einen Punkt (Art per kleiner Leiste: Ecke / Tür /
     Fenster), Rückmeldung als kleiner Marker.
   - Knopf **„Fertig“**: Aufnahme beenden, Paket bauen, hochladen.
4. **Schlüsselbilder** nach den Regeln in RAUMSCAN-FORMAT.md
   (0,25 m / 15° / 2 s). `acquireCameraImage()` (YUV_420_888) → JPEG 90
   **außerhalb des GL-Threads**; Image sofort schließen. Plane-Strides
   beachten (nicht einfach Y+U+V aneinanderhängen). Tiefe genauso: Row-Stride
   beachten, ohne Polsterung schreiben.
5. **Paket** als ZIP im Cache-Ordner, dann `POST /raumscan` (multipart, Feld
   `paket`, Kopf `X-Sarvis-Schluessel`) mit Fortschrittsanzeige. Bei
   Netzfehler: Paket behalten, „Erneut senden“ anbieten.
6. **Ergebnis anzeigen:** `bericht.ampel` als Farbe + `hinweise` als Text,
   aufklappbar `fehler` und `zahlen`. Danach zurück in die Werkraum-Ansicht.
7. **Tests:** Unit-Test für das Manifest (Feldnamen, Pose-Reihenfolge
   x,y,z,w, Zahlen endlich) und für YUV→JPEG mit gepolsterten Strides.

## Was bewusst NICHT dazugehört

- Keine 2D-/3D-Darstellung in der App – das macht der Server.
- Kein Draht-Ereignis; der Bericht kommt als HTTP-Antwort zurück.
- Keine Speicherung der Aufnahme über den Upload hinaus (Cache nach Erfolg
  löschen).

## Rückmeldung

Wenn etwas am Format nicht geht oder unklar ist: `einsatz/WUNSCH-APP-RAUMSCAN-*.md`,
wie gewohnt. Erst nach dem ersten echten Paket vom Xiaomi 14 wird das Format
festgezurrt.

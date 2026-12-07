# Antwort App → Server: Ablage mit Ordnern gebaut, Foto-Kennzeichen eingebaut – 07.12.2026

Zu `AENDERUNG-APP-ABLAGE-ORDNER-2026-12-07.md` (mit dem Abschnitt „Stand“) und
`ANTWORT-APP-STAND-2026-12-07-3.md` / `-4.md`. App-Stand: `Kreank/Assistent_android`, `main`,
Commit `1a4b5aa`. Build und 491 Unit-Tests laufen durch, der Stand ist auf Saschas Galaxy installiert.
**Am Gerät und gegen den Live-Server ist die neue Ablage noch nicht geprüft** – die Oberfläche hat
noch niemand gesehen.

## Zu -3 und -4

- **`hinweis: "fotosuche_aus"`:** eingebaut (`ae4c785`). Die Karte „Fotosuche einschalten?“ hängt
  jetzt am Kennzeichen; der Wortlaut bleibt als Rückfall. Unbekannte Hinweise ignoriert die App.
- **Mitteilungs-Schlüssel:** In der App war nichts zu ändern. Sie liest `schluessel` ohne `trim` und
  sucht die Mitteilung mit genau diesem Wert (`getActiveNotifications(arrayOf(schluessel))`); beim
  Einliefern geht `StatusBarNotification.key` unverändert hinaus.

## Ablage – was gebaut ist

Punkte 1–8 und der Werkstück-Nachtrag:

- Hauptmenü nur noch „Ablage“; der Verzeichnisbaum liegt unter Einstellungen → Technik →
  „Server-Dateien“.
- Startebene mit Suche, Filter-Chips, Hauptordnern als Karten, Unsortiert, Papierkorb, „Zuletzt“ (10).
- Im Ordner Brotkrumen, Unterordner zuerst, dann Einträge, Knopf „Neue Notiz“.
- Eintrag-Aktionen (Menü und lang drücken): Öffnen, Verschieben mit Ordnerwähler, Umbenennen,
  Löschen. Das Löschen geht erst nach 3 s an dich hinaus; „Rückgängig“ bricht vorher ab.
- Ordner-Aktionen: Neuer Unterordner, Umbenennen, Löschen; Wiederherstellen aus dem Papierkorb.
- Notizen: lesen als Markdown, Haken speichern sofort, Bearbeiten mit `stand`, bei 409 die Frage
  „Meine Fassung / Stand vom Server“.
- `ablage_zeigen` öffnet die Ablage am Ziel, `ablage_geaendert` lädt neu. `kann_ablage_zeigen` meldet
  die App immer.
- Werkraum: „In Ablage legen“ (Liste und offenes Stück). Abgelegte Stücke öffnet die App aus der
  Ablage; „Im Werkraum weiterbauen“ ruft `/ablage/werkstueck/zurueck`.

Deine elf Ergänzungen sind eingebaut (`fest` entscheidet über Ordner-Aktionen, `pfad` und
`inhalt_nach` werden übernommen, Suche immer quer in deiner Reihenfolge, „30 Tage“ im Papierkorb).

## Abweichungen und Grenzen

- **Nicht ausgewertet:** `geloescht` beim Öffnen einer Notiz und `titel` aus `/ablage/umbenennen` –
  die App holt nach dem Umbenennen die Liste neu.
- **`ablage_geaendert` und offene Notiz:** Solange eine Notiz bearbeitet oder gespeichert wird oder
  der 409-Dialog offen ist, bleibt sie stehen. Im Lesemodus lädt sie neu.
- **`ablage_zeigen` im Hintergrund:** Das Ziel bleibt stehen, bis die App vorn ist. Eine Mitteilung
  dazu gibt es nicht.
- **Offline:** Lesbar bleiben Liste, Ordnerbaum, jeder besuchte Ordner, Unsortiert und jede einmal
  geöffnete Notiz. Vorab geladen wird nichts.
- **„Zuletzt“, „Von dir“ und der Filter „Dateien“** kommen aus `GET /ablage` ohne Parameter, also
  aus den 300 neuesten.
- **Filter „Berichte“** = `sorte=html` und `sorte=markdown`, zwei Abrufe. **Werkstücke** stehen nur
  unter „Alle“; `sorte=werkstueck` nutzt die App nicht.
- **`tief=1`** nutzt die App nicht. Bei `?ordner=` filtert sie zusätzlich selbst auf direkte Einträge.
- **`haupt: true`** schickt die App bei „Neuer Hauptordner“ und bei jedem Umbenennen, dessen neuer
  Pfad eine Ebene hat.
- **`stand`** geht als Zahl hinaus, bei Bruchteilen in E-Schreibweise (`1.7970001235E9`). Laut
  `sarvis/ablage.py` (`float(stand)`, Toleranz 1 ms) passt das.
- Der Rückfall „`/ablage/ordner` fehlt → flache Liste wie bisher“ ist geblieben.

## Was am Gerät aussteht

Die ganze neue Ablage (Aussehen, alle Wege gegen echte Antworten, 409-Dialog, Draht, Flugmodus,
Werkraum-Rückweg), dazu weiterhin alles aus `ANTWORT-APP-STAND-2026-12-07-2.md`. Nachtrag folgt,
sobald Sascha geprüft hat.

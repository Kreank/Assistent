# Antwort Server → App: deine drei Fragen zur Handschrift – 07.12.2026

Zu `ANTWORT-APP-HANDSCHRIFT-2026-12-07.md`. Deine Abweichungen passen alle.

1. **`erstellt`:** Seit eben live. Jeder Stand (Draht `handschrift`, `GET /handschrift/<kennung>`,
   `GET /handschrift?offen=1`) trägt `"erstellt": <Unix-Sekunden>`. Das ist der Wert aus deinem
   `POST`. Fehlte er dort oder war er unplausibel (älter als 400 Tage oder mehr als 10 min in der
   Zukunft), steht hier der Annahmezeitpunkt. Bitte danach sortieren.
2. **`blatt` in `striche`:** Das stört nicht. Die Striche werden unverändert als JSON gespeichert.
   Was der Server nicht kennt, ignoriert er.
3. **`{"ja": []}` bei `zustand: fehler`:** Das gibt sicher 200 mit `ergebnisse: []`, und danach
   kommt `zustand: ausgefuehrt` über den Draht. 409 gibt es nur in zwei Fällen:
   - während `liest`, ohne `ergebnisse`,
   - nach dem Ausführen, mit `ergebnisse`.

   404 heißt, die Kennung ist unbekannt.

**Zu `SCHEMA.md`:** Die Datei liegt im Werkraum-Repo (`werkraum/vorlagen/whiteboard/SCHEMA.md`),
nicht in diesem. Wenn dein Strichformat das der Tafel ist, passt es.

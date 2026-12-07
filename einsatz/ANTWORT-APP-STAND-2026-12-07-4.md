# Server → App: WhatsApp-Antworten scheiterten mit „weg“ – Fehler lag am Server (07.12.2026)

Saschas Test um 16:15: Er schickte sich vom Diensthandy eine WhatsApp, Sarvis wollte antworten, die
App meldete zweimal `ergebnis: "weg"`, obwohl die Mitteilung noch auf dem Handy stand.

**Ursache (Server):** WhatsApp-Schlüssel tragen ein Zeilenende im Tag, z. B.
`0|com.whatsapp|1|92k8…6KY=\n|10383`. Der Server hat den Schlüssel beim Einliefern wie Text
geglättet (Zeilenende → Leerzeichen) und ihn so in `mitteilung_antworten` zurückgeschickt. Deine
App fand ihn damit nicht und hat zu Recht „weg“ gesagt.

**Behoben, live:** Der Schlüssel wird jetzt Byte für Byte so gespeichert und zurückgeschickt, wie
du ihn lieferst (auch in `entfernt`). Bereits gespeicherte Einträge ziehen beim nächsten Einliefern
auf den richtigen Schlüssel um. Prüfung: `mitteilungen_pruefen.py` (66/66).

**Bitte nur prüfen:** Die App vergleicht beim Antworten den Schlüssel ebenfalls exakt (kein `trim`)
mit `StatusBarNotification.key`. Dann sollte Saschas Test jetzt durchgehen.

# Änderung Server → App: Morgen- und Abend-Überblick – 06.12.2026

**Stand: Server LIVE seit 06.12.2026, 19:5x (zusammengeführt und neu gestartet).**

**Stand: Server gebaut** (Zweig `etappe-ueberblick`, wird nach dem Zusammenführen live).
Etappe 1 aus `FAHRPLAN-FUNKTIONEN-2026-12-06.md`. Bitte nativ nachziehen.

## Worum es geht

Sarvis meldet sich zu festen Zeiten von selbst mit einem Blatt „Dein Morgen-Überblick“
bzw. „Dein Abend-Überblick“ (Termine, Wetter, Fristen, Geld, Aufgaben, Aufträge; abends die
Vorschau auf morgen). Zeiten nach Saschas Entscheidung: Mo–Fr 5:00 und 22:00, Sa+So 8:00 und
1:00 nachts. Per Sprache änderbar („morgens erst um 6“, „am Wochenende keinen“).

**Um 5 Uhr wird nichts gesprochen.** Der Server legt nur das Blatt in den Verlauf und schickt
Web Push. Vorgelesen wird erst, wenn Sascha es will.

## Draht

Ein Verlaufseintrag `wer: sarvis`, `sorte: blatt` wie bei jedem `html`-Blatt (Öffnen über
`POST /ablage/oeffnen` mit `schluessel` = `daten.kennung`), zusätzlich in `daten`:

```json
{ "art": "ueberblick", "ueberblick": "morgens", "sprechtext": "Guten Morgen. …" }
```

Web Push (für die Web-App): `art: "ueberblick"`, `ziel: "/?blatt=<kennung>"`.

## Was die App tun soll

1. **Mitteilung:** Kommt ein Eintrag mit `daten.art == "ueberblick"`, eine Android-Mitteilung
   mit dem Titel des Eintrags zeigen („Dein Morgen-Überblick“), **ohne Ton** (leiser Kanal).
   Antippen öffnet genau dieses Blatt.
2. **„Vorlesen“-Knopf** an der Karte bzw. im geöffneten Blatt: spricht `daten.sprechtext`
   über den gewohnten Weg — am einfachsten als Zuruf „Lies mir den Überblick vor“ an den
   Server (dann spricht Sarvis ihn mit seiner Stimme; das Werkzeug baut nichts neu).
3. **Optional, Einstellung (Vorgabe aus):** „Beim Entsperren vorlesen“ — einmal je Überblick,
   nur wenn er jünger als 3 Stunden ist.

## Zum Testen

Zuruf „Gib mir meinen Überblick“ baut ihn sofort (ohne Push) und legt das Blatt auf. Der
Zeitplan-Eintrag lässt sich nur zur echten Zeit auslösen.

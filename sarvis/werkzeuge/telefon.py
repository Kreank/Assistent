"""Anrufe: was der Anrufbeantworter notiert hat (seit 05.12.2026).

Angenommen und gefuehrt wird ein Anruf vom eigenen Dienst sarvis-telefon --
NICHT von Sarvis. Hier liest Sarvis nur die fertigen Notizen
(/srv/data/sarvis/telefon/anrufe.jsonl, geschrieben von netz/telefon.py).

Regel 5a (Sascha, 04.12.): Die Rufnummer gehoert IMMER dazu -- auch bei
Kontakten, und bei unterdrueckter Nummer ausdruecklich. Auf dem Blatt ist
sie ein tel:-Link zum Zurueckrufen.
"""
import time

from claude_agent_sdk import tool

from .. import anzeige as anzeige_modul
from ..netz import telefon as bruecke


def _zeile(e: dict) -> str:
    wann = bruecke.zeit_text(e.get("zeit", 0))
    wer = bruecke.wer_text(e)
    if e.get("art") == "werbung":
        return f"{wann} — {wer}: Werbung, abgewimmelt."
    s = f"{wann} — {wer}"
    if e.get("dringend"):
        s += " — DRINGEND"
    s += f": {e.get('worum') or 'keine Nachricht'}"
    if e.get("rueckruf"):
        s += " (Rückruf erbeten)"
    w = bruecke.wortlaut(e.get("id", ""))
    if w:
        s += "\n   Wortlaut des Anrufers: " + " / ".join(w)
    return s


def _blatt(liste: list[dict]) -> str:
    zeilen = ["| Wann | Wer | Worum | |", "|---|---|---|---|"]
    werbung = [e for e in liste if e.get("art") == "werbung"]
    for e in liste:
        if e.get("art") == "werbung":
            continue
        nummer = bruecke.nummer_lesbar(e.get("nummer") or "")
        wer = e.get("name") or ""
        if nummer:
            ruf = "+" + bruecke.nummer_normal(e["nummer"])
            wer = (f"{wer}<br>" if wer else "") + f"[{nummer}](tel:{ruf})"
        else:
            wer = (wer + " " if wer else "") + "Nummer unterdrückt"
        worum = (("**Dringend:** " if e.get("dringend") else "")
                 + (e.get("worum") or "keine Nachricht")
                 + (" — *Rückruf erbeten*" if e.get("rueckruf") else ""))
        zeilen.append(f"| {bruecke.zeit_text(e['zeit'])} | {wer} | "
                      f"{worum.replace('|', '/')} | |")
    text = "\n".join(zeilen) if len(zeilen) > 2 else "Keine Nachrichten."
    # Darunter der volle Wortlaut je Anruf (08.12.2026): Die Zusammenfassung
    # laesst Details weg (Nummern, Namen) -- der Wortlaut nicht.
    for e in liste:
        w = bruecke.wortlaut(e.get("id", "")) if e.get("art") != "werbung" else []
        if w:
            text += (f"\n\n**Wortlaut {bruecke.zeit_text(e['zeit'])} — "
                     f"{bruecke.wer_text(e)}:**\n\n"
                     + "\n\n".join(f"> {z}" for z in w))
    if werbung:
        nummern = ", ".join(
            (f"[{bruecke.nummer_lesbar(e['nummer'])}](tel:+{bruecke.nummer_normal(e['nummer'])})"
             if e.get("nummer") else "unterdrückt") for e in werbung)
        text += f"\n\n**Werbung abgewimmelt ({len(werbung)}):** {nummern}"
    return text


def werkzeuge(protokoll=None, leuchten=None) -> list:

    @tool(
        "anrufe_zeigen",
        "Zeigt, wer angerufen hat, während Sascha nicht rangegangen ist — "
        "die Notizen des Anrufbeantworters (Name aus den Kontakten, Nummer, "
        "worum es ging, Rückrufwunsch, Werbung). Benutze das bei 'hat "
        "jemand angerufen', 'verpasste Anrufe', 'wer wollte was'. Nenne "
        "beim Vorlesen IMMER die Nummer mit, auch bei bekannten Namen. "
        "Zu jedem Anruf (bis 30 Tage) kommt der volle Wortlaut des "
        "Anrufers mit -- nimm ihn bei 'was genau hat er gesagt', und gib "
        "Nummern, Namen und Termine daraus genau wieder. "
        "Nur lesen: Den Anrufbeantworter steuerst du hiermit nicht.",
        {"type": "object", "properties": {
            "tage": {"type": "number",
                     "description": "Wie weit zurück, Standard 2 Tage."}}},
    )
    async def anrufe_zeigen(args):
        tage = float(args.get("tage") or 2)
        liste = bruecke.anrufe(seit=time.time() - tage * 86400, anzahl=40)
        if not liste:
            return {"content": [{"type": "text", "text":
                    f"In den letzten {tage:g} Tagen hat der Anrufbeantworter "
                    "keinen Anruf angenommen."}]}
        sicht = anzeige_modul.aktuelle()
        if sicht.ueber_netz():
            sicht.blatt("anrufe", sorte="markdown", titel="Anrufe",
                        inhalt=_blatt(liste), sekunden=900.0)
        return {"content": [{"type": "text", "text":
                "\n".join(_zeile(e) for e in liste)
                + "\n(Blatt 'Anrufe' mit Rückruf-Links liegt in der App.)"}]}

    return [anrufe_zeigen]

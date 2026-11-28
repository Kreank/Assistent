"""Einmalig: alte Kachel-Eintraege im Verlauf in Markdown-Blaetter wandeln.

    docker compose exec -T sarvis python einsatz/kacheln_umwandeln.py [--tun]

Ohne --tun wird nur gezeigt, was entstuende. Mit --tun wird vorher eine
Sicherung der Datenbank neben sie gelegt (gespraeche.db.vor-kacheln).

Am 28.11.2026 sind die Kacheln entfallen. Damit eine Oberflaeche ihre
Kachel-Darstellung loeschen kann, ohne dass alte Verlaufseintraege
verschwinden, bekommt jeder dieselbe id und dieselbe Zeit, aber die
Sorte "blatt" mit Markdown-Inhalt.
"""
import json
import shutil
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sarvis import config  # noqa: E402

DB = config.DATEN / "gespraeche.db"


def zelle(x) -> str:
    return str(x if x is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def markdown(d: dict) -> str:
    form = str(d.get("form") or "liste")
    punkte = [p for p in (d.get("punkte") or []) if isinstance(p, dict)]
    z = []
    if d.get("gross"):
        z += [f"**{d['gross']}**", ""]
    if form == "text":
        for p in punkte:
            z += [str(p.get("text") or ""), ""]
    elif form == "blasen":
        for p in punkte:
            wer = "Du" if p.get("von_mir") else "Gegenüber"
            zeit = f" ({p['wert']})" if p.get("wert") else ""
            z.append(f"- **{wer}**{zeit}: {p.get('text') or ''}")
    elif form == "vergleich":
        sp = list(d.get("spalten") or []) + ["", ""]
        z += [f"| | {zelle(sp[0])} | {zelle(sp[1])} |", "|---|---:|---:|"]
        z += [f"| {zelle(p.get('text'))} | {zelle(p.get('wert'))} | {zelle(p.get('wert2'))} |"
              for p in punkte]
    elif form == "kategorien":
        gruppe = None
        for p in punkte:
            if p.get("gruppe") != gruppe:
                gruppe = p.get("gruppe")
                z += ["", f"**{gruppe or 'Sonstiges'}**", ""]
            wert = f" — {p['wert']}" if p.get("wert") else ""
            z.append(f"- {p.get('text') or ''}{wert}")
    elif form in ("fluss", "ablauf"):
        z += ["| Von | Nach | Posten | Wert |", "|---|---|---|---:|"] if form == "fluss" else []
        for i, p in enumerate(punkte, 1):
            if form == "fluss":
                z.append(f"| {zelle(p.get('von'))} | {zelle(p.get('nach'))} | "
                         f"{zelle(p.get('text'))} | {zelle(p.get('wert'))} |")
            else:
                weg = f" (nach {p['von']})" if p.get("von") else ""
                weiter = f" → {p['nach']}" if p.get("nach") else ""
                z.append(f"{i}. {p.get('text') or ''}{weg}{weiter}")
    else:                                   # liste, balken, torte
        if any(p.get("wert") for p in punkte):
            z += ["| | |", "|---|---:|"]
            z += [f"| {zelle(p.get('text'))} | {zelle(p.get('wert'))} |" for p in punkte]
        else:
            z += [f"- {p.get('text') or ''}" for p in punkte]
    weg = int(d.get("weggelassen") or 0)
    if weg:
        z += ["", f"*… und {weg} weitere*"]
    if d.get("stand"):
        z += ["", f"*{d['stand']}*"]
    return "\n".join(z).strip()


def main() -> int:
    tun = "--tun" in sys.argv
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    zeilen = db.execute("select * from eintraege where sorte='kachel'").fetchall()
    print(f"{len(zeilen)} Kachel-Einträge")
    if tun and zeilen:
        db.close()
        shutil.copy2(DB, DB.with_name(DB.name + ".vor-kacheln"))
        db = sqlite3.connect(DB)
        db.row_factory = sqlite3.Row
    for r in zeilen:
        d = json.loads(r["daten"] or "{}")
        titel = str(d.get("kopf") or r["text"] or "Übersicht")
        inhalt = markdown(d)
        neu = {"kennung": f"kachel-{r['id']}", "sorte": "markdown",
               "titel": titel, "adresse": "", "inhalt": inhalt, "datei": "",
               "bytes": len(inhalt.encode("utf-8"))}
        print(f"\n--- {r['id']} · {titel} ({d.get('form') or 'liste'})\n{inhalt[:400]}")
        if tun:
            db.execute("update eintraege set sorte='blatt', text=?, daten=? where id=?",
                       (titel, json.dumps(neu, ensure_ascii=False), r["id"]))
            spalten = [s[1] for s in db.execute("pragma table_info(ablage)")]
            werte = {"schluessel": f"md-{r['id']}", "sorte": "markdown",
                     "titel": titel, "bytes": neu["bytes"], "inhalt": inhalt,
                     "faden": r["faden"], "eintrag": r["id"], "zeit": r["zeit"],
                     "seit": r["zeit"], "geaendert": r["zeit"]}
            nimm = [s for s in spalten if s in werte]
            db.execute(f"insert or replace into ablage ({','.join(nimm)}) "
                       f"values ({','.join('?' * len(nimm))})",
                       [werte[s] for s in nimm])
    if tun:
        db.commit()
        print("\nUmgewandelt. Sicherung: gespraeche.db.vor-kacheln")
    else:
        print("\nNur gezeigt. Mit --tun wird umgewandelt.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

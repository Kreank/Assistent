"""Prüfstand Grundriss-Modus (30.11.2026): künstliches Paket mit bekannten Maßen.

L-Raum 4,20 x 3,60 mit Ausschnitt 1,50 x 1,20, um 23° gedreht, Boden bei y=-1,37,
Tipps mit ±1 cm Rauschen. Tür lichte 0,809 x 1,97 (86er), Fenster 1,20 breit, Brüstung 0,90,
Sturz 2,10, Deckenpunkt 2,48. Optional --referenz: Maß aus der Vorschau.
Aufruf (im Container): python einsatz/pruef/raumscan_grundriss_test.py [--referenz]
"""
import io, json, math, sys, zipfile
from pathlib import Path
import numpy as np
sys.path.insert(0, ".")
from sarvis.netz import raumscan
from sarvis.raum import grundriss as g

rng = np.random.default_rng(7)
BY, W = -1.37, math.radians(23)
poly = [(0, 0), (4.2, 0), (4.2, 2.4), (2.7, 2.4), (2.7, 3.6), (0, 3.6)]   # Plan, Meter


def welt(x, z, h=0.0, rauschen=0.01):
    x += rng.normal(0, rauschen); z += rng.normal(0, rauschen)
    c, s = math.cos(W), math.sin(W)
    return [round(c * x - s * z + 1.1, 4), round(BY + h, 4), round(s * x + c * z - 0.6, 4)]


def paket(referenz=False) -> bytes:
    m = {"format": "raumscan/1", "modus": "grundriss",
         "geraet": {"modell": "Prüfstand"}, "aufnahme": {"start": "2026-11-30T12:00:00+01:00"},
         "vorgaben": {"raumart": "wohnen", "gebaeude": "neubau", "waende": "gerade", "decke_abgehaengt": False},
         "boden": {"y": BY, "quelle": "gestellt"},
         "umriss": {"geschlossen": True, "punkte": [welt(x, z) for x, z in poly]},
         "decke": {"punkte": [welt(0, 0, 2.48)]},
         "oeffnungen": [
             {"art": "tuer", "links": welt(1.0, 0), "rechts": welt(1.809, 0), "oben": welt(1.4, 0, 1.97)},
             {"art": "fenster", "links": welt(0, 1.2), "rechts": welt(0, 2.4),
              "unten": welt(0, 1.8, 0.90), "oben": welt(0, 1.8, 2.10)}],
         "bilder": [], "ebenen": [], "punkte": []}
    if referenz:
        m["referenz"] = {"kante": 0, "laenge_m": 4.20}
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("manifest.json", json.dumps(m))
    return b.getvalue()


def versatz() -> bytes:
    """Flur 30.11.: rechte Wand springt 22 cm hinaus, 83 cm mit Tuer, 22 cm zurueck,
    noch 58 cm bis zur Ecke. Soll: Umriss wie getippt, KEIN Schacht."""
    pv = [(0, 0), (1.2, 0), (1.2, 0.58), (1.42, 0.58), (1.42, 1.41), (1.2, 1.41), (1.2, 3.55), (0, 3.55)]
    m = {"format": "raumscan/1", "modus": "grundriss", "boden": {"y": BY, "quelle": "gestellt"},
         "umriss": {"geschlossen": True, "punkte": [welt(x, z, rauschen=0.005) for x, z in pv]},
         "oeffnungen": [{"art": "tuer", "links": welt(1.42, 0.58), "rechts": welt(1.42, 1.41)}],
         "bilder": []}
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("manifest.json", json.dumps(m))
    return b.getvalue()


if __name__ == "__main__":
    v = Path("/tmp/pruef/versatz"); v.mkdir(parents=True, exist_ok=True)
    (v / "paket.zip").write_bytes(versatz())
    rv = g.rechnen(v / "paket.zip", v / "out", "versatz")
    print("Versatz:", [w["laenge"] for w in rv["waende"]], "Bauteile:", [b["art"] for b in rv["bauteile"]],
          "Soll 8 Wände (1,20/0,58/0,22/0,83/0,22/2,14/1,20/3,55), keine Bauteile")
    aus = Path("/tmp/pruef/grundriss"); aus.mkdir(parents=True, exist_ok=True)
    (aus / "paket.zip").write_bytes(paket("--referenz" in sys.argv))
    print("Prüfung:", json.dumps(raumscan.pruefen(aus / "paket.zip"), ensure_ascii=False))
    r = g.rechnen(aus / "paket.zip", aus / "out", "grundriss")
    print("Wände:", [(w["id"], w["laenge"]) for w in r["waende"]], "Soll 4,20/2,40/1,50/1,20/2,70/3,60")
    print("Höhe:", r["raumhoehe"], r["raumhoehe_gemessen"], "Soll 2,48")
    print("Öffnungen:", [(o["art"], o["wand"], o.get("norm"), o["breite"], o["hoehe"], o["bruestung"]) for o in r["oeffnungen"]],
          "Soll Tür 86er 0,81/1,97, Fenster 1,20/1,20/0,90")
    print("Herkunft:", r["_herkunft"])

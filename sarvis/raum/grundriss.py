"""Aus einem Raumscan-Paket (raumscan/1) eine Raumbeschreibung (raum/1) rechnen.

Seit 29.11.2026. Formate:
  einsatz/RAUMSCAN-FORMAT.md                         was die App schickt
  /srv/storage/projects/werkraum/raumscan/RAUM-FORMAT.md   was hier herauskommt

Reine Geometrie, keine KI ausser dem kleinen Erkennungsmodell (erkennen.py):
  1. Boden finden (ARCore-Ebene, sonst angetippte Ecken, sonst Kamerahoehe)
  2. Tiefenbilder in eine Punktwolke heben (Weltkoordinaten, Meter)
  3. Hauptrichtung der Waende bestimmen und den Grundriss daran ausrichten
  4. Waende: angetippte Ecken > Spitzen im Punkt-Histogramm > ARCore-Wandebenen
  5. Hindernisse ueber dem Boden = Moebel; Namen vom Erkennungsmodell
  6. Tueren/Fenster aus angetippten Punkten (zwei Tipps = gemessene Breite)

Koordinaten ARCore-Welt: Meter, +Y oben. Grundriss: x/y in Metern, y = -Z,
dann um die Hauptrichtung gedreht, Ursprung an der linken unteren Ecke.
"""
from __future__ import annotations

import io
import json
import logging
import math
import zipfile
from pathlib import Path

import numpy as np
from scipy import ndimage as nd

log = logging.getLogger("sarvis.raum")

ZELLE = 0.05                 # Rastergroesse fuer Histogramme/Belegung (m)
TUER_BREITE = 0.885          # Norm-Rohbaumass, wenn nur ein Tipp
TUER_HOEHE = 2.01
FENSTER_BREITE = 1.00
FENSTER_HOEHE = 1.20
FENSTER_BRUESTUNG = 0.90
RAUMHOEHE_VORGABE = 2.50
MOEBEL_WANDRAND = 0.2        # Punkte naeher an der Wand gehoeren zur Wand (verwaschen)
MOEBEL_MAX_M = 3.2           # laengere Bloecke sind Wandreste
WAND_ABSTAND = 0.12          # Moebel naeher als das an der Wand gelten als Wand
KONFIDENZ_MIN = 120          # 0..255, ARCore-Rohtiefe

# Uebliche Groessen, wenn ein Moebel nur im Bild erkannt wurde (b, t, h)
VORGABE_MASSE = {
    "sofa": (2.0, 0.9, 0.85), "sessel": (0.85, 0.85, 0.9), "bett": (1.6, 2.05, 0.5),
    "tisch": (1.4, 0.85, 0.75), "stuhl": (0.45, 0.5, 0.9), "tv": (1.2, 0.08, 0.7),
    "pflanze": (0.45, 0.45, 1.0), "kuehlschrank": (0.6, 0.65, 1.8),
    "herd": (0.6, 0.6, 0.9), "spuele": (0.8, 0.6, 0.9), "wc": (0.38, 0.6, 0.4),
    "waschbecken": (0.6, 0.45, 0.85), "badewanne": (1.7, 0.75, 0.6), "dusche": (0.9, 0.9, 2.0),
    "heizkoerper": (0.8, 0.1, 0.6), "schrank": (1.0, 0.6, 2.0), "sonstig": (0.6, 0.6, 0.85),
}

# --- Vorab-Angaben aus der App (seit 29.11. abends) --------------------------
# Was jeder ohne Messgeraet weiss, muss der Server nicht schaetzen.
GEBAEUDE_HOEHE = {"altbau": 3.0, "neubau": 2.5}      # typische lichte Raumhoehe
ABHAENGUNG_VORGABE = 0.20
RAUMARTEN = {"bad", "kueche", "wohnen", "schlafen", "flur", "buero", "kinder", "abstellraum", "sonstig"}


def vorgaben(paket) -> dict:
    v = dict(paket.m.get("vorgaben") or {})
    aus = {"gebaeude": v.get("gebaeude") if v.get("gebaeude") in GEBAEUDE_HOEHE else None,
           "waende": "schief" if v.get("waende") == "schief" else "gerade",
           "decke_abgehaengt": v.get("decke_abgehaengt") if isinstance(v.get("decke_abgehaengt"), bool) else None,
           "abhaengung_m": None,
           "raumart": v.get("raumart") if v.get("raumart") in RAUMARTEN else None}
    try:
        cm = float(v.get("abhaengung_cm"))
        if 3 <= cm <= 150:
            aus["abhaengung_m"] = cm / 100
    except (TypeError, ValueError):
        pass
    return aus
NAMEN = {
    "sofa": "Sofa", "sessel": "Sessel", "bett": "Bett", "schrank": "Schrank",
    "regal": "Regal", "kommode": "Kommode", "tisch": "Tisch",
    "schreibtisch": "Schreibtisch", "stuhl": "Stuhl", "tv": "Fernseher",
    "pflanze": "Pflanze", "kuehlschrank": "Kühlschrank", "herd": "Herd",
    "spuele": "Spüle", "wc": "WC", "waschbecken": "Waschbecken",
    "badewanne": "Badewanne", "dusche": "Dusche", "heizkoerper": "Heizkörper",
    "sonstig": "Möbel",
}


# --- kleine Geometrie -------------------------------------------------------

def quat_matrix(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


class Plan:
    """Welt (X, Y, Z) <-> Grundriss (x, y) und Hoehe ueber Boden."""

    def __init__(self, winkel: float, boden_y: float, versatz=(0.0, 0.0)):
        self.c, self.s = math.cos(winkel), math.sin(winkel)
        self.boden_y = boden_y
        self.versatz = np.array(versatz, float)
        self.winkel = winkel

    def nach_plan(self, pkt):
        """pkt: (..., 3) Welt -> (..., 2) Plan."""
        p = np.asarray(pkt, float)
        a, b = p[..., 0], -p[..., 2]
        x = a * self.c + b * self.s
        y = -a * self.s + b * self.c
        return np.stack([x, y], -1) - self.versatz

    def hoehe(self, pkt):
        return np.asarray(pkt, float)[..., 1] - self.boden_y

    def richtung(self, vek):
        """Welt-Richtungsvektor -> Plan-Richtung (2D, nicht normiert)."""
        v = np.asarray(vek, float)
        a, b = v[..., 0], -v[..., 2]
        return np.stack([a * self.c + b * self.s, -a * self.s + b * self.c], -1)


# --- Paket lesen --------------------------------------------------------------

class Paket:
    def __init__(self, pfad: Path):
        self.z = zipfile.ZipFile(pfad)
        self.m = json.loads(self.z.read("manifest.json"))
        self.bilder = [b for b in self.m.get("bilder") or []
                       if b.get("tracking") == "TRACKING" and b.get("pose")]
        aufn = (self.m.get("aufnahme") or {}).get("kamera") or {}
        self.sensor = int(aufn.get("sensor_ausrichtung") or 0) % 360
        # Konfidenz gehoert nur zur ROHtiefe. Bei "automatisch" (geglaettet)
        # legt die App trotzdem die Roh-Konfidenz bei -- die ist dort, wo die
        # Glaettung aufgefuellt hat, 0. Danach zu filtern hiesse, fast alle
        # guten Punkte zu verwerfen (App a0a7004, 29.11.2026).
        self.konfidenz_nutzen = (self.m.get("aufnahme") or {}).get("tiefe") == "roh"

    def bild(self, b):
        from PIL import Image
        return Image.open(io.BytesIO(self.z.read(b["datei"]))).convert("RGB")

    def tiefe(self, b):
        t = b.get("tiefe")
        if not t:
            return None, None
        try:
            roh = self.z.read(t["datei"])
        except KeyError:
            return None, None
        w, h = int(t["breite"]), int(t["hoehe"])
        if len(roh) != w * h * 2:
            return None, None
        d = np.frombuffer(roh, "<u2").reshape(h, w).astype(np.float32) / 1000.0
        k = None
        if t.get("konfidenz") and self.konfidenz_nutzen:
            try:
                kr = self.z.read(t["konfidenz"])
                if len(kr) == w * h:
                    k = np.frombuffer(kr, np.uint8).reshape(h, w)
            except KeyError:
                pass
        return d, k


def kamera(b):
    R = quat_matrix([float(v) for v in b["pose"]["q"]])
    t = np.array([float(v) for v in b["pose"]["t"]])
    return R, t


def strahl(b, u, v):
    """Pixel im CPU-Bild -> (Ursprung, Richtung) in Weltkoordinaten."""
    i = b["intrinsik"]
    R, t = kamera(b)
    d = np.array([(u - i["cx"]) / i["fx"], -(v - i["cy"]) / i["fy"], -1.0])
    d = R @ d
    return t, d / np.linalg.norm(d)


def punktwolke(paket: Paket, schritt: int = 2, hoechstens: int = 120):
    """Alle Tiefenbilder -> (N, 3) Weltpunkte + Index des Bildes je Punkt."""
    mit = [b for b in paket.bilder if b.get("tiefe")]
    if len(mit) > hoechstens:
        mit = [mit[int(i)] for i in np.linspace(0, len(mit) - 1, hoechstens)]
    alle, herkunft = [], []
    for b in mit:
        d, k = paket.tiefe(b)
        if d is None:
            continue
        h, w = d.shape
        i = b["intrinsik"]
        sx, sy = w / float(b["breite"]), h / float(b["hoehe"])
        fx, fy, cx, cy = i["fx"] * sx, i["fy"] * sy, i["cx"] * sx, i["cy"] * sy
        vv, uu = np.mgrid[0:h:schritt, 0:w:schritt]
        dd = d[::schritt, ::schritt]
        gut = (dd > 0.2) & (dd < 8.0)
        if k is not None:
            gut &= k[::schritt, ::schritt] >= KONFIDENZ_MIN
        uu, vv, dd = uu[gut] + 0.5, vv[gut] + 0.5, dd[gut]
        p = np.stack([(uu - cx) / fx * dd, -(vv - cy) / fy * dd, -dd], -1)
        R, t = kamera(b)
        alle.append(p @ R.T + t)
        herkunft.append(np.full(len(p), paket.bilder.index(b)))
    if not alle:
        return np.zeros((0, 3)), np.zeros(0, int)
    return np.concatenate(alle), np.concatenate(herkunft)


# --- Schritt 1: Boden --------------------------------------------------------

def boden_finden(paket: Paket, wolke):
    # Grundriss-Modus (30.11.): Bodenhoehe kommt fest aus der App (Handy hochkant gestellt)
    b = paket.m.get("boden") or {}
    if isinstance(b.get("y"), (int, float)):
        return float(b["y"]), str(b.get("quelle") or "app")
    ebenen = [e for e in paket.m.get("ebenen") or [] if e.get("art") == "boden"]
    if ebenen:
        groesste = max(ebenen, key=lambda e: float(e.get("flaeche_m2") or 0))
        # der tiefste grosse Boden (Teppich/Tisch sind "sonstig")
        kandidaten = [e for e in ebenen
                      if float(e.get("flaeche_m2") or 0) >= 0.3 * float(groesste.get("flaeche_m2") or 0)]
        e = min(kandidaten, key=lambda e: float(e["pose"]["t"][1]))
        return float(e["pose"]["t"][1]), "ebene"
    ecken = [p for p in paket.m.get("punkte") or [] if p.get("art") == "ecke"]
    if ecken:
        return float(np.median([p["position"][1] for p in ecken])), "ecken"
    if len(wolke) > 500:
        return float(np.percentile(wolke[:, 1], 1)), "tiefe"
    hoehen = [float(b["pose"]["t"][1]) for b in paket.bilder]
    return (float(np.median(hoehen)) - 1.45 if hoehen else 0.0), "geschaetzt"


# --- Schritt 3: Hauptrichtung -------------------------------------------------

def _schaerfe(xy, winkel):
    c, s = math.cos(winkel), math.sin(winkel)
    x = xy[:, 0] * c + xy[:, 1] * s
    y = -xy[:, 0] * s + xy[:, 1] * c
    wert = 0.0
    for v in (x, y):
        hist, _ = np.histogram(v, bins=max(8, int((v.max() - v.min()) / ZELLE) + 1))
        p = hist[hist > 0] / hist.sum()
        wert += float((p * p).sum())      # konzentrierter = schaerfer
    return wert


def hauptrichtung(paket: Paket, wolke, boden_y):
    # a) ARCore-Wandebenen: Normale = lokale Y-Achse der Ebene
    gewicht = np.zeros(90)
    for e in paket.m.get("ebenen") or []:
        if e.get("art") != "wand":
            continue
        n = quat_matrix(e["pose"]["q"]) @ np.array([0, 1.0, 0])
        a, b = n[0], -n[2]
        if abs(a) + abs(b) < 1e-6:
            continue
        w = int(round(math.degrees(math.atan2(b, a)))) % 90
        poly = e.get("polygon") or []
        laenge = 1.0
        if poly:
            xs = [p[0] for p in poly]
            laenge = max(xs) - min(xs) if xs else 1.0
        gewicht[w] += max(0.3, laenge)
    # b) Punktwolke auf Wandhoehe: Winkel suchen, bei dem die Histogramme
    #    am schaerfsten sind
    if len(wolke) > 2000:
        h = wolke[:, 1] - boden_y
        wand = wolke[(h > 0.4) & (h < 2.0)]
        if len(wand) > 20000:
            wand = wand[np.random.default_rng(0).choice(len(wand), 20000, replace=False)]
        if len(wand) > 1000:
            xy = np.stack([wand[:, 0], -wand[:, 2]], -1)
            werte = np.array([_schaerfe(xy, math.radians(g)) for g in range(90)])
            werte = werte / werte.max()
            gewicht = gewicht / (gewicht.max() or 1) + werte
    if gewicht.max() <= 0:
        return 0.0, False
    # Glatt ueber den Ring 0..89 und das Maximum nehmen
    glatt = sum(np.roll(gewicht, k) * f for k, f in ((-1, .5), (0, 1), (1, .5)))
    return math.radians(int(glatt.argmax())), True


# --- Schritt 4: Waende --------------------------------------------------------

def _spitzen(werte, zellen, min_anteil=0.25):
    """Positionen deutlicher Spitzen in einem 1D-Histogramm."""
    if len(werte) < 50:
        return []
    lo, hi = werte.min(), werte.max()
    n = max(4, int((hi - lo) / ZELLE) + 1)
    hist, kanten = np.histogram(werte, bins=n)
    glatt = np.convolve(hist, [0.25, 0.5, 0.25], "same")
    grenze = glatt.max() * min_anteil
    # Die Wand liegt am RAND der Werte -- Randfaecher muessen mitzaehlen
    rand = np.concatenate([[-1], glatt, [-1]])
    aus = []
    for i in range(n):
        if glatt[i] >= grenze and glatt[i] >= rand[i] and glatt[i] >= rand[i + 2]:
            # Feinlage: Mittel der Punkte im Fach +- ein Fach (statt Fachmitte)
            m = (kanten[i] + kanten[i + 1]) / 2
            nah = werte[np.abs(werte - m) < 1.5 * ZELLE]
            aus.append((float(np.median(nah)) if len(nah) else m, float(glatt[i])))
    return aus


def waende_rechteck(plan: Plan, wolke, paket: Paket, kameras_xy):
    """Rechteckiger Raum: aussenliegende Wandspitzen je Achse.

    Rueckgabe: (x0, x1, y0, y1), {seite: gemessen?}
    """
    gemessen = {"links": False, "rechts": False, "unten": False, "oben": False}
    grenzen = {}
    h = plan.hoehe(wolke) if len(wolke) else np.zeros(0)
    wand = plan.nach_plan(wolke[(h > 0.3) & (h < 2.1)]) if len(wolke) else np.zeros((0, 2))
    # Ausdehnung der Szene: Punktwolke, sonst Bodenebenen, sonst Kameraweg
    flaeche = []
    for e in paket.m.get("ebenen") or []:
        if e.get("art") != "boden" or not e.get("polygon"):
            continue
        R = quat_matrix(e["pose"]["q"])
        t = np.array(e["pose"]["t"], float)
        pts = np.array([[p[0], 0.0, p[1]] for p in e["polygon"]]) @ R.T + t
        flaeche.append(plan.nach_plan(pts))
    alle = [p for p in (wand, *flaeche, kameras_xy) if len(p)]
    if not alle:
        return None, gemessen
    ges = np.concatenate(alle)
    ausdehnung = (np.percentile(ges[:, 0], 1), np.percentile(ges[:, 0], 99),
                  np.percentile(ges[:, 1], 1), np.percentile(ges[:, 1], 99))
    for achse, (klein, gross) in ((0, ("links", "rechts")), (1, ("unten", "oben"))):
        lo, hi = ausdehnung[achse * 2], ausdehnung[achse * 2 + 1]
        mitte = np.median(kameras_xy[:, achse]) if len(kameras_xy) else (lo + hi) / 2
        # Jede Seite fuer sich: Die Wand hinter dem Handy liefert viel mehr
        # Punkte als die gegenueber (Naehe = Dichte). Eine gemeinsame
        # Schwelle siebte die ferne Wand aus (Pruefstand 29.11.2026).
        v = wand[:, achse] if len(wand) else np.zeros(0)
        links = _spitzen(v[v < mitte], None, 0.3) if (v < mitte).sum() else []
        rechts = _spitzen(v[v > mitte], None, 0.3) if (v > mitte).sum() else []
        # die aeusserste deutliche Spitze ist die Wand (davor stehen Moebel)
        if links:
            grenzen[klein] = min(links, key=lambda s: s[0])[0]
            gemessen[klein] = True
        else:
            grenzen[klein] = lo
        if rechts:
            grenzen[gross] = max(rechts, key=lambda s: s[0])[0]
            gemessen[gross] = True
        else:
            grenzen[gross] = hi
    # ARCore-Wandebenen als zweite Quelle, wo die Tiefe nichts fand
    for e in paket.m.get("ebenen") or []:
        if e.get("art") != "wand":
            continue
        c = plan.nach_plan(np.array(e["pose"]["t"], float))
        n = plan.richtung(quat_matrix(e["pose"]["q"]) @ np.array([0, 1.0, 0]))
        if abs(n[0]) > abs(n[1]):     # Wand quer zur x-Achse
            seite = "links" if c[0] < (grenzen["links"] + grenzen["rechts"]) / 2 else "rechts"
            wert = c[0]
        else:
            seite = "unten" if c[1] < (grenzen["unten"] + grenzen["oben"]) / 2 else "oben"
            wert = c[1]
        if not gemessen[seite]:
            grenzen[seite] = wert
            gemessen[seite] = True
    return (grenzen["links"], grenzen["rechts"], grenzen["unten"], grenzen["oben"]), gemessen


# --- Schritt 3b: Umriss aus der Punktwolke (seit 29.11.2026) -------------------
# Erste echte Aufnahme: angetippte Ecken waren unbrauchbar (Mitte der Wand,
# verschiedene Hoehen, 19 Stueck) -> Umriss kommt jetzt aus den Wandpunkten.
# Innenraum = vom Kameraweg aus erreichbare Flaeche zwischen den Waenden;
# Kandidatenlinien = Spitzen der Wandpunkte je Achse; Linien, die kaum
# etwas erklaeren, fallen weg; uebrig bleibt ein rechtwinkliges Polygon
# (Rechteck, L, U ...).
NISCHE_MAX = 0.8             # schmalere Einbuchtungen gelten als Moebel
LINIE_SCHWELLE_M2 = 1.2      # Linie bleibt, wenn sie mehr als das an Flaeche erklaert (0,6 war bei echten Daten zu unruhig)

def _linien(werte, lo, hi, min_anteil=0.12, abstand=0.35):
    n = int((hi - lo) / ZELLE) + 1
    hist, kanten = np.histogram(werte, bins=n, range=(lo, lo + n * ZELLE))
    gl = np.convolve(hist, [0.25, 0.5, 0.25], "same")
    grenze = gl.max() * min_anteil
    kand = []
    for i in range(1, n - 1):
        if gl[i] >= grenze and gl[i] >= gl[i - 1] and gl[i] >= gl[i + 1]:
            m = (kanten[i] + kanten[i + 1]) / 2
            nah = werte[np.abs(werte - m) < 1.5 * ZELLE]
            kand.append((float(np.median(nah)), float(gl[i])))
    kand.sort(key=lambda k: -k[1])
    aus = []
    for v, s in kand:
        if all(abs(v - a) >= abstand for a, _ in aus):
            aus.append((v, s))
    return sorted(aus)


def _bis_zur_decke(hoch_xy, xs, ys, i, j, nachbarn) -> bool:
    """Hat die Einbuchtung (Zelle i, j) an ihrer Innenkante Wandpunkte ueber
    2,25 m? Dann ist sie gemauert (Schacht/Vorsprung), kein Schrank -- ueber
    einem Schrank sieht man durch auf die Wand dahinter."""
    if hoch_xy is None or not len(hoch_xy):
        return False
    for a, b in nachbarn:
        if a != i:          # Innenkante senkrecht
            x = xs[i] if a < i else xs[i + 1]
            sel = (np.abs(hoch_xy[:, 0] - x) < 0.1) & (hoch_xy[:, 1] > ys[j] + 0.1) & (hoch_xy[:, 1] < ys[j + 1] - 0.1)
        else:
            y = ys[j] if b < j else ys[j + 1]
            sel = (np.abs(hoch_xy[:, 1] - y) < 0.1) & (hoch_xy[:, 0] > xs[i] + 0.1) & (hoch_xy[:, 0] < xs[i + 1] - 0.1)
        if sel.sum() >= 40:
            return True
    return False


def umriss_aus_wolke(wand_xy, kameras_xy, hoch_xy=None, wand_h=None):
    """Rechtwinkliger Umriss (auch L/U-Form) aus Wandpunkten + Kameraweg.
    Rueckgabe (polygon Nx2, info) oder (None, grund)."""
    if len(wand_xy) < 2000 or len(kameras_xy) < 5:
        return None, "zu wenig Punkte"
    lo = np.percentile(wand_xy, 0.2, 0) - 1.0
    hi = np.percentile(wand_xy, 99.8, 0) + 1.0
    nx, ny = ((hi - lo) / ZELLE).astype(int) + 1
    hist, _, _ = np.histogram2d(wand_xy[:, 0], wand_xy[:, 1], bins=[nx, ny],
                                range=[[lo[0], lo[0] + nx * ZELLE], [lo[1], lo[1] + ny * ZELLE]])
    wand = hist >= max(3, np.percentile(hist[hist > 0], 60))
    if wand_h is not None and len(wand_h) == len(wand_xy):
        # Nur senkrechte Flaechen sind Wand: Tischplatten/Sitzflaechen haben
        # in ihrer Zelle kaum Hoehenunterschied (Pruefstand 29.11.: die Kamera
        # stand ueber dem Tisch, die Platte schloss sie ein).
        ix = ((wand_xy[:, 0] - lo[0]) / ZELLE).astype(int).clip(0, nx - 1)
        iy = ((wand_xy[:, 1] - lo[1]) / ZELLE).astype(int).clip(0, ny - 1)
        hmin = np.full((nx, ny), np.inf); hmax = np.full((nx, ny), -np.inf)
        np.minimum.at(hmin, (ix, iy), wand_h); np.maximum.at(hmax, (ix, iy), wand_h)
        # Spanne in der 5x5-Nachbarschaft (25 cm): einzelne Zellen haben oft
        # nur wenige Punkte
        hmax = nd.maximum_filter(np.where(np.isfinite(hmax), hmax, -9.0), size=5)
        hmin = nd.minimum_filter(np.where(np.isfinite(hmin), hmin, 9.0), size=5)
        wand &= (hmax - hmin) >= 0.15
    wand = nd.binary_closing(wand, iterations=2)
    ci = ((kameras_xy - lo) / ZELLE).astype(int)
    ci[:, 0] = ci[:, 0].clip(0, nx - 1); ci[:, 1] = ci[:, 1].clip(0, ny - 1)
    innen = None
    for r in (0.15, 0.25, 0.35, 0.5):
        k = max(1, int(r / ZELLE))
        frei = ~nd.binary_dilation(wand, iterations=k)
        lab, _ = nd.label(frei)
        ids = set(lab[ci[:, 0], ci[:, 1]].tolist()) - {0}
        if not ids:
            continue
        m = np.isin(lab, list(ids))
        if m[0].any() or m[-1].any() or m[:, 0].any() or m[:, -1].any():
            continue                      # laeuft nach aussen aus (Tuer offen)
        innen = nd.binary_fill_holes(nd.binary_dilation(m, iterations=k))
        break
    if innen is None:
        return None, "kein geschlossener Raum"
    # nur Wandpunkte nahe am Raum zaehlen fuer die Linien
    nahe = nd.binary_dilation(innen, iterations=int(0.4 / ZELLE))
    wi = ((wand_xy - lo) / ZELLE).astype(int)
    ok = (wi[:, 0] >= 0) & (wi[:, 0] < nx) & (wi[:, 1] >= 0) & (wi[:, 1] < ny)
    wi, wp = wi[ok], wand_xy[ok]
    wp = wp[nahe[wi[:, 0], wi[:, 1]]]
    ix, iy = np.nonzero(innen)
    ax0, ax1 = lo[0] + ix.min() * ZELLE, lo[0] + (ix.max() + 1) * ZELLE
    ay0, ay1 = lo[1] + iy.min() * ZELLE, lo[1] + (iy.max() + 1) * ZELLE
    xs = [v for v, _ in _linien(wp[:, 0], ax0 - 0.5, ax1 + 0.5)]
    ys = [v for v, _ in _linien(wp[:, 1], ay0 - 0.5, ay1 + 0.5)]
    # Raender sicherstellen
    if not xs or xs[0] > ax0 + 0.3: xs.insert(0, ax0)
    if xs[-1] < ax1 - 0.3: xs.append(ax1)
    if not ys or ys[0] > ay0 + 0.3: ys.insert(0, ay0)
    if ys[-1] < ay1 - 0.3: ys.append(ay1)
    gx, gy = set(xs), set(ys)

    def zellen(xs, ys):
        C = np.zeros((len(xs) - 1, len(ys) - 1), bool)
        fehl = 0
        for i in range(len(xs) - 1):
            a0, a1 = int((xs[i] - lo[0]) / ZELLE), int((xs[i + 1] - lo[0]) / ZELLE)
            for j in range(len(ys) - 1):
                b0, b1 = int((ys[j] - lo[1]) / ZELLE), int((ys[j + 1] - lo[1]) / ZELLE)
                blk = innen[max(a0, 0):max(a1, a0 + 1), max(b0, 0):max(b1, b0 + 1)]
                if not blk.size:
                    continue
                s = int(blk.sum())
                C[i, j] = s > blk.size * 0.3
                fehl += (blk.size - s) if C[i, j] else s
        return C, fehl * ZELLE * ZELLE

    # Linien weglassen, die kaum etwas erklaeren (Moebel, verwaschene Wand)
    C, fehl = zellen(xs, ys)
    while True:
        best = None
        for achse, L in ((0, xs), (1, ys)):
            for k in range(1, len(L) - 1):
                t = L[:k] + L[k + 1:]
                _, f = zellen(t, ys) if achse == 0 else zellen(xs, t)
                if best is None or f < best[0]:
                    best = (f, achse, k)
        if best is None or best[0] - fehl > LINIE_SCHWELLE_M2:
            break
        fehl = best[0]
        if best[1] == 0: xs = xs[:best[2]] + xs[best[2] + 1:]
        else: ys = ys[:best[2]] + ys[best[2] + 1:]
    C, fehl = zellen(xs, ys)
    # Schmale Einbuchtungen (< NISCHE_MAX) sind fast immer hohe Moebel an der
    # Wand (Schrank), kein Mauervorsprung: auffuellen.
    for i in range(C.shape[0]):
        for j in range(C.shape[1]):
            dx, dy = xs[i + 1] - xs[i], ys[j + 1] - ys[j]
            if not C[i, j] and min(dx, dy) < NISCHE_MAX and max(dx, dy) < 3.0:
                nachbarn = [(a, b) for a, b in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1))
                            if 0 <= a < C.shape[0] and 0 <= b < C.shape[1] and C[a, b]]
                if nachbarn and not _bis_zur_decke(hoch_xy, xs, ys, i, j, nachbarn):
                    C[i, j] = True
    lab, n = nd.label(C)
    if not n:
        return None, "keine Zellen"
    groesse = nd.sum(C, lab, range(1, n + 1))
    C = nd.binary_fill_holes(lab == (1 + int(np.argmax(groesse))))
    # Rand verfolgen: gerichtete Kanten gegen den Uhrzeiger um die Innenzellen
    kanten = {}
    I, J = C.shape
    def inn(i, j): return 0 <= i < I and 0 <= j < J and C[i, j]
    for i in range(I):
        for j in range(J):
            if not C[i, j]: continue
            if not inn(i, j - 1): kanten[(i, j)] = (i + 1, j)          # unten, nach rechts
            if not inn(i + 1, j): kanten[(i + 1, j)] = (i + 1, j + 1)  # rechts, nach oben
            if not inn(i, j + 1): kanten[(i + 1, j + 1)] = (i, j + 1)  # oben, nach links
            if not inn(i - 1, j): kanten[(i, j + 1)] = (i, j)          # links, nach unten
    start = min(kanten)
    weg, p = [start], kanten[start]
    while p != start and len(weg) < 10000:
        weg.append(p); p = kanten[p]
    # kollineare Punkte weg
    ecken = []
    for k in range(len(weg)):
        a, b, c = weg[k - 1], weg[k], weg[(k + 1) % len(weg)]
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) != 0:
            ecken.append(b)
    poly = np.array([[xs[i], ys[j]] for i, j in ecken], float)
    gemessen = []
    for k in range(len(ecken)):
        (i0, j0), (i1, j1) = ecken[k], ecken[(k + 1) % len(ecken)]
        gemessen.append(xs[i0] in gx if i0 == i1 else ys[j0] in gy)
    return poly, {"gemessen": gemessen, "flaeche_maske": float(innen.sum() * ZELLE * ZELLE)}


NAH_M = 0.12          # bis hierhin gilt eine Spitze als "an der Tipplinie"
KOPFHOEHE_M = 1.5     # Wandpunkte darueber: echte Wand, kein Moebel davor


def _wand_hinter(wand_xy, a, b, aussen, hinein=0.15, hinaus=0.8, wand_h=None, sperren=()):
    """Wandlage zur Kante a-b: aeusserste deutliche Spitze der Wandpunkte im
    Band [-hinein, +hinaus] (Meter, nach aussen positiv). Moebel vor der Wand
    (Schrank in der Ecke) liefern weiter innen eine Spitze -- die aeusserste
    gewinnt. Rueckgabe: Versatz nach aussen oder None.

    sperren: Abschnitte entlang der Kante (Meter ab a), in denen eine Tuer
    oder ein Durchgang liegt -- was dahinter liegt, ist das Nachbarzimmer.
    wand_h: Hoehe je Wandpunkt. Steht an der Tipplinie eine Wand bis ueber
    Kopfhoehe, bleibt die Kante dort (Flur mit offenen Tueren)."""
    if wand_xy is None or len(wand_xy) < 200:
        return None
    d = b - a
    lang = float(np.linalg.norm(d))
    if lang < 0.3:
        return None
    u = d / lang
    # Kurze Kanten (Seiten eines Vorsprungs) nicht weit nach aussen suchen,
    # sonst springen sie auf die Wand hinter dem Vorsprung
    hinaus = min(hinaus, max(0.15, 0.6 * lang))
    rel = wand_xy - a
    entlang = rel @ u
    quer = rel @ aussen
    rand = min(0.25, lang * 0.2)        # Ecken selbst auslassen (Nachbarwand)
    sel = (entlang > rand) & (entlang < lang - rand) & (quer > -hinein) & (quer < hinaus)
    for lo, hi in sperren:
        sel &= ~((entlang > lo - 0.15) & (entlang < hi + 0.15) & (quer > NAH_M))
    werte = quer[sel]
    hoch = (wand_h[sel] > KOPFHOEHE_M) if wand_h is not None else None
    if len(werte) < 60:
        return None
    spitzen = _spitzen(werte, None, 0.25)
    if not spitzen:
        return None
    # Von aussen nach innen: die erste Spitze, die ueber die halbe Kante
    # reicht, ist die Wand. Ueberlaeufer von Nachbarwaenden (z. B. die Wand
    # hinter einem Vorsprung) reichen nur ein Stueck weit.
    e = entlang[sel]
    innen_lang = lang - 2 * rand
    nah = [w for w, _ in spitzen if abs(w) <= NAH_M]
    for wert, _ in sorted(spitzen, key=lambda sp: -sp[0]):
        um = np.abs(werte - wert) < 0.08
        auf = e[um]
        if not len(auf):
            continue
        faecher = np.unique(((auf - rand) / 0.1).astype(int))
        if len(faecher) * 0.1 < 0.35 * innen_lang:
            continue
        if wert > NAH_M and nah and hoch is not None:
            # Weiter draussen liegt nur dann die Wand, wenn an der Tipplinie
            # KEINE kopfhohe Flaeche fast durchgehend steht. Ein Schrank in
            # der Ecke deckt nur ein Stueck ab; im Flur mit offenen Tueren
            # steht die Wand an der Linie und nur die Tueren fehlen.
            an = e[hoch & (np.abs(werte - nah[0]) < 0.08)]
            abgedeckt = len(np.unique(((an - rand) / 0.1).astype(int))) * 0.1 if len(an) else 0.0
            frei = innen_lang - sum(min(hi, lang - rand) - max(lo, rand) for lo, hi in sperren
                                    if hi > rand and lo < lang - rand)
            if abgedeckt >= 0.7 * max(frei, 0.1):
                return nah[0]
        return wert
    return None


def _fast_gleiche_zusammen(linien, p, abstand=None):
    """Nachbarkanten mit gleicher Richtung, die weniger als BAUTEIL_MIN
    gegeneinander versetzt sind, sind EINE Wand (Rauschen, Laibung
    herausgenommen) -> eine Linie, Lage nach Kantenlaenge gemittelt."""
    abstand = BAUTEIL_MIN if abstand is None else abstand
    n = len(linien)
    if n < 4:
        return linien, p
    lang = [float(np.linalg.norm(p[(i + 1) % n] - p[i])) for i in range(n)]

    def gleich(i, j):
        (m1, u1), (m2, u2) = linien[i], linien[j]
        return float(u1 @ u2) > 0.999 and abs(float((m2 - m1) @ np.array([u1[1], -u1[0]]))) < abstand

    if all(gleich(i, (i + 1) % n) for i in range(n)):
        return linien, p
    start = next(i for i in range(n) if not gleich(i - 1, i))
    gruppen, akt = [], [start]
    for k in range(1, n):
        i = (start + k) % n
        if gleich(akt[-1], i):
            akt.append(i)
        else:
            gruppen.append(akt)
            akt = [i]
    gruppen.append(akt)
    neu_l, neu_p = [], []
    for g in gruppen:
        m0, u = linien[g[0]]
        aussen = np.array([u[1], -u[0]])
        w = np.array([max(lang[i], 0.05) for i in g])
        q = np.array([float((linien[i][0] - m0) @ aussen) for i in g])
        neu_l.append((m0 + aussen * float((w * q).sum() / w.sum()), u))
        neu_p.append(p[g[0]])
    if len(neu_l) < 3:
        return linien, p
    return neu_l, np.array(neu_p)


def umriss_aus_umfahren(punkte_plan, wand_xy=None, winkel_fang=20.0, wand_h=None, oeffnungen=()):
    """Vom Nutzer der Reihe nach umfahrener Umriss (Bodenpunkte, Reihenfolge gilt).

    Kanten bis winkel_fang Grad neben 0/90 werden achsparallel (schraege
    Waende bleiben schraeg). Jede Kante rueckt dann auf die gemessene Wand
    dahinter (bis 0,8 m nach aussen, 0,15 m nach innen) -- so duerfen Ecken,
    vor denen ein Schrank oder Tisch steht, ungefaehr VOR dem Moebel getippt
    werden. Ecken = Schnitt der Nachbarkanten. Rueckgabe (Polygon, gemessen)."""
    p = np.array(punkte_plan, float)
    keep = [0]
    for i in range(1, len(p)):
        # nur Doppel-Tipps weg: ein 5-cm-Versatz ist echt (Flur 29.11.)
        if np.linalg.norm(p[i] - p[keep[-1]]) > 0.025:
            keep.append(i)
    p = p[keep]
    if len(p) > 3 and np.linalg.norm(p[-1] - p[0]) < 0.1:
        p = p[:-1]
    if len(p) < 3:
        return None, []
    p = _gegen_uhrzeiger(p)
    n = len(p)
    # Kanten als Linien: (Punkt, Richtung)
    linien, gemessen = [], []
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        d = b - a
        w = math.degrees(math.atan2(d[1], d[0])) % 180
        if min(w, 180 - w) <= winkel_fang:
            u = np.array([1.0, 0.0]) * (1 if d[0] >= 0 else -1)
        elif abs(w - 90) <= winkel_fang:
            u = np.array([0.0, 1.0]) * (1 if d[1] >= 0 else -1)
        else:
            u = d / (np.linalg.norm(d) or 1)
        mitte = (a + b) / 2
        aussen = np.array([u[1], -u[0]])          # gegen Uhrzeiger: aussen = rechts
        # Lage der Kante: Mittel beider Tipps quer zur Richtung
        q = ((a - mitte) @ aussen + (b - mitte) @ aussen) / 2
        mitte = mitte + aussen * q
        lang = np.linalg.norm(d)
        a0 = mitte - u * (lang / 2)
        # Oeffnungen auf dieser Kante: Tueren/Fenster tippt man direkt an der
        # Wand (davor steht nichts) -- sie zeigen, wo die Wand wirklich liegt,
        # und was man durch sie sieht, ist das Nachbarzimmer.
        sperren, oeff_quer, laibung = [], [], False
        for l, r, durch, *rest in oeffnungen:
            ql, qr = (np.asarray(l) - a0) @ aussen, (np.asarray(r) - a0) @ aussen
            if -0.15 < ql < 0.8 and -0.15 < qr < 0.8 and abs(ql - qr) < 0.15:
                el, er = sorted(((np.asarray(l) - a0) @ u, (np.asarray(r) - a0) @ u))
                # nur, wenn die Oeffnung ueberwiegend auf DIESER Kante liegt
                # (und nicht hinten in einer Laibung sitzt)
                auf_kante = min(er, lang) - max(el, 0) >= 0.6 * (er - el)
                if auf_kante and rest and rest[0]:
                    laibung = True
                elif auf_kante:
                    oeff_quer.append((ql + qr) / 2)
                    if durch:
                        sperren.append((el, er))
        # Ueber einer Laibung zaehlt die Tipplinie (die Wolke saehe die Tuer dahinter)
        versatz = None if laibung else _wand_hinter(wand_xy, a0, mitte + u * (lang / 2), aussen,
                                                    wand_h=wand_h, sperren=sperren)
        if versatz is not None and abs(versatz) <= NAH_M:
            # Tipp liegt an der Wand: am Boden getippt ist genauer als eine
            # (oft verwaschene) Wolke. Die Wolke zaehlt nur fuer klare
            # Spruenge -- Ecke verdeckt, vor dem Moebel getippt.
            versatz = 0.0
        if oeff_quer:
            # direkt an der Wand getippt -- genauer als eine verwaschene Wolke
            versatz = float(np.median(oeff_quer))
        if versatz is not None:
            mitte = mitte + aussen * versatz
        gemessen.append(versatz is not None)
        linien.append((mitte, u))
    linien, p = _fast_gleiche_zusammen(linien, p)
    n = len(linien)
    # Ecken = Schnitt benachbarter Linien
    ecken = []
    for i in range(n):
        (p1, u1), (p2, u2) = linien[i - 1], linien[i]
        A = np.array([u1, -u2]).T
        if abs(np.linalg.det(A)) < 1e-6:
            # parallel (Kante dazwischen weggefallen): Tipp auf beide Linien
            # legen -> kleine Stufe statt schraeger Wand
            for pl, ul in ((p1, u1), (p2, u2)):
                ecken.append(pl + ul * ((p[i] - pl) @ ul))
            continue
        t = np.linalg.solve(A, p2 - p1)
        ecken.append(p1 + u1 * t[0])
    return np.array(ecken), gemessen


def laibungen_glaetten(punkte_plan, oberkanten, hoehe):
    """Tuerlaibung: Mehrere aufeinanderfolgende Wandstuecke, deren getippte
    Oberkante deutlich unter der Decke liegt (Sturz), und die zusammen eine
    flache Einbuchtung bilden, sind KEIN Raumteil, sondern die Tuer in einer
    dicken Wand. Die Wand wird gerade durchgezogen.

    oberkanten[i]: Hoehe der Wand ueber Kante i (umriss.punkte[i] ->
    punkte[i+1]) oder None. Rueckgabe (punkte, laibungen[(a, b, tiefe, sturz)])."""
    p = [np.asarray(q, float) for q in punkte_plan]
    n = len(p)
    if n < 5 or not hoehe:
        return np.array(p), []
    niedrig = [o is not None and o < hoehe - 0.25 for o in oberkanten[:n]] + [False] * (n - len(oberkanten))
    if all(niedrig) or not any(niedrig):
        return np.array(p), []
    start = next(i for i in range(n) if not niedrig[i])     # Lauf nicht ueber den Anfang teilen
    weg, laibungen = set(), []
    i = 0
    while i < n:
        k = (start + i) % n
        if not niedrig[k]:
            i += 1
            continue
        lauf = []
        while i < n and niedrig[(start + i) % n]:
            lauf.append((start + i) % n)
            i += 1
        if len(lauf) < 2:
            continue
        a, b = p[lauf[0]], p[(lauf[-1] + 1) % n]
        d = b - a
        lang = float(np.linalg.norm(d))
        if not (0.4 < lang < 2.5):
            continue
        nrm = np.array([-d[1], d[0]]) / lang
        innen = [(lauf[0] + j) % n for j in range(1, len(lauf))]
        tiefe = max(abs(float((p[j] - a) @ nrm)) for j in innen)
        if not (0.05 < tiefe < 0.6):
            continue
        weg.update(innen)
        sturz = float(np.median([oberkanten[j] for j in lauf]))
        laibungen.append((a, b, round(tiefe, 2), round(sturz, 2)))
    return np.array([q for j, q in enumerate(p) if j not in weg]), laibungen


def nischen_aus_tipps(p, max_breite=1.6, max_tiefe=1.0):
    """Getippte Wandnische (volle Hoehe): Die Wand laeuft auf einer Linie
    weiter, dazwischen geht der Umriss ein Stueck nach aussen (Bad 29.11.:
    Duschnische 1,3 m breit, 0,4 m tief). Die Tipps in der Nische fallen weg,
    die Wand wird gerade durchgezogen. Rueckgabe (punkte, [(a, b, tiefe)])."""
    p = [np.asarray(q, float) for q in p]
    nischen = []
    for _ in range(4):
        n = len(p)
        if n < 6:
            break
        flaeche = sum(p[i][0] * p[(i + 1) % n][1] - p[(i + 1) % n][0] * p[i][1] for i in range(n))
        aussen_vz = -1.0 if flaeche > 0 else 1.0       # Gegen-Uhrzeiger: aussen = rechts
        treffer = None
        for i in range(n):
            for m in range(2, 6):
                j = (i + m + 1) % n
                if m + 2 > n - 2:
                    break
                a, b = p[i], p[j]
                d = b - a
                br = float(np.linalg.norm(d))
                if not (0.4 <= br <= max_breite):
                    continue
                u = d / br
                vor, nach = p[i] - p[i - 1], p[(j + 1) % n] - p[j]
                if (np.linalg.norm(vor) < 0.1 or np.linalg.norm(nach) < 0.1
                        or vor @ u < 0.96 * np.linalg.norm(vor) or nach @ u < 0.96 * np.linalg.norm(nach)):
                    continue                    # Wand davor/danach laeuft nicht in Richtung a->b
                rechts = np.array([u[1], -u[0]])
                nrm = rechts if aussen_vz < 0 else -rechts             # zeigt nach aussen
                innen = [p[(i + k) % n] for k in range(1, m + 1)]
                tiefen = [float((q - a) @ nrm) for q in innen]
                if min(tiefen) < 0.08 or max(tiefen) > max_tiefe:
                    continue
                treffer = (i, m, a, b, round(max(tiefen), 2))
                break
            if treffer:
                break
        if not treffer:
            break
        i, m, a, b, tiefe = treffer
        weg = {(i + k) % n for k in range(1, m + 1)}
        nischen.append((a.copy(), b.copy(), tiefe))
        p = [q for k, q in enumerate(p) if k not in weg]
    return np.array(p), nischen


def _in_laibung(l, r, laibungen):
    """Liegt eine Oeffnung (Kanten l, r im Plan) in einer Laibung? -> Tiefe."""
    m = (np.asarray(l) + np.asarray(r)) / 2
    for a, b, tiefe, _ in laibungen:
        d = b - a
        lang = float(np.linalg.norm(d))
        e = float((m - a) @ d / lang)
        q = abs(float((m - a) @ np.array([-d[1], d[0]]) / lang))
        if -0.1 < e < lang + 0.1 and q < tiefe + 0.15:
            return tiefe
    return None


BAUTEIL_TIEFE_MAX = 1.0      # tiefere Knicke sind Raumform (L), kein Schacht
BAUTEIL_BREITE_MAX = 1.6
BAUTEIL_MIN = 0.12           # flachere Knicke sind Rauschen und werden geglaettet


def _abbiegen(a, b, c) -> float:
    """>0 links (konvex bei Gegen-Uhrzeiger-Umriss), <0 rechts (einspringend)."""
    return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])


def _ohne_gerade(poly):
    aus = [p for k, p in enumerate(poly)
           if abs(_abbiegen(poly[k - 1], p, poly[(k + 1) % len(poly)])) > 1e-6]
    return np.array(aus)


def _tuer_am_knick(kanten, paare, abstand=0.2) -> bool:
    """Sitzt eine Oeffnung genau auf einem der Wandstuecke `kanten` (beide
    Oeffnungskanten an dessen Enden)? Dann ist der Knick ein echter Wandversatz
    mit Tuer -- eine Tuernische, kein Schacht (Flur 30.11.). Eine Oeffnung nur
    NEBEN dem Knick (Fensterfront neben Eckschacht) zaehlt nicht."""
    for p, q in kanten:
        for l, r in paare:
            if ((np.linalg.norm(l - p) < abstand and np.linalg.norm(r - q) < abstand) or
                    (np.linalg.norm(l - q) < abstand and np.linalg.norm(r - p) < abstand)):
                return True
    return False


def bauteile_aus_umriss(umriss, min_tiefe=None, oeffnungen_xy=()):
    """Kleine rechteckige Knicke im Umriss -> gerade Wand + Bauteil.

    Ecke mit einem einspringenden Punkt = Schacht in der Ecke; zwei
    einspringende Punkte hintereinander mitten an einer Wand = Vorsprung.
    Rueckgabe (umriss, [bauteil, ...]) mit Bauteilen als Rechteck
    (x0, y0, x1, y1, art). Knicke mit einer Oeffnungskante an einer ihrer
    Ecken bleiben, wie getippt (Wandversatz mit Tuer)."""
    paare = [(np.asarray(l, float), np.asarray(r, float)) for l, r in oeffnungen_xy]
    min_tiefe = BAUTEIL_MIN if min_tiefe is None else min_tiefe
    poly = _gegen_uhrzeiger(np.array(umriss, float))
    teile = []
    for _ in range(12):
        n = len(poly)
        if n <= 4:
            break
        konvex = [_abbiegen(poly[k - 1], poly[k], poly[(k + 1) % n]) > 0 for k in range(n)]
        gefunden = False
        for k in range(n):
            if konvex[k]:
                continue
            v0, v, v1 = poly[k - 1], poly[k], poly[(k + 1) % n]
            if konvex[k - 1] and konvex[(k + 1) % n]:
                a, b = np.linalg.norm(v - v0), np.linalg.norm(v1 - v)
                if (min(a, b) <= BAUTEIL_TIEFE_MAX and max(a, b) <= BAUTEIL_BREITE_MAX
                        and not (min(a, b) >= min_tiefe and _tuer_am_knick(
                            ((poly[k - 2], v0), (v0, v), (v, v1), (v1, poly[(k + 2) % n])), paare))):
                    w = v0 + (v1 - v)
                    ecken = np.array([v0, v, v1, w])
                    poly = np.array([w if j == k else q for j, q in enumerate(poly)])
                    if min(a, b) >= min_tiefe:       # sonst nur Messrauschen: glaetten
                        teile.append((*ecken.min(0), *ecken.max(0), "schacht"))
                    gefunden = True
                    break
            k2 = (k + 1) % n
            if not konvex[k2] and konvex[k - 1] and konvex[(k2 + 1) % n]:
                v2 = poly[(k2 + 1) % n]
                d1, d2 = np.linalg.norm(v - v0), np.linalg.norm(v2 - v1)
                breite = np.linalg.norm(v1 - v)
                if (abs(d1 - d2) < 0.12 and d1 <= BAUTEIL_TIEFE_MAX and breite <= BAUTEIL_BREITE_MAX
                        and not (d1 >= min_tiefe and _tuer_am_knick(((v, v1),), paare))):
                    ecken = np.array([v0, v, v1, v2])
                    # Wand links und rechts vom Vorsprung auf eine Linie bringen
                    # (beide Seiten getrennt gemessen, oft ein paar cm Versatz)
                    sv = (v - v0) / (np.linalg.norm(v - v0) or 1)
                    ziel = (v0 @ sv + v2 @ sv) / 2
                    for j in (k - 2, k - 1, (k2 + 1) % n, (k2 + 2) % n):
                        poly[j] = poly[j] + sv * (ziel - poly[j] @ sv)
                    neu = [q for j, q in enumerate(poly) if j not in (k, k2)]
                    poly = _ohne_gerade(np.array(neu))
                    if d1 >= min_tiefe:
                        teile.append((*ecken.min(0), *ecken.max(0), "vorsprung"))
                    gefunden = True
                    break
        if not gefunden:
            break
        poly = _ohne_gerade(poly)
    return poly, teile


def bauteile_aus_wolke(plan, wolke, umriss, raumhoehe):
    """Gemauertes bis zur Decke (Schacht, Vorsprung, Pfeiler) aus der Tiefe.

    Merkmal: senkrechte Flaechen zwischen 2,25 m und knapp unter der Decke,
    im Raum (nicht die Aussenwand). Schraenke enden vorher, ueber ihnen sieht
    man durch auf die Wand. Braucht Bilder mit Blick nach oben (Station Decke).
    Rueckgabe: Rechtecke (x0, y0, x1, y1, art) im Plan (mit Versatz)."""
    from scipy import ndimage
    if not len(wolke):
        return []
    h = plan.hoehe(wolke)
    sel = (h > 2.25) & (h < raumhoehe - 0.15)
    if sel.sum() < 100:
        return []
    xy = plan.nach_plan(wolke[sel])
    x0, y0 = umriss.min(0)
    x1, y1 = umriss.max(0)
    nx, ny = int((x1 - x0) / ZELLE) + 1, int((y1 - y0) / ZELLE) + 1
    kern = _polygon_maske(umriss, x0, y0, nx, ny, 0.12)
    ix = ((xy[:, 0] - x0) / ZELLE).astype(int)
    iy = ((xy[:, 1] - y0) / ZELLE).astype(int)
    ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
    ix, iy = ix[ok], iy[ok]
    drin = kern[ix, iy]
    zahl = np.zeros((nx, ny))
    np.add.at(zahl, (ix[drin], iy[drin]), 1)
    belegt = ndimage.binary_closing(zahl >= 3, iterations=2)
    marken, n = ndimage.label(belegt)
    aus = []
    for k in range(1, n + 1):
        zellen = np.argwhere(marken == k)
        if zahl[marken == k].sum() < 60:
            continue
        (a, b), (c, d) = zellen.min(0), zellen.max(0)
        r = [x0 + a * ZELLE, y0 + b * ZELLE, x0 + (c + 1) * ZELLE, y0 + (d + 1) * ZELLE]
        if max(r[2] - r[0], r[3] - r[1]) < 0.2:
            continue            # Lampe, Leiste
        unten = (h > 1.2) & (h < 2.1)       # Moebel unter einem Balken reichen selten so hoch
        uxy = plan.nach_plan(wolke[unten])
        im_fuss = ((uxy[:, 0] > r[0] - 0.05) & (uxy[:, 0] < r[2] + 0.05) &
                   (uxy[:, 1] > r[1] - 0.05) & (uxy[:, 1] < r[3] + 0.05)).sum()
        if im_fuss < 40:
            continue            # haengt von der Decke (Unterzug, Lampe), steht nicht auf dem Boden
        # an die Waende anschliessen (Rueckseite sieht man nicht)
        waende = 0
        for seite, wert in ((0, x0), (2, x1), (1, y0), (3, y1)):
            if abs(r[seite] - wert) < 0.45:
                r[seite] = wert
                waende += 1
        if max(r[2] - r[0], r[3] - r[1]) > BAUTEIL_BREITE_MAX * 1.5:
            continue
        art = "schacht" if waende >= 2 else ("vorsprung" if waende == 1 else "pfeiler")
        aus.append((*r, art))
    return aus


def rechtwinklig(punkte):
    """Polygon aus angetippten Ecken: Kanten auf 0/90 Grad einrasten."""
    p = np.array(punkte, float)
    mitte = p.mean(0)
    reihe = np.argsort(np.arctan2(p[:, 1] - mitte[1], p[:, 0] - mitte[0]))
    p = p[reihe]
    n = len(p)
    # jede Kante ist waagrecht oder senkrecht: abwechselnd x bzw. y angleichen
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        d = b - a
        if abs(d[0]) >= abs(d[1]):
            y = (a[1] + b[1]) / 2
            p[i, 1] = y
            p[(i + 1) % n, 1] = y
        else:
            x = (a[0] + b[0]) / 2
            p[i, 0] = x
            p[(i + 1) % n, 0] = x
    return p


def _gegen_uhrzeiger(poly):
    flaeche = 0.0
    for (x1, y1), (x2, y2) in zip(poly, np.roll(poly, -1, 0)):
        flaeche += x1 * y2 - x2 * y1
    return poly if flaeche > 0 else poly[::-1]


# --- Schritt 5: Moebel --------------------------------------------------------

def _polygon_maske(umriss, x0, y0, nx, ny, schrumpf=0.0):
    """Raster (nx, ny) mit True innerhalb des Umrisses, optional um schrumpf (m) verkleinert."""
    from PIL import Image, ImageDraw
    from scipy import ndimage
    bild = Image.new("L", (nx, ny), 0)
    ImageDraw.Draw(bild).polygon([((x - x0) / ZELLE, (y - y0) / ZELLE) for x, y in umriss], fill=1)
    m = np.asarray(bild, bool).T
    k = int(round(schrumpf / ZELLE))
    return ndimage.binary_erosion(m, iterations=k) if k else m


def _naechste_wand(punkt, umriss):
    """(Abstand, Drehung) zur naechsten Wand; Drehung: Vorderseite weg von der Wand."""
    best = None
    for a, b in zip(umriss, np.roll(umriss, -1, 0)):
        d = b - a
        lang = float(np.hypot(*d)) or 1e-9
        t = float(np.clip(np.dot(np.asarray(punkt) - a, d) / lang ** 2, 0, 1))
        abst = float(np.linalg.norm(np.asarray(punkt) - (a + t * d)))
        # Umriss gegen den Uhrzeiger: Innen liegt links der Kante
        nx_, ny_ = -d[1] / lang, d[0] / lang          # Normale nach innen
        if abs(nx_) > abs(ny_):
            dreh = 270 if nx_ > 0 else 90
        else:
            dreh = 180 if ny_ > 0 else 0
        if best is None or abst < best[0]:
            best = (abst, dreh)
    return best


def _im_raum(punkt, umriss) -> bool:
    x, y = punkt
    drin = False
    for (x1, y1), (x2, y2) in zip(umriss, np.roll(umriss, -1, 0)):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            drin = not drin
    return drin


def tuer_schwenkbereiche(waende, oeffnungen):
    """Flaeche vor jeder Tuer, in die das Blatt aufgeht: Rechteck Tuerbreite
    x Tuerbreite nach innen. Dort steht kein Moebel -- was die Tiefe dort
    sieht, ist meist das offene Tuerblatt. Rueckgabe [(a, u, n, breite)]."""
    nach_id = {w["id"]: w for w in waende}
    aus = []
    for o in oeffnungen:
        w = nach_id.get(o.get("wand"))
        # auch bei Aufschlag nach aussen: vor einer Tuer steht nichts, sonst
        # kaeme man nicht durch -- dort Gesehenes ist Tuerblatt/Durchblick
        if o.get("art") != "tuer" or not w:
            continue
        a, b = np.array(w["von"], float), np.array(w["bis"], float)
        u = (b - a) / (np.linalg.norm(b - a) or 1)
        n = np.array([-u[1], u[0]])                 # Gegen-Uhrzeiger: innen = links
        aus.append((a + u * o["abstand"], u, n, float(o["breite"])))
    return aus


def tuer_aufschlag(umriss, oeffnungen, raumart=None):
    """Aufschlagrichtung der Tueren. Messen laesst sie sich nicht zuverlaessig
    (durch jede Tuer sieht man das Nachbarzimmer, an Ecken stoert die
    Nachbarwand) -- also die Bauregel: Zimmertueren schlagen ins Zimmer auf.
    Im Flur (schmal, lang, mehrere Tueren) gehen sie darum nach AUSSEN auf.
    Setzt o["aufschlag"] = "innen" | "aussen"."""
    tueren = [o for o in oeffnungen if o.get("art") == "tuer"]
    ausdehnung = np.ptp(np.asarray(umriss, float), axis=0)
    schmal, lang = float(ausdehnung.min()), float(ausdehnung.max())
    flur = schmal <= 1.6 and lang >= 2 * schmal and len(tueren) >= 2
    if raumart:                       # angegeben schlaegt geschaetzt
        flur = raumart == "flur"
    for o in tueren:
        o["aufschlag"] = "aussen" if flur else "innen"
    return flur


def _in_schwenk(xy, zonen):
    weg = np.zeros(len(xy), bool)
    for a, u, n, br in zonen:
        r = xy - a
        e, q = r @ u, r @ n
        weg |= (e > -0.05) & (e < br + 0.05) & (q > -0.1) & (q < br + 0.05)
    return weg


def hindernisse(plan: Plan, wolke, umriss, bilder_n, bauteile=None, raumhoehe=None, schwenk=()):
    """Belegungsraster ueber dem Boden -> Bloecke (x0, y0, x1, y1, hoehe).

    Von einem Schrank an der Wand sieht die Kamera oft nur die Front -- im
    Raster ein Strich. Liegt zwischen Strich und Wand KEIN sichtbarer Boden,
    gehoert die Flaeche zum Moebel (verdeckt), und der Block wird bis zur
    Wand verlaengert. Sieht man dort Boden, steht das Moebel frei.
    """
    from scipy import ndimage
    if len(wolke) < 500:
        return []
    h = plan.hoehe(wolke)
    xy = plan.nach_plan(wolke)
    ux0, uy0 = umriss.min(0)
    ux1, uy1 = umriss.max(0)
    nx, ny = int((ux1 - ux0) / ZELLE) + 1, int((uy1 - uy0) / ZELLE) + 1

    def raster(maske):
        ix = ((xy[maske, 0] - ux0) / ZELLE).astype(int)
        iy = ((xy[maske, 1] - uy0) / ZELLE).astype(int)
        gut = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        return ix[gut], iy[gut], h[maske][gut]

    # sichtbarer Boden
    fx, fy, _ = raster((h > -0.04) & (h < 0.04))
    frei = np.zeros((nx, ny))
    np.add.at(frei, (fx, fy), 1)
    # Hindernisse, nicht direkt an der Wand (Umriss kann L/U-Form haben)
    raum = _polygon_maske(umriss, ux0, uy0, nx, ny)
    kern = _polygon_maske(umriss, ux0, uy0, nx, ny, MOEBEL_WANDRAND)
    maske = (h > 0.06) & (h < 2.3)
    if len(schwenk):
        maske &= ~_in_schwenk(xy, schwenk)
    # Punkte eines Unterzugs gehoeren nicht zu den Moebeln darunter
    for b in bauteile or []:
        if b.get("art") == "unterzug" and b.get("von") and raumhoehe:
            a_, e_ = np.array(b["von"]), np.array(b["bis"])
            d_ = e_ - a_
            l_ = float(np.linalg.norm(d_)) or 1
            q_ = (xy - a_) @ np.array([-d_[1], d_[0]]) / l_
            maske &= ~((np.abs(q_) < b["breite"] / 2 + 0.1) & (h > raumhoehe - b["hoehe"] - 0.1))
    ix, iy, hh = raster(maske)
    drin = kern[ix, iy]
    ix, iy, hh = ix[drin], iy[drin], hh[drin]
    if len(ix) < 200:
        return []
    zahl = np.zeros((nx, ny))
    np.add.at(zahl, (ix, iy), 1)
    hoch = np.zeros((nx, ny))
    np.maximum.at(hoch, (ix, iy), hh)
    for b in bauteile or []:
        if "mitte" not in b:
            continue
        bx, by = (b["breite"], b["tiefe"]) if b.get("drehung", 0) in (0, 180) else (b["tiefe"], b["breite"])
        a0 = max(0, int((b["mitte"][0] - bx / 2 - 0.05 - ux0) / ZELLE))
        a1 = int((b["mitte"][0] + bx / 2 + 0.05 - ux0) / ZELLE) + 1
        b0 = max(0, int((b["mitte"][1] - by / 2 - 0.05 - uy0) / ZELLE))
        b1 = int((b["mitte"][1] + by / 2 + 0.05 - uy0) / ZELLE) + 1
        zahl[a0:a1, b0:b1] = 0
    schwelle = max(3.0, np.percentile(zahl[zahl > 0], 60) * 0.3)
    belegt = ndimage.binary_closing(zahl >= schwelle, iterations=2)
    marken, n = ndimage.label(belegt)
    aus = []
    for k in range(1, n + 1):
        zellen = np.argwhere(marken == k)
        if len(zellen) < 4:
            continue
        (a, b), (c, d) = zellen.min(0), zellen.max(0)
        hoehe = float(np.percentile(hoch[marken == k], 90))
        # Richtung naechste Wand pruefen: (Abstand in Zellen, Band, neue Grenze)
        def bis_wand(schritt):
            n_ = 0
            while True:
                if schritt == "a":
                    i_ = a - n_ - 1; ok = i_ >= 0 and raum[i_, b:d + 1].all()
                elif schritt == "c":
                    i_ = c + n_ + 1; ok = i_ < nx and raum[i_, b:d + 1].all()
                elif schritt == "b":
                    i_ = b - n_ - 1; ok = i_ >= 0 and raum[a:c + 1, i_].all()
                else:
                    i_ = d + n_ + 1; ok = i_ < ny and raum[a:c + 1, i_].all()
                if not ok:
                    return n_
                n_ += 1
        la, lc, lb, ld = bis_wand("a"), bis_wand("c"), bis_wand("b"), bis_wand("d")
        kand = []
        kand.append((la, frei[a - la:a, b:d + 1], ("a", a - la)))
        kand.append((lc, frei[c + 1:c + 1 + lc, b:d + 1], ("c", c + lc)))
        kand.append((lb, frei[a:c + 1, b - lb:b], ("b", b - lb)))
        kand.append((ld, frei[a:c + 1, d + 1:d + 1 + ld], ("d", d + ld)))
        for abst, band, (seite, wert) in sorted(kand, key=lambda t: t[0]):
            if abst * ZELLE > 1.2 or abst == 0:
                continue
            if band.size and (band > 0).mean() < 0.08:
                if seite == "a":
                    a = wert
                elif seite == "c":
                    c = wert
                elif seite == "b":
                    b = wert
                else:
                    d = wert
            break           # nur die naechste Wand
        flaeche = (c - a + 1) * (d - b + 1) * ZELLE * ZELLE
        if flaeche < 0.04:
            continue
        # Riesenbloecke sind verwaschene Waende, kein Moebel
        if max(c - a + 1, d - b + 1) * ZELLE > MOEBEL_MAX_M or flaeche > 0.35 * raum.sum() * ZELLE * ZELLE:
            continue
        aus.append({"x0": ux0 + a * ZELLE, "y0": uy0 + b * ZELLE,
                    "x1": ux0 + (c + 1) * ZELLE, "y1": uy0 + (d + 1) * ZELLE,
                    "hoehe": hoehe})
    return aus


def _drehen(bild, grad):
    from PIL import Image
    return {0: bild, 90: bild.transpose(Image.ROTATE_270),
            180: bild.transpose(Image.ROTATE_180), 270: bild.transpose(Image.ROTATE_90)}[grad]


def _zurueck(x, y, grad, w, h):
    """Pixel im gedrehten (aufrechten) Bild -> Pixel im Sensorbild (w x h)."""
    if grad == 90:
        return y, h - 1 - x
    if grad == 180:
        return w - 1 - x, h - 1 - y
    if grad == 270:
        return w - 1 - y, x
    return x, y


def erkennungen(paket: Paket, plan: Plan, hoechstens: int = 60):
    """Erkennungsmodell auf eine Auswahl Bilder -> Funde mit Plan-Position."""
    from . import erkennen
    if not erkennen.verfuegbar() or not paket.bilder:
        return []
    auswahl = paket.bilder
    if len(auswahl) > hoechstens:
        auswahl = [auswahl[int(i)] for i in np.linspace(0, len(auswahl) - 1, hoechstens)]
    funde = []
    for b in auswahl:
        try:
            roh = paket.bild(b)
        except Exception:
            continue
        w, h = roh.size
        auf = _drehen(roh, paket.sensor)
        d, _k = paket.tiefe(b)
        for f in erkennen.finden(auf):
            x1, y1, x2, y2 = f["box"]
            # Fusspunkt (unten Mitte) und Mitte ins Sensorbild zurueck
            mu, mv = _zurueck((x1 + x2) / 2, (y1 + y2) / 2, paket.sensor, w, h)
            ecken = [_zurueck(x, y, paket.sensor, w, h) for x, y in ((x1, y1), (x2, y2))]
            us, vs = [e[0] for e in ecken], [e[1] for e in ecken]
            pos = None
            entfernung = None
            if d is not None:
                th, tw = d.shape
                a0, a1 = int(min(us) / w * tw), int(max(us) / w * tw)
                b0, b1 = int(min(vs) / h * th), int(max(vs) / h * th)
                ca, cb = (a0 + a1) // 2, (b0 + b1) // 2
                ra, rb = max(1, (a1 - a0) // 6), max(1, (b1 - b0) // 6)
                feld = d[max(0, cb - rb):cb + rb + 1, max(0, ca - ra):ca + ra + 1]
                feld = feld[(feld > 0.2) & (feld < 8)]
                if feld.size:
                    entfernung = float(np.median(feld))
                    o, r = strahl(b, mu, mv)
                    # Tiefe ist entlang der optischen Achse, nicht entlang des Strahls
                    R, _ = kamera(b)
                    achse = R @ np.array([0, 0, -1.0])
                    pos = o + r * (entfernung / max(0.2, float(r @ achse)))
            if pos is None:
                # ohne Tiefe: Strahl durch den Fusspunkt mit dem Boden schneiden
                fu, fv = _zurueck((x1 + x2) / 2, y2, paket.sensor, w, h)
                o, r = strahl(b, fu, fv)
                if r[1] < -0.05:
                    s = (plan.boden_y - o[1]) / r[1]
                    if 0 < s < 10:
                        pos = o + r * s
                        entfernung = s
            if pos is None:
                continue
            i = b["intrinsik"]
            breite_m = None
            if entfernung:
                pix = max(abs(us[1] - us[0]), abs(vs[1] - vs[0]))
                breite_m = pix / i["fx"] * entfernung
            funde.append({"art": f["art"], "wert": f["wert"], "xy": plan.nach_plan(pos),
                          "bild": b, "box_auf": f["box"], "breite_m": breite_m,
                          "flaeche": (x2 - x1) * (y2 - y1) / float(w * h)})
    return funde


def _art_aus_form(block, umriss):
    b = block["x1"] - block["x0"]
    t = block["y1"] - block["y0"]
    lang, kurz = max(b, t), min(b, t)
    hoch = block["hoehe"]
    ecken = [(block["x0"], block["y0"]), (block["x1"], block["y0"]),
             (block["x1"], block["y1"]), (block["x0"], block["y1"])]
    an_wand = min(_naechste_wand(e, umriss)[0] for e in ecken) < 0.35
    if hoch > 1.4 and an_wand:
        return "schrank" if kurz > 0.45 else "regal"
    if 0.6 < hoch <= 1.4 and an_wand and kurz < 0.65:
        return "kommode"
    if hoch < 0.35 and kurz < 0.2 and an_wand:
        return "heizkoerper"
    return "sonstig"


def _drehung(mitte, umriss):
    """Vorderseite weg von der naechsten Wand (0 = Vorderseite zeigt nach -y)."""
    return _naechste_wand(mitte, umriss)[1]


def _farbe(bild, box):
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    stueck = bild.crop((int(x1 + w * .3), int(y1 + h * .3), int(x2 - w * .3), int(y2 - h * .3)))
    a = np.asarray(stueck.resize((16, 16))).reshape(-1, 3)
    r, g, b = np.median(a, 0).astype(int)
    return f"#{r:02x}{g:02x}{b:02x}"


def _in_bauteil(x, y, bauteile, rand=0.1) -> bool:
    for b in bauteile or []:
        if "mitte" not in b:
            continue
        bx, by = (b["breite"], b["tiefe"]) if b.get("drehung", 0) in (0, 180) else (b["tiefe"], b["breite"])
        if abs(x - b["mitte"][0]) <= bx / 2 + rand and abs(y - b["mitte"][1]) <= by / 2 + rand:
            return True
    return False


EINZELSTUECKE = {"wc", "spuele", "waschbecken", "badewanne", "dusche", "kuehlschrank", "herd", "tv",
                 "mikrowelle"}
EINZELSTUECK_RADIUS = 1.6


def _raum_deuten(moebel, raumart=None):
    """Bad: COCO kennt weder Waschbecken noch Waschmaschine/Hochschrank.
    'Spuele' im Bad ist das Waschbecken, ein 'Kuehlschrank' ein Hochschrank
    (hoch) bzw. die Waschmaschine (niedrig)."""
    if raumart and raumart != "bad":
        return
    if raumart != "bad" and not any(m["art"] in ("wc", "badewanne", "dusche") for m in moebel):
        return
    for m in moebel:
        if m["art"] == "spuele":
            m["art"] = "waschbecken"
        elif m["art"] == "kuehlschrank":
            m["art"] = "schrank" if (m.get("hoehe") or 0) > 1.2 else "sonstig"


def moebel_bauen(plan, wolke, umriss, paket, funde, ausgabe: Path, bauteile=None, raumhoehe=None,
                 schwenk=(), raumart=None):
    bloecke = [bl for bl in hindernisse(plan, wolke, umriss, len(paket.bilder), bauteile, raumhoehe,
                                        schwenk)
               if not _in_bauteil((bl["x0"] + bl["x1"]) / 2, (bl["y0"] + bl["y1"]) / 2, bauteile)]
    moebel = []
    # Funde je Block sammeln; Funde ohne Block (Stuhlbeine!) werden eigene Moebel
    for bl in bloecke:
        bl["funde"] = []
    lose = []
    for f in funde:
        x, y = f["xy"]
        treffer = [bl for bl in bloecke
                   if bl["x0"] - 0.25 <= x <= bl["x1"] + 0.25 and bl["y0"] - 0.25 <= y <= bl["y1"] + 0.25]
        if treffer:
            min(treffer, key=lambda bl: (bl["x1"] - bl["x0"]) * (bl["y1"] - bl["y0"]))["funde"].append(f)
        else:
            lose.append(f)
    for bl in bloecke:
        stimmen = {}
        for f in bl["funde"]:
            stimmen[f["art"]] = stimmen.get(f["art"], 0) + f["wert"]
        art = max(stimmen, key=stimmen.get) if stimmen else _art_aus_form(bl, umriss)
        mitte = [(bl["x0"] + bl["x1"]) / 2, (bl["y0"] + bl["y1"]) / 2]
        dreh = _drehung(mitte, umriss)
        bx, by = bl["x1"] - bl["x0"], bl["y1"] - bl["y0"]
        breite, tiefe = (bx, by) if dreh in (0, 180) else (by, bx)
        # COCO kennt keinen Sessel: ein "Stuhl" mit Sesselmassen ist einer
        if art == "stuhl" and min(bx, by) > 0.65 and bl["hoehe"] < 1.2:
            art = "sessel"
        bester = max((f for f in bl["funde"] if f["art"] == art), key=lambda f: f["flaeche"], default=None)
        moebel.append({"art": art, "mitte": mitte, "breite": breite, "tiefe": tiefe,
                       "hoehe": bl["hoehe"], "drehung": dreh, "gemessen": True,
                       "_fund": bester, "_quelle": "tiefe"})
    # lose Funde zusammenfassen (dasselbe Ding in vielen Bildern). Die Lage
    # aus dem Bild streut leicht um einen Meter (Bad 29.11.: 1 WC -> 4) --
    # Dinge, die es je Raum meist nur einmal gibt, mit grossem Radius.
    gruppen = []
    for f in sorted(lose, key=lambda f: -f["wert"]):
        for g in gruppen:
            radius = EINZELSTUECK_RADIUS if f["art"] in EINZELSTUECKE else 0.5
            if g[0]["art"] == f["art"] and np.linalg.norm(g[0]["xy"] - f["xy"]) < radius:
                g.append(f)
                break
        else:
            gruppen.append([f])
    # Einzelstuecke: weitere Gruppen derselben Art nur, wenn fast so oft
    # gesehen und deutlich woanders (zweites WC) -- sonst Spiegelbild/Streuung
    staerke = lambda g: sum(f["wert"] for f in g)
    behalten = []
    for g in sorted(gruppen, key=staerke, reverse=True):
        if g[0]["art"] in EINZELSTUECKE:
            gleiche = [h for h in behalten if h[0]["art"] == g[0]["art"]]
            if any(staerke(g) < 0.6 * staerke(h)
                   or np.linalg.norm(np.median([f["xy"] for f in g], 0)
                                     - np.median([f["xy"] for f in h], 0)) < 2.0 for h in gleiche):
                continue
        behalten.append(g)
    gruppen = behalten
    for g in gruppen:
        if len(g) < 2 and g[0]["wert"] < 0.6:
            continue        # nur einmal und unsicher gesehen: weglassen
        art = g[0]["art"]
        if art not in VORGABE_MASSE:
            continue
        xy = np.median([f["xy"] for f in g], 0)
        if not _im_raum(xy, umriss):
            continue        # ausserhalb (Nachbarraum, Fenster, Spiegel)
        b, t, h = VORGABE_MASSE[art]
        gemessene = [f["breite_m"] for f in g if f["breite_m"]]
        if gemessene and art not in ("stuhl", "pflanze"):
            b = float(np.clip(np.median(gemessene), b * 0.5, b * 1.8))
        abst, dreh = _naechste_wand(xy, umriss)
        if abst < t / 2:
            # Mitte aus dem Bild liegt oft auf der Wand: so weit hereinruecken,
            # dass das Moebel davor steht
            schub = t / 2 - abst + 0.02
            rx, ry = {0: (0, -1), 180: (0, 1), 90: (-1, 0), 270: (1, 0)}[dreh]
            xy = np.array([xy[0] + rx * schub, xy[1] + ry * schub])
        moebel.append({"art": art, "mitte": [float(xy[0]), float(xy[1])], "breite": b,
                       "tiefe": t, "hoehe": h, "drehung": dreh, "gemessen": False,
                       "_fund": max(g, key=lambda f: f["flaeche"]), "_quelle": "bild"})
    _raum_deuten(moebel, raumart)
    # Ausschnitte + Farben
    for n, m in enumerate(moebel, 1):
        m["id"] = f"m{n}"
        f = m.pop("_fund")
        m.pop("_quelle")
        if f is not None:
            try:
                auf = _drehen(paket.bild(f["bild"]), paket.sensor)
                x1, y1, x2, y2 = f["box_auf"]
                rand = 0.08 * max(x2 - x1, y2 - y1)
                stueck = auf.crop((int(max(0, x1 - rand)), int(max(0, y1 - rand)),
                                   int(min(auf.size[0], x2 + rand)), int(min(auf.size[1], y2 + rand))))
                stueck.thumbnail((512, 512))
                stueck.save(ausgabe / f"{m['id']}.jpg", quality=88)
                m["ausschnitt"] = f"{m['id']}.jpg"
                m["farbe"] = _farbe(auf, f["box_auf"])
            except Exception as e:
                log.debug("Ausschnitt %s: %s", m["id"], e)
        m.setdefault("farbe", "#8a8f96")
        for k in ("breite", "tiefe", "hoehe"):
            m[k] = round(float(m[k]), 2)
        m["mitte"] = [round(float(v), 2) for v in m["mitte"]]
    return moebel


# --- Schritt 6: Oeffnungen ----------------------------------------------------

OEFFNUNG_VORGABE = {   # art -> (hoehe, bruestung)
    "tuer": (TUER_HOEHE, 0.0),
    "fenster": (FENSTER_HOEHE, FENSTER_BRUESTUNG),
    "fensterfront": (2.20, 0.0),
    "durchgang": (TUER_HOEHE, 0.0),
    "durchreiche": (0.60, 0.90),
}


def _auf_wand(plan, waende, pos):
    xy = plan.nach_plan(np.array(pos, float))
    beste = None
    for w in waende:
        a, b = np.array(w["von"]), np.array(w["bis"])
        d = b - a
        s = float(np.clip((xy - a) @ d / (d @ d), 0, 1))
        abst = float(np.linalg.norm(a + s * d - xy))
        if beste is None or abst < beste[0]:
            beste = (abst, w, s * w["laenge"])
    return beste


# Normmasse (30.11.2026, Sascha: "Tueren haben ein festes Mass"). Gemessen wird
# die lichte Breite im Rahmen. DIN 18101: Tuerblatt -> lichtes Zargendurchgangsmass.
TUER_NORM = [("61er", 0.559), ("73er", 0.684), ("86er", 0.809), ("98er", 0.934), ("111er", 1.059)]
TUER_NORM_HOEHE = [1.972, 2.097]          # lichte Hoehe fuer Tuerblatt 1985 / 2110
NORM_TOLERANZ = 0.06
FENSTER_RASTER = 0.125                     # oktametrisch (DIN 4172), Rohbau-Fenstermasse
FENSTER_TOLERANZ = 0.03


def tuer_norm(breite):
    """(name, lichte Breite) der naechsten Normtuer, wenn sie nah genug liegt."""
    name, b = min(TUER_NORM, key=lambda t: abs(t[1] - breite))
    return (name, b) if abs(b - breite) <= NORM_TOLERANZ else (None, None)


def _raster(wert, raster=FENSTER_RASTER, toleranz=FENSTER_TOLERANZ):
    r = round(wert / raster) * raster
    return (r, True) if abs(r - wert) <= toleranz else (wert, False)


def oeffnungen_paare(paket, plan, waende, raumhoehe):
    """manifest.oeffnungen: je Oeffnung linke + rechte Kante (+ optional unten)."""
    aus = []
    for o in paket.m.get("oeffnungen") or []:
        art = o.get("art")
        if art not in OEFFNUNG_VORGABE or not o.get("links") or not o.get("rechts"):
            continue
        l, r = _auf_wand(plan, waende, o["links"]), _auf_wand(plan, waende, o["rechts"])
        if not l or not r or max(l[0], r[0]) > 0.6:
            continue
        if l[1]["id"] != r[1]["id"]:
            # Kanten auf verschiedenen Waenden (Ecke): die naehere Wand gewinnt
            w = l[1] if l[0] <= r[0] else r[1]
            l, r = _auf_wand(plan, [w], o["links"]), _auf_wand(plan, [w], o["rechts"])
        p1, p2 = sorted((l[2], r[2]))
        if p2 - p1 < 0.3:
            continue
        hoehe, brust = OEFFNUNG_VORGABE[art]
        if art == "fensterfront":
            hoehe = min(hoehe, raumhoehe - 0.05)
        gemessen_bru = False
        if o.get("unten") and art in ("fenster", "durchreiche"):
            b = float(plan.hoehe(np.array(o["unten"], float)))
            if 0.0 <= b < raumhoehe - 0.4:
                brust, gemessen_bru = round(b, 2), True
                hoehe = min(hoehe, raumhoehe - b - 0.2)
        hoehe_gem = False
        if o.get("oben"):
            # Grundriss-Modus: Oberkante (Sturz) angepeilt
            h_o = float(plan.hoehe(np.array(o["oben"], float)))
            if brust + 0.3 < h_o <= raumhoehe + 0.02:
                hoehe, hoehe_gem = round(min(h_o, raumhoehe) - brust, 2), True
        norm = None
        if art == "tuer":
            # auf die naechste Normtuer einrasten, Mitte bleibt
            norm, nb = tuer_norm(p2 - p1)
            if norm:
                mitte = min(max((p1 + p2) / 2, nb / 2), max(l[1]["laenge"] - nb / 2, nb / 2))
                p1, p2 = mitte - nb / 2, mitte + nb / 2
                ziel = min(TUER_NORM_HOEHE, key=lambda h: abs(h - hoehe))
                if not hoehe_gem or abs(ziel - hoehe) <= NORM_TOLERANZ:
                    hoehe = ziel
        elif art in ("fenster", "fensterfront", "durchreiche"):
            nb, ok = _raster(p2 - p1)
            if ok:
                mitte = (p1 + p2) / 2
                p1, p2 = mitte - nb / 2, mitte + nb / 2
                norm = "raster"
            if hoehe_gem and art != "fensterfront":
                hoehe = _raster(hoehe)[0]
        eintrag = {"art": art, "wand": l[1]["id"], "abstand": round(max(p1, 0.0), 2),
                   "breite": round(p2 - p1, 2), "hoehe": round(hoehe, 2),
                   "bruestung": round(brust, 2), "gemessen": True,
                   "bruestung_gemessen": gemessen_bru, "hoehe_gemessen": hoehe_gem}
        if norm:
            eintrag["norm"] = norm
        if o.get("_laibung"):
            eintrag["laibung"] = o["_laibung"]
        aus.append(eintrag)
    return aus


def oeffnungen_bauen(paket, plan, waende, raumhoehe=RAUMHOEHE_VORGABE):
    paare = oeffnungen_paare(paket, plan, waende, raumhoehe)
    tipps = [p for p in paket.m.get("punkte") or [] if p.get("art") in ("tuer", "fenster")]
    if not tipps:
        return paare
    zu_wand = []
    for p in tipps:
        xy = plan.nach_plan(np.array(p["position"], float))
        hoehe = float(plan.hoehe(np.array(p["position"], float)))
        beste = None
        for w in waende:
            a, b = np.array(w["von"]), np.array(w["bis"])
            d = b - a
            s = float(np.clip((xy - a) @ d / (d @ d), 0, 1))
            abst = float(np.linalg.norm(a + s * d - xy))
            if beste is None or abst < beste[0]:
                beste = (abst, w, s * w["laenge"])
        if beste and beste[0] < 0.6:
            zu_wand.append({"art": p["art"], "wand": beste[1]["id"], "pos": beste[2],
                            "hoehe_tipp": hoehe})
    aus, benutzt = [], set()
    for i, a in enumerate(zu_wand):
        if i in benutzt:
            continue
        partner = None
        for j in range(i + 1, len(zu_wand)):
            b = zu_wand[j]
            if j not in benutzt and b["art"] == a["art"] and b["wand"] == a["wand"] \
                    and 0.4 < abs(b["pos"] - a["pos"]) < 3.0:
                partner = j
                break
        if a["art"] == "tuer":
            hoehe, brust, breite = TUER_HOEHE, 0.0, TUER_BREITE
        else:
            hoehe, brust, breite = FENSTER_HOEHE, FENSTER_BRUESTUNG, FENSTER_BREITE
        if partner is not None:
            benutzt.add(partner)
            p1, p2 = sorted((a["pos"], zu_wand[partner]["pos"]))
            aus.append({"art": a["art"], "wand": a["wand"], "abstand": round(p1, 2),
                        "breite": round(p2 - p1, 2), "hoehe": hoehe, "bruestung": brust,
                        "gemessen": True})
        else:
            aus.append({"art": a["art"], "wand": a["wand"],
                        "abstand": round(max(0.0, a["pos"] - breite / 2), 2),
                        "breite": breite, "hoehe": hoehe, "bruestung": brust,
                        "gemessen": False})
    # Ueberlappende Oeffnungen (ungenaue Tipps): Tuer vor Fenster, die erste gewinnt
    behalten = []
    for o in paare + sorted(aus, key=lambda o: o["art"] != "tuer"):
        if all(o["wand"] != k["wand"] or o["abstand"] >= k["abstand"] + k["breite"]
               or k["abstand"] >= o["abstand"] + o["breite"] for k in behalten):
            behalten.append(o)
    return behalten


# --- alles zusammen -----------------------------------------------------------

GUETE_STUFEN = ((3.0, "gut"), (7.0, "mittel"))   # Unschaerfe in cm -> Stufe, sonst "grob"


def guete(plan, wolke, waende):
    """Wie scharf liegen die Wandpunkte auf den gezeichneten Waenden?

    Je Wand die Streuung der Punkte quer zur Wand (robust, 1,48 x MAD) --
    verwaschene Waende heissen: Posen haben gewackelt oder das Handy war zu
    nah/zu schnell. Ein Mass fuer die Aufnahme, kein Beweis fuer die Laenge.
    """
    if not len(wolke):
        return {"stufe": "unbekannt", "unschaerfe_cm": None, "waende": {}}
    h = plan.hoehe(wolke)
    xy = plan.nach_plan(wolke[(h > 0.3) & (h < 2.1)])
    je = {}
    for w in waende:
        a, b = np.array(w["von"]), np.array(w["bis"])
        d = b - a
        lang = float(np.linalg.norm(d))
        if lang < 0.6:
            continue
        u = d / lang
        nrm = np.array([u[1], -u[0]])
        rel = xy - a
        e, q = rel @ u, rel @ nrm
        sel = (e > 0.2) & (e < lang - 0.2) & (np.abs(q) < 0.3)
        if sel.sum() < 80:
            continue
        qq = q[sel]
        mad = float(np.median(np.abs(qq - np.median(qq))))
        je[w["id"]] = round(1.4826 * mad * 100, 1)
    if not je:
        return {"stufe": "unbekannt", "unschaerfe_cm": None, "waende": {}}
    wert = float(np.median(list(je.values())))
    stufe = next((n for g, n in GUETE_STUFEN if wert < g), "grob")
    return {"stufe": stufe, "unschaerfe_cm": round(wert, 1), "waende": je}


def _wand_achsen(w):
    a, b = np.array(w["von"], float), np.array(w["bis"], float)
    d = b - a
    lang = float(np.linalg.norm(d))
    u = d / (lang or 1)
    return a, u, np.array([u[1], -u[0]]), lang      # aussen = rechts (Gegen-Uhrzeiger)


def nischen_finden(plan, wolke, waende, oeffnungen, raumhoehe, unschaerfe_cm=None):
    """Flaechen HINTER der Wandlinie (0,1-0,6 m), begrenzt in Breite und Hoehe."""
    from scipy import ndimage
    if not len(wolke):
        return []
    h = plan.hoehe(wolke)
    xy = plan.nach_plan(wolke)
    qmin = max(0.1, 3 * (unschaerfe_cm or 0) / 100)
    aus = []
    for w in waende:
        a, u, aussen, lang = _wand_achsen(w)
        if lang < 0.6:
            continue
        rel = xy - a
        e, q = rel @ u, rel @ aussen
        sel = (e > 0.1) & (e < lang - 0.1) & (q > qmin) & (q < 0.65) & (h > 0.05) & (h < raumhoehe - 0.05)
        if sel.sum() < 60:
            continue
        ne, nh = int(lang / ZELLE) + 1, int(raumhoehe / ZELLE) + 1
        ie = (e[sel] / ZELLE).astype(int).clip(0, ne - 1)
        ih = (h[sel] / ZELLE).astype(int).clip(0, nh - 1)
        zahl = np.zeros((ne, nh))
        np.add.at(zahl, (ie, ih), 1)
        marken, n = ndimage.label(ndimage.binary_closing(zahl >= 2, iterations=2))
        for k in range(1, n + 1):
            z = np.argwhere(marken == k)
            (e0, h0), (e1, h1) = z.min(0) * ZELLE, (z.max(0) + 1) * ZELLE
            if e1 - e0 < 0.3 or h1 - h0 < 0.3 or zahl[marken == k].sum() < 40:
                continue
            if any(o["wand"] == w["id"] and min(e1, o["abstand"] + o["breite"]) - max(e0, o["abstand"])
                   > 0.5 * (e1 - e0) for o in oeffnungen):
                continue           # Tuer/Fenster, keine Nische
            if h0 < 0.1 and h1 > 1.8:
                continue           # bodentief und hoch: eher Durchgang
            drin = sel.copy()
            drin[sel] = marken[ie, ih] == k
            aus.append({"art": "nische", "wand": w["id"], "abstand": round(float(e0), 2),
                        "breite": round(float(e1 - e0), 2), "hoehe": round(float(h1 - h0), 2),
                        "bruestung": round(float(h0), 2),
                        "tiefe": round(float(np.median(q[drin])), 2), "gemessen": True})
    return aus


def dachschraegen_finden(plan, wolke, waende, raumhoehe):
    """Decke, die von einer Wand aus schraeg ansteigt: Profil der hoechsten
    Punkte ueber dem Abstand zur Wand ist eine Gerade (20-60 Grad)."""
    if not len(wolke):
        return []
    h = plan.hoehe(wolke)
    xy = plan.nach_plan(wolke)
    aus = []
    for w in waende:
        a, u, aussen, lang = _wand_achsen(w)
        if lang < 1.5:
            continue
        rel = xy - a
        e, d = rel @ u, -(rel @ aussen)          # d = Abstand nach innen
        sel = (e > 0.3) & (e < lang - 0.3) & (d > 0.15) & (d < 3.5) & (h > 0.8)
        if sel.sum() < 200:
            continue
        bins = np.arange(0.15, 3.5, 0.1)
        pd, ph = d[sel], h[sel]
        prof = []
        for b0 in bins:
            m = (pd >= b0) & (pd < b0 + 0.1)
            if m.sum() >= 15:
                prof.append((b0 + 0.05, float(np.percentile(ph[m], 95))))
        # nur das zusammenhaengende Stueck ab der Wand, bis die Decke erreicht ist
        lauf = []
        for x, y in prof:
            if y >= raumhoehe - 0.1:
                break
            lauf.append((x, y))
        prof = lauf if prof and prof[0][0] < 0.6 else []
        if len(prof) < 5:
            continue
        X, Y = np.array(prof).T
        steig, kn = np.polyfit(X, Y, 1)
        rest = float(np.std(Y - (steig * X + kn)))
        if 0.36 < steig < 1.73 and rest < 0.06 and 0.3 < kn < raumhoehe - 0.4 and X.max() - X.min() > 0.6:
            aus.append({"art": "dachschraege", "wand": w["id"], "kniestock": round(float(kn), 2),
                        "neigung_grad": round(float(np.degrees(np.arctan(steig))), 1), "gemessen": True})
    return aus


def unterzuege_finden(plan, wolke, umriss, raumhoehe):
    """Langer schmaler Balken knapp unter der Decke, quer durch den Raum."""
    from scipy import ndimage
    if not len(wolke):
        return []
    h = plan.hoehe(wolke)
    sel = (h > raumhoehe - 0.7) & (h < raumhoehe - 0.08)
    if sel.sum() < 100:
        return []
    xy, hh = plan.nach_plan(wolke[sel]), h[sel]
    x0, y0 = umriss.min(0)
    x1, y1 = umriss.max(0)
    nx, ny = int((x1 - x0) / ZELLE) + 1, int((y1 - y0) / ZELLE) + 1
    kern = _polygon_maske(umriss, x0, y0, nx, ny, 0.2)
    ix = ((xy[:, 0] - x0) / ZELLE).astype(int)
    iy = ((xy[:, 1] - y0) / ZELLE).astype(int)
    ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
    ix, iy, hh = ix[ok], iy[ok], hh[ok]
    drin = kern[ix, iy]
    ix, iy, hh = ix[drin], iy[drin], hh[drin]
    zahl = np.zeros((nx, ny))
    np.add.at(zahl, (ix, iy), 1)
    marken, n = ndimage.label(ndimage.binary_closing(zahl >= 3, iterations=2))
    aus = []
    for k in range(1, n + 1):
        z = np.argwhere(marken == k)
        (a, b), (c, d) = z.min(0), z.max(0)
        bx, by = (c - a + 1) * ZELLE, (d - b + 1) * ZELLE
        lang, breit = max(bx, by), min(bx, by)
        if lang < 1.2 or not (0.08 <= breit <= 0.7) or lang / breit < 3:
            continue
        unter = float(np.percentile(hh[marken[ix, iy] == k], 10))
        quer = (iy if bx >= by else ix)[marken[ix, iy] == k] * ZELLE
        breit = float(np.percentile(quer, 95) - np.percentile(quer, 5)) + ZELLE
        # Ein Unterzug traegt von Wand zu Wand: er muss den Raum (ohne den
        # 0,2-m-Rand) weitgehend durchqueren und eine echte Balkenbreite haben.
        # Sonst: Garderobe, Tuerstuerze, Lampen, Regal oben.
        spann = (x1 - x0 if bx >= by else y1 - y0) - 0.4
        if breit < 0.12 or lang < 0.7 * spann:
            continue
        if bx >= by:      # laeuft in x: bis an die Waende verlaengern
            ym = float(y0 + (b + d + 1) / 2 * ZELLE)
            von, bis = [float(x0), ym], [float(x1), ym]
        else:
            xm = float(x0 + (a + c + 1) / 2 * ZELLE)
            von, bis = [xm, float(y0)], [xm, float(y1)]
        aus.append({"art": "unterzug", "von": [round(v, 2) for v in von], "bis": [round(v, 2) for v in bis],
                    "breite": round(float(breit), 2), "hoehe": round(float(raumhoehe - unter), 2),
                    "gemessen": True})
    return aus


def _getippte_hoehe(paket):
    """Raumhoehe aus von Hand getippten Ecken (App ab 29.11.): Deckenumriss,
    sonst Oberkanten der Wandecken. Bezug ist der getippte Boden (umriss.y).
    Rueckgabe Meter oder None."""
    boden = [p[1] for p in (paket.m.get("umriss") or {}).get("punkte") or []]
    if not boden:
        return None
    by = float(np.median(boden))
    if isinstance((paket.m.get("boden") or {}).get("y"), (int, float)):
        by = float(paket.m["boden"]["y"])
    decke = paket.m.get("decke") or {}
    hoehen = [p[1] - by for p in decke.get("punkte") or []]
    # Grundriss-Modus: ein angepeilter Deckenpunkt reicht (Strahl auf die bekannte Wand)
    mindest = 1 if paket.m.get("modus") == "grundriss" else 3
    if len(hoehen) < mindest:
        # je Wand die hoechste Ecke; Stuerze/Laibungen sind niedriger -> oberes Feld
        oben = [max(p[1] for p in w["punkte"]) - by for w in paket.m.get("waende") or []
                if w.get("punkte")]
        oben = [h for h in oben if h > 1.9]
        hoehen = [h for h in oben if h >= max(oben) - 0.3] if oben else []
    if len(hoehen) < mindest:
        return None
    h = float(np.median(hoehen))
    return h if 1.9 < h < 4.5 else None


def richtung_aus_tipps(paket):
    """Hauptrichtung (Bogenmass, wie hauptrichtung()) aus dem getippten
    Bodenumriss: laengengewichtetes Mittel der Kantenwinkel modulo 90 Grad.
    None, wenn kein geschlossener Umriss oder die Kanten nicht rechtwinklig
    zueinander stehen."""
    u = paket.m.get("umriss") or {}
    p = np.array([(q[0], -q[2]) for q in u.get("punkte") or []], float)
    if not u.get("geschlossen") or len(p) < 4:
        return None
    d = np.roll(p, -1, 0) - p
    lang = np.hypot(d[:, 0], d[:, 1])
    gut = lang >= 0.3
    if gut.sum() < 3:
        return None
    phi = np.arctan2(d[gut, 1], d[gut, 0])
    z = (lang[gut] * np.exp(4j * phi)).sum()
    if abs(z) < 0.6 * lang[gut].sum():         # nicht ueberwiegend rechtwinklig
        return None
    return float(np.angle(z) / 4) % (math.pi / 2)


def decke_deuten(paket, vg):
    """Getippte Decke + Vorab-Angaben -> (raumhoehe, gemessen, abhaengung|None).

    Raumhoehe ist die ROHDECKE. Zwei Hoehenstufen in den Deckentipps (Bad
    29.11.: 2,50 hinten, 2,30 sonst) = teilweise abgehaengt; die tiefe Stufe
    wird ein Kasten. Eine Stufe + 'abgehaengt' angegeben = ganze Decke
    abgehaengt, die Rohdecke aus der Angabe in cm bzw. der Gebaeudeart."""
    boden = [p[1] for p in (paket.m.get("umriss") or {}).get("punkte") or []]
    pts = (paket.m.get("decke") or {}).get("punkte") or []
    if not boden or len(pts) < 3:
        return None
    by = float(np.median(boden))
    hs = np.array([p[1] - by for p in pts])
    ok = (hs > 1.7) & (hs < 4.5)
    if ok.sum() < 3:
        return None
    pts = [p for p, k in zip(pts, ok) if k]
    hs = hs[ok]
    abh = None
    stufen = None
    if vg.get("decke_abgehaengt") is not False:
        o = np.sort(hs)
        luecken = np.diff(o)
        k = int(np.argmax(luecken))
        if luecken[k] >= 0.07 and 2 <= k + 1 <= len(o) - 2:
            tief, hoch = o[:k + 1], o[k + 1:]
            if np.median(hoch) - np.median(tief) >= 0.1:
                stufen = (float(np.median(tief)), float(np.median(hoch)), float(o[k] + luecken[k] / 2))
    if stufen:
        uk, roh, grenze = stufen
        abh = {"unterkante": round(uk, 2), "gemessen": True,
               "_tief": [p for p, h in zip(pts, hs) if h < grenze],
               "_hoch": [p for p, h in zip(pts, hs) if h >= grenze]}
        return roh, True, abh
    h = float(np.median(hs))
    if vg.get("decke_abgehaengt"):
        # Liegt eine erkannte Deckenebene deutlich UNTER den Tipps, haengt
        # nur ein Teil ab und die Tipps sind die Rohdecke (Bad 29.11. 17:17:
        # Ecken auf 2,50 getippt, Ebenen bei 2,19 -> nicht 2,50 + 20 cm).
        tiefer = []
        for e in paket.m.get("ebenen") or []:
            if e.get("art") != "decke" or not e.get("polygon"):
                continue
            he = float(e["pose"]["t"][1]) - by
            if 1.8 < he < h - 0.08:
                R = quat_matrix(e["pose"]["q"])
                t = np.array(e["pose"]["t"], float)
                tiefer.append((he, np.array([[q[0], 0.0, q[1]] for q in e["polygon"]]) @ R.T + t))
        gh = GEBAEUDE_HOEHE.get(vg.get("gebaeude"))
        if tiefer:
            uk = h - vg["abhaengung_m"] if vg.get("abhaengung_m") else float(np.median([x for x, _ in tiefer]))
            return h, True, {"unterkante": round(uk, 2), "gemessen": not vg.get("abhaengung_m"),
                             "_flaeche": np.concatenate([f for _, f in tiefer]).tolist()}
        if gh and abs(h - gh) <= 0.07 and h + (vg.get("abhaengung_m") or ABHAENGUNG_VORGABE) > gh + 0.1:
            # Tipps treffen genau die uebliche Rohdecke -> sie SIND die Rohdecke;
            # wo die Abhaengung haengt, wissen wir nicht
            return h, True, None
        roh = h + (vg.get("abhaengung_m") or 0)
        if not vg.get("abhaengung_m"):
            roh = max(GEBAEUDE_HOEHE.get(vg.get("gebaeude"), 0), h + ABHAENGUNG_VORGABE)
        abh = {"unterkante": round(h, 2), "gemessen": False}
        return roh, bool(vg.get("abhaengung_m")), abh
    return h, True, None


def raumhoehe(paket, plan, wolke, boden_y, vg=None):
    """(hoehe, gemessen?) aus getippten Ecken, Deckenebene oder Deckenspitze der Tiefe."""
    vg = vg or {}
    hoehe, hoehe_gem = GEBAEUDE_HOEHE.get(vg.get("gebaeude"), RAUMHOEHE_VORGABE), False
    getippt = _getippte_hoehe(paket)
    # Deckenebenen: die groesste ist die Decke -- kleine sind Lampen,
    # Regalboeden, Hutablagen (Flur 29.11.: 2,47 m und 2,08 m gemittelt = 2,28)
    decken = [e for e in paket.m.get("ebenen") or [] if e.get("art") == "decke"]
    if getippt:
        hoehe, hoehe_gem = getippt, True
    elif decken:
        groesste = max(decken, key=lambda e: e.get("flaeche_m2") or 0)
        hoehe, hoehe_gem = float(groesste["pose"]["t"][1]) - boden_y, True
    elif len(wolke) > 5000:
        # Decke = waagrechte Flaeche -> deutliche Spitze im Hoehen-Histogramm
        # oberhalb 2 m (Station "Decke"). Das 99,5-%-Quantil allein traf Lampen.
        hh = plan.hoehe(wolke)
        oben = hh[(hh > 2.0) & (hh < 4.2)]
        if len(oben) >= 300:
            hist, kanten = np.histogram(oben, bins=np.arange(2.0, 4.25, 0.025))
            i = int(np.argmax(hist))
            if hist[i] >= 150:
                nah = oben[np.abs(oben - (kanten[i] + 0.0125)) < 0.05]
                hoehe, hoehe_gem = float(np.median(nah)), True
    if not (1.9 < hoehe < 4.5):
        hoehe, hoehe_gem = GEBAEUDE_HOEHE.get(vg.get("gebaeude"), RAUMHOEHE_VORGABE), False
    return hoehe, hoehe_gem


def abhaengung_polygon(abh, plan, umriss):
    """Wo haengt die Decke? Jede Umriss-Ecke bekommt die Stufe des naechsten
    Deckentipps; zwischen hoher und tiefer Ecke liegt die Kante in der Mitte
    (geschaetzt). Alle tief = ganze Decke (polygon None)."""
    aus = {"unterkante": abh["unterkante"], "polygon": None, "gemessen": abh.get("gemessen", False)}
    tief, hoch = abh.get("_tief") or [], abh.get("_hoch") or []
    if abh.get("_flaeche"):
        # Flaeche aus den tieferen Deckenebenen: achsparalleles Rechteck, im Raum
        f = plan.nach_plan(np.array(abh["_flaeche"], float))
        lo, hi = f.min(0), f.max(0)
        poly = [tuple(map(float, q)) for q in umriss]
        # Umriss mit dem Rechteck schneiden (Sutherland-Hodgman, Rechteck konvex)
        for achse, grenze, unten in ((0, lo[0], True), (0, hi[0], False), (1, lo[1], True), (1, hi[1], False)):
            innen = (lambda q: q[achse] >= grenze) if unten else (lambda q: q[achse] <= grenze)
            neu_ = []
            for i, q in enumerate(poly):
                v = poly[i - 1]
                if innen(q) != innen(v):
                    t_ = (grenze - v[achse]) / ((q[achse] - v[achse]) or 1e-9)
                    neu_.append((v[0] + t_ * (q[0] - v[0]), v[1] + t_ * (q[1] - v[1])))
                if innen(q):
                    neu_.append(q)
            poly = neu_
            if not poly:
                break
        if len(poly) >= 3 and np.ptp(np.array(poly), 0).min() > 0.3:
            aus["polygon"] = [[round(x, 3), round(y, 3)] for x, y in poly]
            aus["kante_geschaetzt"] = True
        return aus
    if not tief or not hoch:
        return aus
    tp = plan.nach_plan(np.array(tief, float))
    hp = plan.nach_plan(np.array(hoch, float))
    n = len(umriss)
    ist_tief = [float(np.min(np.linalg.norm(tp - e, axis=1))) <= float(np.min(np.linalg.norm(hp - e, axis=1)))
                for e in umriss]
    if all(ist_tief):
        return aus
    poly = []
    for i in range(n):
        j = (i + 1) % n
        if ist_tief[i]:
            poly.append(umriss[i])
        if ist_tief[i] != ist_tief[j]:
            poly.append((umriss[i] + umriss[j]) / 2)
    if len(poly) >= 3:
        aus["polygon"] = [[round(float(x), 3), round(float(y), 3)] for x, y in poly]
        aus["kante_geschaetzt"] = True
    return aus


def _nische_auf_wand(a, b, tiefe, waende, hoehe, vg):
    m = (a + b) / 2
    for w in waende:
        p, q = np.array(w["von"]), np.array(w["bis"])
        d = q - p
        L = float(np.linalg.norm(d)) or 1
        u = d / L
        e = float((m - p) @ u)
        abst = abs(float((m - p) @ np.array([-u[1], u[0]])))
        if abst < 0.15 and 0 < e < L:
            e0 = max(0.0, min(float((a - p) @ u), float((b - p) @ u)))
            e1 = min(L, max(float((a - p) @ u), float((b - p) @ u)))
            return {"art": "nische", "wand": w["id"], "abstand": round(e0, 2),
                    "breite": round(e1 - e0, 2), "hoehe": round(hoehe - 0.02, 2), "bruestung": 0.0,
                    "tiefe": round(float(tiefe), 2), "gemessen": True, "von_hand": True,
                    "variante": "gefliest" if vg.get("raumart") == "bad" else None}
    return None


EINBAU_ARTEN = {"dusche": "dusche", "badewanne": "badewanne", "wc": "wc", "waschbecken": "waschbecken",
                "heizkoerper": "heizkoerper", "einbauschrank": "schrank", "schrank": "schrank",
                "waschmaschine": "sonstig"}


def einbauten_bauen(paket, plan, umriss, moebel, boden_y):
    """Von Hand markierte Einbauten (App: zwei Ecken diagonal am Boden, optional
    'oben'): gemessen, und sie ersetzen erkannte Dinge an derselben Stelle."""
    neu = []
    for e in paket.m.get("einbauten") or []:
        art = EINBAU_ARTEN.get(e.get("art"))
        pk = e.get("punkte") or []
        if not art or len(pk) < 2:
            continue
        xy = plan.nach_plan(np.array(pk[:2], float))
        (x0, y0), (x1, y1) = xy.min(0), xy.max(0)
        if max(x1 - x0, y1 - y0) < 0.15:
            continue
        mitte = [(x0 + x1) / 2, (y0 + y1) / 2]
        dreh = _naechste_wand(mitte, umriss)[1]
        bx, by = x1 - x0, y1 - y0
        breite, tiefe = (bx, by) if dreh in (0, 180) else (by, bx)
        hoehe = VORGABE_MASSE.get(art, (0, 0, 0.85))[2]
        if e.get("oben"):
            h = float(plan.hoehe(np.array(e["oben"], float)))
            if 0.05 < h < 3.0:
                hoehe = h
        eintrag = {"art": art, "mitte": [round(float(v), 2) for v in mitte],
                   "breite": round(float(breite), 2), "tiefe": round(float(tiefe), 2),
                   "hoehe": round(float(hoehe), 2), "drehung": dreh, "gemessen": True,
                   "farbe": "#f2f2f0", "von_hand": True}
        if e.get("art") == "waschmaschine":
            eintrag["name"] = "Waschmaschine"
        neu.append(eintrag)
    if not neu:
        return moebel

    def verdraengt(m):
        for e in neu:
            if (abs(m["mitte"][0] - e["mitte"][0]) < max(e["breite"], e["tiefe"]) / 2 + 0.2
                    and abs(m["mitte"][1] - e["mitte"][1]) < max(e["breite"], e["tiefe"]) / 2 + 0.2):
                return True
            if m["art"] == e["art"] and m["art"] in EINZELSTUECKE:
                return True
        return False

    bleibt = [m for m in moebel if not verdraengt(m)]
    nr = max([int(m["id"][1:]) for m in bleibt if str(m.get("id", "")).startswith("m")
              and m["id"][1:].isdigit()] or [0])
    for k, e in enumerate(neu, 1):
        e["id"] = f"m{nr + k}"
    return bleibt + neu


def dusche_in_nische(moebel, bauteile, waende, raumart):
    """Bad mit (getippter) Nische ab 75 cm und ohne Dusche/Wanne: die Nische
    ist die Duschnische (Berliner Standard) -> Dusche 90 x 90 hinein,
    geschaetzt."""
    ist_bad = raumart == "bad" or (raumart is None and any(m["art"] in ("wc", "waschbecken") for m in moebel))
    if not ist_bad or any(m["art"] in ("dusche", "badewanne") for m in moebel):
        return
    nach_id = {w["id"]: w for w in waende}
    for b in bauteile:
        if b.get("art") != "nische" or not b.get("von_hand") or b.get("breite", 0) < 0.75:
            continue
        w = nach_id[b["wand"]]
        p, q = np.array(w["von"]), np.array(w["bis"])
        u = (q - p) / (np.linalg.norm(q - p) or 1)
        aussen = np.array([u[1], -u[0]])
        br = min(0.9, float(b["breite"]))
        t = 0.9
        mitte = p + u * (b["abstand"] + b["breite"] / 2) + aussen * (b["tiefe"] - t / 2)
        dreh = {(0, 1): 0, (0, -1): 180, (1, 0): 90, (-1, 0): 270}.get(
            (int(round(aussen[0])), int(round(aussen[1]))), 0)
        nr = max([int(m["id"][1:]) for m in moebel if str(m.get("id", ""))[1:].isdigit()] or [0])
        moebel.append({"id": f"m{nr + 1}", "art": "dusche", "mitte": [round(float(v), 2) for v in mitte],
                       "breite": round(br, 2), "tiefe": t, "hoehe": 2.0, "drehung": dreh,
                       "gemessen": False, "farbe": "#f2f2f0"})
        b["variante"] = b.get("variante") or "gefliest"
        return


def _rechteck(m):
    b, t = (m["breite"], m["tiefe"]) if m.get("drehung", 0) in (0, 180) else (m["tiefe"], m["breite"])
    return m["mitte"][0] - b / 2, m["mitte"][1] - t / 2, m["mitte"][0] + b / 2, m["mitte"][1] + t / 2


def entzerren(moebel, umriss, schwenk=()):
    """Geschaetzte Moebel (Lage nur aus dem Foto) duerfen sich nicht mit
    anderen ueberlappen (Bad 29.11.: WC, Waschbecken und Dusche
    uebereinander), muessen im Raum stehen (nicht in der Nische, nicht hinter
    der Wand -- Bad 29.11. 17:17: Schrank halb draussen) und nicht im
    Tuerschwenk. Gemessene stehen fest; die geschaetzten werden der Reihe nach
    auf den naechsten freien Platz geschoben, zuerst entlang ihrer Wand."""
    umriss = np.asarray(umriss, float)
    fest = [m for m in moebel if m.get("gemessen") or m["art"] == "dusche"]

    def frei(r):
        x0, y0, x1, y1 = r[0] + 0.02, r[1] + 0.02, r[2] - 0.02, r[3] - 0.02
        probe = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1), ((x0 + x1) / 2, (y0 + y1) / 2),
                          ((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1), (x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)])
        if not all(_im_raum(q, umriss) for q in probe):
            return False
        if schwenk and _in_schwenk(probe, schwenk).any():
            return False
        for o in fest:
            b = _rechteck(o)
            if min(r[2], b[2]) - max(r[0], b[0]) > 0.02 and min(r[3], b[3]) - max(r[1], b[1]) > 0.02:
                return False
        return True

    schritte = np.arange(0.05, 3.0, 0.05)
    for m in moebel:
        if m in fest:
            continue
        k = 0 if m.get("drehung", 0) in (0, 180) else 1
        start = list(m["mitte"])
        wege = [(0.0, 0.0)]
        wege += [(v * s_, 0.0) if k == 0 else (0.0, v * s_) for v in schritte for s_ in (1, -1)]
        wege += [(0.0, v * s_) if k == 0 else (v * s_, 0.0) for v in schritte for s_ in (1, -1)]
        lo, hi = umriss.min(0), umriss.max(0)
        wege += sorted(((x - start[0], y - start[1]) for x in np.arange(lo[0], hi[0] + 0.01, 0.1)
                        for y in np.arange(lo[1], hi[1] + 0.01, 0.1)),
                       key=lambda d: d[0] ** 2 + d[1] ** 2)
        for dx, dy in wege:
            m["mitte"] = [start[0] + dx, start[1] + dy]
            if frei(_rechteck(m)):
                break
        else:
            m["mitte"] = start
        m["mitte"] = [round(float(v), 2) for v in m["mitte"]]
        fest.append(m)


def moebel_von_hand(paket_pfad) -> list | None:
    """Moebel, die der Mensch in Schritt 5 im Grundriss gesetzt hat
    (raum/einrichten.py). Plan-Koordinaten desselben Grundrisses."""
    try:
        liste = json.loads((Path(paket_pfad).parent / "moebel_hand.json").read_text())["moebel"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    aus = []
    for i, m in enumerate(liste, 1):
        e = {"id": f"m{i}", "art": m["art"], "mitte": m["mitte"], "breite": m["breite"],
             "tiefe": m["tiefe"], "hoehe": m["hoehe"], "drehung": m.get("drehung", 0),
             "gemessen": True, "von_hand": True,
             **{k: m[k] for k in ("typ", "name") if m.get(k)},
             "farbe": "#f2f2f0" if m["art"] in ("wc", "waschbecken", "dusche", "badewanne") else "#8a8f96"}
        if m.get("ausschnitt") and (Path(paket_pfad).parent / "raum" / m["ausschnitt"]).is_file():
            e["ausschnitt"] = m["ausschnitt"]
        aus.append(e)
    return aus


def rechnen(paket_pfad: Path, ausgabe: Path, kennung: str = "") -> dict:
    ausgabe.mkdir(parents=True, exist_ok=True)
    paket = Paket(paket_pfad)
    wolke, _ = punktwolke(paket)
    boden_y, boden_quelle = boden_finden(paket, wolke)
    winkel, sicher = hauptrichtung(paket, wolke, boden_y)
    getippt_w = richtung_aus_tipps(paket)
    if getippt_w is not None:
        # Der Mensch hat die Ecken getippt: seine Kanten geben die Achsen vor
        # (Bad 29.11.: Wolke 74 Grad, Tipps 52 Grad -> alle Waende schraeg).
        # Liegt die Wolke nah dran (< 3 Grad), ist sie feiner (viele Punkte).
        abw = abs((winkel - getippt_w + math.pi / 4) % (math.pi / 2) - math.pi / 4)
        if not (sicher and abw < math.radians(3)):
            winkel, sicher = getippt_w, True
    plan = Plan(winkel, boden_y)
    kameras = plan.nach_plan(np.array([b["pose"]["t"] for b in paket.bilder], float)) \
        if paket.bilder else np.zeros((0, 2))
    hinweise = []
    vg = vorgaben(paket)
    hoehe, hoehe_gem = raumhoehe(paket, plan, wolke, boden_y, vg)
    abhaengung = None
    gedeutet = decke_deuten(paket, vg)
    if gedeutet:
        hoehe, hoehe_gem, abhaengung = gedeutet
    # Bezug fuer "Wand niedriger als die Decke" (Sturz): die Decke, die man sieht
    sicht_decke = abhaengung["unterkante"] if abhaengung else hoehe

    ecken = [p for p in paket.m.get("punkte") or [] if p.get("art") == "ecke"]
    wolken_umriss, info = None, None
    if len(wolke) and not (paket.m.get("umriss") or {}).get("geschlossen"):
        h = plan.hoehe(wolke)
        try:
            hoch = (h > 2.25) & (h < hoehe - 0.15) if hoehe_gem else np.zeros(len(h), bool)
            band = (h > 0.3) & (h < 2.1)
            wolken_umriss, info = umriss_aus_wolke(plan.nach_plan(wolke[band]), kameras,
                                                   plan.nach_plan(wolke[hoch]) if hoch.any() else None,
                                                   h[band])
        except Exception:
            log.exception("Umriss aus der Wolke")
            wolken_umriss = None
    umfahren = paket.m.get("umriss") or {}
    umfahren_poly = None
    nischen_tipps = []
    if umfahren.get("geschlossen") and len(umfahren.get("punkte") or []) >= 3:
        h_all = plan.hoehe(wolke) if len(wolke) else np.zeros(0)
        wand_xy = plan.nach_plan(wolke[(h_all > 0.3) & (h_all < 2.1)]) if len(wolke) else None
        band_all = (h_all > 0.3) & (h_all < 2.1)
        tipps = plan.nach_plan(np.array(umfahren["punkte"], float))
        # Oberkante je Wand aus den getippten Wandecken (Station Waende)
        by_tipp = float(np.median([q[1] for q in umfahren["punkte"]]))
        oberkanten = [None] * len(tipps)
        for w in paket.m.get("waende") or []:
            k = w.get("kante")
            if isinstance(k, int) and 0 <= k < len(tipps) and w.get("punkte"):
                oberkanten[k] = max(q[1] for q in w["punkte"]) - by_tipp
        tipps, laibungen = laibungen_glaetten(tipps, oberkanten, sicht_decke if hoehe_gem else None)
        nischen_tipps = []
        if any(w.get("punkte") for w in paket.m.get("waende") or []):
            tipps, nischen_tipps = nischen_aus_tipps(tipps)
        oeff = []
        for o in paket.m.get("oeffnungen") or []:
            if not (o.get("links") and o.get("rechts")):
                continue
            l = plan.nach_plan(np.array([o["links"]], float))[0]
            r = plan.nach_plan(np.array([o["rechts"]], float))[0]
            tiefe = _in_laibung(l, r, laibungen)
            if tiefe:
                o["_laibung"] = tiefe
            oeff.append((l, r, o.get("art") in ("tuer", "durchgang", "fensterfront"), bool(tiefe)))
        if laibungen:
            hinweise.append(f"{len(laibungen)} Tür(en) in dicker Wand erkannt (Laibung), "
                            "die Wand ist dort gerade durchgezogen.")
        # Ueber einer Nische gilt die Tipplinie (die Wolke saehe die Rueckwand)
        oeff += [(a_, b_, True, True) for a_, b_, _ in nischen_tipps]
        umfahren_poly, umfahren_gem = umriss_aus_umfahren(
            tipps, wand_xy, winkel_fang=4.0 if vg["waende"] == "schief" else 20.0,
            wand_h=h_all[band_all] if len(wolke) else None, oeffnungen=oeff)
    if umfahren_poly is not None:
        umriss = umfahren_poly
        alle_gemessen = True
        quelle = "umfahren"
    elif wolken_umriss is not None:
        umriss = wolken_umriss
        alle_gemessen = all(info["gemessen"])
        quelle = "wolke"
    elif len(ecken) >= 3 and not len(wolke):
        # alte Einzel-Tipps (App bis 29.11.) nur noch ohne Tiefe -- sie waren
        # bei der ersten echten Aufnahme unbrauchbar
        umriss = rechtwinklig(plan.nach_plan(np.array([p["position"] for p in ecken], float)))
        alle_gemessen = True
        quelle = "ecken"
    else:
        rechteck, gem = waende_rechteck(plan, wolke, paket, kameras)
        if rechteck is None:
            raise ValueError("Aus der Aufnahme lässt sich kein Raum ablesen.")
        x0, x1, y0, y1 = rechteck
        umriss = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
        alle_gemessen = gem
        quelle = "tiefe" if len(wolke) else "ebenen"
        if not all(gem.values()):
            hinweise.append("Nicht alle Wände waren gut zu sehen. Die markierten Maße sind geschätzt.")
    umriss = _gegen_uhrzeiger(umriss)
    # Wurden auch die Waende von Hand getippt, hat der Mensch Schacht und
    # Vorsprung im Umriss gezeigt: auch flache (ab 4 cm) sind dann echt
    von_hand = quelle == "umfahren" and any(w.get("punkte") for w in paket.m.get("waende") or [])
    oeff_xy = [tuple(plan.nach_plan(np.array([o["links"], o["rechts"]], float)))
               for o in paket.m.get("oeffnungen") or [] if o.get("links") and o.get("rechts")]
    umriss, bauteil_rechtecke = bauteile_aus_umriss(umriss, 0.04 if von_hand else None, oeff_xy)
    # Ursprung links unten
    versatz = umriss.min(0)
    plan.versatz = versatz
    umriss = umriss - versatz

    waende = []
    for i, (a, b) in enumerate(zip(umriss, np.roll(umriss, -1, 0))):
        if isinstance(alle_gemessen, dict):
            d = b - a
            if abs(d[0]) >= abs(d[1]):
                seite = "unten" if a[1] < umriss[:, 1].mean() else "oben"
            else:
                seite = "links" if a[0] < umriss[:, 0].mean() else "rechts"
            # eine Wandlaenge ist gemessen, wenn beide angrenzenden Waende es sind
            quer = ("links", "rechts") if seite in ("unten", "oben") else ("unten", "oben")
            gem = alle_gemessen[quer[0]] and alle_gemessen[quer[1]]
        else:
            gem = bool(alle_gemessen)
        waende.append({"id": chr(ord("A") + i), "von": [round(float(v), 3) for v in a],
                       "bis": [round(float(v), 3) for v in b],
                       "laenge": round(float(np.linalg.norm(b - a)), 2), "gemessen": gem})

    bauteil_rechtecke = [(x0 - versatz[0], y0 - versatz[1], x1 - versatz[0], y1 - versatz[1], art)
                         for x0, y0, x1, y1, art in bauteil_rechtecke]
    if abhaengung:
        abhaengung = abhaengung_polygon(abhaengung, plan, umriss)
    # von Hand getippt: die (oft verwaschene) Wolke erfindet sonst zusaetzliche
    if hoehe_gem and not von_hand:
        for r in bauteile_aus_wolke(plan, wolke, umriss, hoehe):
            mx, my = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            if not any(b[0] - 0.1 <= mx <= b[2] + 0.1 and b[1] - 0.1 <= my <= b[3] + 0.1
                       for b in bauteil_rechtecke):
                bauteil_rechtecke.append(r)
    bauteile = []
    for n_, (x0, y0, x1, y1, art) in enumerate(bauteil_rechtecke, 1):
        mitte = [(x0 + x1) / 2, (y0 + y1) / 2]
        dreh = _naechste_wand(mitte, umriss)[1]
        bx, by = x1 - x0, y1 - y0
        breite, tiefe = (bx, by) if dreh in (0, 180) else (by, bx)
        bauteile.append({"id": f"b{n_}", "art": art, "variante": None,
                         "mitte": [round(float(v), 2) for v in mitte],
                         "breite": round(float(breite), 2), "tiefe": round(float(tiefe), 2),
                         "hoehe": None, "drehung": dreh, "gemessen": True})
    oeffnungen = oeffnungen_bauen(paket, plan, waende, hoehe)
    for a_, b_, tiefe_ in nischen_tipps:
        ni = _nische_auf_wand(a_ - versatz, b_ - versatz, tiefe_, waende, hoehe, vg)
        if ni:
            ni["id"] = f"b{len(bauteile) + 1}"
            poly = (abhaengung or {}).get("polygon")
            m_ = (a_ + b_) / 2 - versatz
            if abhaengung and (poly is None or _im_raum(m_, np.array(poly)) or
                               any(_im_raum(m_ + d, np.array(poly)) for d in ((0, .15), (0, -.15), (.15, 0), (-.15, 0)))):
                # unter der Abhaengung endet die Nische an deren Unterkante
                ni["hoehe"] = round(abhaengung["unterkante"] - 0.02, 2)
            bauteile.append(ni)
    guete_info = guete(plan, wolke, waende)
    if hoehe_gem:
        weitere = ((nischen_finden(plan, wolke, waende, oeffnungen, hoehe, guete_info.get("unschaerfe_cm"))
                    if guete_info["stufe"] in ("gut", "mittel") else [])
                   + dachschraegen_finden(plan, wolke, waende, hoehe)
                   + unterzuege_finden(plan, wolke, umriss, hoehe))
        for b in weitere:
            b["id"] = f"b{len(bauteile) + 1}"
            b["variante"] = None
            bauteile.append(b)
    if von_hand:
        guete_info["waende_getippt"] = True
    if guete_info["stufe"] == "grob" and von_hand:
        hinweise.append("Die Wandmaße kommen aus deinen Tipps. Die Tiefenaufnahme war verwaschen, "
                        "deshalb sind die Möbel nur grob – nächstes Mal bei Station Möbel langsamer "
                        "und mit 1–2 m Abstand.")
    elif guete_info["stufe"] == "grob":
        hinweise.append("Die Wände sind in der Aufnahme verwaschen. Nächstes Mal langsamer und "
                        "mit 1–2 m Abstand, dann werden die Maße genauer.")
    if tuer_aufschlag(umriss, oeffnungen, vg["raumart"]):
        hinweise.append("Flur erkannt: Die Türen sind nach außen aufschlagend gezeichnet "
                        "(Zimmertüren gehen ins Zimmer auf).")
    schwenk = tuer_schwenkbereiche(waende, oeffnungen)
    hand = moebel_von_hand(paket_pfad)
    funde = []
    if hand is not None:
        # Schritt 5: der Mensch hat die Moebel im Grundriss gesetzt -- das gilt
        moebel = hand
    else:
        funde = erkennungen(paket, plan)
        moebel = moebel_bauen(plan, wolke, umriss, paket, funde, ausgabe, bauteile, hoehe,
                              schwenk, vg["raumart"])
        # Grundriss-Modus: Moebel kommen nur ueber die Einzeichnen-Seite (30.11.:
        # die App schickte eine ungewollte "Dusche" als Einbau mit)
        if paket.m.get("modus") != "grundriss":
            moebel = einbauten_bauen(paket, plan, umriss, moebel, boden_y)
        dusche_in_nische(moebel, bauteile, waende, vg["raumart"])
        entzerren(moebel, umriss, schwenk)
    # flache Kleinteile ohne Erkennung (Schuhe, Taschen, Matten) sind keine Moebel
    moebel = [m for m in moebel if not (m.get("art") == "sonstig" and (m.get("hoehe") or 1) < 0.15)]

    if not len(wolke) and paket.bilder:
        hinweise.append("Ohne Tiefenbilder: Möbel sind nur grob eingezeichnet.")
    if not sicher:
        hinweise.append("Die Ausrichtung der Wände war unsicher.")
    if boden_quelle == "geschaetzt":
        hinweise.append("Der Boden wurde nicht erkannt, die Höhen sind geschätzt.")

    raum = {"format": "raum/1", "kennung": kennung, "titel": "Raum",
            "massstab": 1.0, "raumhoehe": round(hoehe, 2), "raumhoehe_gemessen": hoehe_gem,
            "umriss": [[round(float(x), 3), round(float(y), 3)] for x, y in umriss],
            "waende": waende, "oeffnungen": oeffnungen, "moebel": moebel, "bauteile": bauteile,
            "guete": guete_info, "vorgaben": vg,
            "_herkunft": {"umriss": quelle, "boden": boden_quelle,
                          "winkel_grad": round(math.degrees(winkel), 1),
                          "punkte": int(len(wolke)), "funde": len(funde), "moebel": "hand" if hand is not None else "erkannt",
                          "hinweise": hinweise,
                          "modus": paket.m.get("modus") or "voll",
                          "referenz": paket.m.get("referenz")}}
    if abhaengung:
        raum["abhaengung"] = abhaengung
    (ausgabe / "raum.json").write_text(json.dumps(raum, ensure_ascii=False, indent=2))
    return raum


def skalieren(raum: dict, faktor: float) -> dict:
    """Alles mit einem Faktor nachskalieren (Referenzmass)."""
    r = json.loads(json.dumps(raum))
    r["massstab"] = round(float(r.get("massstab", 1.0)) * faktor, 5)
    r["umriss"] = [[round(x * faktor, 3), round(y * faktor, 3)] for x, y in r["umriss"]]
    for w in r["waende"]:
        w["von"] = [round(v * faktor, 3) for v in w["von"]]
        w["bis"] = [round(v * faktor, 3) for v in w["bis"]]
        w["laenge"] = round(w["laenge"] * faktor, 2)
    for o in r["oeffnungen"]:
        o["abstand"] = round(o["abstand"] * faktor, 2)
        if o.get("gemessen") and not o.get("norm"):
            o["breite"] = round(o["breite"] * faktor, 2)
    for m in r["moebel"]:
        m["mitte"] = [round(v * faktor, 2) for v in m["mitte"]]
        for k in ("breite", "tiefe", "hoehe"):
            m[k] = round(m[k] * faktor, 2)
    for b in r.get("bauteile") or []:
        if "mitte" in b:
            b["mitte"] = [round(v * faktor, 2) for v in b["mitte"]]
        for k in ("breite", "tiefe", "hoehe", "abstand"):
            if b.get(k) is not None:
                b[k] = round(b[k] * faktor, 2)
        for k in ("von", "bis"):
            if b.get(k):
                b[k] = [round(v * faktor, 2) for v in b[k]]
        if b.get("kniestock") is not None:
            b["kniestock"] = round(b["kniestock"] * faktor, 2)
    r["raumhoehe"] = round(r["raumhoehe"] * faktor, 2)
    if r.get("abhaengung"):
        a = r["abhaengung"]
        a["unterkante"] = round(a["unterkante"] * faktor, 2)
        if a.get("polygon"):
            a["polygon"] = [[round(x * faktor, 3), round(y * faktor, 3)] for x, y in a["polygon"]]
    return r

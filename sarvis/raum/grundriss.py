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

log = logging.getLogger("sarvis.raum")

ZELLE = 0.05                 # Rastergroesse fuer Histogramme/Belegung (m)
TUER_BREITE = 0.885          # Norm-Rohbaumass, wenn nur ein Tipp
TUER_HOEHE = 2.01
FENSTER_BREITE = 1.00
FENSTER_HOEHE = 1.20
FENSTER_BRUESTUNG = 0.90
RAUMHOEHE_VORGABE = 2.50
WAND_ABSTAND = 0.12          # Moebel naeher als das an der Wand gelten als Wand
KONFIDENZ_MIN = 120          # 0..255, ARCore-Rohtiefe

# Uebliche Groessen, wenn ein Moebel nur im Bild erkannt wurde (b, t, h)
VORGABE_MASSE = {
    "sofa": (2.0, 0.9, 0.85), "sessel": (0.85, 0.85, 0.9), "bett": (1.6, 2.05, 0.5),
    "tisch": (1.4, 0.85, 0.75), "stuhl": (0.45, 0.5, 0.9), "tv": (1.2, 0.08, 0.7),
    "pflanze": (0.45, 0.45, 1.0), "kuehlschrank": (0.6, 0.65, 1.8),
    "herd": (0.6, 0.6, 0.9), "spuele": (0.8, 0.6, 0.9), "wc": (0.38, 0.6, 0.4),
}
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

def hindernisse(plan: Plan, wolke, umriss, bilder_n):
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
    # Hindernisse, nicht direkt an der Wand
    innen = (xy[:, 0] > ux0 + WAND_ABSTAND) & (xy[:, 0] < ux1 - WAND_ABSTAND) & \
            (xy[:, 1] > uy0 + WAND_ABSTAND) & (xy[:, 1] < uy1 - WAND_ABSTAND)
    ix, iy, hh = raster((h > 0.06) & (h < 2.3) & innen)
    if len(ix) < 200:
        return []
    zahl = np.zeros((nx, ny))
    np.add.at(zahl, (ix, iy), 1)
    hoch = np.zeros((nx, ny))
    np.maximum.at(hoch, (ix, iy), hh)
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
        kand = []
        kand.append((a, frei[0:a, b:d + 1], ("a", 0)))
        kand.append((nx - 1 - c, frei[c + 1:nx, b:d + 1], ("c", nx - 1)))
        kand.append((b, frei[a:c + 1, 0:b], ("b", 0)))
        kand.append((ny - 1 - d, frei[a:c + 1, d + 1:ny], ("d", ny - 1)))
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
    x0, y0 = umriss.min(0)
    x1, y1 = umriss.max(0)
    an_wand = min(block["x0"] - x0, x1 - block["x1"], block["y0"] - y0, y1 - block["y1"]) < 0.35
    if hoch > 1.4 and an_wand:
        return "schrank" if kurz > 0.45 else "regal"
    if 0.6 < hoch <= 1.4 and an_wand and kurz < 0.65:
        return "kommode"
    if hoch < 0.35 and kurz < 0.2 and an_wand:
        return "heizkoerper"
    return "sonstig"


def _drehung(mitte, umriss):
    """Vorderseite weg von der naechsten Wand (0 = Vorderseite zeigt nach -y)."""
    x0, y0 = umriss.min(0)
    x1, y1 = umriss.max(0)
    abst = {180: mitte[1] - y0,      # Wand unten -> Front zeigt nach +y
            0: y1 - mitte[1],        # Wand oben -> Front nach -y
            270: mitte[0] - x0,      # Wand links -> Front nach +x
            90: x1 - mitte[0]}       # Wand rechts -> Front nach -x
    return min(abst, key=abst.get)


def _farbe(bild, box):
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    stueck = bild.crop((int(x1 + w * .3), int(y1 + h * .3), int(x2 - w * .3), int(y2 - h * .3)))
    a = np.asarray(stueck.resize((16, 16))).reshape(-1, 3)
    r, g, b = np.median(a, 0).astype(int)
    return f"#{r:02x}{g:02x}{b:02x}"


def moebel_bauen(plan, wolke, umriss, paket, funde, ausgabe: Path):
    bloecke = hindernisse(plan, wolke, umriss, len(paket.bilder))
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
    # lose Funde zusammenfassen (dasselbe Ding in vielen Bildern)
    gruppen = []
    for f in sorted(lose, key=lambda f: -f["wert"]):
        for g in gruppen:
            if g[0]["art"] == f["art"] and np.linalg.norm(g[0]["xy"] - f["xy"]) < 0.5:
                g.append(f)
                break
        else:
            gruppen.append([f])
    for g in gruppen:
        if len(g) < 2 and g[0]["wert"] < 0.6:
            continue        # nur einmal und unsicher gesehen: weglassen
        art = g[0]["art"]
        if art not in VORGABE_MASSE:
            continue
        xy = np.median([f["xy"] for f in g], 0)
        b, t, h = VORGABE_MASSE[art]
        gemessene = [f["breite_m"] for f in g if f["breite_m"]]
        if gemessene and art not in ("stuhl", "pflanze"):
            b = float(np.clip(np.median(gemessene), b * 0.5, b * 1.8))
        dreh = _drehung(xy, umriss)
        moebel.append({"art": art, "mitte": [float(xy[0]), float(xy[1])], "breite": b,
                       "tiefe": t, "hoehe": h, "drehung": dreh, "gemessen": False,
                       "_fund": max(g, key=lambda f: f["flaeche"]), "_quelle": "bild"})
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

def oeffnungen_bauen(paket, plan, waende):
    tipps = [p for p in paket.m.get("punkte") or [] if p.get("art") in ("tuer", "fenster")]
    if not tipps:
        return []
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
    return aus


# --- alles zusammen -----------------------------------------------------------

def rechnen(paket_pfad: Path, ausgabe: Path, kennung: str = "") -> dict:
    ausgabe.mkdir(parents=True, exist_ok=True)
    paket = Paket(paket_pfad)
    wolke, _ = punktwolke(paket)
    boden_y, boden_quelle = boden_finden(paket, wolke)
    winkel, sicher = hauptrichtung(paket, wolke, boden_y)
    plan = Plan(winkel, boden_y)
    kameras = plan.nach_plan(np.array([b["pose"]["t"] for b in paket.bilder], float)) \
        if paket.bilder else np.zeros((0, 2))
    hinweise = []

    ecken = [p for p in paket.m.get("punkte") or [] if p.get("art") == "ecke"]
    if len(ecken) >= 3:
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

    # Raumhoehe
    hoehe, hoehe_gem = RAUMHOEHE_VORGABE, False
    decken = [e for e in paket.m.get("ebenen") or [] if e.get("art") == "decke"]
    if decken:
        hoehe, hoehe_gem = float(np.median([e["pose"]["t"][1] for e in decken])) - boden_y, True
    elif len(wolke) > 5000:
        oben = np.percentile(plan.hoehe(wolke), 99.5)
        if 2.1 < oben < 3.6:
            hoehe, hoehe_gem = float(oben), True
    if not (1.9 < hoehe < 4.5):
        hoehe, hoehe_gem = RAUMHOEHE_VORGABE, False

    funde = erkennungen(paket, plan)
    moebel = moebel_bauen(plan, wolke, umriss, paket, funde, ausgabe)
    oeffnungen = oeffnungen_bauen(paket, plan, waende)

    if not len(wolke):
        hinweise.append("Ohne Tiefenbilder: Möbel sind nur grob eingezeichnet.")
    if not sicher:
        hinweise.append("Die Ausrichtung der Wände war unsicher.")
    if boden_quelle == "geschaetzt":
        hinweise.append("Der Boden wurde nicht erkannt, die Höhen sind geschätzt.")
    if quelle != "ecken":
        hinweise.append("Tipp: Bei verwinkelten Räumen die Ecken antippen, dann stimmt die Form genau.")

    raum = {"format": "raum/1", "kennung": kennung, "titel": "Raum",
            "massstab": 1.0, "raumhoehe": round(hoehe, 2), "raumhoehe_gemessen": hoehe_gem,
            "umriss": [[round(float(x), 3), round(float(y), 3)] for x, y in umriss],
            "waende": waende, "oeffnungen": oeffnungen, "moebel": moebel,
            "_herkunft": {"umriss": quelle, "boden": boden_quelle,
                          "winkel_grad": round(math.degrees(winkel), 1),
                          "punkte": int(len(wolke)), "funde": len(funde),
                          "hinweise": hinweise}}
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
        if o.get("gemessen"):
            o["breite"] = round(o["breite"] * faktor, 2)
    for m in r["moebel"]:
        m["mitte"] = [round(v * faktor, 2) for v in m["mitte"]]
        for k in ("breite", "tiefe", "hoehe"):
            m[k] = round(m[k] * faktor, 2)
    r["raumhoehe"] = round(r["raumhoehe"] * faktor, 2)
    return r

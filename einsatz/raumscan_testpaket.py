"""Kuenstliches Raumscan-Paket mit bekannten Massen (Pruefstand fuer sarvis/raum).

Ein Quader-Raum mit Quader-Moebeln wird aus Sicht einer Handykamera
"aufgenommen": Tiefenbilder per Strahlschnitt, Posen nach denselben
Konventionen wie RAUMSCAN-FORMAT.md (ARCore: +Y oben, Kamera blickt -Z,
Pose = Kamera->Welt). Beweist NICHT, dass ARCore so liefert -- nur, dass
die Rechnung bei sauberen Daten die richtigen Masse findet.

  python einsatz/raumscan_testpaket.py ziel.zip [--drehung 30] [--ohne-tiefe] [--ecken]
"""
import argparse
import io
import json
import math
import zipfile

import numpy as np

RAUM = (4.20, 3.40, 2.50)          # Breite x, Tiefe z, Hoehe
BODEN_Y = -1.30                    # ARCore-Ursprung = Startpunkt des Handys
# (art, x0, z0, x1, z1, hoehe) in Raumkoordinaten, Ursprung Ecke
MOEBEL = [("sofa", 1.0, 2.45, 3.1, 3.35, 0.85),
          ("schrank", 0.05, 0.6, 0.65, 1.8, 2.0),
          ("tisch", 1.6, 1.0, 3.0, 1.8, 0.75)]
B, H = 1920, 1440
TB, TH = 160, 120
FX = FY = 1450.0


def quat_aus_matrix(R):
    w = math.sqrt(max(0, 1 + R[0, 0] + R[1, 1] + R[2, 2])) / 2
    x = math.copysign(math.sqrt(max(0, 1 + R[0, 0] - R[1, 1] - R[2, 2])) / 2, R[2, 1] - R[1, 2])
    y = math.copysign(math.sqrt(max(0, 1 - R[0, 0] + R[1, 1] - R[2, 2])) / 2, R[0, 2] - R[2, 0])
    z = math.copysign(math.sqrt(max(0, 1 - R[0, 0] - R[1, 1] + R[2, 2])) / 2, R[1, 0] - R[0, 1])
    return [x, y, z, w]


def blick(gier, neigung):
    """Kamera->Welt-Rotation: erst um Y (Gier), dann um X (Neigung)."""
    cg, sg = math.cos(gier), math.sin(gier)
    cn, sn = math.cos(neigung), math.sin(neigung)
    Ry = np.array([[cg, 0, sg], [0, 1, 0], [-sg, 0, cg]])
    Rx = np.array([[1, 0, 0], [0, cn, -sn], [0, sn, cn]])
    return Ry @ Rx


def main():
    a = argparse.ArgumentParser()
    a.add_argument("ziel")
    a.add_argument("--drehung", type=float, default=30.0, help="Raum in der Welt gedreht (Grad)")
    a.add_argument("--ohne-tiefe", action="store_true")
    a.add_argument("--ecken", action="store_true", help="vier Ecken + Tuer antippen")
    a.add_argument("--rauschen", type=float, default=0.01, help="Tiefenrauschen (m)")
    a.add_argument("--umfahren", action="store_true",
                   help="Raum umfahren (Bodenpunkte, +-5 cm daneben) + Oeffnungen als Paare")
    a.add_argument("--schacht", action="store_true",
                   help="Schacht in der Ecke (x 3,8-4,2, z 0-0,35) + Vorsprung an Wand x=0 (z 2,0-2,5, 0,3 tief), bis zur Decke")
    a.add_argument("--nische", action="store_true",
                   help="Nische in Wand z=3,4: x 2,0-2,8, Hoehe 0,9-2,0, 0,3 tief")
    a.add_argument("--unterzug", action="store_true",
                   help="Unterzug quer: z 1,6-1,9, 0,3 hoch unter der Decke")
    a.add_argument("--schraege", action="store_true",
                   help="Dachschraege ueber Wand z=0: Kniestock 1,0 m, 45 Grad")
    a.add_argument("--decke", action="store_true", help="jedes 9. Bild nach oben (Station Decke)")
    a.add_argument("--verdeckt", action="store_true",
                   help="mit --umfahren: zwei Ecken 0,4-0,6 m vor der Ecke getippt (Schrank davor)")
    arg = a.parse_args()
    rng = np.random.default_rng(1)

    # Raum -> Welt: um Y drehen, verschieben
    d = math.radians(arg.drehung)
    W = np.array([[math.cos(d), 0, math.sin(d)], [0, 1, 0], [-math.sin(d), 0, math.cos(d)]])
    ursprung = np.array([-1.8, BODEN_Y, -1.5])

    def welt(p):
        return W @ np.asarray(p, float) + ursprung

    def lokal(p):
        return W.T @ (np.asarray(p, float) - ursprung)

    kisten = [(np.array([x0, 0, z0]), np.array([x1, h, z1])) for _, x0, z0, x1, z1, h in MOEBEL]
    if arg.unterzug:
        kisten += [(np.array([0, RAUM[2] - 0.3, 1.6]), np.array([RAUM[0], RAUM[2], 1.9]))]
    if arg.schacht:
        kisten += [(np.array([3.8, 0, 0]), np.array([RAUM[0], RAUM[2], 0.35])),
                   (np.array([0, 0, 2.0]), np.array([0.3, RAUM[2], 2.5]))]

    def schneiden(o, r):
        """o, r in Raumkoordinaten (N,3) -> Strahlparameter t."""
        t = np.full(len(o), np.inf)
        # Innenseite des Raums: groesstes t, an dem der Strahl den Quader verlaesst
        lo, hi = np.zeros(3), np.array([RAUM[0], RAUM[2], RAUM[1]])
        with np.errstate(divide="ignore", invalid="ignore"):
            t1, t2 = (lo - o) / r, (hi - o) / r
        aus = np.nanmin(np.where(np.maximum(t1, t2) > 0, np.maximum(t1, t2), np.inf), 1)
        t = np.minimum(t, aus)
        if arg.nische:
            # Strahl trifft die Wand z=3,4 im Nischenfeld -> weiter bis zur Rueckwand
            p_ = o + r * t[:, None]
            im = (np.abs(p_[:, 2] - RAUM[1]) < 1e-6) & (p_[:, 0] > 2.0) & (p_[:, 0] < 2.8) & \
                 (p_[:, 1] > 0.9) & (p_[:, 1] < 2.0)
            with np.errstate(divide="ignore", invalid="ignore"):
                tz = (RAUM[1] + 0.3 - o[:, 2]) / r[:, 2]
                tx = np.where(r[:, 0] > 0, (2.8 - o[:, 0]) / r[:, 0], (2.0 - o[:, 0]) / r[:, 0])
                ty = np.where(r[:, 1] > 0, (2.0 - o[:, 1]) / r[:, 1], (0.9 - o[:, 1]) / r[:, 1])
            t = np.where(im, np.nanmin(np.stack([tz, tx, ty]), 0), t)
        if arg.schraege:
            # Ebene y = 1,0 + z (45 Grad), steigt von der Wand z=0 in den Raum
            with np.errstate(divide="ignore", invalid="ignore"):
                ts = (1.0 + o[:, 2] - o[:, 1]) / (r[:, 1] - r[:, 2])
            t = np.where((ts > 0) & (ts < t), ts, t)
        for k0, k1 in kisten:
            with np.errstate(divide="ignore", invalid="ignore"):
                a1, a2 = (k0 - o) / r, (k1 - o) / r
            ein = np.nanmax(np.minimum(a1, a2), 1)
            raus = np.nanmin(np.maximum(a1, a2), 1)
            treffer = (raus >= ein) & (ein > 0)
            t = np.where(treffer & (ein < t), ein, t)
        return t

    m = {"format": "raumscan/1",
         "geraet": {"modell": "Pruefstand", "android": "-", "arcore": "-", "app": "-"},
         "aufnahme": {"tiefe": "aus" if arg.ohne_tiefe else "automatisch",
                      "kamera": {"cpu_breite": B, "cpu_hoehe": H, "sensor_ausrichtung": 0, "fokus": "fest"}},
         "bilder": [], "ebenen": [], "punkte": [], "verlauf": []}
    buf = io.BytesIO()
    z = zipfile.ZipFile(buf, "w")
    from PIL import Image
    grau = io.BytesIO()
    Image.new("RGB", (B // 4, H // 4), (180, 180, 175)).save(grau, "JPEG")
    n = 72
    vv, uu = np.mgrid[0:TH, 0:TW] if False else np.mgrid[0:TH, 0:TB]
    sx = TB / B
    for i in range(n):
        gier = 2 * math.pi * i / n
        pos_lokal = np.array([2.1 + 0.4 * math.cos(gier), 1.5, 1.6 + 0.3 * math.sin(gier)])
        neig = -18 if i % 2 else -35
        if arg.decke and i % 9 == 0:
            neig = 45                      # Station "Decke": nach oben schwenken
        R_lokal = blick(gier, math.radians(neig))
        R = W @ R_lokal
        t = welt(pos_lokal)
        name = f"bilder/{i:04d}.jpg"
        z.writestr(name, grau.getvalue())
        b = {"datei": name, "zeit_ns": i * 400_000_000, "breite": B, "hoehe": H,
             "intrinsik": {"fx": FX, "fy": FY, "cx": B / 2, "cy": H / 2},
             "pose": {"t": t.tolist(), "q": quat_aus_matrix(R)}, "tracking": "TRACKING"}
        if not arg.ohne_tiefe:
            fx, cx, cy = FX * sx, B / 2 * sx, H / 2 * sx
            dk = np.stack([(uu + 0.5 - cx) / fx, -(vv + 0.5 - cy) / fx, -np.ones_like(uu, float)], -1).reshape(-1, 3)
            r = dk @ R_lokal.T                  # Richtung in Raumkoordinaten (z_kam = -1 -> t = Tiefe)
            tt = schneiden(np.repeat(pos_lokal[None], len(r), 0), r)
            tiefe = np.where(np.isfinite(tt), tt + rng.normal(0, arg.rauschen, len(tt)), 0)
            mm = (np.clip(tiefe, 0, 60) * 1000).astype("<u2").reshape(TH, TB)
            tn = f"tiefe/{i:04d}.u16"
            z.writestr(tn, mm.tobytes())
            b["tiefe"] = {"datei": tn, "breite": TB, "hoehe": TH}
        m["bilder"].append(b)
    # Boden als Ebene (Normale +Y), Polygon nur teilweise (unter Moebeln fehlt es)
    m["ebenen"].append({"id": "e1", "art": "boden", "flaeche_m2": 9.5,
                        "pose": {"t": welt([2.1, 0, 1.7]).tolist(), "q": quat_aus_matrix(W)},
                        "polygon": [[-1.6, -1.3], [1.6, -1.3], [1.6, 0.6], [-1.6, 0.6]]})
    # zwei Wandebenen (lokale Y-Achse = Normale, zeigt in den Raum)
    for mitte, normale in (([2.1, 1.2, 0.0], [0, 0, 1]), ([RAUM[0], 1.2, 1.7], [-1, 0, 0])):
        n_w = W @ np.array(normale, float)
        y = n_w
        x = np.cross(y, [0, 1, 0]); x /= np.linalg.norm(x)
        zz = np.cross(x, y)
        Rw = np.stack([x, y, zz], 1)
        m["ebenen"].append({"id": f"w{len(m['ebenen'])}", "art": "wand", "flaeche_m2": 4.0,
                            "pose": {"t": welt(mitte).tolist(), "q": quat_aus_matrix(Rw)},
                            "polygon": [[-1, -1], [1, -1], [1, 1], [-1, 1]]})
    if arg.ecken:
        for x, zz in ((0, 0), (RAUM[0], 0), (RAUM[0], RAUM[1]), (0, RAUM[1])):
            m["punkte"].append({"art": "ecke", "position": welt([x, 0, zz]).tolist()})
        # Tuer in der Wand z=0 zwischen x=0.9 und x=1.79 (zwei Tipps)
        for x in (0.9, 1.79):
            m["punkte"].append({"art": "tuer", "position": welt([x, 1.0, 0]).tolist()})
    if arg.umfahren:
        r = np.random.default_rng(7)
        ecken = [(0, 0), (RAUM[0], 0), (RAUM[0], RAUM[1]), (0, RAUM[1])]
        if arg.schacht:
            ecken = [(0, 0), (3.8, 0), (3.8, 0.35), (RAUM[0], 0.35), (RAUM[0], RAUM[1]), (0, RAUM[1]),
                     (0, 2.5), (0.3, 2.5), (0.3, 2.0), (0, 2.0)]
        if arg.verdeckt:
            ecken = [(0, 0), (RAUM[0] - 0.4, 0.4), (RAUM[0], RAUM[1]), (0.6, RAUM[1] - 0.5)]
        pkt = [welt([x + r.normal(0, 0.05), 0, zz + r.normal(0, 0.05)]).tolist() for x, zz in ecken]
        pkt.append(welt([0.04, 0, 0.03]).tolist())     # zurueck am Start
        m["umriss"] = {"geschlossen": True, "punkte": pkt}
        m["oeffnungen"] = [
            {"art": "tuer", "links": welt([0.9, 0, 0]).tolist(), "rechts": welt([1.71, 0, 0]).tolist()},  # lichte 81 = 86er
            {"art": "fensterfront", "links": welt([RAUM[0], 0, 0.5]).tolist(),
             "rechts": welt([RAUM[0], 0, 2.5]).tolist()},
            {"art": "fenster", "links": welt([1.5, 0.9, RAUM[1]]).tolist(),
             "rechts": welt([2.7, 0.9, RAUM[1]]).tolist(), "unten": welt([2.0, 0.85, RAUM[1]]).tolist()},
            {"art": "durchgang", "links": welt([0, 0, 2.2]).tolist(), "rechts": welt([0, 0, 3.2]).tolist()}]
    z.writestr("manifest.json", json.dumps(m))
    z.close()
    open(arg.ziel, "wb").write(buf.getvalue())
    print(f"{arg.ziel}: {n} Bilder, Raum {RAUM[0]} x {RAUM[1]} x {RAUM[2]} m, gedreht {arg.drehung} Grad")


if __name__ == "__main__":
    main()

"""Die 2D-Zeichnung als Blatt (HTML mit eingebettetem SVG), seit 29.11.2026.

Das Blatt laeuft unter einer strengen CSP (netz/blaetter.py): kein Skript,
nur Inline-Stile, Bilder nur als data:. Darum ist alles statisch.
Gemessenes steht normal, Geschaetztes mit "ca." und gestrichelt.
"""
from __future__ import annotations

import html
import math

from .grundriss import NAMEN

BAUTEIL_NAMEN = {"schacht": "Schacht", "vorsprung": "Vorsprung", "pfeiler": "Pfeiler",
                 "saeule": "Säule", "kamin": "Kamin", "kachelofen": "Kachelofen",
                 "podest": "Podest", "stufe": "Stufe", "nische": "Nische",
                 "unterzug": "Unterzug", "dachschraege": "Dachschräge"}


def _m(wert: float) -> str:
    return f"{wert:.2f}".replace(".", ",") + " m"


def _cm(wert: float) -> str:
    return f"{round(wert * 100):d}"


def svg(raum: dict, breite_px: int = 480) -> str:
    umriss = raum["umriss"]
    xs = [p[0] for p in umriss]
    ys = [p[1] for p in umriss]
    # Tueren, die nach aussen aufschlagen (Flur), brauchen Platz vor der Wand;
    # die Masslinien ruecken entsprechend weiter hinaus
    aus_auf = max([o["breite"] for o in raum.get("oeffnungen") or []
                   if o.get("aufschlag") == "aussen"] or [0.0])
    vorne = max([aus_auf] + [n.get("tiefe") or 0 for n in raum.get("bauteile") or []
                             if n.get("art") == "nische"])
    rand = KETTE_1 + 2 * KETTE_ABSTAND + 0.35 + vorne
    x0, x1 = min(xs) - rand, max(xs) + rand
    y0, y1 = min(ys) - rand, max(ys) + rand
    f = breite_px / (x1 - x0)
    hoehe_px = (y1 - y0) * f

    def P(x, y):           # Grundriss -> Bild (y nach unten)
        return (x - x0) * f, (y1 - y) * f

    teile = []
    # Boden
    punkte = " ".join("%.1f,%.1f" % P(x, y) for x, y in umriss)
    teile.append(f'<polygon points="{punkte}" fill="#f6f3ee" stroke="none"/>')
    # Bauteile (Schacht, Vorsprung, Pfeiler ...): schraffiert wie Mauerwerk
    teile.append('<defs><pattern id="mauer" width="6" height="6" patternUnits="userSpaceOnUse" '
                 'patternTransform="rotate(45)"><rect width="6" height="6" fill="#d5d9de"/>'
                 '<line x1="0" y1="0" x2="0" y2="6" stroke="#8e98a3" stroke-width="1.6"/></pattern></defs>')
    for b in raum.get("bauteile") or []:
        if "mitte" not in b:
            continue
        cx, cy = b["mitte"]
        bx, by = (b["breite"], b["tiefe"]) if b.get("drehung", 0) in (0, 180) else (b["tiefe"], b["breite"])
        (ax, ay), (ex, ey) = P(cx - bx / 2, cy + by / 2), P(cx + bx / 2, cy - by / 2)
        teile.append(f'<rect x="{ax:.1f}" y="{ay:.1f}" width="{ex - ax:.1f}" height="{ey - ay:.1f}" '
                     f'fill="url(#mauer)" stroke="#1d2731" stroke-width="2"/>')
        lx, ly = cx, cy
        if min(bx, by) < 0.3:           # flaches Teil: Schrift daneben in den Raum
            sx = sum(xs) / len(xs) - cx
            sy = sum(ys) / len(ys) - cy
            d = math.hypot(sx, sy) or 1
            lx, ly = cx + sx / d * 0.3, cy + sy / d * 0.3
        mx, my = P(lx, ly)
        name = BAUTEIL_NAMEN.get(b["art"], "Bauteil")
        teile.append(f'<text x="{mx:.1f}" y="{my + 4:.1f}" text-anchor="middle" font-size="11" '
                     f'font-weight="600" fill="#2c3a48" stroke="#ffffff" stroke-width="3" '
                     f'paint-order="stroke">{html.escape(name)} {_cm(b["breite"])}×{_cm(b["tiefe"])}</text>')
    waende_nach_id = {w["id"]: w for w in raum["waende"]}
    for b in raum.get("bauteile") or []:
        art = b.get("art")
        if art == "unterzug" and b.get("von") and b.get("bis"):
            (ax, ay), (bx2, by2) = b["von"], b["bis"]
            dx, dy = bx2 - ax, by2 - ay
            lang = math.hypot(dx, dy) or 1
            nx_, ny_ = -dy / lang * b["breite"] / 2, dx / lang * b["breite"] / 2
            ecken = [P(ax + nx_, ay + ny_), P(bx2 + nx_, by2 + ny_), P(bx2 - nx_, by2 - ny_), P(ax - nx_, ay - ny_)]
            teile.append('<polygon points="%s" fill="none" stroke="#6b7a89" stroke-width="1.5" '
                         'stroke-dasharray="8 4"/>' % " ".join("%.1f,%.1f" % e for e in ecken))
            mx, my = P((ax + bx2) / 2, (ay + by2) / 2)
            teile.append(f'<text x="{mx:.1f}" y="{my - 6:.1f}" text-anchor="middle" font-size="11" fill="#4a5a6a" '
                         f'stroke="#ffffff" stroke-width="3" paint-order="stroke">Unterzug {_cm(b["breite"])}×{_cm(b["hoehe"])}</text>')
        elif art in ("nische", "dachschraege") and b.get("wand") in waende_nach_id:
            w = waende_nach_id[b["wand"]]
            (ax, ay), (bx2, by2) = w["von"], w["bis"]
            lang = w["laenge"] or 1
            ux, uy = (bx2 - ax) / lang, (by2 - ay) / lang
            ix, iy = -uy, ux                         # nach innen
            if art == "nische":
                s0, s1, t = b["abstand"], b["abstand"] + b["breite"], b.get("tiefe", 0.25)
                ecken = [P(ax + ux * s0, ay + uy * s0), P(ax + ux * s1, ay + uy * s1),
                         P(ax + ux * s1 - ix * t, ay + uy * s1 - iy * t), P(ax + ux * s0 - ix * t, ay + uy * s0 - iy * t)]
                teile.append('<polygon points="%s" fill="#ffffff" stroke="#1d2731" stroke-width="1.5" '
                             'stroke-dasharray="4 3"/>' % " ".join("%.1f,%.1f" % e for e in ecken))
            else:
                hoehe_r = raum.get("raumhoehe", 2.5)
                tief = max(0.2, (hoehe_r - b["kniestock"]) / max(0.2, math.tan(math.radians(b["neigung_grad"]))))
                p0, p1 = P(ax + ix * tief, ay + iy * tief), P(bx2 + ix * tief, by2 + iy * tief)
                teile.append(f'<line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                             f'stroke="#6b7a89" stroke-width="1.5" stroke-dasharray="8 4"/>')
                mx, my = P((ax + bx2) / 2 + ix * tief / 2, (ay + by2) / 2 + iy * tief / 2)
                teile.append(f'<text x="{mx:.1f}" y="{my + 4:.1f}" text-anchor="middle" font-size="11" fill="#4a5a6a">'
                             f'Dachschräge ab {_m(b["kniestock"])}, {b["neigung_grad"]:.0f}°</text>')
    abh = raum.get("abhaengung")
    if abh and abh.get("polygon"):
        teile.append('<polygon points="%s" fill="#5b6b7d" fill-opacity="0.05" stroke="#8a96a3" '
                     'stroke-width="1.2" stroke-dasharray="2 4"/>'
                     % " ".join("%.1f,%.1f" % P(x, y) for x, y in abh["polygon"]))
        ax_ = sum(x for x, _ in abh["polygon"]) / len(abh["polygon"])
        ay_ = sum(y for _, y in abh["polygon"]) / len(abh["polygon"])
        mx, my = P(ax_, ay_)
        teile.append(f'<text x="{mx:.1f}" y="{my + 26:.1f}" text-anchor="middle" font-size="10" '
                     f'fill="#6b7a89" font-style="italic">Decke abgehängt {_m(abh["unterkante"])}</text>')
    # Moebel (unter den Waenden)
    for m in raum["moebel"]:
        cx, cy = m["mitte"]
        b, t = m["breite"], m["tiefe"]
        w = math.radians(m.get("drehung", 0))
        ecken = []
        for dx, dy in ((-b / 2, -t / 2), (b / 2, -t / 2), (b / 2, t / 2), (-b / 2, t / 2)):
            ecken.append(P(cx + dx * math.cos(w) - dy * math.sin(w),
                           cy + dx * math.sin(w) + dy * math.cos(w)))
        strich = "" if m.get("gemessen") else ' stroke-dasharray="5 4"'
        teile.append('<polygon points="%s" fill="#dfe6ee" stroke="#5b6b7d" stroke-width="1.5"%s/>'
                     % (" ".join("%.1f,%.1f" % e for e in ecken), strich))
        # Vorderseite markieren
        fx, fy = P(cx + (t / 2) * math.sin(w), cy - (t / 2) * math.cos(w))
        teile.append(f'<circle cx="{fx:.1f}" cy="{fy:.1f}" r="2.5" fill="#5b6b7d"/>')
        mx, my = P(cx, cy)
        name = (m.get("name") or NAMEN.get(m["art"], "Möbel"))
        mass = f'{"" if m.get("gemessen") else "ca. "}{_cm(b)}×{_cm(t)}'
        gross = max(11, min(14, int(min(b, t) * f / 3)))
        teile.append(f'<text x="{mx:.1f}" y="{my - 2:.1f}" text-anchor="middle" '
                     f'font-size="{gross}" font-weight="600" fill="#2c3a48">{html.escape(name)}</text>')
        teile.append(f'<text x="{mx:.1f}" y="{my + gross:.1f}" text-anchor="middle" '
                     f'font-size="{gross - 2}" fill="#4a5a6a">{mass}</text>')
    # Waende
    for w in raum["waende"]:
        pa, pb = P(*w["von"]), P(*w["bis"])
        teile.append(f'<line x1="{pa[0]:.1f}" y1="{pa[1]:.1f}" x2="{pb[0]:.1f}" y2="{pb[1]:.1f}" '
                     f'stroke="#1d2731" stroke-width="5" stroke-linecap="square"/>')
    # Oeffnungen
    waende = {w["id"]: w for w in raum["waende"]}
    for o in raum["oeffnungen"]:
        w = waende.get(o["wand"])
        if not w:
            continue
        (ax, ay), (bx, by) = w["von"], w["bis"]
        lang = w["laenge"] or 1
        ux, uy = (bx - ax) / lang, (by - ay) / lang
        s0, s1 = o["abstand"], o["abstand"] + o["breite"]
        p0, p1 = P(ax + ux * s0, ay + uy * s0), P(ax + ux * s1, ay + uy * s1)
        teile.append(f'<line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                     f'stroke="#ffffff" stroke-width="7"/>')
        if o["art"] in ("durchgang", "durchreiche"):
            for q in (p0, p1):     # nur die Laibungen
                teile.append(f'<circle cx="{q[0]:.1f}" cy="{q[1]:.1f}" r="3" fill="#1d2731"/>')
        elif o["art"] in ("fenster", "fensterfront"):
            teile.append(f'<line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                         f'stroke="#3a8fd6" stroke-width="4"/>')
        else:
            # Tuerblatt als Viertelkreis nach innen (bzw. aussen, Flur)
            nx, ny = (uy, -ux) if o.get("aufschlag") == "aussen" else (-uy, ux)
            r = o["breite"]
            e = P(ax + ux * s0 + nx * r, ay + uy * s0 + ny * r)
            rp = r * f
            teile.append(f'<path d="M{p1[0]:.1f},{p1[1]:.1f} A{rp:.1f},{rp:.1f} 0 0 {1 if o.get("aufschlag") == "aussen" else 0} {e[0]:.1f},{e[1]:.1f}" '
                         f'fill="none" stroke="#8a96a3" stroke-width="1" stroke-dasharray="3 3"/>')
            teile.append(f'<line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{e[0]:.1f}" y2="{e[1]:.1f}" '
                         f'stroke="#5b6b7d" stroke-width="2"/>')
        # Beschriftung innen: Name + Breite/Hoehe (Bauzeichnung: 81/197, Fenster mit BRH)
        nx, ny = -uy, ux
        lx, ly = P(ax + ux * (s0 + s1) / 2 + nx * 0.24, ay + uy * (s0 + s1) / 2 + ny * 0.24)
        name = {"tuer": "Tür", "fenster": "Fenster", "fensterfront": "Fensterfront",
                "durchgang": "Durchgang", "durchreiche": "Durchreiche"}.get(o["art"], "Öffnung")
        if o["art"] == "tuer" and o.get("norm"):
            name += " " + o["norm"]
        ca = "" if o.get("gemessen") else "ca. "
        zeile2 = f'{ca}{_cm(o["breite"])}/{_cm(o["hoehe"])}'
        if o["art"] in ("fenster", "durchreiche"):
            zeile2 += f' · BRH {_cm(o["bruestung"])}'
        if o.get("laibung"):
            zeile2 += f' · Laibung {_cm(o["laibung"])}'
        teile.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="11" font-weight="600" '
                     f'fill="#2c3a48" stroke="#f6f3ee" stroke-width="3" paint-order="stroke">{html.escape(name)}</text>')
        teile.append(f'<text x="{lx:.1f}" y="{ly + 12:.1f}" text-anchor="middle" font-size="10" '
                     f'fill="#4a5a6a" stroke="#f6f3ee" stroke-width="3" paint-order="stroke">{html.escape(zeile2)}</text>')
    # Raumstempel: Name, Flaeche, lichte Hoehe -- in schmalen Raeumen (Flur) stuende
    # er auf den Tuerbeschriftungen; dann steht dasselbe nur in der Kopfzeile
    sx, sy = _freier_platz(umriss, raum, _stempel_punkt(umriss))
    if min(max(xs) - min(xs), max(ys) - min(ys)) >= 2.4:
        mx, my = P(sx, sy)
        vg = raum.get("vorgaben") or {}
        rname = RAUMARTEN.get(vg.get("raumart")) or raum.get("titel") or "Raum"
        lh = ("" if raum.get("raumhoehe_gemessen") else "ca. ") + _zahl(raum["raumhoehe"])
        for k, (t_, gr, gew) in enumerate(((rname, 13, 700), (f"{flaeche(umriss):.2f} m²".replace(".", ","), 12, 400),
                                            (f"LH {lh}", 11, 400))):
            teile.append(f'<text x="{mx:.1f}" y="{my - 14 + k * 15:.1f}" text-anchor="middle" font-size="{gr}" '
                         f'font-weight="{gew}" fill="#1d2731" stroke="#f6f3ee" stroke-width="3" '
                         f'paint-order="stroke">{html.escape(t_)}</text>')
    # Bemassung wie in der Bauzeichnung: je Seite (links/rechts/oben/unten) aussen
    # herum eine Detailkette (Wandstuecke + Oeffnungen), eine Wandkette (mit
    # Buchstaben) und das Gesamtmass, wenn es etwas Neues sagt.
    teile += _bemassung(raum, P, f, xs, ys)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {breite_px} {hoehe_px:.0f}" '
            f'width="100%" font-family="system-ui,-apple-system,Segoe UI,Roboto,sans-serif" '
            f'role="img" aria-label="Grundriss">{"".join(teile)}</svg>')


KETTE_1 = 0.38           # Abstand der ersten Masskette von der Wand (m)
KETTE_ABSTAND = 0.30     # zwischen den Ketten
RAUMARTEN = {"bad": "Bad", "kueche": "Küche", "wohnen": "Wohnzimmer", "schlafen": "Schlafzimmer",
             "flur": "Flur", "buero": "Arbeitszimmer", "kinder": "Kinderzimmer",
             "abstellraum": "Abstellraum", "sonstig": "Raum"}


def _zahl(wert: float) -> str:
    """Bauzeichnungs-Mass: ab 1 m in Metern (2,15), darunter in cm (81)."""
    if wert >= 0.995:
        return f"{wert:.2f}".replace(".", ",")
    return f"{round(wert * 100):d}"


def _innen(x, y, poly) -> bool:
    drin = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / ((y2 - y1) or 1e-9):
            drin = not drin
    return drin


def _stempel_punkt(poly):
    """Platz fuer den Raumstempel: Schwerpunkt, sonst Mitte der laengsten
    waagrechten Strecke durch den Raum (L-Raeume)."""
    ys = [p[1] for p in poly]
    cx, cy = sum(p[0] for p in poly) / len(poly), sum(ys) / len(ys)
    if _innen(cx, cy, poly):
        return cx, cy
    best = (0.0, cx, cy)
    for k in range(1, 20):
        y = min(ys) + (max(ys) - min(ys)) * k / 20
        xs_ = sorted(x1 + (y - y1) * (x2 - x1) / ((y2 - y1) or 1e-9)
                     for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]) if (y1 > y) != (y2 > y))
        for a, b in zip(xs_[::2], xs_[1::2]):
            if b - a > best[0]:
                best = (b - a, (a + b) / 2, y)
    return best[1], best[2]


def _seite(w):
    """Welcher Seite des Raums kehrt die Wand den Ruecken zu? None = schraeg."""
    (ax, ay), (bx, by) = w["von"], w["bis"]
    lang = math.hypot(bx - ax, by - ay) or 1
    nx, ny = (by - ay) / lang, -(bx - ax) / lang          # aussen (gegen-Uhrzeiger-Umriss)
    if nx > 0.97:
        return "rechts"
    if nx < -0.97:
        return "links"
    if ny > 0.97:
        return "oben"
    if ny < -0.97:
        return "unten"
    return None


def _kette(P, f, punkte, lage, achse, farbe, texte, gross, fett, hilfs):
    """Eine Masskette. punkte: Positionen entlang der Achse; lage: feste Koordinate
    der Masslinie; achse 'x' (waagrecht) oder 'y' (senkrecht); texte je Abschnitt;
    hilfs: je Punkt der Startpunkt der Masshilfslinie an der Wand (Koordinate quer)."""
    teile = []
    def Q(t, quer=None):
        q = lage if quer is None else quer
        return P(t, q) if achse == "x" else P(q, t)
    a, b = Q(punkte[0]), Q(punkte[-1])
    teile.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" '
                 f'stroke="{farbe}" stroke-width="0.9"/>')
    for t, h in zip(punkte, hilfs):
        if h is not None:
            h0 = Q(t, h)
            richt = 1 if lage > h else -1
            h1 = Q(t, lage + richt * 0.07)
            teile.append(f'<line x1="{h0[0]:.1f}" y1="{h0[1]:.1f}" x2="{h1[0]:.1f}" y2="{h1[1]:.1f}" '
                         f'stroke="{farbe}" stroke-width="0.6" stroke-opacity="0.55"/>')
        c = Q(t)
        teile.append(f'<line x1="{c[0] - 5:.1f}" y1="{c[1] + 5:.1f}" x2="{c[0] + 5:.1f}" y2="{c[1] - 5:.1f}" '
                     f'stroke="{farbe}" stroke-width="1.6"/>')
    eng_vorher = False
    letzte = len(texte) - 1
    for k, text in enumerate(texte):
        d = punkte[k + 1] - punkte[k]
        mitte = (punkte[k] + punkte[k + 1]) / 2
        passt = d * f >= len(text) * gross * 0.6 + 4
        anker, versatz = "middle", 0
        if not passt and k in (0, letzte) and letzte > 0:
            # Endstueck zu kurz: Zahl ausserhalb hinter den Endstrich
            mitte = punkte[k] if k == 0 else punkte[k + 1]
            anker = "end" if k == 0 else "start"
        elif not passt and not eng_vorher:
            versatz = 1
        eng_vorher = not passt and versatz == 1
        tx, ty = Q(mitte)
        luft = 7 if anker != "middle" else 0
        if achse == "x":
            tx += -luft if anker == "end" else luft
            ty -= 4 + versatz * (gross + 2)
            rot, dy = "", 0
        else:
            # senkrecht, um -90 Grad gedreht: "start" zeigt nach oben
            ty += luft if anker == "end" else -luft
            rot = f' transform="rotate(-90 {tx:.1f} {ty:.1f})"'
            dy = -4 - versatz * (gross + 2)
        teile.append(f'<text x="{tx:.1f}" y="{ty:.1f}" dy="{dy}" text-anchor="{anker}" font-size="{gross}" '
                     f'font-weight="{700 if fett else 500}" fill="{farbe}"{rot}>{html.escape(text)}</text>')
    return teile


def _bemassung(raum, P, f, xs, ys):
    teile = []
    oeff = {}
    for o in raum["oeffnungen"]:
        oeff.setdefault(o["wand"], []).append(o)
    box = {"links": min(xs), "rechts": max(xs), "unten": min(ys), "oben": max(ys)}
    aussen_vz = {"links": -1, "rechts": 1, "unten": -1, "oben": 1}
    gruppen = {"links": [], "rechts": [], "unten": [], "oben": []}
    schraeg = []
    for w in raum["waende"]:
        s_ = _seite(w)
        (gruppen[s_] if s_ else schraeg).append(w)
    def ein_stueck(seite):
        ws = gruppen[seite]
        if len(ws) != 1:
            return False
        a, b = ws[0]["von"], ws[0]["bis"]
        return (abs(abs(a[1] - b[1]) - (box["oben"] - box["unten"])) < 0.02 if seite in ("links", "rechts")
                else abs(abs(a[0] - b[0]) - (box["rechts"] - box["links"])) < 0.02)
    gesamt_bei = {}
    for paar in (("rechts", "links"), ("unten", "oben")):
        if not any(ein_stueck(x) for x in paar):
            gesamt_bei[next((x for x in paar if gruppen[x]), paar[0])] = True
    for seite, ws in gruppen.items():
        if not ws:
            continue
        achse = "y" if seite in ("links", "rechts") else "x"
        t_i, q_i = (1, 0) if achse == "y" else (0, 1)
        # Platz fuer nach aussen schlagende Tueren und Nischen auf dieser Seite
        frei = max([o["breite"] for w in ws for o in oeff.get(w["id"], []) if o.get("aufschlag") == "aussen"]
                   + [n.get("tiefe") or 0 for n in raum.get("bauteile") or []
                      if n.get("art") == "nische" and n.get("wand") in {w["id"] for w in ws}] + [0.0])
        vz = aussen_vz[seite]
        lage0 = box[seite] + vz * (KETTE_1 + frei)
        # Punkte: (t, quer an der Wand)
        wand_p, detail_p = {}, {}
        for w in ws:
            a, b = w["von"], w["bis"]
            for q in (a, b):
                wand_p[round(q[t_i], 3)] = q[q_i]
                detail_p[round(q[t_i], 3)] = q[q_i]
            lang = w["laenge"] or 1
            u = ((b[0] - a[0]) / lang, (b[1] - a[1]) / lang)
            for o in oeff.get(w["id"], []):
                for s0 in (o["abstand"], o["abstand"] + o["breite"]):
                    pt = (a[0] + u[0] * s0, a[1] + u[1] * s0)
                    detail_p.setdefault(round(pt[t_i], 3), pt[q_i])

        def zusammen(d):
            ts = sorted(d)
            aus = [ts[0]]
            for t in ts[1:]:
                if t - aus[-1] > 0.025:          # 1-2 cm sind Messrauschen
                    aus.append(t)
            return aus, [d[t] for t in aus]

        wt, wq = zusammen(wand_p)
        dt, dq = zusammen(detail_p)
        farbe_w = "#1d2731" if all(w.get("gemessen") for w in ws) else "#b26a00"
        ketten = []
        if len(dt) > len(wt):
            ketten.append((dt, dq, [_zahl(dt[k + 1] - dt[k]) for k in range(len(dt) - 1)], 10, False))
        # Wandkette: Abschnitte mit Buchstaben, wo ein Wandstueck genau passt
        wtexte = []
        for k in range(len(wt) - 1):
            name = ""
            for w in ws:
                ta, tb = sorted((w["von"][t_i], w["bis"][t_i]))
                if abs(ta - wt[k]) < 0.02 and abs(tb - wt[k + 1]) < 0.02:
                    name = w["id"] + " "
            wtexte.append(name + ("" if all(w.get("gemessen") for w in ws) else "ca. ") + _zahl(wt[k + 1] - wt[k]))
        ketten.append((wt, wq, wtexte, 12, True))
        gesamt = box["oben"] - box["unten"] if achse == "y" else box["rechts"] - box["links"]
        if gesamt_bei.get(seite):
            ketten.append(([box["unten"], box["oben"]] if achse == "y" else [box["links"], box["rechts"]],
                           [None, None], ["Gesamt " + _zahl(gesamt)], 12, True))
        for n, (pt, hq, texte, gross, fett) in enumerate(ketten):
            lage = lage0 + vz * n * KETTE_ABSTAND
            hilfs = [(q + vz * 0.08) if (q is not None and n == 0) else None for q in hq]
            teile += _kette(P, f, pt, lage, achse, farbe_w, texte, gross, fett, hilfs)
    # schraege Waende (selten): Mass direkt an der Wand
    for w in schraeg:
        (ax, ay), (bx, by) = w["von"], w["bis"]
        lang = math.hypot(bx - ax, by - ay) or 1
        nx, ny = (by - ay) / lang, -(bx - ax) / lang
        qa, qb = P(ax + nx * KETTE_1, ay + ny * KETTE_1), P(bx + nx * KETTE_1, by + ny * KETTE_1)
        farbe = "#1d2731" if w.get("gemessen") else "#b26a00"
        teile.append(f'<line x1="{qa[0]:.1f}" y1="{qa[1]:.1f}" x2="{qb[0]:.1f}" y2="{qb[1]:.1f}" '
                     f'stroke="{farbe}" stroke-width="0.9"/>')
        for c in (qa, qb):
            teile.append(f'<line x1="{c[0] - 5:.1f}" y1="{c[1] + 5:.1f}" x2="{c[0] + 5:.1f}" y2="{c[1] - 5:.1f}" '
                         f'stroke="{farbe}" stroke-width="1.6"/>')
        mx, my = (qa[0] + qb[0]) / 2, (qa[1] + qb[1]) / 2
        winkel = math.degrees(math.atan2(qb[1] - qa[1], qb[0] - qa[0]))
        if winkel > 90 or winkel < -90:
            winkel += 180
        teile.append(f'<text x="{mx:.1f}" y="{my - 5:.1f}" text-anchor="middle" font-size="12" font-weight="700" '
                     f'fill="{farbe}" transform="rotate({winkel:.1f} {mx:.1f} {my:.1f})">'
                     f'{html.escape(w["id"] + " " + _zahl(w["laenge"]))}</text>')
    return teile


def _freier_platz(poly, raum, start, breite=1.3, hoehe=0.75):
    """Platz fuer den Raumstempel, der keine Moebel, Bauteile und Oeffnungs-
    beschriftungen ueberdeckt -- moeglichst nah an der Raummitte."""
    hindernisse = []
    for m in raum.get("moebel") or []:
        b, t = m["breite"], m["tiefe"]
        if int(m.get("drehung", 0)) % 180:
            b, t = t, b
        hindernisse.append((m["mitte"][0], m["mitte"][1], b / 2, t / 2))
    for b in raum.get("bauteile") or []:
        if "mitte" in b and b.get("breite") and b.get("tiefe"):
            hindernisse.append((b["mitte"][0], b["mitte"][1], b["breite"] / 2 + 0.3, b["tiefe"] / 2 + 0.3))
    waende = {w["id"]: w for w in raum["waende"]}
    for o in raum.get("oeffnungen") or []:
        w = waende.get(o["wand"])
        if not w:
            continue
        (ax, ay), (bx, by) = w["von"], w["bis"]
        lang = w["laenge"] or 1
        ux, uy = (bx - ax) / lang, (by - ay) / lang
        s_ = o["abstand"] + o["breite"] / 2
        cx, cy = ax + ux * s_ - uy * 0.3, ay + uy * s_ + ux * 0.3
        hindernisse.append((cx, cy, max(o["breite"], 0.8) / 2, 0.3))

    def frei(x, y):
        return min([max(abs(x - cx) - (rx + breite / 2), abs(y - cy) - (ry + hoehe / 2))
                    for cx, cy, rx, ry in hindernisse] or [9.0])

    xs = [q[0] for q in poly]
    ys = [q[1] for q in poly]
    beste = (frei(*start) >= 0, -math.dist(start, start), start)
    if beste[0]:
        return start
    schritt = 0.15
    x = min(xs) + breite / 2
    while x <= max(xs) - breite / 2:
        y = min(ys) + hoehe / 2
        while y <= max(ys) - hoehe / 2:
            if all(_innen(x + dx, y + dy, poly) for dx in (-breite / 2, breite / 2) for dy in (-hoehe / 2, hoehe / 2)):
                k = (frei(x, y) >= 0, -math.dist((x, y), start) if frei(x, y) >= 0 else frei(x, y), (x, y))
                if k[:2] > beste[:2]:
                    beste = k
            y += schritt
        x += schritt
    return beste[2]


def flaeche(umriss) -> float:
    s = 0.0
    for (x1, y1), (x2, y2) in zip(umriss, umriss[1:] + umriss[:1]):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def blatt(raum: dict, frage: str = "", druck: bool = False) -> str:
    """Zeichnung und PDF sind DIESELBE Seite (Sascha 30.11.: "muessen identisch
    sein"): Das PDF wird aus genau diesem HTML gedruckt, nur @media print passt
    die Groesse an A4 an. frage/druck bleiben fuer alte Aufrufer, wirken nicht."""
    fl = flaeche(raum["umriss"])
    hoehe = ("" if raum.get("raumhoehe_gemessen") else "ca. ") + _m(raum["raumhoehe"])
    abh = raum.get("abhaengung")
    if abh:
        hoehe += (f' · Decke abgehängt auf {"" if abh.get("gemessen") else "ca. "}{_m(abh["unterkante"])}'
                  + (" (teilweise)" if abh.get("polygon") else ""))
    vg = raum.get("vorgaben") or {}
    art_txt = {"bad": "Bad", "kueche": "Küche", "wohnen": "Wohnzimmer", "schlafen": "Schlafzimmer",
               "flur": "Flur", "buero": "Arbeitszimmer", "kinder": "Kinderzimmer",
               "abstellraum": "Abstellraum"}.get(vg.get("raumart"))
    zeilen = []
    for m in raum["moebel"]:
        zeilen.append(f'<tr><td>{html.escape((m.get("name") or NAMEN.get(m["art"], "Möbel")))}</td>'
                      f'<td>{"" if m.get("gemessen") else "ca. "}{_cm(m["breite"])} × {_cm(m["tiefe"])} × {_cm(m["hoehe"])} cm</td></tr>')
    for b in raum.get("bauteile") or []:
        name = html.escape(BAUTEIL_NAMEN.get(b["art"], "Bauteil"))
        if b["art"] == "nische":
            text = (f'{_cm(b["breite"])} breit, {_cm(b["hoehe"])} hoch, {_cm(b["tiefe"])} tief, '
                    f'ab {_cm(b["bruestung"])} cm, Wand {b["wand"]}')
        elif b["art"] == "unterzug":
            text = f'{_cm(b["breite"])} breit, {_cm(b["hoehe"])} unter der Decke'
        elif b["art"] == "dachschraege":
            text = f'über Wand {b["wand"]}, Kniestock {_cm(b["kniestock"])} cm, {b["neigung_grad"]:.0f}°'
        elif b.get("breite") is not None and b.get("tiefe") is not None:
            text = f'{_cm(b["breite"])} × {_cm(b["tiefe"])} cm, bis zur Decke'
        else:
            continue
        zeilen.append(f'<tr><td>{name}</td><td>{text} cm</td></tr>'.replace(" cm cm", " cm")
                      .replace("°  cm", "°").replace("° cm", "°").replace("Decke cm", "Decke")
                      .replace(f'Wand {b.get("wand")} cm', f'Wand {b.get("wand")}'))
    hinweise = "".join(f"<li>{html.escape(h)}</li>" for h in
                       (raum.get("_herkunft") or {}).get("hinweise", []))
    massstab = ""
    if abs(float(raum.get("massstab", 1)) - 1) > 1e-4:
        massstab = f'<p class="klein">Nach deinem Referenzmaß nachgerechnet (Faktor {raum["massstab"]:.3f}).</p>'
    frage_html = ""
    druck_css = ("@media print{@page{size:A4;margin:12mm}main{max-width:none;padding:0}"
                 ".blatt{max-width:none;border:none;padding:0;break-inside:avoid}"
                 # Zeichnung muss unter die Kopfzeile auf Seite 1 passen (Flur 30.11.:
                 # hoher Raum -> Seite 1 leer, Plan auf Seite 2)
                 ".blatt svg{display:block;width:auto;max-width:100%;height:auto;max-height:228mm;margin:0 auto}"
                 "tr{break-inside:avoid}}")
    g = raum.get("guete") or {}
    guete_txt = ""
    if g.get("waende_getippt"):
        guete_txt = (' · <span style="color:#2e7d32;font-weight:600">Wände von Hand getippt</span>'
                     f' (Tiefe für Möbel ±{g.get("unschaerfe_cm") or 0:.0f} cm)')
    elif g.get("unschaerfe_cm") is not None:
        farbe = {"gut": "#2e7d32", "mittel": "#b26a00", "grob": "#c62828"}.get(g["stufe"], "#5b6b7d")
        guete_txt = (f' · <span style="color:{farbe};font-weight:600">Messgüte {g["stufe"]}</span>'
                     f' (Wände ±{g["unschaerfe_cm"]:.0f} cm unscharf)')
    vork = (raum.get("_herkunft") or {}).get("vorkorrektur")
    if vork:
        massstab = (massstab or "") + (f'<p class="klein">Mit deinen bisherigen Korrekturen vorab '
                                       f'angepasst (Faktor {vork:.3f}).</p>')
    import datetime
    stand = datetime.date.today().strftime("%d.%m.%Y")
    return f"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(raum.get("titel") or "Raum")} – Grundriss</title>
<style>
body{{margin:0;background:#fff;color:#1d2731;font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
main{{max-width:960px;margin:0 auto;padding:16px}}
h1{{font-size:20px;margin:4px 0 2px}}
.kopf{{color:#5b6b7d;margin:0 0 12px}}
.blatt{{border:1px solid #e3e7ec;border-radius:10px;padding:8px;background:#fff;max-width:640px}}
.frage{{background:#fff6e5;border:1px solid #f0c674;border-radius:10px;padding:10px 12px;margin:12px 0}}
table{{border-collapse:collapse;width:100%;margin-top:12px}}
td{{border-top:1px solid #eef1f4;padding:6px 4px;vertical-align:top}}
.klein{{color:#6b7a89;font-size:13px}}
.leg span{{display:inline-block;margin-right:14px}}
.ca{{color:#b26a00}}
{druck_css}
</style></head><body><main>
<h1>{html.escape(raum.get("titel") or "Raum")}</h1>
<p class="kopf">{stand}{" · " + art_txt if art_txt else ""}{" · " + vg["gebaeude"].capitalize() if vg.get("gebaeude") else ""} · {f"{fl:.2f}".replace(".", ",")} m² · Raumhöhe {hoehe} · {len(raum["waende"])} Wände · {len(raum["moebel"])} Möbel{guete_txt}</p>
{frage_html}
<div class="blatt">{svg(raum)}</div>
<p class="klein leg"><span>schwarz = gemessen</span><span class="ca">orange / gestrichelt = geschätzt („ca.“)</span><span>Punkt = Vorderseite</span></p>
{massstab}
{"<table>" + "".join(zeilen) + "</table>" if zeilen else ""}
{f'<ul class="klein">{hinweise}</ul>' if hinweise else ""}
<p class="klein">Maße ab 1 m in Metern, darunter in Zentimetern · Tür/Fenster: Breite/Höhe (lichtes Maß), BRH = Brüstungshöhe, LH = lichte Raumhöhe</p>
</main></body></html>"""

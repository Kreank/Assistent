"""Testseiten für die Handschrift-Prüfung (07.12.2026).

KEINE echte Handschrift: Handschrift-Schriftarten (Google Fonts, OFL:
Caveat, Kalam, Indie Flower, Reenie Beanie) unter
/srv/data/sarvis/handschrift-proben/schriften, je Zeichen leicht gedreht,
versetzt und in der Größe verändert, Zeilen geneigt, Tabelle und Kästchen
mit zittrigen Strichen gemalt. Saschas echte Seiten kommen später.

    seite(name) -> (PNG-Bytes, erwartet)   name: "a", "b", "c", "lang"
"""
from __future__ import annotations

import io
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCHRIFTEN = Path("/srv/data/sarvis/handschrift-proben/schriften")
TINTE = {"schwarz": (25, 25, 35), "blau": (20, 45, 140), "rot": (190, 30, 30)}


class Blatt:
    def __init__(self, breite=1200, hoehe=1700, hintergrund="liniert", schrift="Caveat.ttf",
                 groesse=54, saat=1, tinte="blau"):
        self.r = random.Random(saat)
        self.b = Image.new("RGB", (breite, hoehe), "white")
        self.d = ImageDraw.Draw(self.b)
        self.schrift = SCHRIFTEN / schrift
        self.groesse = groesse
        self.tinte = TINTE[tinte]
        self.zeile_h = int(groesse * 1.45)
        self.y = 90
        self.rand = 80
        self.hintergrund = hintergrund
        self._papier()

    def _papier(self):
        w, h = self.b.size
        if self.hintergrund == "liniert":
            for y in range(90 + self.zeile_h - 12, h, self.zeile_h):
                self.d.line((0, y, w, y), fill=(200, 215, 235), width=2)
        elif self.hintergrund == "kariert":
            for x in range(0, w, 40):
                self.d.line((x, 0, x, h), fill=(215, 225, 238), width=1)
            for y in range(0, h, 40):
                self.d.line((0, y, w, y), fill=(215, 225, 238), width=1)

    def _font(self, groesse):
        return ImageFont.truetype(str(self.schrift), groesse)

    def text(self, x, y, text, groesse=None, farbe=None, neigung=None):
        """Zeichen für Zeichen, jedes etwas anders -- wie von Hand."""
        g0 = groesse or self.groesse
        farbe = farbe or self.tinte
        neigung = self.r.uniform(-1.2, 1.2) if neigung is None else neigung
        cx = x
        for i, z in enumerate(text):
            g = max(10, int(g0 * self.r.uniform(0.93, 1.07)))
            f = self._font(g)
            if z == " ":
                cx += int(g0 * self.r.uniform(0.32, 0.42))
                continue
            if z == "→":            # in den Schriften oft nicht da: von Hand malen
                ym = y + g0 * 0.55
                self.strich(cx, ym, cx + g0 * 0.8, ym)
                self.strich(cx + g0 * 0.55, ym - g0 * 0.22, cx + g0 * 0.8, ym)
                self.strich(cx + g0 * 0.55, ym + g0 * 0.22, cx + g0 * 0.8, ym)
                cx += int(g0 * 0.95)
                continue
            l, o, r_, u = f.getbbox(z)
            kw, kh = max(1, r_ - l) + 16, max(1, u - o) + 16
            k = Image.new("L", (kw, kh), 0)
            ImageDraw.Draw(k).text((8 - l, 8 - o), z, font=f, fill=255)
            k = k.rotate(self.r.uniform(-6, 6), resample=Image.BICUBIC, expand=True)
            dy = (cx - x) * math.tan(math.radians(neigung)) + self.r.uniform(-2.5, 2.5)
            farbe_z = tuple(max(0, min(255, c + self.r.randint(-12, 12))) for c in farbe)
            self.b.paste(Image.new("RGB", k.size, farbe_z), (int(cx), int(y + o + dy - 8)), k)
            cx += (r_ - l) + int(g0 * self.r.uniform(-0.01, 0.04))
        return cx

    def zeile(self, text, einzug=0, **kw):
        ende = self.text(self.rand + einzug, self.y, text, **kw)
        self.y += self.zeile_h
        return ende

    def strich(self, x0, y0, x1, y1, breite=3, farbe=None):
        """Zittrige Linie aus kurzen Stücken."""
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 18))
        pkt = []
        for i in range(n + 1):
            t = i / n
            pkt.append((x0 + (x1 - x0) * t + self.r.uniform(-1.6, 1.6),
                        y0 + (y1 - y0) * t + self.r.uniform(-1.6, 1.6)))
        self.d.line(pkt, fill=farbe or self.tinte, width=breite, joint="curve")

    def kaestchen(self, x, y, g=34, haken=False):
        r = self.r.uniform
        self.strich(x + r(-2, 2), y + r(-2, 2), x + g, y + r(-2, 2))
        self.strich(x + g, y, x + g + r(-2, 2), y + g)
        self.strich(x + g, y + g, x + r(-2, 2), y + g + r(-2, 2))
        self.strich(x, y + g, x, y)
        if haken:
            self.strich(x + 6, y + g * 0.55, x + g * 0.4, y + g - 4, breite=4)
            self.strich(x + g * 0.4, y + g - 4, x + g + 8, y - 8, breite=4)

    def liste_mit_kaestchen(self, punkte, haken=()):
        for i, p in enumerate(punkte):
            self.kaestchen(self.rand + 6, self.y + 12, haken=i in haken)
            self.text(self.rand + 64, self.y, p)
            self.y += self.zeile_h

    def tabelle(self, zellen, spalten_b=(300, 260, 220)):
        x0 = self.rand
        zh = self.zeile_h
        y0 = self.y - 6
        gesamt_b = sum(spalten_b)
        for i in range(len(zellen) + 1):
            self.strich(x0, y0 + i * zh, x0 + gesamt_b, y0 + i * zh)
        x = x0
        for b in list(spalten_b) + [0]:
            self.strich(x, y0, x, y0 + len(zellen) * zh)
            x += b
        for zi, reihe in enumerate(zellen):
            x = x0
            for si, z in enumerate(reihe):
                self.text(x + 14, y0 + zi * zh + 4, z, groesse=int(self.groesse * 0.9))
                x += spalten_b[si]
        self.y = y0 + len(zellen) * zh + zh // 2

    def skizze_haus(self, x, y, s=220):
        self.strich(x, y + s * 0.45, x + s, y + s * 0.45)
        self.strich(x, y + s * 0.45, x, y + s)
        self.strich(x + s, y + s * 0.45, x + s, y + s)
        self.strich(x, y + s, x + s, y + s)
        self.strich(x - 10, y + s * 0.48, x + s / 2, y)
        self.strich(x + s / 2, y, x + s + 10, y + s * 0.48)
        self.strich(x + s * 0.4, y + s, x + s * 0.4, y + s * 0.7)
        self.strich(x + s * 0.4, y + s * 0.7, x + s * 0.6, y + s * 0.7)
        self.strich(x + s * 0.6, y + s * 0.7, x + s * 0.6, y + s)

    def png(self, beschneiden=True) -> bytes:
        b = self.b
        if beschneiden:
            b = b.crop((0, 0, b.width, min(b.height, self.y + 60)))
        aus = io.BytesIO()
        b.save(aus, "PNG", optimize=True)
        return aus.getvalue()


TABELLE = [["Was", "Wer", "Preis"], ["Hotel", "Tom", "320 €"], ["Bahn", "ich", "89 €"]]


def _grundseite(bl: Blatt):
    bl.zeile("Woche", groesse=int(bl.groesse * 1.25))
    bl.liste_mit_kaestchen(["Milch", "Brot", "Eier 10 Stück", "Kaffee"], haken=(1,))
    bl.y += bl.zeile_h // 3
    bl.zeile("Do 14 Uhr Zahnarzt")
    bl.zeile("morgen Milch")
    bl.y += bl.zeile_h // 3
    bl.zeile("Hab heute mit Tom über den Urlaub")
    bl.zeile("gesprochen, wir fahren im Mai an die Ostsee.")
    bl.y += bl.zeile_h // 2
    bl.tabelle(TABELLE)


def seite(name: str) -> tuple[bytes, dict]:
    """Eine Testseite und was beim Lesen herauskommen soll."""
    erwartet = {"tabelle": (3, 3), "termin": ("Zahnarzt", 3, 14), "erinnerung": ("Milch", 1)}
    if name == "a":
        bl = Blatt(schrift="Caveat.ttf", groesse=58, saat=11, hintergrund="liniert")
        _grundseite(bl)
    elif name == "c":
        bl = Blatt(schrift="IndieFlower.ttf", groesse=46, saat=23, hintergrund="blanko",
                   tinte="schwarz")
        _grundseite(bl)
    elif name == "d":
        bl = Blatt(schrift="ReenieBeanie.ttf", groesse=62, saat=31, hintergrund="kariert",
                   tinte="schwarz")
        _grundseite(bl)
    elif name == "b":
        bl = Blatt(schrift="Kalam.ttf", groesse=46, saat=5, hintergrund="kariert")
        bl.zeile("Auto", groesse=60)
        bl.zeile("Reifen wechseln vor dem Frost")
        bl.zeile("Wie lange hält Bauschaum?")
        bl.zeile("→ Mama Sonntag komme ich")
        bl.zeile("Carport so:")
        bl.skizze_haus(bl.rand + 40, bl.y, 240)
        bl.y += 300
        bl.zeile("Fr 9:30 TÜV bei Dekra")
        erwartet = {"ordner": "Auto", "frage": "Bauschaum", "nachricht": "Mama",
                    "skizze": True, "termin": ("TÜV", 4, 9)}
    elif name == "lang":
        bl = Blatt(hoehe=3600, schrift="Caveat.ttf", groesse=58, saat=41)
        _grundseite(bl)
        bl.y += bl.zeile_h
        for z in ["Ideen für den Garten:", "- Hochbeet aus Lärche", "- Kompost nach hinten",
                  "- Regentonne an die Garage", "- Apfelbaum schneiden im Februar",
                  "Fahrrad zur Werkstatt bringen", "Schlüssel bei Nachbarn abholen",
                  "Steuer: Belege sammeln bis Ende Januar", "Ende"]:
            bl.zeile(z)
    else:
        raise ValueError(name)
    return bl.png(), erwartet


if __name__ == "__main__":
    import sys
    ziel = Path(sys.argv[1] if len(sys.argv) > 1 else "/srv/data/sarvis/handschrift-proben")
    for n in ("a", "b", "c", "d", "lang"):
        (ziel / f"testseite-{n}.png").write_bytes(seite(n)[0])
        print("geschrieben", ziel / f"testseite-{n}.png")

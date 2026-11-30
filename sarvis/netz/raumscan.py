"""Raumscan: Aufnahmepakete aus der App annehmen und pruefen (seit 29.11.2026).

Die App nimmt einen Raum mit ARCore auf (Bilder + Kamerapose in Metern +
Tiefe + Ebenen) und schickt das Paket als ZIP hierher. Das Format steht in
einsatz/RAUMSCAN-FORMAT.md -- nur dort. Plan: werkraum/docs/RAUMSCAN-PLAN.md.

WARUM EIN EIGENER EINGANG UND NICHT /datei: Was ueber /datei kommt, landet
in Sarvis' Gespraech. Ein Raumpaket ist Rohmaterial fuer den Werkraum, kein
Anhang zum Ansehen -- und es ist groesser (Caddy traegt /datei nur bis
100 MB).

Stufe 1 (Probe): annehmen, ablegen, pruefen, Bericht zurueck. Noch keine
2D-Zeichnung, keine Uebergabe an den Werkraum.

Auch von Hand:  python -m sarvis.netz.raumscan <paket.zip>
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import secrets
import sys
import time
import zipfile
from pathlib import Path

log = logging.getLogger(__name__)

# Bis 500 MB: 300 Schluesselbilder a ~1 MB plus Tiefe. Caddy muss das
# mittragen (request_body fuer /raumscan in /etc/caddy/Caddyfile).
PAKET_MAX = 500 * 1024 * 1024
# Gegen ZIP-Bomben: entpackt wird nie auf die Platte, aber gelesen.
ENTPACKT_MAX = 2 * 1024 * 1024 * 1024
EINTRAEGE_MAX = 5000
FORMAT = "raumscan/1"

# Schwellen fuer die Ampel. Bewusst grob -- sie werden an den ersten
# echten Aufnahmen nachgestellt, nicht vorher am Schreibtisch.
BILDER_MIN = 20
TRACKING_MIN = 0.7          # Anteil Bilder mit tracking == "TRACKING"
SPRUNG_MAX_M = 0.5          # Posen-Sprung zwischen zwei Bildern < 1 s
RUNDUM_MIN = 0.7            # Anteil der 36 Blickrichtungen (je 10 Grad)

_ARTEN_EBENE = {"boden", "decke", "wand", "sonstig"}
_ARTEN_PUNKT = {"ecke", "tuer", "fenster", "sonstig"}


# --- Geometrie --------------------------------------------------------------

def _drehe(q, v):
    """Vektor v mit Quaternion q = [x, y, z, w] drehen."""
    x, y, z, w = q
    vx, vy, vz = v
    # t = 2 * (q_xyz x v)
    tx = 2 * (y * vz - z * vy)
    ty = 2 * (z * vx - x * vz)
    tz = 2 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty),
            vy + w * ty + (z * tx - x * tz),
            vz + w * tz + (x * ty - y * tx))


def _abstand(a, b):
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)))


def _pose_ok(p) -> bool:
    try:
        t, q = p["t"], p["q"]
        if len(t) != 3 or len(q) != 4:
            return False
        if not all(math.isfinite(float(v)) for v in (*t, *q)):
            return False
        n = math.sqrt(sum(float(v) ** 2 for v in q))
        return 0.9 < n < 1.1
    except (KeyError, TypeError, ValueError):
        return False


# --- Pruefung ---------------------------------------------------------------

def pruefen(paket: Path) -> dict:
    """Liest ein Paket und sagt in Zahlen und Klartext, ob es taugt."""
    fehler: list[str] = []
    hinweise: list[str] = []
    zahlen: dict = {}

    try:
        z = zipfile.ZipFile(paket)
    except zipfile.BadZipFile:
        return _bericht("rot", ["Das Paket ist kein gültiges ZIP."], [], {})

    with z:
        infos = z.infolist()
        if len(infos) > EINTRAEGE_MAX:
            return _bericht("rot", [f"Zu viele Dateien im Paket ({len(infos)})."], [], {})
        if sum(i.file_size for i in infos) > ENTPACKT_MAX:
            return _bericht("rot", ["Das Paket ist entpackt zu groß."], [], {})
        namen = {i.filename: i for i in infos}

        try:
            m = json.loads(z.read("manifest.json"))
        except KeyError:
            return _bericht("rot", ["manifest.json fehlt."], [], {})
        except (ValueError, UnicodeDecodeError):
            return _bericht("rot", ["manifest.json ist kein gültiges JSON."], [], {})

        if m.get("format") != FORMAT:
            fehler.append(f"Format ist {m.get('format')!r}, erwartet {FORMAT!r}.")
        zahlen["geraet"] = m.get("geraet") or {}
        aufn = m.get("aufnahme") or {}
        zahlen["tiefe_modus"] = aufn.get("tiefe")

        # --- Bilder ---
        bilder = m.get("bilder") or []
        zahlen["bilder"] = len(bilder)
        fehlen, kaputt, ohne_pose, intr_falsch = 0, 0, 0, 0
        tracking, posen, zeiten, richtungen = 0, [], [], set()
        tiefe_da, tiefe_kaputt, tiefe_gueltig, tiefe_median = 0, 0, [], []
        for b in bilder:
            name = b.get("datei", "")
            if name not in namen:
                fehlen += 1
                continue
            with z.open(name) as f:
                if f.read(3) != b"\xff\xd8\xff":
                    kaputt += 1
            br, ho = b.get("breite") or 0, b.get("hoehe") or 0
            i = b.get("intrinsik") or {}
            try:
                if not (float(i["fx"]) > 0 and float(i["fy"]) > 0
                        and 0 < float(i["cx"]) < br and 0 < float(i["cy"]) < ho):
                    intr_falsch += 1
            except (KeyError, TypeError, ValueError):
                intr_falsch += 1
            if b.get("tracking") == "TRACKING":
                tracking += 1
            p = b.get("pose")
            if not p or not _pose_ok(p):
                ohne_pose += 1
            elif b.get("tracking") == "TRACKING":
                posen.append(tuple(float(v) for v in p["t"]))
                zeiten.append(int(b.get("zeit_ns") or 0))
                # Blickrichtung: Kamera schaut entlang -Z, Welt-Y ist oben.
                d = _drehe([float(v) for v in p["q"]], (0.0, 0.0, -1.0))
                if abs(d[0]) + abs(d[2]) > 1e-6:
                    richtungen.add(int((math.degrees(math.atan2(d[0], -d[2])) % 360) // 10))
            t = b.get("tiefe")
            if t:
                tiefe_da += 1
                tw, th = t.get("breite") or 0, t.get("hoehe") or 0
                tname = t.get("datei", "")
                if tname not in namen or namen[tname].file_size != tw * th * 2 or not tw:
                    tiefe_kaputt += 1
                else:
                    roh = z.read(tname)
                    werte = [int.from_bytes(roh[k:k + 2], "little")
                             for k in range(0, len(roh), 2 * 7)]  # Stichprobe
                    gut = sorted(v for v in werte if 0 < v < 20000)
                    tiefe_gueltig.append(len(gut) / max(1, len(werte)))
                    if gut:
                        tiefe_median.append(gut[len(gut) // 2] / 1000)

        if fehlen:
            fehler.append(f"{fehlen} Bilder stehen im Manifest, fehlen aber im Paket.")
        if kaputt:
            fehler.append(f"{kaputt} Bilder sind kein JPEG.")
        if intr_falsch:
            fehler.append(f"{intr_falsch} Bilder haben unplausible Kameradaten (Intrinsik).")
        if ohne_pose:
            fehler.append(f"{ohne_pose} Bilder ohne gültige Pose.")

        zahlen["tracking_anteil"] = round(tracking / len(bilder), 3) if bilder else 0
        weg = sum(_abstand(a, b) for a, b in zip(posen, posen[1:]))
        spruenge = [(_abstand(a, b), (tb - ta) / 1e9)
                    for a, b, ta, tb in zip(posen, posen[1:], zeiten, zeiten[1:])]
        grob = [s for s, dt in spruenge if s > SPRUNG_MAX_M and 0 <= dt < 1.0]
        zahlen["weg_m"] = round(weg, 2)
        zahlen["spruenge"] = len(grob)
        zahlen["rundum_anteil"] = round(len(richtungen) / 36, 2)
        if posen:
            xs, zs = [p[0] for p in posen], [p[2] for p in posen]
            zahlen["bewegungsfeld_m"] = [round(max(xs) - min(xs), 2), round(max(zs) - min(zs), 2)]
        dauer = (max(zeiten) - min(zeiten)) / 1e9 if len(zeiten) > 1 else 0
        zahlen["dauer_s"] = round(dauer, 1)

        zahlen["tiefe_bilder"] = tiefe_da
        if tiefe_kaputt:
            fehler.append(f"{tiefe_kaputt} Tiefenbilder passen nicht zu ihrer Größe.")
        if tiefe_gueltig:
            zahlen["tiefe_gueltig_anteil"] = round(sum(tiefe_gueltig) / len(tiefe_gueltig), 2)
        if tiefe_median:
            tiefe_median.sort()
            zahlen["tiefe_median_m"] = round(tiefe_median[len(tiefe_median) // 2], 2)

        # --- Ebenen und Punkte ---
        ebenen = m.get("ebenen") or []
        arten: dict[str, int] = {}
        bodenflaeche = 0.0
        for e in ebenen:
            a = e.get("art")
            if a not in _ARTEN_EBENE or not _pose_ok(e.get("pose") or {}):
                fehler.append("Eine Ebene hat keine gültige Art oder Pose.")
                break
            arten[a] = arten.get(a, 0) + 1
            if a == "boden":
                bodenflaeche += float(e.get("flaeche_m2") or 0)
        zahlen["ebenen"] = arten
        zahlen["bodenflaeche_m2"] = round(bodenflaeche, 2)
        punkte = m.get("punkte") or []
        zahlen["punkte"] = {}
        for p in punkte:
            a = p.get("art")
            if a in _ARTEN_PUNKT:
                zahlen["punkte"][a] = zahlen["punkte"].get(a, 0) + 1

    # --- Modus "grundriss" (seit 30.11.2026): nur getippter Umriss, keine Fotos ---
    if m.get("modus") == "grundriss":
        return _grundriss_pruefen(m, fehler, zahlen)

    # --- Ampel + Klartext ---
    ampel = "gruen"
    if fehler or len(bilder) < BILDER_MIN or zahlen["tracking_anteil"] < TRACKING_MIN or grob:
        ampel = "rot"
    if len(bilder) < BILDER_MIN:
        hinweise.append(f"Nur {len(bilder)} Bilder – für einen Raum braucht es mindestens {BILDER_MIN}. Langsamer und länger aufnehmen.")
    if bilder and zahlen["tracking_anteil"] < TRACKING_MIN:
        hinweise.append("Die Messung hat oft den Halt verloren. Langsamer bewegen, mehr Licht, nicht direkt vor kahle Wände halten.")
    if grob:
        hinweise.append(f"Die Position ist {len(grob)}-mal gesprungen. Das verfälscht die Maße.")
    if ampel != "rot":
        if not tiefe_da:
            ampel = "gelb"
            hinweise.append("Keine Tiefenbilder dabei. Geht auch, aber Möbel werden ungenauer.")
        if zahlen["rundum_anteil"] < RUNDUM_MIN:
            ampel = "gelb"
            hinweise.append("Nicht rundherum aufgenommen. Einmal ganz im Kreis drehen.")
        if arten.get("wand", 0) < 2:
            ampel = "gelb"
            hinweise.append("Kaum Wände erkannt. Langsam an den Wänden entlang schwenken.")
        if not arten.get("boden"):
            ampel = "gelb"
            hinweise.append("Kein Boden erkannt. Am Anfang kurz auf den Boden halten.")
    if ampel == "gruen":
        hinweise.append("Aufnahme sieht gut aus.")
    return _bericht(ampel, fehler, hinweise, zahlen)


def _punkt_ok(p) -> bool:
    return (isinstance(p, (list, tuple)) and len(p) == 3
            and all(isinstance(v, (int, float)) and math.isfinite(v) for v in p))


def _grundriss_pruefen(m: dict, fehler: list, zahlen: dict) -> dict:
    """Grundriss-Paket: Boden aufgelegt, Umriss getippt, Oeffnungen. Fotos und
    Tiefe sind hier nicht noetig -- deshalb gelten die Bild-Schwellen nicht."""
    hinweise: list[str] = []
    zahlen["modus"] = "grundriss"
    boden = m.get("boden") or {}
    if not isinstance(boden.get("y"), (int, float)):
        fehler.append("boden.y fehlt (Handy auf den Boden legen).")
    umriss = m.get("umriss") or {}
    pk = umriss.get("punkte") or []
    if not umriss.get("geschlossen") or len(pk) < 3:
        fehler.append("Der Umriss ist nicht geschlossen (mindestens 3 Ecken).")
    elif not all(_punkt_ok(p) for p in pk):
        fehler.append("Eine Umriss-Ecke hat keine gültigen Koordinaten.")
    else:
        xs = [p[0] for p in pk]
        zs = [p[2] for p in pk]
        zahlen["ecken"] = len(pk)
        zahlen["ausdehnung_m"] = [round(max(xs) - min(xs), 2), round(max(zs) - min(zs), 2)]
        if isinstance(boden.get("y"), (int, float)):
            ab = max(abs(p[1] - boden["y"]) for p in pk)
            if ab > 0.05:
                fehler.append(f"Umriss-Ecken liegen bis {ab:.2f} m neben der Bodenhöhe.")
        if max(zahlen["ausdehnung_m"]) > 30 or min(zahlen["ausdehnung_m"]) < 0.5:
            fehler.append("Der Umriss ist unplausibel groß oder klein.")
    oe = m.get("oeffnungen") or []
    zahlen["oeffnungen"] = len(oe)
    for o in oe:
        if not (_punkt_ok(o.get("links")) and _punkt_ok(o.get("rechts"))):
            fehler.append("Eine Öffnung hat keine gültige linke/rechte Kante.")
            break
    ref = m.get("referenz")
    if ref is not None and not (isinstance(ref.get("kante"), int)
                                and isinstance(ref.get("laenge_m"), (int, float))):
        fehler.append("referenz braucht kante (Zahl) und laenge_m.")
    ampel = "rot" if fehler else "gruen"
    if not fehler:
        hinweise.append("Grundriss angekommen.")
    return _bericht(ampel, fehler, hinweise, zahlen)


def _bericht(ampel, fehler, hinweise, zahlen) -> dict:
    return {"ampel": ampel, "fehler": fehler, "hinweise": hinweise, "zahlen": zahlen}


# --- HTTP -------------------------------------------------------------------

async def annehmen(anfrage, wer, ablage: Path):
    """POST /raumscan -- multipart, ein Feld 'paket' (ZIP).

    Antwort 200: {"gut": true, "kennung": "...", "bericht": {...}}
    """
    from aiohttp import web

    name = await wer(anfrage)
    if name is None:
        return web.json_response({"fehler": "kein Zugang"}, status=401)
    if anfrage.content_length and anfrage.content_length > PAKET_MAX:
        return web.json_response({"fehler": "zu gross", "hoechstens": PAKET_MAX}, status=413)
    try:
        feld = await (await anfrage.multipart()).next()
    except Exception:
        feld = None
    if feld is None or feld.name != "paket":
        return web.json_response({"fehler": "kein Feld 'paket'"}, status=400)

    kennung = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    ordner = ablage / kennung
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = ordner / "paket.zip"
    groesse = 0
    # Auf die Platte streamen, nicht in den Speicher: 500 MB im RAM
    # waeren neben Whisper und dem Chrome zu viel.
    with ziel.open("wb") as f:
        while True:
            brocken = await feld.read_chunk(256 * 1024)
            if not brocken:
                break
            groesse += len(brocken)
            if groesse > PAKET_MAX:
                f.close()
                ziel.unlink(missing_ok=True)
                ordner.rmdir()
                return web.json_response({"fehler": "zu gross"}, status=413)
            f.write(brocken)
    if not groesse:
        ziel.unlink(missing_ok=True)
        ordner.rmdir()
        return web.json_response({"fehler": "leer"}, status=400)

    bericht = await asyncio.to_thread(pruefen, ziel)
    bericht["von"] = name
    bericht["bytes"] = groesse
    (ordner / "bericht.json").write_text(json.dumps(bericht, ensure_ascii=False, indent=2))
    log.info("Raumscan %s von %s: %s, %d Bilder, %.1f MB", kennung, name,
             bericht["ampel"], bericht["zahlen"].get("bilder", 0), groesse / 1e6)
    # Rot heisst: unbrauchbar -- dann kein Grundriss, nur der Bericht.
    if bericht["ampel"] != "rot":
        from ..raum import ablauf
        ablauf.starten(kennung)
        bericht["hinweise"].append("Die Zeichnung kommt gleich über Sarvis.")
        from ..raum import einrichten
        basis = f"https://{anfrage.host}" if anfrage.host else ""
        url = einrichten.link(kennung, basis)
        if url:
            # Schritt 5 in der App: diese Seite in einer WebView zeigen
            return web.json_response({"gut": True, "kennung": kennung, "bericht": bericht,
                                      "einrichten_url": url})
    return web.json_response({"gut": True, "kennung": kennung, "bericht": bericht})


if __name__ == "__main__":
    for pfad in sys.argv[1:]:
        print(json.dumps(pruefen(Path(pfad)), ensure_ascii=False, indent=2))

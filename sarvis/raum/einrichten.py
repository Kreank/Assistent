"""Schritt 5 der Raumaufnahme: Moebel im fertigen Grundriss einzeichnen (seit 29.11.2026).

Warum: Aus Fotos laesst sich erkennen, WAS im Raum steht, aber kaum genau,
WO (Bad 29.11.: Tiefe im engen Raum verwaschen, Moebel landeten irgendwo).
Der Grundriss selbst ist nach ~20 s fest. Also zeigt die App ihn danach an,
der Mensch schiebt die Vorschlaege an die richtige Stelle, ergaenzt oder
loescht -- und daraus baut der Werkraum den 3D-Raum.

Die Seite ist eine eigene kleine Web-Seite (die App zeigt sie in einer
WebView), damit sie sich ohne neuen App-Bau verbessern laesst.

Zugang: je Aufnahme ein Zufallsschluessel in <paket>/einrichten.json, den
nur das Handy aus der Antwort auf POST /raumscan kennt (Link ?s=...).

  GET  /raumplan/<kennung>?s=          die Seite
  GET  /raumplan/<kennung>/daten?s=    {"fertig": bool, "raum": {...}}
  POST /raumplan/<kennung>/moebel?s=   {"moebel": [...]} -> neu rechnen
  POST /raumplan/<kennung>/3d?s=       3D nur auf Wunsch (seit 30.11.2026)
"""
from __future__ import annotations

import json
import re
import secrets
import time
from pathlib import Path

from . import ablauf

ARTEN = {
    "wc": "WC", "waschbecken": "Waschbecken", "dusche": "Dusche", "badewanne": "Badewanne",
    "waschmaschine": "Waschmaschine", "heizkoerper": "Heizkörper", "schrank": "Schrank",
    "regal": "Regal", "kommode": "Kommode", "bett": "Bett", "sofa": "Sofa", "sessel": "Sessel",
    "tisch": "Tisch", "schreibtisch": "Schreibtisch", "stuhl": "Stuhl", "tv": "Fernseher",
    "kuehlschrank": "Kühlschrank", "herd": "Herd", "spuele": "Spüle", "pflanze": "Pflanze",
    "sonstig": "Sonstiges",
}
MOEBEL_MAX = 60
_KENNUNG = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")


def schluessel(kennung: str, neu: bool = True) -> str | None:
    """Schluessel der Aufnahme; legt ihn an, wenn noch keiner da ist."""
    if not _KENNUNG.match(kennung or ""):
        return None
    datei = ablauf.ordner(kennung) / "einrichten.json"
    try:
        return json.loads(datei.read_text())["schluessel"]
    except (OSError, ValueError, KeyError):
        if not neu or not datei.parent.is_dir():
            return None
        s = secrets.token_urlsafe(18)
        datei.write_text(json.dumps({"schluessel": s, "angelegt": int(time.time())}))
        return s


def link(kennung: str, basis: str) -> str | None:
    s = schluessel(kennung)
    return f"{basis.rstrip('/')}/raumplan/{kennung}?s={s}" if s else None


def _darf(kennung: str, s: str) -> bool:
    echt = schluessel(kennung, neu=False)
    return bool(echt and s and secrets.compare_digest(echt, s))


def _zahl(v, lo, hi, vorgabe):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return vorgabe
    return min(hi, max(lo, v)) if v == v else vorgabe


def bereinigen(liste) -> list[dict]:
    """Was von der Seite kommt, ist Eingabe von aussen: nur bekannte Felder,
    Arten aus der Liste, Masse in vernuenftigen Grenzen."""
    aus = []
    for m in (liste or [])[:MOEBEL_MAX]:
        if not isinstance(m, dict):
            continue
        art = m.get("art") if m.get("art") in ARTEN else "sonstig"
        mitte = m.get("mitte") if isinstance(m.get("mitte"), list) and len(m["mitte"]) == 2 else [0, 0]
        dreh = int(round(_zahl(m.get("drehung"), 0, 359, 0) / 90.0)) * 90 % 360
        e = {"art": art,
             "mitte": [round(_zahl(mitte[0], -5, 50, 0), 3), round(_zahl(mitte[1], -5, 50, 0), 3)],
             "breite": round(_zahl(m.get("breite"), 0.05, 6, 0.6), 2),
             "tiefe": round(_zahl(m.get("tiefe"), 0.03, 6, 0.6), 2),
             "hoehe": round(_zahl(m.get("hoehe"), 0.02, 3.5, 0.85), 2),
             "drehung": dreh}
        if isinstance(m.get("ausschnitt"), str) and re.match(r"^m\d+\.jpg$", m["ausschnitt"]):
            e["ausschnitt"] = m["ausschnitt"]
        aus.append(e)
    return aus


# --- HTTP (aus netz/server.py eingehaengt) ----------------------------------------

async def seite(anfrage):
    from aiohttp import web
    k = anfrage.match_info["kennung"]
    if not _darf(k, anfrage.query.get("s", "")):
        return web.Response(status=404, text="Nicht gefunden.")
    return web.Response(text=SEITE, content_type="text/html",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


async def daten(anfrage):
    from aiohttp import web
    k = anfrage.match_info["kennung"]
    if not _darf(k, anfrage.query.get("s", "")):
        return web.json_response({"fehler": "kein Zugang"}, status=404)
    datei = ablauf.ordner(k) / "raum" / "raum.json"
    zustand = {}
    try:
        zustand = json.loads((ablauf.ordner(k) / "raum" / "zustand.json").read_text())
    except (OSError, ValueError):
        pass
    laeuft = k in ablauf._laeufe and not ablauf._laeufe[k].done()
    if laeuft or not datei.is_file():
        return web.json_response({"fertig": False, "fehler": zustand.get("fehler")},
                                 headers={"Cache-Control": "no-store"})
    raum = json.loads(datei.read_text())
    felder = ("umriss", "waende", "oeffnungen", "bauteile", "moebel", "raumhoehe", "vorgaben")
    return web.json_response({"fertig": True, "arten": ARTEN,
                              "raum": {f: raum.get(f) for f in felder}},
                             headers={"Cache-Control": "no-store"})


async def speichern(anfrage):
    from aiohttp import web
    k = anfrage.match_info["kennung"]
    if not _darf(k, anfrage.query.get("s", "")):
        return web.json_response({"fehler": "kein Zugang"}, status=404)
    try:
        m = await anfrage.json()
    except Exception:
        return web.json_response({"fehler": "kein JSON"}, status=400)
    liste = bereinigen(m.get("moebel"))
    (ablauf.ordner(k) / "moebel_hand.json").write_text(json.dumps(
        {"moebel": liste, "zeit": int(time.time())}, ensure_ascii=False, indent=1))
    ablauf.starten(k)
    return web.json_response({"gut": True, "anzahl": len(liste)})


async def dreid(anfrage):
    """Knopf „3D generieren“ auf dieser Seite (seit 30.11.2026)."""
    from aiohttp import web
    k = anfrage.match_info["kennung"]
    if not _darf(k, anfrage.query.get("s", "")):
        return web.json_response({"fehler": "kein Zugang"}, status=404)
    gut, text = await ablauf.dreid_starten(k)
    return web.json_response({"gut": gut, "text": text})


SEITE = r"""<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>Möbel einzeichnen</title>
<style>
:root{--bg:#f6f5f2;--karte:#fff;--text:#22303d;--leise:#6b7a89;--wand:#1f2a36;--akzent:#1f7a4d;--sel:#d9822b;--moebel:#dfe6ee;--rand:#5b6b7d}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.35 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;display:flex;flex-direction:column;height:100vh;height:100dvh;overflow:hidden}
header{padding:10px 14px 4px}
h1{font-size:17px;margin:0}
.hilfe{color:var(--leise);font-size:13px;margin:2px 0 0}
#plan{flex:1;min-height:0;touch-action:none}
svg{width:100%;height:100%;display:block;user-select:none}
.leiste{background:var(--karte);border-top:1px solid #e3e0da;padding:8px 10px calc(8px + env(safe-area-inset-bottom))}
.zeile{display:flex;gap:6px;overflow-x:auto;padding-bottom:4px;scrollbar-width:none}
.zeile::-webkit-scrollbar{display:none}
button{font:inherit;border:1px solid #d6d2ca;background:#fff;color:var(--text);border-radius:999px;padding:8px 13px;white-space:nowrap;min-height:40px}
button:active{background:#eee}
button.haupt{background:var(--akzent);border-color:var(--akzent);color:#fff;font-weight:600;width:100%;border-radius:10px;margin-top:6px;min-height:48px}
button.weg{color:#b3261e;border-color:#e8b4b0}
#auswahl{display:none;flex-wrap:wrap;overflow:visible}
#auswahl button{padding:8px 11px}
#auswahl .name{font-weight:600;align-self:center;padding:0 4px}
.wert{align-self:center;color:var(--leise);font-size:13px;padding:0 2px;white-space:nowrap;min-width:44px;text-align:center}
#warte{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:30px;background:var(--bg);font-size:16px}
#fertig{position:fixed;inset:0;display:none;align-items:center;justify-content:center;text-align:center;padding:30px;background:var(--bg);font-size:17px}
</style></head><body>
<div id="warte">Die Zeichnung wird gerechnet …</div>
<div id="fertig"><div><div style="font-size:40px">✓</div><p><b>Übernommen.</b><br>Die Zeichnung wird neu erstellt.</p><p id="fertig3d" class="hilfe"></p><button class="haupt" id="dreid" style="max-width:320px">3D generieren</button><p class="hilfe">Du kannst diese Seite schließen.</p></div></div>
<header><h1>Möbel einzeichnen</h1>
<p class="hilfe">Gestrichelt = Vorschlag aus den Fotos. Verschieben mit dem Finger, an der Wand rastet es ein. Fehlt etwas: unten antippen.</p></header>
<div id="plan"></div>
<div class="leiste">
  <div class="zeile" id="auswahl">
    <span class="name" id="selname"></span>
    <button id="drehen">↻ Drehen</button>
    <button class="weg" id="loeschen">Löschen</button>
    <button id="ok">✓ OK</button>
    <div style="flex-basis:100%;height:0"></div>
    <span class="wert">Breite</span><button data-mass="breite" data-d="-0.05">−</button><span class="wert" id="wb"></span><button data-mass="breite" data-d="0.05">+</button>
    <span class="wert">Tiefe</span><button data-mass="tiefe" data-d="-0.05">−</button><span class="wert" id="wt"></span><button data-mass="tiefe" data-d="0.05">+</button>
  </div>
  <div class="zeile" id="palette"></div>
  <button class="haupt" id="speichern">Fertig – übernehmen</button>
</div>
<script>
"use strict";
const S = new URLSearchParams(location.search).get("s") || "";
const BASIS = location.pathname.replace(/\/$/, "");
const MASSE = {wc:[.38,.6,.4],waschbecken:[.6,.45,.85],dusche:[.9,.9,2],badewanne:[1.7,.75,.6],waschmaschine:[.6,.6,.85],
 heizkoerper:[.8,.1,.6],schrank:[1,.6,2],regal:[.8,.35,1.8],kommode:[1,.45,.85],bett:[1.6,2.05,.5],sofa:[2,.9,.85],sessel:[.85,.85,.9],
 tisch:[1.4,.85,.75],schreibtisch:[1.4,.7,.75],stuhl:[.45,.5,.9],tv:[1.2,.08,.7],kuehlschrank:[.6,.65,1.8],herd:[.6,.6,.9],
 spuele:[.8,.6,.9],pflanze:[.45,.45,1],sonstig:[.6,.6,.85]};
const REIHE = {bad:["wc","waschbecken","dusche","badewanne","waschmaschine","heizkoerper","schrank","regal"],
 kueche:["kuehlschrank","herd","spuele","schrank","tisch","stuhl","waschmaschine","regal"],
 wohnen:["sofa","sessel","tisch","tv","schrank","regal","kommode","pflanze"],
 schlafen:["bett","schrank","kommode","regal","schreibtisch","stuhl"],
 kinder:["bett","schrank","schreibtisch","stuhl","regal","kommode"],
 buero:["schreibtisch","stuhl","regal","schrank","kommode","sofa"],
 flur:["schrank","kommode","regal","heizkoerper"]};
let raum, arten, moebel = [], sel = null, svg, welt, H = 0, W = 0, PAD = 0.35, quer = false;

function el(n, a, kinder) { const e = document.createElementNS("http://www.w3.org/2000/svg", n);
  for (const k in a || {}) e.setAttribute(k, a[k]); (kinder || []).forEach(c => e.appendChild(c)); return e; }
const Y = y => H - y;                       // Plan: y nach oben, Bild: nach unten
function rechteck(m) { const q = m.drehung % 180 === 0; return q ? [m.breite, m.tiefe] : [m.tiefe, m.breite]; }

async function laden() {
  for (;;) {
    const r = await fetch(BASIS + "/daten?s=" + encodeURIComponent(S), {cache: "no-store"});
    const d = await r.json();
    if (d.fertig) { raum = d.raum; arten = d.arten; break; }
    document.getElementById("warte").textContent = d.fehler ? "Aus der Aufnahme ließ sich kein Grundriss rechnen." : "Die Zeichnung wird gerechnet …";
    await new Promise(z => setTimeout(z, 2000));
  }
  document.getElementById("warte").style.display = "none";
  moebel = (raum.moebel || []).map(m => ({art: m.art, mitte: [...m.mitte], breite: m.breite, tiefe: m.tiefe,
    hoehe: m.hoehe, drehung: ((Math.round((m.drehung || 0) / 90) * 90) % 360 + 360) % 360,
    vorschlag: !m.gemessen && !m.von_hand, ausschnitt: m.ausschnitt}));
  const xs = raum.umriss.map(p => p[0]), ys = raum.umriss.map(p => p[1]);
  W = Math.max(...xs); H = Math.max(...ys);
  palette(); zeichnen();
}

function palette() {
  const z = document.getElementById("palette"); z.innerHTML = "";
  const vorne = REIHE[(raum.vorgaben || {}).raumart] || [];
  const alle = [...vorne, ...Object.keys(arten).filter(a => !vorne.includes(a))];
  for (const a of alle) { const b = document.createElement("button"); b.textContent = "+ " + arten[a];
    b.onclick = () => hinzu(a); z.appendChild(b); }
}

function hinzu(art) {
  const [b, t, h] = MASSE[art] || MASSE.sonstig;
  const c = schwerpunkt();
  const m = {art, mitte: [c[0], c[1]], breite: b, tiefe: t, hoehe: h, drehung: 0, vorschlag: false};
  einrasten(m); moebel.push(m); sel = m; zeichnen();
}

function schwerpunkt() { const u = raum.umriss; let x = 0, y = 0; u.forEach(p => { x += p[0]; y += p[1]; }); return [x / u.length, y / u.length]; }

// Waende mit Innen-Normale (Umriss gegen den Uhrzeiger: innen = links)
function waende() { const u = raum.umriss, aus = [];
  let fl = 0; for (let i = 0; i < u.length; i++) { const a = u[i], b = u[(i + 1) % u.length]; fl += a[0] * b[1] - b[0] * a[1]; }
  const vz = fl >= 0 ? 1 : -1;
  for (let i = 0; i < u.length; i++) { const a = u[i], b = u[(i + 1) % u.length];
    const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1;
    aus.push({a, ux: dx / L, uy: dy / L, L, nx: -dy / L * vz, ny: dx / L * vz}); }
  return aus; }

// Rueckseite an die naechste Wand, Vorderseite in den Raum
function einrasten(m) {
  let best = null;
  for (const w of waende()) {
    const rx = m.mitte[0] - w.a[0], ry = m.mitte[1] - w.a[1];
    const e = rx * w.ux + ry * w.uy, q = rx * w.nx + ry * w.ny;
    if (e < -0.1 || e > w.L + 0.1) continue;
    // Drehung, deren Vorderseite (sin w, -cos w) der Innen-Normale folgt
    let d = Math.round(Math.atan2(w.nx, -w.ny) * 180 / Math.PI / 90) * 90; d = ((d % 360) + 360) % 360;
    const halb = (d % 180 === 0 ? m.tiefe : m.tiefe) / 2;
    const luecke = q - halb;
    if (luecke < 0.25 && luecke > -0.6 && (!best || Math.abs(luecke) < Math.abs(best.luecke))) best = {w, e, d, halb, luecke};
  }
  if (!best) return;
  const {w, e, d, halb} = best;
  m.drehung = d;
  const ee = Math.min(Math.max(e, m.breite / 2), w.L - m.breite / 2);
  m.mitte = [w.a[0] + w.ux * ee + w.nx * halb, w.a[1] + w.uy * ee + w.ny * halb];
}

function zeichnen() {
  const box = document.getElementById("plan");
  box.innerHTML = "";
  // Hochkant-Handy und breiter Raum: Plan um 90 Grad drehen, dann wird er groesser
  const r_ = box.getBoundingClientRect();
  quer = r_.height > r_.width * 1.1 && W > H * 1.15;
  const vb = quer ? `${-PAD} ${-PAD} ${H + 2 * PAD} ${W + 2 * PAD}` : `${-PAD} ${-PAD} ${W + 2 * PAD} ${H + 2 * PAD}`;
  svg = el("svg", {viewBox: vb, preserveAspectRatio: "xMidYMid meet"});
  welt = el("g", quer ? {transform: `translate(${H} 0) rotate(90)`} : {});
  svg.appendChild(welt);
  const u = raum.umriss;
  welt.appendChild(el("polygon", {points: u.map(p => `${p[0]},${Y(p[1])}`).join(" "), fill: "#f3efe8"}));
  const nach = {}; (raum.waende || []).forEach(w => nach[w.id] = w);
  // Nischen hinter der Wand
  for (const b of raum.bauteile || []) {
    if (b.art !== "nische" || !nach[b.wand]) continue;
    const w = nach[b.wand], dx = w.bis[0] - w.von[0], dy = w.bis[1] - w.von[1], L = Math.hypot(dx, dy) || 1;
    const ux = dx / L, uy = dy / L, ww = waende().find(v => Math.abs(v.a[0] - w.von[0]) < 1e-3 && Math.abs(v.a[1] - w.von[1]) < 1e-3);
    const nx = ww ? -ww.nx : uy, ny = ww ? -ww.ny : -ux;
    const p0 = [w.von[0] + ux * b.abstand, w.von[1] + uy * b.abstand], p1 = [p0[0] + ux * b.breite, p0[1] + uy * b.breite];
    const pts = [p0, p1, [p1[0] + nx * b.tiefe, p1[1] + ny * b.tiefe], [p0[0] + nx * b.tiefe, p0[1] + ny * b.tiefe]];
    welt.appendChild(el("polygon", {points: pts.map(p => `${p[0]},${Y(p[1])}`).join(" "), fill: "#f3efe8", stroke: "#1f2a36", "stroke-width": 0.04}));
  }
  welt.appendChild(el("polygon", {points: u.map(p => `${p[0]},${Y(p[1])}`).join(" "), fill: "none", stroke: "#1f2a36", "stroke-width": 0.07, "stroke-linejoin": "miter"}));
  // Nischen-Oeffnung freistellen
  for (const b of raum.bauteile || []) {
    if (b.art !== "nische" || !nach[b.wand]) continue;
    const w = nach[b.wand], dx = w.bis[0] - w.von[0], dy = w.bis[1] - w.von[1], L = Math.hypot(dx, dy) || 1;
    const p0 = [w.von[0] + dx / L * (b.abstand + .04), w.von[1] + dy / L * (b.abstand + .04)], p1 = [w.von[0] + dx / L * (b.abstand + b.breite - .04), w.von[1] + dy / L * (b.abstand + b.breite - .04)];
    welt.appendChild(el("line", {x1: p0[0], y1: Y(p0[1]), x2: p1[0], y2: Y(p1[1]), stroke: "#f3efe8", "stroke-width": 0.09}));
  }
  // Tueren, Fenster
  for (const o of raum.oeffnungen || []) {
    const w = nach[o.wand]; if (!w) continue;
    const dx = w.bis[0] - w.von[0], dy = w.bis[1] - w.von[1], L = Math.hypot(dx, dy) || 1, ux = dx / L, uy = dy / L;
    const p0 = [w.von[0] + ux * o.abstand, w.von[1] + uy * o.abstand], p1 = [p0[0] + ux * o.breite, p0[1] + uy * o.breite];
    const tuer = o.art === "tuer";
    welt.appendChild(el("line", {x1: p0[0], y1: Y(p0[1]), x2: p1[0], y2: Y(p1[1]), stroke: tuer ? "#f6f5f2" : "#8fb8d8", "stroke-width": tuer ? 0.09 : 0.05}));
    if (tuer && o.aufschlag !== "aussen") {
      const ww = waende().find(v => Math.abs(v.a[0] - w.von[0]) < 1e-3 && Math.abs(v.a[1] - w.von[1]) < 1e-3);
      if (ww) { const r = o.breite, q = [p0[0] + ww.nx * r, p0[1] + ww.ny * r];
        welt.appendChild(el("path", {d: `M ${q[0]} ${Y(q[1])} A ${r} ${r} 0 0 ${ww.nx * uy - ww.ny * ux > 0 ? 0 : 1} ${p1[0]} ${Y(p1[1])}`, fill: "none", stroke: "#9aa6b2", "stroke-width": 0.015, "stroke-dasharray": "0.05 0.04"}));
        welt.appendChild(el("line", {x1: p0[0], y1: Y(p0[1]), x2: q[0], y2: Y(q[1]), stroke: "#5b6b7d", "stroke-width": 0.025})); }
    }
  }
  // Moebel
  for (const m of moebel) {
    const [bx, by] = rechteck(m), x = m.mitte[0] - bx / 2, y = Y(m.mitte[1] + by / 2);
    const g = el("g", {});
    const ist = m === sel;
    g.appendChild(el("rect", {x, y, width: bx, height: by, rx: 0.03, fill: ist ? "#fbe3c8" : "#dfe6ee",
      stroke: ist ? "#d9822b" : "#5b6b7d", "stroke-width": ist ? 0.035 : 0.02, "stroke-dasharray": m.vorschlag ? "0.06 0.05" : ""}));
    const w = m.drehung * Math.PI / 180, fx = m.mitte[0] + m.tiefe / 2 * Math.sin(w), fy = m.mitte[1] - m.tiefe / 2 * Math.cos(w);
    g.appendChild(el("circle", {cx: fx, cy: Y(fy), r: 0.035, fill: "#5b6b7d"}));
    const gr = Math.max(0.09, Math.min(0.14, Math.min(bx, by) / 3.2));
    const t = el("text", {x: m.mitte[0], y: Y(m.mitte[1]) + gr * 0.35, "text-anchor": "middle", "font-size": gr, "font-weight": 600, fill: "#2c3a48", "pointer-events": "none"});
    const name = arten[m.art] || "Möbel", platz = (quer ? by : bx) * 0.92;
    if (name.length * gr * 0.6 > platz) t.setAttribute("font-size", Math.max(0.06, platz / (name.length * 0.6)));
    if (quer) t.setAttribute("transform", `rotate(-90 ${m.mitte[0]} ${Y(m.mitte[1])})`);
    t.textContent = name; g.appendChild(t);
    g.addEventListener("pointerdown", ev => ziehen(ev, m));
    welt.appendChild(g);
  }
  svg.addEventListener("pointerdown", ev => { if (ev.target === svg || ev.target.tagName === "polygon") { sel = null; zeichnen(); } });
  window.onresize = () => zeichnen();
  box.appendChild(svg);
  leiste();
}

function planpunkt(ev) { const p = svg.createSVGPoint(); p.x = ev.clientX; p.y = ev.clientY;
  const q = p.matrixTransform(welt.getScreenCTM().inverse()); return [q.x, H - q.y]; }

function ziehen(ev, m) {
  ev.stopPropagation(); ev.preventDefault();
  if (sel !== m) { sel = m; zeichnen(); }
  const start = planpunkt(ev), alt = [...m.mitte]; let bewegt = false;
  const weiter = e => { const p = planpunkt(e); const dx = p[0] - start[0], dy = p[1] - start[1];
    if (Math.hypot(dx, dy) > 0.03) bewegt = true;
    if (!bewegt) return;
    m.mitte = [alt[0] + dx, alt[1] + dy]; m.vorschlag = false; zeichnen(); };
  const ende = () => { window.removeEventListener("pointermove", weiter); window.removeEventListener("pointerup", ende);
    window.removeEventListener("pointercancel", ende); if (bewegt) { einrasten(m); zeichnen(); } };
  window.addEventListener("pointermove", weiter); window.addEventListener("pointerup", ende); window.addEventListener("pointercancel", ende);
}

function leiste() {
  const a = document.getElementById("auswahl");
  a.style.display = sel ? "flex" : "none";
  document.getElementById("palette").style.display = sel ? "none" : "flex";
  if (!sel) return;
  document.getElementById("selname").textContent = arten[sel.art] || "Möbel";
  document.getElementById("wb").textContent = Math.round(sel.breite * 100) + " cm";
  document.getElementById("wt").textContent = Math.round(sel.tiefe * 100) + " cm";
}

document.getElementById("drehen").onclick = () => { if (!sel) return; sel.drehung = (sel.drehung + 90) % 360; sel.vorschlag = false; zeichnen(); };
document.getElementById("ok").onclick = () => { sel = null; zeichnen(); };
document.getElementById("loeschen").onclick = () => { moebel = moebel.filter(m => m !== sel); sel = null; zeichnen(); };
document.querySelectorAll("[data-mass]").forEach(b => b.onclick = () => { if (!sel) return;
  const k = b.dataset.mass; sel[k] = Math.max(0.05, Math.round((sel[k] + parseFloat(b.dataset.d)) * 100) / 100); sel.vorschlag = false; zeichnen(); });
document.getElementById("speichern").onclick = async () => {
  const b = document.getElementById("speichern"); b.disabled = true; b.textContent = "Wird übernommen …";
  try {
    const r = await fetch(BASIS + "/moebel?s=" + encodeURIComponent(S), {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({moebel: moebel.map(m => ({art: m.art, mitte: m.mitte, breite: m.breite, tiefe: m.tiefe, hoehe: m.hoehe, drehung: m.drehung, ausschnitt: m.ausschnitt}))})});
    if (!r.ok) throw new Error(r.status);
    document.getElementById("fertig").style.display = "flex";
    // In der App-WebView: Bescheid geben, damit sie den Schritt schliessen kann
    try { if (window.SarvisApp && window.SarvisApp.fertig) window.SarvisApp.fertig(); } catch (e) {}
  } catch (e) { b.disabled = false; b.textContent = "Nochmal versuchen – Fertig"; }
};
document.getElementById("dreid").onclick = async () => {
  const b = document.getElementById("dreid"); b.disabled = true; b.textContent = "Wird beauftragt …";
  try {
    const r = await fetch(BASIS + "/3d?s=" + encodeURIComponent(S), {method: "POST"});
    const d = await r.json();
    document.getElementById("fertig3d").textContent = d.text || "";
    b.style.display = d.gut ? "none" : ""; b.disabled = false; b.textContent = "3D generieren";
  } catch (e) { b.disabled = false; b.textContent = "Nochmal versuchen – 3D generieren"; }
};
laden();
</script></body></html>
"""

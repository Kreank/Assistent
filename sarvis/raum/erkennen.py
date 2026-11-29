"""Moebel in Bildern finden -- lokal, auf dem Prozessor (seit 29.11.2026).

Modell: YOLOX-S (Megvii, Apache-2.0), COCO-Klassen, ONNX, 35 MB unter
/srv/data/sarvis/modelle/yolox_s.onnx. Gemessen im Sarvis-Container:
rund 0,05 s je Bild auf dem Prozessor -- die Grafikkarte bleibt Whisper.

Die Bilder verlassen den Server nicht. COCO kennt keine Schraenke, Regale
oder Kommoden; die findet grundriss.py ueber die Tiefe (Hindernisse im
Raum) und benennt sie nach ihrer Form.
"""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from .. import config

MODELL = config.DATEN / "modelle" / "yolox_s.onnx"
GROESSE = 640
SCHWELLE = 0.35
NMS = 0.45

# COCO-Index -> Art in raum/1 (RAUM-FORMAT.md)
ARTEN = {56: "stuhl", 57: "sofa", 58: "pflanze", 59: "bett", 60: "tisch",
         61: "wc", 62: "tv", 68: "mikrowelle", 69: "herd", 71: "spuele",
         72: "kuehlschrank"}
# Was es gar nicht in den Grundriss schafft (zu klein / kein Moebel)
NUR_HINWEIS = {"mikrowelle"}

_sitzung = None
_sperre = threading.Lock()


def _laden():
    global _sitzung
    with _sperre:
        if _sitzung is None:
            import onnxruntime as ort
            opt = ort.SessionOptions()
            opt.intra_op_num_threads = 4     # Sarvis soll nicht warten
            _sitzung = ort.InferenceSession(str(MODELL), opt,
                                            providers=["CPUExecutionProvider"])
    return _sitzung


def verfuegbar() -> bool:
    return MODELL.is_file()


def _gitter():
    teile = []
    for schritt in (8, 16, 32):
        n = GROESSE // schritt
        yy, xx = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
        g = np.stack([xx, yy], -1).reshape(-1, 2)
        teile.append((g, np.full((g.shape[0], 1), schritt)))
    return (np.concatenate([g for g, _ in teile]).astype(np.float32),
            np.concatenate([s for _, s in teile]).astype(np.float32))


_GITTER = None


def _nms(boxen, werte, schwelle):
    x1, y1, x2, y2 = boxen.T
    fl = (x2 - x1) * (y2 - y1)
    reihe = werte.argsort()[::-1]
    behalten = []
    while reihe.size:
        i = reihe[0]
        behalten.append(i)
        xx1 = np.maximum(x1[i], x1[reihe[1:]])
        yy1 = np.maximum(y1[i], y1[reihe[1:]])
        xx2 = np.minimum(x2[i], x2[reihe[1:]])
        yy2 = np.minimum(y2[i], y2[reihe[1:]])
        schnitt = np.clip(xx2 - xx1, 0, None) * np.clip(yy2 - yy1, 0, None)
        iou = schnitt / (fl[i] + fl[reihe[1:]] - schnitt + 1e-9)
        reihe = reihe[1:][iou < schwelle]
    return behalten


def finden(bild) -> list[dict]:
    """PIL-Bild (aufrecht) -> [{art, wert, box: [x1,y1,x2,y2]}] in Bildpixeln."""
    global _GITTER
    s = _laden()
    if _GITTER is None:
        _GITTER = _gitter()
    b = bild.convert("RGB")
    w, h = b.size
    f = min(GROESSE / w, GROESSE / h)
    klein = b.resize((max(1, int(w * f)), max(1, int(h * f))))
    feld = np.full((GROESSE, GROESSE, 3), 114, np.uint8)
    feld[:klein.size[1], :klein.size[0]] = np.asarray(klein)
    x = feld[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32)  # BGR, CHW
    roh = s.run(None, {s.get_inputs()[0].name: x})[0][0]
    g, schritt = _GITTER
    xy = (roh[:, :2] + g) * schritt
    wh = np.exp(np.clip(roh[:, 2:4], -10, 10)) * schritt
    werte_alle = roh[:, 4:5] * roh[:, 5:]
    klasse = werte_alle.argmax(1)
    wert = werte_alle[np.arange(len(klasse)), klasse]
    maske = (wert > SCHWELLE) & np.isin(klasse, list(ARTEN))
    if not maske.any():
        return []
    xy, wh, klasse, wert = xy[maske], wh[maske], klasse[maske], wert[maske]
    boxen = np.concatenate([xy - wh / 2, xy + wh / 2], 1) / f
    boxen[:, [0, 2]] = boxen[:, [0, 2]].clip(0, w)
    boxen[:, [1, 3]] = boxen[:, [1, 3]].clip(0, h)
    aus = []
    for k in np.unique(klasse):
        idx = np.where(klasse == k)[0]
        for i in _nms(boxen[idx], wert[idx], NMS):
            j = idx[i]
            aus.append({"art": ARTEN[int(k)], "wert": float(wert[j]),
                        "box": [float(v) for v in boxen[j]]})
    return aus


if __name__ == "__main__":
    import json
    import sys

    from PIL import Image
    for p in sys.argv[1:]:
        print(Path(p).name, json.dumps(finden(Image.open(p)), ensure_ascii=False))

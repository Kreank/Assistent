"""Getippte Ecken eines Pakets im Plan (Hauptrichtung wie der Server) + Oberkanten."""
import sys, math, numpy as np
sys.path.insert(0, '/srv/storage/projects/sarvis')
from pathlib import Path
from sarvis.raum import grundriss as g
paket = g.Paket(Path(f'/srv/data/sarvis/raumscan/{sys.argv[1]}/paket.zip'))
w = g.richtung_aus_tipps(paket)
plan = g.Plan(w, 0.0)
P = plan.nach_plan(np.array(paket.m['umriss']['punkte'], float))
by = float(np.median([q[1] for q in paket.m['umriss']['punkte']]))
oben = {x['kante']: max(q[1] for q in x['punkte']) - by for x in paket.m.get('waende') or []}
print('winkel', round(math.degrees(w), 1))
for i in range(len(P)):
    a, b = P[i], P[(i + 1) % len(P)]
    print(i, np.round(a, 2), '->', np.round(b, 2), f'L={np.linalg.norm(b-a):.2f}', f'oben={oben.get(i, 0):.2f}')
for o in paket.m.get('oeffnungen') or []:
    print(o['art'], np.round(plan.nach_plan(np.array([o['links'], o['rechts']], float)), 2).tolist())
d = paket.m.get('decke') or {}
for q in d.get('punkte') or []:
    print('decke', np.round(plan.nach_plan(np.array([q], float))[0], 2), round(q[1] - by, 2))
neu, ni = g.nischen_aus_tipps(P)
print('nischen', [(np.round(a, 2).tolist(), np.round(b, 2).tolist(), t) for a, b, t in ni])
print('rest', np.round(neu, 2).tolist())

import sys, json, time
sys.path.insert(0, '/srv/storage/projects/sarvis')
from pathlib import Path
from sarvis.raum import grundriss as g
k = sys.argv[1]
t = time.time()
r = g.rechnen(Path(f'/srv/data/sarvis/raumscan/{k}/paket.zip'), Path(f'/tmp/raumtest_{k}'), k)
print('Sekunden', round(time.time()-t, 1))
print('hoehe', r['raumhoehe'], 'guete', r.get('guete'), r['_herkunft'].get('umriss'))
for w in r['waende']: print(w['id'], w['laenge'], w['gemessen'])
print('oeff', [(o['art'], o['wand'], o['breite']) for o in r['oeffnungen']])
print('bauteile', [(b['art'], b.get('breite'), b.get('tiefe')) for b in r.get('bauteile', [])])
print('moebel', [(m['art'], m['breite'], m['tiefe'], m['hoehe']) for m in r['moebel']])
print(r['_herkunft'].get('hinweise'))

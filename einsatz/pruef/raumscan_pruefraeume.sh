set -e
cd /srv/storage/projects/sarvis
T=/tmp/pruef; mkdir -p $T
fall() { n=$1; shift; python einsatz/raumscan_testpaket.py $T/$n/paket.zip "$@" >/dev/null 2>&1 || { mkdir -p $T/$n; python einsatz/raumscan_testpaket.py $T/$n/paket.zip "$@" >/dev/null; }
  python - $n <<'PY'
import sys; sys.path.insert(0,'.')
from pathlib import Path
from sarvis.raum import grundriss as g
n=sys.argv[1]; r=g.rechnen(Path(f'/tmp/pruef/{n}/paket.zip'), Path(f'/tmp/pruef/{n}/out'), n)
print(f'{n:22s}', r['_herkunft']['umriss'], [w['laenge'] for w in r['waende']], 'H', r['raumhoehe'],
 [(o['art'],o['breite']) for o in r['oeffnungen']], [(b['art'],b.get('breite'),b.get('tiefe')) for b in r.get('bauteile',[])], 'M', len(r['moebel']))
PY
}
fall rechteck
fall umfahren --umfahren
fall verdeckt --umfahren --verdeckt
fall schacht --umfahren --schacht --decke
fall nische --umfahren --nische --decke
fall unterzug --umfahren --unterzug --decke
fall schraege --umfahren --schraege --decke

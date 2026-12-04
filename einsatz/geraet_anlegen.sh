#!/bin/bash
# Neues Gerät für Sarvis anlegen. Zeigt den Schlüssel GENAU EINMAL an.
# Aufruf (im eigenen Terminal, nicht über Claude):  einsatz/geraet_anlegen.sh "S26 Ultra"
set -euo pipefail
NAME=${1:?Gerätename fehlt, z. B. "S26 Ultra"}
docker exec -i -w /srv/storage/projects/sarvis sarvis python3 - "$NAME" <<'PY'
import sys
from sarvis.netz import geraete
if any(g["name"] == sys.argv[1] for g in geraete.liste()):
    sys.exit(f"Ein Gerät namens „{sys.argv[1]}“ gibt es schon.")
print("\nSchlüssel für", sys.argv[1] + ":\n\n   " + geraete.anlegen(sys.argv[1]) + "\n")
print("In die Sarvis-App eintragen. Er wird nicht noch einmal angezeigt.")
PY

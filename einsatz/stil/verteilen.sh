#!/bin/sh
# Verteilt glas.css (einzige Quelle) in die Projekte, die sie nicht direkt
# lesen koennen. Sarvis liest die Datei direkt von hier.
# Ziele werden von den Bereichen eingetragen; danach den jeweiligen Dienst
# neu bauen/starten, falls die Datei ins Abbild kopiert wird.
set -e
QUELLE=/srv/storage/projects/sarvis/einsatz/stil/glas.css
for ZIEL in \
  /srv/storage/projects/werkraum/gemeinsam/glas.css \
  /srv/storage/projects/objekte/objekte/glas.css \
  ; do
  cp "$QUELLE" "$ZIEL" && echo "-> $ZIEL"
done

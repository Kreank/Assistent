#!/bin/sh
# Claude-Zugang erneuern -- z. B. nach "OAuth token revoked".
# Setzt das neue Token fuer Sarvis UND den Werkraum-Werkmeister, denn ein neues
# Token sperrt das alte (Ausfall 05.12.2026: Werkraum stand still, weil nur
# Sarvis erneuert war).
# Vorher in DIESEM Terminal: claude setup-token  -> Token kopieren.
# Das Token wird verdeckt abgefragt und landet nur in den beiden .env-Dateien.
set -e
DATEI=/srv/data/sarvis/claude.env
WERKRAUM=/srv/storage/projects/werkraum
printf 'Neues Token einfügen (unsichtbar), dann Enter: '
stty -echo; read -r TOKEN; stty echo; echo
case "$TOKEN" in sk-ant-*) ;; *) echo "Das sieht nicht wie ein Claude-Token aus (sk-ant-...). Abbruch."; exit 1;; esac
umask 077

# $1 = .env-Datei; die alte Fassung bleibt als .alt liegen
setzen() {
  cp -p "$1" "$1.alt"
  grep -v '^CLAUDE_CODE_OAUTH_TOKEN=' "$1.alt" > "$1" || true
  printf 'CLAUDE_CODE_OAUTH_TOKEN=%s\n' "$TOKEN" >> "$1"
  chmod 600 "$1" "$1.alt"
}

setzen "$DATEI"
[ -f "$WERKRAUM/.env" ] && setzen "$WERKRAUM/.env"
unset TOKEN

cd /srv/storage/projects/sarvis && docker compose up -d --force-recreate sarvis
if [ -f "$WERKRAUM/.env" ]; then
  cd "$WERKRAUM" && docker compose up -d --force-recreate tor
  echo "Fertig. Sarvis und Werkraum starten neu."
else
  echo "Fertig. Sarvis startet neu (Werkraum nicht gefunden)."
fi

#!/bin/sh
# Sarvis' Zugang zum Kopf (Claude) erneuern -- z. B. nach "OAuth token revoked".
# Vorher in DIESEM Terminal: claude setup-token  -> Token kopieren.
# Das Token wird verdeckt abgefragt und landet nur in /srv/data/sarvis/claude.env.
set -e
DATEI=/srv/data/sarvis/claude.env
printf 'Neues Token einfügen (unsichtbar), dann Enter: '
stty -echo; read -r TOKEN; stty echo; echo
case "$TOKEN" in sk-ant-*) ;; *) echo "Das sieht nicht wie ein Claude-Token aus (sk-ant-...). Abbruch."; exit 1;; esac
cp -p "$DATEI" "$DATEI.alt"
umask 077
grep -v '^CLAUDE_CODE_OAUTH_TOKEN=' "$DATEI.alt" > "$DATEI" || true
printf 'CLAUDE_CODE_OAUTH_TOKEN=%s\n' "$TOKEN" >> "$DATEI"
chmod 600 "$DATEI" "$DATEI.alt"
unset TOKEN
cd /srv/storage/projects/sarvis && docker compose up -d --force-recreate sarvis
echo "Fertig. Sarvis startet neu."

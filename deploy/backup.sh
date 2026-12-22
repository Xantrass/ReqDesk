#!/bin/sh
# Sicherung der Datenbank; läuft täglich über reqdesk-backup.timer
# Von Hand:  sudo systemctl start reqdesk-backup
set -e
DEST=${1:-/var/lib/reqdesk/backups}
mkdir -p "$DEST"
NAME="$DEST/reqdesk-$(date +%Y%m%d-%H%M%S).db"
# erst vollständig schreiben, dann umbenennen: ein Abbruch hinterlässt keine halbe Sicherung
trap 'rm -f "$NAME.tmp" "$NAME.tmp-journal"' EXIT
python3 /opt/reqdesk/server.py --data /var/lib/reqdesk --backup "$NAME.tmp"
mv "$NAME.tmp" "$NAME"
# nur die letzten 14 Sicherungen behalten
ls -1t "$DEST"/reqdesk-*.db | tail -n +15 | while IFS= read -r f; do rm -f "$f"; done

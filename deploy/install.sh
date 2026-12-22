#!/bin/sh
# ReqDesk – Installation und Update auf Debian/Ubuntu (z. B. Proxmox-VM oder LXC-Container)
# Aufruf im kopierten Projektordner:  sudo sh deploy/install.sh
set -e
SRC="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/reqdesk
DATA=/var/lib/reqdesk

if [ "$(id -u)" -ne 0 ]; then echo "Bitte mit sudo/root ausführen."; exit 1; fi
if [ "$SRC" = "$APP" ]; then echo "Bitte aus dem kopierten Projektordner starten, nicht aus $APP."; exit 1; fi
command -v python3 >/dev/null 2>&1 || { apt-get update && apt-get install -y python3; }
python3 -c 'import sys; assert sys.version_info >= (3, 9), "Python >= 3.9 benötigt"'

id reqdesk >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin reqdesk
mkdir -p "$APP" "$DATA/backups"
chown -R reqdesk:reqdesk "$DATA"
chmod 750 "$DATA"

# Update: vor dem Austausch mit der bisherigen Version sichern (bricht bei Fehlern ab)
if [ -f "$DATA/reqdesk.db" ] && [ -f "$APP/server.py" ]; then
  VOR="$DATA/backups/vor-update-$(date +%Y%m%d-%H%M%S).db"
  runuser -u reqdesk -- python3 "$APP/server.py" --data "$DATA" --backup "$VOR"
fi

cp -r "$SRC/server.py" "$SRC/store.py" "$SRC/exchange.py" "$SRC/diagram.py" "$SRC/static" "$SRC/deploy" "$APP/"
chown -R root:root "$APP"
chmod -R a+rX "$APP"

cp "$SRC/deploy/reqdesk.service" "$SRC/deploy/reqdesk-backup.service" "$SRC/deploy/reqdesk-backup.timer" /etc/systemd/system/
# frühere Cron-Variante ablösen, sonst wird doppelt gesichert
rm -f /etc/cron.d/reqdesk
systemctl daemon-reload
systemctl enable reqdesk reqdesk-backup.timer
systemctl restart reqdesk reqdesk-backup.timer

# Warten, bis die App antwortet
n=0
until python3 -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8080/api/status", timeout=2)' 2>/dev/null; do
  n=$((n + 1))
  if [ "$n" -ge 15 ]; then
    echo "ReqDesk antwortet nicht. Letzte Meldungen:"
    journalctl -u reqdesk -n 30 --no-pager || true
    exit 1
  fi
  sleep 1
done
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo
echo "ReqDesk läuft: http://${IP:-<IP>}:8080  – beim ersten Aufruf wird das Admin-Konto angelegt."
echo "Sicherung: täglich 3 Uhr nach $DATA/backups (14 Stände)."
echo "Update: neue Dateien kopieren und dieses Skript erneut ausführen."

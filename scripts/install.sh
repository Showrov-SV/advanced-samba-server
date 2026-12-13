#!/usr/bin/env bash
# ONE-COMMAND INSTALL.  Run from the project folder:
#       sudo bash scripts/install.sh
# Safe to run again any time (it also updates the installed copy after you edit files).
set -Eeuo pipefail

STEP="starting"
trap 'echo; echo "!!! INSTALL FAILED during: $STEP"; echo "    Read the error just above, fix it (usually: no internet), then run the same command again."; exit 1' ERR

[ "$(id -u)" -eq 0 ] || { echo "Please run with sudo:   sudo bash scripts/install.sh"; exit 1; }
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OPT=/opt/advance-samba
DATA=/var/lib/advance-samba
SVC_USER=sambaweb

STEP="[1/8] installing packages (needs internet)"; echo "==> $STEP"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq samba samba-common-bin smbclient cifs-utils acl rsync cron rsyslog ufw quota curl iproute2 python3 python3-flask >/dev/null

STEP="[2/8] creating service user and groups"; echo "==> $STEP"
getent group sambausers >/dev/null || groupadd sambausers
id "$SVC_USER" >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin "$SVC_USER"

STEP="[3/8] copying the project to $OPT (root-owned)"; echo "==> $STEP"
install -d -m 755 "$OPT"
rsync -a --delete --exclude data --exclude __pycache__ --exclude '*.pyc' --exclude .git \
      "$SRC/backend" "$SRC/scripts" "$SRC/monitoring" "$SRC/samba" "$OPT/"
chown -R root:root "$OPT"; chmod -R go-w "$OPT"; chmod 755 "$OPT"/scripts/*.sh
install -d -m 700 -o "$SVC_USER" -g "$SVC_USER" "$DATA"

STEP="[4/8] allowing the dashboard to run ONLY the helper script via sudo"; echo "==> $STEP"
TMP=$(mktemp); echo "$SVC_USER ALL=(root) NOPASSWD: $OPT/scripts/sambactl.sh *" > "$TMP"
visudo -cf "$TMP" >/dev/null
install -m 440 -o root -g root "$TMP" /etc/sudoers.d/advance-samba; rm -f "$TMP"

STEP="[5/8] setting up file-activity logging"; echo "==> $STEP"
install -d -m 755 /var/log/advance-samba
id syslog >/dev/null 2>&1 && chown syslog:adm /var/log/advance-samba
install -m 644 "$SRC/samba/30-advance-samba.conf" /etc/rsyslog.d/30-advance-samba.conf
systemctl restart rsyslog

STEP="[6/8] backing up your Samba config and generating the new one"; echo "==> $STEP"
if [ -f /etc/samba/smb.conf ] && ! grep -q "Managed by Advance Samba Project" /etc/samba/smb.conf; then
  B="/etc/samba/smb.conf.original-$(date +%Y%m%d-%H%M%S)"; cp -p /etc/samba/smb.conf "$B"; echo "    original config saved as $B"
fi
"$OPT/scripts/sambactl.sh" regen
systemctl enable --now smbd nmbd cron >/dev/null 2>&1 || true
systemctl restart smbd nmbd

STEP="[7/8] installing and starting the dashboard service"; echo "==> $STEP"
cat > /etc/systemd/system/advance-samba-dashboard.service <<UNIT
[Unit]
Description=Advance Samba dashboard
After=network.target smbd.service

[Service]
User=$SVC_USER
Group=$SVC_USER
WorkingDirectory=$OPT/backend
Environment=ASP_DATA_DIR=$DATA
ExecStart=/usr/bin/python3 $OPT/backend/app.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable advance-samba-dashboard >/dev/null 2>&1 || true
systemctl restart advance-samba-dashboard

STEP="[8/8] self-check"; echo "==> $STEP"
OK=1
chk() { if eval "$2" >/dev/null 2>&1; then echo "   [ OK ] $1"; else echo "   [FAIL] $1"; OK=0; fi; }
sleep 2
chk "Samba config is valid"            "testparm -s /etc/samba/smb.conf"
chk "Samba (smbd) is running"          "systemctl is-active --quiet smbd"
chk "Samba is listening on port 445"   "ss -ltn | grep -q ':445 '"
chk "Dashboard answers on port 5000"   "curl -fs http://127.0.0.1:5000/healthz"
chk "Dashboard can talk to Samba helper" "su -s /bin/bash $SVC_USER -c 'sudo -n $OPT/scripts/sambactl.sh share-list'"

echo
IPS=$(ip -4 -o addr show | awk '!/ lo /{split($4,a,"/"); printf "%s ", a[1]}')
if [ "$OK" -eq 1 ]; then
  echo "=============== INSTALLED SUCCESSFULLY ==============="
else
  echo "=============== INSTALLED, BUT SOME CHECKS FAILED ==============="
  echo "Run:  sudo bash $OPT/scripts/diagnose.sh   and send me the output."
fi
cat <<MSG

NEXT STEP - open the dashboard in a browser and create your account:
   Inside Ubuntu :  http://localhost:5000
   From Windows  :  $(for i in $IPS; do printf 'http://%s:5000   ' "$i"; done)
(Windows uses the Host-Only address, normally 192.168.56.x)

The dashboard starts automatically every time Ubuntu boots.
MSG

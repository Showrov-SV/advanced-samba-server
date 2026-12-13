#!/usr/bin/env bash
# Removes the dashboard and restores your ORIGINAL Samba config. Shared files in /srv/samba are NOT deleted.
#   sudo bash scripts/uninstall.sh
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo:  sudo bash scripts/uninstall.sh"; exit 1; }
read -rp "Remove the dashboard and restore the original smb.conf? [y/N] " a; [ "${a,,}" = y ] || exit 0
systemctl disable --now advance-samba-dashboard 2>/dev/null
rm -f /etc/systemd/system/advance-samba-dashboard.service /etc/sudoers.d/advance-samba /etc/cron.d/advance-samba
systemctl daemon-reload
ORIG=$(ls -1t /etc/samba/smb.conf.original-* 2>/dev/null | tail -1)
[ -n "$ORIG" ] && cp -p "$ORIG" /etc/samba/smb.conf && echo "Restored $ORIG" || echo "No original config found; leaving smb.conf as is."
systemctl restart smbd nmbd
echo "Done. Files remain in /srv/samba, backups in /var/backups/advance-samba, project in /opt/advance-samba (delete by hand if you want)."

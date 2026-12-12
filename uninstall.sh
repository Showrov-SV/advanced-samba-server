#!/bin/bash
# Removes the dashboard only. Samba, users, shares, firewall, cron and backups are untouched.
[ $EUID -eq 0 ] || { echo "Run with sudo"; exit 1; }
systemctl disable --now samba-admin
rm -f /etc/systemd/system/samba-admin.service /etc/sudoers.d/samba-admin
rm -rf /opt/samba-admin
systemctl daemon-reload
echo "Removed. /etc/samba-admin.json was kept."

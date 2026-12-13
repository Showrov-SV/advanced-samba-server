#!/usr/bin/env bash
# Start the dashboard setup page again (deletes dashboard login accounts only; Samba users, shares and files stay).
#   sudo bash scripts/reset_login.sh
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo:  sudo bash scripts/reset_login.sh"; exit 1; }
read -rp "This removes the dashboard login accounts so you can run the setup page again. Continue? [y/N] " a
[ "${a,,}" = y ] || exit 0
systemctl stop advance-samba-dashboard
rm -f /var/lib/advance-samba/dashboard.db
systemctl start advance-samba-dashboard
echo "Done. Open http://localhost:5000 and create the account again (use a username that is not already a Samba user, or the same one - both work)."

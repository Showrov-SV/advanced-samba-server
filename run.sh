#!/bin/bash
# One command for everything: ./run.sh   (installs on first run, starts services, opens the dashboard)
cd "$(dirname "$0")"; U=${SUDO_USER:-$USER}; URL=http://127.0.0.1:5000
[ "$EUID" -eq 0 ] && [ -z "$SUDO_USER" ] && { echo "Run as your normal user: ./run.sh"; exit 1; }
sudo bash install.sh "$U" || exit 1
grep -q '"hash"' /etc/samba-admin.json || { echo "Create the dashboard login:"; sudo /opt/samba-admin/ctl.py web-account admin || exit 1; sudo systemctl restart samba-admin; }
mkdir -p ~/.config/autostart
printf '[Desktop Entry]\nType=Application\nName=Samba Manager\nExec=sh -c "sleep 8; xdg-open %s"\n' "$URL" > ~/.config/autostart/samba-manager.desktop
for i in $(seq 20); do curl -sf -o /dev/null "$URL/login" && break; sleep 1; done
echo "Dashboard: $URL   Server IP: $(hostname -I | awk '{print $1}')"
xdg-open "$URL" >/dev/null 2>&1 &

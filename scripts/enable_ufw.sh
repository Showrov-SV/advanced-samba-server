#!/usr/bin/env bash
# OPTIONAL: turn on the UFW firewall safely (allows SSH, the dashboard and Samba from ONE subnet).
#   bash scripts/enable_ufw.sh [SUBNET]        default subnet: 192.168.56.0/24 (VirtualBox Host-Only)
set -euo pipefail
NET=${1:-192.168.56.0/24}
python3 -c 'import ipaddress,sys; ipaddress.IPv4Network(sys.argv[1], strict=False)' "$NET" 2>/dev/null || { echo "Invalid subnet"; exit 1; }
echo "This will enable UFW and allow ONLY: SSH (22), dashboard (5000) and Samba (139,445) from $NET."
read -rp "Continue? [y/N] " a; [ "${a,,}" = y ] || exit 0
sudo ufw allow 22/tcp
sudo ufw allow from "$NET" to any port 5000 proto tcp
sudo ufw allow from "$NET" to any port 139,445 proto tcp
sudo ufw allow from "$NET" to any port 137,138 proto udp
sudo ufw --force enable
sudo ufw status verbose

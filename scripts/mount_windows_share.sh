#!/usr/bin/env bash
# Mount a share that is published by a Windows PC so Ubuntu can read/write it.
#   bash scripts/mount_windows_share.sh WINDOWS_IP SHARE_NAME WINDOWS_USER [MOUNT_POINT]
# Example: bash scripts/mount_windows_share.sh 192.168.56.1 TransferToUbuntu myWinUser
set -euo pipefail
[ $# -ge 3 ] || { sed -n '2,5p' "$0"; exit 1; }
HOST=$1 SHARE=$2 WUSER=$3 MP=${4:-$HOME/windows-share}
[[ $HOST =~ ^[0-9.]+$ || $HOST =~ ^[A-Za-z0-9.-]+$ ]] || { echo "Invalid host"; exit 1; }
[[ $SHARE =~ ^[A-Za-z0-9._\$-]+$ ]] || { echo "Invalid share name"; exit 1; }
[[ $WUSER =~ ^[A-Za-z0-9._@-]+$ ]] || { echo "Invalid username"; exit 1; }
command -v mount.cifs >/dev/null || { echo "Install cifs-utils first: sudo apt install -y cifs-utils"; exit 1; }
mkdir -p "$MP"
read -rsp "Windows password for $WUSER: " WPASS; echo
CRED=$(mktemp); chmod 600 "$CRED"; trap 'rm -f "$CRED"' EXIT
printf 'username=%s\npassword=%s\n' "$WUSER" "$WPASS" > "$CRED"
sudo mount -t cifs "//$HOST/$SHARE" "$MP" -o "credentials=$CRED,uid=$(id -u),gid=$(id -g),iocharset=utf8,vers=3.0"
echo "Mounted. Your Windows files are in: $MP"
echo "Unmount later with: sudo umount $MP"

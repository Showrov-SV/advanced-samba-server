#!/usr/bin/env bash
# Copy files from Ubuntu INTO a shared folder so Windows can see them (permissions are fixed for you).
#   sudo bash scripts/send_to_share.sh FILE_OR_FOLDER [SHARE_NAME]        (default share: shared)
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo:  sudo bash scripts/send_to_share.sh FILE [SHARE]"; exit 1; }
SRC=${1:-}; SHARE=${2:-shared}
[ -e "$SRC" ] || { echo "File not found: '$SRC'"; echo "Usage: sudo bash scripts/send_to_share.sh ~/Desktop/myfile.txt [SHARE]"; exit 1; }
[[ $SHARE =~ ^[a-z0-9][a-z0-9_-]{0,31}$ && -d /srv/samba/$SHARE ]] || { echo "No such share '$SHARE'. Existing: $(ls /srv/samba | tr '\n' ' ')"; exit 1; }
DEST=/srv/samba/$SHARE
cp -r -- "$SRC" "$DEST/" || exit 1
NAME=$(basename -- "$SRC")
chgrp -R sambausers -- "$DEST/$NAME"
chmod -R u+rwX,g+rwX,o-rwx -- "$DEST/$NAME"
echo "Done. '$NAME' is now in the '$SHARE' share. In Windows open \\\\UBUNTU_IP\\$SHARE and press F5."

#!/bin/bash
# Samba backup: dated restore points with rsync hard-links (unchanged files take no extra space).
# Installed to /usr/local/sbin/samba-backup.sh. Run by cron (see /etc/cron.d/samba-backup) or from the web panel.
set -euo pipefail

SRC="/srv/samba/shares/"
BASE="/backup/samba"          # in production, mount a SEPARATE disk here
KEEP="${KEEP:-7}"             # how many dated backups to keep
STAMP="$(date +%F_%H-%M-%S)"
DEST="$BASE/$STAMP"

mkdir -p "$BASE"
chmod 700 "$BASE"

LINK=()
if [ -L "$BASE/latest" ]; then
    LINK=(--link-dest="$(readlink -f "$BASE/latest")")
fi

rsync -a --delete "${LINK[@]}" "$SRC" "$DEST/"
ln -sfn "$DEST" "$BASE/latest"
logger -t samba-backup "backup $STAMP finished"

# Retention: delete everything older than the newest $KEEP backups
ls -1d "$BASE"/????-??-??_??-??-?? 2>/dev/null | sort | head -n -"$KEEP" | xargs -r rm -rf

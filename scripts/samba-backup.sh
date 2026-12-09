#!/bin/bash

set -e

SRC="/srv/samba/shared/"
DEST="/backup/samba/$(date +%F_%H-%M-%S)/"

mkdir -p "$DEST"

rsync -a "$SRC" "$DEST"

echo "Backup completed successfully: $DEST"

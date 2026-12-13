#!/usr/bin/env bash
# Forgot your password?   sudo bash scripts/reset_password.sh USERNAME
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo:  sudo bash scripts/reset_password.sh USERNAME"; exit 1; }
[ -n "${1:-}" ] || { echo "Usage: sudo bash scripts/reset_password.sh USERNAME"; exit 1; }
cd /opt/advance-samba/backend && sudo -u sambaweb ASP_DATA_DIR=/var/lib/advance-samba python3 manage.py reset-password "$1"

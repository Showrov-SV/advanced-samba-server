#!/usr/bin/env bash
# Prints everything needed to find a problem.   sudo bash scripts/diagnose.sh
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo:  sudo bash scripts/diagnose.sh"; exit 1; }
OPT=/opt/advance-samba
ok(){ echo "  [ OK ] $1"; }; bad(){ echo "  [FAIL] $1  -> $2"; }
t(){ if eval "$2" >/dev/null 2>&1; then ok "$1"; else bad "$1" "$3"; fi; }
echo "== Services"
t "smbd running"       "systemctl is-active --quiet smbd"  "sudo systemctl restart smbd"
t "nmbd running"       "systemctl is-active --quiet nmbd"  "sudo systemctl restart nmbd"
t "rsyslog running"    "systemctl is-active --quiet rsyslog" "sudo systemctl restart rsyslog (needed for File Activity)"
t "cron running"       "systemctl is-active --quiet cron"  "sudo systemctl restart cron (needed for scheduled backups)"
t "dashboard service running" "systemctl is-active --quiet advance-samba-dashboard" "sudo systemctl restart advance-samba-dashboard ; sudo journalctl -u advance-samba-dashboard -n 30"
echo "== Ports"
t "port 445 (Samba) listening"      "ss -ltn | grep -q ':445 '" "smbd not running"
t "port 5000 (dashboard) listening" "ss -ltn | grep -q ':5000 '" "dashboard not running"
t "dashboard replies"               "curl -fs http://127.0.0.1:5000/healthz" "see journalctl above"
echo "== Config"
t "smb.conf valid"     "testparm -s /etc/samba/smb.conf" "run: testparm -s   to see the error"
t "helper installed"   "test -x $OPT/scripts/sambactl.sh" "run install.sh again"
t "sudo rule works for dashboard" "su -s /bin/bash sambaweb -c 'sudo -n $OPT/scripts/sambactl.sh share-list'" "run install.sh again"
echo "== Firewall"; ufw status 2>/dev/null | head -1
echo "== Network (use the 192.168.56.x address from Windows)"; ip -4 -o addr show | awk '{print "  "$2"  "$4}'
echo "== Samba users / shares"; $OPT/scripts/sambactl.sh user-list | sed 's/^/  user: /'; $OPT/scripts/sambactl.sh share-list | cut -f1,4 | sed 's/^/  share: /'
echo "== Dashboard accounts"; su -s /bin/bash sambaweb -c "python3 -c \"import sqlite3;print('  ',[r for r in sqlite3.connect('/var/lib/advance-samba/dashboard.db').execute('select username,role,disabled from accounts')])\"" 2>&1 | tail -1
echo "== Last dashboard log lines"; journalctl -u advance-samba-dashboard -n 8 --no-pager 2>/dev/null | tail -8
echo "== Done. Send this whole output to get help."

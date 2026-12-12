#!/bin/bash
# Usage: sudo ./install.sh FILE_USER   (a Samba user with access to the share)
set -e
[ $EUID -eq 0 ] && id "$1" >/dev/null 2>&1 && [ -n "$1" ] || { echo "Usage: sudo ./install.sh FILE_USER"; exit 1; }
cd "$(dirname "$0")"
grep -qi ubuntu /etc/os-release || { echo "Ubuntu required"; exit 1; }
command -v testparm >/dev/null && [ -f /etc/samba/smb.conf ] || { echo "Existing Samba setup not found"; exit 1; }
[ -d /opt/samba-admin ] && { rm -rf /opt/samba-admin.bak; cp -a /opt/samba-admin /opt/samba-admin.bak; }
apt-get install -y python3-flask quota rsync sudo
id sambaadmin >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin sambaadmin
install -d -m 755 /opt/samba-admin /opt/samba-admin/templates
install -m 755 ctl.py /opt/samba-admin/
install -m 644 app.py /opt/samba-admin/
install -m 644 templates/page.html /opt/samba-admin/templates/
[ -f /etc/samba-admin.json ] || printf '{"share":"SambaShare","quota_fs":"/","file_user":"%s","accounts":{}}\n' "$1" > /etc/samba-admin.json
chown root:sambaadmin /etc/samba-admin.json; chmod 640 /etc/samba-admin.json
echo 'sambaadmin ALL=(root) NOPASSWD: /opt/samba-admin/ctl.py' > /etc/sudoers.d/samba-admin
chmod 440 /etc/sudoers.d/samba-admin; visudo -cf /etc/sudoers.d/samba-admin
cat > /etc/systemd/system/samba-admin.service <<UNIT
[Unit]
Description=Samba admin dashboard
After=network.target
[Service]
User=sambaadmin
ExecStart=/usr/bin/python3 /opt/samba-admin/app.py
Restart=on-failure
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now smbd samba-admin >/dev/null 2>&1; systemctl restart samba-admin

# Advanced Samba Server

### Network Services & System Administration Project

## Project Overview
A centralized Samba file server implemented on Ubuntu Linux with five advanced network administration features.

## Features

### 1. User-Based Access Control
- Multiple Samba user accounts.
- Authentication-based access.
- Read/write and read-only permissions.

### 2. Automatic Backup System
- Bash backup script using rsync.
- Timestamp-based backup directories.
- Daily automated backups using Cron.
- Backup restoration testing.

### 3. Storage Quota Management
- User-based disk quotas.
- 500 MB soft limit.
- 600 MB hard limit.
- Quota usage monitoring.

### 4. File Activity Monitoring
- Samba VFS Full Audit.
- Username and client IP logging.
- File access monitoring.
- rsyslog-based audit logs.

### 5. IP-Based Access Restriction
- Samba hosts allow and deny rules.
- Authorized client IP restriction.
- UFW firewall.
- TCP port 445 protection.

## Technologies
- Ubuntu Linux
- Samba
- Bash
- rsync
- Cron
- Linux Disk Quota
- Samba VFS Full Audit
- rsyslog
- UFW
- Git and GitHub

## Testing
- User authentication and permission testing.
- Backup and restore verification.
- Disk quota verification.
- Audit log verification.
- Windows client connection testing.
- IP restriction and firewall testing.

## Limitations
- Backups are stored on the same virtual disk.
- Quotas apply to the root filesystem.
- Client IP changes require access-rule updates.

## Project Purpose
Academic project for Network Services & System Administration.

## License
For academic and educational purposes.

## Web dashboard and CLI
Flask (unprivileged `sambaadmin` user) calls `ctl.py` through one sudoers rule. The terminal uses the same `ctl.py`.

    sudo ./install.sh YOUR_SAMBA_USER
    sudo /opt/samba-admin/ctl.py web-account admin        # add "viewer" for read-only
    sudo systemctl enable --now samba-admin               # stop: sudo systemctl stop samba-admin

Open http://127.0.0.1:5000 on the server. From another PC, use `ssh -L 5000:127.0.0.1:5000 you@server`.
Do not bind to the LAN without HTTPS.

CLI (`sudo /opt/samba-admin/ctl.py ...`): status, users, user-add U, user-password U, user-enable U,
user-disable U, user-delete U, access U rw|ro|none, ls, mkdir P, rm P, backup, backups,
quota, quota-set U SOFT_MB HARD_MB, audit, start, stop, restart, validate.
Existing commands (smbpasswd, the backup script, cron) work as before.

Tests: `python3 -m unittest discover tests`. Troubleshooting: `journalctl -u samba-admin`.

### Dashboard limitations
- No schedule editor (your cron job is unchanged) or charts.
- GUI file actions use the configured `file_user` and do not appear in the Samba audit log.
- Files up to 100 MB. Not yet tested on a live Samba server.

### Restore, IP rules, upgrade and recovery
- `restore TIMESTAMP` makes a safety backup, then copies the snapshot over the share. Newer files are kept.
- `ip-add`, `ip-remove`, `ip-block`, `ip-unblock` change the share's `hosts allow` and UFW port 445 only.
- Upgrade: rerun `sudo ./install.sh USER`, then `sudo systemctl restart samba-admin`. Remove: `sudo ./uninstall.sh`.
- Roll back Samba settings: copy a `/etc/samba/smb.conf.before-*` file back, run `testparm`, restart `smbd`.

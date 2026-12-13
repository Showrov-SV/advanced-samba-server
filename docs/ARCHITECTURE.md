# Architecture

```
 Windows 11 (browser + File Explorer)
        |  http :5000                |  SMB :445
        v                            v
 +--------------+   sudo -n    +------------------+      +---------+
 | Flask (user  | -----------> | sambactl.sh      | ---> | Samba   |
 | sambaweb)    |   (1 rule)   | (root, validated)|      | smbd    |
 +------+-------+              +---+---------+----+      +----+----+
        |                          |         |                |
   SQLite (dashboard.db)     state files   backups      full_audit (syslog local5)
   accounts, activity,       /etc/advance- /var/backups        |
   admin_log                 samba/*       /advance-samba      v
        ^                                                  rsyslog -> audit.log
        +---------- audit_parser.py (reads audit.log) <-------+
```

## Components
| Part | Path | Responsibility |
|---|---|---|
| Web app | `backend/app.py` | Routes, sessions, CSRF, role checks, JSON API |
| Validation | `backend/validators.py` | Strict regex/ipaddress checks for every input |
| Helper wrapper | `backend/ctl.py` | Fixed command allow-list, `sudo -n`, argv list, stdin for passwords |
| Privileged helper | `scripts/sambactl.sh` | Users, shares, IP rules, backups, cron, quotas, config generation |
| Frontend | `backend/templates/`, `static/` | Bootstrap layout, Chart.js charts, `app.js` helpers (HTML-escaping) |
| Monitoring | `monitoring/audit_parser.py` | Incremental parse of the audit log (handles rotation, dedupe) |
| Logging config | `samba/30-advance-samba.conf` | rsyslog rule sending `local5` to `audit.log` |

## Source of truth
* **Samba/system state** lives in `/etc/advance-samba/` (`shares/*.share`, `ips`, `quotas`, `schedule`)
  and the Samba password database. `smb.conf` is *generated* from it (`sambactl.sh regen`).
* **Dashboard state** (login accounts, roles, activity rows, admin action log) lives in SQLite.
* **Backups** are files; their history is `/var/log/advance-samba/backup.log`, written by the helper, so
  cron-started backups appear in the dashboard too.

## Permission model
Each share is `root:sambausers` mode `2770`. Samba enforces who may enter (`valid users`) and who may
write (`write list`); `force group = sambausers` lets any permitted user work on the files; new files are
`0660`. Only users in the `sambausers` group are ever touched by the helper, so real Linux accounts
(e.g. your own login) cannot be modified or deleted from the dashboard.

## Request flow example (read-only access for bob)
1. Browser POST `/api/shares/projects/perm` with CSRF header.
2. Flask validates share/user/mode, calls `sudo -n /opt/advance-samba/sambactl.sh share-perm projects bob ro`.
3. Helper re-validates, updates `projects.share`, regenerates config, runs `testparm`, backs up old
   `smb.conf`, installs the new one, reloads Samba.
4. Dashboard refreshes and shows the new permission.

## Network
VirtualBox Adapter 1 NAT (internet) + Adapter 2 Host-only (Windows 192.168.56.1 <-> Ubuntu 192.168.56.x).
Windows -> Ubuntu: `\\UBUNTU_IP\share`. Ubuntu -> Windows: `mount.cifs` via `scripts/mount_windows_share.sh`
or `smbclient`.

## Deployment
`sudo bash scripts/install.sh` copies the project to `/opt/advance-samba` (root-owned), creates the
`sambaweb` system user, a sudoers rule for the one helper script, an rsyslog rule, a generated `smb.conf`
(original backed up) and the `advance-samba-dashboard` systemd service (data in `/var/lib/advance-samba`).
First visit to the dashboard shows `/setup`, which creates the Samba user, the dashboard admin (same
password) and the default `shared` folder.

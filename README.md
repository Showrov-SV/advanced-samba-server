# Advance Samba Project

A beginner-friendly Samba file server for Ubuntu (VirtualBox) with a web dashboard, shared with a
Windows 11 host. Stack: Samba, Python Flask, Bash, HTML/CSS/JS + Bootstrap, SQLite. No Docker, no
paid services, no internet needed at runtime (Bootstrap and Chart.js are bundled).

## Features
| Feature | What it does | How |
|---|---|---|
| User-based access control | Add / delete / disable Samba users, per-folder **none / read-only / read-write**, admin and user dashboard roles | `smbpasswd`, `valid users` + `write list` |
| Automatic backup | Manual and cron-scheduled `.tar.gz` backups, history, restore | `tar`, `/etc/cron.d` |
| Storage quota | Per-user limits, used/remaining, 80 % and 100 % warnings; kernel enforcement when filesystem quotas are enabled | `find` usage + `setquota` |
| File activity monitoring | user, IP, folder, action, file, time; search and filters | Samba `full_audit` -> rsyslog -> SQLite |
| IP access restriction | Allow / block IPs and CIDR ranges, shown in the dashboard | Samba `hosts allow/deny` + UFW (if active) |

## Quick start
```bash
cd ~/Desktop/advance-samba-project
sudo bash scripts/install.sh          # installs everything, starts the dashboard, self-checks
# then open http://localhost:5000 in a browser and create your account on the setup page
```
Windows reaches the ready-made share at `\\UBUNTU_IP\shared` using the same username/password.
Full steps (VirtualBox network, copying the zip into Ubuntu, Windows 11): **[RUN_GUIDE.txt](RUN_GUIDE.txt)**.
Recommended VirtualBox setup: Adapter 1 = NAT, Adapter 2 = Host-only.

## Project layout
```
backend/      Flask app (app.py), validators, helper wrapper, DB, templates/, static/
scripts/      sambactl.sh (privileged helper), install.sh, diagnose.sh, send_to_share.sh,
              reset_password.sh, reset_login.sh, uninstall.sh, mount_windows_share.sh, enable_ufw.sh
samba/        rsyslog config for the audit log
monitoring/   audit_parser.py (Samba audit log -> SQLite)
docs/         ARCHITECTURE.md, TESTING_CHECKLIST.md
RUN_GUIDE.txt README.md
```

## Security design (short)
* The dashboard runs as a restricted system user (`sambaweb`) in a systemd service. All privileged work goes
  through **one root-owned script** (`/opt/advance-samba/scripts/sambactl.sh`) allowed by a single sudoers rule. Arguments are validated twice
  (Python and Bash); there is no `shell=True`, no `eval`, no free-form command input.
* Passwords travel on stdin only, are never logged, and dashboard passwords are stored hashed.
* Login throttling, CSRF tokens on every write request, HttpOnly/SameSite cookies, CSP headers.
* `smb.conf` is regenerated from state files, checked with `testparm`, and the previous file is
  always backed up before replacement.

## Honest limitations
* Quotas are **monitored, not enforced**, unless you enable Linux filesystem quotas (RUN_GUIDE Part 11).
* Samba cannot distinguish "create" from "modify": both appear as **write**. "read" can include
  Explorer previews.
* IP rules are Samba-level; UFW rules are added only if UFW is already active.
* The dashboard uses plain HTTP; use it only on the host-only/LAN network.
* See `docs/TESTING_CHECKLIST.md` for exactly what was verified and what you must verify yourself.

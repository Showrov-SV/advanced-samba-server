# Testing checklist

Legend: **V** = verified automatically during development (real Samba 4.19 + real Flask server in an
Ubuntu 24.04 sandbox, driven by scripts). **YOU** = must be checked on your VirtualBox/Windows setup;
it could not be tested where this was built. Tick the boxes as you go.

## A. Verified during development (V)
- [x] Helper rejects bad usernames, share names, IPs, comments, backup names, quota values (shell metacharacters, `../`, wildcards)
- [x] `smb.conf` generated, checked by `testparm`, previous copy backed up
- [x] User create / disable / enable / password change / delete (real `smbpasswd`/`pdbedit`)
- [x] Wrong password rejected; disabled user cannot log in to the dashboard
- [x] Per-folder permissions: read/write user can upload; read-only user is **denied** upload but can download (real `smbclient`)
- [x] Upload / download / mkdir / rename / delete over SMB
- [x] Audit log: events written by Samba, parsed, shown with user/IP/folder/action/file; filters and injection-safe search
- [x] Backup run, list, history, restore (owner/permissions preserved), path-traversal restore refused, retention
- [x] Cron file written for hourly/daily/weekly/off (content inspected)
- [x] Quota: limit stored, usage computed from real file ownership, warning/danger levels
- [x] IP rules: block, unblock, allow-list excludes outsiders, allow-list includes allowed client (real connections from 127.0.0.2); CIDR add/remove
- [x] Least privilege: web user can run only the helper via sudo, cannot edit it, cannot run other commands
- [x] Fresh-system install with `scripts/install.sh` (systemd emulated in the sandbox), self-check passes
- [x] First run: `/setup` appears, input errors are explained, account + Samba user + `shared` folder created, same password works in dashboard and over SMB
- [x] Wrong password / unknown user give clear messages; username is case- and space-insensitive
- [x] `reset_password.sh`, `reset_login.sh` (setup can be re-run, files kept), `diagnose.sh`, `send_to_share.sh`
- [x] Dashboard: login, logout, lockout, CSRF required, role separation, security headers, passwords never in logs or DB
- [x] All 8 pages load real data in a DOM engine with no JS errors; buttons for users, folders, permissions, IPs, backups, restore, quotas perform the real operation

## B. You must verify (YOU)
### Setup
- [ ] `sudo bash scripts/install.sh` ends with INSTALLED SUCCESSFULLY and all [ OK ] (real systemd was not available in the sandbox, so the service unit was never run by systemd)
- [ ] Dashboard is reachable again after rebooting Ubuntu (auto-start)
- [ ] `systemctl is-active smbd` prints `active`; `systemctl is-active rsyslog` prints `active`
- [ ] Setup page appears at `http://localhost:5000` and account creation works
### VirtualBox / Windows
- [ ] Adapter 2 Host-only gives Ubuntu a 192.168.56.x address
- [ ] `ping UBUNTU_IP` from Windows succeeds; `Test-NetConnection UBUNTU_IP -Port 445` is True
- [ ] Dashboard opens from Windows at `http://UBUNTU_IP:5000`
- [ ] `\\UBUNTU_IP\SHARE` opens in File Explorer with a Samba user's credentials
- [ ] Windows -> Ubuntu upload visible in `/srv/samba/SHARE`
- [ ] Ubuntu -> Windows: file placed in the share appears in Explorer
- [ ] Read-only user gets "permission" error when saving from Windows
- [ ] Ubuntu mounts a Windows share (`scripts/mount_windows_share.sh`) and copies a file to it
### Features from Windows
- [ ] Disabled user cannot connect; enabled user can
- [ ] File Activity shows Windows uploads/renames/deletes with your Windows IP
- [ ] Block rule for the Windows host IP refuses Samba access; removing it restores access
- [ ] Scheduled backup actually fires (set hourly, check Backups history after the hour, or `/var/log/advance-samba/cron.log`)
- [ ] Quota page shows warning/over-limit after copying a large file
### Optional
- [ ] UFW: `bash scripts/enable_ufw.sh`, then IP rules also appear in `sudo ufw status` (not tested anywhere)
- [ ] Filesystem quotas (RUN_GUIDE Part 11): Quotas page says "enforced" and an over-limit upload is refused (not tested anywhere)
- [ ] Dashboard layout looks right on your screen and on a narrow window (visual appearance not checked by eye)

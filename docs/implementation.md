# Implementation Guide

## 1. User-Based Access Control
- Samba user authentication using smbpasswd.
- Share access controlled through valid users.
- Read/write and read-only permissions.
- Linux ACL-based file permissions.

## 2. Automatic Backup System
- Bash script with rsync.
- Timestamp-based backup directories.
- Daily automated backup using Cron.
- Backup restoration verification.
- Script: scripts/samba-backup.sh

## 3. Storage Quota Management
- User-based disk quota configuration.
- Soft limit: 500 MB.
- Hard limit: 600 MB.
- Verified using repquota and quota commands.
- Quotas apply to the root filesystem.

## 4. File Activity Monitoring
- Samba VFS Full Audit module.
- Username and client IP logging.
- File access operation monitoring.
- rsyslog stores audit records.
- Log: /var/log/samba/audit.log

## 5. IP-Based Access Restriction
- Samba hosts allow and hosts deny.
- Authorized client IP: 192.168.0.102
- Samba server IP: 192.168.0.101
- UFW firewall enabled.
- TCP port 445 restricted to authorized clients.

## Testing
- User authentication tested.
- Read/write permissions verified.
- Backup and restore tested.
- Quota usage verified.
- Audit logging tested.
- Windows client access verified.
- Firewall access tested.

## Limitations
- Backups use the same virtual disk.
- Quotas apply to the root filesystem.
- Client IP changes require rule updates.

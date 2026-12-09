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

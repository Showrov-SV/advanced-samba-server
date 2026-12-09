# Testing and Verification Report

## 1. User-Based Access Control
- Rahim login: Successful.
- Rahim file upload/download: Successful.
- Karim read access: Successful.
- Karim write attempt: Access denied.

## 2. Automatic Backup System
- Manual backup execution: Successful.
- Timestamp-based backup creation: Verified.
- Cron daily schedule: Configured.
- Backup restoration: Successful.
- File comparison using diff: No differences found.

## 3. Storage Quota Management
- User quota: Enabled.
- Soft limit: 500 MB.
- Hard limit: 600 MB.
- Rahim quota usage after upload: Verified.
- 1 MB test file upload: Successful.

## 4. File Activity Monitoring
- VFS Full Audit module: Loaded.
- Rsyslog routing: Successful.
- Username and client IP logging: Verified.
- File open activity: Recorded.
- File download: Successful.

## 5. IP-Based Access Restriction
- Samba server: 192.168.0.101.
- Authorized Windows client: 192.168.0.102.
- Samba host restriction: Configured.
- UFW firewall: Active.
- Incoming default policy: Deny.
- TCP port 445: Allowed for authorized client.
- Windows share access after firewall activation: Successful.

## Overall Result

All five project features were implemented and their core functionality was tested successfully.

## Known Limitations
- Backup storage is on the same virtual disk.
- User quotas apply to the root filesystem.
- Hard quota enforcement was not stress-tested.
- Only the authorized Windows client was tested.

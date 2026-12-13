#!/usr/bin/env bash
# =============================================================================
# sambactl.sh - the ONLY privileged component of the Advance Samba Project.
#
# The Flask dashboard runs as a normal user and calls this script through
# `sudo -n`. The sudoers rule allows ONLY this file. Every argument is
# validated here; nothing is ever passed to a shell for evaluation (no eval).
# Passwords are read from STDIN only (never from arguments, never logged).
#
# Usage: sudo sambactl.sh <command> [args]     (run without args for help)
# =============================================================================
set -uo pipefail
umask 022
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export LC_ALL=C

BASE=/srv/samba                      # all shared folders live here
ETC=/etc/advance-samba               # our state files (no secrets)
SHARES_DIR=$ETC/shares
IPS_FILE=$ETC/ips
QUOTA_FILE=$ETC/quotas
SCHED_FILE=$ETC/schedule
CONF_BACKUPS=$ETC/conf-backups
SMB_CONF=/etc/samba/smb.conf
BACKUP_DIR=/var/backups/advance-samba
LOG_DIR=/var/log/advance-samba
BACKUP_LOG=$LOG_DIR/backup.log
CRON_FILE=/etc/cron.d/advance-samba
GROUP=sambausers
KEEP_BACKUPS=10
SCRIPT_PATH=$(readlink -f "$0")

die()  { echo "ERROR: $*" >&2; exit 1; }
need_root() { [ "$(id -u)" -eq 0 ] || die "this command must run as root (use sudo)"; }

# ---------- validators ----------
valid_user()  { [[ ${1:-} =~ ^[a-z_][a-z0-9_-]{1,30}$ ]]; }
valid_share() {
  [[ ${1:-} =~ ^[a-z0-9][a-z0-9_-]{0,31}$ ]] || return 1
  case $1 in global|homes|printers|ipc|print) return 1;; esac
}
valid_comment() { [[ ${1:-} =~ ^[A-Za-z0-9\ .,_-]{0,80}$ ]]; }
valid_ip() {
  # IPv4 address or IPv4/CIDR, validated by Python's ipaddress module (argv only).
  [ -n "${1:-}" ] && python3 -c '
import ipaddress, sys
v = sys.argv[1]
if "/" not in v and "*" in v: sys.exit(1)
ipaddress.IPv4Network(v, strict=False)
if len(v) > 18: sys.exit(1)
' "$1" 2>/dev/null
}
valid_backup_file() { [[ ${1:-} =~ ^[a-z0-9][a-z0-9_-]*_[0-9]{8}-[0-9]{6}\.tar\.gz$ ]]; }

managed_user() {   # user exists AND belongs to our group
  valid_user "${1:-}" || return 1
  getent group "$GROUP" | cut -d: -f4 | tr ',' '\n' | grep -qx -- "$1"
}
share_exists() { valid_share "${1:-}" && [ -f "$SHARES_DIR/$1.share" ]; }

ensure_dirs() {
  mkdir -p "$SHARES_DIR" "$CONF_BACKUPS" "$BACKUP_DIR" "$LOG_DIR" "$BASE"
  chmod 755 "$ETC" "$LOG_DIR"; chmod 700 "$BACKUP_DIR"
  # rsyslog runs as user 'syslog' and must be able to create audit.log here
  id syslog >/dev/null 2>&1 && chown syslog:adm "$LOG_DIR"
  touch "$IPS_FILE" "$QUOTA_FILE" "$BACKUP_LOG"; chmod 644 "$IPS_FILE" "$QUOTA_FILE" "$BACKUP_LOG"
  getent group "$GROUP" >/dev/null || groupadd "$GROUP"
}

reload_samba() {
  if command -v systemctl >/dev/null && systemctl is-active --quiet smbd 2>/dev/null; then
    systemctl reload smbd 2>/dev/null || systemctl restart smbd
  else
    smbcontrol smbd reload-config 2>/dev/null || true
  fi
}

# =============================================================================
# smb.conf generation  (state files -> smb.conf). The old file is ALWAYS backed
# up and the new one is validated with testparm BEFORE it is installed.
# =============================================================================
cmd_regen() {
  need_root; ensure_dirs
  local tmp; tmp=$(mktemp /tmp/advance-samba.XXXXXX) || die "mktemp failed"
  {
    echo "# Managed by Advance Samba Project - edit via the dashboard or sambactl.sh."
    echo "# Original configs are saved in $CONF_BACKUPS"
    echo "[global]"
    echo "   workgroup = WORKGROUP"
    echo "   server string = Advance Samba Server"
    echo "   server role = standalone server"
    echo "   security = user"
    echo "   map to guest = never"
    echo "   passdb backend = tdbsam"
    echo "   server min protocol = SMB2"
    echo "   log file = /var/log/samba/log.%m"
    echo "   max log size = 1000"
    echo "   logging = file"
    echo "   load printers = no"
    echo "   printing = bsd"
    echo "   printcap name = /dev/null"
    echo "   disable spoolss = yes"
    # ---- IP restrictions ----
    local allows blocks
    allows=$(awk -F'\t' '$1=="allow"{printf "%s ", $2}' "$IPS_FILE")
    blocks=$(awk -F'\t' '$1=="block"{printf "%s ", $2}' "$IPS_FILE")
    if [ -n "$allows" ]; then
      if [ -n "$blocks" ]; then
        echo "   hosts allow = 127.0.0.1 ${allows}EXCEPT ${blocks% }"
      else
        echo "   hosts allow = 127.0.0.1 ${allows% }"
      fi
      echo "   hosts deny = ALL"
    elif [ -n "$blocks" ]; then
      echo "   hosts deny = ${blocks% }"
    fi
    # ---- file activity auditing (syslog facility local5 -> rsyslog -> audit.log) ----
    echo "   vfs objects = full_audit"
    echo "   full_audit:prefix = %u|%I|%S"
    echo "   full_audit:success = openat renameat unlinkat mkdirat"
    echo "   full_audit:failure = none"
    echo "   full_audit:facility = local5"
    echo "   full_audit:priority = NOTICE"
    # ---- shares ----
    local f name comment rw ro u m
    for f in "$SHARES_DIR"/*.share; do
      [ -e "$f" ] || continue
      name=$(basename "$f" .share)
      comment=$(awk -F'\t' '$1=="COMMENT"{print $2}' "$f")
      rw=""; ro=""
      while IFS=$'\t' read -r tag u m; do
        [ "$tag" = "PERM" ] || continue
        managed_user "$u" || continue
        [ "$m" = "rw" ] && rw+="$u "
        [ "$m" = "ro" ] && ro+="$u "
      done < "$f"
      echo
      echo "[$name]"
      echo "   path = $BASE/$name"
      echo "   comment = $comment"
      echo "   browseable = yes"
      echo "   read only = yes"
      if [ -z "$rw$ro" ]; then
        echo "   valid users = __nobody__"
      else
        echo "   valid users = ${rw}${ro%% }"
        [ -n "$rw" ] && echo "   write list = ${rw% }"
      fi
      echo "   force group = $GROUP"
      echo "   create mask = 0660"
      echo "   directory mask = 2770"
    done
  } > "$tmp"

  if ! out=$(testparm -s "$tmp" 2>&1 >/dev/null); then
    echo "$out" >&2; rm -f "$tmp"; die "generated config failed testparm; NOT installed"
  fi
  if [ -f "$SMB_CONF" ]; then
    cp -p "$SMB_CONF" "$CONF_BACKUPS/smb.conf.$(date +%Y%m%d-%H%M%S)" || die "cannot back up smb.conf"
    ls -1t "$CONF_BACKUPS"/smb.conf.* 2>/dev/null | tail -n +31 | xargs -r rm -f
  fi
  install -m 644 "$tmp" "$SMB_CONF" || die "cannot install smb.conf"
  rm -f "$tmp"
  reload_samba
  echo "OK: smb.conf regenerated, validated and reloaded"
}

# =============================================================================
# Users
# =============================================================================
read_password() {   # reads ONE line from stdin into $PW
  IFS= read -r PW || true
  [ ${#PW} -ge 8 ]   || die "password must be at least 8 characters"
  [ ${#PW} -le 128 ] || die "password too long"
}

cmd_user_add() {
  need_root; ensure_dirs
  local u=${1:-}; valid_user "$u" || die "invalid username (a-z, 0-9, _ -, 2-31 chars, start with a letter)"
  case $u in root|nobody|daemon|admin|administrator|guest) die "reserved username";; esac
  if id "$u" >/dev/null 2>&1; then die "a Linux account named '$u' already exists - choose another name"; fi
  read_password
  useradd -M -s /usr/sbin/nologin -G "$GROUP" "$u" || die "useradd failed"
  if ! printf '%s\n%s\n' "$PW" "$PW" | smbpasswd -a -s "$u" >/dev/null 2>&1; then
    userdel "$u" 2>/dev/null; die "could not create Samba password entry"
  fi
  echo "OK: user '$u' created"
}
cmd_user_passwd() {
  need_root; local u=${1:-}; managed_user "$u" || die "unknown or unmanaged user"
  read_password
  printf '%s\n%s\n' "$PW" "$PW" | smbpasswd -s "$u" >/dev/null 2>&1 || die "password change failed"
  echo "OK: password updated for '$u'"
}
cmd_user_disable() { need_root; managed_user "${1:-}" || die "unknown or unmanaged user"; smbpasswd -d "$1" >/dev/null 2>&1 || die "disable failed"; echo "OK: '$1' disabled"; }
cmd_user_enable()  { need_root; managed_user "${1:-}" || die "unknown or unmanaged user"; smbpasswd -e "$1" >/dev/null 2>&1 || die "enable failed"; echo "OK: '$1' enabled"; }
cmd_user_delete() {
  need_root; local u=${1:-}; managed_user "$u" || die "unknown or unmanaged user"
  pdbedit -x -u "$u" >/dev/null 2>&1
  userdel "$u" 2>/dev/null || die "userdel failed"
  local f; for f in "$SHARES_DIR"/*.share; do [ -e "$f" ] && sed -i "/^PERM\t$u\t/d" "$f"; done
  sed -i "/^$u\t/d" "$QUOTA_FILE" 2>/dev/null
  cmd_regen >/dev/null
  echo "OK: user '$u' deleted (their files keep a numeric owner id)"
}
cmd_user_list() {   # name <TAB> active|disabled
  ensure_dirs
  local members u flags
  members=$(getent group "$GROUP" | cut -d: -f4 | tr ',' '\n')
  for u in $members; do
    flags=$(pdbedit -L -v -u "$u" 2>/dev/null | awk -F: '/Account Flags/{print $2}')
    if [ -z "$flags" ]; then printf '%s\tno-samba-entry\n' "$u"
    elif [[ $flags == *D* ]]; then printf '%s\tdisabled\n' "$u"
    else printf '%s\tactive\n' "$u"; fi
  done
}

# =============================================================================
# Shares
# =============================================================================
cmd_share_add() {
  need_root; ensure_dirs
  local n=${1:-} c=${2:-Shared folder}
  valid_share "$n" || die "invalid share name (a-z, 0-9, _ -, max 32 chars)"
  valid_comment "$c" || die "invalid comment (letters, digits, space . , _ - only)"
  [ -f "$SHARES_DIR/$n.share" ] && die "share '$n' already exists"
  [ -e "$BASE/$n" ] && [ ! -d "$BASE/$n" ] && die "$BASE/$n exists and is not a directory"
  mkdir -p "$BASE/$n" || die "cannot create folder"
  chown root:"$GROUP" "$BASE/$n"; chmod 2770 "$BASE/$n"
  printf 'COMMENT\t%s\n' "$c" > "$SHARES_DIR/$n.share"
  cmd_regen >/dev/null || { rm -f "$SHARES_DIR/$n.share"; die "config failed; share not created"; }
  echo "OK: share '$n' created at $BASE/$n"
}
cmd_share_delete() {   # removes the share definition ONLY; data stays on disk
  need_root; local n=${1:-}; share_exists "$n" || die "unknown share"
  rm -f "$SHARES_DIR/$n.share"; cmd_regen >/dev/null
  echo "OK: share '$n' removed from Samba (files remain in $BASE/$n)"
}
cmd_share_perm() {   # share user none|ro|rw
  need_root; local n=${1:-} u=${2:-} m=${3:-}
  share_exists "$n" || die "unknown share"
  managed_user "$u" || die "unknown or unmanaged user"
  case $m in none|ro|rw) ;; *) die "mode must be none, ro or rw";; esac
  local f=$SHARES_DIR/$n.share
  sed -i "/^PERM\t$u\t/d" "$f"
  [ "$m" = none ] || printf 'PERM\t%s\t%s\n' "$u" "$m" >> "$f"
  cmd_regen >/dev/null
  echo "OK: $u -> $n = $m"
}
cmd_share_list() {   # name  path  comment  user:mode,user:mode
  ensure_dirs; local f n c p
  for f in "$SHARES_DIR"/*.share; do
    [ -e "$f" ] || continue
    n=$(basename "$f" .share)
    c=$(awk -F'\t' '$1=="COMMENT"{print $2}' "$f")
    p=$(awk -F'\t' '$1=="PERM"{printf "%s%s:%s", s, $2, $3; s=","}' "$f")
    printf '%s\t%s\t%s\t%s\n' "$n" "$BASE/$n" "$c" "$p"
  done
}

# =============================================================================
# IP access restriction (Samba hosts allow/deny + UFW when active)
# =============================================================================
ips_drop() {   # ips_drop type value : delimiter-safe removal (values may contain "/")
  local tmp; tmp=$(mktemp); grep -vxF -- "$1	$2" "$IPS_FILE" > "$tmp"; cat "$tmp" > "$IPS_FILE"; rm -f "$tmp"
}
ufw_active() { command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q '^Status: active'; }
ufw_apply() {   # add|del  allow|block  ip
  ufw_active || { echo "ufw: inactive (Samba-level rule only)"; return 0; }
  local op=$1 type=$2 ip=$3 rule
  if [ "$type" = allow ]; then rule=(allow from "$ip" to any port 139,445 proto tcp)
  else rule=(deny from "$ip" to any port 139,445 proto tcp); fi
  if [ "$op" = add ]; then
    if [ "$type" = block ]; then ufw insert 1 "${rule[@]}" >/dev/null 2>&1 || echo "ufw: rule failed"
    else ufw "${rule[@]}" >/dev/null 2>&1 || echo "ufw: rule failed"; fi
    echo "ufw: $type rule added"
  else
    ufw delete "${rule[@]}" >/dev/null 2>&1; echo "ufw: $type rule removed"
  fi
}
cmd_ip_add() {   # allow|block  ip-or-cidr
  need_root; ensure_dirs; local t=${1:-} v=${2:-}
  case $t in allow|block) ;; *) die "type must be allow or block";; esac
  valid_ip "$v" || die "invalid IPv4 address or CIDR (example: 192.168.56.1 or 192.168.56.0/24)"
  case $v in 127.*) die "refusing to touch localhost";; esac
  grep -qxF -- "$t	$v" "$IPS_FILE" && die "rule already exists"
  # an IP can only be in one list
  local other; [ "$t" = allow ] && other=block || other=allow
  if grep -qxF -- "$other	$v" "$IPS_FILE"; then
    ips_drop "$other" "$v"; ufw_apply del "$other" "$v" >/dev/null
  fi
  printf '%s\t%s\n' "$t" "$v" >> "$IPS_FILE"
  cmd_regen >/dev/null || { ips_drop "$t" "$v"; die "config failed; rule rolled back"; }
  echo "OK: $t $v"; ufw_apply add "$t" "$v"
}
cmd_ip_remove() {
  need_root; local v=${1:-}; valid_ip "$v" || die "invalid IP"
  local t found=0
  for t in allow block; do
    if grep -qxF -- "$t	$v" "$IPS_FILE"; then ips_drop "$t" "$v"; ufw_apply del "$t" "$v"; found=1; fi
  done
  [ $found -eq 1 ] || die "no such rule"
  cmd_regen >/dev/null; echo "OK: removed $v"
}
cmd_ip_list() { ensure_dirs; cat "$IPS_FILE"; }
cmd_ufw_status() { ufw_active && echo active || echo inactive; }

# =============================================================================
# Backups
# =============================================================================
blog() { printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$(date '+%F %T')" "$1" "$2" "$3" "$4" "$5" >> "$BACKUP_LOG"; }

backup_one() {
  local n=$1 ts file size
  ts=$(date +%Y%m%d-%H%M%S); file="${n}_${ts}.tar.gz"
  if [ ! -d "$BASE/$n" ]; then blog FAIL "$n" - 0 "folder missing"; echo "FAIL: $n folder missing"; return 1; fi
  if tar -czf "$BACKUP_DIR/$file.part" -C "$BASE" "$n" 2>/tmp/advance-samba-tar.err; then
    mv "$BACKUP_DIR/$file.part" "$BACKUP_DIR/$file"; chmod 600 "$BACKUP_DIR/$file"
    size=$(stat -c %s "$BACKUP_DIR/$file")
    blog OK "$n" "$file" "$size" "backup created"
    ls -1t "$BACKUP_DIR/${n}"_*.tar.gz 2>/dev/null | tail -n +$((KEEP_BACKUPS+1)) | xargs -r rm -f
    echo "OK: $file ($size bytes)"
  else
    rm -f "$BACKUP_DIR/$file.part"; blog FAIL "$n" - 0 "tar failed"; echo "FAIL: $n tar error"; return 1
  fi
}
cmd_backup_run() {   # <share>|all
  need_root; ensure_dirs; local t=${1:-} rc=0 f n
  if [ "$t" = all ]; then
    for f in "$SHARES_DIR"/*.share; do [ -e "$f" ] || continue; backup_one "$(basename "$f" .share)" || rc=1; done
  else
    share_exists "$t" || die "unknown share"; backup_one "$t" || rc=1
  fi
  return $rc
}
cmd_backup_list() {   # file size mtime
  ensure_dirs; local f
  for f in "$BACKUP_DIR"/*.tar.gz; do [ -e "$f" ] && printf '%s\t%s\t%s\n' "$(basename "$f")" "$(stat -c %s "$f")" "$(stat -c '%y' "$f" | cut -d. -f1)"; done
}
cmd_backup_restore() {
  need_root; local f=${1:-}
  valid_backup_file "$f" || die "invalid backup file name"
  [ -f "$BACKUP_DIR/$f" ] || die "backup not found"
  local n=${f%_*}; share_exists "$n" || die "share '$n' no longer exists; recreate it first"
  # every member must live inside <share>/ - blocks path traversal
  if tar -tzf "$BACKUP_DIR/$f" 2>/dev/null | grep -qvE "^$n(/|\$)"; then die "archive contains unexpected paths; refusing"; fi
  if tar -tzf "$BACKUP_DIR/$f" 2>/dev/null | grep -qE '(^|/)\.\.(/|$)'; then die "archive contains '..' paths; refusing"; fi
  if tar -xzf "$BACKUP_DIR/$f" -C "$BASE"; then
    chown root:"$GROUP" "$BASE/$n"; chmod 2770 "$BASE/$n"
    blog RESTORE "$n" "$f" 0 "restored (existing files overwritten, newer extra files kept)"
    echo "OK: restored $f into $BASE/$n"
  else blog FAIL "$n" "$f" 0 "restore failed"; die "restore failed"; fi
}
cmd_backup_delete() {
  need_root; local f=${1:-}; valid_backup_file "$f" || die "invalid backup file name"
  [ -f "$BACKUP_DIR/$f" ] || die "backup not found"
  rm -f "$BACKUP_DIR/$f"; blog DELETE "${f%_*}" "$f" 0 "backup deleted"; echo "OK: deleted $f"
}
cmd_cron_set() {   # hourly|daily|weekly|off  [HH:MM]
  need_root; ensure_dirs; local freq=${1:-} t=${2:-02:00} H M
  case $freq in hourly|daily|weekly|off) ;; *) die "frequency must be hourly, daily, weekly or off";; esac
  [[ $t =~ ^([01][0-9]|2[0-3]):([0-5][0-9])$ ]] || die "time must be HH:MM (24h)"
  H=$((10#${t%:*})); M=$((10#${t#*:}))
  if [ "$freq" = off ]; then rm -f "$CRON_FILE"; printf 'off\t-\n' > "$SCHED_FILE"; echo "OK: schedule disabled"; return; fi
  local spec
  case $freq in hourly) spec="$M * * * *";; daily) spec="$M $H * * *";; weekly) spec="$M $H * * 0";; esac
  {
    echo "# Managed by Advance Samba Project"
    echo "SHELL=/bin/bash"; echo "PATH=/usr/sbin:/usr/bin:/sbin:/bin"
    echo "$spec root $SCRIPT_PATH backup-run all >> $LOG_DIR/cron.log 2>&1"
  } > "$CRON_FILE"; chmod 644 "$CRON_FILE"
  printf '%s\t%s\n' "$freq" "$t" > "$SCHED_FILE"
  echo "OK: backups scheduled ($freq at $t)"
}
cmd_cron_get() { [ -f "$SCHED_FILE" ] && cat "$SCHED_FILE" || printf 'off\t-\n'; }

# =============================================================================
# Quotas
# =============================================================================
fs_quota_on() {
  command -v setquota >/dev/null && command -v quotaon >/dev/null || return 1
  quotaon -pu "$BASE" 2>/dev/null | grep -q 'is on'
}
cmd_quota_set() {   # user limit_mb (0 = remove)
  need_root; ensure_dirs; local u=${1:-} mb=${2:-}
  managed_user "$u" || die "unknown or unmanaged user"
  [[ $mb =~ ^[0-9]{1,7}$ ]] || die "limit must be a whole number of MB (0 removes the limit)"
  sed -i "/^$u\t/d" "$QUOTA_FILE"
  local mode=soft mp
  if [ "$mb" -gt 0 ]; then
    if fs_quota_on; then
      mp=$(df --output=target "$BASE" | tail -n1)
      if setquota -u "$u" $((mb*1024*9/10)) $((mb*1024)) 0 0 "$mp" 2>/dev/null; then mode=fs; fi
    fi
    printf '%s\t%s\t%s\n' "$u" "$mb" "$mode" >> "$QUOTA_FILE"
    echo "OK: quota for $u = ${mb} MB (mode: $mode)"
  else
    fs_quota_on && setquota -u "$u" 0 0 0 0 "$(df --output=target "$BASE" | tail -n1)" 2>/dev/null
    echo "OK: quota removed for $u"
  fi
}
cmd_quota_report() {   # user used_bytes limit_mb mode
  ensure_dirs; local u used lim mode
  for u in $(getent group "$GROUP" | cut -d: -f4 | tr ',' '\n'); do
    used=$(find "$BASE" -xdev -type f -user "$u" -printf '%s\n' 2>/dev/null | awk '{s+=$1} END{print s+0}')
    lim=$(awk -F'\t' -v u="$u" '$1==u{print $2}' "$QUOTA_FILE")
    mode=$(awk -F'\t' -v u="$u" '$1==u{print $3}' "$QUOTA_FILE")
    printf '%s\t%s\t%s\t%s\n' "$u" "$used" "${lim:-0}" "${mode:-none}"
  done
  fs_quota_on && echo "#fs-quota:on" || echo "#fs-quota:off"
}

# =============================================================================
# Status / service
# =============================================================================
cmd_status() { smbstatus -j 2>/dev/null || echo '{}'; }
cmd_service() {   # restart|start|stop  (smbd+nmbd)
  need_root; case ${1:-} in restart|start|stop) ;; *) die "action must be restart, start or stop";; esac
  testparm -s "$SMB_CONF" >/dev/null 2>&1 || die "smb.conf is invalid; refusing to $1 Samba"
  systemctl "$1" smbd nmbd 2>&1 || die "systemctl $1 failed"
  echo "OK: samba $1"
}

# =============================================================================
usage() { cat <<EOF
sambactl.sh commands:
  regen | user-add U | user-passwd U | user-disable U | user-enable U | user-delete U | user-list
  share-add NAME [COMMENT] | share-delete NAME | share-perm NAME USER none|ro|rw | share-list
  ip-add allow|block IP | ip-remove IP | ip-list | ufw-status
  backup-run SHARE|all | backup-list | backup-restore FILE | backup-delete FILE | cron-set FREQ [HH:MM] | cron-get
  quota-set USER MB | quota-report | status | service restart|start|stop
(user-add / user-passwd read the password from STDIN)
EOF
}

c=${1:-}; shift || true
case $c in
  regen) cmd_regen;;                     user-add) cmd_user_add "$@";;
  user-passwd) cmd_user_passwd "$@";;    user-disable) cmd_user_disable "$@";;
  user-enable) cmd_user_enable "$@";;    user-delete) cmd_user_delete "$@";;
  user-list) cmd_user_list;;             share-add) cmd_share_add "$@";;
  share-delete) cmd_share_delete "$@";;  share-perm) cmd_share_perm "$@";;
  share-list) cmd_share_list;;           ip-add) cmd_ip_add "$@";;
  ip-remove) cmd_ip_remove "$@";;        ip-list) cmd_ip_list;;
  ufw-status) cmd_ufw_status;;           backup-run) cmd_backup_run "$@";;
  backup-list) cmd_backup_list;;         backup-restore) cmd_backup_restore "$@";;
  backup-delete) cmd_backup_delete "$@";; cron-set) cmd_cron_set "$@";;
  cron-get) cmd_cron_get;;               quota-set) cmd_quota_set "$@";;
  quota-report) cmd_quota_report;;       status) cmd_status;;
  service) cmd_service "$@";;
  *) usage; exit 2;;
esac

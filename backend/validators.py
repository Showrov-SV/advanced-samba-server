"""Input validation. Mirrors (and is stricter than or equal to) sambactl.sh."""
import re
import ipaddress

USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{1,30}$")
SHARE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
COMMENT_RE = re.compile(r"^[A-Za-z0-9 .,_-]{0,80}$")
BACKUP_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*_[0-9]{8}-[0-9]{6}\.tar\.gz$")
RESERVED_SHARES = {"global", "homes", "printers", "ipc", "print"}


def valid_user(v):    return isinstance(v, str) and bool(USER_RE.match(v))
def valid_share(v):   return isinstance(v, str) and bool(SHARE_RE.match(v)) and v not in RESERVED_SHARES
def valid_comment(v): return isinstance(v, str) and bool(COMMENT_RE.match(v))
def valid_backup(v):  return isinstance(v, str) and bool(BACKUP_RE.match(v))
def valid_role(v):    return v in ("admin", "user")
def valid_mode(v):    return v in ("none", "ro", "rw")


def valid_password(v):
    return isinstance(v, str) and 8 <= len(v) <= 128 and "\n" not in v and "\r" not in v


def valid_ip(v):
    if not isinstance(v, str) or len(v) > 18 or "*" in v:
        return False
    try:
        ipaddress.IPv4Network(v, strict=False)
        return True
    except ValueError:
        return False

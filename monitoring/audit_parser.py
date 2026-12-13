"""
File-activity monitoring for the Advance Samba Project.

Samba's `full_audit` VFS module writes one syslog line per file operation.
rsyslog stores them in /var/log/advance-samba/audit.log as:

    2026-12-11T14:39:35.953056+00:00  alice|192.168.56.1|docs|openat|ok|w|/srv/samba/docs/f1.txt

This module turns those lines into rows in the SQLite `activity` table.
Standard library only.

What Samba can and cannot tell us (kept honest on purpose):
  * "write"  = a file was opened for writing (covers create AND modify; Samba
               does not say which).
  * "read"   = a file was opened for reading. Windows Explorer also opens files
               to read metadata/thumbnails, so a few extra "read" rows are normal.
  * "mkdir", "delete" and "rename" are exact.
"""
import os
import re
import sqlite3
from datetime import datetime

BASE_DIR = "/srv/samba"
DEFAULT_LOG = "/var/log/advance-samba/audit.log"
DEDUPE_SECONDS = 3          # collapse bursts of identical events
_last_seen = {}             # (user, action, path) -> datetime

ACTIONS = ("read", "write", "mkdir", "delete", "rename")


def parse_line(line):
    """Return a dict for a useful audit line, or None to skip it."""
    line = line.rstrip("\n")
    parts = line.split(None, 1)
    if len(parts) != 2:
        return None
    ts_raw, rest = parts[0], parts[1].strip()
    if rest.startswith("message repeated"):
        return None
    f = rest.split("|")
    # user | ip | share | op | ok | ...
    if len(f) < 6 or f[4] != "ok":
        return None
    user, ip, share, op = f[0], f[1], f[2], f[3]
    try:
        ts = datetime.fromisoformat(ts_raw).astimezone().replace(tzinfo=None)
    except ValueError:
        return None
    root = f"{BASE_DIR}/{share}"

    def rel(p):
        if p == root or p == root + "/":
            return ""
        return p[len(root) + 1:] if p.startswith(root + "/") else p

    if op == "openat":
        mode = f[5]
        path = "|".join(f[6:])
        if rel(path) == "" or path.endswith("/"):   # directory listing noise
            return None
        if mode != "w" and os.path.isdir(path):         # folder opened, not a file
            return None
        action = "write" if mode == "w" else "read"
    elif op == "mkdirat":
        action, path = "mkdir", "|".join(f[5:])
    elif op == "unlinkat":
        action, path = "delete", "|".join(f[5:])
    elif op == "renameat":
        action = "rename"
        path = f"{rel(f[5])} -> {rel('|'.join(f[6:]))}"
        return {"ts": ts, "user": user, "ip": ip, "share": share,
                "action": action, "path": path}
    else:
        return None
    return {"ts": ts, "user": user, "ip": ip, "share": share,
            "action": action, "path": rel(path)}


def _is_duplicate(ev):
    key = (ev["user"], ev["action"], ev["path"])
    prev = _last_seen.get(key)
    _last_seen[key] = ev["ts"]
    if len(_last_seen) > 5000:
        _last_seen.clear()
    return prev is not None and 0 <= (ev["ts"] - prev).total_seconds() < DEDUPE_SECONDS


def ingest(conn, log_path=DEFAULT_LOG):
    """Read new lines since the last call. Returns number of rows inserted."""
    try:
        st = os.stat(log_path)
    except OSError:
        return 0
    row = conn.execute("SELECT v FROM meta WHERE k='audit_state'").fetchone()
    inode, offset = (0, 0)
    if row:
        m = re.match(r"(\d+):(\d+)", row[0])
        if m:
            inode, offset = int(m.group(1)), int(m.group(2))
    if st.st_ino != inode or st.st_size < offset:      # log rotated/truncated
        offset = 0
    if st.st_size == offset:
        return 0
    inserted = 0
    with open(log_path, "rb") as fh:
        fh.seek(offset)
        data = fh.read()
    # only consume complete lines
    end = data.rfind(b"\n")
    if end == -1:
        return 0
    chunk, consumed = data[: end + 1], end + 1
    rows = []
    for raw in chunk.decode("utf-8", "replace").splitlines():
        ev = parse_line(raw)
        if ev and not _is_duplicate(ev):
            rows.append((ev["ts"].strftime("%Y-%m-%d %H:%M:%S"), ev["user"], ev["ip"],
                         ev["share"], ev["action"], ev["path"]))
    if rows:
        conn.executemany(
            "INSERT INTO activity(ts,user,ip,share,action,path) VALUES (?,?,?,?,?,?)", rows)
        inserted = len(rows)
    conn.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('audit_state', ?)",
                 (f"{st.st_ino}:{offset + consumed}",))
    conn.commit()
    return inserted


def init_schema(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS activity(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT NOT NULL, user TEXT, ip TEXT, share TEXT, action TEXT, path TEXT);
    CREATE INDEX IF NOT EXISTS idx_activity_ts ON activity(ts);
    CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
    """)


if __name__ == "__main__":      # quick manual check:  python3 audit_parser.py [logfile]
    import sys
    c = sqlite3.connect(":memory:")
    init_schema(c)
    n = ingest(c, sys.argv[1] if len(sys.argv) > 1 else DEFAULT_LOG)
    print(f"{n} events parsed")
    for r in c.execute("SELECT ts,user,ip,share,action,path FROM activity ORDER BY id"):
        print(*r, sep=" | ")

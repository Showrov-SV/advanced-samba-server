import os
import sqlite3
import sys
from config import DB_PATH, DATA_DIR, ROOT

sys.path.insert(0, os.path.join(ROOT, "monitoring"))
import audit_parser  # noqa: E402


def connect():
    os.makedirs(DATA_DIR, mode=0o700, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init():
    conn = connect()
    audit_parser.init_schema(conn)
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS accounts(
        username TEXT PRIMARY KEY, pw_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'user', disabled INTEGER NOT NULL DEFAULT 0,
        created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS admin_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT DEFAULT CURRENT_TIMESTAMP,
        who TEXT, ip TEXT, action TEXT, detail TEXT);
    """)
    conn.commit()
    conn.close()

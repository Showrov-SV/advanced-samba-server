#!/usr/bin/env python3
"""Reset a dashboard/Samba password.  Run via:  sudo bash scripts/reset_password.sh USERNAME"""
import getpass
import sys
from werkzeug.security import generate_password_hash
import ctl
import db
from validators import valid_user, valid_password


def main():
    if len(sys.argv) != 3 or sys.argv[1] != "reset-password" or not valid_user(sys.argv[2]):
        print("usage: manage.py reset-password USERNAME")
        return 2
    name = sys.argv[2]
    db.init()
    conn = db.connect()
    if not conn.execute("SELECT 1 FROM accounts WHERE username=?", (name,)).fetchone():
        print(f"No dashboard account named '{name}'.")
        return 1
    pw = getpass.getpass("New password (min 8 chars): ")
    if not valid_password(pw) or pw != getpass.getpass("Repeat password: "):
        print("Passwords must match and be 8-128 characters.")
        return 1
    ok, out, err = ctl.run("user-passwd", name, stdin=pw + "\n")
    if not ok:
        print("Samba password update failed:", err)
        return 1
    conn.execute("UPDATE accounts SET pw_hash=?, disabled=0 WHERE username=?", (generate_password_hash(pw), name))
    conn.commit()
    print(f"OK: password for '{name}' updated (dashboard and Windows).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

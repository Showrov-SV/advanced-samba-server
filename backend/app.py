#!/usr/bin/env python3
"""Advance Samba Project - Flask dashboard backend.

Every button in the UI calls an endpoint here, which validates the input and
then calls the privileged helper (scripts/sambactl.sh) via ctl.run().
"""
import json
import os
import secrets
import shutil
import threading
import time
from functools import wraps

from flask import (Flask, abort, g, jsonify, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import config
import ctl
import db
import validators as v
import audit_parser

app = Flask(__name__)


def _secret():
    os.makedirs(config.DATA_DIR, mode=0o700, exist_ok=True)
    if not os.path.exists(config.SECRET_FILE):
        fd = os.open(config.SECRET_FILE, os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    return open(config.SECRET_FILE).read().strip()


app.config.update(SECRET_KEY=_secret(), SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=8 * 3600,
                  MAX_CONTENT_LENGTH=64 * 1024)
db.init()

_fails = {}   # ip -> (count, first_fail_time)  (in-memory login throttling)


# ------------------------------------------------------------------ helpers
def conn():
    if "db" not in g:
        g.db = db.connect()
    return g.db


@app.teardown_appcontext
def _close(_):
    c = g.pop("db", None)
    if c:
        c.close()


def log_action(action, detail=""):
    """Dashboard audit trail. NEVER put passwords in `detail`."""
    conn().execute("INSERT INTO admin_log(who,ip,action,detail) VALUES(?,?,?,?)",
                   (session.get("user", "-"), request.remote_addr, action, detail[:200]))
    conn().commit()


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if "user" not in session:
            if request.path.startswith("/api/"):
                return jsonify(error="not logged in"), 401
            return redirect(url_for("login"))
        return f(*a, **k)
    return w


def admin_required(f):
    @wraps(f)
    @login_required
    def w(*a, **k):
        if session.get("role") != "admin":
            if request.path.startswith("/api/"):
                return jsonify(error="administrator access required"), 403
            return redirect(url_for("me_page"))
        return f(*a, **k)
    return w


@app.before_request
def csrf_protect():
    if request.method in ("POST", "PUT", "DELETE") and request.endpoint not in ("login", "setup"):
        tok = request.headers.get("X-CSRF-Token", "")
        if not tok or not secrets.compare_digest(tok, session.get("csrf", "x")):
            return jsonify(error="CSRF check failed - reload the page"), 403


@app.after_request
def sec_headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Cache-Control"] = "no-store"
    r.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                            "script-src 'self' 'unsafe-inline'")
    return r


def body():
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


def bad(msg, code=400):
    return jsonify(error=msg), code


def result(ok, out, err, detail=""):
    if ok:
        return jsonify(ok=True, message=out)
    return jsonify(error=err or "operation failed"), 400


# ------------------------------------------------------------------ auth
def account_count():
    return conn().execute("SELECT COUNT(*) FROM accounts").fetchone()[0]


@app.route("/login", methods=["GET", "POST"])
def login():
    if account_count() == 0:
        return redirect(url_for("setup"))
    ip = request.remote_addr
    if request.method == "POST":
        cnt, first = _fails.get(ip, (0, 0))
        if cnt >= config.LOGIN_MAX_FAILS and time.time() - first < config.LOGIN_LOCK_SECONDS:
            return render_template("login.html", error="Too many wrong attempts. Wait 5 minutes and try again."), 429
        if time.time() - first >= config.LOGIN_LOCK_SECONDS:
            cnt = 0
        u = request.form.get("username", "").strip().lower()
        p = request.form.get("password", "")
        row = conn().execute("SELECT * FROM accounts WHERE username=?", (u,)).fetchone()
        if row is None:
            error = f"Username '{u}' does not exist. Use the username you created on the setup page."
        elif row["disabled"]:
            error = "This account is disabled."
        elif not check_password_hash(row["pw_hash"], p):
            error = "Wrong password for this username."
        else:
            _fails.pop(ip, None)
            session.clear()
            session.update(user=row["username"], role=row["role"], csrf=secrets.token_hex(16))
            session.permanent = True
            log_action("login")
            return redirect(url_for("index"))
        _fails[ip] = (cnt + 1, first if cnt else time.time())
        return render_template("login.html", error=error), 401
    return render_template("login.html", error=None)


@app.route("/setup", methods=["GET", "POST"])
def setup():
    """First-run page: creates the first Samba user + dashboard admin + a ready-to-use folder."""
    if account_count() > 0:
        return redirect(url_for("login"))
    error = None
    if request.method == "POST":
        name = request.form.get("username", "").strip().lower()
        pw, pw2 = request.form.get("password", ""), request.form.get("password2", "")
        if not v.valid_user(name) or name in ("root", "admin", "administrator", "nobody", "guest"):
            error = "Username: 2-31 characters, lowercase letters, digits, _ or -, starting with a letter. Do not use 'admin' or 'root' (example: sambaadmin)."
        elif not v.valid_password(pw):
            error = "Password must be 8-128 characters."
        elif pw != pw2:
            error = "The two passwords do not match."
        else:
            existing = [u["username"] for u in (samba_users()[0] or [])]
            if name in existing:        # left over from an interrupted earlier setup
                ok, out, err = ctl.run("user-passwd", name, stdin=pw + "\n")
            else:
                ok, out, err = ctl.run("user-add", name, stdin=pw + "\n")
            if not ok:
                error = err or "Could not create the user."
            else:
                conn().execute("INSERT OR REPLACE INTO accounts(username,pw_hash,role) VALUES(?,?, 'admin')",
                               (name, generate_password_hash(pw)))
                conn().commit()
                if not any(s["name"] == "shared" for s in (share_list()[0] or [])):
                    ctl.run("share-add", "shared", "Shared files")
                ctl.run("share-perm", "shared", name, "rw")
                session.clear()
                session.update(user=name, role="admin", csrf=secrets.token_hex(16))
                session.permanent = True
                log_action("setup", name)
                return redirect(url_for("index"))
    return render_template("setup.html", error=error, ips=server_ips())


@app.route("/logout", methods=["POST", "GET"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# ------------------------------------------------------------------ pages
def page(name, title):
    return render_template(name, title=title, csrf=session["csrf"], user=session["user"], role=session["role"])


@app.route("/")
@login_required
def index():
    if session["role"] != "admin":
        return redirect(url_for("me_page"))
    return page("dashboard.html", "Overview")


@app.route("/me")
@login_required
def me_page():           return page("me.html", "My Account")
@app.route("/users")
@admin_required
def users_page():        return page("users.html", "Users")
@app.route("/shares")
@admin_required
def shares_page():       return page("shares.html", "Shared Folders")
@app.route("/backups")
@admin_required
def backups_page():      return page("backups.html", "Backups")
@app.route("/quotas")
@admin_required
def quotas_page():       return page("quotas.html", "Quotas")
@app.route("/activity")
@admin_required
def activity_page():     return page("activity.html", "File Activity")
@app.route("/network")
@admin_required
def network_page():      return page("network.html", "IP Access")


# ------------------------------------------------------------------ users
def samba_users():
    ok, out, err = ctl.run("user-list")
    if not ok:
        return None, err
    roles = {r["username"]: r for r in conn().execute("SELECT username,role,disabled FROM accounts")}
    rows = []
    for name, status in (r[:2] for r in ctl.tsv(out) if len(r) >= 2):
        acc = roles.get(name)
        rows.append({"username": name, "status": status,
                     "role": acc["role"] if acc else "user", "dashboard_login": bool(acc)})
    return rows, None


@app.get("/api/users")
@admin_required
def api_users():
    rows, err = samba_users()
    return jsonify(users=rows) if rows is not None else bad(err, 500)


@app.post("/api/users")
@admin_required
def api_user_add():
    d = body()
    name, pw, role = d.get("username", ""), d.get("password", ""), d.get("role", "user")
    if not v.valid_user(name):
        return bad("Invalid username: use a-z, 0-9, _ or -, 2-31 characters, starting with a letter.")
    if not v.valid_password(pw):
        return bad("Password must be 8-128 characters.")
    if not v.valid_role(role):
        return bad("Role must be admin or user.")
    ok, out, err = ctl.run("user-add", name, stdin=pw + "\n")
    if ok:
        conn().execute("INSERT OR REPLACE INTO accounts(username,pw_hash,role) VALUES(?,?,?)",
                       (name, generate_password_hash(pw), role))
        conn().commit()
        log_action("user-add", f"{name} role={role}")
    return result(ok, out, err)


@app.post("/api/users/<name>/password")
@admin_required
def api_user_pw(name):
    pw = body().get("password", "")
    if not v.valid_user(name) or not v.valid_password(pw):
        return bad("Invalid username or password (8-128 characters).")
    ok, out, err = ctl.run("user-passwd", name, stdin=pw + "\n")
    if ok:
        conn().execute("UPDATE accounts SET pw_hash=? WHERE username=?", (generate_password_hash(pw), name))
        conn().commit()
        log_action("user-passwd", name)
    return result(ok, out, err)


@app.post("/api/users/<name>/<action>")
@admin_required
def api_user_toggle(name, action):
    if not v.valid_user(name) or action not in ("disable", "enable", "role-admin", "role-user"):
        return bad("Invalid request.")
    if action.startswith("role-"):
        conn().execute("UPDATE accounts SET role=? WHERE username=?", (action[5:], name))
        conn().commit()
        log_action("user-role", f"{name} -> {action[5:]}")
        return jsonify(ok=True, message=f"Role updated for {name}")
    if action == "disable" and name == session["user"]:
        return bad("You cannot disable your own account.")
    ok, out, err = ctl.run(f"user-{action}", name)
    if ok:
        conn().execute("UPDATE accounts SET disabled=? WHERE username=?", (1 if action == "disable" else 0, name))
        conn().commit()
        log_action(f"user-{action}", name)
    return result(ok, out, err)


@app.delete("/api/users/<name>")
@admin_required
def api_user_delete(name):
    if not v.valid_user(name):
        return bad("Invalid username.")
    if name == session["user"]:
        return bad("You cannot delete the account you are logged in with.")
    ok, out, err = ctl.run("user-delete", name)
    if ok:
        conn().execute("DELETE FROM accounts WHERE username=?", (name,))
        conn().commit()
        log_action("user-delete", name)
    return result(ok, out, err)


# ------------------------------------------------------------------ shares
def share_list():
    ok, out, err = ctl.run("share-list")
    if not ok:
        return None, err
    shares = []
    for r in ctl.tsv(out):
        perms = {}
        for item in (r[3].split(",") if len(r) > 3 and r[3] else []):
            u, _, m = item.partition(":")
            perms[u] = m
        used = 0
        try:
            for dp, _, fns in os.walk(r[1]):
                for fn in fns:
                    try:
                        used += os.lstat(os.path.join(dp, fn)).st_size
                    except OSError:
                        pass
        except OSError:
            pass
        shares.append({"name": r[0], "path": r[1], "comment": r[2], "perms": perms, "used": used})
    return shares, None


@app.get("/api/shares")
@admin_required
def api_shares():
    s, err = share_list()
    return jsonify(shares=s) if s is not None else bad(err, 500)


@app.post("/api/shares")
@admin_required
def api_share_add():
    d = body()
    name, comment = d.get("name", ""), d.get("comment", "") or "Shared folder"
    if not v.valid_share(name):
        return bad("Invalid share name: use a-z, 0-9, _ or -, max 32 characters.")
    if not v.valid_comment(comment):
        return bad("Description may only contain letters, digits, spaces and . , _ -")
    ok, out, err = ctl.run("share-add", name, comment)
    if ok:
        log_action("share-add", name)
    return result(ok, out, err)


@app.delete("/api/shares/<name>")
@admin_required
def api_share_del(name):
    if not v.valid_share(name):
        return bad("Invalid share name.")
    ok, out, err = ctl.run("share-delete", name)
    if ok:
        log_action("share-delete", name)
    return result(ok, out, err)


@app.post("/api/shares/<name>/perm")
@admin_required
def api_share_perm(name):
    d = body()
    user, mode = d.get("user", ""), d.get("mode", "")
    if not (v.valid_share(name) and v.valid_user(user) and v.valid_mode(mode)):
        return bad("Invalid share, user or mode.")
    ok, out, err = ctl.run("share-perm", name, user, mode)
    if ok:
        log_action("share-perm", f"{name} {user}={mode}")
    return result(ok, out, err)


# ------------------------------------------------------------------ backups
def backup_history(limit=100):
    rows = []
    try:
        with open(config.BACKUP_LOG) as f:
            lines = f.readlines()[-limit:]
    except OSError:
        lines = []
    for line in reversed(lines):
        p = line.rstrip("\n").split("\t")
        if len(p) >= 6:
            rows.append({"time": p[0], "status": p[1], "share": p[2], "file": p[3],
                         "size": int(p[4]) if p[4].isdigit() else 0, "message": p[5]})
    return rows


@app.get("/api/backups")
@admin_required
def api_backups():
    ok, out, err = ctl.run("backup-list")
    files = [{"file": r[0], "size": int(r[1]), "time": r[2]} for r in ctl.tsv(out) if len(r) >= 3] if ok else []
    ok2, sched, _ = ctl.run("cron-get")
    s = (sched.split("\t") + ["off", "-"])[:2] if ok2 else ["off", "-"]
    return jsonify(files=sorted(files, key=lambda x: x["time"], reverse=True),
                   history=backup_history(), schedule={"frequency": s[0], "time": s[1]})


@app.post("/api/backups/run")
@admin_required
def api_backup_run():
    target = body().get("share", "all")
    if target != "all" and not v.valid_share(target):
        return bad("Invalid share name.")
    ok, out, err = ctl.run("backup-run", target)
    log_action("backup-run", target)
    return result(ok, out, err or out)


@app.post("/api/backups/restore")
@admin_required
def api_backup_restore():
    d = body()
    if not v.valid_backup(d.get("file", "")) or d.get("confirm") is not True:
        return bad("Invalid backup file or missing confirmation.")
    ok, out, err = ctl.run("backup-restore", d["file"])
    log_action("backup-restore", d["file"])
    return result(ok, out, err)


@app.delete("/api/backups/<file>")
@admin_required
def api_backup_delete(file):
    if not v.valid_backup(file):
        return bad("Invalid backup file.")
    ok, out, err = ctl.run("backup-delete", file)
    log_action("backup-delete", file)
    return result(ok, out, err)


@app.post("/api/backups/schedule")
@admin_required
def api_backup_sched():
    d = body()
    freq, t = d.get("frequency", ""), d.get("time", "02:00")
    if freq not in ("hourly", "daily", "weekly", "off") or not isinstance(t, str):
        return bad("Frequency must be hourly, daily, weekly or off.")
    ok, out, err = ctl.run("cron-set", freq, t)
    if ok:
        log_action("cron-set", f"{freq} {t}")
    return result(ok, out, err)


# ------------------------------------------------------------------ quotas
def quota_rows():
    ok, out, err = ctl.run("quota-report")
    if not ok:
        return None, False, err
    rows, fsq = [], False
    for line in out.splitlines():
        if line.startswith("#fs-quota:"):
            fsq = line.endswith("on")
            continue
        p = line.split("\t")
        if len(p) < 4:
            continue
        used, lim = int(p[1]), int(p[2]) * 1024 * 1024
        pct = round(used * 100 / lim, 1) if lim else None
        level = "none" if pct is None else "danger" if pct >= 100 else "warning" if pct >= 80 else "ok"
        rows.append({"username": p[0], "used": used, "limit": lim, "limit_mb": int(p[2]),
                     "remaining": max(lim - used, 0) if lim else None,
                     "percent": pct, "level": level, "mode": p[3]})
    return rows, fsq, None


@app.get("/api/quotas")
@admin_required
def api_quotas():
    rows, fsq, err = quota_rows()
    return jsonify(quotas=rows, fs_quota=fsq) if rows is not None else bad(err, 500)


@app.post("/api/quotas")
@admin_required
def api_quota_set():
    d = body()
    user, mb = d.get("user", ""), d.get("limit_mb")
    if not v.valid_user(user) or not isinstance(mb, int) or isinstance(mb, bool) or not 0 <= mb <= 9_999_999:
        return bad("Choose a user and a whole number of MB (0 removes the limit).")
    ok, out, err = ctl.run("quota-set", user, mb)
    if ok:
        log_action("quota-set", f"{user}={mb}MB")
    return result(ok, out, err)


# ------------------------------------------------------------------ activity
def ingest():
    try:
        c = db.connect()
        n = audit_parser.ingest(c, config.AUDIT_LOG)
        c.close()
        return n
    except Exception:
        return 0


def _bg_ingest():
    while True:
        ingest()
        time.sleep(5)


@app.get("/api/activity")
@admin_required
def api_activity():
    ingest()
    return jsonify(query_activity(request.args))


def query_activity(args, force_user=None):
    where, params = [], []
    if force_user:
        where.append("user=?"); params.append(force_user)
    elif args.get("user") and v.valid_user(args["user"]):
        where.append("user=?"); params.append(args["user"])
    if args.get("share") and v.valid_share(args["share"]):
        where.append("share=?"); params.append(args["share"])
    if args.get("action") in audit_parser.ACTIONS:
        where.append("action=?"); params.append(args["action"])
    q = (args.get("q") or "").strip()[:100]
    if q:
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("(path LIKE ? ESCAPE '\\' OR user LIKE ? ESCAPE '\\' OR ip LIKE ? ESCAPE '\\')")
        params += [f"%{esc}%"] * 3
    for key, op in (("from", ">="), ("to", "<=")):
        val = args.get(key, "")
        if len(val) == 10 and val[4] == "-" and val[7] == "-":
            where.append(f"ts {op} ?")
            params.append(val + (" 00:00:00" if key == "from" else " 23:59:59"))
    sql = " WHERE " + " AND ".join(where) if where else ""
    try:
        limit = min(max(int(args.get("limit", 100)), 1), 500)
        offset = max(int(args.get("offset", 0)), 0)
    except ValueError:
        limit, offset = 100, 0
    c = db.connect()
    total = c.execute("SELECT COUNT(*) FROM activity" + sql, params).fetchone()[0]
    rows = [dict(r) for r in c.execute(
        "SELECT ts,user,ip,share,action,path FROM activity" + sql + " ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [limit, offset])]
    c.close()
    return {"total": total, "rows": rows}


# ------------------------------------------------------------------ IP access
@app.get("/api/ips")
@admin_required
def api_ips():
    ok, out, err = ctl.run("ip-list")
    rules = [{"type": r[0], "value": r[1]} for r in ctl.tsv(out) if len(r) >= 2] if ok else []
    _, ufw, _ = ctl.run("ufw-status")
    return jsonify(rules=rules, ufw=ufw or "unknown", your_ip=request.remote_addr)


@app.post("/api/ips")
@admin_required
def api_ip_add():
    d = body()
    t, val = d.get("type", ""), (d.get("value", "") or "").strip()
    if t not in ("allow", "block") or not v.valid_ip(val):
        return bad("Enter a valid IPv4 address or CIDR range (e.g. 192.168.56.1 or 192.168.56.0/24).")
    ok, out, err = ctl.run("ip-add", t, val)
    if ok:
        log_action("ip-add", f"{t} {val}")
    return result(ok, out.replace("\n", " - "), err)


@app.delete("/api/ips")
@admin_required
def api_ip_del():
    val = (body().get("value", "") or "").strip()
    if not v.valid_ip(val):
        return bad("Invalid IP address.")
    ok, out, err = ctl.run("ip-remove", val)
    if ok:
        log_action("ip-remove", val)
    return result(ok, out.replace("\n", " - "), err)


# ------------------------------------------------------------------ system
def read_first(path):
    try:
        return open(path).read()
    except OSError:
        return ""


def system_info():
    mem = {}
    for line in read_first("/proc/meminfo").splitlines():
        k, _, rest = line.partition(":")
        if rest.split():
            mem[k] = int(rest.split()[0]) * 1024
    total, avail = mem.get("MemTotal", 0), mem.get("MemAvailable", 0)
    up = float(read_first("/proc/uptime").split()[0] or 0)
    disk_path = config.SHARE_BASE if os.path.isdir(config.SHARE_BASE) else "/"
    du = shutil.disk_usage(disk_path)
    load = (read_first("/proc/loadavg").split() + ["0", "0", "0"])[:3]
    import subprocess

    def active(unit):
        try:
            r = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=5)
            if r.stdout.strip():
                return r.stdout.strip() == "active"
        except (OSError, subprocess.TimeoutExpired):
            pass
        try:
            return subprocess.run(["pgrep", "-x", unit], capture_output=True, timeout=5).returncode == 0
        except OSError:
            return False
    return {"uptime_s": int(up), "load": [float(x) for x in load],
            "mem_total": total, "mem_used": total - avail,
            "disk_total": du.total, "disk_used": du.used, "disk_path": disk_path,
            "smbd": active("smbd"), "nmbd": active("nmbd"), "cron": active("cron"),
            "rsyslog": active("rsyslog") or active("rsyslogd")}


def server_ips():
    import subprocess
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    res = []
    for line in out.splitlines():
        f = line.split()
        if len(f) >= 4 and not f[1].startswith(("lo", "docker", "veth")):
            res.append({"iface": f[1], "ip": f[3].split("/")[0]})
    return res


def connections():
    ok, out, _ = ctl.run("status")
    try:
        data = json.loads(out) if ok and out else {}
    except ValueError:
        data = {}
    sessions = []
    for s in (data.get("sessions") or {}).values():
        sessions.append({"username": s.get("username", "?"),
                         "machine": s.get("remote_machine") or s.get("hostname") or "?",
                         "protocol": s.get("session_dialect", "")})
    return sessions


@app.get("/api/system")
@admin_required
def api_system():
    return jsonify(system_info())


@app.post("/api/system/restart-samba")
@admin_required
def api_restart():
    ok, out, err = ctl.run("service", "restart")
    log_action("samba-restart")
    return result(ok, out, err)


@app.get("/api/overview")
@admin_required
def api_overview():
    ingest()
    users, _ = samba_users()
    shares, _ = share_list()
    quotas, fsq, _ = quota_rows()
    hist = backup_history(50)
    last = next((h for h in hist if h["status"] in ("OK", "FAIL")), None)
    _, sched, _ = ctl.run("cron-get")
    _, ips, _ = ctl.run("ip-list")
    rules = [r for r in ctl.tsv(ips) if len(r) >= 2]
    act = query_activity({"limit": 8})
    return jsonify(
        users_total=len(users or []), users_disabled=sum(1 for u in users or [] if u["status"] == "disabled"),
        shares_total=len(shares or []),
        shares=[{"name": s["name"], "used": s["used"]} for s in shares or []],
        connections=connections(), quotas=quotas or [], fs_quota=fsq,
        recent=act["rows"], last_backup=last, schedule=sched.replace("\t", " at "),
        ips_allow=sum(1 for r in rules if r[0] == "allow"), ips_block=sum(1 for r in rules if r[0] == "block"),
        system=system_info(), server_ips=server_ips(),
        share_names=[x["name"] for x in shares or []])


# ------------------------------------------------------------------ normal user page
@app.get("/api/me")
@login_required
def api_me():
    me = session["user"]
    shares, _ = share_list() if session["role"] == "admin" else (None, None)
    if shares is None:
        ok, out, _ = ctl.run("share-list")
        shares = []
        for r in ctl.tsv(out) if ok else []:
            perms = dict(i.split(":") for i in r[3].split(",") if ":" in i) if len(r) > 3 else {}
            shares.append({"name": r[0], "comment": r[2], "perms": perms})
    mine = [{"name": s["name"], "comment": s["comment"], "mode": s["perms"][me]}
            for s in shares if me in s["perms"]]
    quotas, _, _ = quota_rows()
    q = next((x for x in quotas or [] if x["username"] == me), None)
    ingest()
    return jsonify(username=me, role=session["role"], shares=mine, quota=q,
                   activity=query_activity({"limit": 50}, force_user=me)["rows"])


@app.get("/healthz")
def healthz():
    return "ok"


if __name__ == "__main__":
    threading.Thread(target=_bg_ingest, daemon=True).start()
    app.run(host=config.HOST, port=config.PORT, debug=False, threaded=True)

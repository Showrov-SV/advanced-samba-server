import io, json, os, secrets, subprocess, time
from flask import Flask, abort, flash, redirect, render_template, request, send_file, session
from werkzeug.security import check_password_hash

CTL = "/opt/samba-admin/ctl.py"
CONF = os.environ.get("SAMBA_ADMIN_CONF", "/etc/samba-admin.json")
app = Flask(__name__)
app.config.update(SECRET_KEY=secrets.token_hex(32), SESSION_COOKIE_SAMESITE="Strict",
                  MAX_CONTENT_LENGTH=100 * 1024 * 1024, PERMANENT_SESSION_LIFETIME=1800)
fails = {}
PAGES = {"dashboard": "overview", "users": "users", "backups": "backups", "quota": "quota",
         "audit": "audit", "network": "ip-rules", "files": "ls"}
ACTIONS = {"user-add": ["user"], "user-password": ["user"], "user-enable": ["user"],
           "user-disable": ["user"], "user-delete": ["user"], "access": ["user", "mode"],
           "put": ["path"], "mkdir": ["path"], "rm": ["path"], "backup": [],
           "quota-set": ["user", "soft", "hard"], "start": [], "stop": [], "restart": [], "validate": [], "mv": ["path", "name"], "restore": ["snap"], "backup-delete": ["snap"],
           "ip-add": ["ip"], "ip-remove": ["ip"], "ip-block": ["ip"], "ip-unblock": ["ip"]}

def ctl(*args, data=None, raw=False):
    p = subprocess.run(["sudo", "-n", CTL, *args], input=data, capture_output=True, timeout=3600)
    if p.returncode: raise RuntimeError(p.stderr.decode(errors="replace").strip())
    return p.stdout if raw else json.loads(p.stdout)

def accounts():
    with open(CONF) as f: return json.load(f)["accounts"]

@app.before_request
def guard():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and not secrets.compare_digest(request.form.get("csrf", ""), session["csrf"]):
        abort(400)
    if request.endpoint not in ("login", "static") and session.get("user") not in accounts():
        return redirect("/login")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        ip, now = request.remote_addr, time.time()
        fails[ip] = [t for t in fails.get(ip, []) if now - t < 300]
        if len(fails[ip]) >= 5: return render_template("page.html", page="login", error="Too many attempts. Wait 5 minutes."), 429
        a = accounts().get(request.form.get("user"))
        if a and check_password_hash(a["hash"], request.form.get("password", "")):
            session.clear(); session.permanent = True
            session["user"] = request.form["user"]
            return redirect("/")
        fails[ip].append(now)
        return render_template("page.html", page="login", error="Wrong username or password."), 401
    return render_template("page.html", page="login")

@app.post("/logout")
def logout():
    session.clear(); return redirect("/login")

@app.route("/")
@app.route("/<page>")
def view(page="dashboard"):
    if page not in PAGES: abort(404)
    path, data, error = request.args.get("path", ""), None, None
    try: data = ctl(PAGES[page], *([path] if page == "files" else []))
    except Exception as e: error = str(e)
    q = request.args.get("q", "").lower()
    if page == "audit" and data: data = [x for x in data if q in " ".join(map(str, x.values())).lower()]
    n = max(request.args.get("n", 1, type=int), 1)
    if page == "audit" and data: data = data[(n-1)*50:n*50]
    return render_template("page.html", page=page, data=data, error=error, path=path, n=n,
                           pages=PAGES, role=accounts()[session["user"]]["role"])

@app.get("/download")
def download():
    path = request.args.get("path", "")
    try: blob = ctl("get", path, raw=True)
    except Exception as e: flash(str(e), "danger"); return redirect("/files")
    return send_file(io.BytesIO(blob), as_attachment=True, download_name=os.path.basename(path))

@app.post("/do/<cmd>")
def do(cmd):
    if cmd not in ACTIONS or accounts()[session["user"]]["role"] != "admin": abort(403)
    f, data = request.form, None
    args = [f.get(k, "") for k in ACTIONS[cmd]]
    if cmd in ("user-add", "user-password"): data = (f.get("password", "") + "\n").encode()
    if cmd in ("put", "mkdir"):
        up = request.files.get("file")
        leaf = os.path.basename(up.filename if up else f.get("name", ""))
        if leaf in ("", ".", ".."): abort(400)
        args = [os.path.join(f.get("path", ""), leaf)]
        if up: data = up.read()
    try:
        result = ctl(cmd, *args, data=data)
        flash(result if isinstance(result, str) else "Done", "success")
    except Exception as e: flash(str(e), "danger")
    back = f.get("back", "dashboard")
    return redirect("/" + (back if back in PAGES else ""))

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)

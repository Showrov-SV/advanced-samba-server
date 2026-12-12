#!/usr/bin/python3 -I
"""Shared CLI and privileged helper. Run with sudo; every action prints JSON."""
import getpass, ipaddress, json, os, pwd, re, shutil, subprocess, sys, time
from pathlib import Path

CONF = Path("/etc/samba-admin.json")
SMB = Path("/etc/samba/smb.conf")
AUDIT = Path("/var/log/samba/audit.log")
BACKUPS = Path("/backup/samba")
LIMIT = 100 * 1024 * 1024

def cfg():
    base = {"share": "SambaShare", "quota_fs": "/", "file_user": "", "accounts": {}}
    return {**base, **(json.loads(CONF.read_text()) if CONF.exists() else {})}

def run(*a, stdin=None):
    p = subprocess.run(a, input=stdin, capture_output=True, text=True, timeout=3600)
    if p.returncode:
        raise ValueError((p.stderr or p.stdout).strip() or f"{a[0]} failed")
    return p.stdout

def soft(*a):
    try: return run(*a).strip()
    except Exception as e: return f"Unavailable: {e}"

def name(u):
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", u) or u == "root":
        raise ValueError("Invalid username")
    return u

def param(key):
    return soft("testparm", "-s", f"--section-name={cfg()['share']}", f"--parameter-name={key}")

def set_access(text, share, user, mode):
    """Return smb.conf text with the user's share access changed (rw, ro, none)."""
    m = re.search(rf"(?ms)^\[{re.escape(share)}\][^\n]*\n.*?(?=^\[|\Z)", text)
    if not m: raise ValueError("Share section not found")
    body = m[0]
    for key, wanted in (("valid users", mode != "none"), ("read list", mode == "ro")):
        line = re.search(rf"(?m)^[ \t]*{key}[ \t]*=(.*)$", body)
        users = [x for x in re.split(r"[ ,]+", line[1].strip() if line else "") if x and x != user]
        if wanted: users.append(user)
        if key == "valid users" and not users:
            raise ValueError("Refused: an empty 'valid users' would let every user in")
        new = f"   {key} = {' '.join(users)}"
        body = body[:line.start()] + new + body[line.end():] if line else body.rstrip() + f"\n{new}\n"
    return text[:m.start()] + body + text[m.end():]

def write_smb(new):
    """Validate, back up, replace and reload smb.conf."""
    tmp = SMB.with_suffix(".candidate")
    tmp.write_text(new)
    try:
        run("testparm", "-s", str(tmp))
        shutil.copy2(SMB, f"{SMB}.before-{time.time_ns()}")
        shutil.copymode(SMB, tmp)
        tmp.replace(SMB)
    finally:
        tmp.unlink(missing_ok=True)
    run("smbcontrol", "all", "reload-config")

def clean_ip(value):
    n = ipaddress.IPv4Network(value, strict=True)
    if n.prefixlen < 16 or n.overlaps(ipaddress.IPv4Network("127.0.0.0/8")):
        raise ValueError("Refused: localhost or a range wider than /16")
    return str(n.network_address) if n.prefixlen == 32 else str(n)

def set_hosts(text, share, ip, add):
    g = re.search(r"(?ms)^\[global\].*?(?=^\[|\Z)", text)
    if g and re.search(r"(?m)^\s*(hosts allow|allow hosts)\s*=", g[0]):
        raise ValueError("Refused: [global] hosts allow overrides the share; edit it manually")
    m = re.search(rf"(?ms)^\[{re.escape(share)}\][^\n]*\n.*?(?=^\[|\Z)", text)
    line = m and re.search(r"(?m)^[ \t]*hosts allow[ \t]*=(.*)$", m[0])
    if not line: raise ValueError("Refused: the share has no 'hosts allow' line")
    hosts = [h for h in re.split(r"[ ,]+", line[1].strip()) if h and h != ip]
    if add: hosts.append(ip)
    if "127.0.0.1" not in hosts: hosts.insert(0, "127.0.0.1")
    body = m[0][:line.start()] + "   hosts allow = " + " ".join(hosts) + m[0][line.end():]
    return text[:m.start()] + body + text[m.end():]

def change_ip(cmd, value):
    ip, old = clean_ip(value), SMB.read_text()
    rule = ["from", ip, "to", "any", "port", "445", "proto", "tcp"]  # SSH is never touched
    if cmd != "ip-unblock":
        write_smb(set_hosts(old, cfg()["share"], ip, cmd == "ip-add"))
    try:
        if cmd == "ip-add":
            run("ufw", "delete", "deny", *rule); run("ufw", "prepend", "allow", *rule)
        elif cmd == "ip-block":
            run("ufw", "prepend", "deny", *rule); run("ufw", "delete", "allow", *rule)
        else:
            run("ufw", "delete", "allow" if cmd == "ip-remove" else "deny", *rule)
    except Exception:
        if cmd != "ip-unblock": write_smb(old)
        raise

def snapshot(n):
    p = BACKUPS / n
    if not re.fullmatch(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d", n) or p.is_symlink() or not p.is_dir():
        raise ValueError("Not a valid backup")
    return p

def share_dir():
    p = param("path")
    if not p.startswith("/") or not Path(p).is_dir() or p == "/": raise ValueError("Share path not found")
    return p

def backup():
    src, dest = share_dir(), BACKUPS / time.strftime("%F_%H-%M-%S")
    dest.mkdir(parents=True)
    run("rsync", "-a", f"{src}/", f"{dest}/")
    return dest.name

def access(user, mode):
    if mode not in ("rw", "ro", "none"): raise ValueError("Mode must be rw, ro or none")
    new = set_access(SMB.read_text(), cfg()["share"], name(user), mode)
    write_smb(new)

def users():
    valid, ro = param("valid users").split(), param("read list").split()
    rows = []
    for line in run("pdbedit", "-L", "-w").splitlines():
        f = line.split(":")  # password hashes in f[2], f[3] are never returned
        if len(f) > 4:
            rows.append({"user": f[0], "enabled": "D" not in f[4],
                         "access": "none" if f[0] not in valid else "ro" if f[0] in ro else "rw"})
    return rows

def quota_rows():
    try: out = run("repquota", "-u", cfg()["quota_fs"])
    except Exception as e: return [], str(e).splitlines()[0] if str(e) else "Quota is not enabled on this filesystem"
    found = {}
    for l in out.splitlines():
        f = l.split()
        if len(f) >= 6 and f[1][:1] in "-+" and f[2].isdigit() and f[3].isdigit() and f[4].isdigit():
            used, s, h = (int(x) // 1024 for x in f[2:5])
            found[f[0]] = {"user": f[0], "used": used, "soft": s, "hard": h, "pct": round(used * 100 / (h or s)) if h or s else 0}
    return [found.get(u["user"], {"user": u["user"], "used": 0, "soft": 0, "hard": 0, "pct": 0}) for u in users()], ""

NOISE = {"fgetxattr", "fget_dos_attributes", "getxattr", "listxattr", "fset_dos_attributes", "fstat"}
LABEL = {"openat": "Opened", "mkdirat": "Created folder", "mkdir": "Created folder", "unlinkat": "Deleted",
         "unlink": "Deleted", "renameat": "Renamed", "rename": "Renamed", "rmdir": "Deleted folder", "pwrite": "Wrote"}

def audit_rows():
    rows = []
    for l in soft("tail", "-n", "3000", str(AUDIT)).splitlines()[::-1]:
        m = re.match(r"^(\w{3}\s+\d+ [\d:]+) \S+ smbd_audit\[\d+\]: ([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|?(.*)$", l)
        if not m or m[4] in NOISE: continue
        d = m[6].split("|")
        act = LABEL.get(m[4], m[4]) + (" (write)" if m[4] == "openat" and d[0][:1] in "wa" and len(d) > 1 else "")
        rows.append({"time": m[1], "user": m[2], "ip": m[3], "action": act, "result": "Success" if m[5] == "ok" else "Failed", "file": d[-1]})
        if len(rows) >= 500: break
    return rows

def inside(root, rel):
    root = Path(root).resolve()
    p = (root / rel.lstrip("/")).resolve()
    if p != root and root not in p.parents: raise ValueError("Path is outside the share")
    return p

def files(op, rel, rel2=""):
    c = cfg()
    root, user = param("path"), c["file_user"]
    if not root.startswith("/") or not user: raise ValueError("Set share path and file_user first")
    if op in ("put", "mkdir", "rm", "mv"):
        if user in param("read list").split() or (param("read only") == "Yes" and user not in param("write list").split()):
            raise ValueError("This share is read-only for the file user")
    pw = pwd.getpwnam(user)
    if pw.pw_uid == 0: raise ValueError("file_user cannot be root")
    os.initgroups(user, pw.pw_gid); os.setgid(pw.pw_gid); os.setuid(pw.pw_uid); os.umask(0o007)
    p = inside(root, rel)
    if op == "ls":
        d = shutil.disk_usage(root)
        items = [{"name": x.name, "dir": x.is_dir(), "size": x.lstat().st_size,
                  "modified": time.strftime("%F %H:%M", time.localtime(x.lstat().st_mtime))}
                 for x in sorted(p.iterdir())]
        return {"items": items, "free_gb": round(d.free / 1e9, 1), "used_pct": round(d.used * 100 / d.total)}
    if op == "get":
        if p.stat().st_size > LIMIT: raise ValueError("File exceeds 100 MB; use SMB to download")
        sys.stdout.buffer.write(p.read_bytes()); sys.exit()
    if op == "put":
        with p.open("xb") as f: shutil.copyfileobj(sys.stdin.buffer, f)
    elif op == "mkdir": p.mkdir()
    elif op == "mv":
        new = rel2
        if new in ("", ".", "..") or "/" in new: raise ValueError("Invalid new name")
        if p == Path(root).resolve() or (p.parent / new).exists(): raise ValueError("Cannot rename: name taken or share root")
        p.rename(p.parent / new)
    elif op == "rm":
        if p == Path(root).resolve(): raise ValueError("Cannot delete the share")
        p.rmdir() if p.is_dir() else p.unlink()

def action(cmd, args):
    c = cfg()
    if cmd == "status":
        snaps = sorted(p.name for p in BACKUPS.glob("*") if p.is_dir())
        return {"samba users": soft("sh", "-c", "pdbedit -L | wc -l"), "latest backup": snaps[-1] if snaps else "None",
                "service": soft("systemctl", "show", "smbd", "-p", "ActiveState", "--value"),
                "ip": soft("hostname", "-I"), "version": soft("smbd", "--version"),
                "share": c["share"], "path": param("path"), "valid users": param("valid users"),
                "read list": param("read list"), "hosts allow": param("hosts allow"),
                "firewall": soft("ufw", "status")}
    if cmd == "users": return users()
    if cmd in ("user-add", "user-password"):
        u = name(args[0])
        pw = getpass.getpass("Samba password: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
        if len(pw) < 8: raise ValueError("Password needs at least 8 characters")
        if cmd == "user-add":
            try: pwd.getpwnam(u)
            except KeyError: run("useradd", "-M", "-s", "/usr/sbin/nologin", u)
        elif u not in [x["user"] for x in users()]: raise ValueError("Not a Samba user")
        run("smbpasswd", "-s", *(["-a"] if cmd == "user-add" else []), u, stdin=f"{pw}\n{pw}\n")
    elif cmd in ("user-enable", "user-disable", "user-delete"):
        flag = {"user-enable": "-e", "user-disable": "-d", "user-delete": "-x"}[cmd]
        run("smbpasswd", flag, name(args[0]))
    elif cmd == "access": access(*args)
    elif cmd in ("ls", "get", "put", "mkdir", "rm", "mv"): return files(cmd, *(args or [""]))
    elif cmd == "backup": return f"Backup created: {backup()}"
    elif cmd == "restore":
        src, dest, safety = snapshot(args[0]), share_dir(), backup()
        run("rsync", "-a", f"{src}/", f"{dest}/")
        return f"Restored {src.name}. Safety backup: {safety}"
    elif cmd == "backup-delete": shutil.rmtree(snapshot(args[0]))
    elif cmd == "ip-rules":
        fw = soft("ufw", "status")
        return {"allowed": param("hosts allow").split(), "blocked": re.findall(r"445/tcp\s+DENY(?: IN)?\s+(\S+)", fw),
                "firewall": "Status: active" in fw}
    elif cmd == "overview":
        us, (qr, qn), ev = users(), quota_rows(), audit_rows()
        snaps = sorted(p.name for p in BACKUPS.glob("*") if p.is_dir())
        return {"service": soft("systemctl", "show", "smbd", "-p", "ActiveState", "--value"),
                "ips": [x for x in soft("hostname", "-I").split() if x[0].isdigit()], "share": c["share"], "path": param("path"),
                "users": len(us), "rw": sum(u["access"] == "rw" for u in us), "ro": sum(u["access"] == "ro" for u in us),
                "backups": len(snaps), "latest": snaps[-1] if snaps else "", "quota": qr, "quota_note": qn,
                "events": len(ev), "last_event": ev[0] if ev else None,
                "allowed": param("hosts allow").split(), "firewall": "Status: active" in soft("ufw", "status")}
    elif cmd in ("ip-add", "ip-remove", "ip-block", "ip-unblock"): change_ip(cmd, args[0])
    elif cmd == "help":
        return "status overview users user-add user-password user-enable user-disable user-delete access ls get put mkdir mv rm backup backups restore backup-delete quota quota-set audit ip-rules ip-add ip-remove ip-block ip-unblock start stop restart validate web-account"
    elif cmd == "backups":
        return [{"name": p.name, "size": soft("du", "-sh", str(p)).split()[0]}
                for p in sorted(BACKUPS.glob("*"), reverse=True) if p.is_dir()]
    elif cmd == "quota":
        rows, note = quota_rows(); return {"rows": rows, "note": note}
    elif cmd == "quota-set":
        u, s, h = name(args[0]), int(args[1]), int(args[2])
        if not 0 < s <= h: raise ValueError("Need 0 < soft <= hard (MB)")
        run("setquota", "-u", u, str(s * 1024), str(h * 1024), "0", "0", c["quota_fs"])
    elif cmd == "audit": return audit_rows()
    elif cmd in ("start", "stop", "restart"):
        if cmd != "stop": run("testparm", "-s")
        run("systemctl", cmd, "smbd")
    elif cmd == "validate": return run("testparm", "-s")
    elif cmd == "web-account":
        if os.environ.get("SUDO_USER") == "sambaadmin": raise ValueError("Terminal only")
        u, role = name(args[0]), args[1] if len(args) > 1 else "admin"
        if role not in ("admin", "viewer"): raise ValueError("Role must be admin or viewer")
        pw = getpass.getpass("Dashboard password: ")
        if len(pw) < 10: raise ValueError("Use at least 10 characters")
        from werkzeug.security import generate_password_hash
        c["accounts"][u] = {"hash": generate_password_hash(pw), "role": role}
        CONF.write_text(json.dumps(c, indent=2))
    else: raise ValueError("Unknown command")
    return "Done"

if __name__ == "__main__":
    try:
        if len(sys.argv) < 2: raise ValueError("Usage: sudo ctl.py COMMAND [ARGS]")
        print(json.dumps(action(sys.argv[1], sys.argv[2:]), indent=2))
    except Exception as e:
        print(e, file=sys.stderr); sys.exit(1)

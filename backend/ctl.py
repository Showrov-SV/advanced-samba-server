"""Thin wrapper around the privileged helper script.

Safety properties:
  * argv list + shell=False  -> no shell, so no injection possible
  * the command name is checked against a fixed allow-list
  * passwords are passed on STDIN only and are never logged
"""
import os
import subprocess
from config import CTL

ALLOWED = {
    "regen", "user-add", "user-passwd", "user-disable", "user-enable", "user-delete", "user-list",
    "share-add", "share-delete", "share-perm", "share-list",
    "ip-add", "ip-remove", "ip-list", "ufw-status",
    "backup-run", "backup-list", "backup-restore", "backup-delete", "cron-set", "cron-get",
    "quota-set", "quota-report", "status", "service",
}


def run(command, *args, stdin=None, timeout=300):
    """Returns (ok, stdout, stderr)."""
    if command not in ALLOWED:
        raise ValueError("command not allowed")
    argv = ([] if os.geteuid() == 0 else ["sudo", "-n"]) + [CTL, command] + [str(a) for a in args]
    try:
        p = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "", "operation timed out"
    except OSError as e:
        return False, "", f"cannot run helper: {e}"
    err = p.stderr.strip()
    if "a password is required" in err or "not allowed" in err:
        err = "sudo is not configured for the helper script (run scripts/install.sh)"
    return p.returncode == 0, p.stdout.strip(), err.replace("ERROR: ", "")


def tsv(text):
    return [line.split("\t") for line in text.splitlines() if line and not line.startswith("#")]

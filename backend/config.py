"""Central configuration. Everything can be overridden with environment variables."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("ASP_DATA_DIR", "/var/lib/advance-samba" if os.path.isdir("/var/lib/advance-samba") else os.path.join(ROOT, "data"))
DB_PATH = os.path.join(DATA_DIR, "dashboard.db")
SECRET_FILE = os.path.join(DATA_DIR, "secret.key")

# Privileged helper (installed root-owned in /opt/advance-samba by scripts/install.sh).
CTL = os.environ.get("ASP_CTL", os.path.join(ROOT, "scripts", "sambactl.sh"))

AUDIT_LOG = os.environ.get("ASP_AUDIT_LOG", "/var/log/advance-samba/audit.log")
BACKUP_LOG = "/var/log/advance-samba/backup.log"
SHARE_BASE = "/srv/samba"

HOST = os.environ.get("ASP_HOST", "0.0.0.0")   # 0.0.0.0 so Windows can open the dashboard
PORT = int(os.environ.get("ASP_PORT", "5000"))

LOGIN_MAX_FAILS = 5          # lock an IP out after this many bad logins...
LOGIN_LOCK_SECONDS = 300     # ...for this long

import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

BOT_DIR = Path.home() / "mulhim-bot"
REPO_DIR = Path.home() / "mulhim-bot-offsite"
REPO_REMOTE = "https://github.com/sfyanbd36-svg/mulhim-bot-offsite.git"
KEY_FILE = Path.home() / ".config" / "mulhim" / "backup.key"
KEEP = 14
CIPHER = "aes-256-cbc"
PBKDF2_ROUNDS = "200000"

FILES = [
    "mulhim.db",
    "companies.csv",
    "company_jobs.csv",
    "applicants.csv",
    "users.csv",
    "referrals.csv",
    "seeker_prefs.csv",
    ".env",
    "bot_data.pickle",
    "userbot/mulhim.session",
    "outreach/companies.csv",
    "outreach/companies_baghdad.csv",
    "outreach/companies_web.csv",
    "outreach/sent.csv",
    "outreach/osm_web_done.json",
    "outreach/osm_pois.json",
]
DIRS = ["cvs"]

GITIGNORE = """# encrypted backups only — plaintext archives are never committed
backup_*.zip
backup_*.zip.tmp
# secrets
.env
.env.*
*.session
*.session-journal
*.pickle
# local data
*.db
*.db-wal
*.db-shm
*.log
.DS_Store
"""


def _git(*args, cwd=REPO_DIR, timeout=180):
    return subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=timeout
    )


def _stamp():
    return time.strftime("%Y%m%d_%H%M%S")


def read_key():
    if not KEY_FILE.is_file():
        return None
    key = KEY_FILE.read_text().strip()
    return key or None


def ensure_repo():
    if not (REPO_DIR / ".git").exists():
        r = _git("clone", REPO_REMOTE, str(REPO_DIR), cwd=REPO_DIR.parent)
        if r.returncode != 0:
            return False, r.stderr.strip()
    gi = REPO_DIR / ".gitignore"
    if not gi.exists() or gi.read_text() != GITIGNORE:
        gi.write_text(GITIGNORE)
    return True, ""


def make_archive(dest, include_cvs=False):
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in FILES:
            path = BOT_DIR / name
            if path.is_file():
                zf.write(path, name)
        if include_cvs:
            for folder in DIRS:
                root = BOT_DIR / folder
                if root.is_dir():
                    for path in sorted(root.rglob("*")):
                        if path.is_file():
                            zf.write(path, str(path.relative_to(BOT_DIR)))
    return dest.exists() and dest.stat().st_size > 0


def encrypt(src, dest, key):
    r = subprocess.run(
        [
            "/usr/bin/openssl", "enc", "-" + CIPHER, "-pbkdf2",
            "-iter", PBKDF2_ROUNDS, "-salt", "-pass", "stdin",
            "-in", str(src), "-out", str(dest),
        ],
        input=key + "\n", capture_output=True, text=True, timeout=600,
    )
    if r.returncode != 0:
        raise RuntimeError("encrypt failed: " + r.stderr.strip())
    return dest.exists() and dest.stat().st_size > 0


def decrypt(enc, out, key):
    r = subprocess.run(
        [
            "/usr/bin/openssl", "enc", "-d", "-" + CIPHER, "-pbkdf2",
            "-iter", PBKDF2_ROUNDS, "-pass", "stdin",
            "-in", str(enc), "-out", str(out),
        ],
        input=key + "\n", capture_output=True, text=True, timeout=600,
    )
    if r.returncode != 0:
        raise RuntimeError("decrypt failed: " + r.stderr.strip())
    return out.exists() and out.stat().st_size > 0


def verify(enc, key):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "check.zip"
        if not decrypt(enc, out, key):
            return False
        with zipfile.ZipFile(out) as zf:
            bad = zf.testzip()
            return bad is None and len(zf.namelist()) > 0


def prune():
    archives = sorted(REPO_DIR.glob("backup_*.zip.enc"))
    for old in archives[:-KEEP]:
        old.unlink()
        _git("rm", "-f", "--cached", old.name)
    legacy = sorted(REPO_DIR.glob("backup_*.zip"))
    for old in legacy:
        if old.name.endswith(".tmp"):
            continue
        _git("rm", "-f", "--cached", old.name)
        if os.environ.get("PURGE_LEGACY") == "1":
            old.unlink()


def run():
    key = read_key()
    if not key:
        return f"NO KEY: expected {KEY_FILE} (chmod 600, openssl rand -base64 48)"

    ok, err = ensure_repo()
    if not ok:
        return "clone failed: " + err

    stamp = _stamp()
    enc = REPO_DIR / f"backup_{stamp}.zip.enc"
    full = "--full" in sys.argv or time.localtime().tm_wday == 6

    with tempfile.TemporaryDirectory() as tmp:
        plain = Path(tmp) / f"backup_{stamp}.zip"
        if not make_archive(plain, include_cvs=full):
            return "archive failed"
        encrypt(plain, enc, key)

    if not verify(enc, key):
        enc.unlink(missing_ok=True)
        return "verify failed — archive rejected"

    prune()
    _git("add", "-A")
    if not _git("status", "--porcelain").stdout.strip():
        return "no changes"
    c = _git(
        "-c", "user.name=mulhim-bot", "-c", "user.email=sfyanbd36@gmail.com",
        "commit", "-m", "Encrypted backup " + stamp,
    )
    if c.returncode != 0:
        return "commit failed: " + c.stderr.strip()
    p = _git("push", "origin", "HEAD", timeout=900)
    if p.returncode != 0:
        return "push failed: " + p.stderr.strip()
    return f"pushed {enc.name} ({enc.stat().st_size // 1024} KB)"


def verify_latest():
    key = read_key()
    if not key:
        return "no key"
    archives = sorted(REPO_DIR.glob("backup_*.zip.enc"))
    if not archives:
        return "no archives"
    return f"{archives[-1].name}: {'OK' if verify(archives[-1], key) else 'CORRUPT'}"


if __name__ == "__main__":
    os.chdir(BOT_DIR)
    print(verify_latest() if sys.argv[1:2] == ["--verify"] else run())

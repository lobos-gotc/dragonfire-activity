"""Encrypt the snapshots into data.json and push it, so the public site only holds ciphertext.

AES-256-GCM with a key from PBKDF2-SHA256, the same primitives the browser's WebCrypto uses
to decrypt. The password comes from the macOS Keychain (service "dragonfire-activity"), or from
MUTINEERS_PASSWORD for tests. It is never written into the repo.
"""

import base64
import json
import os
import subprocess
from datetime import datetime

from .roster import ROOT, SNAPSHOTS, load

DATA = ROOT / "data.json"
KEYCHAIN_SERVICE = "dragonfire-activity"
ITERATIONS = 600_000


def password() -> str:
    if os.environ.get("MUTINEERS_PASSWORD"):
        return os.environ["MUTINEERS_PASSWORD"]
    found = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
                           capture_output=True, text=True)
    if found.returncode != 0:
        raise RuntimeError("no site password in the Keychain - see README, 'Set the password'")
    return found.stdout.rstrip("\n")


def encrypt(snapshots: list, secret: str) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(hashes.SHA256(), 32, salt, ITERATIONS).derive(secret.encode())
    ct = AESGCM(key).encrypt(iv, json.dumps(snapshots, ensure_ascii=False).encode(), None)
    b64 = lambda b: base64.b64encode(b).decode()
    return {"v": 1, "iter": ITERATIONS, "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}


def _git(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def publish(push: bool = True, log=print) -> bool:
    """Write data.json; commit and push it when it changed. Returns True if a commit was made."""
    snaps = load(SNAPSHOTS)
    if not snaps:
        raise RuntimeError(f"no snapshots in {SNAPSHOTS}")
    DATA.write_text(json.dumps(encrypt(snaps, password())) + "\n")
    _git("add", "data.json")
    if _git("diff", "--cached", "--quiet").returncode == 0:
        log("data.json unchanged")
        return False
    _git("commit", "-m", f"Snapshot {snaps[-1]['date']} ({datetime.now():%H:%M})")
    log(f"committed the {snaps[-1]['date']} snapshot")
    if push and _git("remote").stdout.strip():
        result = _git("push", "-q", "origin", "HEAD")
        log("pushed to GitHub" if result.returncode == 0 else f"push failed: {result.stderr.strip()}")
    return True

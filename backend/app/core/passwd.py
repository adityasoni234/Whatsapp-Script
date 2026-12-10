"""`python -m app.core.passwd` — sets (or changes) the login username and password (stored as a salted hash)."""
import getpass
import json
import os
import secrets
import sys

from .config import ROOT
from .security import hash_password


def main() -> None:
    data = ROOT / "data"
    data.mkdir(exist_ok=True)
    user = input("Username: ").strip()
    if len(user) < 3:
        sys.exit("Username must be at least 3 characters.")
    pw = getpass.getpass("Password (min 8 characters): ")
    if len(pw) < 8:
        sys.exit("Too short.")
    if pw != getpass.getpass("Repeat it: "):
        sys.exit("Passwords do not match.")
    f = data / ".credentials"
    f.write_text(json.dumps({"username": user, "hash": hash_password(pw)}))
    os.chmod(f, 0o600)
    (data / ".session_secret").write_text(secrets.token_urlsafe(48))   # logs everyone out
    print("Login saved. Restart the app for it to take effect.")


if __name__ == "__main__":
    main()

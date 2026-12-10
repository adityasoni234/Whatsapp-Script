"""`python -m app.core.passwd` — sets (or changes) the app password. Stored only as a salted scrypt hash."""
import getpass
import os
import sys

from .config import ROOT
from .security import hash_password


def main() -> None:
    data = ROOT / "data"
    data.mkdir(exist_ok=True)
    pw = getpass.getpass("New password (min 8 characters): ")
    if len(pw) < 8:
        sys.exit("Too short.")
    if pw != getpass.getpass("Repeat it: "):
        sys.exit("Passwords do not match.")
    f = data / ".password_hash"
    f.write_text(hash_password(pw))
    os.chmod(f, 0o600)
    print("Password saved. Restart the app for it to take effect.")


if __name__ == "__main__":
    main()

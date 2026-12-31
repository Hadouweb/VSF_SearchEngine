"""Generate role secrets outside the application bundle. Never replace existing credentials."""
from pathlib import Path
import os
import secrets
import subprocess
import sys


def prepare(folder):
    if os.name != "nt":
        Path(__file__).with_name("30-discovery.sh").chmod(0o644)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or (os.name == "nt" and folder.is_junction()):
        raise ValueError("Répertoire de secrets indirect")
    if os.name == "nt":
        account = subprocess.check_output(["whoami"], text=True).strip()
        subprocess.run(["icacls", str(folder), "/inheritance:r", "/grant:r",
                        account + ":(OI)(CI)F"], check=True, stdout=subprocess.DEVNULL)
    elif folder.stat().st_mode & 0o077:
        raise ValueError("Répertoire privé 0700 requis")
    for key in ("admin", "app"):
        path = folder / key
        if not path.exists():
            # Compose bind mounts are read by distinct non-root UIDs inside the containers.
            with path.open("x", newline="\n") as stream:
                stream.write(secrets.token_hex(32) + "\n")
            if os.name != "nt":
                path.chmod(0o444)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))

"""Generate role secrets outside the application bundle. Never replace existing credentials."""
from pathlib import Path
import secrets
import sys


def prepare(folder):
    Path(__file__).with_name("30-discovery.sh").chmod(0o644)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_mode & 0o077:
        raise ValueError("Répertoire privé 0700 requis")
    for key in ("admin", "app"):
        path = folder / key
        if not path.exists():
            # Compose bind mounts are read by distinct non-root UIDs inside the containers.
            with path.open("x") as stream:
                stream.write(secrets.token_hex(32) + "\n")
            path.chmod(0o444)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))

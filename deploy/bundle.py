"""Archive applicative autorisée, indépendante du dossier data et des secrets."""
from pathlib import Path
import subprocess
import tarfile
import io

include = ["api", "crawler", "matching", "osm_bretagne", "search", "storage", "frontend",
           "docs/metier/dictionnaire-vsf-v0.1.json", "config/prompt_luna_v*.txt",
           "config/price_sources.json", "config/sources_fiabilite.json"]
files = subprocess.check_output(["git", "ls-files", "-z", "--", *include]).decode().split("\0")
with tarfile.open("data/deployment/app.tar.gz", "w:gz") as archive:
    for name in files:
        if Path(name).suffix in {".js", ".css", ".py", ".png", ".html", ".json", ".txt"}:
            archive.add(name)
    for name in ("Dockerfile", "Caddyfile", "refresh.py", "index.py", "check_postgis.py", "30-discovery.sh", "prepare_db.py"):
        archive.add("deploy/" + name)
    archive.add("deploy/compose.yaml", "compose.yaml")
    settings = b"storage: {database: data/database/documents.db}\nsearch: {engine: postgresql}\n"
    entry = tarfile.TarInfo("config/settings.yaml")
    entry.size = len(settings)
    archive.addfile(entry, io.BytesIO(settings))

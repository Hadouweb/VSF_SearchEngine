"""Exporter uniquement les aperçus IA que l'interface locale permet de consulter."""
from pathlib import Path
import gzip
import json
import re
from matching.ia import archived
from matching.revue import read_review


def export():
    result = {}
    for group in read_review()["groups"]:
        gid = group["info"]["groupe"]
        records = list(archived(gid))
        if records:
            result[gid] = records
    raw = json.dumps(result, ensure_ascii=False).encode()
    if re.search(rb"(?i)(authorization|api[_-]?key|sk-[a-zA-Z0-9_-]{20,}|bearer )", raw):
        raise ValueError("Vérifier le contenu des archives avant le transfert")
    Path("data/deployment/history.json.gz").write_bytes(gzip.compress(raw))
    print(len(result), "dossiers avec historique")


if __name__ == "__main__":
    export()

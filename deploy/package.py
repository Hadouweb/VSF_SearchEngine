"""Préparer hors Git les documents, les archives de la revue et les deux lectures fixes."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tarfile
import tempfile

from scripts.read_local_vsf import ROOT, query
from scripts.discover_datatourisme import zone_query

DATA = ROOT / "data"
OUT = DATA / "deployment"


def package():
    OUT.mkdir(exist_ok=True)
    capture = json.loads((DATA / "revue/docker.json").read_bytes())
    cards = [{k: c[k] for k in ("info", "faits", "docs")} for c in capture["cards"]]
    for c in cards:
        for d in c["docs"]:
            d.pop("path", None)
    if len(cards) != 205:
        raise ValueError("Corpus de revue incomplet")
    ids = {d["id"] for c in cards for d in c["docs"]}
    bounds, zone = zone_query()
    # Même instant de référence pour la revue et le contrôle des doublons.
    sql = query(cards).split("ROLLBACK;")[0] + zone[zone.index("SELECT json_build_object"):]
    (OUT / "read.sql").write_bytes(sql.encode("ascii"))
    osm = DATA / "osm/bretagne"
    active = (osm / "actif.txt").read_text().strip()
    catalog = max((DATA / "datatourisme").glob("*.json.gz"))
    files = [osm / "actif.txt", osm / "runs" / active / "index.sqlite", catalog,
             DATA / "explorations/preuves.json", DATA / "revue/sdk/maptiler.js",
             DATA / "revue/sdk/maptiler.css"]
    with tempfile.TemporaryDirectory(dir=OUT) as directory:
        tmp = Path(directory)
        (tmp / "proofs.json").write_text(json.dumps(dict(cards=cards, events=capture["events"],
            bounds=bounds, source_sha256=capture["source_sha256"]), ensure_ascii=False), encoding="utf-8")
        uri = (DATA / "database/documents.db").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as src, closing(sqlite3.connect(tmp / "documents.db")) as db:
            db.execute("CREATE TABLE documents(id INTEGER PRIMARY KEY,document_json TEXT)")
            for i, raw in src.execute("SELECT id,document_json FROM documents WHERE document_json IS NOT NULL"):
                doc = json.loads(raw)
                if i in ids:
                    path = (ROOT / doc["raw_file_path"]).resolve()
                    if not path.is_relative_to(DATA / "raw"):
                        raise ValueError("Archive hors du corpus")
                    files.append(path)
                    ids.remove(i)
                else:
                    doc.pop("raw_file_path", None)
                db.execute("INSERT INTO documents VALUES (?,?)", (i, json.dumps(doc,ensure_ascii=False)))
            db.commit()
            if ids:
                raise ValueError("Archives manquantes")
        with tarfile.open(OUT / "inputs.tar.gz", "w:gz", compresslevel=3) as bundle:
            bundle.add(tmp / "documents.db", "database/documents.db")
            bundle.add(tmp / "proofs.json", "proofs.json")
            for path in set(files):
                bundle.add(path, path.relative_to(DATA), recursive=False)
    print("Corpus prêt", len(cards), "dossiers,", (OUT / "inputs.tar.gz").stat().st_size, "octets")


if __name__ == "__main__":
    package()

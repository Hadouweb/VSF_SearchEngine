"""Préparer hors Git les documents, les archives de la revue et les deux lectures fixes."""
import json
from pathlib import Path
from storage.discovery import connection
from storage.regional import OSM_TABLES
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
    ids = {d["id"] for c in cards for d in c["docs"]}
    bounds, zone = zone_query()
    # Même instant de référence pour la revue et le contrôle des doublons.
    sql = query(cards).split("ROLLBACK;")[0] + zone[zone.index("SELECT json_build_object"):]
    (OUT / "read.sql").write_bytes(sql.encode("ascii"))
    catalog = max((DATA / "datatourisme").glob("*.json.gz"))
    files = [catalog,
             DATA / "osm_contours.jsonl.gz",
             DATA / "explorations/preuves.json", DATA / "revue/sdk/maptiler.js",
             DATA / "revue/sdk/maptiler.css"]
    with tempfile.TemporaryDirectory(dir=OUT) as directory:
        tmp = Path(directory)
        (tmp / "proofs.json").write_text(json.dumps(dict(cards=cards, events=capture["events"],
            bounds=bounds, source_sha256=capture["source_sha256"]), ensure_ascii=False), encoding="utf-8")
        payload = tmp / "import"
        payload.mkdir()
        counts = {}
        with connection("osm", readonly=True) as db:
            with db.cursor(name="documents") as cur, (payload/"corpus.jsonl").open("w",encoding="utf-8") as out:
                counts["corpus"] = 0
                cur.itersize = 50
                for i, raw in cur.execute("SELECT id,document_json FROM corpus.documents WHERE document_json IS NOT NULL ORDER BY id"):
                    doc = json.loads(raw)
                    if i in ids:
                        path = (ROOT / doc["raw_file_path"]).resolve()
                        if not path.is_relative_to(DATA / "raw") or not path.is_file():
                            raise ValueError("Archive hors du corpus ou absente")
                        files.append(path)
                        ids.remove(i)
                    else:
                        doc.pop("raw_file_path", None)
                    print(json.dumps([i,doc],ensure_ascii=False),file=out)
                    counts["corpus"] += 1
            if ids:
                raise ValueError("Archives manquantes")
            for table in OSM_TABLES:
                counts[table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                with (payload/(table+".copy")).open("wb") as stream, db.cursor().copy(
                        f"COPY {table} TO STDOUT") as copy:
                    for block in copy:
                        stream.write(block)
        (payload/"counts.json").write_text(json.dumps(counts),encoding="ascii")
        with tarfile.open(OUT / "inputs.tar.gz", "w:gz", compresslevel=3) as bundle:
            bundle.add(payload, "import")
            bundle.add(tmp / "proofs.json", "proofs.json")
            for path in set(files):
                bundle.add(path, path.relative_to(DATA), recursive=False)
    print("Corpus prêt", len(cards), "dossiers,", (OUT / "inputs.tar.gz").stat().st_size, "octets")


if __name__ == "__main__":
    package()

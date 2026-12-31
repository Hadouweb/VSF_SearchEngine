"""Index documents, optionally loading a private bundle into an empty deployment."""
import argparse
import json
from pathlib import Path

from search.indexer import rebuild_index
from storage.discovery import connection
from storage.regional import OSM, OSM_TABLES


def install(folder):
    counts = json.loads((folder/"counts.json").read_bytes())
    with connection("osm") as db:
        db.execute("CREATE TABLE corpus.documents(id BIGINT PRIMARY KEY,document_json TEXT NOT NULL)")
        db.execute(OSM)
        with (folder/"corpus.jsonl").open(encoding="utf-8") as src, db.cursor().copy(
                "COPY corpus.documents FROM STDIN") as copy:
            for line in src:
                ident, doc = json.loads(line)
                copy.write_row((ident, json.dumps(doc, ensure_ascii=False)))
        if not counts["corpus"] or db.execute("SELECT count(*) FROM corpus.documents").fetchone()[0] != counts["corpus"]:
            raise ValueError("Corpus incomplet")
        for table in OSM_TABLES:
            with (folder/(table+".copy")).open("rb") as src, db.cursor().copy(
                    f"COPY {table} FROM STDIN") as copy:
                while block := src.read(65536):
                    copy.write(block)
            if db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] != counts[table]:
                raise ValueError("Index incomplet")
        if counts["meta"] != 1 or not counts["items"]:
            raise ValueError("Index vide")
        db.execute("SELECT setval(pg_get_serial_sequence('items','id'),max(id),true) FROM items")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path)
    args = parser.parse_args()
    if args.install:
        install(args.install)
    print(rebuild_index(), "références historiques")

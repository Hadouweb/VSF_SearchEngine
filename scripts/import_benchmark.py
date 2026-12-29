import json
from pathlib import Path

from storage.database import initialize_database, get_statistics
from storage.document_repository import (
    initialize_repository,
    save_document
)
from search.indexer import rebuild_index


ROOT = Path(__file__).resolve().parents[1]

REPORT = (
    ROOT
    / "benchmarks/results/real_extraction_benchmark.json"
)


def main():

    initialize_database()
    initialize_repository()

    report = json.loads(
        REPORT.read_text(encoding="utf-8-sig")
    )

    imported = 0

    for result in report["results"]:

        if not result.get("success"):
            continue

        doc = result.get("document")

        if not doc:
            continue

        document_id = save_document(doc)

        imported += 1

        print(
            f"[DOCUMENT {document_id}] "
            f"{doc.get('title') or doc['url']}"
        )

    print(f"Imported: {imported}")

    rebuild_index()

    print(json.dumps(
        get_statistics(),
        indent=2
    ))


if __name__ == "__main__":
    main()
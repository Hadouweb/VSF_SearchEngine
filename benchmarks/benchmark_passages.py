import gzip
import json
import sqlite3
import time

from pathlib import Path
from collections import Counter
from contextlib import closing

from extraction.document_preparer import (
    prepare_document
)

from extraction.semantic.passage_extractor import (
    PassageExtractor
)


ROOT = Path(__file__).resolve().parents[1]

DATABASE = ROOT / "data/database/documents.db"

OUTPUT = ROOT / "benchmarks/results/passages"

DOCUMENT_IDS = [29, 37, 45, 163, 177, 184]


def load_prepared_html(row, document):

    raw_path = row["raw_file_path"]

    if not raw_path:
        return None

    path = Path(raw_path)

    if not path.is_absolute():
        path = ROOT / path

    if not path.exists():
        path = ROOT / "data/raw" / raw_path

    if not path.exists():
        return None

    raw = path.read_bytes()

    if raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)

    return prepare_document(
        raw,
        document.get("mime_type") or
        document.get("document_type"),
        document.get("full_content") or
        document.get("content")
    )


def main():

    OUTPUT.mkdir(
        parents=True,
        exist_ok=True
    )

    extractor = PassageExtractor()

    summaries = []

    start = time.perf_counter()

    with closing(sqlite3.connect(
        DATABASE.resolve().as_uri() + "?mode=ro",
        uri=True
    )) as connection:

        connection.row_factory = sqlite3.Row

        for document_id in DOCUMENT_IDS:

            doc_start = time.perf_counter()

            row = connection.execute("""
                SELECT *
                FROM documents
                WHERE id=?
            """, (document_id,)).fetchone()

            if not row:

                print("Missing document:", document_id)

                continue

            document = json.loads(
                row["document_json"]
            )

            preparation_error = None

            try:

                prepared_html = load_prepared_html(
                    row,
                    document
                )

            except Exception as error:

                prepared_html = None

                preparation_error = str(error)

            result = extractor.extract(
                document,
                prepared_html
            )

            passages = result["passages"]

            source_counts = Counter()

            source_concepts = {}

            for passage in passages:

                for source in passage["sources"]:

                    source_counts[source] += 1

                    source_concepts.setdefault(
                        source, set()
                    ).update(
                        passage["concepts"]
                    )

            ranked = sorted(
                passages,
                key=lambda passage: -passage["score"]
            )

            summary = {
                "document_id": document_id,
                "title": document.get("title"),
                "html_available": bool(prepared_html),
                "preparation_error": preparation_error,
                "total_passages": result["total_passages"],
                "passages_with_matches": (
                    result["passages_with_matches"]
                ),
                "concept_count": len(result["concepts"]),
                "concepts": result["concepts"],
                "source_counts": dict(source_counts),
                "source_concepts": {
                    source: sorted(concepts)
                    for source, concepts
                    in source_concepts.items()
                },
                "duration_ms": round(
                    (time.perf_counter() - doc_start)
                    * 1000, 2
                )
            }

            summaries.append(summary)

            (OUTPUT / f"{document_id}.json").write_text(
                json.dumps({
                    **summary,
                    "passages": passages
                }, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )

            lines = [
                document.get("title") or "",
                "=" * 70,
                ""
            ]

            for passage in ranked:

                if not passage["has_matches"]:
                    continue

                lines.extend([
                    f"SCORE: {passage['score']}",
                    "SOURCES: " + ", ".join(
                        passage["sources"]
                    ),
                    "SECTION: " + passage["section"],
                    "CONCEPTS: " + ", ".join(
                        passage["concepts"]
                    ),
                    "VALUES: " + ", ".join(
                        value["value"]
                        for value in passage["values"]
                    ),
                    passage["text"],
                    "-" * 70,
                    ""
                ])

            (OUTPUT / f"{document_id}.txt").write_text(
                "\n".join(lines),
                encoding="utf-8"
            )

            print("\nDOCUMENT", document_id)

            print(json.dumps(
                summary,
                ensure_ascii=False,
                indent=2
            ), flush=True)

    final = {
        "documents": len(summaries),
        "total_passages": sum(
            item["total_passages"]
            for item in summaries
        ),
        "passages_with_matches": sum(
            item["passages_with_matches"]
            for item in summaries
        ),
        "duration_seconds": round(
            time.perf_counter() - start, 3
        ),
        "documents_summary": summaries
    }

    (OUTPUT / "summary.json").write_text(
        json.dumps(
            final,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("\nFINAL SUMMARY")

    print(json.dumps(
        final,
        ensure_ascii=False,
        indent=2
    ))


if __name__ == "__main__":
    main()

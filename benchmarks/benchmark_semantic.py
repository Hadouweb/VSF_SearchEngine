import json
import sqlite3
import time

from pathlib import Path
from collections import Counter
from contextlib import closing

from extraction.semantic.concept_matcher import (
    ConceptMatcher
)


ROOT = Path(__file__).resolve().parents[1]

DATABASE = ROOT / "data/database/documents.db"

OUTPUT = ROOT / "benchmarks/results/semantic"

REFERENCE_IDS = {29, 37, 45, 163, 177, 184}


def main():

    OUTPUT.mkdir(parents=True, exist_ok=True)

    start = time.perf_counter()

    matcher = ConceptMatcher()

    print("\nDICTIONARY STATISTICS")

    print(json.dumps(
        matcher.statistics(),
        indent=2
    ))

    documents = 0
    relevant_documents = 0
    total_characters = 0
    total_matches = 0
    matching_seconds = 0

    concept_counts = Counter()
    category_counts = Counter()

    reference_results = []

    with closing(sqlite3.connect(
        DATABASE.resolve().as_uri() + "?mode=ro",
        uri=True
    )) as connection:

        connection.row_factory = sqlite3.Row

        cursor = connection.execute("""
            SELECT id, document_json
            FROM documents
            WHERE document_json IS NOT NULL
            ORDER BY id
        """)

        for row in cursor:

            document = json.loads(
                row["document_json"]
            )

            text = document.get("content") or ""

            documents += 1
            total_characters += len(text)

            match_start = time.perf_counter()

            result = matcher.summarize(text)

            matching_seconds += (
                time.perf_counter() - match_start
            )

            total_matches += result["match_count"]

            if result["match_count"]:
                relevant_documents += 1

            concept_counts.update(
                result["concepts"]
            )

            category_counts.update(
                result["categories"]
            )

            if row["id"] in REFERENCE_IDS:

                reference = {
                    "document_id": row["id"],
                    "title": document.get("title"),
                    "url": document.get("url"),
                    "text_characters": len(text),
                    **result
                }

                reference_results.append(reference)

                print(
                    f"\nREFERENCE {row['id']}: "
                    f"{result['match_count']} matches | "
                    f"{result['concept_count']} concepts",
                    flush=True
                )

                print(
                    json.dumps(
                        result["concepts"],
                        ensure_ascii=False
                    ),
                    flush=True
                )

            if documents % 100 == 0:

                print(
                    f"Processed: {documents} | "
                    f"Matches: {total_matches}",
                    flush=True
                )

    elapsed = time.perf_counter() - start

    summary = {
        "dictionary": matcher.statistics(),
        "documents": documents,
        "documents_with_matches": relevant_documents,
        "total_characters": total_characters,
        "total_matches": total_matches,
        "duration_seconds": round(elapsed, 3),
        "matching_seconds": round(
            matching_seconds, 3
        ),
        "average_matching_ms": round(
            matching_seconds * 1000 / max(documents, 1),
            3
        ),
        "documents_per_second": round(
            documents / max(elapsed, 0.001), 2
        ),
        "concept_counts": dict(
            concept_counts.most_common()
        ),
        "category_counts": dict(
            category_counts.most_common()
        )
    }

    (OUTPUT / "summary.json").write_text(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    (OUTPUT / "references.json").write_text(
        json.dumps(
            reference_results,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("\nFINAL SUMMARY")

    print(json.dumps(
        summary,
        ensure_ascii=False,
        indent=2
    ))


if __name__ == "__main__":
    main()

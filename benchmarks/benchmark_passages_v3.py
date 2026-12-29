import json
import sqlite3
import time
import shutil

from pathlib import Path
from collections import Counter
from contextlib import closing
from urllib.parse import urlparse

from benchmarks.benchmark_passages import (
    load_prepared_html
)

from extraction.semantic.passage_extractor_v3 import (
    PassageExtractorV3
)

from extraction.semantic.domain_frequency import (
    DomainFrequency
)


ROOT = Path(__file__).resolve().parents[1]

DATABASE = ROOT / "data/database/documents.db"

OUTPUT = ROOT / "benchmarks/results/passages_v3"

REFERENCE_IDS = {29, 37, 45, 163, 177, 184}


def save_json(path, data):

    path.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )


def main():

    OUTPUT.mkdir(
        parents=True,
        exist_ok=True
    )

    cache = OUTPUT / "cache"

    if cache.exists():

        shutil.rmtree(cache)

    cache.mkdir()

    extractor = PassageExtractorV3()

    frequency = DomainFrequency()

    statistics = Counter()

    document_types = Counter()

    errors = []

    documents = []

    start = time.perf_counter()

    print("\nPASS 1 - EXTRACTION")

    with closing(sqlite3.connect(
        DATABASE.resolve().as_uri() + "?mode=ro",
        uri=True
    )) as connection:

        connection.row_factory = sqlite3.Row

        cursor = connection.execute("""
            SELECT *
            FROM documents
            WHERE document_json IS NOT NULL
            ORDER BY id
        """)

        for row in cursor:

            document_id = row["id"]

            try:

                document = json.loads(
                    row["document_json"]
                )

                domain = (
                    document.get("domain")
                    or urlparse(
                        document.get("url") or ""
                    ).hostname
                    or "unknown"
                )

                prepared_html = None

                try:

                    prepared_html = (
                        load_prepared_html(
                            row,
                            document
                        )
                    )

                except Exception as error:

                    statistics[
                        "preparation_errors"
                    ] += 1

                    errors.append({
                        "document_id": document_id,
                        "stage": "preparation",
                        "error": str(error)
                    })

                if prepared_html:

                    statistics[
                        "prepared_documents"
                    ] += 1

                result = extractor.extract(
                    document,
                    prepared_html
                )

                frequency.register_document(
                    domain,
                    result["passages"]
                )

                statistics["documents"] += 1

                statistics["passages"] += (
                    result["total_passages"]
                )

                statistics["groups"] += (
                    result["group_count"]
                )

                statistics["technical_passages"] += (
                    result["technical_passages"]
                )

                statistics["structured_entities"] += (
                    len(result["structured_entities"])
                )

                document_types[
                    document.get("document_type")
                    or "unknown"
                ] += 1

                result["document_id"] = document_id

                result["domain"] = domain

                result["title"] = document.get(
                    "title"
                )

                result["url"] = document.get(
                    "url"
                )

                # Groups are rebuilt during pass 2.
                result.pop("groups", None)

                path = cache / f"{document_id}.json"

                save_json(path, result)

                documents.append(path)

            except Exception as error:

                statistics["extraction_errors"] += 1

                errors.append({
                    "document_id": document_id,
                    "stage": "extraction",
                    "error": str(error)
                })

            if statistics["documents"] % 100 == 0:

                print(
                    "Documents:",
                    statistics["documents"],
                    "| Passages:",
                    statistics["passages"],
                    "| Time:",
                    round(
                        time.perf_counter() - start,
                        1
                    ),
                    "s",
                    flush=True
                )

    pass1_seconds = (
        time.perf_counter() - start
    )

    print("\nPASS 2 - DOMAIN FREQUENCY")

    references = []

    for index, path in enumerate(documents, 1):

        result = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )

        result = extractor.apply_domain_frequency(
            result,
            result["domain"],
            frequency
        )

        repeated = sum(
            passage["domain_frequency"]["repeated"]
            for passage in result["passages"]
        )

        statistics["repeated_passages"] += (
            repeated
        )

        statistics["penalized_passages"] += sum(
            passage["score"]
            < passage["original_score"]
            for passage in result["passages"]
        )

        ranked = sorted(
            result["groups"],
            key=lambda group: (
                -group["representative"]["score"]
            )
        )

        if result["document_id"] in REFERENCE_IDS:

            document_id = result["document_id"]

            save_json(
                OUTPUT / f"{document_id}.json",
                result
            )

            lines = [
                result["title"] or "",
                "=" * 70,
                ""
            ]

            for group in ranked:

                passage = group["representative"]

                if not passage["has_matches"]:
                    continue

                lines.extend([
                    f"SCORE: {passage['score']}",
                    "SOURCES: " + ", ".join(
                        group["sources"]
                    ),
                    "SECTION: " + passage["section"],
                    "CONCEPTS: " + ", ".join(
                        passage["concepts"]
                    ),
                    "VALUES: " + ", ".join(
                        value["value"]
                        for value in passage["values"]
                    ),
                    f"VARIANTS: {group['variant_count']}",
                    "FREQUENCY: " + str(round(
                        passage["domain_frequency"][
                            "frequency"
                        ] * 100,
                        1
                    )) + "%",
                    "TECHNICAL: " + ", ".join(
                        passage["technical"]["reasons"]
                    ),
                    passage["text"],
                    "-" * 70,
                    ""
                ])

            (OUTPUT / f"{document_id}.txt").write_text(
                "\n".join(lines),
                encoding="utf-8"
            )

            references.append({
                "document_id": document_id,
                "passages": result["total_passages"],
                "groups": result["group_count"],
                "technical": result["technical_passages"],
                "repeated": repeated,
                "entities": len(
                    result["structured_entities"]
                )
            })

        if index % 100 == 0:

            print(
                "Ranked:",
                index,
                "/",
                len(documents),
                flush=True
            )

    elapsed = time.perf_counter() - start

    cache_bytes = sum(
        path.stat().st_size
        for path in cache.glob("*.json")
    )

    summary = {
        **dict(statistics),
        "domains": len(
            frequency.document_counts
        ),
        "document_types": dict(document_types),
        "pass1_seconds": round(
            pass1_seconds, 2
        ),
        "total_seconds": round(
            elapsed, 2
        ),
        "documents_per_minute": round(
            statistics["documents"] * 60
            / max(elapsed, 0.001),
            2
        ),
        "cache_mib": round(
            cache_bytes / 1048576,
            2
        ),
        "references": references,
        "errors": errors
    }

    save_json(
        OUTPUT / "summary.json",
        summary
    )

    print("\nFINAL SUMMARY")

    print(json.dumps(
        summary,
        ensure_ascii=False,
        indent=2
    ))


if __name__ == "__main__":

    main()

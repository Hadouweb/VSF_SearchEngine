import json
import sqlite3
import time

from pathlib import Path
from collections import Counter
from contextlib import closing

from extraction.semantic.passage_extractor_v4 import (
    PassageExtractorV4
)


ROOT = Path(__file__).resolve().parents[1]

DATABASE = ROOT / "data/database/documents.db"

CACHE = ROOT / "benchmarks/results/passages_v3/cache"

OUTPUT = ROOT / "benchmarks/results/passages_v4"

REFERENCE_IDS = {29, 37, 45, 163, 177, 184}


def save_json(path, data, compact=False):

    options = (
        {"separators": (",", ":")}
        if compact else {"indent": 2}
    )

    path.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            **options
        ),
        encoding="utf-8"
    )


def main():

    if not CACHE.is_dir():

        raise RuntimeError(
            "V3 cache directory not found"
        )

    OUTPUT.mkdir(
        parents=True,
        exist_ok=True
    )

    run_output = OUTPUT / time.strftime(
        "%Y%m%d_%H%M%S"
    )

    run_output.mkdir(exist_ok=False)

    compact_directory = run_output / "compact"

    compact_directory.mkdir()

    extractor = PassageExtractorV4()

    statistics = Counter()

    flags = Counter()

    entity_roles = Counter()

    errors = []

    references = []

    paths = sorted(
        CACHE.glob("*.json"),
        key=lambda path: int(path.stem)
    )

    start = time.perf_counter()

    with closing(sqlite3.connect(
        DATABASE.resolve().as_uri() + "?mode=ro",
        uri=True
    )) as connection:

        for index, path in enumerate(paths, 1):

            document_id = int(path.stem)

            try:

                row = connection.execute(
                    """
                    SELECT document_json
                    FROM documents
                    WHERE id = ?
                    """,
                    (document_id,)
                ).fetchone()

                if not row:
                    raise RuntimeError(
                        "Document not found"
                    )

                document = json.loads(row[0])

                result = json.loads(
                    path.read_text(
                        encoding="utf-8"
                    )
                )

                result = extractor.enrich(
                    result,
                    document
                )

                compact = extractor.compact(result)

                stats = compact["statistics"]

                statistics["documents"] += 1

                statistics.update(stats)

                for passage in result["passages"]:

                    flags.update(
                        passage["context_flags"]
                    )

                for entity in result["structured_entities"]:

                    entity_roles[entity["role"]] += 1

                save_json(
                    compact_directory / path.name,
                    compact,
                    compact=True
                )

                if document_id in REFERENCE_IDS:

                    save_json(
                        run_output / path.name,
                        compact
                    )

                    lines = [
                        compact["title"] or "",
                        "=" * 70,
                        "",
                        "STRUCTURED ENTITIES",
                        ""
                    ]

                    for entity in compact["entities"]:

                        if entity["role"] == "document_metadata":
                            continue

                        lines.append(
                            json.dumps(
                                entity,
                                ensure_ascii=False
                            )
                        )

                    lines.extend([
                        "",
                        "=" * 70,
                        "DOCUMENTARY PASSAGES",
                        ""
                    ])

                    for passage in compact["passages"]:

                        lines.extend([
                            f"SCORE: {passage['score']}",
                            "CONCEPTS: " + ", ".join(
                                passage["concepts"]
                            ),
                            "VALUES: " + ", ".join(
                                v["value"]
                                for v in passage["values"]
                            ),
                            "FLAGS: " + ", ".join(
                                passage["flags"]
                            ),
                            passage["text"],
                            "-" * 70,
                            ""
                        ])

                    (
                        run_output / f"{document_id}.txt"
                    ).write_text(
                        "\n".join(lines),
                        encoding="utf-8"
                    )

                    references.append({
                        "document_id": document_id,
                        **stats
                    })

            except Exception as error:

                errors.append({
                    "document_id": document_id,
                    "error": str(error)
                })

            if index % 100 == 0:

                print(
                    "Documents:", index,
                    "/", len(paths),
                    "| Time:",
                    round(
                        time.perf_counter() - start,
                        1
                    ),
                    "s",
                    flush=True
                )

    elapsed = time.perf_counter() - start

    compact_bytes = sum(
        path.stat().st_size
        for path in compact_directory.glob("*.json")
    )

    cache_bytes = sum(
        path.stat().st_size
        for path in paths
    )

    summary = {
        **dict(statistics),
        "input_documents": len(paths),
        "duration_seconds": round(elapsed, 2),
        "documents_per_minute": round(
            statistics["documents"] * 60
            / max(elapsed, 0.001),
            2
        ),
        "v3_cache_mib": round(
            cache_bytes / 1048576,
            2
        ),
        "v4_compact_mib": round(
            compact_bytes / 1048576,
            2
        ),
        "context_flags": dict(flags),
        "entity_roles": dict(entity_roles),
        "references": references,
        "errors": errors
    }

    save_json(
        run_output / "summary.json",
        summary
    )

    print(json.dumps(
        summary,
        ensure_ascii=False,
        indent=2
    ))

    print("\nOUTPUT:", run_output)


if __name__ == "__main__":

    main()

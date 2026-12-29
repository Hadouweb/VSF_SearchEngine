import json
import math
import sqlite3
import time
import hashlib

from pathlib import Path
from contextlib import closing
from collections import Counter

from storage.passage_repository import (
    initialize_database,
    get_connection,
    get_statistics,
    DATABASE
)


ROOT = Path(__file__).resolve().parents[1]

SOURCE_DATABASE = (
    ROOT / "data/database/documents.db"
)

V4_DIRECTORY = (
    ROOT / "benchmarks/results/passages_v4"
)


def encode(value):

    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":")
    )


def find_latest_export():

    runs = sorted(
        (
            path for path in V4_DIRECTORY.iterdir()
            if path.is_dir()
            and (path / "compact").is_dir()
            and (path / "summary.json").is_file()
        ),
        key=lambda path: path.name,
        reverse=True
    )

    if not runs:
        raise RuntimeError("No completed V4 export found")

    return runs[0] / "compact"


def extract_coordinates(properties):

    geo = properties.get("geo")

    if not isinstance(geo, dict):
        return None, None

    try:

        latitude = float(geo["latitude"])

        longitude = float(geo["longitude"])

        if (
            math.isfinite(latitude)
            and math.isfinite(longitude)
            and -90 <= latitude <= 90
            and -180 <= longitude <= 180
        ):
            return latitude, longitude

    except (ValueError, TypeError, KeyError):
        pass

    return None, None


def main():

    initialize_database()

    directory = find_latest_export()

    paths = sorted(
        directory.glob("*.json"),
        key=lambda path: int(path.stem)
    )

    print("SOURCE:", directory)
    print("DOCUMENTS:", len(paths))

    start = time.perf_counter()

    statistics = Counter()

    errors = []

    with closing(sqlite3.connect(
        SOURCE_DATABASE.resolve().as_uri() + "?mode=ro",
        uri=True
    )) as source:

        for index, path in enumerate(paths, 1):

            document_id = int(path.stem)

            try:

                raw = path.read_bytes()

                document = json.loads(raw)

                row = source.execute(
                    """
                    SELECT language, document_type
                    FROM documents
                    WHERE id = ?
                    """,
                    (document_id,)
                ).fetchone()

                if row is None:
                    raise RuntimeError("Source document missing")

                with get_connection() as connection:

                    connection.execute(
                        """
                        INSERT INTO documents (
                            id, url, title, domain,
                            language, document_type,
                            source_hash
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET
                            url = excluded.url,
                            title = excluded.title,
                            domain = excluded.domain,
                            language = excluded.language,
                            document_type = excluded.document_type,
                            source_hash = excluded.source_hash,
                            imported_at = CURRENT_TIMESTAMP
                        """,
                        (
                            document_id,
                            document["url"],
                            document.get("title"),
                            document.get("domain"),
                            row[0],
                            row[1],
                            hashlib.sha256(raw).hexdigest()
                        )
                    )

                    connection.execute(
                        "DELETE FROM passages WHERE document_id = ?",
                        (document_id,)
                    )

                    connection.execute(
                        "DELETE FROM entities WHERE document_id = ?",
                        (document_id,)
                    )

                    passage_count = 0

                    entity_count = 0

                    geo_count = 0

                    for passage in document["passages"]:

                        cursor = connection.execute(
                            """
                            INSERT INTO passages (
                                document_id,
                                source_passage_id,
                                text,
                                score,
                                sections_json,
                                values_json,
                                flags_json,
                                sources_json
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                document_id,
                                passage["id"],
                                passage["text"],
                                passage["score"],
                                encode(passage.get("sections", [])),
                                encode(passage.get("values", [])),
                                encode(passage.get("flags", [])),
                                encode(passage.get("sources", []))
                            )
                        )

                        passage_id = cursor.lastrowid

                        connection.executemany(
                            """
                            INSERT INTO passage_concepts (
                                passage_id, concept
                            )
                            VALUES (?, ?)
                            """,
                            [
                                (passage_id, concept)
                                for concept in sorted(
                                    set(passage.get("concepts", []))
                                )
                            ]
                        )

                        passage_count += 1

                    for entity in document["entities"]:

                        properties = entity.get("properties", {})

                        latitude, longitude = extract_coordinates(
                            properties
                        )

                        name = properties.get("name")

                        if name is not None and not isinstance(name, str):
                            name = encode(name)

                        connection.execute(
                            """
                            INSERT INTO entities (
                                document_id,
                                entity_identifier,
                                name,
                                role,
                                types_json,
                                path_json,
                                properties_json,
                                latitude,
                                longitude
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                document_id,
                                entity.get("entity_id"),
                                name,
                                entity.get("role"),
                                encode(entity.get("types", [])),
                                encode(entity.get("path", [])),
                                encode(properties),
                                latitude,
                                longitude
                            )
                        )

                        entity_count += 1

                        if latitude is not None:
                            geo_count += 1

                statistics["documents"] += 1
                statistics["passages"] += passage_count
                statistics["entities"] += entity_count
                statistics["geo_entities"] += geo_count

            except Exception as error:

                errors.append({
                    "document_id": document_id,
                    "error": str(error)
                })

            if index % 100 == 0:

                print(
                    "Imported:", index, "/", len(paths),
                    "| Passages:", statistics["passages"],
                    "| Time:", round(time.perf_counter() - start, 2),
                    "s",
                    flush=True
                )

    with get_connection() as connection:

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        foreign_key_errors = len(
            connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()
        )

        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    elapsed = time.perf_counter() - start

    summary = {
        "imported": dict(statistics),
        "database": get_statistics(),
        "duration_seconds": round(elapsed, 2),
        "database_mib": round(
            DATABASE.stat().st_size / 1048576,
            2
        ),
        "integrity": integrity,
        "foreign_key_errors": foreign_key_errors,
        "errors": errors
    }

    print("\nFINAL SUMMARY")

    print(json.dumps(
        summary,
        ensure_ascii=False,
        indent=2
    ))


if __name__ == "__main__":

    main()

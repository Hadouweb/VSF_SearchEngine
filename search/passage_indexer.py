import json
import time
import requests

from collections import defaultdict

from storage.passage_repository import get_connection


BASE_URL = "http://127.0.0.1:7700"

INDEX = "passages"

BATCH_SIZE = 1000

SESSION = requests.Session()


def request(method, path, **kwargs):

    response = SESSION.request(
        method,
        BASE_URL + path,
        timeout=120,
        **kwargs
    )

    response.raise_for_status()

    return response.json()


def wait_task(task, timeout=600):

    task_id = task["taskUid"]

    start = time.monotonic()

    while True:

        result = request(
            "GET",
            f"/tasks/{task_id}"
        )

        status = result["status"]

        if status == "succeeded":
            return result

        if status in {"failed", "canceled"}:
            raise RuntimeError(result)

        if time.monotonic() - start > timeout:
            raise TimeoutError(task_id)

        time.sleep(0.25)


def initialize_index():

    response = SESSION.get(
        BASE_URL + f"/indexes/{INDEX}",
        timeout=30
    )

    if response.status_code == 404:

        wait_task(request(
            "POST",
            "/indexes",
            json={
                "uid": INDEX,
                "primaryKey": "id"
            }
        ))

    else:

        response.raise_for_status()

        if response.json()["primaryKey"] != "id":
            raise RuntimeError("Unexpected primary key")

    settings = {

        "searchableAttributes": [
            "text",
            "place_names",
            "localities",
            "title",
            "sections",
            "concepts"
        ],

        "filterableAttributes": [
            "document_id",
            "domain",
            "language",
            "document_type",
            "concepts",
            "flags",
            "localities"
        ],

        "sortableAttributes": [
            "score"
        ],

        "rankingRules": [
            "words",
            "typo",
            "proximity",
            "attribute",
            "sort",
            "exactness",
            "score:desc"
        ],

        "pagination": {
            "maxTotalHits": 10000
        }
    }

    wait_task(request(
        "PATCH",
        f"/indexes/{INDEX}/settings",
        json=settings
    ))


def load_document_context(connection):

    context = defaultdict(
        lambda: {
            "place_names": set(),
            "localities": set()
        }
    )

    rows = connection.execute("""
        SELECT document_id, name, properties_json
        FROM entities
        WHERE role = 'main_place_candidate'
    """)

    for row in rows:

        item = context[row["document_id"]]

        if row["name"]:
            item["place_names"].add(row["name"])

        properties = json.loads(
            row["properties_json"] or "{}"
        )

        addresses = properties.get("address") or []

        if isinstance(addresses, dict):
            addresses = [addresses]

        if not isinstance(addresses, list):
            continue

        for address in addresses:

            if not isinstance(address, dict):
                continue

            locality = address.get("addressLocality")

            if isinstance(locality, str):
                item["localities"].add(locality)

    return context


def iter_batches():

    with get_connection() as connection:

        context = load_document_context(connection)

        concepts = defaultdict(list)

        for row in connection.execute("""
            SELECT passage_id, concept
            FROM passage_concepts
        """):

            concepts[row["passage_id"]].append(
                row["concept"]
            )

        cursor = connection.execute("""
            SELECT
                p.*,
                d.title,
                d.url,
                d.domain,
                d.language,
                d.document_type
            FROM passages p
            JOIN documents d ON d.id = p.document_id
            ORDER BY p.id
        """)

        while True:

            rows = cursor.fetchmany(BATCH_SIZE)

            if not rows:
                break

            batch = []

            for row in rows:

                item = context[row["document_id"]]

                batch.append({
                    "id": row["id"],
                    "document_id": row["document_id"],
                    "source_passage_id": row["source_passage_id"],
                    "text": row["text"],
                    "title": row["title"] or "",
                    "url": row["url"],
                    "domain": row["domain"],
                    "language": row["language"],
                    "document_type": row["document_type"],
                    "score": row["score"],
                    "place_names": sorted(item["place_names"]),
                    "localities": sorted(item["localities"]),
                    "concepts": concepts[row["id"]],
                    "sections": json.loads(
                        row["sections_json"] or "[]"
                    ),
                    "values": json.loads(
                        row["values_json"] or "[]"
                    ),
                    "flags": json.loads(
                        row["flags_json"] or "[]"
                    ),
                    "sources": json.loads(
                        row["sources_json"] or "[]"
                    )
                })

            yield batch


def rebuild_index():

    start = time.perf_counter()

    initialize_index()

    # Clear only the derived passages index.
    # SQLite and the documents index remain unchanged.

    wait_task(request(
        "DELETE",
        f"/indexes/{INDEX}/documents"
    ))

    total = 0

    for batch in iter_batches():

        task = request(
            "POST",
            f"/indexes/{INDEX}/documents",
            json=batch
        )

        wait_task(task)

        total += len(batch)

        print(
            "Indexed:", total,
            "| Time:",
            round(time.perf_counter() - start, 2),
            "s",
            flush=True
        )

    elapsed = time.perf_counter() - start

    stats = request(
        "GET",
        f"/indexes/{INDEX}/stats"
    )

    summary = {
        "submitted_passages": total,
        "indexed_passages": stats["numberOfDocuments"],
        "duration_seconds": round(elapsed, 2),
        "passages_per_second": round(
            total / max(elapsed, 0.001), 2
        ),
        "is_indexing": stats["isIndexing"]
    }

    print("\nFINAL SUMMARY")

    print(json.dumps(summary, indent=2))

    if total != stats["numberOfDocuments"]:
        raise RuntimeError("Index count mismatch")


if __name__ == "__main__":

    rebuild_index()

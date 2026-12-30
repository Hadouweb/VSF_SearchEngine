import json
from collections import defaultdict

from storage import discovery
from storage.passage_repository import get_connection

BATCH_SIZE = 1000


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
    discovery.initialize()
    count = 0
    with discovery.connection() as db:
        db.execute("DELETE FROM discovery.items WHERE family='passage'")
        for rows in iter_batches():
            for r in rows:
                r["text"] = r["text"][:300]
                for key in ("sections", "values", "flags", "sources"):
                    r.pop(key)
            discovery.write(db, "passage", rows)
            count += len(rows)
    return count


if __name__ == "__main__":
    print(rebuild_index())

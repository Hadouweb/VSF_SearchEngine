from pathlib import Path
from urllib.parse import unquote, urlsplit

import requests
import yaml

from storage.document_repository import iter_documents
from storage.database import get_connection


ROOT = Path(__file__).resolve().parents[1]

CONFIG = yaml.safe_load(
    (ROOT / "config/settings.yaml").read_text(
        encoding="utf-8-sig"
    )
)

BASE_URL = CONFIG["search"]["url"].rstrip("/")
INDEX = CONFIG["search"]["index_name"]


def request(method, path, **kwargs):

    response = requests.request(
        method,
        BASE_URL + path,
        timeout=60,
        **kwargs
    )

    response.raise_for_status()

    return response.json()


def wait_task(task):

    import time

    uid = task["taskUid"]
    deadline = time.monotonic() + 180

    while time.monotonic() < deadline:

        result = request("GET", f"/tasks/{uid}")

        status = result["status"]

        if status == "succeeded":
            return result

        if status in ("failed", "canceled"):
            raise RuntimeError(str(result))

        time.sleep(0.25)

    raise TimeoutError(f"Index task {uid} timed out")


def initialize_index():

    response = requests.get(
        f"{BASE_URL}/indexes/{INDEX}",
        timeout=10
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

    settings = {
        "searchableAttributes": [
            "title",
            "description",
            "localities",
            "addresses",
            "content",
            "full_content",
            "url",
            "domain"
        ],
        "filterableAttributes": [
            "language",
            "document_type",
            "domain",
            "categories"
        ],
        "sortableAttributes": [
            "relevance_score"
        ],
        "displayedAttributes": [
            "id", "url", "domain", "title",
            "description", "content", "language",
            "document_type", "categories",
            "relevance_score", "coordinates",
            "localities", "addresses"
        ]
    }

    wait_task(request(
        "PATCH",
        f"/indexes/{INDEX}/settings",
        json=settings
    ))


def to_index_document(doc):

    title = doc.get("title")

    if not title:

        title = unquote(
            urlsplit(doc["url"]).path.rsplit("/", 1)[-1]
        ) or doc["domain"]

    addresses = doc.get("addresses", [])

    return {
        "id": doc["id"],
        "url": doc["url"],
        "domain": doc["domain"],
        "title": title,
        "description": doc.get("description") or "",
        "content": doc.get("content") or "",
        "full_content": doc.get("full_content") or "",
        "language": doc.get("language") or "unknown",
        "document_type": doc.get("document_type") or "unknown",
        "categories": doc.get("categories", []),
        "relevance_score": doc.get("relevance_score", 0),
        "coordinates": doc.get("coordinates", []),
        "localities": [
            str(a["locality"])
            for a in addresses if a.get("locality")
        ],
        "addresses": [
            " ".join(
                str(v) for v in a.values() if v
            )
            for a in addresses
        ]
    }


def index_batch(documents):

    if not documents:
        return 0

    wait_task(request(
        "POST",
        f"/indexes/{INDEX}/documents",
        json=[
            to_index_document(doc)
            for doc in documents
        ]
    ))

    with get_connection() as conn:

        conn.executemany(
            """
            UPDATE documents
            SET indexed_at=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            [(doc["id"],) for doc in documents]
        )

    return len(documents)


def rebuild_index():

    initialize_index()

    count = 0
    batch = []

    for doc in iter_documents():

        batch.append(doc)

        if len(batch) >= 100:

            count += index_batch(batch)
            batch = []

    count += index_batch(batch)

    print(f"Indexed documents: {count}")

    return count


if __name__ == "__main__":
    rebuild_index()
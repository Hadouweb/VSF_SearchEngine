import json
import requests
import time


BASE_URL = "http://127.0.0.1:7700"

INDEX = "passages"

SESSION = requests.Session()


def search_passages(
    query="",
    concepts=None,
    language=None,
    domain=None,
    document_type=None,
    document_id=None,
    limit=20,
    offset=0,
    strict=True
):

    filters = []

    for concept in concepts or []:

        filters.append(
            "concepts = " + json.dumps(
                concept, ensure_ascii=False
            )
        )

    for field, value in [
        ("language", language),
        ("domain", domain),
        ("document_type", document_type)
    ]:

        if value is not None:

            filters.append(
                field + " = " + json.dumps(
                    value, ensure_ascii=False
                )
            )

    if document_id is not None:

        filters.append(
            f"document_id = {int(document_id)}"
        )

    payload = {
        "q": query,
        "limit": min(max(int(limit), 1), 100),
        "offset": max(int(offset), 0),
        "matchingStrategy": "all" if strict else "last",
        "showRankingScore": True,
        "attributesToHighlight": [
            "text",
            "title"
        ]
    }

    if filters:
        payload["filter"] = filters

    start = time.perf_counter()

    response = SESSION.post(
        BASE_URL + f"/indexes/{INDEX}/search",
        json=payload,
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    result["client_duration_ms"] = round(
        (time.perf_counter() - start) * 1000,
        3
    )

    return result

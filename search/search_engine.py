import json

from search.indexer import request, INDEX


def search_documents(
    query="",
    language=None,
    document_type=None,
    domain=None,
    category=None,
    limit=20,
    offset=0
):

    filters = []

    for field, value in [
        ("language", language),
        ("document_type", document_type),
        ("domain", domain),
        ("categories", category)
    ]:

        if value:

            filters.append(
                f"{field} = {json.dumps(value)}"
            )

    payload = {
        "q": query,
        "limit": min(max(limit, 1), 100),
        "offset": max(offset, 0),
        "attributesToCrop": ["content"],
        "cropLength": 55,
        "facets": [
            "language",
            "document_type",
            "domain",
            "categories"
        ]
    }

    if filters:
        payload["filter"] = filters

    if not query.strip():
        payload["sort"] = ["relevance_score:desc"]

    return request(
        "POST",
        f"/indexes/{INDEX}/search",
        json=payload
    )
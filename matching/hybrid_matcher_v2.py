import time

from collections import defaultdict

from matching.hybrid_matcher import (
    geographic_candidates,
    load_document,
    load_passages
)

from matching.name_matching import (
    normalize_name,
    distinctive_name,
    compare_names,
    mention_strength
)

from matching.evidence_ranker import (
    select_evidence,
    expected_concepts
)

from search.passage_search import search_passages


def match_place(place):

    start = time.perf_counter()

    name = place.get("name") or ""
    locality = place.get("locality") or ""

    candidates = defaultdict(
        lambda: {"geo": [], "text_hits": []}
    )

    for entity in geographic_candidates(
        place.get("latitude"),
        place.get("longitude")
    ):
        candidates[entity["document_id"]]["geo"].append(
            entity
        )

    key = distinctive_name(name)

    queries = [
        name,
        key,
        f"{key} {locality}".strip()
    ]

    if locality and not key:
        queries.append(locality)

    for query in dict.fromkeys(queries):

        if not query.strip():
            continue

        result = search_passages(
            query=query,
            limit=100,
            strict=True
        )

        for hit in result["hits"]:

            candidates[hit["document_id"]][
                "text_hits"
            ].append(hit)

    results = []

    for document_id, candidate in candidates.items():

        document = load_document(document_id)

        if not document:
            continue

        entities = [
            entity for entity in document["entities"]
            if entity["role"] in {
                "main_place_candidate",
                "other_place_candidate"
            }
        ]

        names = [
            entity["name"]
            for entity in entities
            if entity.get("name")
        ]

        similarity = max(
            (
                compare_names(name, other)
                for other in names
            ),
            default=0
        )

        title_similarity = compare_names(
            name,
            document.get("title")
        )

        distance = min(
            (
                entity["distance_m"]
                for entity in candidate["geo"]
            ),
            default=None
        )

        passages = load_passages(document_id)

        strongest_mention = max(
            (
                mention_strength(name, p["text"])
                for p in passages
            ),
            default=0
        )

        score = 0
        reasons = []

        if similarity >= 70:

            score += similarity * 0.45

            reasons.append(
                f"entity_name:{similarity}"
            )

        if distance is not None:

            if distance <= 25:
                score += 40

            elif distance <= 100:
                score += 30

            else:
                score += 15

            reasons.append(
                f"distance_m:{distance}"
            )

        if strongest_mention:
            score += strongest_mention * 0.15

        if title_similarity >= 80:
            score += 10

        if (
            similarity >= 75
            and distance is not None
            and distance <= 100
            and place.get("kind") != "service"
        ):
            relation = "same_place_candidate"

        elif (
            similarity >= 85
            and place.get("kind") != "service"
            and distance is None
        ):
            relation = "same_place_candidate"

        elif (
            distance is not None
            and distance <= 100
        ):
            relation = "related_facility_candidate"

        elif strongest_mention >= 65:
            relation = "direct_mention"

        else:
            relation = "geographic_context"

        document_result = {
            "document_id": document_id,
            "title": document["title"],
            "url": document["url"],
            "identity_score": round(
                min(100, score), 2
            ),
            "relation": relation,
            "distance_m": distance,
            "name_similarity": similarity,
            "reasons": reasons,
            "passages": passages
        }

        evidence = select_evidence(
            place,
            document_result
        )

        if not evidence:
            continue

        if relation == "direct_mention":

            evidence = [
                p for p in evidence
                if p["mention_strength"] > 0
            ]

        if not evidence:
            continue

        document_result["evidence"] = evidence

        document_result["relevance_score"] = max(
            p["relevance_score"]
            for p in evidence
        )

        document_result["evidence_count"] = len(
            evidence
        )

        document_result["ranking_score"] = round(
            0.4 * document_result["identity_score"]
            + 0.6 * document_result["relevance_score"],
            2
        )

        document_result.pop("passages")

        results.append(document_result)

    results.sort(
        key=lambda item: -item["ranking_score"]
    )

    return {
        "place": place,
        "candidate_documents": len(results),
        "duration_ms": round(
            (time.perf_counter() - start) * 1000,
            2
        ),
        "documents": results
    }

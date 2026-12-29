import json
import time
import random

from pathlib import Path
from collections import Counter

from matching.vsf_reader import (
    new_run_directory,
    get_place,
    iter_zone
)

from matching.hybrid_matcher_v2 import match_place


ROOT = Path(__file__).resolve().parents[1]

OUTPUT = None


REFERENCES = [
    ("spot", 150045),
    ("service", 82933),
    ("spot", 129821),
    ("spot", 667909),
    ("spot", 667907)
]


def main():
    global OUTPUT
    OUTPUT = new_run_directory("hybrid_matching_v2")
    print("Output:", OUTPUT)

    places = []

    for kind, place_id in REFERENCES:

        place = get_place(kind, place_id)

        if place:
            places.append(place)
        else:
            print("MISSING REFERENCE:", kind, place_id)

    selected = {
        (p["kind"], p["id"])
        for p in places
    }

    zone = [
        place for place in iter_zone()
        if (place["kind"], place["id"]) not in selected
        and place.get("name")
    ]

    rng = random.Random(42)

    rng.shuffle(zone)

    places.extend(
        zone[:max(0, 20 - len(places))]
    )

    reports = []

    relations = Counter()

    start = time.perf_counter()

    for index, place in enumerate(places, 1):

        result = match_place(place)

        reports.append(result)

        print("\n" + "=" * 70)

        print(
            index, "/", len(places),
            place["kind"],
            place["id"],
            place.get("name")
        )

        print(
            "Locality:", place.get("locality"),
            "| Type:", place.get("spot_type")
            or place.get("service_type")
        )

        print(
            "Candidates:", result["candidate_documents"],
            "| Time:", result["duration_ms"], "ms"
        )

        for document in result["documents"]:

            relations[document["relation"]] += 1

        for document in result["documents"][:3]:

            print("\nDOCUMENT:", document["document_id"])
            print("TITLE:", document["title"])
            print("RELATION:", document["relation"])
            print("IDENTITY:", document["identity_score"])
            print("RELEVANCE:", document["relevance_score"])
            print("RANK:", document["ranking_score"])
            print("DISTANCE:", document["distance_m"])
            print("EVIDENCE:", document["evidence_count"])

            for evidence in document["evidence"][:2]:

                print(
                    "PASSAGE:",
                    evidence["text"][:350]
                )

    summary = {
        "places": len(reports),
        "places_with_candidates": sum(
            bool(r["documents"])
            for r in reports
        ),
        "candidate_documents": sum(
            r["candidate_documents"]
            for r in reports
        ),
        "evidence_passages": sum(
            d["evidence_count"]
            for r in reports
            for d in r["documents"]
        ),
        "relations": dict(relations),
        "duration_seconds": round(
            time.perf_counter() - start, 3
        ),
        "average_ms_per_place": round(
            sum(r["duration_ms"] for r in reports)
            / max(len(reports), 1),
            2
        )
    }

    (OUTPUT / "results.json").write_text(
        json.dumps(
            reports,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    (OUTPUT / "summary.json").write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8"
    )

    print("\nFINAL SUMMARY")

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

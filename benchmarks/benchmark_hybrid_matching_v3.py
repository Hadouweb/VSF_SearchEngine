import json
import random
import time

from pathlib import Path
from collections import Counter

from matching.vsf_reader import (
    new_run_directory,
    get_place,
    iter_zone
)

from matching.hybrid_matcher_v3 import (
    match_place,
    service_type
)


ROOT = Path(__file__).resolve().parents[1]

OUTPUT = None

V2_RESULTS = (
    ROOT
    / "benchmarks/results/hybrid_matching_v2/results.json"
)


def regression_places():

    previous = json.loads(
        V2_RESULTS.read_text(encoding="utf-8-sig")
    )

    places = []

    for result in previous:

        old = result["place"]

        place = get_place(
            old["kind"],
            old["id"]
        )

        if place:
            places.append(place)

    return places


def priority_sample():

    zone = list(iter_zone())

    rng = random.Random(42)

    rng.shuffle(zone)

    groups = {
        "spot": [],
        "dump": [],
        "water": [],
        "shower": [],
        "toilets": [],
        "electricity": []
    }

    limits = {
        "spot": 20,
        "dump": 10,
        "water": 10,
        "shower": 10,
        "toilets": 10,
        "electricity": 10
    }

    for place in zone:

        key = (
            "spot"
            if place["kind"] == "spot"
            else service_type(place)
        )

        if key not in groups:
            continue

        if len(groups[key]) < limits[key]:

            groups[key].append(place)

    print("\nPRIORITY SAMPLE:")

    for key, places in groups.items():

        print(
            key,
            len(places),
            "/",
            limits[key]
        )

    return [
        place
        for places in groups.values()
        for place in places
    ]


def run_group(name, places):

    reports = []

    relations = Counter()

    statuses = Counter()

    diagnostics = Counter()

    start = time.perf_counter()

    for index, place in enumerate(places, 1):

        result = match_place(place)

        reports.append(result)

        statuses[result["status"]] += 1

        diagnostics.update(result["diagnostics"])

        print(
            "\n",
            index, "/", len(places),
            place.get("kind"),
            place.get("id"),
            place.get("name"),
            "|", result["status"],
            "| Candidates:", result["candidate_documents"],
            "| Time:", result["duration_ms"], "ms",
            flush=True
        )

        for document in result["documents"]:

            relations[document["relation"]] += 1

        for document in result["documents"][:2]:

            print(
                " DOCUMENT:",
                document["document_id"],
                document["title"]
            )

            print(
                " RELATION:",
                document["relation"],
                "| Rank:",
                document["ranking_score"],
                "| Distance:",
                document["distance_m"]
            )

            print(
                " EVIDENCE:",
                document["evidence_count"]
            )

            for passage in document["evidence"][:2]:

                print(
                    " PASSAGE:",
                    passage["text"][:300]
                )

    summary = {
        "group": name,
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
        "statuses": dict(statuses),
        "relations": dict(relations),
        "diagnostics": dict(diagnostics),
        "duration_seconds": round(
            time.perf_counter() - start,
            3
        ),
        "average_ms_per_place": round(
            sum(r["duration_ms"] for r in reports)
            / max(len(reports), 1),
            2
        )
    }

    (OUTPUT / f"{name}_results.json").write_text(
        json.dumps(
            reports,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("\nSUMMARY:", name)

    print(json.dumps(summary, indent=2))

    return summary


def main():
    global OUTPUT
    OUTPUT = new_run_directory("hybrid_matching_v3")
    print("Output:", OUTPUT)

    summaries = []

    summaries.append(
        run_group(
            "regression",
            regression_places()
        )
    )

    summaries.append(
        run_group(
            "priority",
            priority_sample()
        )
    )

    summaries.append(
        run_group(
            "secondary_mentions",
            [
                {
                    "kind": "spot",
                    "name": "Pointe de Bilfot",
                    "locality": "Plou\u00e9zec"
                },
                {
                    "kind": "spot",
                    "name": "Corniche de Berjul",
                    "locality": "Plou\u00e9zec"
                }
            ]
        )
    )

    (OUTPUT / "summary.json").write_text(
        json.dumps(summaries, indent=2),
        encoding="utf-8"
    )

    print("\nFINAL SUMMARY")

    print(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    main()

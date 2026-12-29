import json
import time

from pathlib import Path

from matching.hybrid_matcher import match_place


ROOT = Path(__file__).resolve().parents[1]

from matching.vsf_reader import new_run_directory


PLACES = [
    {
        "name": "Parking de Br\u00e9hec",
        "locality": "Plou\u00e9zec",
        "latitude": 48.72906215,
        "longitude": -2.9455695,
        "vsf_id": 150045,
        "kind": "spot"
    },
    {
        "name": "Aire municipale de Belle-Isle-en-Terre",
        "locality": "Belle-Isle-en-Terre",
        "latitude": 48.54362858,
        "longitude": -3.39403046,
        "vsf_id": 82933,
        "kind": "service"
    },
    {
        "name": "Parking boulodrome",
        "locality": "Lanleff",
        "vsf_id": 129821,
        "kind": "spot"
    },
    {
        "name": "Etang Roudou Hellou",
        "locality": "Pl\u00e9h\u00e9del",
        "vsf_id": 667909,
        "kind": "spot"
    },
    {
        "name": "Domaine du Launay",
        "locality": "Plou\u00e9zec",
        "vsf_id": 667907,
        "kind": "spot"
    },
    {
        "name": "Pointe de Bilfot",
        "locality": "Plou\u00e9zec"
    },
    {
        "name": "Corniche de Berjul",
        "locality": "Plou\u00e9zec"
    }
]


def main():
    OUTPUT = new_run_directory("hybrid_matching")
    print("Output:", OUTPUT)

    reports = []

    start = time.perf_counter()

    for place in PLACES:

        result = match_place(place)

        reports.append(result)

        print("\n" + "=" * 70)

        print("PLACE:", place["name"])

        print(
            "Candidates:",
            result["candidate_documents"],
            "| Time:",
            result["duration_ms"],
            "ms"
        )

        for document in result["documents"][:5]:

            print("\nDocument:", document["document_id"])

            print("Title:", document["title"])

            print("Score:", document["identity_score"])

            print("Confidence:", document["confidence"])

            print("Distance:", document["distance_m"])

            print("Reasons:", document["reasons"])

            print(
                "Direct mentions:",
                len(document["direct_mentions"])
            )

            print(
                "Passages:",
                len(document["passages"])
            )

    summary = {
        "places": len(reports),
        "places_with_candidates": sum(
            bool(result["documents"])
            for result in reports
        ),
        "total_candidates": sum(
            result["candidate_documents"]
            for result in reports
        ),
        "duration_seconds": round(
            time.perf_counter() - start, 3
        ),
        "average_ms_per_place": round(
            sum(
                result["duration_ms"]
                for result in reports
            ) / len(reports),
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

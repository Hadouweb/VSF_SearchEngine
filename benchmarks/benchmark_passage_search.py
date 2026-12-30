import json
import time

from pathlib import Path

from search.passage_search import search_passages


ROOT = Path(__file__).resolve().parents[1]

OUTPUT = ROOT / "benchmarks/results/passage_search"

OUTPUT.mkdir(parents=True, exist_ok=True)


CASES = [

    {
        "name": "Brehec - parking",
        "query": "Br\u00e9hec",
        "concepts": ["parking"]
    },

    {
        "name": "Brehec - regulation",
        "query": "Br\u00e9hec",
        "concepts": ["municipal_decree"]
    },

    {
        "name": "Bilfot - regulation",
        "query": "Bilfot",
        "concepts": ["municipal_decree"]
    },

    {
        "name": "Berjul - regulation",
        "query": "Berjul",
        "concepts": ["municipal_decree"]
    },

    {
        "name": "Belle-Isle - dump",
        "query": "Belle-Isle-en-Terre",
        "concepts": ["dump"]
    },

    {
        "name": "Belle-Isle - water",
        "query": "Belle-Isle-en-Terre",
        "concepts": ["water_point"]
    },

    {
        "name": "Belle-Isle - tourist tax",
        "query": "Belle-Isle-en-Terre",
        "concepts": ["tourist_tax"]
    },

    {
        "name": "Belle-Isle - free parking",
        "query": "Belle-Isle-en-Terre",
        "concepts": ["parking", "free"]
    },

    {
        "name": "Paimpol - drinking water",
        "query": "Paimpol",
        "concepts": ["drinking_water"]
    },

    {
        "name": "Plouha - parking prohibition",
        "query": "Plouha",
        "concepts": ["parking_prohibition"]
    },

    {
        "name": "Lanleff - all information",
        "query": "Lanleff"
    },

    {
        "name": "Roudou Hellou",
        "query": "Roudou Hellou"
    },

    {
        "name": "PDF - municipal decrees",
        "query": "",
        "concepts": ["municipal_decree"],
        "document_type": "pdf"
    },

    {
        "name": "PDF - overnight prohibition",
        "query": "",
        "concepts": ["overnight_prohibition"],
        "document_type": "pdf"
    },

    {
        "name": "PDF - height restrictions",
        "query": "",
        "concepts": ["height_limit"],
        "document_type": "pdf"
    }
]


def main():

    reports = []

    start = time.perf_counter()

    for case in CASES:

        arguments = {
            key: value
            for key, value in case.items()
            if key != "name"
        }

        result = search_passages(
            **arguments,
            limit=20
        )

        hits = result["hits"]

        report = {
            "case": case,
            "estimated_total_hits": result.get(
                "estimatedTotalHits", 0
            ),
            "returned_hits": len(hits),
            "distinct_documents_in_hits": len({
                hit["document_id"]
                for hit in hits
            }),
            "processing_ms": result["processingTimeMs"],
            "client_ms": result["client_duration_ms"],
            "hits": hits
        }

        reports.append(report)

        print("\n" + "=" * 70)

        print(case["name"])

        print(
            "Hits:", report["estimated_total_hits"],
            "| Documents:", report["distinct_documents_in_hits"],
            "| PostgreSQL", report["processing_ms"], "ms",
            "| Client:", report["client_ms"], "ms"
        )

        for hit in hits[:3]:

            print("\nDocument:", hit["document_id"])

            print("Title:", hit["title"])

            print("Concepts:", ", ".join(hit["concepts"]))

            print("Text:", hit["text"][:500])

    elapsed = time.perf_counter() - start

    summary = {
        "queries": len(reports),
        "queries_with_results": sum(
            bool(report["returned_hits"])
            for report in reports
        ),
        "average_processing_ms": round(
            sum(r["processing_ms"] for r in reports)
            / len(reports), 3
        ),
        "average_client_ms": round(
            sum(r["client_ms"] for r in reports)
            / len(reports), 3
        ),
        "duration_seconds": round(elapsed, 3),
        "cases": [
            {
                key: value
                for key, value in report.items()
                if key != "hits"
            }
            for report in reports
        ]
    }

    (OUTPUT / "summary.json").write_text(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    (OUTPUT / "results.json").write_text(
        json.dumps(
            reports,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("\nFINAL SUMMARY")

    print(json.dumps(
        summary,
        ensure_ascii=False,
        indent=2
    ))


if __name__ == "__main__":

    main()

import json
import time
import re
from pathlib import Path

import trafilatura
import yaml
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)


def normalize_text(text):

    text = str(text or "")

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    text = "\n".join(
        line.rstrip()
        for line in text.splitlines()
    )

    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def extract_fallback(content):

    soup = BeautifulSoup(content, "lxml")

    for element in soup.find_all([
        "script",
        "style",
        "noscript",
        "nav",
        "footer",
        "header"
    ]):

        element.decompose()

    main = soup.find("main")

    if main is None:
        main = soup.find("article")

    if main is None:
        main = soup.body or soup

    return normalize_text(
        main.get_text("\n", strip=True)
    )


def clean_html(
    content: bytes,
    url=None,
    tika_text=None
) -> dict:

    started = time.perf_counter()

    result = {
        "success": False,
        "engine": None,
        "content": "",
        "content_format": None,
        "title": None,
        "author": None,
        "description": None,
        "published_at": None,
        "site_name": None,
        "categories": [],
        "tags": [],
        "original_text_length": len(tika_text or ""),
        "cleaned_text_length": 0,
        "reduction_percent": None,
        "duration_ms": 0,
        "warnings": [],
        "error": None
    }

    try:

        document = trafilatura.bare_extraction(
            content,
            url=url,
            include_comments=False,
            include_tables=True,
            include_images=False,
            include_links=False,
            include_formatting=False,
            favor_recall=True
        )

        if document is not None:

            text = normalize_text(
                getattr(document, "text", None)
            )

            if len(text) >= 80:

                result["content"] = text
                result["engine"] = "trafilatura"
                result["content_format"] = "text"

                result["title"] = getattr(
                    document, "title", None
                )

                result["author"] = getattr(
                    document, "author", None
                )

                result["description"] = getattr(
                    document, "description", None
                )

                result["published_at"] = getattr(
                    document, "date", None
                )

                result["site_name"] = getattr(
                    document, "sitename", None
                )

                result["categories"] = (
                    getattr(document, "categories", None)
                    or []
                )

                result["tags"] = (
                    getattr(document, "tags", None)
                    or []
                )

    except Exception as exc:

        result["warnings"].append({
            "engine": "trafilatura",
            "error": str(exc)
        })

    if not result["content"]:

        try:

            fallback = extract_fallback(content)

            if fallback:

                result["content"] = fallback
                result["engine"] = "beautifulsoup"
                result["content_format"] = "text"

        except Exception as exc:

            result["warnings"].append({
                "engine": "beautifulsoup",
                "error": str(exc)
            })

    if not result["content"] and tika_text:

        result["content"] = normalize_text(tika_text)
        result["engine"] = "apache_tika_fallback"
        result["content_format"] = "original"

    result["cleaned_text_length"] = len(
        result["content"]
    )

    original_length = result["original_text_length"]

    if original_length > 0:

        result["reduction_percent"] = round(
            (
                1
                - result["cleaned_text_length"]
                / original_length
            ) * 100,
            2
        )

    result["success"] = bool(result["content"])

    if not result["success"]:

        result["error"] = "No usable text extracted"

    result["duration_ms"] = round(
        (time.perf_counter() - started) * 1000,
        2
    )

    return result


def run_tests():

    tests = [
        {
            "name": "tourism_page",
            "html": """
            <!DOCTYPE html>
            <html lang="fr">
            <head>
                <meta charset="utf-8">
                <title>Parking de Lanleff</title>
                <meta name="description"
                      content="Aire de stationnement">
            </head>
            <body>
                <header>HEADER_TEST_MARKER</header>
                <nav>
                    Accueil - Contact - Actualites
                    NAVIGATION_TEST_MARKER
                </nav>
                <main>
                    <h1>Parking de Lanleff</h1>
                    <p>
                        Cette aire de stationnement
                        accueille les camping-cars
                        toute l'annee.
                    </p>
                    <p>
                        Le parking est gratuit.
                        Un point d'eau potable et
                        des toilettes publiques
                        sont disponibles.
                    </p>
                    <p>
                        Adresse : Lanleff, 22290.
                        Les voyageurs peuvent acceder
                        librement aux services.
                    </p>
                </main>
                <footer>
                    Mentions legales
                    FOOTER_TEST_MARKER
                </footer>
            </body>
            </html>
            """,
            "expected": [
                "Lanleff",
                "eau potable",
                "toilettes publiques"
            ]
        },
        {
            "name": "short_parking_page",
            "html": """
            <html>
            <body>
                <nav>NAVIGATION_TEST_MARKER</nav>
                <main>
                    <h1>Parking municipal</h1>
                    <p>Gratuit. Eau potable.</p>
                </main>
                <footer>FOOTER_TEST_MARKER</footer>
            </body>
            </html>
            """,
            "expected": [
                "Parking municipal",
                "Eau potable"
            ]
        },
        {
            "name": "municipal_regulation",
            "html": """
            <html>
            <body>
                <header>HEADER_TEST_MARKER</header>
                <article>
                    <h1>Arrete municipal</h1>
                    <p>
                        Le stationnement des
                        camping-cars est interdit
                        sur le parking du port
                        entre 22 heures et 7 heures.
                    </p>
                    <p>
                        Cette reglementation
                        s'applique toute l'annee
                        a l'ensemble des vehicules
                        concernes.
                    </p>
                    <p>
                        Une aire de stationnement
                        alternative est disponible
                        a proximite du centre-ville.
                    </p>
                </article>
                <footer>FOOTER_TEST_MARKER</footer>
            </body>
            </html>
            """,
            "expected": [
                "stationnement",
                "interdit",
                "22 heures"
            ]
        }
    ]

    results = []
    passed = 0

    print("HTML CLEANING TEST")
    print("=" * 60)

    for test in tests:

        content = test["html"].encode("utf-8")

        original = BeautifulSoup(
            content,
            "lxml"
        ).get_text(" ", strip=True)

        result = clean_html(
            content,
            url="https://example.com/" + test["name"],
            tika_text=original
        )

        searchable_text = " ".join(
            result["content"].lower().split()
        )

        missing = [
            value
            for value in test["expected"]
            if value.lower() not in searchable_text
        ]

        unwanted = [
            marker
            for marker in [
                "HEADER_TEST_MARKER",
                "NAVIGATION_TEST_MARKER",
                "FOOTER_TEST_MARKER"
            ]
            if marker in result["content"]
        ]

        success = (
            result["success"]
            and not missing
            and not unwanted
        )

        if success:
            passed += 1

        results.append({
            "name": test["name"],
            "passed": success,
            "missing_expected_text": missing,
            "remaining_unwanted_text": unwanted,
            "result": result
        })

        print()
        print("=" * 60)
        print(test["name"].upper())
        print("=" * 60)

        print("Success:", success)
        print("Engine:", result["engine"])
        print("Original length:", len(original))

        print(
            "Cleaned length:",
            result["cleaned_text_length"]
        )

        print(
            "Reduction:",
            result["reduction_percent"],
            "%"
        )

        print(
            "Duration:",
            result["duration_ms"],
            "ms"
        )

        print("Missing expected text:", missing)
        print("Unwanted text:", unwanted)

        print("\nCLEANED CONTENT:\n")
        print(result["content"])

    report = {
        "tests_total": len(tests),
        "tests_passed": passed,
        "average_duration_ms": round(
            sum(
                item["result"]["duration_ms"]
                for item in results
            ) / len(results),
            2
        ),
        "results": results
    }

    report_path = (
        ROOT
        / "benchmarks/results/html_cleaning_test.json"
    )

    report_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)

    print(
        f"TESTS PASSED: {passed}/{len(tests)}"
    )

    print(
        "Average duration:",
        report["average_duration_ms"],
        "ms"
    )

    print("Report:", report_path)


if __name__ == "__main__":

    run_tests()
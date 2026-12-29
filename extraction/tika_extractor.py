import json
import time
import re
from pathlib import Path

import requests
import yaml


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)

TIKA_CONFIG = CONFIG["extraction"]["tika"]
TIKA_URL = TIKA_CONFIG["url"].rstrip("/")
TIMEOUT = TIKA_CONFIG.get("timeout", 60)
ENDPOINT = "/rmeta"


def get_metadata_value(metadata, *keys):

    for key in keys:

        value = metadata.get(key)

        if isinstance(value, list):
            value = next(
                (item for item in value if item),
                None
            )

        if value is not None and value != "":
            return value

    return None


def normalize_text(text):

    if isinstance(text, list):
        text = "\n".join(map(str, text))

    text = str(text or "")

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    text = "\n".join(
        line.rstrip()
        for line in text.splitlines()
    )

    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def get_server_version():

    response = requests.get(
        f"{TIKA_URL}/version",
        timeout=10
    )

    response.raise_for_status()

    return response.text.strip()


def extract_document(
    content: bytes,
    content_type=None
) -> dict:

    started = time.perf_counter()

    result = {
        "success": False,
        "extraction_engine": "apache_tika",
        "content_format": None,
        "title": None,
        "description": None,
        "content": "",
        "mime_type": None,
        "author": None,
        "publisher": None,
        "created_at": None,
        "modified_at": None,
        "language": None,
        "page_count": None,
        "metadata": {},
        "embedded_documents": [],
        "text_size_bytes": 0,
        "raw_size_bytes": len(content),
        "extraction_duration_ms": 0,
        "parser_duration_ms": None,
        "warnings": [],
        "error": None
    }

    headers = {
        "Accept": "application/json",
        "X-Tika-PDFOcrStrategy": "no_ocr"
    }

    if content_type:
        headers["Content-Type"] = content_type

    try:

        response = requests.put(
            f"{TIKA_URL}{ENDPOINT}",
            data=content,
            headers=headers,
            timeout=(5, TIMEOUT)
        )

        response.raise_for_status()

        documents = response.json()

        if not isinstance(documents, list):
            raise ValueError("Unexpected Tika response")

        if not documents:
            raise ValueError("Empty Tika response")

        if not isinstance(documents[0], dict):
            raise ValueError("Invalid metadata response")

        main_document = dict(documents[0])

        # Tika 4.x and older versions

        text = main_document.pop(
            "tk:content",
            None
        )

        legacy_text = main_document.pop(
            "X-TIKA:content",
            None
        )

        if text is None:
            text = legacy_text

        text = normalize_text(text)

        result["content"] = text

        result["content_format"] = get_metadata_value(
            main_document,
            "tk:content-handler-type",
            "X-TIKA:content-handler"
        )

        result["title"] = get_metadata_value(
            main_document,
            "dc:title",
            "title",
            "pdf:docinfo:title"
        )

        result["description"] = get_metadata_value(
            main_document,
            "dc:description",
            "description",
            "pdf:docinfo:subject"
        )

        result["mime_type"] = get_metadata_value(
            main_document,
            "Content-Type"
        )

        result["author"] = get_metadata_value(
            main_document,
            "dc:creator",
            "Author",
            "meta:author",
            "pdf:docinfo:creator"
        )

        result["publisher"] = get_metadata_value(
            main_document,
            "dc:publisher",
            "publisher"
        )

        result["created_at"] = get_metadata_value(
            main_document,
            "dcterms:created",
            "meta:creation-date",
            "Creation-Date"
        )

        result["modified_at"] = get_metadata_value(
            main_document,
            "dcterms:modified",
            "Last-Modified",
            "meta:save-date"
        )

        result["language"] = get_metadata_value(
            main_document,
            "Content-Language",
            "dc:language",
            "language"
        )

        page_count = get_metadata_value(
            main_document,
            "xmpTPg:NPages",
            "meta:page-count",
            "Page-Count"
        )

        if page_count is not None:

            try:
                result["page_count"] = int(page_count)
            except (TypeError, ValueError):
                pass

        parser_time = get_metadata_value(
            main_document,
            "tk:parse-time-millis",
            "X-TIKA:parse_time_millis"
        )

        if parser_time is not None:

            try:
                result["parser_duration_ms"] = float(
                    parser_time
                )
            except (TypeError, ValueError):
                pass

        result["metadata"] = main_document

        for embedded in documents[1:]:

            if isinstance(embedded, dict):
                result["embedded_documents"].append(
                    embedded
                )

        result["text_size_bytes"] = len(
            text.encode("utf-8")
        )

        parser_errors = {
            key: value
            for key, value in main_document.items()
            if key.lower().startswith(
                ("tk:exception", "x-tika:exception")
            )
        }

        if parser_errors:

            result["error"] = json.dumps(
                parser_errors,
                ensure_ascii=False
            )

        elif not text:

            result["error"] = "No text extracted"

        else:

            result["success"] = True

    except requests.RequestException as exc:

        result["error"] = str(exc)

    except Exception as exc:

        result["error"] = str(exc)

    finally:

        result["extraction_duration_ms"] = round(
            (time.perf_counter() - started) * 1000,
            2
        )

    return result


def print_result(name, result):

    print()
    print("=" * 60)
    print(name)
    print("=" * 60)

    fields = [
        "success",
        "content_format",
        "title",
        "description",
        "mime_type",
        "author",
        "publisher",
        "language",
        "page_count",
        "raw_size_bytes",
        "text_size_bytes",
        "parser_duration_ms",
        "extraction_duration_ms",
        "error"
    ]

    for field in fields:
        print(f"{field}: {result.get(field)}")

    print()
    print("METADATA COUNT:", len(result["metadata"]))

    print(
        "EMBEDDED DOCUMENTS:",
        len(result["embedded_documents"])
    )

    print()
    print("EXTRACTED TEXT:")
    print(result["content"][:1500])


def test_html():

    html = """
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="utf-8">
        <title>Parking camping-car de Lanleff</title>
        <meta name="author" content="Office de tourisme">
        <meta name="description"
              content="Aire de stationnement et services">
    </head>
    <body>
        <nav>Accueil - Contact - Actualites</nav>
        <main>
            <h1>Parking camping-car de Lanleff</h1>
            <p>Parking gratuit accessible toute l'annee.</p>
            <p>Point d'eau potable et toilettes publiques.</p>
            <p>Adresse : Lanleff, 22290, France.</p>
        </main>
        <footer>Mentions legales</footer>
    </body>
    </html>
    """

    return extract_document(
        html.encode("utf-8"),
        "text/html; charset=UTF-8"
    )


def test_pdf():

    import pymupdf

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (50, 50),
            "Municipal document - Parking Lanleff"
        )

        page.insert_text(
            (50, 80),
            "Free parking. Drinking water and public toilets."
        )

        document.set_metadata({
            "title": "Parking Lanleff",
            "author": "Test municipality",
            "subject": "Campervan parking"
        })

        pdf_bytes = document.tobytes()

    return extract_document(
        pdf_bytes,
        "application/pdf"
    )


def test_json():

    data = {
        "name": "Parking Lanleff",
        "type": "campervan_parking",
        "description": "Free parking",
        "services": [
            "drinking_water",
            "public_toilets"
        ]
    }

    return extract_document(
        json.dumps(data).encode("utf-8"),
        "application/json"
    )


def test_xml():

    xml = """
    <?xml version="1.0" encoding="UTF-8"?>
    <location>
        <name>Parking Lanleff</name>
        <description>Free parking</description>
        <service>Drinking water</service>
        <service>Public toilets</service>
    </location>
    """.strip()

    return extract_document(
        xml.encode("utf-8"),
        "application/xml"
    )


if __name__ == "__main__":

    print("APACHE TIKA EXTRACTION TEST V2")
    print("Server:", TIKA_URL)
    print("Version:", get_server_version())
    print("Endpoint:", ENDPOINT)

    tests = {
        "html": test_html,
        "pdf": test_pdf,
        "json": test_json,
        "xml": test_xml
    }

    results = {}

    for name, test in tests.items():

        try:

            result = test()

            result["expected_text_found"] = (
                "lanleff" in result["content"].lower()
            )

            results[name] = result

            print_result(
                name.upper() + " TEST",
                result
            )

        except Exception as exc:

            results[name] = {
                "success": False,
                "error": str(exc),
                "expected_text_found": False
            }

            print(f"{name.upper()} ERROR: {exc}")

    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)

    passed = 0

    for name, result in results.items():

        success = (
            result.get("success")
            and result.get("expected_text_found")
        )

        if success:
            passed += 1

        status = "OK" if success else "CHECK"

        print(
            f"{name.upper():5} | "
            f"{status:5} | "
            f"{result.get('extraction_duration_ms', 0):8.2f} ms | "
            f"{result.get('text_size_bytes', 0)} text bytes"
        )

    report_path = (
        ROOT
        / "benchmarks/results/tika_extraction_test.json"
    )

    report_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    report = {
        "tika_version": get_server_version(),
        "endpoint": ENDPOINT,
        "tests_total": len(tests),
        "tests_passed": passed,
        "results": results
    }

    with open(
        report_path,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            report,
            f,
            ensure_ascii=False,
            indent=2
        )

    print()
    print(f"TESTS PASSED: {passed}/{len(tests)}")
    print("Report:", report_path)
    print("TESTS COMPLETED")
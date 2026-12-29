import hashlib
import json
import re
import time
import unicodedata

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parents[1]


class NormalizedDocument(BaseModel):

    url: str
    domain: str

    canonical_url: str | None = None

    title: str | None = None
    description: str | None = None

    content: str = ""
    full_content: str = ""

    content_format: str | None = None
    document_type: str = "unknown"
    mime_type: str | None = None

    language: str | None = None
    language_confidence: float | None = None
    declared_language: str | None = None
    language_conflict: bool = False

    author: str | None = None
    publisher: str | None = None

    published_at: str | None = None
    created_at: str | None = None
    modified_at: str | None = None
    extracted_at: str

    page_count: int | None = None

    coordinates: list[dict] = Field(default_factory=list)
    addresses: list[dict] = Field(default_factory=list)
    entities: list[dict] = Field(default_factory=list)

    images: list[dict] = Field(default_factory=list)
    links: list[dict] = Field(default_factory=list)

    alternate_languages: list[dict] = Field(
        default_factory=list
    )

    metadata: dict = Field(default_factory=dict)
    structured_data: dict = Field(default_factory=dict)

    embedded_documents: list[dict] = Field(
        default_factory=list
    )

    categories: list[str] = Field(default_factory=list)
    relevance_score: float = 0

    raw_hash: str | None = None
    text_hash: str | None = None
    raw_file_path: str | None = None

    raw_size_bytes: int = 0
    compressed_size_bytes: int = 0
    text_size_bytes: int = 0

    extraction_engines: list[str] = Field(
        default_factory=list
    )

    extraction_duration_ms: float = 0
    normalization_duration_ms: float = 0

    warnings: list = Field(default_factory=list)
    errors: list = Field(default_factory=list)


def clean_text(value):

    if value is None:
        return None

    text = unicodedata.normalize(
        "NFC",
        str(value)
    )

    text = text.replace("\x00", "")
    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    text = "\n".join(
        line.rstrip()
        for line in text.splitlines()
    )

    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip() or None


def first_value(*values):

    for value in values:

        if isinstance(value, str):

            if value.strip():
                return value.strip()

        elif value is not None:

            return value

    return None


def get_document_type(mime_type):

    mime = (
        mime_type or ""
    ).split(";")[0].strip().lower()

    if mime in (
        "text/html",
        "application/xhtml+xml"
    ):
        return "html"

    if mime == "application/pdf":
        return "pdf"

    if mime == "application/json" or mime.endswith("+json"):
        return "json"

    if mime in (
        "application/xml",
        "text/xml"
    ) or mime.endswith("+xml"):
        return "xml"

    if mime == "text/csv":
        return "csv"

    if mime == "text/plain":
        return "text"

    if mime.startswith("image/"):
        return "image"

    return "unknown"


def calculate_text_hash(text):

    normalized = unicodedata.normalize(
        "NFC",
        text or ""
    )

    normalized = re.sub(
        r"\s+",
        " ",
        normalized
    ).strip()

    if not normalized:
        return None

    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()


def normalize_document(
    url,
    tika_result=None,
    structured_result=None,
    language_result=None,
    cleaned_result=None,
    raw_result=None,
    http_metadata=None
):

    started = time.perf_counter()

    tika = tika_result or {}
    structured = structured_result or {}
    language = language_result or {}
    cleaned = cleaned_result or {}
    raw = raw_result or {}
    http = http_metadata or {}

    page = structured.get("page_metadata") or {}

    full_content = clean_text(
        tika.get("content")
    ) or ""

    content = clean_text(
        cleaned.get("content")
    ) or full_content

    mime_type = first_value(
        tika.get("mime_type"),
        http.get("content_type")
    )

    engines = []

    for engine in [
        tika.get("extraction_engine"),
        cleaned.get("engine"),
        "extruct" if structured.get("success") else None,
        "lingua" if language.get("source") == "detected" else None
    ]:

        if engine and engine not in engines:
            engines.append(engine)

    warnings = []
    errors = []

    for name, result in [
        ("tika", tika),
        ("structured", structured),
        ("language", language),
        ("cleaned", cleaned)
    ]:

        for warning in result.get("warnings", []):

            warnings.append({
                "module": name,
                "detail": warning
            })

        if result.get("error"):

            errors.append({
                "module": name,
                "detail": result["error"]
            })

    document = NormalizedDocument(

        url=url,

        domain=(
            urlsplit(url).hostname or ""
        ).lower(),

        canonical_url=page.get("canonical_url"),

        title=first_value(
            page.get("title"),
            tika.get("title"),
            cleaned.get("title")
        ),

        description=first_value(
            tika.get("description"),
            cleaned.get("description")
        ),

        content=content,
        full_content=full_content,

        content_format=first_value(
            cleaned.get("content_format"),
            tika.get("content_format")
        ),

        document_type=get_document_type(
            mime_type
        ),

        mime_type=mime_type,

        language=first_value(
            language.get("language"),
            page.get("language"),
            tika.get("language")
        ),

        language_confidence=language.get(
            "confidence"
        ),

        declared_language=first_value(
            language.get("declared_language"),
            page.get("language"),
            tika.get("language")
        ),

        language_conflict=language.get(
            "language_conflict",
            False
        ),

        author=first_value(
            tika.get("author"),
            cleaned.get("author")
        ),

        publisher=first_value(
            tika.get("publisher"),
            cleaned.get("site_name")
        ),

        published_at=cleaned.get("published_at"),
        created_at=tika.get("created_at"),
        modified_at=tika.get("modified_at"),

        extracted_at=datetime.now(
            timezone.utc
        ).isoformat(),

        page_count=tika.get("page_count"),

        coordinates=structured.get(
            "coordinates", []
        ),

        addresses=structured.get(
            "addresses", []
        ),

        entities=structured.get(
            "entities", []
        ),

        images=structured.get("images", []),
        links=structured.get("links", []),

        alternate_languages=page.get(
            "alternate_languages", []
        ),

        metadata={
            "tika": tika.get("metadata", {}),
            "html": page,
            "http": http,
            "language_detection": language,
            "html_cleaning": {
                key: value
                for key, value in cleaned.items()
                if key != "content"
            }
        },

        structured_data=structured.get(
            "structured_data", {}
        ),

        embedded_documents=tika.get(
            "embedded_documents", []
        ),

        raw_hash=raw.get("raw_hash"),

        text_hash=calculate_text_hash(
            content
        ),

        raw_file_path=raw.get(
            "raw_file_path"
        ),

        raw_size_bytes=raw.get(
            "original_size",
            tika.get("raw_size_bytes", 0)
        ),

        compressed_size_bytes=raw.get(
            "compressed_size", 0
        ),

        text_size_bytes=len(
            content.encode("utf-8")
        ),

        extraction_engines=engines,

        extraction_duration_ms=round(
            tika.get("extraction_duration_ms", 0)
            + structured.get("extraction_duration_ms", 0)
            + language.get("duration_ms", 0)
            + cleaned.get("duration_ms", 0),
            2
        ),

        warnings=warnings,
        errors=errors
    )

    document.normalization_duration_ms = round(
        (time.perf_counter() - started) * 1000,
        2
    )

    return document.model_dump()


def run_tests():

    report_dir = ROOT / "benchmarks/results"

    print("DOCUMENT NORMALIZATION TEST")
    print("=" * 60)

    tika_report = json.loads(
        (
            report_dir / "tika_extraction_test.json"
        ).read_text(encoding="utf-8-sig")
    )

    structured_report = json.loads(
        (
            report_dir / "structured_extraction_test.json"
        ).read_text(encoding="utf-8-sig")
    )

    language_report = json.loads(
        (
            report_dir / "language_detection_test.json"
        ).read_text(encoding="utf-8-sig")
    )

    cleaned_report = json.loads(
        (
            report_dir / "html_cleaning_test.json"
        ).read_text(encoding="utf-8-sig")
    )

    tests = []

    # Synthetic integration fixture.
    # Previous reports concern different test documents.

    html_document = normalize_document(

        url="https://example.com/parking",

        tika_result=tika_report["results"]["html"],

        structured_result=structured_report,

        language_result=(
            language_report["results"][0]["result"]
        ),

        cleaned_result=(
            cleaned_report["results"][0]["result"]
        ),

        http_metadata={
            "http_status": 200,
            "content_type": "text/html",
            "etag": '"test-etag"',
            "last_modified": "Sat, 19 Dec 2026 10:00:00 GMT"
        }
    )

    tests.append(("html", html_document))

    for document_type in ["pdf", "json", "xml"]:

        document = normalize_document(

            url=(
                "https://example.com/document."
                + document_type
            ),

            tika_result=(
                tika_report["results"][document_type]
            )
        )

        tests.append(
            (document_type, document)
        )

    passed = 0
    results = []

    for expected_type, document in tests:

        success = (
            document["document_type"] == expected_type
            and bool(document["content"])
            and bool(document["text_hash"])
            and bool(document["url"])
        )

        if success:
            passed += 1

        results.append({
            "expected_type": expected_type,
            "passed": success,
            "document": document
        })

        print()
        print("=" * 60)
        print(expected_type.upper())
        print("=" * 60)

        print("Success:", success)
        print("Title:", document["title"])
        print("Type:", document["document_type"])
        print("Language:", document["language"])
        print("Text bytes:", document["text_size_bytes"])

        print(
            "Coordinates:",
            len(document["coordinates"])
        )

        print(
            "Addresses:",
            len(document["addresses"])
        )

        print(
            "Images:",
            len(document["images"])
        )

        print(
            "Links:",
            len(document["links"])
        )

        print(
            "Normalization:",
            document["normalization_duration_ms"],
            "ms"
        )

        print(
            "Errors:",
            len(document["errors"])
        )

    report = {
        "synthetic_test": True,
        "tests_total": len(tests),
        "tests_passed": passed,
        "results": results
    }

    report_path = (
        report_dir / "normalization_test.json"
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
    print(f"TESTS PASSED: {passed}/{len(tests)}")
    print("Report:", report_path)


if __name__ == "__main__":

    run_tests()
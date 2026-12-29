import json
import random
import sqlite3
import time

from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests
import yaml
import psutil

from extraction.pipeline import process_document


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)

SOURCE_DB = (
    ROOT
    / "benchmarks/previous/scrapy_v2_documents.db"
)

REPORT_DIR = ROOT / "benchmarks/results"

MAX_DOCUMENTS = 20
MAX_HTML = 15
MAX_PDF = 5

MAX_BYTES = (
    CONFIG["crawler"]["max_document_size_mb"]
    * 1024**2
)

USER_AGENT = CONFIG["crawler"]["user_agent"]

DOWNLOAD_DELAY = CONFIG["crawler"]["download_delay"]

TIMEOUT = CONFIG["crawler"]["download_timeout"]

SESSION = requests.Session()

SESSION.headers.update({
    "User-Agent": USER_AGENT
})

ROBOTS_CACHE = {}
LAST_REQUEST = {}
BLOCKED_DOMAINS = set()


def wait_for_domain(hostname, delay=DOWNLOAD_DELAY):

    elapsed = time.monotonic() - LAST_REQUEST.get(
        hostname, 0
    )

    remaining = delay - elapsed

    if remaining > 0:
        time.sleep(remaining)

    LAST_REQUEST[hostname] = time.monotonic()


def get_robots(url):

    parsed = urlsplit(url)

    hostname = parsed.netloc.lower()

    origin = f"{parsed.scheme}://{parsed.netloc}"

    if origin in ROBOTS_CACHE:
        return ROBOTS_CACHE[origin]

    wait_for_domain(hostname)

    try:

        response = SESSION.get(
            origin + "/robots.txt",
            timeout=TIMEOUT,
            allow_redirects=False
        )

        if response.status_code == 200:

            parser = RobotFileParser()

            parser.parse(
                response.text.splitlines()
            )

            ROBOTS_CACHE[origin] = parser

        elif response.status_code == 404:

            parser = RobotFileParser()
            parser.parse([])

            ROBOTS_CACHE[origin] = parser

        else:

            ROBOTS_CACHE[origin] = None

            if response.status_code in (401, 403, 429):
                BLOCKED_DOMAINS.add(hostname)

    except requests.RequestException:

        ROBOTS_CACHE[origin] = None

    return ROBOTS_CACHE[origin]


def select_documents():

    if not SOURCE_DB.exists():

        raise FileNotFoundError(
            f"Previous benchmark database not found: {SOURCE_DB}"
        )

    connection = sqlite3.connect(
        SOURCE_DB.as_uri() + "?mode=ro",
        uri=True
    )

    try:

        rows = connection.execute(
            """
            SELECT url, title, document_type
            FROM documents
            WHERE document_type IN ('html', 'pdf')
            ORDER BY url
            """
        ).fetchall()

    finally:

        connection.close()

    html = [
        row for row in rows
        if row[2] == "html"
    ]

    pdf = [
        row for row in rows
        if row[2] == "pdf"
    ]

    rng = random.Random(42)

    rng.shuffle(html)
    rng.shuffle(pdf)

    selected = (
        html[:MAX_HTML]
        + pdf[:MAX_PDF]
    )

    rng.shuffle(selected)

    return selected[:MAX_DOCUMENTS]


def download_document(url):

    parsed = urlsplit(url)

    hostname = parsed.netloc.lower()

    if hostname in BLOCKED_DOMAINS:
        raise ValueError("Domain blocked during benchmark")

    robots = get_robots(url)

    if robots is None:
        raise ValueError("Robots.txt unavailable")

    if not robots.can_fetch(USER_AGENT, url):
        raise ValueError("Robots.txt denied")

    delay = max(
        DOWNLOAD_DELAY,
        robots.crawl_delay(USER_AGENT)
        or robots.crawl_delay("*")
        or 0
    )

    wait_for_domain(hostname, delay)

    started = time.perf_counter()

    with SESSION.get(
        url,
        timeout=TIMEOUT,
        stream=True,
        allow_redirects=False
    ) as response:

        if response.status_code in (401, 403, 429):

            BLOCKED_DOMAINS.add(hostname)

        if response.status_code != 200:

            raise ValueError(
                f"HTTP {response.status_code}"
            )

        content = bytearray()

        for chunk in response.iter_content(
            chunk_size=65536
        ):

            content.extend(chunk)

            if len(content) > MAX_BYTES:
                raise ValueError("Document too large")

        metadata = {
            "http_status": response.status_code,
            "content_type": response.headers.get(
                "Content-Type"
            ),
            "etag": response.headers.get("ETag"),
            "last_modified": response.headers.get(
                "Last-Modified"
            ),
            "downloaded_bytes": len(content)
        }

    duration = round(
        (time.perf_counter() - started) * 1000,
        2
    )

    return bytes(content), metadata, duration


def run_benchmark():

    selected = select_documents()

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    process = psutil.Process()

    ram_before = (
        process.memory_info().rss / 1024**2
    )

    started = time.perf_counter()

    results = []

    print("REAL DOCUMENT EXTRACTION BENCHMARK")
    print("=" * 70)

    print("Source:", SOURCE_DB)
    print("Selected documents:", len(selected))

    for number, (url, title, expected_type) in enumerate(
        selected, 1
    ):

        print()
        print("=" * 70)
        print(f"[{number}/{len(selected)}] {expected_type.upper()}")
        print(title)
        print(url)

        try:

            content, http, download_ms = download_document(
                url
            )

            result = process_document(
                url=url,
                content=content,
                content_type=http["content_type"],
                http_metadata=http
            )

            result["download_ms"] = download_ms
            result["downloaded_bytes"] = len(content)

            document = result.get("document") or {}

            print("Success:", result["success"])
            print("Download:", download_ms, "ms")
            print("Processing:", result["duration_ms"], "ms")

            print("Title:", document.get("title"))
            print("Language:", document.get("language"))
            print("Text bytes:", document.get("text_size_bytes"))

            print(
                "Categories:",
                document.get("categories", [])
            )

            print(
                "Relevance:",
                document.get("relevance_score", 0)
            )

            print(
                "Coordinates:",
                len(document.get("coordinates", []))
            )

            print(
                "Images:",
                len(document.get("images", []))
            )

            print(
                "Links:",
                len(document.get("links", []))
            )

            print("Timings:", result["timings_ms"])

            if result["error"]:
                print("Error:", result["error"])

        except Exception as exc:

            result = {
                "success": False,
                "url": url,
                "error": str(exc),
                "document": None
            }

            print("ERROR:", str(exc))

        results.append(result)

    elapsed = time.perf_counter() - started

    successful = [
        item for item in results
        if item["success"]
    ]

    documents = [
        item["document"]
        for item in successful
    ]

    count = len(successful)

    summary = {
        "selected_documents": len(selected),
        "successful_documents": count,
        "failed_documents": len(results) - count,

        "duration_seconds": round(elapsed, 2),

        "average_processing_ms": round(
            sum(
                item["duration_ms"]
                for item in successful
            ) / max(count, 1),
            2
        ),

        "average_download_ms": round(
            sum(
                item["download_ms"]
                for item in successful
            ) / max(count, 1),
            2
        ),

        "downloaded_mb": round(
            sum(
                item.get("downloaded_bytes", 0)
                for item in results
            ) / 1024**2,
            3
        ),

        "total_text_bytes": sum(
            doc["text_size_bytes"]
            for doc in documents
        ),

        "total_coordinates": sum(
            len(doc["coordinates"])
            for doc in documents
        ),

        "total_addresses": sum(
            len(doc["addresses"])
            for doc in documents
        ),

        "total_images": sum(
            len(doc["images"])
            for doc in documents
        ),

        "total_links": sum(
            len(doc["links"])
            for doc in documents
        ),

        "relevant_documents": sum(
            doc["relevance_score"] > 0
            for doc in documents
        ),

        "ram_before_mb": round(ram_before, 2),

        "ram_after_mb": round(
            process.memory_info().rss / 1024**2,
            2
        ),

        "blocked_domains": sorted(BLOCKED_DOMAINS),

        "api_cost": 0
    }

    report = {
        "summary": summary,
        "results": results
    }

    report_path = (
        REPORT_DIR / "real_extraction_benchmark.json"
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
    print("=" * 70)
    print("BENCHMARK SUMMARY")
    print("=" * 70)

    print(json.dumps(summary, indent=2))

    print()
    print("Report:", report_path)


if __name__ == "__main__":

    run_benchmark()
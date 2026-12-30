import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager
import yaml


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)

DB_PATH = ROOT / CONFIG["storage"]["database"]


SCHEMA = """
CREATE TABLE IF NOT EXISTS domains (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hostname TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'pending',
    source_type TEXT,
    discovery_source TEXT,
    relevance_score REAL DEFAULT 0,
    robots_txt TEXT,
    crawl_delay REAL,
    first_discovered_at TEXT DEFAULT CURRENT_TIMESTAMP,
    last_crawled_at TEXT,
    next_crawl_at TEXT,
    pages_discovered INTEGER DEFAULT 0,
    pages_downloaded INTEGER DEFAULT 0,
    documents_indexed INTEGER DEFAULT 0,
    error_count INTEGER DEFAULT 0,
    last_error TEXT
);

CREATE TABLE IF NOT EXISTS urls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_id INTEGER NOT NULL,
    url TEXT NOT NULL UNIQUE,
    canonical_url TEXT,
    discovered_from TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    priority REAL DEFAULT 0,
    http_status INTEGER,
    content_type TEXT,
    content_length INTEGER,
    etag TEXT,
    last_modified TEXT,
    sitemap_lastmod TEXT,
    raw_hash TEXT,
    first_discovered_at TEXT DEFAULT CURRENT_TIMESTAMP,
    last_checked_at TEXT,
    last_changed_at TEXT,
    next_check_at TEXT,
    change_count INTEGER DEFAULT 0,
    error_count INTEGER DEFAULT 0,
    last_error TEXT,
    FOREIGN KEY(domain_id) REFERENCES domains(id)
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url_id INTEGER NOT NULL UNIQUE,
    title TEXT,
    description TEXT,
    content TEXT,
    document_type TEXT,
    mime_type TEXT,
    language TEXT,
    language_confidence REAL,
    categories_json TEXT,
    relevance_score REAL DEFAULT 0,
    metadata_json TEXT,
    structured_data_json TEXT,
    latitude REAL,
    longitude REAL,
    address TEXT,
    locality TEXT,
    postal_code TEXT,
    country TEXT,
    author TEXT,
    publisher TEXT,
    published_at TEXT,
    modified_at TEXT,
    extracted_at TEXT DEFAULT CURRENT_TIMESTAMP,
    raw_hash TEXT,
    text_hash TEXT,
    raw_file_path TEXT,
    raw_size_bytes INTEGER,
    text_size_bytes INTEGER,
    extraction_engine TEXT,
    extraction_duration_ms REAL,
    indexed_at TEXT,
    FOREIGN KEY(url_id) REFERENCES urls(id)
);

CREATE TABLE IF NOT EXISTS document_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    version_number INTEGER NOT NULL,
    title TEXT,
    content TEXT,
    metadata_json TEXT,
    raw_hash TEXT,
    text_hash TEXT,
    raw_file_path TEXT,
    snapshot_json TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(document_id, version_number),
    FOREIGN KEY(document_id) REFERENCES documents(id)
);

CREATE TABLE IF NOT EXISTS document_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    image_url TEXT NOT NULL,
    alt_text TEXT,
    caption TEXT,
    credit TEXT,
    license TEXT,
    width INTEGER,
    height INTEGER,
    latitude REAL,
    longitude REAL,
    metadata_json TEXT,
    local_path TEXT,
    discovered_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(document_id, image_url),
    FOREIGN KEY(document_id) REFERENCES documents(id)
);

CREATE TABLE IF NOT EXISTS document_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    target_url TEXT NOT NULL,
    anchor_text TEXT,
    is_external INTEGER DEFAULT 0,
    discovered_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(document_id, target_url),
    FOREIGN KEY(document_id) REFERENCES documents(id)
);

CREATE TABLE IF NOT EXISTS crawl_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT DEFAULT CURRENT_TIMESTAMP,
    finished_at TEXT,
    status TEXT DEFAULT 'running',
    configuration_json TEXT,
    domains_processed INTEGER DEFAULT 0,
    urls_discovered INTEGER DEFAULT 0,
    pages_downloaded INTEGER DEFAULT 0,
    documents_extracted INTEGER DEFAULT 0,
    documents_indexed INTEGER DEFAULT 0,
    unchanged_documents INTEGER DEFAULT 0,
    downloaded_bytes INTEGER DEFAULT 0,
    error_count INTEGER DEFAULT 0,
    duration_seconds REAL,
    statistics_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_domains_status
ON domains(status);

CREATE INDEX IF NOT EXISTS idx_domains_next_crawl
ON domains(next_crawl_at);

CREATE INDEX IF NOT EXISTS idx_urls_domain
ON urls(domain_id);

CREATE INDEX IF NOT EXISTS idx_urls_status
ON urls(status);

CREATE INDEX IF NOT EXISTS idx_urls_next_check
ON urls(next_check_at);

CREATE INDEX IF NOT EXISTS idx_urls_raw_hash
ON urls(raw_hash);

CREATE INDEX IF NOT EXISTS idx_documents_language
ON documents(language);

CREATE INDEX IF NOT EXISTS idx_documents_type
ON documents(document_type);

CREATE INDEX IF NOT EXISTS idx_documents_relevance
ON documents(relevance_score);

CREATE INDEX IF NOT EXISTS idx_documents_text_hash
ON documents(text_hash);

CREATE INDEX IF NOT EXISTS idx_documents_raw_hash
ON documents(raw_hash);

CREATE INDEX IF NOT EXISTS idx_documents_coordinates
ON documents(latitude, longitude);

CREATE INDEX IF NOT EXISTS idx_documents_locality
ON documents(locality);

CREATE INDEX IF NOT EXISTS idx_versions_document
ON document_versions(document_id);

CREATE INDEX IF NOT EXISTS idx_images_document
ON document_images(document_id);

CREATE INDEX IF NOT EXISTS idx_links_document
ON document_links(document_id);
"""


@contextmanager
def get_connection():

    if os.getenv("DISCOVERY_READONLY") == "1":
        conn = sqlite3.connect(DB_PATH.as_uri() + "?mode=ro&immutable=1", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()
        return

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(
        DB_PATH,
        timeout=30
    )

    conn.row_factory = sqlite3.Row

    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA busy_timeout = 30000")

        yield conn

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def initialize_database():

    with get_connection() as conn:
        conn.executescript(SCHEMA)

    print("Database initialized successfully")
    print(f"Path: {DB_PATH}")


def register_domain(
    hostname,
    source_type=None,
    discovery_source=None
):

    hostname = hostname.lower().strip().rstrip(".")

    with get_connection() as conn:

        conn.execute(
            """
            INSERT INTO domains (
                hostname,
                source_type,
                discovery_source
            )
            VALUES (?, ?, ?)
            ON CONFLICT(hostname) DO NOTHING
            """,
            (
                hostname,
                source_type,
                discovery_source
            )
        )

        row = conn.execute(
            """
            SELECT id FROM domains
            WHERE hostname = ?
            """,
            (hostname,)
        ).fetchone()

        return row["id"]


def get_statistics():

    tables = [
        "domains",
        "urls",
        "documents",
        "document_versions",
        "document_images",
        "document_links",
        "crawl_runs"
    ]

    result = {}

    with get_connection() as conn:

        for table in tables:

            count = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            result[table] = count

    return result


if __name__ == "__main__":

    import json

    initialize_database()

    with open(
        ROOT / "config/seed_domains.json",
        encoding="utf-8-sig"
    ) as f:

        domains = json.load(f)

    for domain in domains:

        domain_id = register_domain(
            hostname=domain,
            source_type="seed",
            discovery_source="initial_configuration"
        )

        print(f"[DOMAIN {domain_id}] {domain}")

    print()
    print("DATABASE STATISTICS")
    print("-" * 40)

    for key, value in get_statistics().items():
        print(f"{key}: {value}")
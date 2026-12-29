import json

from storage.database import get_connection


def encode(value):
    return json.dumps(value, ensure_ascii=False)


def initialize_repository():

    with get_connection() as conn:

        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(documents)"
            )
        }

        additions = {
            "full_content": "TEXT",
            "document_json": "TEXT",
            "content_format": "TEXT",
            "page_count": "INTEGER",
            "compressed_size_bytes": "INTEGER"
        }

        for name, datatype in additions.items():

            if name not in columns:

                conn.execute(
                    f"ALTER TABLE documents "
                    f"ADD COLUMN {name} {datatype}"
                )


def save_document(doc):

    with get_connection() as conn:

        conn.execute(
            """
            INSERT INTO domains(hostname, discovery_source)
            VALUES (?, 'document_import')
            ON CONFLICT(hostname) DO NOTHING
            """,
            (doc["domain"],)
        )

        domain_id = conn.execute(
            "SELECT id FROM domains WHERE hostname=?",
            (doc["domain"],)
        ).fetchone()["id"]

        http = doc.get("metadata", {}).get("http", {})

        conn.execute(
            """
            INSERT INTO urls(
                domain_id, url, canonical_url,
                status, http_status, content_type,
                etag, last_modified, raw_hash,
                last_checked_at
            )
            VALUES (?, ?, ?, 'processed', ?, ?, ?, ?, ?,
                    CURRENT_TIMESTAMP)
            ON CONFLICT(url) DO UPDATE SET
                status='processed',
                canonical_url=excluded.canonical_url,
                http_status=excluded.http_status,
                content_type=excluded.content_type,
                etag=excluded.etag,
                last_modified=excluded.last_modified,
                raw_hash=excluded.raw_hash,
                last_checked_at=CURRENT_TIMESTAMP
            """,
            (
                domain_id,
                doc["url"],
                doc.get("canonical_url"),
                http.get("http_status"),
                doc.get("mime_type"),
                http.get("etag"),
                http.get("last_modified"),
                doc.get("raw_hash")
            )
        )

        url_id = conn.execute(
            "SELECT id FROM urls WHERE url=?",
            (doc["url"],)
        ).fetchone()["id"]

        previous = conn.execute(
            "SELECT * FROM documents WHERE url_id=?",
            (url_id,)
        ).fetchone()

        changed = (
            previous is not None
            and (
                previous["raw_hash"] != doc.get("raw_hash")
                or previous["text_hash"] != doc.get("text_hash")
            )
        )

        if changed:

            version = conn.execute(
                """
                SELECT COALESCE(MAX(version_number), 0)+1
                FROM document_versions
                WHERE document_id=?
                """,
                (previous["id"],)
            ).fetchone()[0]

            conn.execute(
                """
                INSERT INTO document_versions(
                    document_id, version_number,
                    title, content, metadata_json,
                    raw_hash, text_hash, raw_file_path,
                    snapshot_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    previous["id"],
                    version,
                    previous["title"],
                    previous["content"],
                    previous["metadata_json"],
                    previous["raw_hash"],
                    previous["text_hash"],
                    previous["raw_file_path"],
                    previous["document_json"]
                )
            )

        fields = {
            "url_id": url_id,
            "title": doc.get("title"),
            "description": doc.get("description"),
            "content": doc.get("content", ""),
            "full_content": doc.get("full_content", ""),
            "document_type": doc.get("document_type"),
            "content_format": doc.get("content_format"),
            "mime_type": doc.get("mime_type"),
            "language": doc.get("language"),
            "language_confidence": doc.get("language_confidence"),
            "categories_json": encode(doc.get("categories", [])),
            "relevance_score": doc.get("relevance_score", 0),
            "metadata_json": encode(doc.get("metadata", {})),
            "structured_data_json": encode(
                doc.get("structured_data", {})
            ),
            "author": doc.get("author"),
            "publisher": doc.get("publisher"),
            "published_at": doc.get("published_at"),
            "modified_at": doc.get("modified_at"),
            "extracted_at": doc.get("extracted_at"),
            "raw_hash": doc.get("raw_hash"),
            "text_hash": doc.get("text_hash"),
            "raw_file_path": doc.get("raw_file_path"),
            "raw_size_bytes": doc.get("raw_size_bytes", 0),
            "text_size_bytes": doc.get("text_size_bytes", 0),
            "compressed_size_bytes": doc.get(
                "compressed_size_bytes", 0
            ),
            "page_count": doc.get("page_count"),
            "extraction_engine": ", ".join(
                doc.get("extraction_engines", [])
            ),
            "extraction_duration_ms": doc.get(
                "extraction_duration_ms", 0
            ),
            "document_json": encode(doc)
        }

        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)

        updates = ", ".join(
            f"{name}=excluded.{name}"
            for name in fields
            if name != "url_id"
        )

        conn.execute(
            f"""
            INSERT INTO documents({columns})
            VALUES ({placeholders})
            ON CONFLICT(url_id) DO UPDATE SET {updates}
            """,
            tuple(fields.values())
        )

        document_id = conn.execute(
            "SELECT id FROM documents WHERE url_id=?",
            (url_id,)
        ).fetchone()["id"]

        conn.execute(
            "DELETE FROM document_images WHERE document_id=?",
            (document_id,)
        )

        for image in doc.get("images", []):

            conn.execute(
                """
                INSERT OR IGNORE INTO document_images(
                    document_id, image_url, alt_text,
                    caption, credit, license, metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    image["image_url"],
                    image.get("alt_text"),
                    image.get("caption"),
                    image.get("credit"),
                    image.get("license"),
                    encode(image)
                )
            )

        conn.execute(
            "DELETE FROM document_links WHERE document_id=?",
            (document_id,)
        )

        for link in doc.get("links", []):

            conn.execute(
                """
                INSERT OR IGNORE INTO document_links(
                    document_id, target_url,
                    anchor_text, is_external
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    document_id,
                    link["target_url"],
                    link.get("anchor_text"),
                    int(bool(link.get("is_external")))
                )
            )

        return document_id


def get_document(document_id):

    with get_connection() as conn:

        row = conn.execute(
            """
            SELECT id, document_json
            FROM documents WHERE id=?
            """,
            (document_id,)
        ).fetchone()

        if row is None:
            return None

        doc = json.loads(row["document_json"])
        doc["id"] = row["id"]

        return doc


def iter_documents(batch_size=100):

    with get_connection() as conn:

        cursor = conn.execute(
            """
            SELECT id, document_json
            FROM documents
            WHERE document_json IS NOT NULL
            ORDER BY id
            """
        )

        while True:

            rows = cursor.fetchmany(batch_size)

            if not rows:
                break

            for row in rows:

                doc = json.loads(row["document_json"])
                doc["id"] = row["id"]

                yield doc
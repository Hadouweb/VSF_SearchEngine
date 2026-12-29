from storage.database import get_connection


def register_url(url, domain, discovered_from=None, priority=0):

    with get_connection() as conn:

        conn.execute(
            """
            INSERT INTO domains(hostname, discovery_source)
            VALUES (?, 'crawler')
            ON CONFLICT(hostname) DO NOTHING
            """,
            (domain,)
        )

        domain_id = conn.execute(
            "SELECT id FROM domains WHERE hostname=?",
            (domain,)
        ).fetchone()["id"]

        conn.execute(
            """
            INSERT INTO urls(
                domain_id, url, discovered_from, priority
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(url) DO NOTHING
            """,
            (domain_id, url, discovered_from, priority)
        )


def get_url_state(url):

    with get_connection() as conn:

        row = conn.execute(
            """
            SELECT urls.*,
                   documents.id AS document_id
            FROM urls
            LEFT JOIN documents
                ON documents.url_id=urls.id
            WHERE urls.url=?
            """,
            (url,)
        ).fetchone()

        return dict(row) if row else None


def mark_checked(url, status, http_status=None, error=None):

    with get_connection() as conn:

        conn.execute(
            """
            UPDATE urls
            SET status=?,
                http_status=?,
                last_checked_at=CURRENT_TIMESTAMP,
                last_error=?
            WHERE url=?
            """,
            (status, http_status, error, url)
        )


def register_external_domains(domains):

    with get_connection() as conn:

        conn.executemany(
            """
            INSERT INTO domains(hostname, discovery_source)
            VALUES (?, 'external_link')
            ON CONFLICT(hostname) DO NOTHING
            """,
            [(domain,) for domain in domains if domain]
        )
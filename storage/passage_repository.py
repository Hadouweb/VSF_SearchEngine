import sqlite3

from pathlib import Path
from contextlib import contextmanager


ROOT = Path(__file__).resolve().parents[1]

DATABASE = ROOT / "data/database/passages.db"


@contextmanager
def get_connection():

    DATABASE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    connection = sqlite3.connect(
        DATABASE,
        timeout=30
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    connection.execute("PRAGMA busy_timeout = 30000")

    try:

        yield connection

        connection.commit()

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()


def initialize_database():

    with get_connection() as connection:

        connection.executescript("""

        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY,
            url TEXT NOT NULL,
            title TEXT,
            domain TEXT,
            language TEXT,
            document_type TEXT,
            source_hash TEXT,
            imported_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS passages (
            id INTEGER PRIMARY KEY,
            document_id INTEGER NOT NULL,
            source_passage_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            score REAL DEFAULT 0,
            sections_json TEXT,
            values_json TEXT,
            flags_json TEXT,
            sources_json TEXT,
            FOREIGN KEY(document_id)
                REFERENCES documents(id)
                ON DELETE CASCADE,
            UNIQUE(document_id, source_passage_id)
        );

        CREATE TABLE IF NOT EXISTS passage_concepts (
            passage_id INTEGER NOT NULL,
            concept TEXT NOT NULL,
            PRIMARY KEY(passage_id, concept),
            FOREIGN KEY(passage_id)
                REFERENCES passages(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS entities (
            id INTEGER PRIMARY KEY,
            document_id INTEGER NOT NULL,
            entity_identifier TEXT,
            name TEXT,
            role TEXT,
            types_json TEXT,
            path_json TEXT,
            properties_json TEXT,
            latitude REAL,
            longitude REAL,
            FOREIGN KEY(document_id)
                REFERENCES documents(id)
                ON DELETE CASCADE
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS entity_geo
        USING rtree(
            entity_id,
            min_lat,
            max_lat,
            min_lon,
            max_lon
        );

        CREATE TRIGGER IF NOT EXISTS entity_geo_delete
        AFTER DELETE ON entities
        BEGIN
            DELETE FROM entity_geo
            WHERE entity_id = OLD.id;
        END;

        CREATE TRIGGER IF NOT EXISTS entity_geo_insert
        AFTER INSERT ON entities
        WHEN NEW.latitude IS NOT NULL
         AND NEW.longitude IS NOT NULL
        BEGIN
            INSERT INTO entity_geo VALUES (
                NEW.id,
                NEW.latitude,
                NEW.latitude,
                NEW.longitude,
                NEW.longitude
            );
        END;

        CREATE TRIGGER IF NOT EXISTS entity_geo_update
        AFTER UPDATE OF latitude, longitude ON entities
        BEGIN
            DELETE FROM entity_geo
            WHERE entity_id = OLD.id;

            INSERT INTO entity_geo
            SELECT NEW.id,
                   NEW.latitude,
                   NEW.latitude,
                   NEW.longitude,
                   NEW.longitude
            WHERE NEW.latitude IS NOT NULL
              AND NEW.longitude IS NOT NULL;
        END;

        CREATE INDEX IF NOT EXISTS idx_passages_document
        ON passages(document_id);

        CREATE INDEX IF NOT EXISTS idx_passages_score
        ON passages(score);

        CREATE INDEX IF NOT EXISTS idx_concepts_concept
        ON passage_concepts(concept);

        CREATE INDEX IF NOT EXISTS idx_entities_document
        ON entities(document_id);

        CREATE INDEX IF NOT EXISTS idx_entities_role
        ON entities(role);

        CREATE INDEX IF NOT EXISTS idx_documents_domain
        ON documents(domain);

        """)


def get_statistics():

    tables = [
        "documents",
        "passages",
        "passage_concepts",
        "entities",
        "entity_geo"
    ]

    with get_connection() as connection:

        return {
            table: connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            for table in tables
        }

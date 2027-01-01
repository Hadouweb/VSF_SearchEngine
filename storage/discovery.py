"""Private Discovery store. Never use a VSF DSN or the PostgreSQL admin role."""
import os
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = """
CREATE TABLE IF NOT EXISTS discovery.gps_reviews (
 source_key text PRIMARY KEY, group_id integer NOT NULL, spot_id bigint NOT NULL,
 decision text NOT NULL CHECK(decision IN ('accept','reject')),
 decided_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS discovery.urls (
 url text PRIMARY KEY, domain text NOT NULL, sha256 text, checked timestamptz NOT NULL,
 etag text, modified text, extractor text, status text NOT NULL
);
CREATE INDEX IF NOT EXISTS url_check ON discovery.urls(domain, checked);
CREATE TABLE IF NOT EXISTS discovery.items (
 family text NOT NULL, key text NOT NULL, data jsonb NOT NULL,
 position geography(Point,4326), terms tsvector NOT NULL, PRIMARY KEY(family,key)
);
CREATE INDEX IF NOT EXISTS items_location ON discovery.items USING gist(position);
CREATE INDEX IF NOT EXISTS items_text ON discovery.items USING gin(terms);
CREATE TABLE IF NOT EXISTS discovery.snapshots (
 family text PRIMARY KEY, stamp timestamptz NOT NULL, version text NOT NULL
);
"""


def enabled():
    return bool(os.getenv("DISCOVERY_PG_HOST") or (ROOT/"data/pg-secrets/app").is_file())


SCHEMAS = {"discovery", "corpus", "osm", "osm_source", "vsf_reference", "vsf_candidate", "vsf_previous", "discovery_tests"}


def connection(schema="discovery", *, readonly=False, mappings=False):
    """Dedicated Discovery database. Context manager commits or rolls back and closes."""
    import psycopg
    from psycopg.rows import dict_row
    if schema not in SCHEMAS:
        raise ValueError("Schéma Discovery inconnu")
    host = os.getenv("DISCOVERY_PG_HOST", "127.0.0.1")
    port = int(os.getenv("DISCOVERY_PG_PORT", "5432" if os.getenv("DISCOVERY_PG_HOST") else "55432"))
    role = "discovery_sync" if os.getenv("DISCOVERY_SYNC") == "1" else "discovery_app"
    if role == "discovery_sync" and (not readonly or schema not in {"osm", "corpus"}):
        raise PermissionError("Lecture de la revue uniquement")
    secret = Path(os.environ.get("DISCOVERY_PG_PASSWORD_FILE", ROOT/"data/pg-secrets/app"))
    db = psycopg.connect(host=host, port=port, dbname="discovery", user=role,
                         password=secret.read_text().strip(), connect_timeout=4,
                         options=f"-c statement_timeout=30000 -c search_path={schema},public")
    try:
        db.read_only = readonly
        db.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ if readonly else None
        ok, = db.execute("""SELECT current_database()='discovery' AND current_user=%s
                            AND current_schema()=%s AND NOT rolsuper AND postgis_version() IS NOT NULL
                            FROM pg_roles WHERE rolname=current_user""", (role, schema)).fetchone()
        if not ok:
            raise RuntimeError("Base Discovery isolée requise")
        if mappings:
            db.row_factory = dict_row
        return db
    except BaseException:
        db.close()
        raise


def initialize():
    with connection() as db:
        db.execute("SELECT pg_advisory_xact_lock(927120)")
        db.execute(SCHEMA)


def gps_reviews():
    with connection(readonly=True) as db:
        return tuple(db.execute("SELECT source_key, decision FROM discovery.gps_reviews ORDER BY source_key"))


def save_gps_review(key, group, spot, decision, previous):
    with connection() as db:
        if decision == "undo":
            result = db.execute("DELETE FROM discovery.gps_reviews WHERE source_key=%s AND decision=%s",
                                (key, previous))
        else:
            result = db.execute("""INSERT INTO discovery.gps_reviews(source_key, group_id, spot_id, decision)
                                   VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""", (key, group, spot, decision))
        return result.rowcount == 1


def track(db, rows):
    def values():
        for r in rows:
            v = r.get("validators") or {}
            yield (r["url"], urlsplit(r["url"]).hostname, r.get("sha256"), r["checked"],
                   v.get("etag"), v.get("modified"), r.get("extractor"), r["status"])
    with db.cursor() as cur:
        cur.executemany("""INSERT INTO discovery.urls AS u VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
          ON CONFLICT(url) DO UPDATE SET sha256=excluded.sha256, checked=excluded.checked,
          etag=CASE WHEN excluded.sha256=u.sha256 THEN coalesce(excluded.etag,u.etag) ELSE excluded.etag END,
          modified=CASE WHEN excluded.sha256=u.sha256 THEN coalesce(excluded.modified,u.modified) ELSE excluded.modified END,
          extractor=excluded.extractor,
          status=excluded.status WHERE excluded.checked >= u.checked""", values())


def write(db, family, rows):
    from psycopg.types.json import Jsonb
    def values():
        for r in rows:
            point = r.get("lat") is not None and r.get("lon") is not None
            yield (family, str(r["id"]), Jsonb(r), point, r.get("lon"), r.get("lat"),
                   " ".join(str(r.get(k) or "") for k in ("name","title","city","slug","domain","type")),
                   " ".join(str(r.get(k) or "") for k in ("text","categories","concepts","localities","keywords")))
    with db.cursor() as cur:
        cur.executemany("""INSERT INTO discovery.items VALUES (%s,%s,%s,
            CASE WHEN %s THEN ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography END,
            setweight(to_tsvector('simple',unaccent(%s)),'A') ||
            setweight(to_tsvector('simple',unaccent(%s)),'B'))
            ON CONFLICT(family,key) DO UPDATE SET data=excluded.data, position=excluded.position,
            terms=excluded.terms WHERE items.data IS DISTINCT FROM excluded.data""", values())


def snapshot(records, stamp, version, urls):
    # Replacing the complete derived set is atomic. An older reader cannot roll back a refresh.
    with connection() as db:
        db.execute("SELECT pg_advisory_xact_lock(927121)")
        current = db.execute("""SELECT stamp > %s, stamp=%s AND version=%s
                FROM discovery.snapshots WHERE family='dossier'""",(stamp, stamp, version)).fetchone()
        if current and current[0]:
            raise RuntimeError("Relevé plus récent déjà installé")
        if not current or not current[1]:
            if not records or len({r["id"] for r in records}) != len(records):
                raise ValueError("Dossiers absents ou identifiants en double")
            track(db, urls)
            write(db, "dossier", records)
            db.execute("DELETE FROM discovery.items WHERE family='dossier' AND NOT (key=ANY(%s))",
                       ([r["id"] for r in records],))
            db.execute("""INSERT INTO discovery.snapshots VALUES ('dossier',%s,%s)
                ON CONFLICT(family) DO UPDATE SET stamp=excluded.stamp,version=excluded.version""",
                       (stamp,version))
        return [r[0] for r in db.execute("SELECT data FROM discovery.items WHERE family='dossier' ORDER BY key")]


def find(family, query="", limit=20, offset=0, filters=None, center=None, strict=True):
    from psycopg.types.json import Jsonb
    start = perf_counter()
    offset, limit = max(int(offset),0), max(1,min(100,int(limit)))
    words = query.strip()[:500]
    predicate = ["family=%s", "data @> %s"]
    params = [words, family, Jsonb({k:v for k,v in (filters or {}).items() if v is not None})]
    if words:
        predicate.append("terms @@ q")
    dist = "NULL::float"
    if center:
        lat,lon,meters = center
        predicate.append("ST_DWithin(position,ST_Point(%s,%s,4326)::geography,%s)")
        params.extend([lon,lat,meters])
        dist = "ST_Distance(position,ST_Point(%s,%s,4326)::geography)"
        params[0:0] = [lon,lat]
    expr = "plainto_tsquery('simple',unaccent(%s))"
    if not strict:
        expr = "websearch_to_tsquery('simple',unaccent(%s))"
        params[2 if center else 0] = " OR ".join(words.split())
    with connection() as db:
        # All SQL fragments are constant. The text, geography and JSON predicates are bound.
        result = db.execute(f"""WITH matches AS (
            SELECT data,key,{dist} AS meters,ts_rank(terms,q) AS score
            FROM discovery.items, {expr} AS q WHERE {' AND '.join(predicate)})
            SELECT (SELECT count(*) FROM matches),coalesce(jsonb_agg(hit),'[]')
            FROM (SELECT data || jsonb_strip_nulls(jsonb_build_object('distance_m',meters,
                    '_rankingScore',score)) AS hit FROM matches
                  ORDER BY meters, score DESC, (data->>'relevance_score')::float DESC NULLS LAST,key
                  LIMIT %s OFFSET %s) AS page""",[*params,limit,offset]).fetchone()
    return dict(hits=result[1], estimatedTotalHits=result[0], limit=limit, offset=offset, query=query,
                processingTimeMs=round((perf_counter()-start)*1000))

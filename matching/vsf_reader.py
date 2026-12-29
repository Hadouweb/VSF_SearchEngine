import json
import sqlite3
import os

from pathlib import Path
from contextlib import closing


ROOT = Path(__file__).resolve().parents[1]

DATA = ROOT / "data/database"
LEGACY_DATABASE = DATA / "vsf_spots.db"


def selected_database():
    """Only switch to a verified snapshot by an explicit choice, never by mtime."""
    override = os.getenv("VSF_SNAPSHOT")
    if override:
        return DATA / override
    pointer = DATA / "vsf_active.txt"
    if not pointer.exists():
        return LEGACY_DATABASE
    name = pointer.read_text(encoding="utf-8-sig").strip()
    if Path(name).name != name or not name.startswith("vsf_spots_") or not name.endswith(".db"):
        raise ValueError("Instantané VSF invalide")
    return DATA / name


DATABASE = selected_database()


def new_run_directory(experiment):
    """Keep immutable results separate even when re-running the same snapshot."""
    from datetime import datetime, timezone
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    folder = ROOT / "benchmarks/runs" / DATABASE.stem / experiment / stamp
    folder.mkdir(parents=True, exist_ok=False)
    return folder

TABLES = {
    "spot": "spots",
    "service": "services"
}


def connect(path=None):

    path = Path(path or DATABASE).resolve()
    for suffix in ("-wal", "-journal"):
        sidecar = Path(str(path) + suffix)
        if sidecar.exists() and sidecar.stat().st_size:
            raise RuntimeError("Export VSF non finalisé")
    connection = sqlite3.connect(
        path.as_uri() + "?mode=ro&immutable=1",
        uri=True
    )

    connection.execute("PRAGMA query_only=ON")
    connection.row_factory = sqlite3.Row

    return connection


def modern(connection):
    return any(r[1] == "owner_spot_id" for r in connection.execute("PRAGMA table_info(services)"))


def retirement(connection, kind, place_id):
    """None = no known decision. Never transfer evidence to the keeper automatically."""
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='retired_points'").fetchone():
        return None
    row = connection.execute(
        "SELECT keeper FROM retired_points WHERE kind=? AND id=?", (kind, place_id)
    ).fetchone()
    if row is None:
        return None
    return {"status": "merged" if row[0] is not None else "retired", "keeper_id": row[0]}


def normalize_terms(place, kind):
    if "pricing_type" not in place:
        place["pricing_type"] = "paid" if place.get("is_paid") == 1 else "unknown"
    price = place.get("pricing_type") or "unknown"
    place["pricing_type"] = price
    place["is_paid"] = None if price == "unknown" else int(price == "paid")
    if kind == "service":
        access = place.get("access_type") or "unknown"
        place["access_type"] = access
        place.setdefault("owner_spot_id", None)
        place["is_restricted"] = None if access == "unknown" else int(access == "customers")
    return place


def coordinate_columns(connection, table):

    if table not in TABLES.values():
        raise ValueError("Invalid table")

    columns = {
        row["name"]
        for row in connection.execute(
            f"PRAGMA table_info({table})"
        )
    }

    latitude = next(
        (
            name for name in ("latitude", "lat")
            if name in columns
        ),
        None
    )

    longitude = next(
        (
            name for name in ("longitude", "lon", "lng")
            if name in columns
        ),
        None
    )

    if not latitude or not longitude:

        raise RuntimeError(
            f"GPS columns not found in {table}. "
            f"Available columns: {sorted(columns)}"
        )

    return latitude, longitude


def decode_json(value):

    if isinstance(value, dict):
        return value

    try:

        result = json.loads(value or "{}")

        return result if isinstance(result, dict) else {}

    except (ValueError, TypeError):

        return {}


def normalize_place(row, kind):

    place = dict(row)

    raw = decode_json(place.get("raw"))

    locality = (
        raw.get("city")
        or raw.get("addr:city")
        or raw.get("nearest_place_name")
        or ""
    )

    if not isinstance(locality, str):
        locality = ""

    place["kind"] = kind
    place["vsf_id"] = place["id"]
    place["locality"] = locality
    place["raw"] = raw

    for target, aliases in [
        ("latitude", ("latitude", "lat")),
        ("longitude", ("longitude", "lon", "lng"))
    ]:

        place[target] = next(
            (
                place[key]
                for key in aliases
                if place.get(key) is not None
            ),
            None
        )

    return normalize_terms(place, kind)


def services_for_spot(connection, spot_id):
    """Owned services (including public ones) plus eligible public proximity links."""
    if not modern(connection):
        sql = """SELECT s.*,min(l.distance_m) distance_m,'legacy_proximity' relation
                 FROM spot_services l JOIN services s ON s.id=l.service_id
                 WHERE l.spot_id=:spot GROUP BY s.id"""
    else:
        sql = """WITH links AS (
                   SELECT service_id,min(distance_m) AS distance_m FROM spot_services
                   WHERE spot_id=:spot GROUP BY service_id
                 )
                 SELECT s.*,l.distance_m,'owned' relation FROM services s
                 LEFT JOIN links l ON l.service_id=s.id WHERE s.owner_spot_id=:spot
                 UNION ALL
                 SELECT s.*,l.distance_m,'proximity' relation FROM links l
                 JOIN services s ON s.id=l.service_id
                 WHERE s.access_type='public' AND s.owner_spot_id IS NOT :spot
                   AND NOT EXISTS (SELECT 1 FROM services own WHERE own.owner_spot_id=:spot
                     AND own.access_type='customers' AND own.service_type=s.service_type)"""
    return [normalize_place(r, "service") for r in connection.execute(
        sql + " ORDER BY distance_m,id", {"spot": spot_id}
    )]


def get_place(kind, place_id):

    table = TABLES[kind]

    with closing(connect()) as connection:

        row = connection.execute(
            f"SELECT * FROM {table} WHERE id = ?",
            (place_id,)
        ).fetchone()

        if row is None:
            return None

        return normalize_place(row, kind)


def iter_zone(
    min_lat=48,
    max_lat=49,
    min_lon=-3.8,
    max_lon=-1.9
):

    with closing(connect()) as connection:

        for kind, table in TABLES.items():

            lat, lon = coordinate_columns(
                connection,
                table
            )

            cursor = connection.execute(
                f"""
                SELECT *
                FROM {table}
                WHERE "{lat}" BETWEEN ? AND ?
                  AND "{lon}" BETWEEN ? AND ?
                ORDER BY id
                """,
                (
                    min_lat,
                    max_lat,
                    min_lon,
                    max_lon
                )
            )

            for row in cursor:
                yield normalize_place(row, kind)


if __name__ == "__main__":

    with closing(connect()) as connection:

        for table in TABLES.values():

            print(
                table,
                "GPS columns:",
                coordinate_columns(connection, table)
            )

    for kind, place_id in [
        ("spot", 150045),
        ("service", 82933)
    ]:

        place = get_place(kind, place_id)

        if place:

            print(json.dumps({
                "kind": kind,
                "id": place_id,
                "name": place.get("name"),
                "latitude": place.get("latitude"),
                "longitude": place.get("longitude"),
                "locality": place.get("locality")
            }, ensure_ascii=False, indent=2))

    print("Zone places:", sum(1 for _ in iter_zone()))

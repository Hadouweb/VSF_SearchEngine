import json
from pathlib import Path

from storage.discovery import connection

DATA = Path(__file__).resolve().parents[1] / "data/database"
TABLES = {"spot": "spots", "service": "services"}


def connect(schema="vsf_reference"):
    if schema not in ("vsf_reference", "vsf_previous", "vsf_candidate"):
        raise ValueError("Référence VSF invalide")
    return connection(schema, readonly=True, mappings=True)


def snapshot():
    with connect() as db:
        return db.execute("SELECT value FROM export_metadata WHERE key='snapshot_utc'").fetchone()["value"]


def retirement(connection, kind, place_id):
    """None = no known decision. Never transfer evidence to the keeper automatically."""
    row = connection.execute(
        "SELECT keeper FROM retired_points WHERE kind=%s AND id=%s", (kind, place_id)
    ).fetchone()
    if row is None:
        return None
    return {"status": "merged" if row["keeper"] is not None else "retired", "keeper_id": row["keeper"]}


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
    sql = """WITH links AS (
                   SELECT service_id,min(distance_m) AS distance_m FROM spot_services
                   WHERE spot_id=%(spot)s GROUP BY service_id
                 )
                 SELECT s.*,l.distance_m,'owned' relation FROM services s
                 LEFT JOIN links l ON l.service_id=s.id WHERE s.owner_spot_id=%(spot)s
                 UNION ALL
                 SELECT s.*,l.distance_m,'proximity' relation FROM links l
                 JOIN services s ON s.id=l.service_id
                 WHERE s.access_type='public' AND s.owner_spot_id IS DISTINCT FROM %(spot)s
                   AND NOT EXISTS (SELECT 1 FROM services own WHERE own.owner_spot_id=%(spot)s
                     AND own.access_type='customers' AND own.service_type=s.service_type)"""
    return [normalize_place(r, "service") for r in connection.execute(
        sql + " ORDER BY distance_m NULLS FIRST,id", {"spot": spot_id}
    )]

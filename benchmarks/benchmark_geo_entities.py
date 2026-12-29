import json
import math
import time

from storage.passage_repository import get_connection


def haversine(lat1, lon1, lat2, lon2):

    radius = 6371000

    a = (
        math.sin(math.radians(lat2 - lat1) / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )

    return 2 * radius * math.asin(
        math.sqrt(min(1, max(0, a)))
    )


def nearby(latitude, longitude, radius_m=500):

    delta_lat = radius_m / 111000

    delta_lon = radius_m / (
        111000 * max(
            0.01,
            math.cos(math.radians(latitude))
        )
    )

    start = time.perf_counter()

    with get_connection() as connection:

        rows = connection.execute(
            """
            SELECT
                e.id,
                e.name,
                e.role,
                e.latitude,
                e.longitude,
                d.title,
                d.url
            FROM entity_geo g
            JOIN entities e ON e.id = g.entity_id
            JOIN documents d ON d.id = e.document_id
            WHERE g.min_lat <= ?
              AND g.max_lat >= ?
              AND g.min_lon <= ?
              AND g.max_lon >= ?
            """,
            (
                latitude + delta_lat,
                latitude - delta_lat,
                longitude + delta_lon,
                longitude - delta_lon
            )
        ).fetchall()

    results = []

    for row in rows:

        item = dict(row)

        distance = haversine(
            latitude,
            longitude,
            item["latitude"],
            item["longitude"]
        )

        if distance <= radius_m:

            item["distance_m"] = round(distance, 2)

            results.append(item)

    results.sort(
        key=lambda item: item["distance_m"]
    )

    return {
        "duration_ms": round(
            (time.perf_counter() - start) * 1000,
            3
        ),
        "count": len(results),
        "results": results
    }


cases = [
    ("Brehec", 48.72906215, -2.9455695),
    ("Belle-Isle-en-Terre", 48.54362858, -3.39403046)
]

for name, latitude, longitude in cases:

    print("\nLOCATION:", name)

    print(json.dumps(
        nearby(latitude, longitude),
        ensure_ascii=False,
        indent=2
    ))

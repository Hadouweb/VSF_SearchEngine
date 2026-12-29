from contextlib import closing

from matching.vsf_reader import (
    connect,
    modern,
    normalize_place
)


def get_parent_spots(
    service_id,
    maximum_distance=150,
    limit=3
):

    with closing(connect()) as connection:

        if modern(connection):
            # A public service may also have an owner. Distance never confers ownership.
            rows = connection.execute(
                """SELECT p.*,min(l.distance_m) association_distance_m,
                          'owner' AS relation
                   FROM services s JOIN spots p ON p.id=s.owner_spot_id
                   LEFT JOIN spot_services l ON l.spot_id=p.id AND l.service_id=s.id
                   WHERE s.id=? GROUP BY p.id LIMIT ?""", (service_id, limit)
            )
            return [normalize_place(row, "spot") for row in rows]

        # Compatibility with the frozen V3 experiments only.
        rows = connection.execute(
            """
            SELECT
                s.*,
                ss.distance_m AS association_distance_m,
                'legacy_proximity' AS relation
            FROM spot_services ss
            JOIN spots s ON s.id = ss.spot_id
            WHERE ss.service_id = ?
              AND ss.distance_m BETWEEN 0 AND ?
            ORDER BY ss.distance_m ASC
            LIMIT ?
            """,
            (
                service_id,
                maximum_distance,
                limit
            )
        ).fetchall()

        return [
            normalize_place(row, "spot")
            for row in rows
        ]


def enrich_place_context(place):

    result = dict(place)

    result["parent_spots"] = []

    if place.get("kind") == "service":

        result["parent_spots"] = get_parent_spots(
            place["id"]
        )

    return result


if __name__ == "__main__":

    import json

    for service_id in [
        82933,
        71570,
        73262,
        80606
    ]:

        parents = get_parent_spots(service_id)

        print("\nSERVICE:", service_id)

        print(json.dumps([
            {
                "id": p["id"],
                "name": p.get("name"),
                "locality": p.get("locality"),
                "distance_m": p.get(
                    "association_distance_m"
                )
            }
            for p in parents
        ], ensure_ascii=False, indent=2))

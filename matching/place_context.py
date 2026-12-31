from contextlib import closing

from matching.vsf_reader import (
    connect,
    modern,
    normalize_place
)


def get_parent_spots(
    service_id,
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
        return []

"""Comparaison documentaire en lecture seule, sans décision automatique de création."""
import math

from matching.vsf_reader import modern, normalize_place, retirement


def distance_m(lat, lon, row):
    a, b = map(math.radians, (lat, row["lat"]))
    h = math.sin((b-a)/2)**2 + math.cos(a)*math.cos(b)*math.sin(math.radians(lon-row["lon"])/2)**2
    return 12742000 * math.asin(math.sqrt(min(1, h)))


def service_evidence(connection, coordinates, spot_id=None, previous_ids=(), radius_m=500):
    """Pass only a confirmed owner and the IDs from earlier versions of this dossier."""
    if not modern(connection):
        raise ValueError("La comparaison des accès nécessite un export 086")
    if radius_m < 0:
        raise ValueError("Rayon négatif")
    owned, nearby, excluded = {}, {}, {}
    points = tuple(coordinates)
    if spot_id is not None:
        if not connection.execute("SELECT 1 FROM spots WHERE id=?", (spot_id,)).fetchone():
            raise ValueError("Spot absent ou retiré, vérifier le registre de reprise")
        for r in connection.execute("SELECT * FROM services WHERE owner_spot_id=?", (spot_id,)):
            service = normalize_place(r, "service")
            service["document_distance_m"] = min(
                (round(distance_m(a,b,r), 2) for a,b in points), default=None
            )
            owned[r["id"]] = service
    for lat, lon in points:
        dy = radius_m / 111000
        dx = dy / max(0.000001, math.cos(math.radians(abs(lat)+dy)))
        for row in connection.execute("""SELECT * FROM services WHERE lat BETWEEN ? AND ?
                AND (lon BETWEEN ? AND ? OR abs(lon-?)>=?) AND service_type!='mobile_antenna'""",
                (lat-dy, lat+dy, lon-dx, lon+dx, lon, 360-dx)):
            if row["id"] in owned:
                continue
            distance = distance_m(lat, lon, row)
            if distance > radius_m:
                continue
            s = normalize_place(row, "service")
            dest = nearby if s["access_type"] == "public" else excluded
            old = dest.get(s["id"], {}).get("document_distance_m", math.inf)
            s["document_distance_m"] = min(old, round(distance, 2))
            dest[s["id"]] = s
    changes = {i: event for i in previous_ids if (event := retirement(connection, "service", i))}
    return {"owned": list(owned.values()), "nearby_public": list(nearby.values()),
            "other_or_unassigned": list(excluded.values()), "previous_decisions": changes}


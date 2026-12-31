"""Sélection locale dans le flux de voisinage existant. Aucun élargissement SQL."""
from matching.communes import COMMUNES


def bounds(ring):
    xs, ys = zip(*ring)
    return min(xs), min(ys), max(xs), max(ys)


POLYGONS = [(city, bounds(poly[0]), poly) for city, (_, _, polygons) in COMMUNES.items()
            for poly in polygons]


def inside(x, y, ring):
    odd = False
    a, b = ring[-1]
    for c, d in ring:
        if (b > y) != (d > y) and x < a + (y-b)*(c-a)/(d-b):
            odd = not odd
        a, b = c, d
    return odd


def locate(p):
    x, y = p.get("lon"), p.get("lat")
    if x is None or y is None:
        return None
    for slug, (w, s, e, n), rings in POLYGONS:
        if w <= x <= e and s <= y <= n and inside(x, y, rings[0]):
            if not any(inside(x, y, hole) for hole in rings[1:]):
                return slug


def inventory(rows):
    # Le flux est réutilisé après le calcul des doublons. Ne pas exporter
    # les champs auxiliaires du rapprochement ni les données hors périmètre.
    keys = ("kind", "id", "type", "name", "lat", "lon", "owner", "osm", "website",
            "score", "origin", "creator", "editor", "fieldSources")
    return [{k:p.get(k) for k in keys} for p in rows if locate(p)]

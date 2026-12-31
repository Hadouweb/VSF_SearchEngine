"""Vérifier l'identité géographique avant d'attribuer une preuve à un spot."""
from matching.service_evidence import distance_m


LIMIT_M = 100


def located(point):
    return all(isinstance(point.get(k), (int, float)) and abs(point[k]) <= limit
               for k, limit in (("lat", 90), ("lon", 180)))


def closest(pairs):
    """Distances non arrondies. Une égalité entre deux spots reste à vérifier."""
    best = None
    tied = False
    for gap, point in pairs:
        if gap > LIMIT_M or point.get("archive"):
            continue
        if best is None or gap < best[0]:
            best, tied = (gap, point), False
        elif gap == best[0] and point["id"] != best[1]["id"]:
            tied = True
    return None if tied else best


def within(source, spots):
    if not located(source):
        return []
    return [(gap, p) for p in spots if located(p) and not p.get("archive")
            and (gap := distance_m(source["lat"], source["lon"], p)) <= LIMIT_M]


def nearest(source, spots):
    return closest(within(source, spots))


def common(sources, spots):
    """Tous les documents géolocalisés doivent désigner le même spot."""
    first = None
    for source in sources:
        match = nearest(source, spots)
        if not match or (first and match[1]["id"] != first[1]["id"]):
            return None
        if first is None:
            first = match
    return first


def check(source, spot, neighbors=()):
    if not located(source) or not located(spot):
        return "Coordonnées GPS manquantes ou invalides."
    gap = distance_m(source["lat"], source["lon"], spot)
    if gap > LIMIT_M:
        meters = f"{gap:.1f}".replace(".", ",")
        return f"Spot #{spot['id']} à {meters} m de la source (limite de {LIMIT_M} m)."
    match = nearest(source, [spot, *neighbors])
    if not match or match[1]["id"] != spot["id"]:
        return "Plusieurs spots possibles ou positions divergentes."
    return ""

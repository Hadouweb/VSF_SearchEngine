"""Vérifier l'identité géographique avant d'attribuer une preuve à un spot."""
from matching.service_evidence import distance_m


def family(point):
    kind = point.get("type")
    if kind in ("Camping", "camp_site"):
        return "camping"
    if kind in ("Parking", "Parking CC", "parking", "parking_cc", "Aire de repos", "rest_area"):
        return "parking"
    return kind


def radius(point):
    # L'entrée et le centre d'un camping peuvent être éloignés.
    return 150 if family(point) == "camping" else 80


def located(point):
    return all(isinstance(point.get(k), (int, float)) and abs(point[k]) <= limit
               for k, limit in (("lat", 90), ("lon", 180)))


def check(source, spot, neighbors=()):
    """Un voisin est une piste, jamais une preuve d'identité à lui seul."""
    if not located(source) or not located(spot):
        return "Coordonnées GPS manquantes ou invalides."
    def distance(p):
        return distance_m(source["lat"], source["lon"], p)

    gap = distance(spot)
    limit = radius(spot)
    # Un parking à l'entrée d'un camping ne concurrence pas le camping.
    peers = (p for p in neighbors if p["id"] != spot["id"] and located(p)
             and family(p) == family(spot))
    nearest = min(peers, key=distance, default=None)
    rival = nearest and distance(nearest) <= min(limit, gap)
    if gap <= limit and not rival:
        return ""
    reason = f"Spot #{spot['id']} à {gap:.1f} m de la source".replace(".", ",")
    if gap > limit:
        reason += f" (limite de {limit} m)"
    if rival:
        name = nearest.get("name") or nearest.get("type") or "Spot"
        meters = f"{distance(nearest):.1f}".replace(".", ",")
        reason += f". Autre piste à {meters} m de la source, {name} #{nearest['id']}"
    return reason + "."

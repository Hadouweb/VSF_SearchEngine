"""Vérifier le lieu avant d'appliquer les règles de confiance de ses champs."""
from dataclasses import dataclass
import re

from matching import contours, identite, proximite
from matching.service_evidence import distance_m


@dataclass(frozen=True)
class Choice:
    spot: dict
    reason: str
    confirmed: bool = True


def _names(spot):
    entry = contours.index().entries.get(contours.osm_id(spot))
    return entry[1] if entry and entry[0] == spot["type"] else ()


def _inside(positions, spot):
    key = contours.osm_id(spot)
    idx = contours.index()
    return (key in idx.entries and idx.entries[key][0] == spot["type"]
            and all(idx.gap(pos, key) == 0 for pos in positions))


def _matches(spot, title, commune):
    return any(identite.same_spot(dict(spot, name=n), title, spot["type"], commune)
               for n in [spot.get("name"), *_names(spot)])


def competing_camp(pos, spot, title, commune):
    """Un autre terrain porte le nom de la source, près d'une limite commune."""
    if _matches(spot, title, commune):
        return False
    idx = contours.index()
    for _, key in idx.nearby(pos):
        category, names, _ = idx.entries[key]
        if category != "Camping" or key == contours.osm_id(spot):
            continue
        for name in names:
            a, b = (identite.name_key(v).removeprefix("camping") for v in (name, title))
            if len(a) >= 6 and a in b:
                return True
    return False


def _close(positions, spot, limit):
    return all(distance_m(p["lat"], p["lon"], spot) <= limit for p in positions)


def camping(positions, spots, commune, sources):
    """Un contour n'élargit jamais le rayon autorisé entre les points."""
    if not sources or not all(t == "Camping" for _, t, _ in sources):
        return None
    if not positions or not all(map(proximite.located, positions)):
        return None
    nearby = [p for _, p in proximite.within(positions[0], spots, limit=proximite.EXTENDED_LIMIT_M)]
    camps = [p for p in nearby if p["type"] == "Camping"]
    if len(camps) == 1 and _close(positions, camps[0], proximite.LIMIT_M):
        spot = camps[0]
        # L'ancien nom et le nom actuel doivent être portés par le même objet.
        names = _names(spot)
        closest = proximite.common(positions, nearby)
        if (len(set(names)) > 1 and any(identite.same_spot(spot, n, "Camping", commune) for n in names)
                and all(any(identite.same_spot(dict(spot, name=n), title, "Camping", commune)
                            for n in names) for title, _, _ in sources)
                and closest and closest[1]["id"] == spot["id"]):
            return Choice(spot, "Les deux noms figurent sur le même objet OSM.")
    covered = [p for p in camps if _inside(positions, p)]
    if len(covered) == 1 and _close(positions, covered[0], proximite.EXTENDED_LIMIT_M):
        spot = covered[0]
        site = spot.get("website") or ""
        key = identite.website_key(site)
        unique = (key and not identite.municipal_homepage(site, commune)
                  and not any(p["id"] != spot["id"] and identite.website_key(p.get("website") or "") == key
                              for p in nearby))
        names = all(_matches(spot, title, commune) for title, _, _ in sources)
        conflict = key and any(identite.website_key(url) != key for _, _, urls in sources for url in urls)
        if not conflict and unique and all(urls for _, _, urls in sources):
            return Choice(spot, "La source se trouve dans le contour OSM du camping et le site web concorde.")
        if not conflict and names and not any(p["id"] != spot["id"] and
                any(_matches(p, title, commune) for title, _, _ in sources) for p in camps):
            return Choice(spot, "Le nom distinctif et le contour OSM du camping concordent.")
    if covered:
        return None
    candidate = identite.camping_identity(positions, spots, commune, sources)
    if candidate:
        _, spot, verified = candidate
        if verified:
            return Choice(spot, "Le nom distinctif, le type et le site web concordent.")
        return Choice(spot, "Le nom et le type concordent, mais le site web ne confirme pas l’identité.", False)
    return None


def _fact(facts, field):
    values = {str(f["documentaire"]).strip() for f in facts if f["champ"] == field}
    return next(iter(values)) if len(values) == 1 else ""


def _days(value):
    m = re.fullmatch(r"(\d+)\s*(?:jours?|nuits?|days?|d)", str(value or ""), re.I)
    return int(m[1]) if m else None


def _parking(card, positions, spots, parking, services):
    info, facts = card["info"], card["faits"]
    title = info["nom"]
    nearby = [p for _, p in proximite.within(positions[0], spots, limit=proximite.EXTENDED_LIMIT_M)
              if _close(positions, p, proximite.EXTENDED_LIMIT_M)]
    areas = [p for p in nearby if p["type"] == "Parking CC"]
    idx = contours.index()
    key = contours.osm_id(parking)
    text = " ".join(d.get("extrait") or "" for d in card["docs"])
    if len(areas) == 1 and len(card["docs"]) == 1:
        area = areas[0]
        capacity = _fact(facts, "Capacité totale")
        stay = _days(_fact(facts, "Séjour maximal"))
        if (capacity.isdigit() and int(capacity) > 0 and capacity == str(area.get("capacity"))
                and stay and stay == _days(area.get("maxstay"))
                and re.search(r"sur (?:le )?site|sur place|disponible", _fact(facts, "Vidange"), re.I)
                and any(s["type"] == "dump" and not s.get("archive") and s.get("owner") == area["id"]
                        for s in services)):
            return Choice(area, f"L’aire dédiée correspond aux {capacity} places, au séjour de {stay} jours et à la vidange.")
        if (_close(positions, area, proximite.LIMIT_M) and _inside([*positions, area], parking)
                and re.search(r"parking mixte|places? réservées? aux camping.cars?", text, re.I)):
            return Choice(area, "La source et l’aire dédiée sont dans le même parking OSM. Seules les places réservées sont concernées.")
        if _close(positions, area, proximite.LIMIT_M) and re.search(r"emplacements? réservés?", text, re.I):
            return Choice(area, "La source décrit des places réservées. Distinguer l’aire dédiée du parking général.", False)
    address = _fact(facts, "Adresse")
    if address and len(identite.name_key(address)) >= 8:
        for gap, p in proximite.within(positions[0], spots, limit=300):
            if p["type"] == "Parking CC" and identite.name_key(address) in identite.name_key(p.get("name") or ""):
                return Choice(parking, f"L’adresse correspond aussi à l’aire #{p['id']} à {gap:.0f} m. Vérifier le doublon.", False)
    if _fact(facts, "Vidange") and _fact(facts, "Eau"):
        def equipped(p):
            return {"dump", "water", "toilets"} <= {
                s["type"] for s in services if not s.get("archive") and proximite.located(s)
                and s.get("owner") in (None, p["id"]) and distance_m(p["lat"], p["lon"], s) <= 25}
        alternatives = [p for p in nearby if p["type"] == "Parking" and equipped(p)]
        if len(alternatives) == 1 and not equipped(parking):
            return Choice(alternatives[0], "Eau, vidange et toilettes se trouvent à moins de 25 m de ce parking. Vérifier l’accès.", False)
    if key not in idx.entries:
        return None
    gap = idx.gap(positions[0], key)
    if gap > 25 and re.search(r"portail|barrière|clôturé", _fact(facts, "Accès"), re.I):
        return Choice(parking, "La source décrit un accès contrôlé hors du contour du parking retenu.", False)
    for edge, other in idx.nearby(positions[0]):
        kind, names, _ = idx.entries[other]
        if other != key and edge < gap and kind == "Parking" and any(
                identite.name_key(re.sub(r"^(parking|place)\s+", "", name, flags=re.I))
                == identite.name_key(re.sub(r"^parking\s+", "", title, flags=re.I)) for name in names):
            return Choice(parking, f"Le nom correspond à un autre parking OSM ({other}) dont le contour est plus proche.", False)
    return None


def assess(card, positions, spots, match, services):
    commune = card["info"].get("commune")
    sources = identite.document_identities(card["docs"])
    if not sources or not all(map(proximite.located, positions)):
        return None
    nearest = match[1] if match else None
    if any(t == "Camping" for _, t, _ in sources):
        result = camping(positions, spots, commune, sources)
        if result and (not nearest or nearest["type"] != "Camping" or result.spot["id"] != nearest["id"]):
            if result.confirmed or nearest:
                return result
        if nearest and nearest["type"] != "Camping":
            idx = contours.index()
            inside = [key for gap, key in idx.nearby(positions[0]) if not gap and idx.entries[key][0] == "Camping"]
            detail = f" Le point est dans le terrain OSM {inside[0]}." if len(inside) == 1 else ""
            return Choice(nearest, "La source décrit un camping. Le spot le plus proche est d’un autre type." + detail, False)
        if nearest:
            site = identite.website_key(nearest.get("website") or "")
            alias = False
            for title, category, urls in sources:
                if category != "Camping":
                    return Choice(nearest, "Les documents ne désignent pas tous un camping.", False)
                if competing_camp(positions[0], nearest, title, commune):
                    return Choice(nearest, "Un autre contour OSM porte le nom du camping recherché.", False)
                if not identite.same_spot(nearest, title, category, commune):
                    if _matches(nearest, title, commune):
                        alias = True
                    elif site and urls and all((identite.website_key(u) or (None,))[0] != site[0] for u in urls):
                        return Choice(nearest, "Le nom et le site web du camping divergent.", False)
            if alias:
                return Choice(nearest, "Le nom de la source correspond à un nom actuel ou historique de l’objet OSM.")
    elif nearest and nearest.get("type") == "Parking":
        return _parking(card, positions, spots, nearest, services)
    return None

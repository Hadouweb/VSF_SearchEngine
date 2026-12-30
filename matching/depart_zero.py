"""Comparer un bilan web figé à la lecture privée de VSF. Aucune écriture."""
from collections import Counter
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path

from matching.communal_status import validate
from matching.communes import COMMUNES
from matching.discoveries import SERVICES, similar
from matching.identite import place_terms
from matching.service_evidence import distance_m

WEB = Path(__file__).resolve().parents[1] / "crawler/depart_zero.json"
LABELS = dict(known="Retrouvé", unmatched="Sans correspondance", review="À vérifier")


def result(state, reason, candidates=()):
    return dict(state=state, reason=reason,
                matches=[dict(id=p["id"], kind=p["kind"], name=p.get("name"), slug=p["slug"],
                              distance=round(d) if d is not None else None) for d,p in candidates])


def distance(spot, point):
    return min(distance_m(s["lat"], s["lon"], point) for s in spot["sources"])


def names_match(spot, point):
    # Ni le nom de commune ni le mot « camping » ne suffisent à identifier un lieu.
    def key(name):
        return "".join(place_terms(name or "", spot["slug"]))
    return any(similar(key(src["title"]), key(point.get("name"))) for src in spot["sources"])


def compatible(spot, point):
    labels = [r["title"].lower() for r in spot["sources"]]
    if point["type"] in ("Camping", "camp_site"):
        return any("camping" in name for name in labels)
    if point["type"] in ("Parking", "Parking CC", "parking", "parking_cc", "Aire de repos", "rest_area"):
        return any("aire " in name or "parking" in name or "stationnement" in name for name in labels)
    return False


def compare_spot(spot, places, complete):
    near, strong = [], []
    for p in places:
        if p["slug"] != spot["slug"]:
            continue
        d = distance(spot, p) if "lat" in spot else None
        name = names_match(spot, p)
        if name or (d is not None and d <= 500):
            near.append((d, p))
        if name and d is not None and d <= 150 and compatible(spot, p):
            strong.append((d, p))
    near.sort(key=lambda pair: pair[0] or 0)
    if "lat" not in spot:
        return result("review", "Parking cité sans coordonnées. Accès en van à vérifier.", near)
    if len(strong) == 1 and sum(names_match(spot, p) for _, p in near) == 1:
        return result("known", "Nom, catégorie et position concordent à 150 m près.", strong)
    if near:
        return result("review", "Voisin ou homonyme. Identité à contrôler.", near[:3])
    if not complete or spot["spread"] > 100:
        return result("review", "Relevé incomplet ou positions divergentes.")
    return result("unmatched", "Aucun homonyme dans la commune ni spot à 500 m dans le relevé.")


def compare_service(spot, service, equipment, complete):
    parent = spot["comparison"]
    owner = parent["matches"][0]["id"] if parent["state"] == "known" else None
    nearby, linked = [], []
    for p in equipment:
        if p["type"] != service["type"]:
            continue
        # Le GPS du lieu donne un voisinage, jamais la position exacte d'une borne.
        sources = (spot["sources"][proof["source"]] for proof in service["proofs"])
        d = min(distance_m(s["lat"], s["lon"], p) for s in sources)
        attached = owner is not None and owner == p.get("owner")
        if attached:
            linked.append((d,p))
        if attached or d <= 500:
            nearby.append((d,p))
    if len(linked) == 1 and linked[0][0] <= 150 and linked[0][1]["slug"] == spot["slug"]:
        return result("known", "Même service rattaché à ce spot dans VSF.", linked)
    if nearby:
        nearby.sort(key=lambda pair: pair[0])
        return result("review", "Service voisin ou rattachement incertain.", nearby[:3])
    if service["type"] not in SERVICES:
        return result("review", "Ce type de service n’est pas couvert par le relevé de zone.")
    if not complete or parent["state"] == "review" or spot["spread"] > 100:
        return result("review", "Lieu ou couverture du relevé à vérifier.")
    return result("unmatched", "Aucun service de ce type rattaché ou présent à 500 m dans le relevé.")


def counters(rows):
    counts = Counter(r["comparison"]["state"] for r in rows)
    return dict(total=len(rows), **{k:counts[k] for k in LABELS})


def compare(web, items, date, zone):
    data = deepcopy(web)
    records = data["records"]
    points = {(p["kind"],p["id"]):p for p in items}
    places = [p for p in points.values() if p["kind"] == "spot"]
    equipment = [p for p in points.values() if p["kind"] == "service"]
    # Ne pas extrapoler une absence si le relevé a perdu une commune entière.
    ready = {slug:bool(zone and any(p["slug"] == slug for p in places)) for slug in COMMUNES}
    assigned = Counter()
    for spot in records:
        check = compare_spot(spot, places, ready[spot["slug"]])
        spot["comparison"] = check
        if check["state"] == "known":
            assigned[check["matches"][0]["id"]] += 1
    for spot in records:
        check = spot["comparison"]
        if check["state"] == "known" and assigned[check["matches"][0]["id"]] > 1:
            check.update(state="review", reason="Plusieurs lieux pour la même fiche VSF.")
        for service in spot["services"]:
            service["comparison"] = compare_service(spot, service, equipment,
                                                     ready[spot["slug"]] and bool(equipment))
    towns = {}
    for slug,(label,_,_) in COMMUNES.items():
        local = [r for r in records if r["slug"] == slug]
        towns[slug] = dict(name=label, zone=ready[slug], spot=counters([r for r in local if "lat" in r]),
                           unlocated=sum("lat" not in r for r in local),
                           service=counters([s for r in local for s in r["services"]]))
    stats = dict(spot=counters([r for r in records if "lat" in r]),
                 service=counters([s for r in records for s in r["services"]]))
    data.update(snapshot=datetime.fromisoformat(date).isoformat(), towns=towns, stats=stats,
                zone=bool(all(ready.values()) and equipment))
    return data


def production(review):
    from matching.couverture import points
    validate(review)
    zone = (review.get("nouveautes_dt") or {}).get("territoire")
    web = json.loads(WEB.read_bytes())
    return compare(web, points(review).values(), review["meta"]["date"], bool(zone))


def render(data):
    t = data["total"]
    lines = ["Discovery · Départ de zéro", f"Web du {data['started']} au {data['date']}",
             f"{len(data['sites'])} URL initiales · {t['discovered']} URL supplémentaires · {t['documents']} documents",
             f"VSF en lecture seule · {data['snapshot']}"+("" if data["zone"] else " · relevé partiel")]
    for town in [dict(data["stats"], name="Total", unlocated=t["unlocated"]), *data["towns"].values()]:
        lines.append(town["name"])
        for kind in ("spot", "service"):
            n = town[kind]
            lines.append(f"{kind}s={n['total']} · retrouvés={n['known']} · sans correspondance={n['unmatched']} · à vérifier={n['review']}")
        lines.append(f"Mentions sans GPS hors total={town['unlocated']}")
    lines.append("Une absence du relevé ne prouve pas une nouveauté. Aucune écriture dans VSF.")
    return "\n".join(lines)+"\n"

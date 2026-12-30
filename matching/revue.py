"""Reconcile evidence against a read-only local capture. No Docker or HTTP client."""
from collections import Counter, defaultdict
from functools import lru_cache
import os
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from matching.faits import DICTIONARY, interpret, service_type

CACHE = Path(os.getenv("DISCOVERY_CAPTURE") or Path(__file__).resolve().parents[1] / "data/revue/docker.json")
STATUS = {"Apport": "enrich", "Correction possible": "correct",
          "Service candidat": "service", "Confirmation": "confirm",
          "Restriction à vérifier": "restrict", "Conflit documentaire": "conflict",
          "Suppression proposée": "delete", "Service proche": "near"}
KEYS = {"Capacité totale": "capacity", "Dates d’ouverture": "seasonal",
        "Site web": "website", "Séjour maximal": "maxstay", "Durée de stationnement": "maxstay",
        "Ouverture 24 h/24": "hours", "Ouverture annuelle": "seasonal",
        "Stationnement gratuit": "pricing", "Tarif de nuit": "charge", "Nuitée": "charge"}


def domain(url):
    try:
        return (urlsplit(url if "://" in url else "//"+url).hostname or "").removeprefix("www.")
    except ValueError:
        return ""


def compare(fact, spot, strong, services, retired):
    """Do not infer ownership from a short distance, or deletion from a missing point."""
    field, old = fact["champ"], str(fact["vsf"])
    status = fact["statut"]
    tag = STATUS.get(status, "review")
    value = reason = None
    ids = set()
    for ident in re.findall(r"(?:^| · |Service )(\d+)(?= · | retiré)", old):
        if int(ident) in services or int(ident) in retired:
            ids.add(int(ident))
    kind = service_type(field)
    if kind:
        linked = [s for s in services.values() if strong and s.get("owner") == spot["id"]
                  and s["type"] == kind]
        ids.update(s["id"] for s in linked)
        if linked:
            reason = "Service rattaché à cette fiche dans Docker."
            if tag == "service":
                tag = "review"
        elif tag == "service" and any(s["type"] == kind and s.get("access") == "public"
                                      and s["distance"] <= 500 for s in services.values()):
            tag, reason = "review", "Un service public voisin est à vérifier avant création."
    if ids & retired:
        tag, reason = "history", "Retrait ou fusion dans le registre du benchmark. Vérifier avant toute recréation."
    if strong:
        key = KEYS.get(field)
        value = spot.get(key)
        if key == "capacity" and value and str(fact["documentaire"]).strip().isdigit() and str(value).strip().isdigit() and tag in {"enrich", "correct", "confirm"}:
            tag = "confirm" if int(value) == int(fact["documentaire"]) else "correct"
            reason = "Comparaison des capacités chiffrées. Vérifier que le périmètre est le même."
        elif key == "website" and value and domain(value) and domain(value) == domain(str(fact["documentaire"])):
            tag, reason = "confirm", "Même domaine web."
        elif key == "pricing" and value == "free" and tag in {"enrich", "confirm"}:
            tag, reason = "confirm", "Gratuité indiquée dans le champ tarifaire."
        elif key == "pricing" and tag == "confirm":
            tag, reason = "review", "La tarification actuelle ne confirme pas la gratuité."
        elif tag == "enrich" and value:
            tag, reason = "review", "Ce champ contient déjà une valeur."
        elif tag in {"correct", "confirm"} and key and not value:
            tag, reason = "review", "Valeur historique non vérifiable dans le champ VSF."
    elif tag in {"enrich", "correct", "confirm"}:
        tag, reason = "review", "Identité du spot à vérifier."
    indirect = [sid for sid in sorted(ids) if sid in services and kind
                and services[sid]["type"] != kind]
    if indirect and len(indirect) == len(ids) and tag == "confirm":
        tag, reason = "review", "Le service cité est d’un autre type. Vérifier l’équipement concerné."
    return dict(**fact, tag=tag, current=value, reason=reason, services=sorted(ids),
                indirect=indirect)


def build(data):
    points, events = defaultdict(list), defaultdict(list)
    for p in data["points"]:
        if p["kind"] == "service" and "maxstay" in p:
            p = {k:v for k,v in p.items() if k != "maxstay"}
        points[p["group"]].append(p)
    for e in data["events"]:
        events[int(e["groupe"])].append(e)
    groups, counts = [], Counter()
    for card in data["cards"]:
        info = card["info"]
        gid = info["groupe"]
        spots = [p for p in points[gid] if p["kind"] == "spot"]
        services = {p["id"]: p for p in points[gid] if p["kind"] == "service"}
        spot = next((p for p in spots if p["id"] == info["spot"]), None)
        strong = bool(spot and info["categorie"] == "Correspondance forte")
        retired = {int(e["ancien_service"]) for e in events[gid]}
        facts = [compare(f, spot, strong, services, retired) for f in card["faits"]]
        for s in services.values():
            s["linked"] = bool(strong and s.get("owner") == spot["id"])
        for f in facts:
            f["metier"] = interpret(f, spot, strong, services, data["meta"].get("detail_version") == 1)
        tags = Counter(f["tag"] for f in facts)
        if info["categorie"] == "Lieu candidat":
            tags["spot"] = 1
        if events[gid]:
            tags["history"] = len(events[gid])
        counts.update(tags.keys())
        groups.append(dict(info=info, spot=spot, strong=strong, facts=facts, tags=tags,
                           neighbors=[p for p in spots if p != spot],
                           services=list(services.values()), events=events[gid],
                           docs=[{k: d.get(k) for k in ("id","url","lang","date","lat","lon","extrait","hash")}
                                 for d in card["docs"]]))
    return dict(meta={**data["meta"], "dictionnaire": DICTIONARY["version"]}, groups=groups, counts=counts)


@lru_cache(maxsize=1)
def _load(stamp):
    return build(json.loads(CACHE.read_bytes()))


def read_review():
    return _load(CACHE.stat().st_mtime_ns)


def discovery_index():
    """Only explicit references and attached services. Never index a whole radius."""
    try:
        review = read_review()
    except (OSError, ValueError):
        return {}
    found = defaultdict(Counter)
    for group in review["groups"]:
        sid = group["info"]["spot"]
        for fact in group["facts"]:
            if sid:
                found["spot", sid][fact["tag"]] += 1
            for service_id in fact["services"]:
                tag = "indirect" if service_id in fact.get("indirect", []) else fact["tag"]
                found["service", service_id][tag] += 1
    return found

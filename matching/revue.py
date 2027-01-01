"""Reconcile evidence against a read-only local capture. No Docker or HTTP client."""
from collections import Counter, defaultdict
from functools import lru_cache
import os
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from crawler.versions import translated_documents, version
from matching.faits import DICTIONARY, LABELS, interpret, service_type
from matching import identite, pratique, proximite
from matching.service_evidence import distance_m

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
        tag, reason = "history", "Retrait ou fusion dans le registre des retraits. Vérifier avant toute recréation."
    if strong:
        key = "hours" if pratique.night_schedule(fact) else KEYS.get(field)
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


def preferred_card(card):
    """Rejouer les anciennes sélections sans importer les divergences des traductions."""
    excluded = translated_documents(card["docs"])
    if not excluded:
        return card
    docs = [d for d in card["docs"] if d["url"] not in excluded]
    removed = {d["id"] for d in card["docs"] if d["url"] in excluded}
    keys = {d["id"]: version(d["url"])[0] for d in card["docs"]}

    def field(fact):
        label = fact["champ"]
        return tuple(LABELS.get(label, {}).get("candidats") or [label])

    # L'ancien lot peut avoir marqué les deux côtés du désaccord comme conflictuels.
    # Ne lever ce statut que si la seule contre-preuve vient de la même fiche traduite.
    conflicts = [f for f in card["faits"] if f["statut"] == "Conflit documentaire"]
    discarded = {(keys[f["document"]], field(f)) for f in conflicts if f["document"] in removed}
    remaining = Counter(field(f) for f in conflicts if f["document"] not in removed)
    facts = []
    for f in card["faits"]:
        if f["document"] in removed:
            continue
        if (f["statut"] == "Conflit documentaire" and remaining[field(f)] == 1
                and (keys[f["document"]], field(f)) in discarded):
            f = dict(f, statut="À contrôler")
        # Le champ historique peut décrire une autre traduction au lieu de la valeur VSF.
        references = re.findall(r"\bdocument\s+(\d+)\b", str(f["vsf"]), re.I)
        if any(int(i) in removed for i in references) or "traduction" in str(f["vsf"]).lower():
            f = dict(f, vsf="")
        facts.append(f)

    info = dict(card["info"], documents=", ".join(str(d["id"]) for d in docs))
    if info.get("source") in excluded:
        key = version(info["source"])[0]
        source = next(d for d in docs if keys[d["id"]] == key)
        info.update(source=source["url"], latitude=source.get("lat"), longitude=source.get("lon"))
    counts = Counter(f["statut"] for f in facts)
    info.update(conflits=counts["Conflit documentaire"], apports=counts["Apport"],
                corrections=counts["Correction possible"], services=counts["Service candidat"],
                restrictions=counts["Restriction à vérifier"], contacts=counts["Contact candidat"])
    if info.get("decision"):
        sentences = re.split(r"(?<=[.!?])\s+", info["decision"])
        info["decision"] = " ".join(s for s in sentences
            if not re.search(r"\b(?:traductions?|versions? anglaises?)\b", s, re.I)
            and not (discarded and not info["conflits"] and re.search(r"\bdivergent\w*\b", s, re.I)))
    return dict(card, info=info, docs=docs, faits=facts)


def match_spot(card, spots):
    info = card["info"]
    previous = next((p for p in spots if p["id"] == info["spot"]), None)
    # Les dossiers d'équipements seuls ne décrivent pas un spot.
    if info["categorie"] not in ("Correspondance forte", "Identité incertaine", "Lieu candidat"):
        return info, previous, False
    source = dict(lat=info.get("latitude"), lon=info.get("longitude"))
    positions = [source, *(d for d in card["docs"] if d.get("lat") is not None
                           or d.get("lon") is not None)]
    match = proximite.common(positions, spots)
    extended = False
    if match and match[1].get("type") == "Parking":
        alternative = identite.camping_from_docs(positions, spots, info["commune"], card["docs"])
        if alternative:
            gap, camping, verified = alternative
            meters = f"{gap:.1f}".replace(".", ",")
            parking = f"Parking #{match[1]['id']} à {match[0]:.1f} m".replace(".", ",")
            spot = dict(camping, distance=round(gap, 1))
            extended = any(distance_m(pos["lat"], pos["lon"], spot) > proximite.LIMIT_M
                           for pos in positions)
            info = dict(info, spot=spot["id"], nom_vsf=spot.get("name"), distance_m=round(gap, 2),
                        proche=None, gps_identity=True, gps_extended=extended)
            if not verified:
                reason = (f"Camping #{spot['id']} à {meters} m. Le nom et le type concordent, "
                          f"mais le site web ne confirme pas l’identité. {parking} écarté.")
                return dict(info, categorie="Identité incertaine", gps_alert=reason, decision=reason), spot, False
            reason = (f"Camping #{spot['id']} à {meters} m identifié par son nom, son type et son site web. "
                      f"{parking} écarté car la source décrit le camping.")
            return dict(info, categorie="Correspondance forte", gps_match=True, decision=reason), spot, True
    if not match and card["docs"]:
        # Choisir le plus proche avant de vérifier son identité. Ne jamais
        # sauter un parking plus proche pour privilégier un nom concordant.
        candidate = proximite.common(positions, spots, limit=proximite.EXTENDED_LIMIT_M)
        if candidate and all(identite.corroborates(candidate[1], doc, info.get("commune"))
                             for doc in card["docs"]):
            match, extended = candidate, True
    if match:
        gap, spot = match
        meters = f"{gap:.1f}".replace(".", ",")
        decision = f"Spot le plus proche de la source à {meters} m."
        if extended:
            decision += (f" Le nom distinctif et le type ({spot['type']}) concordent avec la source."
                         f" Tolérance de rapprochement étendue à {proximite.EXTENDED_LIMIT_M} m.")
        else:
            decision += f" Limite de {proximite.LIMIT_M} m."
        if info["spot"] and info["spot"] != spot["id"]:
            decision += f" Ancien rapprochement avec le spot #{info['spot']} écarté."
        info = dict(info, spot=spot["id"], nom_vsf=spot.get("name"), categorie="Correspondance forte",
                    distance_m=round(gap, 2), decision=decision, proche=None, gps_match=True, gps_extended=extended)
        return info, dict(spot, distance=round(gap, 1)), True
    if previous:
        alert = next((reason for pos in positions
                      if (reason := proximite.check(pos, previous, spots))), "")
        info = dict(info, categorie="Identité incertaine", gps_alert=alert,
                    decision=alert + " Vérifier le lieu avant d’attribuer les données.")
    elif any(proximite.within(pos, spots) for pos in positions):
        info = dict(info, categorie="Identité incertaine", gps_alert="Positions ambiguës ou divergentes.",
                    decision="Vérifier le lieu avant toute création.")
    return info, previous, False


def retarget(fact):
    # Le repère VSF et les confirmations historiques appartiennent à l'ancien spot.
    status = fact["statut"]
    if status in ("Confirmation", "Apport", "Correction possible", "Suppression proposée"):
        status = "À contrôler"
    return dict(fact, vsf="", statut=status)


def build(data, *, resolutions=None):
    points, events = defaultdict(list), defaultdict(list)
    for p in data["points"]:
        if p["kind"] == "service" and "maxstay" in p:
            p = {k:v for k,v in p.items() if k != "maxstay"}
        points[p["group"]].append(p)
    for e in data["events"]:
        events[int(e["groupe"])].append(e)
    groups, counts = [], Counter()
    for original in data["cards"]:
        card = preferred_card(original)
        info = card["info"]
        gid = info["groupe"]
        spots = [p for p in points[gid] if p["kind"] == "spot"]
        services = {p["id"]: dict(p) for p in points[gid] if p["kind"] == "service"}
        info, spot, strong = match_spot(card, spots)
        resolution = (resolutions or {}).get(gid)
        if resolution and info.get("gps_alert") and spot:
            info = dict(info, gps_resolution=resolution, gps_previous=spot["id"])
            info.pop("gps_alert")
            if resolution == "accept":
                strong = True
                info.update(categorie="Correspondance forte", decision=f"Rapprochement validé avec le spot #{spot['id']}.")
            elif resolution == "reject":
                info.pop("gps_identity", None)
                info.pop("gps_extended", None)
                info.update(categorie="Lieu candidat", spot=None, nom_vsf=None, distance_m=None, proche=None,
                            decision=f"Rapprochement refusé avec le spot #{spot['id']}. Nouveau spot proposé depuis la source.")
                spot = None
            else:
                raise ValueError("Décision de rapprochement inconnue")
        changed = (strong or info.get("gps_resolution") == "reject") and info["spot"] != card["info"]["spot"]
        retired = {int(e["ancien_service"]) for e in events[gid]}
        facts = [compare(retarget(f) if changed else f, spot, strong, services, retired)
                 for f in pratique.opening_facts(card["faits"]) if f["champ"] != "Site web"
                 or not identite.municipal_homepage(f["documentaire"], info.get("commune"))]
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
                           neighbors=[p for p in spots if not spot or p["id"] != spot["id"]],
                           services=list(services.values()), events=events[gid],
                           docs=[{k: d.get(k) for k in ("id","url","lang","date","lat","lon","extrait","hash")}
                                 for d in card["docs"]]))
    return dict(meta={**data["meta"], "dictionnaire": DICTIONARY["version"]}, groups=groups, counts=counts)


@lru_cache(maxsize=1)
def _load(stamp):
    return build(json.loads(CACHE.read_bytes()))


def read_review():
    return _load(CACHE.stat().st_mtime_ns)

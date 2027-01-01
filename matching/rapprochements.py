"""Rejouer les décisions privées sur une capture VSF intacte."""
from collections import Counter
from datetime import date
import hashlib
import json

from matching import confiance, fiabilite, revue
from matching.revue_tarifs import with_decisions


def source_key(group):
    info, spot = group["info"], group["spot"]
    if not info.get("gps_alert") or not spot or not group["docs"]:
        return None
    # Une autre page, position ou cible exige une nouvelle validation.
    docs = sorted((d["id"], d["url"], d.get("lat"), d.get("lon")) for d in group["docs"])
    identity = [info["groupe"], info.get("latitude"), info.get("longitude"), docs,
                spot["id"], spot.get("lat"), spot.get("lon")]
    if info.get("gps_identity"):
        identity.extend([spot.get("name"), spot.get("type"), spot.get("website"), info["gps_alert"],
                         sorted((d["id"], d.get("hash")) for d in group["docs"])])
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def apply(review, choices, capture_path):
    keys, resolutions = {}, {}
    for group in review["groups"]:
        key = source_key(group)
        if not key:
            continue
        gid = group["info"]["groupe"]
        keys[gid] = key
        if key in choices:
            resolutions[gid] = choices[key]
    changed = {}
    if resolutions:
        capture = json.loads(capture_path.read_bytes())
        if capture["meta"]["date"] != review["meta"]["date"]:
            raise ValueError("Capture en cours d’actualisation")
        capture["cards"] = [c for c in capture["cards"] if c["info"]["groupe"] in resolutions]
        selected = revue.build(capture, resolutions=resolutions)
        evaluated = with_decisions(selected, as_of=date.fromisoformat(review["meta"]["date_moteur"]))
        changed = {g["info"]["groupe"]:g for g in evaluated["groups"] if "moteur" in g}
        if changed.keys() != resolutions.keys():
            raise ValueError("Recalcul du rapprochement indisponible")
    for idx, group in enumerate(review["groups"]):
        gid = group["info"]["groupe"]
        if gid in keys:
            group = changed.get(gid, group)
            group["info"]["gps_key"] = keys[gid]
            review["groups"][idx] = group
    if changed:
        groups = review["groups"]
        previous = review["confiance"]
        review["confiance"] = confiance.index(groups, detailed=review["meta"].get("detail_version")==1)
        confiance.add_zone(review)
        confiance.track_changes(review, previous, review["meta"]["date"])
        review["counts"] = Counter(k for g in groups for k in g["tags"])
        review["meta"]["fiabilite"] = fiabilite.compare(groups)
        for state in ("rapproche", "piste", "absent"):
            review["meta"]["datatourisme"][state] = sum((g.get("datatourisme") or {}).get("etat")==state for g in groups)
    review["meta"]["gps_version"] = hashlib.sha256(json.dumps(resolutions, sort_keys=True).encode()).hexdigest()
    return review

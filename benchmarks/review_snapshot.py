"""Audit du périmètre historique. Aucune réexécution des anciens arbitrages."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path

from matching import vsf_reader as vsf
from matching.service_evidence import service_evidence

REFERENCE = Path(__file__).parent / "results/metier_205_20261220"


def audit(connection):
    groups = json.loads((REFERENCE / "dossiers.json").read_text(encoding="utf-8"))
    cards = json.loads((REFERENCE / "preuves.json").read_text(encoding="utf-8"))
    info = {card["info"]["groupe"]: card["info"] for card in cards}
    counts = Counter()
    retired = {}
    review = []
    for group in groups:
        gid = group["id"]
        old = info[gid]
        sid = old.get("spot") or None
        current = None
        decision = None
        if sid:
            row = connection.execute("SELECT * FROM spots WHERE id=?", (sid,)).fetchone()
            if row:
                current = vsf.normalize_place(row, "spot")
                counts["spots_found"] += 1
            else:
                decision = vsf.retirement(connection, "spot", sid)
                counts["spots_missing"] += 1
        # Un rapprochement incertain ne peut pas attribuer les services au groupe.
        owner = sid if current and old["categorie"] == "Correspondance forte" else None
        evidence = service_evidence(
            connection, [(d["lat"],d["lon"]) for d in group["docs"]],
            owner, [s["id"] for s in group["services"]]
        )
        retired.update(evidence["previous_decisions"])
        counts["groups"] += 1
        counts["groups_with_retirements"] += bool(evidence["previous_decisions"])
        counts["groups_with_owner_services"] += bool(evidence["owned"])
        review.append({
            "group": gid, "documents": [d["i"] for d in group["docs"]],
            "historical_category": old["categorie"], "historical_spot_id": sid,
            "current_spot": current, "spot_decision": decision,
            "review_before_creation": bool(evidence["previous_decisions"] or (sid and not current)),
            **evidence
        })
    counts.update(event["status"] for event in retired.values())
    return {"snapshot": dict(connection.execute("SELECT key,value FROM export_metadata"))["snapshot_utc"],
            "counts": dict(counts), "groups": review}


if __name__ == "__main__":
    with closing(vsf.connect()) as db:
        result = audit(db)
    path = vsf.new_run_directory("review_205") / "review.json"
    with path.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
    print(path, result["counts"])


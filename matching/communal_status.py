"""Compteurs de Couverture pour le contrôle privé de Discovery (lecture seule)."""
from datetime import datetime
import json
from pathlib import Path

from matching.communes import COMMUNES


def summary(points, zone, stamp):
    totals = {slug:{"spot":0,"service":0} for slug in COMMUNES}
    seen = set()
    for p in points:
        key = p["kind"],p["id"]
        if key not in seen:
            totals[p["slug"]][p["kind"]] += 1
            seen.add(key)
    return dict(date=stamp, zone=zone, communes=totals)


def validate(review):
    if review["meta"].get("read_only")!="on" or review["meta"].get("source")!="production":
        raise ValueError("Relevé de production en lecture seule requis")


def current(review):
    from matching.couverture import points
    validate(review)
    zone = "territoire" in (review.get("nouveautes_dt") or {})
    return summary(points(review).values(),zone,review["meta"]["date"])


def breakdown(records,*,municipal=False):
    from matching.apports import counts
    return {slug:{kind:counts([r for r in records if r["slug"]==slug and r["kind"]==kind],detail=True,municipal=municipal)
                  for kind in ("spot","service")} for slug in COMMUNES}


def lines(data):
    stamp = datetime.fromisoformat(data["date"]).isoformat()
    yield f"Couverture VSF {stamp} · "+("zone et détails" if data["zone"] else "PARTIEL · zone en attente")
    for slug,(label,_,_) in COMMUNES.items():
        counts = data["communes"][slug]
        yield f"{label} · spots={counts['spot']} · services={counts['service']}"


    if "exploration" not in data:
        yield "Exploration indisponible · sources incomplètes"
        return
    for slug,(label,_,_) in COMMUNES.items():
        for kind,noun in (("spot","spots"),("service","services")):
            n=data["exploration"][slug][kind]
            d=n["dossiers"]
            yield (f"Exploration {label} · {noun} · dossiers avec apport={n['files']} "
                   f"enrichis={d['new']} avec confirmation={d['confirmed']} "
                   f"avec contradiction={d['conflict']} à vérifier={d['review']} "
                   f"corrections proposées={d['correction']} déjà proposés={d['previous']}")
            yield (f"Champs {label} · {noun} · ajouts proposés={n['new']} "
                   f"confirmations={n['confirmed']} contradictions={n['conflict']} "
                   f"corrections={n['correction']} à vérifier={n['review']}")

    if "municipal" in data:
        for slug,(label,_,_) in COMMUNES.items():
            for kind in ("spot","service"):
                d=data["municipal"][slug][kind]["dossiers"]
                yield (f"Mairie {label} · {kind} · ajouts={d['new']} confirmations={d['confirmed']} "
                       f"contradictions={d['conflict']} à vérifier={d['review']}")


def main():
    from matching import couverture
    with Path("/cache/review.json").open(encoding="utf-8") as file:
        review=json.load(file)
    validate(review)
    if couverture.DOCUMENTS.is_file():
        report=couverture.build(review)["stats"]
    else:
        report=current(review)
    print(*lines(report),sep="\n")


if __name__=="__main__":
    main()

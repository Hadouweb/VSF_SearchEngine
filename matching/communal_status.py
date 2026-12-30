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


def current(review):
    from matching.couverture import points
    if review["meta"].get("read_only")!="on" or review["meta"].get("source")!="production":
        raise ValueError("Relevé de production en lecture seule requis")
    zone = "territoire" in (review.get("nouveautes_dt") or {})
    return summary(points(review).values(),zone,review["meta"]["date"])


def lines(data):
    stamp = datetime.fromisoformat(data["date"]).isoformat()
    yield f"Couverture VSF {stamp} · "+("zone et détails" if data["zone"] else "PARTIEL · zone en attente")
    for slug,(label,_,_) in COMMUNES.items():
        counts = data["communes"][slug]
        yield f"{label} · spots={counts['spot']} · services={counts['service']}"


def main():
    with Path("/cache/review.json").open(encoding="utf-8") as file:
        print(*lines(current(json.load(file))),sep="\n")


if __name__=="__main__":
    main()

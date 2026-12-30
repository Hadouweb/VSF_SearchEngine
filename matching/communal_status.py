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


def render(stats):
    return "\n".join(lines(stats))+"\n"


def report(review):
    from matching import couverture
    validate(review)
    stats=couverture.build(review)["stats"] if couverture.DOCUMENTS.is_file() else current(review)
    return render(stats)


def write_status(review, cache):
    """Le seul rédacteur est le processus de rafraîchissement du cache privé."""
    target=cache/"status.txt"
    tmp=target.with_suffix(".tmp")
    try:
        text=report(review)
    except Exception:
        # Ne pas laisser un ancien bilan passer pour celui de la dernière lecture.
        tmp.write_text("Bilan indisponible pour la dernière lecture.\n",encoding="utf-8")
        tmp.replace(target)
        raise
    tmp.write_text(text,encoding="utf-8")
    tmp.replace(target)


def main():
    with Path("/cache/review.json").open(encoding="utf-8") as file:
        review=json.load(file)
    print(report(review),end="")


if __name__=="__main__":
    main()

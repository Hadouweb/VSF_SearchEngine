"""Construire un lot privé et reproductible de propositions municipales. Aucune lecture Web."""
import gzip
import json
import re
import unicodedata
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from matching.service_evidence import distance_m

DATA = Path(__file__).resolve().parents[1] / "data"
ROOT = DATA / "territoires/22"
CC = re.compile(r"\b(?:camping[\W_]*cars?|autocaravanes?)\b", re.I)
FIELDS = {"Capacité": "capacity", "Tarif": "charge", "Stationnement": "pricing_type",
          "Durée maximale": "maxstay", "Horaires": "opening_hours", "Ouverture": "seasonal"}
SERVICES = {"water": "Eau", "toilets": "WC", "electricity": "Électricité", "dump": "Vidange",
            "picnic_table": "Pique-nique", "trash": "Déchets", "shower": "Douches"}
PATTERNS = {
    "Capacité": r"\b\d{1,4} (?:emplacements?|places?) (?:spécifiques |pour |dédiés aux )?camping[- ]*car(?:s|istes)?\b",
    "Tarif": r"\b\d{1,3}(?:[.,]\d\d)?\s*€\s*(?:/\s*24\s*h(?:eures)?|la nuit)\b",
    "Durée": r"durée maxim(?:um|ale) de stationnement.{0,35}?\d+\s*(?:heures?|jours?)\b",
    "Accès": r"(?:stationnement|accueil nocturne)[^.;]{0,60}?(?:interdit|plus permis|gratuit|payant)\b",
    "Période": r"\bdu \d{1,2}(?:er)? [a-zéû]+ (?:20\d\d )?au \d{1,2} [a-zéû]+ 20\d\d\b",
    "Services": r"\b(?:vidange des eaux usées|eau potable|bornes? électriques?|branchements électriques|borne eau|toilettes publiques)\b",
}


def signals(excerpts):
    """Conserver les indices au niveau du passage, y compris les restrictions et négations."""
    for i, excerpt in enumerate(excerpts):
        for field, regex in PATTERNS.items():
            for hit in re.finditer(regex, excerpt["excerpt"], re.I):
                yield dict(field=field, value=hit[0], index=i)


def key(text):
    return sha256(text.encode()).hexdigest()[:20]


def terms(text):
    ascii_text = unicodedata.normalize("NFD", text or "").encode("ascii", "ignore").decode()
    return set(re.findall("[a-z]{4,}", ascii_text.lower())) - {
        "camping", "cars", "aire", "aires", "emplacement", "stationnement", "parking",
        "municipale", "municipal", "services", "service", "communal", "communale", "saint",
        "sainte", "ville", "public", "bourg", "place", "centre", "derriere", "mairie"}


def load_pages(manifest, events, notes):
    towns = {c["code_insee"]: c["commune"] for c in manifest["communes"]}
    origins = {g["domain"]: sorted(o["code"] for o in g["origins"] if o["role"] == "mairie")
               for g in manifest["sites"]}
    results, ends, seen = {}, {}, {}
    docs = Counter()
    for r in events:
        host = r["domain"]
        if not origins[host]:
            continue
        if r["event"] == "done":
            ends[host] = dict(reason=r["reason"], pending=r["remaining"])
            continue
        if r["event"] != "page":
            continue
        url = r["url"]
        u = urlsplit(url)
        if (u.scheme != "https" or u.netloc.removeprefix("www.") != host or not u.hostname
                or u.username or u.port or not re.fullmatch("[0-9a-f]{64}", r["sha256"])):
            raise ValueError("Origine ou empreinte invalide")
        uid = key(url)
        if uid in seen:
            if seen[uid] != r["sha256"]:
                raise ValueError("Plusieurs versions pour la même URL dans ce lot")
            continue
        seen[uid] = r["sha256"]
        docs[host] += 1
        if not r["excerpts"]:
            continue
        priority = any(CC.search(e["excerpt"]) for e in r["excerpts"])
        note = notes.get(url)
        if priority != bool(note) or (note and note["sha256"] != r["sha256"]):
            raise ValueError("Qualification absente ou périmée")
        results[uid] = dict(id=uid, codes=origins[host], priority=priority,
                            signals=list(signals(r["excerpts"])) if priority else [],
                            reason=note["reason"] if note else "Mention thématique à qualifier",
                            **{k: r[k] for k in ("url", "sha256", "at", "kind", "title", "excerpts")})
    if len(notes) != sum(r["priority"] for r in results.values()):
        raise ValueError("Page qualifiée absente du journal")
    coverage = {c: dict(city=city, domain="", count=0, reason="Sans site municipal identifié")
                for c, city in towns.items()}
    for host, codes in origins.items():
        for c in codes:
            coverage[c].update(domain=host, count=docs[host], shared=len(codes)>1, **ends[host])
    return results, coverage, sum(docs.values())


def compare(label, value, spot):
    old = spot.get(FIELDS.get(label)) if spot else None
    if label.endswith("daté") or label.endswith("datée"):
        return None, "Historique"
    if not spot or label not in FIELDS:
        return None, "À vérifier"
    if not old or old == "unknown":
        return None, "À compléter"
    old = {"paid": "Payant", "free": "Gratuit"}.get(old, str(old))
    norm = lambda s: s.casefold().replace("hours", "heures").strip()
    if norm(old) == norm(value):
        return old, "Concordance"
    return old, "Écart à examiner"


def candidates(case, pool, spot):
    gps = case.get("gps")
    anchor = gps or ([spot["lat"], spot["lon"]] if spot else None)
    matches = []
    for r in pool:
        if r is spot:
            continue
        dist = round(distance_m(*anchor, r)) if anchor else None
        close = dist is not None and dist <= 100
        owned = r["ref"] == "service" and spot and r.get("owner") == spot["id"]
        overlap = terms(case["name"]) & terms(r.get("name"))
        if not (close or owned or overlap):
            continue
        why = "Rattaché dans VSF" if owned else (f"{dist} m" if close else "Nom · " + ", ".join(sorted(overlap)))
        matches.append((0 if owned else 1 if close else 2, dist or 0, -len(overlap),
                        dict(ref=r["ref"], id=r["id"], name=r.get("name") or
                             SERVICES.get(r["category"], r["category"]), why=why)))
    counts = Counter()
    out = []
    for _, _, _, row in sorted(matches, key=lambda x: (*x[:3], str(x[3]["id"]))):
        counts[row["ref"]] += 1
        if counts[row["ref"]] <= (8 if row["ref"] == "service" else 3):
            out.append(row)
    return out


def build(manifest, events, qualification, reference, areas):
    import shapely
    pages, coverage, total = load_pages(manifest, events, qualification["notes"])
    if len(coverage) != 344 or coverage.keys() != areas.keys():
        raise ValueError("Périmètre incomplet")
    grouped = defaultdict(list)
    for r in reference["refs"]:
        grouped[r["code"]].append(r)
    proposals, linked = {}, set()
    for c in qualification["cases"]:
        code, gps = c["code"], c.get("gps")
        if gps and not shapely.from_wkb(areas[code]).contains(shapely.Point(*gps[::-1])):
            raise ValueError("Position hors commune")
        ids = list(dict.fromkeys(key(u) for u in c["refs"]))
        if not ids or not all(pages[i]["priority"] for i in ids):
            raise ValueError("Preuve manquante")
        linked.update(ids)
        pool = grouped[code]
        spot = None
        if c["match"]:
            spot = next(r for r in pool if r["ref"] == "VSF" and r["id"] == c["match"])
            if gps and distance_m(*gps, spot) > 100:
                raise ValueError("Rapprochement trop éloigné")
        nearby = candidates(c, pool, spot)
        facts = [dict(label=k, value=v, current=old, state=state)
                 for k, v in c["facts"] for old, state in [compare(k, v, spot)]]
        group = "Vérifications"
        if spot:
            group = "Modifications"
        elif gps and not any(r["ref"] == "VSF" for r in nearby):
            group = "Créations"
        uid = key(code + "|" + c["kind"] + "|" + c["name"])
        if uid in proposals:
            raise ValueError("Dossier en double")
        proposals[uid] = dict(id=uid, code=code, kind=c["kind"], name=c["name"], pages=ids,
                              facts=facts, check=c["check"], group=group, gps=gps, nearby=nearby,
                              spot={k: spot[k] for k in ("name", "category", "id", "lat", "lon")} if spot else None)
    if linked != {k for k, r in pages.items() if r["reason"] == "Lieu documenté"}:
        raise ValueError("Attribution incomplète")
    meta = {k: reference[k] for k in ("vsf", "osm", "dt")}
    meta.update(date=max(r["at"] for r in pages.values()), documents=total,
                excerpts=sum(len(r["excerpts"]) for r in pages.values()),
                counts=Counter(c["group"] for c in proposals.values()),
                references=Counter(r["ref"] for r in reference["refs"]))
    return dict(schema=1, meta=meta, communes=coverage, pages=pages, proposals=list(proposals.values()))


def main():
    work = ROOT / "travail"
    def read(name):
        return json.loads(gzip.decompress((work / name).read_bytes()))
    with gzip.open(work / "events.jsonl.gz", "rt", encoding="utf-8") as events:
        report = build(json.loads((ROOT / "manifest.json").read_bytes()), map(json.loads, events),
                       json.loads((work / "qualification.json").read_bytes()), read("refs.json.gz"),
                       read("areas.json.gz"))
    raw = json.dumps(report, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    file = DATA / "mairies22.json"
    tmp = file.with_suffix(".partial")
    tmp.write_bytes(raw)
    if json.loads(tmp.read_bytes()) != report:
        raise ValueError("Relecture impossible")
    tmp.replace(file)
    print(report["meta"], len(raw), sha256(raw).hexdigest())


if __name__ == "__main__":
    main()

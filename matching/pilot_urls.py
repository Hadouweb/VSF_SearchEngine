"""Rapprocher des liens publics sans leur donner de points de confiance."""
from pathlib import Path
import json
import re
import unicodedata
from urllib.parse import urlsplit

from crawler.annuaire import STARTS
from matching.service_evidence import distance_m
from matching import apports

PAGES = Path(__file__).resolve().parents[1]/"crawler/sources_pilotes.json"
HOSTS = {h.removeprefix("www.") for h in STARTS} | {"guingamp-paimpol-agglo.bzh"}
GENERIC = {"parking","stationnement","place","camping","campings","service","services",
           "aire","aires","cars","fourgon","municipal","centre","ville","accueil","nuit",
           "plehedel","lanloup","paimpol","bourg","plage","bretagne","france","mairie","communal","gratuit"}


def tokens(name):
    value = unicodedata.normalize("NFD",(name or "").replace("’"," ").replace("–"," ")).encode("ascii","ignore").decode().lower()
    return set(re.findall("[a-z]{4,}",value))-GENERIC


def identity(url):
    try:
        parts = urlsplit(url or "")
        host = (parts.hostname or "").removeprefix("www.")
        if host in HOSTS and parts.scheme in ("http","https") and not parts.username:
            return host+parts.path.rstrip("/")
    except ValueError:
        pass
    return ""


def catalog(known):
    if not PAGES.exists():
        return {"date":None,"pages":[]}
    data = json.loads(PAGES.read_text(encoding="utf-8"))
    allowed={v["url"] for r in data.get("exploration",{}).get("directory",{}).get("records",[])
             if r["state"]=="active" for v in r.get("qualification",{}).get("allowed",[])
             if urlsplit(v["url"]).netloc==r["host"] and v["url"].startswith("https://")}
    data["pages"] = [p for p in data["pages"] if (identity(p["url"]) or p["url"] in allowed)
                     and identity(p["url"]) not in known]
    return data


def matches(point, pages):
    if point["kind"]!="spot":
        return []
    found = []
    terms = tokens(point.get("name"))
    for source in pages:
        if source["slug"]!=point["slug"]:
            continue
        overlap = terms & tokens(source["title"])
        mentioned = [name for name in source.get("places",[]) if tokens(name) and tokens(name)<=terms]
        distance = None
        if "lat" in source:
            distance = round(distance_m(point["lat"],point["lon"],source))
            if distance>500 or (distance>100 and not overlap):
                continue
        elif not overlap and not mentioned:
            continue
        reasons = []
        if overlap:
            reasons.append("Nom proche")
        elif mentioned:
            reasons.append("Lieu cité dans le document · "+mentioned[0])
        if distance is not None:
            reasons.append(f"à {distance} m")
        found.append(dict(url=source["url"],title=source["title"],distance=distance,
                          reason=" · ".join(reasons),name_match=bool(overlap),checked=source.get("checked")))
    return sorted(found,key=lambda r:(not r["name_match"],r["distance"] if r["distance"] is not None else 501))


def exploration(coverage):
    """Les rapprochements privés restent dans la réponse de l'API Discovery."""
    directory = catalog(set())
    pages = directory["pages"]
    for row in pages:
        row["spots"] = []
        row["known"] = identity(row["url"]) in coverage["internet"]["known"]
    by_url = {p["url"]:p for p in pages}
    for point in coverage["records"]:
        for match in matches(point,pages):
            by_url[match["url"]]["spots"].append(dict(id=point["id"],name=point["name"] or point["type"],
                                                      reason=match["reason"]))
    labels=dict(capacity="Capacité",category="Équipement",website="Site",pricing="Tarification",
                maxstay="Durée maximale",charge="Tarif",seasonal="Ouverture",project="Projet",restriction="Restriction")
    for row in pages:
        facts=row.pop("facts",[])
        row["observations"]=len(facts)
        if row.get("municipal"):
            row["readings"]=[dict(f,label=labels.get(f["field"],f["field"]),
                                  value="Gratuit" if f["value"]=="free" else f["value"]) for f in facts]
        row["targets"]=[]
    for record in coverage["records"]:
        for url in {f["url"] for f in record.get("contributions",[])}:
            if url in by_url:
                by_url[url]["targets"].append(dict(id=record["id"],kind=record["kind"],name=record["name"] or record["type"]))
    for r in directory.get("exploration",{}).get("directory",{}).get("records",[]):
        subset=[p for p in pages if urlsplit(p["url"]).hostname==r["host"]]
        sizes={p.get("sha256"):p.get("packed",0) for p in subset}
        r["impact"]=dict(apports.counts(coverage["records"],r["host"]),pages=len(subset),storage=sum(sizes.values()))
    directory["impact"]=apports.counts(coverage["records"])
    return dict(directory,stats=coverage.get("stats"),communes=coverage["communes"],zone=coverage["zone"],snapshot=coverage["date"])

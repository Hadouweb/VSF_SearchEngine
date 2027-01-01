"""Une fiche par cible. Les preuves web restent datées indépendamment de la lecture VSF."""
from collections import Counter
from datetime import date
import hashlib
import json
from urllib.parse import urlsplit

from crawler.versions import translations
from matching import apports, candidates, identite, pilot_urls, proximite, tarifs
from matching.communes import COMMUNES
from matching.territoire import locate
from matching.service_evidence import distance_m
from storage import discovery


def token(value):
    return hashlib.sha256(value.encode()).hexdigest()[:20]


def web_id(spot):
    return "web-"+token(spot["slug"]+"|"+identite.name_key(spot["name"])+"|"+
                        min(s["url"] for s in spot["sources"]))


def add_source(row, source, field, value, excerpt="", issue="", page=None):
    if not source.get("url") or value is None:
        return
    if field == "website" and (identite.municipal_homepage(value, row.get("slug")) or tarifs.office_homepage(value)):
        return
    fact = dict(field=field, value=value, excerpt=str(excerpt or "")[:320],
                url=source["url"], sha256=source.get("sha256"), date=source.get("checked"),
                issue=issue, page=page)
    if source.get("confidence") is not None:
        fact["confidence"] = source["confidence"]
    if source.get("reconduction"):
        fact.update(reconduction=source["reconduction"],original=source.get("original"))
    # La même capture arrive par les décisions (jour) puis par les pages
    # archivées (horodatage complet). Conserver le détail et les réserves.
    for existing in row["proofs"]:
        if existing == fact:
            return
        if not fact["sha256"] or any(existing[k] != fact[k] for k in
                                    ("url", "sha256", "page", "field", "excerpt")):
            continue
        if (existing["value"] != value and existing.get("original") != value
                and fact.get("original") != existing["value"]):
            continue
        old, new = existing["date"] or "", fact["date"] or ""
        if old != new and not (min(len(old),len(new)) == 10 and old[:10] == new[:10]):
            continue
        if len(new) > len(old):
            existing["date"] = new
        if "confidence" in fact:
            existing["confidence"] = fact["confidence"]
        if "reconduction" in fact:
            existing.update(reconduction=fact["reconduction"],original=fact["original"],value=value)
        if issue and issue not in (existing["issue"] or ""):
            existing["issue"] = " · ".join(filter(None, (existing["issue"], issue)))
        return
    row["proofs"].append(fact)


def public_inputs():
    pages = pilot_urls.catalog(set())["pages"]
    # Reprendre aussi les fiches touristiques ajoutées depuis la campagne initiale.
    from crawler.evidence import TARGET, dossier, clusters, preferred_record
    raw = json.loads(TARGET.read_bytes())
    from crawler.sources import CARD, PORTALS, DIRECTORY
    extra = []
    for p in pages:
        if (not p.get("facts") or "lat" not in p or locate(p) != p["slug"]
                or urlsplit(p["url"]).hostname not in (*PORTALS,DIRECTORY)
                or not CARD.search(p["title"])):
            continue
        extra.append(dict(p, origin="fiche", services={f["service"]:f["excerpt"]
                     for f in p["facts"] if f.get("service") and not f.get("issue")}))
    urls = {s["url"] for r in raw["records"] for s in r["sources"]}
    excluded = translations(urls.union(p["url"] for p in extra))
    pages = [p for p in pages if p["url"] not in excluded]
    extra = [p for p in extra if p["url"] not in excluded]
    records = []
    for original in raw["records"]:
        row = preferred_record(original, excluded)
        if row:
            if row is not original:
                row["previousId"] = web_id(original)
            records.append(row)
    raw["records"] = records
    for group in clusters(extra):
        candidate = dossier(group)
        matches = [r for r in raw["records"] if r["slug"] == candidate["slug"] and "lat" in r
                   and any(s["url"] == t["url"] or (
                       identite.name_key(s["title"]) == identite.name_key(t["title"])
                       and distance_m(s["lat"],s["lon"],t) <= 300)
                       for s in r["sources"] for t in candidate["sources"])]
        if not matches:
            raw["records"].append(candidate)
        elif len(matches) == 1:
            row = matches[0]
            for s in candidate["sources"]:
                if not any(t["url"] == s["url"] for t in row["sources"]):
                    row["sources"].append(s)
            for service in candidate["services"]:
                if not any(s["type"] == service["type"] for s in row["services"]):
                    for proof in service["proofs"]:
                        src = candidate["sources"][proof["source"]]
                        proof["source"] = next(i for i,s in enumerate(row["sources"]) if s["url"] == src["url"])
                    row["services"].append(service)
    return raw, pages


def existing(p):
    statuses = {f["status"] for f in p["contributions"] if not f.get("previous")}
    for d in p["decisions"].values():
        statuses.add({"ajouter":"new","conserver":"confirmed","modifier":"correction",
                      "maintenir":"maintained"}.get(d["action"],"review"))
    if p["partial"] or not p["decisions"]:
        statuses.add("incomplete")
    name = p.get("name") or identite.SERVICES.get(p["type"],p["type"]) or "Sans nom"
    row = dict(id=f'{p["kind"]}-{p["id"]}', vsf=p["id"], name=name, kind=p["kind"],
               slug=p["slug"], type=p["type"], lat=p["lat"], lon=p["lon"],
               state="known", statuses=sorted(statuses), proofs=[], groups=p["groups"],
               decisions=p["decisions"], confiance=p.get("confiance"),
               score=p["score"], level=p["niveau"], partial=p["partial"],
               parent=f'spot-{p["owner"]}' if p.get("owner") else None)
    for f in p["contributions"]:
        issue = "" if f["status"] in ("confirmed","maintained","new","correction") else f["reason"]
        add_source(row,dict(f,checked=f["date"]), f["field"], f["value"], f["excerpt"], issue, f["page"])
    for s in p["sources"] + p["pistes"]:
        add_source(row,dict(s,checked=s.get("date")), "source", s.get("ref"), s.get("extrait"),s.get("motif"))
    return row


def build(coverage, proposals=None):
    web, pages = public_inputs()
    by_url = {p["url"]:p for p in pages}
    matched = candidates.compare(web,coverage["records"],coverage["date"],coverage["zone"])
    rows = {r["id"]:r for r in map(existing,coverage["records"])}

    def resolve(spot, obj, parent=None):
        comp = obj["comparison"]
        kind = "service" if parent else "spot"
        suffix = "-"+obj.get("type","spot")
        ident = web_id(spot)+suffix
        if comp["state"] == "known":
            row = rows[kind+"-"+str(comp["matches"][0]["id"])]
            row.setdefault("aliases", []).append(ident)
        else:
            state = "review" if spot.get("spread",0)>100 else comp["state"]
            row = dict(id=ident,slug=spot["slug"], name=obj["name"], kind=kind, type=obj.get("type"),
                       parent=parent,lat=spot.get("lat"),lon=spot.get("lon"), decisions={},groups=[],
                       state=state,statuses=[state],proofs=[])
            rows[ident] = row
        if spot.get("previousId") and spot["previousId"]+suffix != ident:
            row.setdefault("aliases", []).append(spot["previousId"]+suffix)
        row.update(reason=comp["reason"], matches=comp["matches"], spread=spot.get("spread",0))
        if row["spread"]>100 and "review" not in row["statuses"]:
            row["statuses"].append("review")
        return row

    for source in matched["records"]:
        spot = resolve(source,source)
        children = {}
        for service in source["services"]:
            child = resolve(source,service,spot["id"])
            children[service["type"]] = child
            for proof in service["proofs"]:
                add_source(child,source["sources"][proof["source"]],"category",service["name"],proof["label"])
        for src in source["sources"]:
            add_source(spot,src,"name",src["title"])
            if "capacity" in src:
                add_source(spot,src,"capacity",src["capacity"])
            # Chaque observation garde la date et l'empreinte de sa propre version.
            for page in [by_url.get(src["url"],{}), src]:
                for f in page.get("facts",[]):
                    target = children.get(f["service"]) if f.get("service") else spot
                    if not target or f.get("place") or f.get("contextOnly") or f["field"] in ("name","gps"):
                        continue
                    add_source(target,page,f["field"],f["value"],f.get("excerpt"),f.get("issue"),f.get("page"))
    # Les passages municipaux peuvent compléter un candidat avant même son entrée dans VSF.
    from matching.apports import municipal_candidates
    proposals_web = [dict(r, type="Camping" if "camping" in r["name"].lower() else "Parking")
                  for r in rows.values() if r["kind"]=="spot" and not r.get("vsf")]
    for page in pages:
        if not page.get("municipal"):
            continue
        for fact in page.get("facts",[]):
            matches = municipal_candidates(page,fact,proposals_web)
            if len(matches) != 1:
                continue
            target = rows[matches[0]["id"]]
            if fact.get("service"):
                services = [r for r in rows.values() if r["parent"]==target["id"] and r["type"]==fact["service"]]
                if len(services)!=1:
                    continue
                target=services[0]
            add_source(target,page,fact["field"],fact["value"],fact.get("excerpt"),
                       fact.get("issue") or "À vérifier",fact.get("page"))
    for row in rows.values():
        capacities = {str(f["value"]) for f in row["proofs"] if f["field"]=="capacity"}
        if len(capacities)>1 and "conflict" not in row["statuses"]:
            row["statuses"].append("conflict")
    for item in (proposals or {}).get("records",[]):
        dt = item["dt"]
        position = dt.get("position") or {}
        slug = locate(position)
        if not slug:
            continue
        name = dt["fields"]["name"]
        # Une fiche touristique diffusée sur plusieurs portails ne compte qu'une fois.
        nearby = proximite.within(position, (r for r in rows.values() if r["kind"]=="spot"))
        match = proximite.closest(nearby)
        if match and match[1].get("type") == "Parking" and dt["fields"].get("category") == "Camping":
            # La proximité seule ne rattache pas les équipements du camping au parking.
            match = None
        parent = match[1]["id"] if match else None
        for code in sorted(item["proposals"],key=lambda k:k!="spot"):
            kind = "spot" if code=="spot" else "service"
            found = ([rows[parent]] if kind=="spot" and parent in rows else
                     [r for r in rows.values() if parent and r["parent"]==parent and r["type"]==code])
            if len(found)==1:
                row=found[0]
            else:
                key="dt-"+dt["uuid"]+"-"+code
                state="review" if found or (nearby and not match) or not coverage["zone"] else "unmatched"
                row=dict(id=key,slug=slug,name=name if kind=="spot" else identite.SERVICES.get(code,code),
                         kind=kind,type=code,lat=position["lat"],lon=position["lon"],parent=parent if kind=="service" else None,
                         state=state,statuses=[state],proofs=[],decisions={},groups=[])
                rows[key]=row
            if kind=="spot":
                parent=row["id"]
            src=dict(url="/api/vsf/datatourisme/"+dt["uuid"],checked=dt.get("maj"))
            add_source(row,src,"source",name,item["proposals"][code].get("evidence"))
            if kind=="spot":
                for field in ("address","hours","seasonal","maxstay","website"):
                    if dt["fields"].get(field):
                        add_source(row,src,field,dt["fields"][field])
    as_of = date.fromisoformat(coverage["date"][:10])
    for row in rows.values():
        for proof in row["proofs"]:
            if "confidence" not in proof:
                kind, _ = apports.pilot_source(proof["url"])
                proof["indicative"] = tarifs.indicative(proof["field"], proof["value"], kind, 0,
                                                        as_of, proof["excerpt"])
        row["city"] = COMMUNES[row["slug"]][0]
        row["host"] = rows.get(row["parent"],{}).get("name","")
        row["keywords"] = " ".join(dict.fromkeys([row["host"],*(str(f["value"]) for f in row["proofs"])]))
    records = list(rows.values())
    urls = [dict(url=s["url"],checked=s["checked"],sha256=s["sha256"],status="facts",extractor="web-1")
            for r in web["records"] for s in r["sources"]]
    urls.extend(dict(url=p["url"],checked=p["checked"],sha256=p["sha256"],status=p.get("retention","facts"),
                     extractor="pilot-1") for p in pages if p.get("checked") and p.get("sha256"))
    backend = "cache"
    if discovery.enabled():
        discovery.initialize()
        version = token(json.dumps([records,urls],ensure_ascii=False,sort_keys=True))
        records = discovery.snapshot(records,coverage["date"],version,urls)
        backend = "PostgreSQL / PostGIS"
    return dict(records=records,backend=backend,date=coverage["date"],zone=coverage["zone"],
                communes=coverage["communes"],collection=dict(date=web["date"]),
                counts=dict(Counter(r["state"] for r in records)))

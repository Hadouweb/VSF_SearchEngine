"""Figer le résultat web d'une collecte terminée, sans importer de relevé VSF."""
from collections import Counter
from datetime import datetime
import hashlib
from pathlib import Path
import re
from urllib.parse import urlsplit

from crawler.sources import SEEDS, allowed
from crawler.versions import translations
from crawler.observations import SERVICES as PATTERNS
from matching.identite import SERVICES, name_key, place_terms
from matching.service_evidence import distance_m
from matching.territoire import COMMUNES, locate

TARGET = Path(__file__).with_name("evidence.json")
HOSTS = {urlsplit(s).netloc for s in SEEDS}
METRICS = ("requests", "traffic", "discovered", "documents", "maps", "html", "pdf",
           "ocr", "pending", "repeatedLinks", "redirectDuplicates")


def separation(a, b):
    return distance_m(a["lat"], a["lon"], b)


def same(a, b):
    if a["slug"] != b["slug"] or a["origin"] != b["origin"]:
        return False
    exact = name_key(a["title"]) == name_key(b["title"])
    if a["origin"] == "liste":
        return exact and a["capacity"] == b["capacity"]
    distance = separation(a, b)
    left, right = (place_terms(r["title"], r["slug"]) for r in (a, b))
    return distance <= 300 and (exact or (bool(left) and left == right))


def clusters(leads):
    # La fusion d'une campagne courte avec le lot précédent repasse ici.
    leads = list(leads)
    excluded = translations(r["url"] for r in leads)
    groups = []
    for lead in sorted(leads, key=lambda a: (a["slug"], a["title"], a["url"])):
        if lead["url"] in excluded:
            continue
        # Éviter la fusion par chaînage A-B-C si A et C sont trop éloignés.
        for group in groups:
            if all(same(lead, other) for other in group):
                group.append(lead)
                break
        else:
            groups.append([lead])
    return groups


def preferred_record(record, excluded):
    """Relire les anciens lots sans réattribuer les preuves d'une traduction."""
    sources = record["sources"]
    if not any(s["url"] in excluded for s in sources):
        return record
    leads = []
    for i, source in enumerate(sources):
        if source["url"] in excluded:
            continue
        services = {s["type"]: p["label"] for s in record["services"]
                    for p in s["proofs"] if p["source"] == i}
        leads.append(dict(source, services=services, slug=record["slug"],
                          origin="fiche" if "lat" in source else "liste"))
    return dossier(leads) if leads else None


def dossier(group):
    located = group[0]["origin"] == "fiche"
    # Centre observé, jamais de coordonnées inventées pour les mentions textuelles.
    first = min(group, key=lambda a: (sum(separation(a, b) for b in group) if located else 0,
                                      -len(a["services"]), len(a["title"])))
    sources = []
    services = {}
    for lead in group:
        proof = {k:lead[k] for k in ("title", "url", "sha256", "checked")}
        if located:
            proof.update(lat=lead["lat"], lon=lead["lon"])
            # Liste fermée de faits pratiques. Ne jamais embarquer de texte libre.
            if lead.get("facts"):
                from crawler.observations import place_facts
                proof["facts"] = []
                for f in lead["facts"]:
                    if f["field"] not in ("pricing","rate","hours","seasonal","maxstay","height"):
                        continue
                    if any(v["field"]==f["field"] and v["value"]==f["value"]
                           for v in place_facts(f["excerpt"])):
                        proof["facts"].append({k:f[k] for k in ("field","value","excerpt","issue","year") if k in f})
        else:
            proof["capacity"] = lead["capacity"]
        for code, excerpt in lead["services"].items():
            services.setdefault(code, []).append(dict(source=len(sources), label=excerpt))
        sources.append(proof)
    result = dict(name=first["title"], slug=first["slug"], sources=sources,
                  services=[dict(type=t, name=SERVICES[t], proofs=services[t]) for t in sorted(services)])
    if located:
        spread = max(separation(a, b) for a in group for b in group)
        result.update(lat=first["lat"], lon=first["lon"], spread=round(spread))
    else:
        result["capacity"] = first["capacity"]
    return result


def numeric(row, keys):
    if any(type(row.get(k, 0)) not in (int, float) or row.get(k, 0) < 0 for k in keys):
        raise ValueError("Mesure invalide")
    return {k:row.get(k, 0) for k in keys}


def freeze(raw, size):
    sites = raw["sites"]
    if tuple(s["seed"] for s in sites) != SEEDS or set(k for k,v in raw["parents"].items() if v is None) != set(SEEDS):
        raise ValueError("Entrées différentes de la campagne")
    started, ended = (datetime.fromisoformat(raw[k]) for k in ("started", "date"))
    if abs((ended-started).total_seconds()-raw["seconds"]) > 2:
        raise ValueError("Durée incohérente")
    journal = raw["journal"]
    leads = raw["leads"]
    total = numeric(raw["total"], (*METRICS, "peak", "errors", "storage"))
    if (any(total[k] != sum(s.get(k,0) for s in sites) for k in METRICS)
            or total["discovered"] + len(SEEDS) != len(raw["parents"])
            or total["documents"] != len(journal["current"])
            or total["documents"] != total["html"] + total["pdf"]
            or len(leads) != sum(s["leads"] for s in sites)):
        raise ValueError("Bilan incohérent")
    public_sites = []
    for site in sites:
        public_sites.append(dict(seed=site["seed"], errors=sum(site["errors"].values()),
                                 **numeric(site, (*METRICS, "leads", "seconds"))))
    for row in leads:
        url = row["url"]
        host = urlsplit(url).netloc
        digest = row["sha256"]
        key = hashlib.sha256(url.encode()).hexdigest()+":"+digest
        proof = journal["proofs"].get(key, {})
        if (host not in HOSTS or allowed(host, url, url) != url or not re.fullmatch("[a-f0-9]{64}", digest)
                or journal["current"].get(url, {}).get("sha256") != digest
                or not any(f["value"] == row["title"] for f in proof.get("facts", []))
                or not row["title"] or row["slug"] not in COMMUNES or row["origin"] not in ("fiche", "liste")
                or (row["origin"] == "fiche" and locate(row) != row["slug"])
                or (row["origin"] == "liste" and (row["services"] or type(row["capacity"]) is not int))
                or any(k not in PATTERNS or not re.fullmatch(PATTERNS[k], value, re.I)
                       for k, value in row["services"].items())
                or not started <= datetime.fromisoformat(row["checked"]) <= ended):
            raise ValueError("Origine ou position invalide")
    records = [dossier(group) for group in clusters(leads)]
    spots = [r for r in records if "lat" in r]
    services = sum(len(r["services"]) for r in spots)
    modes = Counter(p["mode"] for p in journal["current"].values())
    total.update(mentions=len(leads), serviceMentions=sum(len(r["services"]) for r in leads),
                 spots=len(spots), services=services, unlocated=len(records)-len(spots),
                 duplicates=len(leads)-len(records), metadata=modes["metadata"], retry=modes["retry"],
                 serviceDuplicates=sum(len(r["services"]) for r in leads)-services,
                 retainedBytes=size, evidencePages=len({r["url"] for r in leads}))
    return dict(started=started.isoformat(), date=ended.isoformat(), seconds=raw["seconds"],
                requested=raw["requested"], sites=public_sites, total=total, records=records)

"""Rapprochement local des sources ciblées. Les pistes territoriales restent à vérifier."""
from collections import Counter
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/explorations"
INDEX = OUT / "preuves.json"

EQUIPMENT = {
    "shower": r"\bdouches?\b",
    "toilets": r"\b(?:wc|toilettes)\b",
    "dump": r"borne de vidange|vider leurs eaux usées|vidange (?:des |pour les )?eaux",
    "picnic_table": r"tables? de pique.nique",
    "spot": r"\bcamping[ -]?cars?\b",
}
SHARED = re.compile(r"sanitaires?|cabines? (?:individuelles? )?de douche|bloc (?:principal|secondaire)|cabines? individuelles?|espace accessible PMR",re.I)
UNRELATED = re.compile(r"privati[fv]|privé|cani-|chien|mobil.home|chambre|salle (?:de |d.)[be]|sans douche|pas de|interdit|ferm[ée]|indisponible|bain nordique",re.I)


def excerpt_at(text, start, end):
    left = text.rfind(" ",0,max(0,start))
    right = text.find(" ",end)
    return ("… " if left>=0 else "") + text[left+1:right if right>=0 else None] + (" …" if right>=0 else "")


def find_evidence(text, kind):
    for match in re.finditer(EQUIPMENT[kind], text, re.I):
        context = text[max(0,match.start()-115):match.end()+65]
        if kind in ("shower","toilets") and not SHARED.search(context):
            continue
        if UNRELATED.search(context):
            continue
        if kind=="spot" and not re.search(r"emplacement|caravane|tente|stationnement|aire de vidange",context,re.I):
            continue
        return excerpt_at(text,match.start()-130,match.end()+110)


def territory_excerpt(text, spec, kind):
    # Commune et parking précis sur une même ligne dans les guides multi-sites.
    marker = spec.get("passage")
    if marker:
        start = text.casefold().find(marker.casefold())
        if start<0:
            return None
        if spec.get("document",spec["url"]).endswith(".pdf"):
            return text[start:start+140].split(" Camping ")[0]
        if kind=="spot":
            return excerpt_at(text,start-140,start+100)
        block = text[start:start+500]
        match = re.search(EQUIPMENT[kind],block,re.I)
        if match:
            return excerpt_at(block,match.start()-120,match.end()+90)
    else:
        # Sans repère plus précis, chercher une mention locale sur la même page.
        excerpt = find_evidence(text,kind)
        if excerpt and spec.get("repere",spec["commune"]).casefold() in excerpt.casefold():
            return excerpt


def read_index():
    return json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else {}


def collect():
    from crawler.fiabilite import extract
    from storage.raw_storage import load_raw_document
    config = json.loads((ROOT/"config/sources_fiabilite.json").read_text(encoding="utf-8"))
    latest = {}
    for path in sorted(OUT.glob("*/*.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        for key in report["groups"]:
            if key in config and report["seed"]==config[key]["url"] and (report["pages"] or key not in latest):
                latest[key] = report
    by_url = {report["seed"]:report for report in latest.values()}
    index = {}
    for key, report in latest.items():
        spec = config[key]
        pages = []
        extra = by_url.get(spec.get("document"),{}).get("pages",[])
        for page in report["pages"]+extra:
            text = page["text"]
            if len(text)<900 and (page.get("archive") or "").endswith(".html.gz"):
                _, text = extract(load_raw_document(page["archive"]), page["url"], "text/html")
            if text.strip():
                pages.append((page, " ".join(text.split())))
        info = dict(**spec, documents=len(pages), preuves={})
        for kind in spec["cibles"]:
            for page, text in pages:
                if spec["role"]=="territoire":
                    if spec.get("document") and page["url"]!=spec["document"]:
                        continue
                    excerpt = territory_excerpt(text,spec,kind)
                else:
                    excerpt = find_evidence(text,kind)
                if excerpt:
                    info["preuves"][kind] = dict(url=page["url"], date=page["date"], titre=page["title"],
                                                  empreinte=page["hash"], extrait=excerpt)
                    break
        index[key] = info
    return index


def supplement(group, point, index):
    info = index.get(str(group.get("info",{}).get("groupe")))
    kind = "spot" if point["kind"]=="spot" else point["type"]
    if not info or info["commune"]!=group["info"]["commune"] or kind not in info["cibles"]:
        return None, None
    status = dict(url=info["url"], documents=info["documents"], etat="sans_preuve")
    evidence = info["preuves"].get(kind)
    if not evidence:
        return status, None
    # Une URL de commune ne suffit pas à identifier un parking ou des WC voisins.
    linked = group["strong"] and (kind=="spot" or point.get("linked"))
    valid = info["role"]=="gestionnaire" and linked
    status["etat"] = "retenu" if valid else "piste"
    origin = urlsplit(evidence["url"]).hostname.removeprefix("www.")
    reason = "Équipement documenté par le gestionnaire · accès extérieur non déduit"
    if kind=="spot":
        reason = "Accueil des camping-cars mentionné par le gestionnaire"
    if not valid:
        reason = "Piste documentaire · emplacement ou identité à vérifier, sans incidence sur le score"
    return status, dict(**evidence, ref="E"+evidence["empreinte"][:8], origine=origin, motif=reason,
                        osm=0, web=25 if valid else 0, usage=(30 if kind=="spot" else 24) if valid else 0,
                        exclusion="", reserve="", fiable=valid)


if __name__=="__main__":
    index = collect()
    OUT.mkdir(exist_ok=True,parents=True)
    tmp = INDEX.with_suffix(".partial")
    tmp.write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(INDEX)
    print(len(index),"dossiers",Counter(k for item in index.values() for k in item["preuves"]))

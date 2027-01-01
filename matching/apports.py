"""Comparer les archives du pilote dans la revue privée, sans aucune écriture."""
from collections import defaultdict
import re
from urllib.parse import urlsplit
from crawler.annuaire import OPERATORS
from crawler.communes import DIRECTORY,TOWNS
from matching import tarifs,identite,proximite
from matching.service_evidence import distance_m

OUTCOMES=("new","confirmed","conflict","correction","review","maintained")
LABELS=dict(new="Enrichissement",confirmed="Confirmation",conflict="Contradiction",
            correction="Correction proposée",review="À vérifier",maintained="Valeur VSF maintenue")


def municipal_candidates(page,fact,spots):
    """Le sujet d’un passage prime sur le titre, souvent commun à plusieurs parkings."""
    from matching.pilot_urls import tokens
    place=fact.get("place")
    if not place or fact.get("contextOnly") or page.get("temporary"):
        return []
    matches=[]
    for p in spots:
        if p["slug"]!=page["slug"]:
            continue
        name=p.get("name") or ""
        key=identite.name_key(name)
        if place in ("Gare","Champ de foire","Place de Bretagne","Vieux Paimpol"):
            # Éviter les mentions incidentes comme « camping près de la gare ».
            parking=identite.name_key(place)
            hit=key in {parking,"parking"+parking,"parking"+parking+"paimpol"}
            hit=hit and p.get("type") in ("Parking","parking")
        elif place=="Roudou-Hellou" and page["slug"]=="plehedel" and "etang" in tokens(name):
            # L'office et le portail départemental situent l’aire de l’étang à Roudou Hellou.
            hit=distance_m(p["lat"],p["lon"],{"lat":48.6917821,"lon":-3.0071188})<=100
        else:
            terms=tokens(place)
            hit=bool(terms) and terms<=tokens(name)
            if place in ("Neptune","Cruckin"):
                hit=hit and p.get("type") in ("Camping","camp_site")
        if hit:
            matches.append(p)
    return matches


def assign(items,pages):
    from matching.pilot_urls import tokens
    result=defaultdict(list)
    spots=[p for p in items.values() if p["kind"]=="spot"]
    services=defaultdict(list)
    for p in items.values():
        if p["kind"]=="service" and p.get("owner"):
            services[p["owner"],p["slug"],p["type"]].append(p["id"])
    def attach(page,fact,spot):
        if kind:=fact.get("service"):
            ids=services[spot["id"],spot["slug"],kind]
            if len(ids)!=1 or distance_m(spot["lat"],spot["lon"],items["service",ids[0]])>proximite.LIMIT_M:
                return
            target="service",ids[0]
        else:
            target="spot",spot["id"]
        result[target].append((page,fact))

    for page in pages:
        if not page.get("facts"):
            continue
        host=urlsplit(page["url"]).hostname
        if host in TOWNS and page.get("municipal"):
            for fact in page["facts"]:
                candidates=municipal_candidates(page,fact,spots)
                if len(candidates)==1:
                    attach(page,fact,candidates[0])
            continue
        title=page.get("place",page["title"].split(" · ")[0])
        # Une fiche de plage ou de port ne décrit pas le parking voisin.
        if not (page.get("place") or re.search(r"\b(aire|camping|parking|stationnement)\b",title,re.I)):
            continue
        if "lat" in page or "lon" in page:
            match=proximite.nearest(page,spots)
            if match:
                for fact in page["facts"]:
                    attach(page,fact,match[1])
            continue
        terms=tokens(title)-{"municipal","services","estivale","stationnements","accueil","ferme","habitant","pratique"}
        candidates=[]
        for p in spots:
            if p["slug"]!=page["slug"]:
                continue
            overlap=terms & tokens(p.get("name"))
            if not overlap:
                continue
            elif host in OPERATORS:
                if p.get("type") not in {"Camping","camp_site"}:
                    continue
            elif not ((page.get("place") and terms<=overlap) or
                      (page.get("qualified") and identite.name_key(p.get("name") or "")==identite.name_key(title))):
                continue
            candidates.append(p)
        if len(candidates)!=1:
            continue
        for fact in page["facts"]:
            attach(page,fact,candidates[0])
    return result


def pilot_source(url):
    host = urlsplit(url).hostname
    if host in OPERATORS or host in TOWNS:
        return "gestionnaire", host
    if host == DIRECTORY or url.startswith("/api/vsf/datatourisme/"):
        return "organisme", "cotes-armor"
    return tarifs.source_for(url)


def evidence(assigned,today):
    for p,f in assigned:
        kind,family=pilot_source(p["url"])
        # Une fiche touristique syndiquée ne vaut pas plusieurs confirmations.
        if kind in ("office","organisme"):
            family="tourisme-pilote"
        src=dict(type=kind,origine=family,lieu=20,url=p["url"],collecte=p["checked"][:10],
                 ref="E"+p["sha256"][:12],empreinte=p["sha256"],validite=f.get("year"),
                 extrait=f["excerpt"],pilot=True,municipal=bool(p.get("municipal")),page=f.get("page"))
        if f["field"]=="gps":
            src["position"]=(p["lat"],p["lon"])
        pairs=[(f["field"],f["value"],f.get("issue",""))]
        if f["field"]=="rate":
            pairs=tarifs.web_values(dict(champ="Forfait journalier",documentaire=f["value"],tag="info"))
        for field,value,issue in pairs:
            proof = tarifs.evidence(field,value,src.copy(),today,issue)
            if (f.get("year") and int(f["year"])!=today.year and not proof["source"].get("report_possible")
                    and not proof["source"].get("reconduction")):
                proof["reserve"]="Grille d’une autre année · "+str(f["year"])
            yield proof


def results(decisions,partial):
    """Une seule décision par champ. Garder les références et le contexte d'origine."""
    for field,d in decisions.items():
        current=d["actuel"]
        action=d["action"]
        for option in d["valeurs"]:
            if option.get("miroir"):
                continue
            for proof in option["preuves"]:
                src=proof["source"]
                if not src.get("pilot"):
                    continue
                outcome="review"
                kept = (action=="maintenir" and field=="pricing" and proof["valeur"]==current=="paid")
                if not (partial and field not in ("name","gps","category")) and (not proof["reserve"] or kept):
                    if action=="conserver":
                        outcome="confirmed"
                    elif action=="maintenir":
                        outcome="maintained"
                    elif action=="ajouter":
                        outcome="new"
                    elif action=="modifier":
                        outcome="correction"
                    elif field=="pricing" and current in ("paid","free") and current!=proof["valeur"]:
                        outcome="conflict"
                    elif field=="pricing" and len(d["valeurs"])>1:
                        outcome="conflict"
                    elif field=="charge" and current and current not in ("masked","[masqué]","unknown"):
                        old,new=(tarifs.value_key(field,v) for v in (current,proof["valeur"]))
                        if isinstance(old,tuple) and isinstance(new,tuple) and old[1] and old[1:]==new[1:] and old!=new:
                            outcome="conflict"
                    elif field=="capacity" and str(current).isdigit() and str(proof["valeur"]).isdigit() and int(current)!=int(proof["valeur"]):
                        outcome="conflict"
                yield dict(municipal=src.get("municipal",False),page=src.get("page"),field=field,value=proof["valeur"],url=src["url"],date=src["collecte"],
                           excerpt=src["extrait"],ref=src["ref"],sha256=src["empreinte"],confidence=proof["score"],status=outcome,label=LABELS[outcome],
                           reconduction=src.get("reconduction"), original=src.get("valeur_origine"),
                           reason=proof["reserve"] or d["motif"])


def counts(records,host=None,*,detail=False,municipal=False):
    targets=set()
    fields=defaultdict(list)
    for row in records:
        target=(row["kind"],row["id"])
        for f in row.get("contributions",[]):
            if municipal and not f.get("municipal"):
                continue
            if host and urlsplit(f["url"]).hostname!=host:
                continue
            targets.add(target)
            fields[target,f["field"]].append(f)
    # Plusieurs URL identiques ne multiplient pas le nombre de champs.
    totals=dict.fromkeys(OUTCOMES,0)
    dossiers=defaultdict(set)
    for (target,_),proofs in fields.items():
        values={f["status"] for f in proofs}
        key=next(k for k in ("conflict","review","correction","new","confirmed","maintained") if k in values)
        totals[key]+=1
        if key=="new" and all(f.get("previous",False) or (municipal and f.get("previousMunicipal")) for f in proofs):
            key="previous"
        dossiers[key].add(target)
    if detail:
        totals["dossiers"]={k:len(dossiers[k]) for k in (*OUTCOMES,"previous")}
    return dict(totals,files=len(targets),spots=sum(k=="spot" for k,_ in targets),
                services=sum(k=="service" for k,_ in targets))

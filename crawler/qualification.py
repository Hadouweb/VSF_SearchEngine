"""Échantillon public borné, séparé du parcours des sources autorisées."""
from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection
from ipaddress import ip_address
import json
import re
import socket
import time
from urllib.parse import urljoin, urlsplit
from urllib.request import build_opener, HTTPSHandler, ProxyHandler, getproxies

from bs4 import BeautifulSoup
from crawler import exploration as ex
from crawler.annuaire import DOMAIN, PORTALS, status
from crawler.communes import DIRECTORY, TOWNS, local

# Lorsque le proxy résout lui-même les noms, limiter les sondages aux hôtes relus.
PROXY_SCOPE = {
    "abbayebeauport.com",
    "cinemapaimpol.fr",
    "connaisancedumonde.com",
    "festival-paimpol-mon-amour.fr",
    "paimpol-festival.bzh",
    "www.abbayebeauport.com",
    "www.bobinesdefemme.com",
    "www.brehat-evasion.fr",
    "www.bretagne.bzh",
    "www.cad22.com",
    "www.chateaudelanloup.bzh",
    "www.dalmardmarine.com",
    "www.guingamp-paimpol-agglo.bzh",
    "www.guingamp-paimpol.mobi",
    "www.itirando.bzh",
    "www.lanloup-hebergements.com",
    "www.limagequiparle.org",
    "www.manoirdelanoeverte.fr",
    "www.touristerezh-breizh.bzh",
    "www.vivarmor.fr",
}
INSTITUTIONS = set(TOWNS) | set(PORTALS) | {DIRECTORY}
TOPIC = re.compile(r"camping[ -]?cars?|aire (?:de |d.)service|vidange|eau potable|parking|stationnement|pique.nique|sanitaires|toilettes|terrain de camping|emplacements? (?:de |pour )?(?:camping|tentes?)", re.I)
TOWNS_RE = re.compile(r"\b(pl[eé]h[eé]del|lanloup|paimpol)\b",re.I)
LINK = re.compile(r"parking|stationnement|camping|pique-nique|vidange|infos?-pratiques?|informations?-pratiques?|comment-venir|acces|venir-|services",re.I)


def public_opener(host):
    if not DOMAIN.fullmatch(host) or status(host)[0]!="pending":
        raise ex.Skip("Hôte hors qualification")

    if getproxies().get("https"):
        if host not in PROXY_SCOPE:
            raise ex.Skip("Hôte à valider pour le proxy")
        return build_opener(ex.NoRedirect()).open

    class PublicConnection(HTTPSConnection):
        def connect(self):
            if self.host!=host or self.port!=443 or self._tunnel_host:
                raise ex.Skip("Destination refusée")
            # Épingler la résolution contrôlée tout en vérifiant le certificat du nom.
            addresses = socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
            ips = [ip_address(a[4][0]) for a in addresses]
            if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in ips):
                raise ex.Skip("Destination non publique")
            connect = self._create_connection
            self._create_connection = lambda addr,*a,**kw: connect((str(ips[0]),443),*a,**kw)
            super().connect()

    class PublicHandler(HTTPSHandler):
        def https_open(self, req):
            return self.do_open(PublicConnection, req)
    return build_opener(ProxyHandler({}),PublicHandler(),ex.NoRedirect()).open


def read_page(url,body):
    soup = BeautifulSoup(body,"lxml")
    title = soup.find("h1") or soup.title
    title = title.get_text(" ",strip=True) if title else ""
    links = set()
    for a in soup.select("a[href]"):
        target = urljoin(url,a["href"]).split("#")[0]
        if (local(target,urlsplit(url).hostname) and LINK.search(urlsplit(target).path) and not re.search(r"accessibilite|accessoires",target,re.I)
                and re.fullmatch(r"https://[a-z0-9.-]+/[\w./%-]*",target,re.ASCII)
                and not ex.is_crawl_trap(target) and not target.lower().endswith(".pdf")):
            links.add(target)
    for tag in soup.select("nav,header,footer,script,style,noscript,form,aside"):
        tag.decompose()
    text = " ".join((soup.find("main") or soup).stripped_strings)
    page = dict(url=url,title=title[:100],towns=sorted({m.lower().replace("é","e") for m in TOWNS_RE.findall(text)}),
                topic=bool(TOPIC.search(text)),length=len(text),
                dated=bool(re.search(r"\b(?:tarifs?|saison|ouverture)\s+(?:de\s+)?"+ex.today()[:4]+r"\b",text,re.I)))
    return page,sorted(links,key=lambda u:(not bool(TOPIC.search(u)),len(u),u))


def sample(row,budget):
    host = row["host"]
    pages,errors = [],[]
    try:
        client = ex.Client(host,budget,sample=True)
        client.robots()
        queue = [client.base+"/"]
        seen = set()
        while queue:
            url = queue.pop(0)
            try:
                final,body = client.get(url)
                if final in seen:
                    continue
                seen.add(final)
                page,links = read_page(final,body)
                pages.append(page)
                if len(pages)==1:
                    queue = [u for u in links if u not in seen]
            except ex.Skip as err:
                errors.append(str(err))
    except ex.Expired:
        raise
    except (ex.Stop,ex.Skip) as exc:
        errors.append(str(exc))
    except (OSError,ValueError,HTTPException) as exc:
        errors.append(type(exc).__name__)
    return dict(host=host,pages=pages,errors=errors)


def probe(minutes=10):
    with ex.locked(ex.ROOT):
        data=json.loads(ex.OUTPUT.read_bytes())
        if not (ex.ROOT/"budget.json").exists() or minutes<1:
            raise ex.Stop("Journal manquant")
        budget=ex.Budget(ex.ROOT)
        budget.deadline=time.monotonic()+minutes*60
        from crawler.observations import enrich
        enrich(data["pages"],ex.ROOT)
        budget.check()
        return screen(data["exploration"]["directory"]["records"],budget)


def screen(records,budget):
    d=budget.session
    start=d["requests"],d["traffic"]
    report=dict(date=datetime.now(timezone.utc).isoformat(timespec="seconds"),samples=[])
    previous=budget.root/"samples.json"
    saved=json.loads(previous.read_bytes())["samples"] if previous.exists() else []
    report["samples"]=saved
    for row in records:
        if row["state"]!="pending" or status(row["host"])[0]!="pending":
            continue
        budget.check()
        result=sample(row,budget)
        print("Qualification",row["host"],len(result["pages"]),flush=True)
        report["samples"]=[s for s in report["samples"] if s["host"]!=row["host"]]
        report["samples"].append(result)
        report.update(requests=d["requests"]-start[0],traffic=d["traffic"]-start[1])
        if budget.used+len(json.dumps(report,ensure_ascii=False,indent=2).encode())+1>budget.limits["storage"]:
            raise ex.Stop("Stockage")
        path=budget.root/"samples.json"
        previous_size=path.stat().st_size if path.exists() else 0
        ex.write(path,report)
        budget.used+=path.stat().st_size-previous_size
    return report


def decide(row,result):
    from matching.identite import name_key
    host = row["host"]
    if status(host)[0]!="pending" or host!=result["host"]:
        return
    pages=result["pages"]
    reliable=bool("DATAtourisme" in row["origins"] or INSTITUTIONS.intersection(row["via"]))
    substantial=[p for p in pages if p["length"]>=180]
    identified=any(any(name_key(w) in host for w in re.findall(r"\w{5,}",p["title"])
                       if name_key(w) and name_key(w) not in {"paimpol","lanloup","plehedel","accueil","www"})
                   for p in substantial)
    def places(p):
        return set(p["towns"]) & set(row["towns"] or TOWNS.values())
    scope=[dict(url=p["url"],slug=next(iter(places(p)))) for p in substantial
           if p["topic"] and len(places(p))==1 and local(p["url"],host) and p["title"]]
    parts=dict(reference=25*reliable,geography=25*any(places(p) for p in substantial),
               topic=25*any(p["topic"] for p in substantial),identity=15*identified,
               recent=10*any(p["dated"] and p["topic"] for p in substantial))
    score=sum(parts.values())
    state="pending"
    label="Pertinence à vérifier"
    if result["errors"]:
        label="Accès incomplet · "+result["errors"][0]
    elif not substantial:
        label="Contenu insuffisant"
    elif score>=75 and scope and reliable:
        state,label="active","Autorisation limitée aux pages locales retenues"
    elif score<40 and len(substantial)>=2 and not parts["topic"] and not parts["geography"]:
        state,label="excluded","Aucun indice local ou thématique sur les pages lues"
    elif score>=75:
        label="Page locale précise à identifier"
    row.update(state=state,label=label,qualification=dict(score=score,parts=parts,
               read=len(pages),allowed=scope if state=="active" else []))


def apply(records,report):
    samples={s["host"]:s for s in report["samples"]}
    for row in records:
        if row["host"] in samples:
            decide(row,samples[row["host"]])


def collect(row,budget,*,stats=None):
    """Relire les URL exactes sans élargir le parcours ou suivre un autre domaine."""
    host=row["host"]
    client=ex.Client(host,budget,sample=True)
    client.robots()
    for entry in row["qualification"]["allowed"]:
        url=entry["url"]
        if not local(url,host) or entry["slug"] not in TOWNS.values():
            continue
        client.exact=url
        final,body=client.get(url)
        page,_=read_page(final,body)
        if stats is not None:
            stats["html"]+=1
        from crawler.retention import targeted
        if final==url and page["topic"] and entry["slug"] in page["towns"] and page["title"]:
            row=dict(url=url,title=page["title"],slug=entry["slug"],depth=0,qualified=True)
            yield targeted(budget,url,body,"html",row,TOPIC)
        else:
            targeted(budget,final,body,"html",None,TOPIC)


def refresh():
    from crawler.observations import enrich
    with ex.locked(ex.ROOT):
        data=json.loads(ex.OUTPUT.read_bytes())
        report=json.loads((ex.ROOT/"samples.json").read_bytes())
        budget=ex.Budget(ex.ROOT)
        budget.check()
        x=data["exploration"]
        if not budget.path.exists() or any(budget.archives[k]<n for k,n in x["archives"].items()):
            raise ex.Stop("Stockage incomplet")
        budget.journal.check_catalog(data)
        apply(x["directory"]["records"],report)
        x["qualification"]={k:report[k] for k in ("date","requests","traffic")}
        x.update({k:budget.data[k] for k in ("requests","traffic","month","day")})
        x["storage"]=budget.used-1_000_000
        x["warning"]=x["storage"]*100>=budget.limits["warning"]*budget.limits["storage"]
        enrich(data["pages"],ex.ROOT)
        x["limits"]=budget.limits
        ex.write(ex.OUTPUT,data)


if __name__=="__main__":
    probe()
    refresh()

"""Lecture des sources publiques des trois communes. Pas de catalogue ni de connexion à VSF."""
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import HTTPException
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic
from urllib.parse import urljoin, urlsplit, unquote

from lxml import etree

from crawler import exploration as ex, mairies as m
from crawler.annuaire import PORTALS, portal_position
from crawler.communes import TOWNS, DIRECTORY, SITEMAP, local
from crawler.observations import place_facts
from crawler.versions import FrenchVersions, version
from matching.territoire import locate

# Aucun nom de spot, coordonnées ou lien de fiche. Les plans sont des entrées explicites.
SEEDS=(
    "https://plehedel.fr/",
    "https://www.lanloup.bzh/",
    "https://www.ville-paimpol.fr/",
    "https://www.cotesdarmor.com"+SITEMAP,
    "https://www.guingamp-paimpol.com/sitemap.xml/",
    "https://www.tourismebretagne.com/sitemap.xml/",
    "https://www.guingamp-paimpol-agglo.bzh/",
    "https://www.guingamp-paimpol.mobi/",
    "https://www.cad22.com/",
    "https://www.bretagne.bzh/",
)
AREA=re.compile(r"(?<![a-z0-9])(pl[eé]h[eé]del|lanloup|paimpol)(?![a-z0-9])",re.I)
THEME=re.compile(r"\b(?:campings?|aires?|stationnement|parkings?|autocaravanes?|bivouac|eau[- ]potable|vidange|sanitaires|toilettes|pique[- ]nique|motorhome|campers?|fourgon)",re.I)
PATH=re.compile(r"parking|stationnement|camping|aire-|/aires/|vidange|sanitaires|toilettes|pique-nique|eau-potable|mobilite|venir-|se-deplacer|acces|infos?-pratiques?|hebergement|tourisme",re.I)
PLAN=re.compile(r"(?:sitemap|plan-du-site)[^/?]*\.xml/?$",re.I)
CARD=re.compile(r"\b(?:camping|aire (?:d|de|pour|am[eé]nag)|parking|stationnement|bivouac|halte (?:de |pour )?camping)",re.I)
LIST=re.compile(r"(?:^|[–—•;:])\s*[-–—•]?\s*([A-ZÀ-Ü][\wÀ-ÿ'’ -]{1,61}?)\s*:\s*(\d{1,5})\s+places?\b")
BLOCK=re.compile(r"/(?:admin|wp-admin|wp-login|feed|wp-json|logout|connexion|recherche|agenda|calendrier|booking|cart|checkout)(?:/|$|\.)",re.I)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def allowed(host,base,href):
    if not href or not isinstance(href,str):
        return
    if host in TOWNS:
        return m.canonical(base,href,host)
    try:
        url=urljoin(base,href).split("#")[0]
        if not local(url,host) or not url.isascii():
            return
        path=unquote(urlsplit(url).path)
        if not path.isprintable() or any(v in path for v in ("..","//","%","?","#","\\")) or BLOCK.search(path):
            return
        if PLAN.search(path):
            return url if host in PORTALS or host==DIRECTORY else None
        if Path(path).suffix.lower() not in ("",".html",".htm",".pdf"):
            return
        if path=="/" or (PATH.search(path) and (host=="www.guingamp-paimpol-agglo.bzh" or AREA.search(path))):
            return url
    except (ValueError,UnicodeError):
        return


class Reader(ex.Client):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.versions=FrenchVersions()

    def accepts(self,url):
        return allowed(self.host,self.base+"/",url)==url and not self.versions.excluded(url)

    def alternate(self,base,url,nodes):
        links=[]
        for node in nodes:
            rel=node.get("rel",[])
            if isinstance(rel,str):
                rel=rel.split()
            if node.get("hreflang") and "alternate" in (v.lower() for v in rel):
                href=allowed(self.host,base,node.get("href"))
                if href and not PLAN.search(href):
                    links.append((node.get("hreflang"),href))
        return self.versions.alternate(url,links)

    def french_page(self,url,soup):
        foreign=self.versions.register(url,soup.html.get("lang","") if soup.html else "")
        target=self.alternate(url,url,soup.select("link[hreflang][href],a[rel][hreflang][href]"))
        if target or not foreign:
            return target
        # Certains sélecteurs de langue ne déclarent pas rel=alternate.
        key,_=version(url)
        for link in soup.select("a[href]"):
            href=allowed(self.host,url,link.get("href"))
            if href and version(href)[0]==key:
                self.versions.register(href,link.get("hreflang",""))
        return self.versions.preferred(url)


def position(soup):
    data=portal_position(soup)
    if data and locate(data):
        return data
    for node in soup.select("[data-gl]"):
        raw=node.get("data-gl","")
        if re.fullmatch(r"[0-9.]+,\s*-?[0-9.]+",raw):
            try:
                lat,lon=map(float,raw.split(","))
                data=dict(lat=lat,lon=lon)
                if locate(data):
                    return data
            except ValueError:
                continue


def inspect_document(host,url,body,budget,*,soup=None):
    pdf=url.lower().endswith(".pdf")
    links=[]
    loc=None
    ocr=False
    if pdf:
        title=m.pdf_title(url)
        try:
            text=m.pdf_text(body,budget)
        except ex.Skip:
            text=""
        if not text.strip():
            text=m.scan_text(body,budget)
            ocr=bool(text.strip())
    else:
        if soup is None:
            soup=m.html_soup(body)
        heading=None
        if host not in TOWNS:
            heading=soup.find("h1") or soup.title
            if heading:
                heading=" ".join(heading.stripped_strings).split("|")[0].strip()[:130]
            loc=position(soup)
        title,text,links=m.html_content(soup)
        title=heading or title
    pages=[" ".join(page.split()) for page in text.split("\f")]
    slug=locate(loc) if loc else TOWNS.get(host)
    mentions={v.lower().replace("é","e") for v in AREA.findall(title+" "+unquote(urlsplit(url).path)+" "+text)}
    if not slug and len(mentions)==1:
        slug=next(iter(mentions))
    # Les extraits sont privés. Seules les candidatures sourcées passent à la publication.
    quotes=[]
    leads=[]
    if slug:
        if loc and CARD.search(title) and (host in PORTALS or host==DIRECTORY):
            observations=place_facts(text)
            services={f["service"]:f["excerpt"] for f in observations if f.get("service")}
            leads.append(dict(title=title,slug=slug,services=services,evidence=title,origin="fiche",facts=observations,**loc))
        for page_no,page in enumerate(pages,1):
            if not THEME.search(page):
                continue
            for hit in THEME.finditer(page):
                if quotes and quotes[-1].get("page")==page_no and hit.start()<quotes[-1]["end"]:
                    continue
                start=max(hit.start()-90,0)
                end=hit.end()+195
                quotes.append(dict(page=page_no,text=page[start:end],end=end))
            if host in TOWNS and not pdf:
                # Ne pas attribuer automatiquement un lieu à un équipement voisin.
                for match in LIST.finditer(page):
                    left=page[max(0,match.start()-260):match.start()+1]
                    if not re.search(r"parkings?(?: gratuits?| payants?)?\s*:[^.?!]{0,255}$",left,re.I):
                        continue
                    label=match[1].strip()
                    if label and not re.search(r"total|personnes|places|dont|tarif",label,re.I):
                        leads.append(dict(title="Parking "+label,slug=slug,services={},
                                          capacity=int(match[2]),evidence=match[0].strip(),origin="liste"))
    for q in quotes:
        q.pop("end")
        if not pdf:
            q.pop("page")
    info=None
    if quotes or leads or not text.strip():
        info=dict(readable=bool(text.strip() or leads),ocr=ocr,quotes=quotes or [dict(text=title,source="titre")],
                  facts=[dict(field="site",value=r["title"],excerpt=r["evidence"]) for r in leads])
    return info,links,leads,ocr


def visit(seed,budget,gate):
    host=urlsplit(seed).netloc
    client=Reader(host,budget,sample=host not in ex.HOSTS)
    paths={seed:None}
    pending={seed:0}
    deferred=deque()
    versions=client.versions
    seen=set()
    stats=Counter()
    errors=Counter()
    rows=[]
    stop="File terminée"
    gate.wait(timeout=30)
    start=monotonic()
    def add(base,href,entry=None):
        dest=allowed(host,base,href)
        if not dest:
            return
        if entry is not None and not PLAN.search(dest):
            dest=client.alternate(base,dest,entry.findall("{*}link")) or dest
        if dest in paths:
            stats["repeatedLinks"]+=1
            return
        paths[dest]=base
        if PLAN.search(dest):
            pending[dest]=-1
        elif versions.register(dest):
            deferred.append(dest)
        else:
            pending[dest]=m.priority(dest)
    try:
        client.robots()
        if host in TOWNS:
            for href in client.rules.site_maps() or []:
                add(client.base+"/robots.txt",href)
        while pending or deferred:
            budget.check()
            if not pending:
                # Une autre page ou un autre sous-plan peut annoncer le français.
                dest=deferred.popleft()
                pending[dest]=m.priority(dest)
            url=min(pending,key=pending.get)
            if stats["attempts"]%6==4:
                url=next((k for k,v in pending.items() if v==3),url)
            if stats["attempts"]%6==2:
                pdfs=[k for k in pending if k.lower().endswith(".pdf")]
                if pdfs:
                    url=min(pdfs,key=pending.get)
            del pending[url]
            if versions.excluded(url):
                continue
            stats["attempts"]+=1
            try:
                final,body=client.get(url)
                if final in seen:
                    stats["redirectDuplicates"]+=1
                elif PLAN.search(final):
                    for link,entry in m.sitemap_entries(body):
                        add(final,link,entry)
                    stats["maps"]+=1
                else:
                    kind="pdf" if final.lower().endswith(".pdf") else "html"
                    soup=None
                    if kind=="html":
                        soup=m.html_soup(body)
                        target=client.french_page(final,soup)
                        if target and target!=final:
                            add(paths.get(url) or final,target)
                            continue
                    info,links,leads,ocr=inspect_document(host,final,body,budget,soup=soup)
                    rec=budget.journal.record(final,body,kind,info)
                    with budget.lock:
                        budget.journal.data["current"][final].update(
                            validators=getattr(client,"validators",{}), extractor="web-2")
                    for link in links:
                        add(final,link)
                    stats[kind]+=1
                    stats["ocr"]+=int(ocr)
                    for lead in leads:
                        rows.append(dict(lead,url=final,sha256=rec["sha256"],checked=now()))
                    print(host,stats["html"]+stats["pdf"],len(pending)+len(deferred),len(rows),flush=True)
                seen.add(final)
            except (ex.Skip,OSError,HTTPException,ValueError,etree.XMLSyntaxError) as err:
                errors[str(err) if isinstance(err,ex.Skip) else type(err).__name__]+=1
    except (ex.Stop,ex.Skip,OSError,HTTPException,ValueError) as err:
        stop=str(err) if isinstance(err,(ex.Stop,ex.Skip)) else type(err).__name__
        if not isinstance(err,ex.Expired):
            errors[stop]+=1
    # Une autre fiche de repli peut révéler une traduction après la première lecture.
    # Conserver le coût HTTP réel, mais aucune preuve de la version écartée.
    removed={u for u in seen if versions.excluded(u)}
    if removed:
        rows=[r for r in rows if r["url"] not in removed]
        with budget.lock:
            journal=budget.journal.data
            for u in removed:
                if journal["current"].pop(u,None):
                    stats["pdf" if u.lower().endswith(".pdf") else "html"]-=1
            journal["proofs"]={k:p for k,p in journal["proofs"].items() if p["url"] not in removed}
    paths={u:p for u,p in paths.items() if u==seed or not versions.excluded(u)}
    remaining=sum(u in paths for u in pending)+sum(u in paths for u in deferred)
    summary=dict(seed=seed,seconds=round(monotonic()-start,2),discovered=len(paths)-1,
                 pending=remaining,errors=dict(errors),requests=budget.by_host[host],
                 traffic=budget.download[host],documents=stats["html"]+stats["pdf"],
                 leads=len(rows),reason=stop,**stats)
    print(host,summary,flush=True)
    return summary,rows,paths


class Meter(m.Budget):
    def __init__(self,root,limits):
        super().__init__(root,limits)
        self.download=Counter()
        self.active=self.peak=0

    def check(self):
        super().check()
        if (ex.ROOT/"PAUSE").exists():
            raise ex.Stop("Pause demandée")

    @contextmanager
    def reserve(self,host,cap):
        with super().reserve(host,cap) as receipt:
            with self.lock:
                self.active+=1
                self.peak=max(self.peak,self.active)
            try:
                yield receipt
            finally:
                with self.lock:
                    self.active-=1
                    self.download[host]+=receipt["size"]


def collect(seconds,output):
    if type(seconds) is not int or seconds<1 or len(SEEDS)!=10 or len({urlsplit(s).netloc for s in SEEDS})!=10:
        raise ValueError("Durée positive et dix entrées distinctes requises")
    if output.exists():
        raise FileExistsError(output)
    with ex.locked(ex.ROOT), TemporaryDirectory(dir=ex.ROOT.parent,prefix="sources-") as work:
        base=sum(p.stat().st_size for p in ex.ROOT.iterdir() if p.is_file())
        cap=ex.LIMITS["storage"]-base
        meter=Meter(Path(work),dict(ex.LIMITS,storage=cap))
        meter.check()
        gate=Barrier(len(SEEDS))
        started=now()
        start=monotonic()
        meter.deadline=start+seconds
        with ThreadPoolExecutor(max_workers=len(SEEDS)) as pool:
            result=list(pool.map(lambda seed:visit(seed,meter,gate),SEEDS))
        sites=[v[0] for v in result]
        rows=[r for _,items,_ in result for r in items]
        paths={url:parent for _,_,tree in result for url,parent in tree.items()}
        while monotonic()<meter.deadline and all(r["reason"]=="File terminée" for r in sites):
            try:
                meter.wait(min(60,meter.remaining()))
            except ex.Expired:
                break
        elapsed=monotonic()-start
        total={k:sum(r.get(k,0) for r in sites) for k in ("requests","traffic","discovered","documents","maps",
               "html","pdf","ocr","pending","repeatedLinks","redirectDuplicates")}
        total.update(errors=sum(sum(r["errors"].values()) for r in sites),peak=meter.peak)
        if total["requests"]!=meter.session["requests"] or total["traffic"]!=meter.session["traffic"]:
            raise ValueError("Compteurs incohérents")
        total["storage"]=sum(p.stat().st_size for p in meter.root.iterdir() if p.is_file())
        data=dict(started=started,date=now(),seconds=round(elapsed,3),requested=seconds,sites=sites,
                  total=total,leads=rows,parents=paths,journal=meter.journal.data)
        meter.save(output,data)
        if json.loads(output.read_bytes())!=data:
            raise ValueError("Relecture impossible")
        from crawler.import_urls import after_collect
        after_collect(data)
        print(total,flush=True)

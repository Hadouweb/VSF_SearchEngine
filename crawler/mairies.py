"""Parcours municipal manuel avec reprise locale et publication de pistes publiques."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack, nullcontext
from datetime import datetime, timezone
import gzip
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import subprocess
from threading import RLock
import time
from urllib.parse import quote, unquote, urljoin, urlsplit

from bs4 import BeautifulSoup
from lxml import etree

from crawler import exploration as ex, retention
from crawler.communes import TOWNS, local
from crawler.discovery import normalize_url
from crawler.municipal_facts import observations, VERSION

MAPS={"plehedel.fr":"/sitemap_index.xml","www.lanloup.bzh":"/sitemap.xml",
      "www.ville-paimpol.fr":"/sitemap.xml"}
BLOCKED=re.compile(r"/(?:wp-admin|wp-login|wp-json|wp-includes|cgi-bin|feed|rss|trackback|comments?|"
                   r"logout|login|search|recherche|cart|checkout|calendrier|calendar|agenda/\d{4}|events?/\d{4}|author)(?:[./]|$)|"
                   r"/wp-content/(?!uploads/)|/(?:19|20)\d\d/[01]?\d/(?:[0-3]?\d/)?$|/page/\d{4,}/|/\.{1,2}(?:/|$)",re.I)
TOPICS={
    "Camping-cars":r"camping[\s-]*cars?|autocaravanes?|fourgon[s]? aménagé|vans? aménagé",
    "Stationnement":r"stationnements?|parkings?|aires? de repos|zones? bleues?",
    "Camping":r"campings?(?![ -]?car)|bivouac|caravaning",
    "Services":r"aires? de services?|bornes? de (?:vidange|remplissage)|eaux (?:grises|noires)|"
               r"sanitaires publics|toilettes|wc publics|douches? publiques?|(?:bornes?|robinets?) d.eau potable|points? d.eau",
    "Pique-nique":r"pique[ -]?nique",
}
PATTERNS={k:re.compile(r"\b(?:"+v+r")\b",re.I) for k,v in TOPICS.items()}
STRONG=re.compile(r"stationnement|parking|camping|aire-de-service|pique-nique|vidange|sanitaires|toilettes|camping-car|mobilite|vie-pratique",re.I)
RECORD=re.compile(r"arr[eê]t[eé]|publications-municipales|bulletin|ptit-journal|d[eé]lib[eé]ration|compte[s-]*-rendu|conseil-municipal|r[eè]glement|tourisme",re.I)


def canonical(base,href,host):
    """L'hôte exact est imposé avant et après toute redirection."""
    try:
        if host not in TOWNS or not href or len(href)>1200:
            return
        raw=urljoin(base,href.strip())
        parts=urlsplit(raw)
        if parts.scheme not in ("http","https") or parts.netloc.lower()!=host:
            return
        path=unquote(parts.path,errors="strict")
        if "//" in path or any(c in path for c in ("\\","?","#","%")) or not path.isprintable() or BLOCKED.search(path):
            return
        # N'accepter que les pages HTML, plans XML et PDF. Pas de recherches ou filtres.
        suffix=Path(path).suffix.lower()
        if suffix and suffix not in (".pdf",".html",".htm",".xml",".php") and not path.endswith("/"):
            return
        if suffix==".php" and path!="/index.php":
            return
        if suffix==".xml" and "sitemap" not in path.lower():
            return
        url=normalize_url("https://"+host+quote(path or "/",safe="/-._~")+
                          ("?"+parts.query if parts.query else ""))
        if url and local(url,host):
            return url
    except (ValueError,UnicodeError):
        return


def priority(url):
    path=unquote(urlsplit(url).path)
    if path=="/":
        return -2
    if re.search(r"temporaire|provisoire",path,re.I):
        return 5
    if STRONG.search(path):
        return 0
    if RECORD.search(path):
        return 2 if path.lower().endswith(".pdf") else 1
    return 4 if path.lower().endswith(".pdf") else 3


def sitemap_entries(body):
    tree=etree.fromstring(body,etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
    if etree.QName(tree).localname not in ("sitemapindex","urlset"):
        raise ex.Skip("Plan illisible")
    for e in tree.findall("./{*}url/{*}loc")+tree.findall("./{*}sitemap/{*}loc"):
        if e.text:
            yield e.text.strip(), e.getparent()


def sitemap(body):
    for href, _ in sitemap_entries(body):
        yield href


def html_soup(body):
    # Les pages municipales courtes peuvent être dépourvues de déclaration de codage.
    try:
        markup = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        markup = body
    return BeautifulSoup(markup,"lxml")


def parse_html(body):
    return html_content(html_soup(body))


def html_content(soup):
    links=[a.get("href") or a.get("data") or a.get("src") for a in soup.select(
        "a[href],area[href],object[data],embed[src],iframe[src]")]
    title=soup.select_one("main h1,article h1,.entry-title") or soup.find("h1") or soup.title
    title=" ".join(title.stripped_strings)[:130] if title else ""
    for tag in soup.select("header,nav,footer,script,style,noscript,svg,form,aside,.menu,.sidebar,#sidebar,.widget,.breadcrumbs,.cookie-banner"):
        tag.decompose()
    main=soup.find("main") or soup.select_one("#main,#content,[role=main]") or soup.body or soup
    return title," ".join(main.get_text(" ",strip=True).split()),links


def scan_text(body,budget):
    """Lire les PDF image avec Poppler et le modèle français local de Tesseract."""
    env=os.environ.copy()
    env.setdefault("OMP_THREAD_LIMIT","1")
    model=budget.root.parent/"tessdata"
    if (model/"fra.traineddata").exists():
        env.setdefault("TESSDATA_PREFIX",str(model))
    def call(command,source):
        budget.check()
        return subprocess.run(command,input=source,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              check=True,env=env,timeout=min(12,budget.remaining())).stdout
    try:
        info=call(["pdfinfo","-"],body)
        pages=int(re.search(rb"(?m)^Pages:\s+(\d+)",info)[1])
        if pages<1:
            return ""
        result=[]
        for i in range(1,pages+1):
            image=call(["pdftoppm","-f",str(i),"-l",str(i),"-singlefile","-scale-to","2100","-gray","-"],body)
            text=call(["tesseract","stdin","stdout","-l","fra"],image)
            result.append(text.decode("utf-8","replace"))
        return "\f".join(result)
    except (OSError,subprocess.SubprocessError,TypeError):
        budget.check()
        return ""


def pdf_text(body,budget):
    try:
        r=subprocess.run(["pdftotext","-enc","UTF-8","-","-"],input=body,stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,timeout=min(15,budget.remaining()))
    except (OSError,subprocess.TimeoutExpired) as err:
        budget.check()
        raise ex.Skip("Extraction PDF indisponible") from err
    if r.returncode:
        raise ex.Skip("PDF illisible")
    return r.stdout.decode("utf-8","replace")


# Noms de lieux publics du pilote, utilisés uniquement pour proposer une relecture.
PLACES={
    "plehedel.fr": {"Roudou-Hellou":r"Roudou[ -]Hellou"},
    "www.lanloup.bzh": {"Neptune":r"Neptune"},
    "www.ville-paimpol.fr": {"Pierre Loti":r"Pierre Loti","Cruckin":r"Cruckin",
                             "Chateaubriand":r"Chateaubriand"},
}


def pdf_title(url):
    return unquote(urlsplit(url).path.split("/")[-1])[:-4].replace("-"," ")[:130] or "Document municipal"


def analyse(url,body,budget):
    pdf=url.lower().endswith(".pdf")
    ocr=False
    if pdf:
        title=pdf_title(url)
        try:
            text=pdf_text(body,budget)
        except ex.Skip:
            text=""
        if not text.strip():
            text=scan_text(body,budget)
            ocr=bool(text.strip())
        links=[]
    else:
        title,text,links=parse_html(body)
    pages=[" ".join(page.split()) for page in text.split("\f")]
    topics=set()
    places=set()
    refs=[]
    for number,page in enumerate(pages,1):
        hits=[name for name,pattern in PATTERNS.items() if pattern.search(page)]
        if not hits:
            continue
        topics.update(hits)
        if pdf:
            refs.append(dict(page=number,topics=hits))
        for name,rx in PLACES[urlsplit(url).hostname].items():
            if re.search(r"\b"+rx+r"\b",page,re.I):
                places.add(name)
    if not pdf or text.strip():
        topics.update(name for name,pattern in PATTERNS.items() if pattern.search(title))
    if topics=={"Camping"} and urlsplit(url).path=="/" and not places:
        topics.clear()
    facts=observations(url,pages,ocr,PLACES[urlsplit(url).hostname])
    if facts and not topics:
        topics.add("Informations pratiques")
    quotes=retention.excerpts(pages,facts,PATTERNS.values(),title,pdf) if topics else []
    return dict(title=title or "Document municipal",quotes=quotes,topics=sorted(topics),readable=bool(text.strip()),
                facts=facts,extractionVersion=VERSION,
                refs=refs,places=sorted(places),ocr=ocr),links


class Client(ex.Client):
    def accepts(self,url):
        return canonical(self.base,url,self.host)==url


class Budget(ex.Budget):
    """Un seul journal des consommations. Les requêtes HTTP de trois hôtes peuvent se chevaucher."""
    def __init__(self,root,limits):
        super().__init__(root,limits)
        self.lock=RLock()
        self.pending=0

    def network_window(self):
        # SIGALRM est réservé au fil principal. Chaque lecture contrôle son échéance.
        return nullcontext()

    @contextmanager
    def reserve(self,host,cap):
        with self.lock:
            stack=ExitStack()
            receipt=stack.enter_context(super().reserve(host,cap))
        try:
            yield receipt
        finally:
            with self.lock:
                stack.close()

    def store(self,body,kind,*,temporary=False):
        with self.lock:
            return super().store(body,kind,temporary=temporary)

    def save(self,path,state):
        with self.lock:
            super().save(path,state)


class Town:
    def __init__(self,host,budget,known,*,selective=False):
        self.selective=selective
        self.host,self.slug,self.budget=host,TOWNS[host],budget
        self.client=Client(host,budget)
        self.path=budget.root/("mairie-"+self.slug+".json")
        self.state=json.loads(self.path.read_bytes()) if self.path.exists() else dict(cycle=1,entries={})
        self.entries=self.state["entries"]
        for url,e in self.entries.items():
            if e["rank"]>=0:
                e["rank"]=priority(url)
        if self.state.get("complete"):
            self.state.update(cycle=self.state["cycle"]+1,complete=False)
        self.cycle=self.state["cycle"]
        self.pdf_cache={e["sha256"]:e for e in self.entries.values()
                        if e.get("kind")=="pdf" and e.get("readable") and e.get("refs") is not None}
        self.stats=Counter()
        self.stop=""
        self.budget.pending+=sum(not self.finished(e) for e in self.entries.values())
        self.known=known
        self.touched=set()

    def finished(self,e):
        return e.get("cycle")==self.cycle

    def add(self,base,href,seed=False):
        url=canonical(base,href,self.host)
        if not url:
            self.stats["ignored"]+=1
            return
        if url in self.entries:
            self.stats["duplicates"]+=1
            return
        with self.budget.lock:
            self.budget.pending+=1
        self.entries[url]=dict(plan=url.lower().endswith(".xml"),rank=-1 if seed else priority(url))

    def choose(self):
        pending=[(u,e) for u,e in self.entries.items() if not self.finished(e)]
        if not pending:
            return None
        # Alterner plans et documents pour qu'un gros index ne monopolise pas un lot.
        maps=[u for u,e in pending if e["plan"]]
        docs=[u for u,e in pending if not e["plan"]]
        if maps and (not docs or self.stats["attempts"]%4==1):
            return maps[0]
        # Garder des créneaux pour les pages non étiquetées et les documents récents.
        if self.stats["attempts"]%6==4:
            ordinary=[u for u in docs if self.entries[u]["rank"]==3]
            if ordinary:
                return ordinary[0]
        if self.stats["attempts"]%6==2:
            pdfs=[u for u in docs if u.lower().endswith(".pdf")]
            if pdfs:
                return min(pdfs,key=lambda u:(self.entries[u]["rank"],-int((re.search(r"/(20\d{2})/",u) or [None,0])[1])))
        return min(docs,key=lambda u:self.entries[u]["rank"])

    def read(self,url,e):
        client=self.client
        prior=e.get("sha256")
        client.validators={}
        retry_scan=not e["plan"] and (e.get("extractionVersion")!=VERSION or
                                      e.get("retention")=="retry" or
                                      (e.get("kind")=="pdf" and not e.get("readable")))
        def checked():
            with self.budget.lock:
                row=self.budget.journal.data["current"].get(e.get("final",url))
                if row and row["sha256"]==prior:
                    row.update(checked=utc(),validators=e.get("validators",{}),extractor=str(VERSION))
                    self.budget.save(self.budget.journal.path,self.budget.journal.data)
        try:
            final,body=client.get(url,validators=None if retry_scan else e.get("validators"))
        except ex.NotModified:
            if not prior:
                raise ex.Skip("Version absente")
            checked()
            self.stats["unchanged"]+=1
            return
        digest=hashlib.sha256(body).hexdigest()
        if digest==prior and final==e.get("final") and not retry_scan:
            e["validators"]=client.validators
            checked()
            self.stats["unchanged"]+=1
            return
        if final.lower().endswith(".xml")!=e["plan"]:
            raise ex.Skip("Redirection hors format")
        entry=dict(plan=e["plan"],rank=e["rank"],sha256=digest,final=final,validators=client.validators)
        if e["plan"]:
            links=list(sitemap(body))
        else:
            kind="pdf" if final.lower().endswith(".pdf") else "html"
            cached=self.pdf_cache.get(digest) if kind=="pdf" else None
            if (cached and cached.get("sha256")==digest and cached.get("extractionVersion")==VERSION
                    and not cached.get("facts") and (not self.selective or not cached.get("refs"))):
                # Deux chemins peuvent pointer sur le même scan. Seul le titre dépend de l’URL.
                title=pdf_title(final)
                topics={name for ref in cached["refs"] for name in ref["topics"]}
                topics.update(name for name,pattern in PATTERNS.items() if pattern.search(title))
                info={key:cached[key] for key in ("refs","ocr","places","readable")}
                info.update(title=title,quotes=[dict(text=title,source="titre")],topics=sorted(topics),
                            facts=[],extractionVersion=VERSION)
                links=[]
            else:
                info,links=analyse(final,body,self.budget)
            # Les liens des documents écartés restent parcourus.
            if self.selective:
                keep=info if info["topics"] or not info["readable"] else None
                entry.update(self.budget.journal.record(final,body,kind,keep))
                with self.budget.lock:
                    current=self.budget.journal.data["current"][final]
                    if client.validators:
                        current.update(validators=client.validators,extractor=str(VERSION))
                        self.budget.save(self.budget.journal.path,self.budget.journal.data)
                if entry["retention"]!="proof":
                    entry["metadataOnly"]=True
                if not keep:
                    info.pop("title",None)
            else:
                self.budget.store(body,kind)
            info.pop("quotes",None)
            entry.update(info,kind=kind)
            self.stats[kind]+=1
        for href in links:
            self.add(final,href)
        e.clear()
        e.update(entry)
        if e.get("kind")=="pdf" and e["readable"]:
            self.pdf_cache[digest]=e

    def run(self):
        b=self.budget
        base=self.client.base+"/"
        try:
            b.save(self.path,self.state)
            self.client.robots()
            self.add(base,base)
            for url in (self.client.rules.site_maps() or [])+[MAPS[self.host]]:
                self.add(base,url)
            for url in self.known:
                if urlsplit(url).hostname==self.host:
                    self.add(base,url,seed=True)
            b.save(self.path,self.state)
            while url:=self.choose():
                b.check()
                entry=self.entries[url]
                self.stats["attempts"]+=1
                try:
                    self.read(url,entry)
                    entry.pop("error",None)
                    entry["checked"]=utc()
                    self.touched.add(entry["final"])
                    self.stats["maps" if entry["plan"] else "visited"]+=1
                except (ex.Skip,OSError,HTTPException,ValueError,etree.XMLSyntaxError) as err:
                    entry["error"]=str(err) if isinstance(err,ex.Skip) else type(err).__name__
                    self.stats["errors"]+=1
                entry["cycle"]=self.cycle
                with b.lock:
                    b.pending-=1
                b.save(self.path,self.state)
                print(self.slug,self.stats["attempts"],entry.get("error","ok"),len(self.entries),flush=True)
            self.state["complete"]=True
            b.save(self.path,self.state)
            self.stop="Fin de file"
        except ex.Stop as err:
            self.stop=str(err)
        except (ex.Skip,OSError,HTTPException,ValueError):
            self.stop="Robots indisponible"
            self.stats["errors"]+=1
        return self

    def summary(self):
        docs=[e for e in self.entries.values() if not e["plan"]]
        maps=[e for e in self.entries.values() if e["plan"]]
        finished=[e for e in docs if self.finished(e)]
        read=[e for e in finished if not e.get("error")]
        stats={k:self.stats[k] for k in ("visited","ignored","duplicates","errors","dropped","unchanged","maps","html","pdf")}
        count=self.budget.data["hosts"].get(self.host,0)
        return dict(**stats,requests=count,sessionRequests=self.budget.by_host[self.host],
                    depth=None,stop=self.stop,cycle=self.cycle,
                    extraction=metrics(read),metadataOnly=sum(e.get("retention")=="metadata" for e in read),
                    found=len(docs),read=len(read),failed=len(finished)-len(read),
                    pending=len(docs)-len(finished),mapPending=sum(not self.finished(e) for e in maps),
                    mapErrors=sum(bool(e.get("error")) and self.finished(e) for e in maps),
                    ocr=sum(bool(e.get("ocr")) for e in read),
                    scanned=sum(not e["readable"] and e["kind"]=="pdf" for e in read),
                    relevant=len({e["final"] for e in read if e["topics"]}),
                    retained=len({e["final"] for e in read if e["topics"] and e["final"] in self.touched}))

    def pages(self,stamp):
        for e in self.entries.values():
            if e["plan"] or not e.get("topics") or e.get("error"):
                continue
            url=e["final"]
            path=self.budget.root/(e["sha256"]+"."+e["kind"]+".gz")
            old=self.known.get(url,{})
            if old.get("sha256")==e["sha256"]:
                row=dict(old)
            else:
                row=dict(url=url,slug=self.slug,kind=e["kind"],title=e["title"],sha256=e["sha256"])
                if not e.get("metadataOnly"):
                    body=gzip.decompress(path.read_bytes())
                    if hashlib.sha256(body).hexdigest()!=e["sha256"]:
                        raise ex.Stop("Archive municipale invalide")
            if e.get("retention"):
                row["retention"]=e["retention"]
            row["facts"]=e.get("facts",[])
            row.update(packed=0 if e.get("metadataOnly") else path.stat().st_size,topics=e["topics"],municipal=True,municipalCycle=e["cycle"],
                       refs=e.get("refs",[]),places=e.get("places",[]),ocr=e.get("ocr",False),
                       checked=stamp if url in self.touched else e["checked"],new=url not in self.known)
            if re.search(r"temporaire|provisoire",unquote(url),re.I):
                row["temporary"]=True
            row.pop("place",None)
            yield row


def metrics(entries):
    rows=[e for e in entries if e.get("extractionVersion")==VERSION]
    return dict(processed=len(rows),withFacts=sum(bool(e["facts"]) for e in rows),
                observations=sum(len(e["facts"]) for e in rows),
                context=sum(bool(f.get("contextOnly")) for e in rows for f in e["facts"]))


def reprocess(root=ex.ROOT,output=ex.OUTPUT,limits=ex.LIMITS):
    """Retraiter les archives locales sans démarrer de cycle ni ouvrir de connexion."""
    with ex.locked(root):
        data=json.loads(output.read_bytes())
        if not (root/"budget.json").exists():
            raise ex.Stop("Journal du pilote absent")
        budget=Budget(root,limits)
        budget.journal.check_catalog(data)
        budget.journal.expire()
        x=data["exploration"]
        report=x["municipal"]
        pages={p["url"]:p for p in data["pages"]}
        states=[]
        for host,slug in TOWNS.items():
            path=root/("mairie-"+slug+".json")
            state=json.loads(path.read_bytes())
            entries=[e for e in state["entries"].values() if e.get("kind") and not e.get("error")]
            if state["cycle"]!=report["sites"][host]["cycle"] or len([e for e in entries if e["cycle"]==state["cycle"]])!=report["sites"][host]["read"]:
                raise ex.Stop("Inventaire et bilan désynchronisés")
            states.append((host,path,state,entries))
        def process(e):
            budget.check()
            sha,kind,url=e["sha256"],e["kind"],e["final"]
            if not re.fullmatch("[0-9a-f]{64}",sha) or kind not in ("html","pdf"):
                raise ex.Stop("Archive municipale invalide")
            retry=e.get("retention")=="retry"
            path=root/f"{sha}.{kind}.{'retry' if retry else 'gz'}"
            if e.get("metadataOnly") and not (retry and path.is_file()):
                return None
            body=gzip.decompress(path.read_bytes())
            if hashlib.sha256(body).hexdigest()!=sha:
                raise ex.Stop("Empreinte invalide")
            info,_=analyse(url,body,budget)
            if e.get("readable") and not info["readable"]:
                raise ex.Stop("Extraction incomplète, vérifier Poppler et Tesseract")
            if e.get("retention"):
                keep=info if info["topics"] or not info["readable"] else None
                info.update(budget.journal.record(url,body,kind,keep,checked=e["checked"]))
                info["metadataOnly"]=info["retention"]!="proof"
            info.pop("quotes",None)
            return info
        with ThreadPoolExecutor(max_workers=3) as pool:
            for host,_,state,entries in states:
                for e,info in zip(entries,pool.map(process,entries)):
                    if info is None:
                        continue
                    url=e["final"]
                    e.update(info)
                    if not info["topics"]:
                        continue
                    page=pages.get(url)
                    if page is None:
                        page=dict(url=url,slug=TOWNS[host],sha256=e["sha256"],kind=e["kind"],
                                  checked=e["checked"],new=False,municipal=True,municipalCycle=e["cycle"],
                                  title=e["title"],packed=0 if e.get("metadataOnly") else (root/(e["sha256"]+"."+e["kind"]+".gz")).stat().st_size)
                        data["pages"].append(page)
                        pages[url]=page
                    if page["sha256"]!=e["sha256"]:
                        raise ex.Stop("Version du catalogue différente de l’archive")
                    page.pop("place",None)
                    if e.get("retention"):
                        page.update(retention=e["retention"],packed=e["packed"])
                    page.update({k:info[k] for k in ("facts","refs","topics","places","ocr")})
                current=[e for e in entries if e["cycle"]==state["cycle"]]
                site=report["sites"][host]
                site.update(extraction=metrics(current),relevant=len({e["final"] for e in current if e["topics"]}))
                if x["session"].get("mode")=="mairies":
                    x["sites"][host]=site
                print(host,site["extraction"],flush=True)
        for _,path,state,_ in states:
            budget.save(path,state)
        report["extracted"]=utc()
        x["archives"]=dict(budget.archives)
        x["retention"]=retention.snapshot(budget)
        x["storage"]=sum(p.stat().st_size for p in root.iterdir() if p.is_file())
        x["warning"]=x["storage"]*100>=limits["storage"]*limits["warning"]
        ex.write(output,data)
        return data


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def report(old,budget,towns,session,stamp=None):
    stamp=stamp or utc()
    known={p["url"]:p for p in old["pages"]}
    rows={url:dict(p,new=False) for url,p in known.items()}
    for town in towns:
        for url in town.touched:
            if rows.get(url,{}).get("municipal"):
                rows.pop(url)
        for page in town.pages(stamp):
            rows[page["url"]]=page
    sites={t.host:t.summary() for t in towns}
    d=budget.data
    storage=sum(p.stat().st_size for p in budget.root.iterdir() if p.is_file())
    touched=set().union(*(t.touched for t in towns))
    current=[r for r in rows.values() if r["url"] in touched and r.get("checked")==stamp and r.get("municipal")]
    x=dict(old["exploration"],session=session,sites=sites,day=d["day"],requests=d["requests"],
           traffic=d["traffic"],month=d["month"],storage=storage,limits=budget.limits,
           warning=storage*100>=budget.limits["storage"]*budget.limits["warning"],
           retention=retention.snapshot(budget),archives=dict(budget.archives),pending=budget.pending,external=0,
           new=len(rows.keys()-known.keys()),retained=len(current),
           changed=sum(r["url"] in known and r["sha256"]!=known[r["url"]].get("sha256") for r in current),
           municipal=dict(date=stamp,sites=sites))
    return dict(date=stamp,pages=list(rows.values()),exploration=x)


def run(minutes,root=ex.ROOT,output=ex.OUTPUT,limits=ex.LIMITS):
    if type(minutes) is not int or minutes<1:
        raise ValueError("Durée en minutes entières positives")
    with ex.locked(root):
        old=json.loads(output.read_bytes())
        if not (root/"budget.json").exists():
            raise ex.Stop("Journal du pilote absent")
        budget=Budget(root,limits)
        before=old["exploration"]
        if before["day"]>budget.data["day"] or any(budget.archives[k]<n for k,n in before["archives"].items()):
            raise ex.Stop("Archives incomplètes")
        budget.journal.check_catalog(old)
        budget.journal.expire()
        known={p["url"]:p for p in old["pages"]}
        towns=[Town(host,budget,known,selective=True) for host in TOWNS]
        for town in towns:
            if "municipal" in before and not town.path.exists():
                raise ex.Stop("Inventaire municipal manquant")
            for e in town.entries.values():
                if not e["plan"] and not e.get("metadataOnly") and e.get("sha256") and not (root/(e["sha256"]+"."+e["kind"]+".gz")).is_file():
                    raise ex.Stop("Archive municipale manquante")
        budget.check()
        start=time.monotonic()
        budget.deadline=start+minutes*60
        session=dict(mode="mairies",started=utc(),minutes=minutes,passes=1)
        with ThreadPoolExecutor(max_workers=len(towns)) as pool:
            list(pool.map(Town.run,towns))
        reasons=set(t.stop for t in towns)
        seconds=round(time.monotonic()-start,2)
        session.update(seconds=seconds,requests=budget.session["requests"],traffic=budget.session["traffic"],
                       reason="Durée atteinte" if seconds>=minutes*60 else " · ".join(sorted(reasons)))
        payload=report(old,budget,towns,session)
        ex.write(output,payload)
        from crawler.import_urls import after_collect
        after_collect(budget.journal.data)
        print(session,flush=True)
        for host,stats in payload["exploration"]["sites"].items():
            print(host,stats,flush=True)
        return payload


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--minutes",type=int)
    mode.add_argument("--reprocess",action="store_true",help="Relire uniquement les archives municipales")
    args=parser.parse_args()
    if args.reprocess:
        reprocess()
    else:
        run(args.minutes)

"""Exploration publique du pilote. Aucune entrée VSF, aucun accès au serveur."""
import argparse
from collections import Counter, deque
from contextlib import contextmanager
from datetime import datetime, timezone
import gzip
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import signal
import time
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from lxml.etree import XMLSyntaxError

from crawler.communes import AGENT, DIRECTORY, OUTPUT, TOWNS, TOWN_PATH, local, sitemap
from crawler.annuaire import STARTS, PORTALS, OPERATORS, References, directory, offer_town, portal_links, portal_position
from crawler.discovery import normalize_url, is_crawl_trap
from matching.territoire import locate

ROOT = OUTPUT.parents[1] / "data/exploration"
LIMITS = dict(storage=2_000_000_000, warning=80)
HOSTS = list(STARTS)
TOPIC = re.compile(r"camping|parking|stationnement|pique.nique|aire.de.service|vidange|eau.potable|sanitaires|toilettes", re.I)
PARIS = ZoneInfo("Europe/Paris")


def today():
    return datetime.now(PARIS).date().isoformat()


def write(path, data):
    tmp = path.with_suffix(".partial")
    with tmp.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    tmp.replace(path)


@contextmanager
def locked(root):
    # Le verrou OS est libéré même si le processus s'interrompt.
    root.mkdir(exist_ok=True, parents=True)
    with (root/"run.lock").open("a+b") as file:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class Stop(Exception):
    """Plafond atteint ou suspension demandée."""


class Expired(Stop):
    """Fin de la fenêtre manuelle."""


class Skip(Exception):
    """Réponse inexploitable ou lien refusé."""


class NotModified(Exception):
    """Le serveur a confirmé la version déjà analysée."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Budget:
    def __init__(self, root, limits=LIMITS):
        self.root, self.limits = root, limits
        self.deadline = None
        self.session = Counter()
        self.by_host = Counter()
        self.path = root/"budget.json"
        previous = json.loads(self.path.read_bytes()) if self.path.exists() else {}
        day = today()
        if previous.get("day", "") > day:
            raise Stop("Date incohérente")
        if previous.get("day") == day:
            self.data = previous
        else:
            month = previous.get("month", 0) if previous.get("day", "")[:7] == day[:7] else 0
            self.data = dict(day=day, month=month, traffic=0, requests=0, hosts={})
        self.archives = Counter(html=0, pdf=0)
        for file in root.glob("*.gz"):
            self.archives[file.name.split(".")[-2]] += file.stat().st_size
        self.used = sum(p.stat().st_size for p in root.iterdir() if p.is_file())
        # Réserver la place des écritures atomiques du journal et du bilan.
        self.used += 1_000_000
        from crawler.retention import Journal
        self.journal=Journal(self)

    def save(self,path,state):
        raw=json.dumps(state,ensure_ascii=False,separators=(",",":")).encode()
        if self.used+len(raw)>self.limits["storage"]:
            raise Stop("Stockage")
        size=path.stat().st_size if path.exists() else 0
        tmp=path.with_suffix(".partial")
        tmp.write_bytes(raw)
        tmp.replace(path)
        self.used+=len(raw)-size

    def remaining(self):
        if self.deadline is None:
            return float("inf")
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise Expired("Durée atteinte")
        return left

    def wait(self, seconds):
        target = time.monotonic() + seconds
        while (delay := target-time.monotonic()) > 0:
            self.check()
            time.sleep(min(delay, self.remaining(), 5))
        self.remaining()

    @contextmanager
    def network_window(self):
        # Sur le poste Linux, interrompre aussi un serveur bloqué en pleine lecture.
        if self.deadline is None or not hasattr(signal,"setitimer"):
            yield
            return
        def expire(*_):
            raise Expired("Durée atteinte")
        previous = signal.signal(signal.SIGALRM, expire)
        try:
            signal.setitimer(signal.ITIMER_REAL, self.remaining())
            yield
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)

    def check(self):
        self.remaining()
        if (self.root/"PAUSE").exists():
            raise Stop("Pause demandée")
        if self.used >= self.limits["storage"]:
            raise Stop("Stockage")

    @contextmanager
    def reserve(self, host, cap):
        self.check()
        # Compteurs informatifs. La session se poursuit si la date change.
        d,day = self.data,today()
        if day < d["day"]:
            raise Stop("Date incohérente")
        if day != d["day"]:
            month = d["month"] if day[:7]==d["day"][:7] else 0
            d.update(day=day,requests=0,traffic=0,hosts={},month=month)
        d["hosts"][host] = d["hosts"].get(host, 0) + 1
        d["requests"] += 1
        self.session["requests"] += 1
        self.by_host[host] += 1
        write(self.path, d)
        receipt = {"cap":cap, "size":0}
        try:
            yield receipt
        finally:
            self.session["traffic"] += receipt["size"]
            if day==d["day"]:
                d["traffic"] += receipt["size"]
            if day[:7]==d["day"][:7]:
                d["month"] += receipt["size"]
            write(self.path,d)

    def store(self, body, kind, *, temporary=False):
        self.check()
        digest = hashlib.sha256(body).hexdigest()
        suffix="retry" if temporary else "gz"
        path = self.root / f"{digest}.{kind}.{suffix}"
        if not path.exists():
            packed = gzip.compress(body, compresslevel=3, mtime=0)
            if self.used + len(packed) > self.limits["storage"]:
                self.used = self.limits["storage"]
                raise Stop("Stockage")
            tmp = path.with_suffix(".partial")
            tmp.write_bytes(packed)
            tmp.replace(path)
            self.used += len(packed)
            if not temporary:
                self.archives[kind] += len(packed)
        return digest


class Client:
    def __init__(self, host, budget, *, sample=False):
        if host not in HOSTS and not sample:
            raise ValueError("Domaine non autorisé")
        self.base = "https://" + host
        self.host, self.budget = host, budget
        self.delay, self.last = 2, 0
        self.open = build_opener(NoRedirect()).open
        if sample:
            from crawler.qualification import public_opener
            self.open = public_opener(host)
        self.rules = RobotFileParser()

    def robots(self):
        try:
            _, body = self.get(self.base+"/robots.txt", robots=True)
        except Skip as exc:
            # Fichier absent (RFC 9309 §2.3.1.3). Toute autre erreur bloque le site.
            if str(exc) not in ("HTTP 404","HTTP 410"):
                raise
            body = b""
        self.rules.parse(body.decode("utf-8-sig","replace").splitlines())
        self.delay = max(self.delay, self.rules.crawl_delay(AGENT) or 0)

    def accepts(self, url):
        return True

    def get(self, url, robots=False, *, validators=None):
        limits = self.budget.limits
        for _ in range(4):
            if (url!=getattr(self,"exact",url) or not local(url,self.host) or (robots and url!=self.base+"/robots.txt")
                    or (not robots and (not self.accepts(url) or not self.rules.can_fetch(AGENT,url)))):
                raise Skip("Lien refusé")
            self.budget.wait(max(0, self.last+self.delay-time.monotonic()))
            pdf = url.lower().endswith(".pdf")
            maximum = limits["storage"]-self.budget.used
            if maximum<=0:
                raise Stop("Stockage")
            with self.budget.reserve(self.host,maximum) as receipt, self.budget.network_window():
                self.last = time.monotonic()
                headers={"User-Agent":AGENT,"Accept-Encoding":"identity","Accept-Language":"fr"}
                if validators and url==validators.get("final"):
                    for key,name in (("etag","If-None-Match"),("modified","If-Modified-Since")):
                        if validators.get(key):
                            headers[name]=validators[key]
                request = Request(url, headers=headers)
                try:
                    response = self.open(request,timeout=min(15,self.budget.remaining()))
                except HTTPError as exc:
                    exc.close()
                    if exc.code==304 and ("If-None-Match" in headers or "If-Modified-Since" in headers):
                        raise NotModified from exc
                    if exc.code in (301,302,303,307,308) and exc.headers.get("Location"):
                        url = urljoin(url,exc.headers["Location"])
                        continue
                    if exc.code in (401,403,429):
                        raise Stop(f"HTTP {exc.code}") from exc
                    raise Skip(f"HTTP {exc.code}") from exc
                with response:
                    if response.status != 200 or response.headers.get("Content-Encoding","identity") != "identity":
                        raise Skip("Réponse inattendue")
                    length = int(response.headers.get("Content-Length","-1"))
                    if length > maximum:
                        raise Stop("Stockage")
                    body = bytearray()
                    while len(body) < receipt["cap"]:
                        self.budget.check()
                        if time.monotonic()-self.last > 45:
                            raise Skip("Délai dépassé")
                        n = min(65536, receipt["cap"]-len(body))
                        chunk = getattr(response,"read1",response.read)(n)
                        receipt["size"] += len(chunk)
                        if not chunk:
                            break
                        body.extend(chunk)
                    if length<0 and len(body)==receipt["cap"]:
                        raise Stop("Stockage")
                    if length>=0 and length!=len(body):
                        raise Skip("Document incomplet")
                    if not body or (pdf != body.startswith(b"%PDF-")):
                        raise Skip("Format inattendu")
                    self.validators={"final":url}
                    for key,name in (("etag","ETag"),("modified","Last-Modified")):
                        value=response.headers.get(name,"")
                        if value and len(value)<=256 and value.isprintable():
                            self.validators[key]=value
                    return url,bytes(body)
        raise Skip("Redirections excessives")


def candidates(soup, page, host, external, ignored):
    for a in soup.select("a[href]"):
        try:
            url = normalize_url(urljoin(page,a["href"]))
            if not url:
                continue
            target = urlsplit(url).hostname
            if target != host:
                if target and target not in HOSTS:
                    if isinstance(external,References):
                        external.record(target,host)
                    else:
                        external.add(target)
                continue
            path = urlsplit(url).path
            if host in OPERATORS and local(url,host) and path in OPERATORS[host][3]:
                yield url,OPERATORS[host][0]
            elif (host in TOWNS and local(url,host) and not is_crawl_trap(url)
                    and (TOWN_PATH.fullmatch(path) or TOPIC.search(path)
                         or (path.lower().endswith(".pdf") and TOPIC.search(a.get_text(" ",strip=True))))):
                yield url,TOWNS[host]
            else:
                ignored.add(url)
        except ValueError:
            continue


def describe(url, slug, soup):
    row = dict(url=url,slug=slug)
    if soup is None:
        row["title"] = url.split("/")[-1][:-4].replace("-"," ")[:130]
        return row
    title = soup.find("h1") or soup.title
    if not title:
        return
    row["title"] = " ".join(title.stripped_strings).split("|")[0].strip()[:130]
    if not row["title"]:
        return
    host = urlsplit(url).hostname
    if host in PORTALS:
        if offer_town(url,host)!=slug:
            return
        position = portal_position(soup)
        if position:
            if locate(position)!=slug:
                return
            row.update(position)
    elif host in OPERATORS:
        town,name,entry,paths = OPERATORS[host]
        if town!=slug or urlsplit(url).path not in paths|{entry}:
            return
        if name.casefold() not in row["title"].casefold():
            row["title"] = name+" · "+row["title"]
    elif host == DIRECTORY:
        location = soup.select_one("[data-gl]")
        if location and re.fullmatch(r"[0-9.]+,-[0-9.]+", location["data-gl"]):
            lat,lon = map(float,location["data-gl"].split(","))
            row.update(lat=lat,lon=lon)
            if locate(row)!=slug:
                return
    elif not TOPIC.search(soup.get_text(" ",strip=True)):
        return
    return row


def visit(host, budget, waiting, external, seen=None):
    client = Client(host,budget)
    stats = dict(visited=0, ignored=0, errors=0, duplicates=0, dropped=0, depth=0, stop="", html=0, pdf=0, maps=0)
    pages, ignored = {}, set()
    if seen is None:
        seen = set()
    queue = deque()
    start = client.base + STARTS[host]

    def add(url,slug,depth):
        if url in seen:
            stats["duplicates"] += 1
        else:
            seen.add(url)
            queue.append((url,slug,depth))

    seen.discard(start)
    add(start,OPERATORS[host][0] if host in OPERATORS else TOWNS.get(host),0)
    try:
        if queue:
            client.robots()
        while queue:
            url,slug,depth = queue[0]
            try:
                final,body = client.get(url)
                queue.popleft()
                stats["visited"] += 1
                stats["depth"] = max(stats["depth"],depth)
                if final != url and final in seen:
                    stats["duplicates"] += 1
                    continue
                seen.add(final)
                if host==DIRECTORY and depth==0:
                    stats["maps"]+=1
                    for child,town in sitemap(body):
                        add(child,town,1)
                    continue
                if host in PORTALS and slug is None:
                    stats["maps"]+=1
                    for child,town in portal_links(body,host,depth):
                        add(child,town,depth+1)
                    continue
                kind = "pdf" if final.lower().endswith(".pdf") else "html"
                soup = BeautifulSoup(body,"lxml") if kind=="html" else None
                if soup:
                    for child,town in candidates(soup,final,host,external,ignored):
                        add(child,town,depth+1)
                row = describe(final,slug,soup) if depth or host in OPERATORS else None
                stats[kind]+=1
                from crawler.retention import targeted
                row=targeted(budget,final,body,kind,row,TOPIC)
                if getattr(client,"validators",None) and final in budget.journal.data["current"]:
                    budget.journal.data["current"][final].update(validators=client.validators,extractor="pilot-2")
                    budget.save(budget.journal.path,budget.journal.data)
                if not row:
                    if depth:
                        ignored.add(final)
                    continue
                pages[final] = dict(row,depth=depth)
            except (Skip,OSError,HTTPException,ValueError,XMLSyntaxError) as exc:
                if queue and queue[0][0] == url:
                    queue.popleft()
                stats["errors"] += 1
                print(host,type(exc).__name__,flush=True)
    except Stop as exc:
        stats["stop"] = str(exc)
    except (Skip,OSError,HTTPException,ValueError):
        stats["stop"] = "Robots indisponible"
        stats["errors"] += 1
    stats.update(ignored=len(ignored-pages.keys()),pending=len(queue),retained=len(pages))
    return stats,pages


def monitor(budget, minutes, qualified=(), untested=()):
    start = time.monotonic()
    manual = minutes is not None
    if manual:
        budget.deadline = start + minutes*60
    initial = budget.session.copy()
    info = dict(started=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                minutes=minutes, passes=0, reason="Parcours terminé")
    sites, pages, external = {}, {}, References()
    seen = {host:set() for host in HOSTS}
    waiting = 0
    try:
        while True:
            budget.check()
            info["passes"] += 1
            print("Passage",info["passes"],datetime.now(PARIS).isoformat(timespec="seconds"),flush=True)
            for host in HOSTS:
                if sites.get(host,{}).get("stop"):
                    continue
                stats, rows = visit(host,budget,waiting,external,seen[host])
                waiting += stats["pending"]
                pages.update(rows)
                previous = sites.get(host,{})
                for k in ("visited","errors","duplicates","dropped","ignored","html","pdf","maps"):
                    stats[k] = stats.get(k,0) + previous.get(k,0)
                # L’accueil d’un exploitant peut être relu à chaque passage.
                stats["retained"] = sum(urlsplit(url).netloc==host for url in pages)
                stats["depth"] = max(stats["depth"],previous.get("depth",0))
                sites[host] = dict(stats,requests=budget.data["hosts"].get(host,0))
                print(host, sites[host],flush=True)
            if info["passes"]==1:
                from crawler.qualification import collect
                for row in qualified:
                    host=row["host"]
                    before=len(pages)
                    error=""
                    try:
                        for page in collect(row,budget):
                            pages[page["url"]]=page
                    except Expired:
                        raise
                    except (Skip,OSError,HTTPException,ValueError,Stop) as err:
                        error=str(err) if isinstance(err,(Skip,Stop)) else type(err).__name__
                    count=len(pages)-before
                    sites[host]=dict(visited=count,retained=count,requests=budget.data["hosts"].get(host,0),
                                     pending=0,ignored=0,duplicates=0,dropped=0,depth=0,errors=int(bool(error)),stop=error)
                if manual and untested:
                    from crawler.qualification import screen
                    screen(untested,budget)
            if not manual:
                break
            budget.check()
            if all(s["stop"] for s in sites.values()):
                raise Stop("Aucune source disponible")
            # Les entrées sont relues à intervalles fixes. Les liens déjà vus restent exclus.
            now = time.monotonic()
            next_check = start + (int((now-start)//900)+1)*900
            budget.wait(min(next_check,budget.deadline)-now)
    except Stop as exc:
        info["reason"] = str(exc)
    info.update(seconds=round(time.monotonic()-start,2),
                requests=budget.session["requests"]-initial["requests"],traffic=budget.session["traffic"]-initial["traffic"])
    return info,sites,pages,external,waiting


def run(root=ROOT, output=OUTPUT, limits=LIMITS, *, minutes=None, qualify=False):
    if minutes is not None and (type(minutes) is not int or minutes<=0):
        raise ValueError("Durée en minutes positive requise")
    with locked(root):
        previous = json.loads(output.read_bytes())
        last = previous.get("exploration",{})
        if (last or any(root.glob("*.gz"))) and not (root/"budget.json").exists():
            raise Stop("Journal absent, vérifier le stockage du pilote")
        budget = Budget(root,limits)
        d = budget.data
        if last and (last["day"] > d["day"] or any(
                n > budget.archives[k] for k,n in last["archives"].items())):
            raise Stop("Stockage incomplet, vérifier les archives")
        if (root/"PAUSE").exists():
            raise Stop("Pause demandée")
        budget.journal.check_catalog(previous)
        budget.journal.expire()
        prior=last.get("directory",{}).get("records",[])
        from crawler.qualification import apply
        sample_file=root/"samples.json"
        samples=json.loads(sample_file.read_bytes()) if sample_file.exists() else {"samples":[]}
        reviewed=directory(set(),prior)["records"]
        apply(reviewed,samples)
        qualified=[r for r in reviewed if r.get("qualification",{}).get("allowed")]
        untested=[r for r in prior if r["state"]=="pending" and "qualification" not in r]
        info,sites,pages,external,waiting = monitor(budget,minutes,qualified,untested if qualify else ())
        if sample_file.exists():
            samples=json.loads(sample_file.read_bytes())
        if not sites:
            raise Stop(info["reason"])

        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        old = {r["url"]:r for r in previous["pages"]}
        for url,row in pages.items():
            row["checked"] = stamp
            if url not in old:
                row["new"] = True
            elif old[url].get("municipal") and row.get("sha256")==old[url].get("sha256"):
                for key in ("municipal","municipalCycle","topics","places","refs","ocr","temporary","facts","retention","packed"):
                    if key in old[url]:
                        row[key]=old[url][key]
        # Un échec ou une disparition ne doit pas effacer une ancienne piste.
        saved = [dict(r,checked=r.get("checked",previous["date"]),new=False)
                 for u,r in old.items() if u not in pages]
        report = dict(session=info,day=d["day"],traffic=d["traffic"],month=d["month"],requests=d["requests"],
                      sites=sites,pending=waiting,external=len(external),limits=limits,
                      archives=dict(budget.archives),new=len(pages.keys()-old.keys()),retained=len(pages),
                      changed=sum(bool(old[u].get("sha256")) and old[u]["sha256"]!=r["sha256"]
                                  for u,r in pages.items() if u in old))
        for key in ("municipal","trial"):
            if key in last:
                report[key]=last[key]
        report["directory"] = directory(external,last.get("directory",{}).get("records",[]))
        payload = dict(date=stamp,pages=[*pages.values(),*saved],exploration=report)
        apply(report["directory"]["records"],samples)
        if "date" in samples:
            report["qualification"]={k:samples[k] for k in ("date","requests","traffic")}
        from crawler.observations import enrich
        enrich(payload["pages"],root)
        from crawler.retention import snapshot
        report["retention"]=snapshot(budget)
        report["storage"] = sum(p.stat().st_size for p in root.iterdir() if p.is_file())
        report["warning"] = report["storage"]*100 >= limits["warning"]*limits["storage"]
        write(output,payload)
        write(budget.path,d)
        from crawler.import_urls import after_collect
        after_collect(budget.journal.data)
        print(info,len(pages),"pistes")
        return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, help="Collecte manuelle avec suivi pendant la durée indiquée")
    args = parser.parse_args()
    run(minutes=args.minutes,qualify=True)


if __name__=="__main__":
    # Utiliser les mêmes classes Stop et Expired dans le collecteur et le qualificateur.
    from crawler.exploration import main as launch
    launch()

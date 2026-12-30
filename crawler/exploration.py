"""Exploration publique du pilote. Aucune entrée VSF, aucun accès au serveur."""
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
import time
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from lxml.etree import XMLSyntaxError

from crawler.communes import AGENT, DIRECTORY, OUTPUT, SITEMAP, TOWNS, TOWN_PATH, local, sitemap
from crawler.discovery import normalize_url, is_crawl_trap
from matching.territoire import locate

ROOT = OUTPUT.parents[1] / "data/exploration"
LIMITS = dict(depth=2, host=50, requests=500, queue=10_000, traffic=250_000_000,
              pdf=10_000_000, html=4_000_000, storage=2_000_000_000, warning=80)
HOSTS = [*TOWNS, DIRECTORY]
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


class Skip(Exception):
    """Réponse inexploitable ou lien refusé."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Budget:
    def __init__(self, root, limits=LIMITS):
        self.root, self.limits = root, limits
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

    def check(self):
        if (self.root/"PAUSE").exists():
            raise Stop("Pause demandée")
        if today() != self.data["day"]:
            raise Stop("Changement de journée")
        if self.used >= self.limits["storage"]:
            raise Stop("Stockage")

    @contextmanager
    def reserve(self, host, cap):
        self.check()
        d, limits = self.data, self.limits
        if d["requests"] >= limits["requests"]:
            raise Stop("Requêtes quotidiennes")
        if d["hosts"].get(host, 0) >= limits["host"]:
            raise Stop("Quota du domaine")
        cap = min(cap, limits["traffic"] - d["traffic"])
        if cap <= 0:
            raise Stop("Téléchargements quotidiens")
        d["hosts"][host] = d["hosts"].get(host, 0) + 1
        d["requests"] += 1
        # En cas d'arrêt brutal, conserver la réservation entière.
        d["traffic"] += cap
        d["month"] += cap
        write(self.path, d)
        receipt = {"cap":cap, "size":0}
        try:
            yield receipt
        finally:
            difference = cap - receipt["size"]
            d["traffic"] -= difference
            d["month"] -= difference
            write(self.path, d)

    def store(self, body, kind):
        self.check()
        digest = hashlib.sha256(body).hexdigest()
        path = self.root / f"{digest}.{kind}.gz"
        if not path.exists():
            packed = gzip.compress(body, compresslevel=3, mtime=0)
            if self.used + len(packed) > self.limits["storage"]:
                self.used = self.limits["storage"]
                raise Stop("Stockage")
            tmp = path.with_suffix(".partial")
            tmp.write_bytes(packed)
            tmp.replace(path)
            self.used += len(packed)
            self.archives[kind] += len(packed)
        return digest


class Client:
    def __init__(self, host, budget):
        if host not in HOSTS:
            raise ValueError("Domaine non autorisé")
        self.base = "https://" + host
        self.host, self.budget = host, budget
        self.delay, self.last = 2, 0
        self.open = build_opener(NoRedirect()).open
        self.rules = RobotFileParser()

    def robots(self):
        _, body = self.get(self.base+"/robots.txt", robots=True)
        self.rules.parse(body.decode("utf-8-sig","replace").splitlines())
        self.delay = max(self.delay, self.rules.crawl_delay(AGENT) or 0)

    def get(self, url, robots=False):
        limits = self.budget.limits
        for _ in range(4):
            if (not local(url,self.host) or (robots and url!=self.base+"/robots.txt")
                    or (not robots and not self.rules.can_fetch(AGENT,url))):
                raise Skip("Lien refusé")
            time.sleep(max(0, self.last+self.delay-time.monotonic()))
            pdf = url.lower().endswith(".pdf")
            maximum = limits["pdf" if pdf else "html"]
            with self.budget.reserve(self.host,maximum) as receipt:
                self.last = time.monotonic()
                request = Request(url, headers={"User-Agent":AGENT,"Accept-Encoding":"identity","Accept-Language":"fr"})
                try:
                    response = self.open(request,timeout=15)
                except HTTPError as exc:
                    exc.close()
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
                        raise Skip("Document trop volumineux")
                    if length > receipt["cap"]:
                        raise Stop("Téléchargements quotidiens")
                    body = bytearray()
                    while len(body) < receipt["cap"]:
                        if time.monotonic()-self.last > 45:
                            raise Skip("Délai dépassé")
                        n = min(65536, receipt["cap"]-len(body))
                        receipt["size"] += n
                        chunk = response.read(n)
                        receipt["size"] -= n-len(chunk)
                        if not chunk:
                            break
                        body.extend(chunk)
                    if length != len(body) and (length >= 0 or len(body) == receipt["cap"]):
                        raise Skip("Document incomplet")
                    if not body or (pdf != body.startswith(b"%PDF-")):
                        raise Skip("Format inattendu")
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
                    external.add(target)
                continue
            path = urlsplit(url).path
            if (host in TOWNS and local(url,host) and not is_crawl_trap(url)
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
    if urlsplit(url).hostname == DIRECTORY:
        location = soup.select_one("[data-gl]")
        if location and re.fullmatch(r"[0-9.]+,-[0-9.]+", location["data-gl"]):
            lat,lon = map(float,location["data-gl"].split(","))
            row.update(lat=lat,lon=lon)
            if locate(row)!=slug:
                return
    elif not TOPIC.search(soup.get_text(" ",strip=True)):
        return
    return row


def visit(host, budget, waiting, external):
    client = Client(host,budget)
    limits = budget.limits
    stats = dict(visited=0, ignored=0, errors=0, duplicates=0, dropped=0, depth=0, stop="")
    pages, seen, ignored = {}, set(), set()
    queue = deque()
    start = client.base + (SITEMAP if host==DIRECTORY else "/")

    def add(url,slug,depth):
        if url in seen:
            stats["duplicates"] += 1
        elif depth > limits["depth"]:
            ignored.add(url)
        elif len(queue) + waiting >= limits["queue"]:
            stats["dropped"] += 1
        else:
            seen.add(url)
            queue.append((url,slug,depth))

    add(start,TOWNS.get(host),0)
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
                    for child,town in sitemap(body):
                        add(child,town,1)
                    continue
                kind = "pdf" if final.lower().endswith(".pdf") else "html"
                soup = BeautifulSoup(body,"lxml") if kind=="html" else None
                if soup:
                    for child,town in candidates(soup,final,host,external,ignored):
                        add(child,town,depth+1)
                row = describe(final,slug,soup) if depth else None
                if not row:
                    if depth:
                        ignored.add(final)
                    continue
                digest = budget.store(body,kind)
                pages[final] = dict(row,kind=kind,depth=depth,sha256=digest)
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


def run(root=ROOT, output=OUTPUT, limits=LIMITS):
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
        if d.get("done") and last.get("day") == d["day"]:
            print("Bilan du jour déjà disponible")
            return previous
        sites, pages, external = {}, {}, set()
        waiting = 0
        for host in HOSTS:
            stats, rows = visit(host,budget,waiting,external)
            waiting += stats["pending"]
            sites[host] = dict(stats,requests=d["hosts"].get(host,0))
            pages.update(rows)
            print(host, sites[host],flush=True)

        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        old = {r["url"]:r for r in previous["pages"]}
        for url,row in pages.items():
            row["checked"] = stamp
            if url not in old:
                row["new"] = True
        # Un échec ou une disparition ne doit pas effacer une ancienne piste.
        saved = [dict(r,checked=r.get("checked",previous["date"]),new=False)
                 for u,r in old.items() if u not in pages]
        report = dict(day=d["day"],traffic=d["traffic"],month=d["month"],requests=d["requests"],
                      sites=sites,pending=waiting,external=len(external),limits=limits,
                      archives=dict(budget.archives),new=len(pages.keys()-old.keys()),retained=len(pages),
                      changed=sum(bool(old[u].get("sha256")) and old[u]["sha256"]!=r["sha256"]
                                  for u,r in pages.items() if u in old))
        payload = dict(date=stamp,pages=[*pages.values(),*saved],exploration=report)
        # Le journal final inclut le marqueur de fin, écrit après le bilan.
        report["storage"] = sum(p.stat().st_size for p in root.iterdir() if p.is_file() and p!=budget.path)
        report["storage"] += len(json.dumps(dict(d,done=True), indent=2).encode())+1
        report["warning"] = report["storage"]*100 >= limits["warning"]*limits["storage"]
        if len(json.dumps(payload,ensure_ascii=False,indent=2).encode()) > 500_000:
            raise Stop("Catalogue trop volumineux, conserver le précédent")
        write(output,payload)
        d["done"] = True
        write(budget.path,d)
        print(d["requests"],"requêtes,",d["traffic"],"octets,",len(pages),"pistes")
        return payload


def main():
    run()


if __name__=="__main__":
    main()

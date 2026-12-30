"""Exploration bornée par établissement ou commune, indépendante des exports VSF."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import re
import threading
import time
import unicodedata
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import pymupdf
import requests
from bs4 import BeautifulSoup

from extraction.html_cleaner import extract_fallback
from storage.raw_storage import CONFIG, ROOT, save_raw_document

CFG = CONFIG["crawler"]
AGENT = CFG["user_agent"]
CAP = CFG["max_document_size_mb"] * 1024**2
PDF_LOCK = threading.Lock()
OUT = ROOT / "data/explorations"


def domain(url):
    return (urlsplit(url).hostname or "").removeprefix("www.")


def links(html, url, seed):
    scope = urlsplit(seed).path.rstrip("/") if domain(seed) in {"sandaya.fr", "olela.fr"} else ""
    if domain(seed) == "aloa-vacances.com":
        scope = "/ker-yaoulet/"
    for a in BeautifulSoup(html, "lxml").select("a[href]"):
        dest = urlsplit(urljoin(url, a["href"]))
        if dest.scheme != "https" or dest.netloc != urlsplit(url).netloc or not dest.path.startswith(scope):
            continue
        if not a["href"].strip() or a["href"].startswith(("#","?")):
            continue
        path = dest.path.lower()
        if re.search(r"^/(?:en|de|es|nl|it|uk)(?:[-/]|$)|reservati|mentions-legales|politique-|wp-admin|/tag/|/page/\d", path):
            continue
        if re.search(r"\.(?:jpg|jpeg|webp|png|svg|zip|gif|mp4|docx?|xlsx?)$", path):
            continue
        label = unicodedata.normalize("NFKD", path.rstrip("/").split("/")[-1] + " " + a.get_text(" ", strip=True)[:100])
        label = label.encode("ascii", "ignore").decode().lower()
        for priority, regex in enumerate((
            r"sanitaire|douche|vidange|camping.car|stationnement|emplacement|fourgon",
            r"service|equipement|commodite|faq|question|reglement|arrete|parking",
            r"pratique|brochure|tarif|camping|tourisme|port.de|plan.du|hebergement|decouvrir",
        )):
            if re.search(regex, label):
                yield dest._replace(fragment="", query="").geturl(), priority
                break


def extract(body, url, mime):
    if body.startswith(b"%PDF"):
        with PDF_LOCK, pymupdf.open(stream=body, filetype="pdf") as doc:
            return doc.metadata.get("title") or url.split("/")[-1], "\n".join(p.get_text() for p in doc)
    if "html" not in mime:
        raise ValueError("Format non pris en charge")
    soup = BeautifulSoup(body, "lxml")
    title = soup.title.get_text(strip=True) if soup.title else ""
    text = extract_fallback(body)
    if len(text)<900:
        for tag in soup.select("script, style, nav, noscript, footer"):
            tag.decompose()
        full = (soup.body or soup).get_text("\n", strip=True)
        if len(full)>len(text)*2:
            text = full
    return title, text


class Site:
    def __init__(self, host):
        self.host = host
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": AGENT, "Accept-Language": "fr"})
        self.delay = CFG["download_delay"]
        self.last = 0
        self.cache = {}
        self.rules = {}
        self.stop = ""

    def fetch(self, url, robots=False):
        for _ in range(6):
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.netloc not in {self.host, "www."+self.host}:
                raise ValueError("Redirection hors du site : "+url)
            if self.stop:
                raise ValueError(self.stop)
            if not robots:
                if parts.netloc not in self.rules:
                    rule = RobotFileParser()
                    _, _, body = self.fetch(urljoin(url, "/robots.txt"), True)
                    rule.parse(body.decode("utf-8-sig", "replace").splitlines())
                    self.rules[parts.netloc] = rule
                    self.delay = max(self.delay, rule.crawl_delay(AGENT) or 0)
                if not self.rules[parts.netloc].can_fetch(AGENT, url):
                    raise ValueError("robots.txt")
            time.sleep(max(0, self.last+self.delay-time.monotonic()))
            self.last = time.monotonic()
            with self.session.get(url, timeout=CFG["download_timeout"], stream=True, allow_redirects=False) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["Location"])
                    continue
                if r.status_code in CFG["stop_on_status_codes"]:
                    self.stop = f"HTTP {r.status_code}"
                if robots and r.status_code in (404,410):
                    return url, "", b""
                r.raise_for_status()
                body = bytearray()
                for chunk in r.iter_content(65536):
                    body.extend(chunk)
                    if len(body)>CAP:
                        raise ValueError("Document trop volumineux")
                return url, r.headers.get("Content-Type","").lower(), bytes(body)
        raise ValueError("Trop de redirections")

    def visit(self, url, seed):
        if url not in self.cache:
            final, mime, body = self.fetch(url)
            title, text = extract(body, final, mime)
            raw = save_raw_document(body, mime)
            page = dict(url=final, title=title, date=datetime.now(timezone.utc).isoformat(),
                        hash=raw["raw_hash"], archive=raw["raw_file_path"], text=text)
            self.cache[url] = self.cache[final] = (page, body if "html" in mime else None)
        page, html = self.cache[url]
        return page, list(links(html, page["url"], seed)) if html else []


def crawl(host, seeds, folder, limit):
    site = Site(host)
    for seed, groups in seeds.items():
        pending = {seed:-1}
        seen, pages, errors = set(), {}, []
        while pending and len(seen)<limit and not site.stop:
            url = min(pending, key=pending.get)
            del pending[url]
            seen.add(url)
            try:
                page, found = site.visit(url, seed)
                pages[page["hash"]] = page
                for target, rank in found:
                    if target not in seen and target != page["url"]:
                        pending[target] = min(rank, pending.get(target,rank))
            except (ValueError, requests.RequestException, pymupdf.FileDataError, RuntimeError) as exc:
                errors.append(dict(url=url, error=str(exc)[:400]))
        from matching.exploration import EQUIPMENT, find_evidence, territory_excerpt
        specs = json.loads((ROOT/"config/sources_fiabilite.json").read_bytes())
        compact = []
        for page in pages.values():
            text = " ".join(page["text"].split())
            excerpts = {v[:320] for k in EQUIPMENT if (v:=find_evidence(text,k))}
            for spec in specs.values():
                if spec.get("role")=="territoire" and seed in (spec["url"],spec.get("document")):
                    for k in spec["cibles"]:
                        if v:=territory_excerpt(text,spec,k):
                            excerpts.add(v[:320])
            compact.append(dict(page,text=" … ".join(sorted(excerpts))))
        report = dict(seed=seed, groups=groups, pages=compact, errors=errors, stop=site.stop)
        (folder/f"{groups[0]}.json").write_text(json.dumps(report,ensure_ascii=False),encoding="utf-8")
        print(groups, host, len(pages), site.stop or (errors[0]["error"][:100] if errors else ""),flush=True)
    site.session.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--groupes", nargs="+")
    parser.add_argument("--limite", type=int, default=8)
    args = parser.parse_args()
    sources = json.loads((ROOT/"config/sources_fiabilite.json").read_text(encoding="utf-8"))
    sites = defaultdict(lambda:defaultdict(list))
    for group, info in sources.items():
        if not args.groupes or group in args.groupes:
            url = info["url"]
            sites[domain(url)][url].append(group)
    folder = OUT/datetime.now().strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    print(folder, flush=True)
    with ThreadPoolExecutor(max_workers=min(16,CFG["concurrent_domains"])) as pool:
        jobs = [pool.submit(crawl, host, seeds, folder, args.limite) for host,seeds in sites.items()]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()

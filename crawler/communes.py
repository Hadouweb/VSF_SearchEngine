"""Collecte publique hors VPS. Le collecteur ne reçoit aucune donnée VSF."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from lxml import etree

from crawler.discovery import normalize_url
from matching.territoire import locate

DIRECTORY = "www.cotesdarmor.com"
SITEMAP = "/uploads/sitemaps/sitemap-diffusio-fr.xml"
TOWNS = {"plehedel.fr":"plehedel", "www.lanloup.bzh":"lanloup", "www.ville-paimpol.fr":"paimpol"}
AGENT = "DocumentResearchBot/1.0"
PAGES = re.compile(r"/(?:aires|hotellerie-de-plein-air|patrimoine-naturel|equipements-de-loisirs)/")
TOPIC = re.compile(r"camping|parking|stationnement|pique-nique|aire-d-|plage|pointe-de-|baie-de-|port-de-|cale-de-|etang")
TOWN_PATH = re.compile(r"^/(?:camping|vie-pratique|comment-venir|les-commercants|category/vie-economique/les-commercants|listes/paimpol-pratique|[^/]*(?:stationnement|parking|camping-car)[^/]*)/$")
OUTPUT = Path(__file__).with_name("sources_pilotes.json")


def local(url, host):
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.netloc == host and not parts.query
            and not parts.fragment and len(url)<400 and "\\" not in url)


def fetcher(host):
    root = "https://"+host
    session = requests.Session()
    session.headers.update({"User-Agent": AGENT, "Accept-Language":"fr"})
    rules = RobotFileParser()
    last, delay = 0, 2

    def get(path):
        nonlocal last
        url = urljoin(root, path)
        for _ in range(4):
            if not local(url, host) or (url != root+"/robots.txt" and not rules.can_fetch(AGENT,url)):
                raise ValueError(f"Adresse non autorisée : {url}")
            time.sleep(max(0,last+delay-time.monotonic()))
            last = time.monotonic()
            with session.get(url, timeout=15, stream=True, allow_redirects=False) as response:
                if response.is_redirect:
                    url = urljoin(url,response.headers["Location"])
                    continue
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_content(65536):
                    body.extend(chunk)
                    if len(body)>4_000_000:
                        raise ValueError("Page trop volumineuse")
                return url,bytes(body)
        raise ValueError("Redirections excessives")

    rules.parse(get("/robots.txt")[1].decode("utf-8-sig","replace").splitlines())
    delay = max(delay, rules.crawl_delay(AGENT) or 0)
    return get


def sitemap(body):
    tree = etree.fromstring(body,etree.XMLParser(resolve_entities=False,no_network=True))
    for node in tree.iter("{*}loc"):
        url = (node.text or "").strip()
        if not local(url,DIRECTORY) or not PAGES.search(url) or not TOPIC.search(url):
            continue
        match = re.search(r"-(paimpol|lanloup|plehedel)_TFO[A-Z0-9]+/$",url)
        if match:
            yield url,match[1]


def municipal_links(html, host):
    for a in html.select("a[href]"):
        url = normalize_url(urljoin("https://"+host+"/",a["href"]))
        if url and local(url,host) and TOWN_PATH.fullmatch(urlsplit(url).path):
            yield url,TOWNS[host]


def collect(host):
    get = fetcher(host)
    if host==DIRECTORY:
        queue = list(sitemap(get(SITEMAP)[1]))
    else:
        queue = list(dict.fromkeys(municipal_links(BeautifulSoup(get("/")[1],"lxml"),host)))
    seen = set()
    rows = []
    for url,slug in queue:
        if url in seen or len(seen)>=22:
            continue
        seen.add(url)
        try:
            final,body = get(url)
        except requests.HTTPError as error:
            if error.response.status_code in (404,410):
                continue
            raise
        soup = BeautifulSoup(body,"lxml")
        if host!=DIRECTORY:
            queue.extend(municipal_links(soup,host))
        title = soup.find("h1") or soup.title
        if not title:
            continue
        label = " ".join(title.stripped_strings).split("|")[0].strip()[:130]
        row = dict(slug=slug,title=label,url=final)
        if host==DIRECTORY:
            location = soup.select_one("[data-gl]")
            if location and re.fullmatch(r"[0-9.]+,-[0-9.]+", location["data-gl"]):
                lat,lon = map(float,location["data-gl"].split(","))
                row.update(lat=lat,lon=lon)
                if locate(row)!=slug:
                    continue
        elif not re.search(r"camping[ -]?car|parking|stationnement|camping|aire de service",soup.get_text(" ",strip=True),re.I):
            continue
        rows.append(row)
    return rows


def main():
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = {r["url"]:r for batch in pool.map(collect,[DIRECTORY,*TOWNS]) for r in batch}
    if set(x["slug"] for x in rows.values()) != set(TOWNS.values()):
        raise RuntimeError("Collecte incomplète, conserver le catalogue précédent")
    payload = dict(date=datetime.now(timezone.utc).isoformat(),pages=list(rows.values()))
    tmp = OUTPUT.with_suffix(".partial")
    tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
    tmp.replace(OUTPUT)
    print(len(rows),"pages publiques vérifiées")


if __name__=="__main__":
    main()

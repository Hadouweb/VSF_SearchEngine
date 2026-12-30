"""Collecte publique hors VPS. Le collecteur ne reçoit aucune donnée VSF."""
from pathlib import Path
import re
from urllib.parse import urlsplit

from lxml import etree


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


def sitemap(body):
    tree = etree.fromstring(body,etree.XMLParser(resolve_entities=False,no_network=True))
    for node in tree.iter("{*}loc"):
        url = (node.text or "").strip()
        if not local(url,DIRECTORY) or not PAGES.search(url) or not TOPIC.search(url):
            continue
        match = re.search(r"-(paimpol|lanloup|plehedel)_TFO[A-Z0-9]+/$",url)
        if match:
            yield url,match[1]


if __name__ == "__main__":
    from crawler.exploration import main
    main()

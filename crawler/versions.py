"""Versions linguistiques des fiches de la collecte française de Discovery."""
import re
from urllib.parse import urlsplit


LANG = r"(?:fr|en|de|nl|it|es|pt|br|ca|da|sv|no|pl|ru|ja|zh|ko|cs)"
PREFIX = re.compile(rf"^/({LANG}(?:[-_][a-z]{{2}})?)/", re.I)
OFFER = re.compile(rf"-({LANG})-(\d+)/?$", re.I)
TFO = re.compile(r"_(TFO[A-Z0-9]+)/?$", re.I)
NUMBERED = re.compile(r"/([^/]+-\d{5,})/?$")


def version(url):
    """Ne rapprocher que des traductions du même site, jamais deux noms de lieux."""
    parts = urlsplit(url)
    path = parts.path
    prefix = PREFIX.match(path)
    language = prefix[1] if prefix else ""
    # Les portails traduisent aussi le répertoire et parfois le nom de la fiche.
    offer = OFFER.search(path)
    tfo = TFO.search(path)
    if offer:
        language = offer[1]
        identity = ("offre", offer[2])
    elif tfo:
        identity = ("tfo", tfo[1])
    elif numbered := NUMBERED.search(path):
        # Certains offices ne traduisent que les rubriques précédant le nom et l'identifiant.
        identity = ("fiche", numbered[1])
    else:
        identity = ("chemin", path[prefix.end()-1:] if prefix else path)
    return (parts.netloc, *identity), language.lower().replace("_", "-")


def french_rank(language):
    tag = language.strip().lower().replace("_", "-")
    if tag == "fr-fr":
        return 0
    if tag == "fr":
        return 1
    if tag.startswith("fr-"):
        return 2
    return None


class FrenchVersions:
    def __init__(self):
        self.french = {}
        self.replaced = set()

    def register(self, url, hint=""):
        """Les variantes étrangères attendent que les autres liens soient connus."""
        key, language = version(url)
        rank = french_rank(language or hint)
        if rank is not None:
            choice = (rank, url)
            self.french[key] = min(choice, self.french.get(key, choice))
            return False
        return bool(language or hint)

    def alternate(self, url, links):
        """Liens rel=alternate d'une seule fiche, déjà soumis aux règles de visite."""
        choices = [(rank, href) for lang, href in links
                   if href and (rank := french_rank(lang)) is not None]
        if not choices:
            return
        _, target = min(choices)
        self.french[version(target)[0]] = (-1, target)
        self.replaced.update(href for _, href in links if href and href != target)
        if url != target:
            self.replaced.add(url)
        return target

    def preferred(self, url, hint=""):
        key, language = version(url)
        if (language or hint) and key in self.french:
            return self.french[key][1]
        return url

    def excluded(self, url):
        return url in self.replaced or self.preferred(url) != url


def translations(urls):
    return _translations(dict.fromkeys(urls, ""))


def translated_documents(docs):
    return _translations({d["url"]: d.get("lang") or "" for d in docs})


def _translations(languages):
    versions = FrenchVersions()
    for url, language in languages.items():
        versions.register(url, language)
    return {url for url, language in languages.items() if versions.preferred(url, language) != url}

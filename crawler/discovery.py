import re
from urllib.parse import (
    urlsplit,
    urlunsplit,
    parse_qsl,
    urlencode,
    unquote
)


EXCLUDED_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp",
    ".svg", ".ico", ".mp4", ".mp3", ".avi",
    ".woff", ".woff2", ".ttf", ".css", ".js",
    ".zip", ".rar", ".7z", ".exe"
)

TRACKING_PARAMETERS = {
    "fbclid", "gclid", "msclkid",
    "utm_source", "utm_medium",
    "utm_campaign", "utm_content",
    "utm_term"
}

PRIORITY_WORDS = {
    "camping-car": 30,
    "camping": 15,
    "parking": 25,
    "stationnement": 25,
    "fontaine": 20,
    "toilettes": 20,
    "sanitaires": 15,
    "vidange": 25,
    "eau-potable": 25,
    "aire-de-services": 30,
    "arrete": 15,
    "reglement": 10,
    "etang": 10,
    "randonnee": 5,
    "campervan": 25,
    "wohnmobil": 25
}


def hostname(url):

    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def normalize_url(url):

    try:

        parsed = urlsplit(url)

        if parsed.scheme not in ("http", "https"):
            return None

        if not parsed.hostname:
            return None

        if parsed.username or parsed.password:
            return None

        path = parsed.path or "/"

        if path.lower().endswith(EXCLUDED_EXTENSIONS):
            return None

        query = []

        for key, value in parse_qsl(
            parsed.query,
            keep_blank_values=True
        ):

            lower = key.lower()

            if lower in TRACKING_PARAMETERS:
                continue

            if lower.startswith("utm_"):
                continue

            query.append((key, value))

        return urlunsplit((
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            urlencode(sorted(query)),
            ""
        ))

    except ValueError:

        return None


def is_crawl_trap(url):

    parsed = urlsplit(url)

    path = parsed.path.lower()

    params = dict(parse_qsl(parsed.query))

    if len(url) > 2000:
        return True

    if len(params) > 8:
        return True

    if "month" in params and "year" in params:
        return True

    for key in ("page", "listpage", "paged"):

        if key in params:

            try:
                if int(params[key]) > 5:
                    return True
            except ValueError:
                return True

    if re.search(r"/page/([6-9]|\d{2,})/", path):
        return True

    if any(part in path for part in (
        "/wp-admin/",
        "/wp-login",
        "/logout",
        "/cart/",
        "/checkout/"
    )):
        return True

    return False


def priority_score(url):

    text = unquote(url).lower()

    score = 0

    for keyword, weight in PRIORITY_WORDS.items():

        if keyword in text:
            score += weight

    if text.endswith(".pdf"):
        score += 5

    if is_crawl_trap(url):
        score -= 1000

    return score
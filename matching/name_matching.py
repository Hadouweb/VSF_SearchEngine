import re

from rapidfuzz import fuzz

from extraction.semantic.concept_matcher import normalize


GENERIC = set("""
aire parking stationnement parc place
pointe pointes corniche corniches
plage plages etang etangs lac lacs
domaine domaines municipal municipale
camping car cars service services
borne bornes eau potable vidange
toilettes wc public publique
fontaine fontaines robinet
de du des la le les un une
the of and for area
""".split())


def normalize_name(value):

    return re.sub(
        r"[^\w]+",
        " ",
        normalize(str(value or ""))
    ).strip()


def tokens(value):

    return normalize_name(value).split()


def distinctive_tokens(value):

    return [
        word for word in tokens(value)
        if word not in GENERIC
        and len(word) >= 3
    ]


def distinctive_name(value):

    return " ".join(
        distinctive_tokens(value)
    )


def compare_names(first, second):

    first = normalize_name(first)
    second = normalize_name(second)

    first_key = distinctive_name(first)
    second_key = distinctive_name(second)

    if not first_key or not second_key:
        return 0

    if first == second:
        return 100

    return round(
        0.6 * fuzz.ratio(first_key, second_key)
        + 0.4 * fuzz.token_sort_ratio(first, second),
        2
    )


def mention_strength(name, text):

    key = distinctive_tokens(name)

    if not key:
        return 0

    normalized = normalize_name(text)

    words = set(normalized.split())

    full_name = normalize_name(name)

    if full_name and (
        " " + full_name + " "
        in " " + normalized + " "
    ):
        return 100

    if all(word in words for word in key):

        if len(key) >= 2:
            return 85

        return 65

    return 0

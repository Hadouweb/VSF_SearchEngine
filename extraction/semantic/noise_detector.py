import re

from extraction.semantic.concept_matcher import normalize


INTERFACE_LABELS = {

    "facebook",
    "whatsapp",
    "linkedin",
    "pinterest",
    "twitter",
    "x",

    "francais",
    "english",
    "deutsch",
    "espanol",
    "italiano",

    "partager",
    "share",
    "teilen",

    "fermer",
    "close",
    "schliessen",
    "schlie\u00dfen",

    "ajouter a mes favoris",
    "add to my favourites",
    "zu favoriten hinzufugen",

    "filtrer la recherche",
    "filter search",

    "lire la suite",
    "read more",
    "weiterlesen",

    "accueil",
    "home",

    "politique de confidentialite",
    "privacy policy",
    "datenschutzerklarung"
}


NORMALIZED_LABELS = {
    normalize(label)
    for label in INTERFACE_LABELS
}


def detect_noise(passage):

    text = normalize(
        passage.get("text", "")
    )

    if text in NORMALIZED_LABELS:
        return "interface_label"

    if text in {"", "/", "\u00d7", "-", "|"}:
        return "empty_or_symbol"

    if re.fullmatch(
        r"\{%.*?%\}",
        text
    ):
        return "template_placeholder"

    return None

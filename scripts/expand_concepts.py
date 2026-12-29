import json

from pathlib import Path


PATH = Path("config/concepts/dictionary.json")

dictionary = json.loads(
    PATH.read_text(encoding="utf-8-sig")
)


ADDITIONS = {

    "water_point": {
        "fr": ["bornes d'eau", "point eau"],
        "en": ["water supply", "water connection"],
        "de": [
            "wassersaule",
            "wasserentnahmestelle",
            "frischwasseranschluss"
        ],
        "es": ["toma de agua"],
        "it": ["colonnina acqua"]
    },

    "electricity": {
        "fr": ["bornes electriques", "prises electriques"],
        "en": ["power supply", "electrical connection"],
        "de": [
            "stromsaule",
            "strom",
            "stromanschlusse"
        ],
        "es": ["toma electrica"],
        "it": ["presa elettrica"]
    },

    "picnic_table": {
        "de": [
            "picknick-platz",
            "picknick-platze",
            "picknickplatze"
        ]
    },

    "trash": {
        "de": ["abfalleimer", "abfallcontainer"],
        "en": ["waste bins", "rubbish bins"]
    },

    "capacity": {
        "fr": ["emplacement", "emplacement(s)"],
        "de": ["stellplatze", "kapazitaten"],
        "en": ["spaces", "parking pitches"]
    },

    "parking_prohibition": {
        "fr": [
            "stationnement est interdit",
            "stationnement des camping-cars interdit",
            "interdit de stationner"
        ],
        "en": ["parking is prohibited"],
        "de": ["parken ist verboten"]
    },

    "time_restriction": {
        "fr": [
            "stationnement reglemente",
            "stationnement est reglemente",
            "restriction horaire"
        ],
        "en": ["parking restrictions", "time restriction"],
        "de": ["parkbeschrankung"],
        "es": ["restriccion de estacionamiento"],
        "it": ["limitazione della sosta"]
    },

    "overnight_parking": {
        "fr": ["stationnement nocturne", "passer la nuit"],
        "en": ["overnight parking", "overnight stay"],
        "de": ["ubernachtung", "nachtparkplatz"],
        "es": ["pernocta", "pernoctar"],
        "it": ["pernottamento", "sosta notturna"]
    },

    "seasonal_closure": {
        "fr": ["ferme en hiver", "fermeture hivernale"],
        "en": ["closed in winter", "winter closure"],
        "de": ["im winter geschlossen"],
        "es": ["cerrado en invierno"],
        "it": ["chiuso in inverno"]
    },

    "payment_method": {
        "fr": [
            "carte bancaire",
            "especes",
            "cheques",
            "paiement par carte"
        ],
        "en": ["credit card", "cash payment"],
        "de": ["barzahlung", "kartenzahlung"],
        "es": ["tarjeta bancaria", "efectivo"],
        "it": ["carta di credito", "contanti"]
    },

    "telephone": {
        "fr": ["telephone", "tel.", "afficher le numero"],
        "en": ["telephone", "phone number"],
        "de": ["telefon", "nummer anzeigen"],
        "es": ["telefono"],
        "it": ["telefono"]
    },

    "address": {
        "fr": ["adresse"],
        "en": ["address"],
        "de": ["adresse", "anschrift"],
        "es": ["direccion"],
        "it": ["indirizzo"]
    },

    "beach": {
        "fr": ["plage", "plages"],
        "en": ["beach", "beaches"],
        "de": ["strand"],
        "es": ["playa"],
        "it": ["spiaggia"]
    },

    "river": {
        "fr": ["riviere", "fleuve"],
        "en": ["river"],
        "de": ["fluss"],
        "es": ["rio"],
        "it": ["fiume"]
    },

    "lake": {
        "fr": ["lac", "etang", "plan d'eau"],
        "en": ["lake", "pond"],
        "de": ["badesee", "teich"],
        "es": ["lago", "laguna"],
        "it": ["lago", "stagno"]
    },

    "hiking": {
        "fr": ["randonnee", "sentier de randonnee"],
        "en": ["hiking", "walking trail"],
        "de": ["wandern", "wanderweg"],
        "es": ["senderismo"],
        "it": ["escursionismo"]
    },

    "wifi": {
        "fr": ["wifi", "wi-fi"],
        "en": ["wifi", "wi-fi"],
        "de": ["wlan"],
        "es": ["wifi"],
        "it": ["wifi"]
    },

    "laundry": {
        "fr": ["laverie", "lave-linge", "seche-linge"],
        "en": ["laundry", "washing machine"],
        "de": ["waschmaschine", "waschsalon"],
        "es": ["lavanderia"],
        "it": ["lavanderia"]
    },

    "flooding": {
        "fr": ["inondation", "zone inondable"],
        "en": ["flooding", "flood risk"],
        "de": ["hochwasser"],
        "es": ["inundacion"],
        "it": ["alluvione"]
    },

    "repeal": {
        "fr": ["abroge", "abrogation"],
        "en": ["repealed", "revoked"],
        "de": ["aufgehoben"],
        "es": ["derogado"],
        "it": ["abrogato"]
    },

    "fine": {
        "fr": ["amende", "contravention", "verbalisation"],
        "en": ["parking fine", "penalty"],
        "de": ["bussgeld"],
        "es": ["multa"],
        "it": ["multa"]
    }
}


for concept, languages in ADDITIONS.items():

    target = dictionary.setdefault(concept, {})

    for language, terms in languages.items():

        existing = target.setdefault(language, [])

        target[language] = list(
            dict.fromkeys(existing + terms)
        )


PATH.write_text(
    json.dumps(
        dictionary,
        ensure_ascii=False,
        indent=2
    ),
    encoding="utf-8"
)

print("Active concepts:", len(dictionary))

print(
    "Total expressions:",
    sum(
        len(terms)
        for languages in dictionary.values()
        for terms in languages.values()
    )
)

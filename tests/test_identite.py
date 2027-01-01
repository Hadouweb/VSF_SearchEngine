import unittest

from matching import identite
from matching.tarifs import decide


class TestIdentite(unittest.TestCase):
    def test_only_municipal_homepages_are_excluded(self):
        for city, url in (("Plouézec", "http://www.plouezec.fr/"),
                          ("Plouézec", "https://PLOUEZEC.fr/fr/?utm_source=ot"),
                          ("Paimpol", "ville-paimpol.fr/accueil"),
                          ("Lézardrieux", "https://mairie-lezardrieux.fr/index.php"),
                          ("Belle-Isle-en-Terre", "https://belle-isle-en-terre.net/"),
                          ("Ploubazlanec", "www.ploubazlanec.bzh")):
            self.assertTrue(identite.municipal_homepage(url, city), url)
        for site in ("plouezec.fr/tourisme/camping.html", "plouezec.fr/?page=parking",
                     "camping-plouezec.fr", "parking.plouezec.fr", "plouezec.fr.example.org",
                     "plouezec-tourisme.com", "paimpol.fr"):
            self.assertFalse(identite.municipal_homepage(site, "Plouézec"), site)

    def test_nom_categorie_et_domaine(self):
        self.assertEqual(identite.name_key("Parking de la Corniche"), identite.name_key("Parking Corniche"))
        self.assertIsNone(identite.spot_category("Aire de stationnement", "Parking du port"))
        self.assertEqual(identite.spot_category("Terrain de camping classé", "Le Roz"), "Camping")
        key = identite.website_key
        self.assertEqual(key("http://www.exemple.fr/fr/"), key("https://exemple.fr"))
        self.assertNotEqual(key("https://exemple.fr/aire-1"), key("https://exemple.fr/aire-2"))

    def test_position(self):
        point = dict(lat=48.7686156, lon=-3.5778496)
        choices = [dict(valeur="48.768765, -3.577828", score=99,
                        preuves=[{"source":{"position":(48.7687652,-3.5778275)}}])]
        reason = identite.gps_blocker(point, choices)
        self.assertAlmostEqual(choices[0]["distance_m"], 16.7, delta=0.1)
        self.assertEqual(decide("gps", identite.coords(point), choices, reason)["action"], "arbitrer")
        choices[0]["preuves"][0]["source"]["position"] = (point["lat"], point["lon"])
        self.assertFalse(identite.gps_blocker(point, choices))
        self.assertEqual(choices[0]["distance_m"], 0)

    def test_indice_sur_le_spot(self):
        obj = dict(mode="indice", key="way:1", category="dump", lat=48, lon=-3,
                   tags={"name":"Camping", "website":"https://camping.example",
                         "sanitary_dump_station":"yes", "sanitary_dump_station:website":"https://borne.example"})
        values = identite.osm_values(obj, {"kind":"service","type":"dump"}, {"originId":"way:1"})
        self.assertEqual({k:v for k,v,_ in values}, {"category":"Vidange","website":"https://borne.example"})

    def test_gps_strict_score_and_radius(self):
        point = dict(lat=48.74756485, lon=-2.9851454)
        def choice(lat, score):
            pos = dict(lat=lat, lon=-2.985143)
            return dict(valeur=identite.coords(pos), score=score,
                        preuves=[dict(source=dict(position=(lat,pos["lon"])),reserve="")])

        def decision(choices, baseline=55):
            blocker = identite.gps_blocker(point, choices)
            return decide("gps", identite.coords(point), choices, blocker, scores={"gps":baseline})

        web = choice(48.7476946, 70)
        osm = choice(point["lat"], 55)
        d = decision([web, osm])
        self.assertEqual((d["action"], d["proposition"]), ("modifier", "48.747695, -2.985143"))
        self.assertEqual(web["distance_m"], 14.43)
        self.assertEqual(decision([web,choice(48.7478,65),osm])["action"], "modifier")
        self.assertEqual(decision([web,choice(48.7478,70),osm])["action"], "arbitrer")
        self.assertEqual(decision([web], 70)["action"], "arbitrer")
        self.assertEqual(decision([web], 75)["action"], "maintenir")
        self.assertEqual(decision([choice(48.75,99)])["action"], "arbitrer")
        self.assertEqual(decision([web], None)["action"], "arbitrer")
        distant = choice(48.7489, 85)
        self.assertEqual(decision([distant], 70)["action"], "arbitrer")
        distant["preuves"][0]["source"]["gps_extended"] = True
        self.assertEqual(decision([distant], 70)["action"], "modifier")
        beyond = choice(48.75, 99)
        beyond["preuves"][0]["source"]["gps_extended"] = True
        self.assertEqual(decision([beyond], 70)["action"], "arbitrer")

import unittest

from matching import identite
from matching.tarifs import decide


class TestIdentite(unittest.TestCase):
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

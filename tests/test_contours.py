import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from matching import contours, discoveries, lieux
from tests.test_discoveries import poi


def square(radius):
    return [[-3+x*radius, 48+y*radius] for x,y in [(-1,-1), (1,-1), (1,1), (-1,1), (-1,-1)]]


class TestContours(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "contours.gz"
        with gzip.open(path, "wt", encoding="utf-8") as out:
            for record in ({"date":"2026-12-22"}, ["way:1", "Camping", ["Les Pins"], [[square(.002)]]],
                           ["way:2", "Parking", [], [[square(.001)]]],
                           ["node:3", "Camping", ["Les Genêts", "Les Pins"], []]):
                print(json.dumps(record), file=out)
        self.enterContext(patch.object(contours, "FILE", path))
        self.point = dict(lat=48, lon=-3)
        self.parking = dict(self.point, kind="spot", type="Parking", originId="way:2", id=2, name="Parking")
        self.camp = dict(self.parking, type="Camping", name="Les Pins", id=1, originId="way:1",
                         lat=48.0015, website="https://pins.fr/")
        self.area = dict(self.parking, id=3, type="Parking CC", name="Aire", originId="node:9", lat=48.0004)
        self.card = dict(info=dict(nom="Aire de stationnement", commune="Baud"), docs=[dict(extrait="")], faits=[])

    def test_holes_multipolygons_and_edges(self):
        polygons = [[square(.002), square(.0005)]]
        self.assertGreater(contours.distance(self.point, polygons), 30)
        self.assertEqual(contours.distance(dict(self.point, lat=48.002), polygons), 0)
        self.assertEqual(contours.distance(self.point, polygons+[[square(.0001)]]), 0)
        self.assertEqual(contours.index().nearby(self.point), [(0, "way:1"), (0, "way:2")])

    def test_unique_site_in_contour_but_not_over_200m(self):
        def find(camp, positions):
            return lieux.camping(positions, [self.parking, camp], "Baud",
                                 [("Camping municipal", "Camping", ["http://www.pins.fr"])])
        self.assertTrue(find(self.camp, [self.point]).confirmed)
        self.assertIsNone(find(dict(self.camp, lat=48.0019), [self.point]))
        self.assertIsNone(find(self.camp, [self.point, dict(self.point, lat=47.999)]))
        self.assertIsNone(find(dict(self.camp, website="https://autre.fr"), [self.point]))
        self.assertIsNone(find(dict(self.camp, originId=None), [self.point]))

    def test_camp_never_silently_converts_a_parking(self):
        with patch("matching.identite.archived_fields", return_value=("Les Pins", "Camp de tourisme", ())):
            result = lieux.assess(self.card, [self.point], [self.parking], (0,self.parking), [])
            self.assertFalse(result.confirmed)
            self.assertIn("way:1", result.reason)

    def find_area(self, area, owner=None):
        return lieux.assess(self.card, [self.point], [self.parking,area], (0,self.parking),
                            [dict(type="dump",owner=owner)])

    def test_mixed_parking_requires_shared_contour(self):
        self.card["docs"][0]["extrait"] = "2 places sur parking mixte"
        self.assertEqual(self.find_area(self.area).spot["id"], 3)
        self.assertIsNone(self.find_area(dict(self.area, lon=-2.9988)))
        self.assertIsNone(self.find_area(dict(self.area, archive=True)))

    def test_capacity_stay_and_linked_dump_required(self):
        area = dict(self.area, capacity="18", maxstay="7 days", lat=48.0017)
        self.card["faits"] = [dict(champ=k, documentaire=v) for k,v in
                              [("Capacité totale",18),("Séjour maximal","7 nuits"),("Vidange","Sur place")]]
        self.assertEqual(self.find_area(area,3).spot["id"],3)
        self.assertIsNone(self.find_area(area,4))
        self.assertIsNone(self.find_area(dict(area,maxstay="3 days"),3))
        self.assertIsNone(self.find_area(dict(area,lat=48.0019),3))
        self.card["faits"][-1]["documentaire"] = "Sans vidange"
        self.assertIsNone(self.find_area(area,3))

    def test_old_name_must_belong_to_same_object(self):
        def find(key):
            spot = dict(self.camp, lat=48, originId=key)
            return lieux.camping([self.point], [spot], "Baud", [("Camping Les Genêts","Camping",[])])
        self.assertTrue(find("node:3").confirmed)
        self.assertIsNone(find("way:1"))

    def test_tourism_host_and_category(self):
        area = discoveries.extract(poi("Aire de camping-cars des Pins"),"2026-12-29")
        self.assertEqual(area["spot"], "Parking CC")
        self.assertEqual(area["spot"], area["record"]["fields"]["category"])
        camp = discoveries.extract(poi("Camping Les Pins"),"2026-12-29")
        parking = dict(self.parking, key="parking")
        chosen = discoveries.shortlist(camp, [(0,parking), (167,dict(self.camp,key="pins"))], set())[2]
        self.assertEqual(chosen["id"], 1)
        self.assertTrue(discoveries.shortlist(camp, [(0,parking)], set())[2]["pending"])

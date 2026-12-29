from datetime import date
import unittest

from matching.fiabilite import evaluate


class TestFiabilite(unittest.TestCase):
    def grade(self, tags, texts=(), strong=True):
        point = dict(kind="spot", type="Parking", id=1, score=320)
        docs = [dict(id=i, url="https://www.guingamp-paimpol.com/"+str(i), date="2026-12-01", extrait=t)
                for i,t in enumerate(texts)]
        group = dict(spot=point, strong=strong, services=[], facts=[], docs=docs)
        osm = dict(mode="objet", category="parking", key="node:1", ts="2026-01-01", tags=tags)
        return evaluate(group, {("spot",1):[osm]}, date(2026,12,29))[0]

    def test_absence_et_restrictions(self):
        for tags in ({"amenity":"parking"}, {"access":"private"}, {"motorhome":"no","motorhome:conditional":"yes @ (Sa)"}):
            self.assertEqual(self.grade(tags)["niveau"], "documenter")
        self.assertEqual(self.grade({"motorhome":"no"})["niveau"], "suppression")
        self.assertEqual(self.grade({"motorhome":"no"}, ["Emplacements camping-car"])["niveau"], "contradictoire")

    def test_rapprochement_et_traductions(self):
        text = "Accueil camping-car"
        a = self.grade({}, [text])
        b = self.grade({}, [text, "Camper van pitch"])
        self.assertEqual(a["score"], b["score"])
        self.assertEqual(b["historique"], 320)
        self.assertEqual(b["origines"], 2)
        self.assertEqual(len(b["sources"]), 3)
        self.assertEqual(self.grade({}, [text], False)["detail"]["usage"], 0)

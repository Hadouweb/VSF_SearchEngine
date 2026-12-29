from datetime import date
import unittest

from matching.fiabilite import evaluate
from matching.exploration import find_evidence, territory_excerpt


class TestFiabilite(unittest.TestCase):
    def grade(self, tags, texts=(), strong=True):
        point = dict(kind="spot", type="Parking", id=1, score=320)
        docs = [dict(id=i, url="https://www.guingamp-paimpol.com/"+str(i), date="2026-12-01", extrait=t)
                for i,t in enumerate(texts)]
        group = dict(spot=point, strong=strong, services=[], facts=[], docs=docs)
        osm = dict(mode="objet", category="parking", key="node:1", ts="2026-01-01", tags=tags)
        return evaluate(group, {("spot",1):[osm]}, date(2026,12,29))[0]

    def test_exploration_sanitaires(self):
        for text in ("Sanitaires privatifs avec douche", "Cani-douche près des sanitaires",
                     "Pas de douche dans les sanitaires", "Douche du mobil-home"):
            self.assertIsNone(find_evidence(text, "shower"))
        self.assertIn("douches", find_evidence("Bloc sanitaire avec douches et WC", "shower"))

    def test_guide_multi_communes(self):
        spec = dict(url="guide.pdf", passage="LANLEFF Bourg")
        text = "PLEHEDEL Aire camping-car. LANLEFF Bourg / parking boulodrome 6 places Camping voisin"
        self.assertEqual(territory_excerpt(text,spec,"spot"),"LANLEFF Bourg / parking boulodrome 6 places")
        self.assertIsNone(territory_excerpt("PLEHEDEL Aire camping-car",spec,"spot"))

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

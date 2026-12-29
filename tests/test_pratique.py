from datetime import date
import unittest

from matching import pratique
from matching.tarifs import candidates, decide, evidence


class TestPratique(unittest.TestCase):
    def decision(self, field, current, *values):
        source = dict(type="office", lieu=20, origine="office", extrait="")
        obs = [evidence(field, v, source.copy(), date(2026, 12, 29)) for v in values]
        return decide(field, current, candidates(field, obs), "")

    def test_equivalences(self):
        for field, a, b in [("hours", "24/7", "Ouverture 24/24"), ("maxstay", "1 day", "24 h"),
                            ("height", 2.1, "210 cm"), ("access", "customers", "Réservé aux clients")]:
            self.assertEqual(self.decision(field, a, b)["action"], "conserver")
        self.assertEqual(self.decision("maxstay", None, "1 day", "Une nuit")["action"], "arbitrer")
        self.assertEqual(self.decision("height", None, "2,10 m")["proposition"], "2,1 m")
        self.assertEqual(self.decision("access", None, "private")["action"], "arbitrer")

    def test_season(self):
        for year in (2025, 2027):
            self.assertEqual(self.decision("seasonal", None, f"Du 1 avril {year} au 10 août {year}")["action"], "arbitrer")
        self.assertEqual(self.decision("seasonal", None, "Toute l’année")["action"], "ajouter")

    def test_shared_osm(self):
        obj = dict(mode="objet", key="way:1", version=1, ts="2025-01-01",
                   tags={"opening_hours":"Apr-Oct", "maxstay":"24 hours", "access":"yes", "power_supply:access":"customers"})
        values = list(pratique.osm_values(obj, {"kind":"service","type":"electricity"}, {"originId":"way:1"}))
        self.assertEqual([(k,v) for k,v,_,_ in values], [("access","customers")])
        self.assertEqual({k for k,*_ in pratique.osm_values(obj, {"kind":"spot"}, {})}, {"maxstay","seasonal"})

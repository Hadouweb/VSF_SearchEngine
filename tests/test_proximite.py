import unittest
from datetime import date

from matching import candidates, datatourisme, fiabilite, inventory, proximite, revue, tarifs


class TestProximite(unittest.TestCase):
    def setUp(self):
        self.source = dict(lat=48.7476946, lon=-2.9851428)
        self.spot = dict(id=667913, group=970, kind="spot", type="Parking CC",
                         lat=48.7496711, lon=-2.9838933, distance=0)
        self.other = dict(self.spot, id=142899, type="Parking", name="Keravel",
                          lat=48.74756485, lon=-2.9851454)
        self.info = dict(groupe=970, spot=667913, categorie="Correspondance forte",
                         nom="Aire du 19 mars", commune="Plouézec", source="https://www.guingamp-paimpol.com/",
                         latitude=self.source["lat"], longitude=self.source["lon"])
        self.doc = dict(self.source, id=970, date="2026-12-19", url=self.info["source"], extrait="")
        self.card = dict(info=self.info, docs=[self.doc], faits=[])

    def group(self, *points):
        return revue.build(dict(meta={}, cards=[self.card], events=[], points=points))["groups"][0]

    def tourism(self, group):
        geo = dict(latitude=self.source["lat"], longitude=self.source["lon"])
        item = dict(uuid="12345678", type=["CamperVanArea"], identifier="1", uri="uri",
                    lastUpdate="2026-12-18", hasBeenCreatedBy=dict(legalName="OT"),
                    isLocatedAt=[dict(geo=geo)])
        towns = {"plouezec": [(item, self.info["nom"], self.source, {})]}
        return datatourisme.match(group, ("2026-12-18", towns, {}), tarifs.source_for)

    def test_plouezec(self):
        service = dict(self.spot, kind="service", type="water", owner=667913, id=1)
        g = self.group(self.spot, self.other, service)
        self.assertFalse(g["strong"])
        self.assertFalse(g["services"][0]["linked"])
        self.assertEqual(self.info["categorie"], "Correspondance forte")
        self.assertEqual(g["info"]["categorie"], "Identité incertaine")
        self.assertIn("238,1 m", g["info"]["gps_alert"])
        self.assertIn("14,4 m", g["info"]["gps_alert"])
        self.assertIn("Keravel #142899", g["info"]["gps_alert"])
        self.assertEqual(g["spot"]["id"], 667913)
        self.assertFalse(inventory.references([g]))
        dt = g["datatourisme"] = self.tourism(g)
        self.assertEqual((dt["distance"], dt["etat"]), (0, "piste"))
        self.assertFalse(list(datatourisme.observations(dt, "spot", "spot", self.spot)))
        self.assertEqual(next(fiabilite.web_proofs(g, self.spot))["web"], 0)
        targets = tarifs.analyse_group(g, {}, date(2026, 12, 31), identity=True)["cibles"]
        self.assertFalse(any(d["valeurs"] for t in targets for d in t["decisions"].values()))

    def test_original_osm_is_independent_of_web_identity(self):
        point = dict(self.spot, origin="osm", originId="way:1", pricing="free")
        g = self.group(point, self.other)
        self.assertFalse(g["strong"])
        obj = dict(point, mode="objet", key="way:1", version=1, ts="2026-12-19",
                   category="parking", tags={"fee":"no"})

        def decisions(o):
            objects = {("spot", point["id"]): [o]}
            result = tarifs.analyse_group(g, objects, date(2026, 12, 31), identity=True)
            return result["cibles"][0]["decisions"]

        self.assertEqual(decisions(obj)["pricing"]["action"], "conserver")
        self.assertEqual(decisions(dict(obj, key="way:2"))["pricing"]["action"], "arbitrer")
        self.assertEqual(decisions(dict(obj, lat=48.75))["gps"]["action"], "arbitrer")

    def test_nearby_and_competing_parking(self):
        near = dict(self.spot, **self.source)
        g = self.group(near, self.other)
        self.assertTrue(g["strong"])
        self.assertEqual(self.tourism(g)["etat"], "rapproche")
        self.assertFalse(self.group(dict(near, lat=48.748), self.other)["strong"])
        self.assertFalse(self.group(near, dict(self.other, **self.source))["strong"])
        self.info["categorie"] = "Identité incertaine"
        self.assertFalse(self.group(near)["strong"])

    def test_independent_tourism_distance(self):
        g = self.group(self.spot)
        g["info"] = self.info
        g["strong"] = True
        self.assertEqual(self.tourism(g)["etat"], "piste")

    def test_candidate_with_closer_parking(self):
        src = dict(self.source, title="Parking de Keravel")
        web = dict(src, slug="plouezec", sources=[src])
        target = dict(self.spot, name=src["title"], slug="plouezec", lat=48.748, lon=src["lon"])
        rival = dict(self.other, name="Parking voisin", slug="plouezec")
        self.assertEqual(candidates.compare_spot(web, [target], True)["state"], "known")
        result = candidates.compare_spot(web, [target, rival], True)
        self.assertEqual(result["state"], "review")
        self.assertEqual(result["matches"][0]["id"], rival["id"])

    def test_limits_and_missing_positions(self):
        point = dict(self.spot, **self.source)
        self.assertFalse(self.group(dict(point, lat=None))["strong"])
        self.assertTrue(proximite.check(self.source, dict(point, lat=48.7485)))
        self.assertFalse(proximite.check(self.source, dict(point, lat=48.7485, type="Camping"), [self.other]))
        self.card["docs"].append(dict(self.doc, id=42, lat=48.75))
        self.assertFalse(self.group(point)["strong"])
        self.info["latitude"] = None
        self.assertIsNone(datatourisme.find(self.info, {}))

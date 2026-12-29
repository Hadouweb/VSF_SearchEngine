import json
import unittest

from matching.ia import preview


def fact(label, value, kind="spot", function=None, tag="enrich"):
    return dict(champ=label, documentaire=value, document=11, tag=tag, indirect=[],
                metier={"cible": dict(type=kind, id=None, fonction=function)})


class TestFieldSelection(unittest.TestCase):
    def setUp(self):
        self.point = dict(id=7, type="Parking", pricing="paid", charge="7 EUR",
                          extra={"addr:street": "Rue du Port", "addr:city": "Belz"})
        self.group = dict(info=dict(groupe=8, nom="Parking du port", commune="Belz"),
                          spot=self.point, strong=True, neighbors=[], tags={}, events=[], facts=[],
                          docs=[dict(id=i, lang=lang, date="2026-12-19", extrait="5 places",
                                     url="https://example.org/") for i, lang in [(11,"fr"), (12,"en")]])

    def test_skip_confirmations_and_services(self):
        self.group["facts"] = [fact("Adresse", "Rue du Port"), fact("Eau", "Borne", "service", "water"),
                               fact("Capacité totale", 5, tag="confirm")]
        osm = [dict(key="node:5", ts="2025-01-01", tags=dict(fee="yes", charge="7 €", shower="yes"))]
        self.assertIsNone(preview(self.group, self.point, "spot", "", osm)["requete"])
        self.group["facts"].extend([fact("Capacité totale", 5), fact("Nuitée", "Dès 8,50 €")])
        req = preview(self.group, self.point, "spot", "", osm)["requete"]
        data = json.loads(req["input"].split("\n", 1)[1])
        self.assertEqual(list(data["champs"]), ["capacity", "charge"])
        self.assertEqual([d["id"] for d in data["documents"]], ["D11", "D12"])
        fields = req["text"]["format"]["schema"]["properties"]
        self.assertIn("ajouter", fields["capacity"]["properties"]["action"]["enum"])
        self.assertIn("modifier", fields["charge"]["properties"]["action"]["enum"])
        self.assertNotIn("ajouter", fields["charge"]["properties"]["action"]["enum"])

    def test_stay_limit_belongs_to_spot_even_on_shared_osm_object(self):
        self.point.update(maxstay="6 days", originId="way:5")
        service = dict(id=9, type="water", maxstay="6 days", originId="way:5")
        self.group["services"] = [service]
        osm = [dict(key="way:5", ts="2025-01-01", tags=dict(maxstay="7 days"))]
        self.group["facts"] = [fact("Séjour maximal", "7 jours", "service", "water")]
        self.assertIsNone(preview(self.group, service, "service", "", osm)["requete"])
        service["originId"] = "node:7"
        osm[0]["tags"]["opening_hours"] = "09:00-17:00"
        result = preview(self.group, service, "service", "", osm)
        self.assertEqual(result["champs"], ["hours"])
        self.assertNotIn("maxstay", json.dumps(result["requete"]))
        self.assertIn("maxstay", preview(self.group, self.point, "spot", "", osm)["champs"])

    def test_conflict_and_uncertain_identity(self):
        self.group["facts"] = [fact("Capacité totale", 155), fact("Capacité dans le récit", 200)]
        for strong in [True, False]:
            self.group["strong"] = strong
            req = preview(self.group, self.point, "spot", "", [])["requete"]
            field = req["text"]["format"]["schema"]["properties"]["capacity"]
            self.assertEqual(field["properties"]["action"]["enum"], ["conserver", "verifier"])

import unittest

from matching.discoveries import Nearby, extract, shortlist


def poi(name="Camping des Bruyères",text=""):
    return {"uuid":"fixture", "uri":"local", "identifier":"1", "label":{"@fr":name},
            "type":["CampingAndCaravanning","CamperVanArea"], "hasBeenCreatedBy":{"legalName":"Test"},
            "lastUpdate":"2026-12-29", "hasDescription":[{"description":{"@fr":text}}],
            "isLocatedAt":[{"geo":{"latitude":48,"longitude":-3},"address":[{"addressLocality":"Baud"}]}],
            "isEquippedWith":[{"key":"ElectricalConnections","label":{"@fr":"Branchements électriques"}}]}


class TestDiscoveries(unittest.TestCase):
    def test_usage(self):
        self.assertIsNone(extract(poi("HPA TEST EXTRANET"),"2026-12-29"))
        self.assertIsNone(extract(poi("Aire de pique-nique"),"2026-12-29")["spot"])
        self.assertIsNone(extract(poi(text="Pas de stationnement sur le parking"),"2026-12-29")["spot"])

    def test_doublon_service_et_hote(self):
        p = extract(poi(),"2026-12-29")
        host = dict(kind="spot",name=p["name"],key=p["key"],lat=48,lon=-3,id=17,type="Camping")
        choices = shortlist(p,[(50,host)],set())[0]
        self.assertIsNone(shortlist(p,[(238,host)],set())[2])
        rival = dict(host,id=18,key="autre",type="Parking")
        self.assertEqual(shortlist(p,[(14,rival),(50,host)],set())[2]["id"],18)
        self.assertIsNone(shortlist(p,[(14,rival),(14,host)],set())[2])
        self.assertEqual(list(choices),["electricity"])
        self.assertFalse(shortlist(p,[(50,host)],{(17,"electricity")})[0])
        service = dict(kind="service",type="electricity",key="",id=71,lat=48,lon=-3,name="")
        self.assertFalse(shortlist(p,[(50,host),(499,service)],set())[0])

    def test_ecart_de_position(self):
        p = extract(poi(),"2026-12-29")
        index = Nearby()
        index.add(dict(kind="spot",type="Camping",key=p["key"],lon=-3,lat=48.06))
        self.assertTrue(index.distant_match(p))

    def test_proposition_web(self):
        p = extract(poi(),"2026-12-29")
        web = dict(kind="web",key=p["key"],services={"electricity"},history=False)
        self.assertFalse(shortlist(p,[(20,web)],set())[0])

from datetime import date
import unittest

from matching.datatourisme import find, observations, practical, proof, seasons
from matching.tarifs import candidates, evidence


class TestDatatourisme(unittest.TestCase):
    def test_plage_voisine(self):
        info = dict(commune="Pleubian", nom="Aire de Port Béni", latitude=48.847, longitude=-3.17)
        towns = {"pleubian":[({"uuid":"a"}, "Plage de Port Béni", dict(lat=48.847,lon=-3.17), {})]}
        self.assertEqual(find(info,towns)[0][0],1)
        self.assertIsNone(find(dict(info,nom="Parking de la mairie"),towns))
        dt = dict(etat="piste",services={"toilets":["WC"]},ref="DT-a",url="test",
                  origine="ot",maj="2026-01-01",fields=dict(name="Plage"),producteur="OT",uuid="a")
        point = dict(kind="service",linked=True,type="toilets")
        self.assertFalse(proof(dt,dict(strong=True),point)["fiable"])
        self.assertFalse(list(observations(dt,"service","toilets",point)))

    def test_donnees_du_lieu_separees(self):
        dt = dict(etat="rapproche",services={"water":["Branchement"]},
                  fields=dict(gps="48, -3",website="https://example.fr",maxstay="24 h",pricing="paid"))
        self.assertEqual([r[0] for r in observations(dt,"service","water",dict(linked=True))],["category"])
        self.assertFalse(list(observations(dt,"service","toilets",{})))
        self.assertFalse(list(observations(dt,"service","water",dict(linked=False))))

    def test_origine_unique(self):
        src = dict(type="office",lieu=20,origine="granit-rose")
        docs = [evidence("name","Parking",dict(src,ref=ref),date(2026,12,29)) for ref in ("D1","DT-a")]
        self.assertEqual(candidates("name",docs)[0]["detail"]["confirmation"],0)

    def test_dates_francaises(self):
        periods = [{"validFrom":"2027-03-26T23:00:00Z","validThrough":"2027-10-29T22:00:00Z"}]
        self.assertEqual(seasons(dict(openingHoursSpecification=periods)),["Du 27 mars 2027 au 30 octobre 2027"])

    def test_tarification(self):
        text = "Aire ouverte toute l'année, stationnement payant de 19h à 9h du 15 juin au 30 septembre, gratuit hors saison."
        fields = practical(text,True)
        self.assertEqual(fields,dict(pricing="paid",seasonal="Toute l’année"))
        dt = dict(etat="rapproche",fields=dict(fields,description=text))
        choices = {k:(value,issue) for k,value,_,issue in observations(dt,"spot","spot",{})}
        self.assertTrue(choices["pricing"][1])
        self.assertFalse(choices["seasonal"][1])
        self.assertEqual(practical("Animations gratuites. Prix du vélo 10 €",True),{})
        self.assertEqual(practical("2 places gratuites toute l'année (24h maximum).",True)["maxstay"],"24 h")
        self.assertNotIn("charge",practical("Aire payante de 19h à 9h.",True))

    def test_multiple_periods_are_a_single_calendar(self):
        dates = ["Du 1 mai 2027 au 5 mai 2027", "Du 10 juin 2027 au 31 août 2027"]
        dt = dict(etat="rapproche", fields=dict(seasonal=dates))
        result, = observations(dt,"spot","spot",{})
        self.assertEqual(result[:2],("seasonal"," · ".join(dates)))

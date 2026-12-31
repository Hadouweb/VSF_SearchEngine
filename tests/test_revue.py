import unittest
from unittest.mock import patch
from matching.revue import compare, discovery_index
from matching.faits import interpret, read_value
from scripts.read_local_vsf import query, COMMAND


class ReviewTests(unittest.TestCase):
    def test_indirect_equipment(self):
        services = {8: {"id": 8, "type": "water"}}
        fact = compare({"champ": "Vidange", "statut": "Confirmation", "vsf": "8 · Eau"},
                       {"id": 3}, True, services, set())
        self.assertEqual(fact["tag"], "review")
        result = interpret(fact, {"id": 3}, True, services, True)
        self.assertIsNone(result["cible"]["id"])
        self.assertEqual(result["lectures"][0]["etat_lecture"], "sans_cible")

    def test_field_states(self):
        for point, details, expected in [({}, False, "non_lu"), ({}, True, "vide_verifie_copie"),
                                         ({"charge": "[masqué]"}, True, "masque"),
                                         ({"charge": "7 EUR"}, True, "renseigne")]:
            self.assertEqual(read_value("rate", "Nuitée", point, details).etat_lecture, expected)

    def test_variable_corpus(self):
        def card(n):
            return {"info": {"groupe": n, "spot": None}, "docs": [{"lat": 48, "lon": -3}]}
        for size in (1, 4, 237):
            self.assertIn(f"({size},0,-3.0,48.0)", query([card(i+1) for i in range(size)]))
        for invalid in ([], [card(1), card(1)], [dict(card(1), docs=[])]):
            with self.assertRaises(ValueError):
                query(invalid)

    def test_select_only(self):
        card = {"info":{"groupe":1,"spot":9}, "docs":[{"lat":48,"lon":-3}]}
        sql = query([card])
        self.assertIn("desktop-linux", COMMAND)
        self.assertIn("vsf-carte-local-db-1", COMMAND)
        self.assertIn("vsf_api_test", COMMAND)
        self.assertTrue(sql.strip().startswith("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;"))
        self.assertTrue(sql.strip().endswith("ROLLBACK;"))
        self.assertNotRegex(sql.upper(), r"\b(UPDATE|DELETE|TRUNCATE|INSERT|CREATE|DROP|ALTER|COMMIT|COPY)\b")
        for value in ["NaN","inf","0); DROP TABLE spots; --",100]:
            card["docs"][0]["lat"] = value
            with self.assertRaises(ValueError):
                query([card])

    def test_separate_price_and_capacity(self):
        f = {"champ":"Capacité totale","vsf":"10","documentaire":20,"statut":"Correction possible"}
        self.assertEqual(compare(f,{"capacity":"20"},True,{},set())["tag"],"confirm")
        self.assertEqual(compare(f,{"capacity":"10"},True,{},set())["tag"],"correct")
        self.assertEqual(compare(f,None,False,{},set())["tag"],"review")
        f.update(champ="Stationnement gratuit", statut="Confirmation")
        self.assertNotEqual(compare(f,{"pricing":"paid"},True,{},set())["tag"],"confirm")

    def test_access(self):
        f = {"champ":"Eau","vsf":"Aucun service","statut":"Service candidat"}
        service = {"id":5,"owner":2,"distance":1,"access":"customers","type":"water"}
        s = {5:service}
        self.assertEqual(compare(f,{"id":1},True,s,set())["services"],[])
        self.assertEqual(compare(f,{"id":2},False,s,set())["services"],[])
        self.assertEqual(compare(f,{"id":2},True,s,set())["services"],[5])
        self.assertEqual(compare(f,{"id":2},True,s,set())["tag"],"review")
        service.update(access="public")
        self.assertEqual(compare(f,{"id":1},True,s,set())["tag"],"review")

    def test_retirement_not_deletion(self):
        f = {"champ":"Douche","vsf":"Service 83404 retiré · vérifier","statut":"À contrôler"}
        self.assertEqual(compare(f,None,False,{}, {83404})["tag"],"history")
        self.assertEqual(compare(f,None,False,{}, set())["tag"],"review")

    def test_same_id_different_objects(self):
        data={"groups":[{"info":{"spot":9},"facts":[
            {"tag":"correct","services":[]},{"tag":"near","services":[9]}]}]}
        with patch("matching.revue.read_review",return_value=data):
            found=discovery_index()
        self.assertEqual(found["spot",9],{"correct":1,"near":1})
        self.assertEqual(found["service",9],{"near":1})

import unittest
from unittest.mock import patch
from matching.revue import compare, discovery_index
from scripts.read_local_vsf import query, COMMAND


class ReviewTests(unittest.TestCase):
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

import json
from tests.pg import fixture
import unittest
from contextlib import closing
from unittest.mock import patch

from matching import vsf_reader as vsf
from matching.place_context import get_parent_spots
from matching.service_evidence import service_evidence
from scripts.export_vsf import clean, domain, sanitize, DDL, INDEXES, validate


class ServiceQueries(unittest.TestCase):
    def setUp(self):
        self.db = fixture()
        self.addCleanup(self.db.close)
        self.db.execute("""
        CREATE TABLE spots(id bigint PRIMARY KEY, name text, lat float, lon float);
        CREATE TABLE services(id bigint PRIMARY KEY, service_type text, lat float, lon float, pricing_type text,
            access_type text,owner_spot_id bigint,is_paid int,is_restricted int);
        CREATE TABLE spot_services(spot_id bigint,service_id bigint,distance_m float);
        CREATE TABLE retired_points(kind text,id bigint,keeper bigint);
        INSERT INTO spots VALUES(1,'A',48,0),(2,'B',48,0);
        INSERT INTO services VALUES
            (11,'water',48.1,0,'included','customers',1,1,0),
            (12,'water',48,0,'unknown','customers',2,1,0),
            (13,'dump',48,0,'free','public',NULL,1,1),
            (14,'shower',48,0,'paid','public',1,0,1),
            (15,'water',48,0,'free','public',NULL,0,0),
            (16,'dump',48,0,'unknown','customers',NULL,0,0);
        INSERT INTO spot_services VALUES(1,12,0),(1,13,0),(1,15,0),(1,16,0),(1,13,1);
        INSERT INTO retired_points VALUES('service',21,11),('service',22,NULL);
        """)

    def test_related_and_cache(self):
        rows = {r["id"]:r for r in vsf.services_for_spot(self.db,1)}
        self.assertEqual(set(rows), {11,13,14})
        self.assertEqual(rows[11]["is_paid"],0)
        self.assertEqual(rows[11]["is_restricted"],1)
        self.assertEqual(rows[14]["is_paid"],1)
        self.assertEqual(rows[14]["is_restricted"],0)
        self.assertEqual(rows[13]["relation"],"proximity")

    def test_owner_without_cached_link(self):
        from contextlib import nullcontext
        with patch("matching.place_context.connect",return_value=self.db), patch(
                "matching.place_context.closing",nullcontext):
            self.assertEqual([p["id"] for p in get_parent_spots(11)], [1])
            self.assertEqual([p["id"] for p in get_parent_spots(14)], [1])
            self.assertEqual(get_parent_spots(13), [])
            self.assertEqual(get_parent_spots(16), [])

    def test_evidence(self):
        e = service_evidence(self.db, [(48,0),(48,0)], 1, [21,22,23])
        self.assertEqual({s["id"] for s in e["owned"]}, {11,14})
        self.assertEqual({s["id"] for s in e["nearby_public"]}, {13,15})
        self.assertEqual({s["id"] for s in e["other_or_unassigned"]}, {12,16})
        self.assertEqual(e["previous_decisions"][21]["keeper_id"],11)
        self.assertEqual(e["previous_decisions"][22]["status"],"retired")
        self.assertNotIn(23,e["previous_decisions"])
        self.assertIsNone(vsf.retirement(self.db, "spot", 21))
        self.assertIsNone(e["other_or_unassigned"][0]["is_paid"])


class ServiceTests(unittest.TestCase):
    def test_unknown_price(self):
        for row in ({"is_paid":0},{"is_paid":1,"pricing_type":"unknown"}):
            self.assertIsNone(vsf.normalize_terms(row,"spot")["is_paid"])

    def test_schema(self):
        with closing(fixture()) as db:
            db.execute(DDL+INDEXES)
            validate(db)

    def test_redact(self):
        self.assertEqual(domain("https://a:b@host.fr/x?k=y#details"),"https://host.fr")
        self.assertIsNone(domain("mailto:person@example.org"))
        for value in ("test@example.fr","06 12 34 56 78","+33 (0)1 23 45 67 89","digicode 2468","@compte"):
            self.assertIn("[masqué]",clean(value))
        self.assertEqual(clean("no @ (Mo-Fr)"),"no @ (Mo-Fr)")
        self.assertEqual(clean("3 €/nuit, 4 prises"),"3 €/nuit, 4 prises")
        row = [None]*21 + [{"osm_id": "12345678901", "access":"a@b.fr"}]
        from collections import Counter
        self.assertEqual(json.loads(sanitize("spots",row,Counter())[-1]),
                         {"osm_id":"12345678901","access":"[masqué]"})


if __name__ == "__main__":
    unittest.main()


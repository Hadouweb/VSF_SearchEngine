import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from crawler import exploration, mairies
from crawler.import_urls import traces
from matching import dossiers
from search.indexer import to_index_document
from storage import discovery
from tests.test_inventory import PLACES, point


def inventory():
    rows = []
    for i,slug in enumerate(PLACES,1):
        p = point(slug,i,slug=slug,partial=True,contributions=[],decisions={},groups=[],
                  score=0,niveau="documenter",sources=[],pistes=[])
        rows.append(p)
    rows[-1].update(name="Parking Pierre Loti", type="Parking", lat=48.784329,lon=-3.046314)
    rows.append(dict(rows[-1],kind="service",type="trash",owner=3,name=None))
    return dict(records=rows,communes=dict.fromkeys(PLACES),zone=True,date="2026-12-30T22:00:00Z")


class Dossiers(unittest.TestCase):
    def test_pilot_score_survives_duplicate_capture(self):
        source = dict(url="https://example.fr/aire",sha256="same",checked="2026-12-30")
        for pair in ((source, dict(source, confidence=63)), (dict(source, confidence=63), source)):
            row = dict(proofs=[])
            for page in pair:
                dossiers.add_source(row, page, "hours", "24/7")
            proof, = row["proofs"]
            self.assertEqual(proof["confidence"], 63)

    def test_same_captured_proof_with_day_and_timestamp(self):
        page = dict(url="https://example.fr/aire",sha256="same",checked="2026-12-30")
        stamp = dict(page, checked="2026-12-30T15:56:42+00:00")
        for first,second in ((page,stamp),(stamp,page)):
            row = dict(proofs=[])
            dossiers.add_source(row,first,"pricing","paid","19h à 9h","Tarif saisonnier")
            dossiers.add_source(row,second,"pricing","paid","19h à 9h")
            fact, = row["proofs"]
            self.assertEqual(fact["date"],stamp["checked"])
            self.assertEqual(fact["issue"],"Tarif saisonnier")
            for other in (dict(page,sha256="different"),dict(page,url="https://other.fr/aire"),
                          dict(page,checked="2027-01-01")):
                dossiers.add_source(row,other,"pricing","paid","19h à 9h")
            dossiers.add_source(row,page,"pricing","paid","20h à 9h")
            self.assertEqual(len(row["proofs"]),5)

    @patch.object(discovery, "enabled", return_value=False)
    @patch.object(dossiers, "public_inputs", return_value=({"date":"2026-12-30", "records":[]}, []))
    def test_tourism_nearest_spot_or_tie(self, *_):
        data = inventory()
        p = data["records"][0]
        dt = dict(uuid="gps", fields=dict(name="Aire du port"), position=dict(lat=p["lat"], lon=p["lon"]))
        proposals = dict(records=[dict(dt=dt, proposals={"spot":dict(evidence="Test")})])
        rows = {r["id"]:r for r in dossiers.build(data, proposals)["records"]}
        self.assertTrue(rows["spot-1"]["proofs"])
        self.assertTrue(all(f["indicative"]["score"] > 0 for f in rows["spot-1"]["proofs"]))
        data["records"].append(dict(p, id=12, type="Parking"))
        rows = {r["id"]:r for r in dossiers.build(data, proposals)["records"]}
        self.assertEqual(rows["dt-gps-spot"]["state"], "review")

    def test_no_document_storage(self):
        with tempfile.TemporaryDirectory() as work:
            budget = mairies.Budget(Path(work),exploration.LIMITS)
            info = dict(facts=[dict(field="name",value="Test",status="conflict")],
                        quotes=[dict(text="Parking test")],ocr=True)
            for i, details in enumerate((info,dict(readable=False,facts=[]),None)):
                budget.journal.record("https://example.org/"+str(i), b"entire document", "pdf", details)
            self.assertEqual(list(Path(work).glob("*.gz")),[])
            self.assertEqual(list(Path(work).glob("*.retry")),[])
            self.assertNotIn("entire document",budget.journal.path.read_text())
            self.assertNotIn("quotes",json.dumps(list(traces(budget.journal.data))))
            doc=to_index_document(dict(id=9,title="Nom",content="secret",full_content="secret"))
            self.assertNotIn("secret",json.dumps(doc))

    @patch.object(discovery,"enabled",return_value=False)
    def test_three_towns_and_service_identity(self,_):
        result=dossiers.build(inventory())
        self.assertEqual(result["backend"],"cache")
        records={r["id"]:r for r in result["records"]}
        self.assertEqual(len(records),len(result["records"]))
        self.assertEqual({r["slug"] for r in records.values()},set(PLACES))
        spot=records["spot-3"]
        self.assertIn("19h",str(spot["proofs"]))
        service=records["service-3"]
        self.assertEqual(service["parent"],spot["id"])
        self.assertTrue(any(f["field"]=="category" for f in service["proofs"]))
        self.assertFalse(any(f["field"] in ("maxstay","pricing","seasonal","hours") for f in service["proofs"]))
        self.assertFalse(any(p["state"]=="unmatched" and p["lat"] is None for p in records.values()))
        self.assertFalse(any(f["field"]=="project" for p in records.values() for f in p["proofs"]))

    @patch.object(discovery,"enabled",return_value=False)
    def test_incomplete_review_no_claim_of_creation(self,_):
        data=inventory()
        data["zone"]=False
        self.assertNotIn("unmatched",dossiers.build(data)["counts"])

    @unittest.skipUnless(os.getenv("DISCOVERY_TEST_POSTGIS")=="1","PostGIS local optionnel")
    def test_sql_search_and_distance(self):
        self.assertIn(os.environ["DISCOVERY_PG_HOST"],("localhost","127.0.0.1"))
        discovery.initialize()
        family="test-"+str(uuid4())
        try:
            with discovery.connection() as conn:
                discovery.write(conn,family,[dict(id=k,name="Pléhédel",lat=lat,lon=lon)
                                              for k,(lat,lon) in PLACES.items()])
            self.assertEqual(discovery.find(family,"plehedel",offset=10)["estimatedTotalHits"],3)
            hits=discovery.find(family,"Pléhédel",center=(*PLACES["plehedel"],100))["hits"]
            self.assertEqual([r["id"] for r in hits],["plehedel"])
            self.assertEqual(hits[0]["distance_m"],0)
        finally:
            with discovery.connection() as conn:
                conn.execute("DELETE FROM discovery.items WHERE family=%s",(family,))

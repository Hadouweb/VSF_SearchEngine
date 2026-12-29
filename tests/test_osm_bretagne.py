from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import osmium
from osm_bretagne.build import classify, diffs
from osm_bretagne.extract import osm_keys, SERVER, header, digest
from osm_bretagne.rules import checks, roles
from osm_bretagne.update import update, check_state, ReplicationServer


class OsmTests(unittest.TestCase):
    def test_shared_object(self):
        r=list(roles({"tourism":"caravan_site","amenity":"parking","shower":"yes",
                      "drinking_water":"yes","water_point":"yes","power_supply":"yes"}))
        self.assertEqual(len(r),4)
        self.assertIn(("spot","parking_cc","objet"),r)
        self.assertIn(("service","electricity","indice"),r)
        self.assertIn(("service","water","indice"),r)

    def test_private_service_kept(self):
        t={"access":"customers","amenity":"toilets"}
        role=next(roles(t))
        issues,restrictions,_=checks(t,*role)
        self.assertEqual(classify(*role,[],issues,restrictions,False,[]),"restricted")

    def test_potability(self):
        t={"man_made":"water_tap"}
        self.assertIn("Potabilité inconnue",checks(t,*next(roles(t)))[2])
        t={"amenity":"drinking_water","drinking_water":"no"}
        issues,restrictions,_=checks(t,*next(roles(t)))
        self.assertTrue(issues)
        self.assertIn("Eau non potable",restrictions)

    def test_camping_and_height(self):
        t={"tourism":"camp_site","caravans":"yes","maxheight":"2,50 m"}
        _,restrictions,notes=checks(t,*next(roles(t)))
        self.assertTrue(restrictions)
        self.assertTrue(notes)
        self.assertNotIn("fee",t)

    def test_reference_fallback_and_members(self):
        self.assertEqual(osm_keys({"source_id":"node:4:trash","raw":"{}"}),{"node:4"})
        row={"source_id":"way:7","raw":json.dumps({"osm_type":"way","osm_id":7,"member_osm_ids":["node:7","node:8"]})}
        self.assertEqual(osm_keys(row),{"way:7","node:7","node:8"})

    def test_unknown_and_masked_are_not_changes(self):
        self.assertEqual(diffs({"fee":"no","capacity":"2","maxstay":"2 h"},
                               {"fee":"yes","capacity":2,"maxstay":"[masqué]"}),{"fee":["yes","no"]})

    def test_missing_sequence(self):
        with self.assertRaises(RuntimeError):
            check_state({"sequence":8},None)
        with self.assertRaises(RuntimeError):
            check_state({"sequence":8},SimpleNamespace(sequence=7))

    def test_incremental_file_offline(self):
        with TemporaryDirectory() as work:
            folder=Path(work)
            p=folder/"sample.osm.pbf"
            h=osmium.io.Header()
            h.set("osmosis_replication_sequence_number","7")
            h.set("osmosis_replication_timestamp","2026-12-20T00:00:00Z")
            h.set("osmosis_replication_base_url",SERVER)
            with osmium.SimpleWriter(str(p),header=h) as w:
                w.add_node(osmium.osm.mutable.Node(id=99,version=1,location=(-3,48),tags={"amenity":"parking"}))
            m=header(p)
            m["sha256"]=digest(p)
            (folder/"actif.txt").write_text("lot")
            out=folder/"runs/lot"
            out.mkdir(parents=True)
            (out/"bilan.json").write_text(json.dumps(m))
            block=gzip.compress(b'<osmChange version="0.6"><modify><node id="99" version="2" lat="48" lon="-3"><tag k="amenity" v="parking"/><tag k="fee" v="yes"/></node></modify></osmChange>')
            state=SimpleNamespace(sequence=8,timestamp=datetime(2026,12,21,tzinfo=timezone.utc))
            with patch("osm_bretagne.update.DATA",folder), patch.object(ReplicationServer,"get_state_info",return_value=state), patch.object(ReplicationServer,"get_diff_block",return_value=block) as get, patch("osm_bretagne.update.build_index") as build:
                update()
                get.assert_called_once_with(8)
                build.assert_called_once()
            result=folder/"bretagne-seq-8.osm.pbf"
            self.assertEqual(header(result)["sequence"],8)
            self.assertEqual([x.tags.get("fee") for x in osmium.FileProcessor(str(result))],["yes"])
            self.assertEqual(digest(p),m["sha256"])

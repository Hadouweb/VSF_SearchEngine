"""Spatial contracts of the local explorer, independent of production snapshots."""
from contextlib import closing, nullcontext
import gzip
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from api import map_routes as api


class MapTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE spots(id INTEGER,lat REAL,lon REAL,name TEXT,spot_type TEXT);
            CREATE TABLE services(id INTEGER,lat REAL,lon REAL,name TEXT,service_type TEXT);
            CREATE TABLE items(id INTEGER,lat REAL,lon REAL,name TEXT,key TEXT,category TEXT,
                               kind TEXT,status TEXT,mode TEXT,changed INTEGER);
            CREATE TABLE links(item INTEGER,kind TEXT,vsf_id INTEGER);
            INSERT INTO spots VALUES(2,48.5,-3,'Port','Parking'),(4,48.7,-2,'Sud','Parking');
            INSERT INTO services VALUES(2,48.5,-3,'Fontaine','water');
            INSERT INTO items VALUES(7,48.5,-3,'Port','node:7','parking','spot','diff','objet',1);
            INSERT INTO items VALUES(8,48.5,-3,'Eau','node:8','water','service','candidate','objet',0);
            INSERT INTO links VALUES(7,'spot',2);
        """)
        self.view = (-3.01,48.49,-2.99,48.51,16)
        self.groups = [dict(info=dict(groupe=8,nom="Lieu",commune="Port",spot="",
                                     latitude=48.501, longitude=-3),
                            tags={"spot":1,"enrich":1},docs=[{}],facts=[{}])]
        self.db.execute("PRAGMA query_only=ON")

    def read(self, **filters):
        # The two snapshots share this in-memory fixture for this test only.
        with patch.object(api,"closing",nullcontext), \
             patch.object(api.vsf, "connect", return_value=self.db), \
             patch.object(api.osm, "connect", return_value=nullcontext(self.db)), \
             patch.object(api.osm, "meta", return_value={"date":"2026-12-22"}), \
             patch.object(api, "read_review", return_value={"groups":self.groups, "meta":{"date":"2026-12-21"}}):
            response = api.points(self.view, **filters)
            data = json.loads(gzip.decompress(response.body))
            self.assertEqual(data["errors"], [])
            return data["layers"]

    def test_only_get_routes(self):
        self.assertTrue(api.router.routes)
        for route in api.router.routes:
            self.assertEqual(route.methods, {"GET"})

    def test_extent_and_ids(self):
        rows = self.read()
        self.assertEqual([x["id"] for x in rows["spot"]], [2])
        self.assertEqual([x["id"] for x in rows["service"]], [2])
        self.assertEqual([x["refs"] for x in rows["osm"]], ["spot:2", None])
        self.assertEqual(rows["doc"][0]["spot"], "")
        self.assertEqual(rows["doc"][0]["lat"], 48.501)

    def test_independent_filters(self):
        rows = self.read(status="changed",tag="spot")
        self.assertEqual([x["key"] for x in rows["osm"]], ["node:7"])
        self.assertEqual(rows["doc"][0]["tags"]["enrich"], 1)
        self.assertEqual(self.read(tag="correct")["doc"], [])
        self.assertEqual(len(self.read(status="candidate")["service"]), 1)

    def test_aggregate_is_not_an_identifier(self):
        self.db.execute("PRAGMA query_only=OFF")
        self.db.executemany("INSERT INTO spots VALUES(?,48.5,-3,'Port','Parking')",
                            ((i,) for i in range(10,1210)))
        self.db.execute("PRAGMA query_only=ON")
        self.view = (*self.view[:4],10)
        cells = self.read()["spot"]
        self.assertEqual(sum(c["count"] for c in cells),1201)
        self.assertTrue(all("id" not in c for c in cells))

    def test_reject_invalid_bounds_and_missing_coordinates(self):
        for args in [(0,48,-1,49,10),(-179,-80,179,80,19),(float("nan"),0,1,1,6)]:
            with self.assertRaises(HTTPException):
                api.viewport(*args)
        self.groups[0]["info"]["latitude"] = None
        self.assertEqual(self.read()["doc"], [])

    def test_background_read_only_and_zoom(self):
        with TemporaryDirectory() as work:
            path=Path(work)/"fond.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE info(payload);
                    INSERT INTO info VALUES('{}');
                    CREATE TABLE shapes(id,payload);
                    CREATE TABLE bounds(id,west,east,south,north,first_z,last_z);
                    INSERT INTO shapes VALUES(1,'["city"]'),(2,'["road"]');
                    INSERT INTO bounds VALUES(1,-3,-3,48.5,48.5,6,19),(2,-3,-3,48.5,48.5,6,12);
                """)
            stamp=path.stat().st_mtime_ns
            with patch.object(api,"BACKGROUND",path):
                data=json.loads(gzip.decompress(api.background(self.view).body))
            self.assertEqual(data["shapes"],[["city"]])
            self.assertEqual(path.stat().st_mtime_ns,stamp)

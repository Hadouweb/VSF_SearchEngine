from contextlib import closing
from tests.pg import fixture
import unittest
from unittest.mock import patch

from matching import inventory as c
from matching.territoire import locate, inventory, inside
from tests.test_discoveries import poi

PLACES = {"plehedel": (48.696925, -3.00146), "lanloup": (48.70953, -2.97043),
          "paimpol": (48.77893, -3.06562)}


def point(city="plehedel", ident=1, **fields):
    lat,lon = PLACES[city]
    return {**dict(kind="spot", type="Camping", name="Camping des Bruyères",
                   lat=lat, lon=lon, id=ident), **fields}


def review(rows):
    return dict(meta=dict(date="2026-12-30T10:00:00Z",date_osm="2026-11-10"),
                groups=[], nouveautes_dt=dict(territoire=inventory(rows)))


def osm_db():
    db = fixture()
    db.execute("""CREATE TABLE links(item bigint,kind text,vsf_id bigint);
        CREATE TABLE items(id bigint,key text,mode text,version int,ts text,tags text,category text,lat float,lon float,kind text);
        INSERT INTO items VALUES (1,'way:1','objet',2,'2026-10-25','{"motorhome":"yes","fee":"yes"}',
            'camp_site',48.696925,-3.00146,'spot');
        INSERT INTO items VALUES (2,'way:1','indice',2,'2026-10-25','{"fee":"yes","power_supply":"yes"}',
            'electricity',48.696925,-3.00146,'service');
        INSERT INTO links VALUES (1,'spot',1);
        INSERT INTO links VALUES (2,'service',1);""")
    return closing(db)


def catalog():
    item = poi()
    item["isLocatedAt"][0]["geo"] = dict(zip(("latitude","longitude"), PLACES["plehedel"]))
    p = point()
    return "2026-12-27", {"plehedel":[(item, p["name"], p, {})]}, {"fixture":item}


class CoverageTests(unittest.TestCase):
    def test_borders(self):
        for slug in PLACES:
            self.assertEqual(locate(point(slug)), slug)
        self.assertIsNone(locate(dict(lat=48.74,lon=-3)))
        self.assertIsNone(locate(dict(lat=48.679,lon=-2.975)))
        self.assertFalse(inside(2,2,[(0,0),(1,0),(1,1),(0,1)]))

    def test_same_id_different_objects(self):
        spot = point(ident=9)
        service = point(ident=9, kind="service", type="water", linked=False)
        group = dict(strong=True, spot=spot, services=[service], facts=[])
        refs = c.references([group])
        self.assertEqual(refs["spot", 9], [group])
        self.assertNotIn(("service", 9), refs)
        service["linked"] = True
        self.assertEqual(set(c.references([group])), {("spot", 9), ("service", 9)})

    def test_dedup(self):
        p = point()
        data = review([p,p,point("lanloup",2),point("paimpol",3),point("paimpol",4,lat=49)])
        data["groups"] = [dict(spot=None,neighbors=[dict(p,charge="7 €")],services=[])]*2
        items = c.points(data)
        self.assertEqual(len(items),3)
        self.assertFalse(items["spot",1]["partial"])
        self.assertNotIn("charge",data["nouveautes_dt"]["territoire"][0])

    @patch.object(c, "web_index", return_value={})
    @patch.object(c.dt, "latest", side_effect=catalog)
    @patch.object(c, "connect", side_effect=osm_db)
    def test_scope_and_sources(self,*_):
        rows = [point(osm="way:1"),point(kind="service",type="electricity",owner=1,name=None),
                point("lanloup",2,kind="service",type="water",name=None),
                point("paimpol",3,kind="spot",name=None)]
        result = c.build(review(rows))
        spot, service, water, other = result["records"]
        self.assertEqual({s["channel"] for s in spot["sources"]},{"osm","dt"})
        self.assertEqual(spot["decisions"]["pricing"]["action"],"arbitrer")
        self.assertNotIn("pricing",service["decisions"])
        self.assertNotIn("maxstay",service["decisions"])
        self.assertEqual(len(service["sources"]),2)
        for row in [water,other]:
            self.assertEqual(row["niveau"],"documenter")
            self.assertEqual(row["sources"],[])
        self.assertTrue(result["zone"])

    def test_document(self):
        p = point()
        doc = dict(title=p["name"],url="https://www.guingamp-paimpol.com/fiche",
                   coordinates=[dict(latitude=p["lat"],longitude=p["lon"])])
        with patch.object(c, "iter_documents", return_value=[dict(doc, id=1)]):
            index = c.web_index()
        p["slug"]="plehedel"
        self.assertTrue(next(c.web_matches(p,index))[1])
        self.assertFalse(next(c.web_matches(dict(p,kind="service"),index))[1])
        self.assertTrue(next(c.web_matches(dict(p,name="Parking"),index))[1])
        self.assertFalse(next(c.web_matches(dict(p,lat=p["lat"]+.0002),index,[point(ident=2)]))[1])
        self.assertFalse(list(c.web_matches(dict(p,lat=49),index)))
        parking = dict(p, type="Parking", name="Parking", id=2)
        camp = dict(p, lat=p["lat"]+.0014, website="https://bruyeres.fr")
        with patch.object(c.identite, "archived_fields", return_value=(p["name"], "Terrain de camping", [camp["website"]])):
            self.assertFalse(list(c.web_matches(parking, index, [parking, camp])))

    @patch.object(c, "web_index", return_value={})
    @patch.object(c.dt, "latest", return_value=(None,{},{}))
    @patch.object(c, "connect", side_effect=osm_db)
    def test_reference(self,*_):
        rows = [point(),point(kind="service",type="water",ident=5,owner=1,name="")]
        data = review(rows)
        doc = dict(id=45, url="https://www.guingamp-paimpol.com/fiche",date="2026-10-25",
                   extrait="Emplacements camping-car",lat=rows[0]["lat"],lon=rows[0]["lon"])
        data["groups"] = [dict(info=dict(groupe=11,commune="Pléhédel"),spot=rows[0],strong=True,
             neighbors=[],services=[dict(rows[1],linked=True)],docs=[doc],facts=[])]
        spot, service = c.build(data)["records"]
        self.assertEqual(spot["groups"],[11])
        self.assertEqual({s["channel"] for s in spot["sources"]},{"web","osm"})
        self.assertFalse(service["sources"])
        self.assertFalse(service["decisions"])

    def test_refresh(self):
        from matching.discoveries import discover
        with patch("matching.discoveries.location_index", return_value=(None,set())), patch.object(
                c.dt,"latest",return_value=("2026-12-30",{},{})):
            result = discover({"meta":{"date":"2026-12-30","source":"production"},
                               "points":[point(),point(lat=47)]},[])
        self.assertEqual(len(result["territoire"]),1)
        self.assertEqual(result["records"],[])

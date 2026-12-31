import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout

from crawler.communes import local, sitemap
from matching import communal_status as status, pilot_urls
from tests.test_inventory import point, review


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.data = review([point(), point(), point(kind="service",type="water"),
                            point("lanloup",2),point("paimpol",3,kind="service",type="dump")])
        self.data["meta"].update(read_only="on",source="production")

    def test_summary(self):
        report = status.current(self.data)
        self.assertTrue(report["zone"])
        self.assertEqual(report["communes"],{
            "plehedel":{"spot":1,"service":1},"lanloup":{"spot":1,"service":0},"paimpol":{"spot":0,"service":1}})
        self.assertNotIn("name",json.dumps(report))
        self.assertNotIn("Camping",str(list(status.lines(report))))

    @patch("matching.inventory.osm_sources", side_effect=lambda items: {k: [] for k in items})
    @patch("matching.inventory.web_index", return_value={})
    def test_command(self, *_):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/"review.json"
            target.write_text(json.dumps(self.data))
            output = io.StringIO()
            with patch.object(status,"Path",return_value=target),redirect_stdout(output):
                status.main()
            self.assertIn("Paimpol · spots=0 · services=1",output.getvalue())

    def test_partial(self):
        del self.data["nouveautes_dt"]["territoire"]
        self.assertIn("PARTIEL",next(status.lines(status.current(self.data))))
        self.data["meta"]["read_only"]="off"
        with self.assertRaises(ValueError):
            status.current(self.data)


class UrlTests(unittest.TestCase):
    def test_same_commune_and_scope(self):
        pages = [dict(title="Aire de l’étang",slug="plehedel",lat=48.691784,lon=-3.007119,
                      url="https://plehedel.fr/etang/")]
        p = dict(slug="plehedel",name=None,lat=48.69179,lon=-3.00711,kind="spot")
        match = pilot_urls.matches(p,pages)[0]
        self.assertFalse(match["name_match"])
        self.assertLess(match["distance"],5)
        for diff in (dict(kind="service"),dict(slug="lanloup"),dict(lat=48.702,name="Étang")):
            self.assertFalse(pilot_urls.matches(dict(p,**diff),pages))

    def test_known_pages(self):
        url = "https://plehedel.fr/vie-pratique/"
        known = {pilot_urls.identity("http://www.plehedel.fr/vie-pratique?utm_campaign=x")}
        self.assertEqual(pilot_urls.identity(url),next(iter(known)))
        pages = pilot_urls.catalog(known)["pages"]
        self.assertNotIn(url,[p["url"] for p in pages])
        self.assertEqual({p["slug"] for p in pages},{"plehedel","lanloup","paimpol"})

    def test_sitemap(self):
        path = "/fr/fiche/aires/parking-du-bourg-lanloup_TFO123/"
        base = "https://www.cotesdarmor.com"
        urls=[base+path,base+path.replace("lanloup","plouha"),"https://other.invalid"+path]
        xml = "<urlset>"+"".join("<url><loc>"+u+"</loc></url>" for u in urls)+"</urlset>"
        self.assertEqual(list(sitemap(xml.encode())),[(urls[0],"lanloup")])
        self.assertFalse(local("https://www.cotesdarmor.com@other.invalid/","www.cotesdarmor.com"))
        self.assertFalse(local("http://www.cotesdarmor.com/","www.cotesdarmor.com"))

from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from api import vsf_routes as api
from crawler import depart_zero as crawl, bilan_zero as report
from matching import depart_zero as compare
from tests.test_couverture import point, review


def responses(self, url, robots=False):
    if robots:
        data = b"User-agent: *\nAllow: /"
    elif crawl.PLAN.search(url):
        data = f"""<urlset><url><loc>{self.base}/camping-plehedel_TFO1/</loc></url>
          <url><loc>https://autre.fr/camping-plehedel/</loc></url>
          <url><loc>{self.base}/camping-plehedel_TFO1/</loc></url></urlset>""".encode()
    elif "TFO1" in url:
        data = """<html><meta charset="utf-8"><main><h1>Camping des Bruyères</h1>
        <span data-gl="48.696925,-3.00146"></span>Prestations Borne eau WC Sans douche
        Poubelle/container Tarifs Borne électricité. Texte de test confidentiel.</main></html>""".encode()
    elif self.host == "www.ville-paimpol.fr":
        data = """<main>Parkings gratuits : Gare : 32 places ; Foire : 80 places</main>""".encode()
    else:
        data = b"<html>Rien ici</html>"
    with self.budget.reserve(self.host, 1000) as receipt:
        receipt["size"] = len(data)
    return url, data


def sample():
    rows = [point(), point(kind="service", type="water", owner=1), point("paimpol",2), point("lanloup",3)]
    result = review(rows)
    result["meta"].update(read_only="on", source="production")
    return result


class ZeroTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp, patch.object(crawl.ex, "ROOT", Path(tmp)/"pilot"), \
                patch.object(crawl.ex, "OUTPUT", Path(tmp)/"absent"), patch.object(crawl.m, "PLACES", None), \
                patch("crawler.qualification.public_opener"), patch.object(crawl.Reader, "get", responses), \
                redirect_stdout(io.StringIO()), patch("matching.couverture.points", side_effect=AssertionError):
            f = crawl.ex.ROOT/"isolated.json"
            crawl.collect(1, f)
            cls.raw = json.loads(f.read_bytes())
            cls.web = report.freeze(cls.raw, f.stat().st_size)

    def test_from_scratch(self):
        t = self.web["total"]
        self.assertEqual(len(self.web["sites"]), 10)
        self.assertEqual((t["requests"],t["discovered"],t["maps"],t["documents"]), (23,3,3,10))
        self.assertEqual((t["spots"],t["services"],t["unlocated"]), (1,3,2))
        self.assertEqual((t["duplicates"],t["serviceDuplicates"]), (2,6))
        self.assertNotIn("confidentiel",json.dumps(self.web))
        self.assertNotIn("autre.fr",json.dumps(self.raw))
        self.assertNotIn("journal",self.web)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/"existing"
            f.touch()
            with self.assertRaises(FileExistsError):
                crawl.collect(1, f)

    def test_untrusted_or_changed_source(self):
        for change in (dict(url="https://other.invalid/"), dict(sha256="b"*64), dict(slug="absent"), dict(services={"water":"privé"})):
            raw = deepcopy(self.raw)
            raw["leads"][0].update(change)
            with self.assertRaises(ValueError):
                report.freeze(raw, 123)

    def test_grouping(self):
        a = dict(origin="fiche", slug="plehedel", title="Camping des Bruyères", **point())
        b = dict(a, title="Aire de stationnement des Bruyeres", lat=a["lat"]+0.002)
        self.assertTrue(report.same(a,b))
        self.assertFalse(report.same(a,dict(b,slug="paimpol")))
        self.assertFalse(report.same(a,dict(b,title="Aire du pont")))
        group = [dict(a,url="a"), dict(b,url="b"), dict(a,lat=a["lat"]+0.004,url="c")]
        self.assertEqual(len(report.clusters(group)),2)

    def compare(self, rows, zone=True, web=None):
        items = [dict(p, slug="plehedel") for p in rows]
        return compare.compare(web or self.web,items,sample()["meta"]["date"],zone)

    def test_independent_comparison(self):
        s = point(kind="service", type="water", owner=1)
        data = self.compare([point(),s,s])
        self.assertNotIn("comparison",self.web["records"][0])
        self.assertEqual(data["stats"]["spot"]["known"],1)
        self.assertEqual(data["stats"]["service"],dict(total=3,known=1,unmatched=1,review=1))
        self.assertEqual(data["towns"]["paimpol"]["unlocated"],2)
        self.assertEqual(data["towns"]["paimpol"]["spot"]["total"],0)
        self.assertEqual(self.compare([point(),dict(s,owner=None)])["stats"]["service"]["known"],0)
        self.assertEqual(self.compare([point(),s],False)["stats"]["service"]["unmatched"],0)
        self.assertEqual(self.compare([])["stats"]["spot"]["review"],1)
        self.assertEqual(self.compare([point(lat=48.68,name="Port")])["stats"]["spot"]["unmatched"],1)

    def test_doubtful_identity(self):
        for rows in ([point(name="Aire de Pléhédel")], [point(type="Parking")], [point(),point(ident=2)],
                     [point(lat=48.68)], [point(),point(ident=2,lat=48.68)]):
            self.assertEqual(self.compare(rows)["stats"]["spot"]["review"],1)
        web = deepcopy(self.web)
        web["records"].append(deepcopy(next(r for r in web["records"] if "lat" in r)))
        self.assertEqual(self.compare([point()],web=web)["stats"]["spot"]["review"],2)

    def test_production_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", DISCOVERY_READONLY="1"):
            web,cache = Path(tmp)/"web.json", Path(tmp)/"review.json"
            web.write_text(json.dumps(self.web))
            prod = sample()
            cache.write_text(json.dumps(prod))
            with patch.object(compare, "WEB", web), patch.object(api,"Path",return_value=cache):
                api._depart.cache_clear()
                api.prepare_depart()
                self.assertEqual(api._depart.cache_info().currsize,1)
                result = api.local_review("depart")
                self.assertEqual(json.loads(result.body)["stats"]["service"]["known"],1)
                self.assertEqual(result.headers["cache-control"],"no-store")
                text = api.local_review("depart.txt").body.decode()
                self.assertIn("retrouvés=1",text)
                self.assertNotIn("Bruyères",text)
                self.assertNotIn("https:",text)
                prod["meta"]["source"] = "local"
                tmpfile = cache.with_suffix(".tmp")
                tmpfile.write_text(json.dumps(prod))
                tmpfile.replace(cache)
                with self.assertRaises(HTTPException) as e:
                    api.local_review("depart")
                self.assertEqual(e.exception.status_code,503)
        with patch.dict("os.environ", DISCOVERY_READONLY="0"):
            with self.assertRaises(HTTPException):
                api.local_review("depart.txt")

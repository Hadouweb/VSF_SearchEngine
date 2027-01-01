import copy
from datetime import date
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from crawler import exploration as ex, qualification as q, observations
from matching import apports, pilot_urls, tarifs, inventory
from tests.test_inventory import point,review,catalog,osm_db


def directory():
    return dict(host="test-pilote.fr",state="pending",via=["www.lanloup.bzh"],origins=[],towns=[])


def result(**fields):
    page=dict(url="https://test-pilote.fr/parking",title="Parking",towns=["lanloup"],length=450,topic=True,dated=False)
    page.update(fields)
    return dict(host="test-pilote.fr",pages=[page],errors=[])


class QualificationTests(TestCase):
    def test_thresholds(self):
        for state,fields in (("active",{}),("pending",dict(topic=False)),("pending",dict(towns=[])),
                             ("pending",dict(url="https://example.com/")),("pending",dict(length=20))):
            row=directory()
            q.decide(row,result(**fields))
            self.assertEqual(row["state"],state)
            if state=="active":
                self.assertEqual(row["qualification"]["score"],75)
        row=directory()
        r=result(title="Pilote",dated=True)
        q.decide(row,r)
        self.assertEqual(row["qualification"]["score"],100)
        r["errors"]=["HTTP 403"]
        q.decide(row,r)
        self.assertEqual(row["state"],"pending")

    def test_insufficient_evidence_and_exclusion(self):
        row=directory()
        r=result(topic=False,towns=[])
        q.decide(row,r)
        self.assertEqual(row["state"],"pending")
        r["pages"].append(dict(r["pages"][0],url="https://test-pilote.fr/"))
        q.decide(row,r)
        self.assertEqual(row["state"],"excluded")
        with self.assertRaises(ex.Skip):
            q.public_opener("www.facebook.com")

    def test_all_relevant_home_links_and_scope(self):
        calls=[]
        def get(c,url):
            calls.append(url)
            return url,(''.join(f'<a href="/parking-{i}">Parking</a>' for i in range(10))+
                        '<a href="https://autre.fr/parking">Parking</a>').encode()
        with patch.object(ex.Client,"get",get),patch.object(ex.Client,"robots"),patch.object(q,"public_opener"):
            data=q.sample(directory(),None)
        self.assertEqual(len(data["pages"]),11)
        self.assertEqual(len(set(calls)),11)
        self.assertTrue(all(u.startswith("https://test-pilote.fr/") for u in calls))

    def test_collect_only_authorized_path(self):
        row=directory()
        q.decide(row,result())
        with tempfile.TemporaryDirectory() as t,patch.object(ex.Client,"robots"),patch.object(q,"public_opener"), \
                patch.object(ex.Client,"get",return_value=(result()["pages"][0]["url"],b"<h1>Parking Lanloup</h1>")) as get:
            found=list(q.collect(row,ex.Budget(Path(t))))
        self.assertEqual([x["slug"] for x in found],["lanloup"])
        get.assert_called_once_with("https://test-pilote.fr/parking")


class ImpactTests(TestCase):
    def setUp(self):
        self.pages=pilot_urls.catalog(set())["pages"]
        self.bourg=point("lanloup",7,name="Parking du Bourg",type="Parking",lat=48.713779,lon=-2.96405)
        self.etang=point("plehedel",8,name="Aire de l’étang",lat=48.691784,lon=-3.007119)
        self.loti=point("paimpol",9,name="Parking Pierre Loti",lat=48.784328,lon=-3.046314)
        self.service=point("plehedel",7,kind="service",type="water",name=None,owner=8,lat=48.691784,lon=-3.007119)

    def test_real_archives_fixture(self):
        records=[self.bourg,self.etang,self.loti,self.service]
        items=inventory.points(review(records))
        matched=apports.assign(items,self.pages)
        self.assertEqual(set(items),set(matched))
        self.assertEqual({f["service"] for _,f in matched["service",7]},{"water"})
        self.assertTrue(all(not f.get("service") for _,f in matched["spot",8]))
        with patch.object(inventory,"connect",side_effect=osm_db),patch.object(inventory.dt,"latest",side_effect=catalog), \
                patch.object(inventory,"web_index",return_value={}):
            sample=review(records)
            before=copy.deepcopy(sample)
            report=inventory.build(sample)
            self.assertEqual(sample,before)
            public=pilot_urls.PAGES.read_bytes()
            tested=apports.counts(report["records"])
            self.assertEqual(tested["files"],4)
            self.assertEqual(tested["services"],1)
            self.assertEqual(tested["new"],0)
            self.assertEqual(public,pilot_urls.PAGES.read_bytes())
            sizes = {p["sha256"]: p.get("packed", 0) for p in self.pages if p.get("sha256")}
            self.assertGreater(sum(sizes.values()), 0)
            self.assertNotIn("contributions",json.loads(public))

    def test_identity_required(self):
        for other in (dict(self.bourg,name="Parking du Port"),dict(self.bourg,lat=48.7141)):
            self.assertIn(("spot",7),apports.assign(inventory.points(review([other])),self.pages))
        for other in (dict(self.bourg,id=10),dict(self.bourg,lat=48.715)):
            points=[self.bourg,other] if other["id"]==10 else [other]
            self.assertFalse(apports.assign(inventory.points(review(points)),self.pages))
        items=inventory.points(review([self.etang,self.service,dict(self.service,id=10)]))
        self.assertNotIn(("service",7),apports.assign(items,self.pages))

    def test_year_and_rate(self):
        rate=next((p,f) for p in self.pages for f in p["facts"] if f["field"]=="charge")
        obs=list(apports.evidence([rate],date(2026,12,30)))
        self.assertIn("2027",obs[0]["reserve"])
        rate=next((p,f) for p in self.pages for f in p["facts"] if f["field"]=="rate")
        obs=list(apports.evidence([rate],date(2026,12,30)))
        self.assertEqual({o["champ"] for o in obs},{"pricing","charge"})

    def test_price_and_season_carry_over_from_pilot_but_not_hours(self):
        page = dict(url="https://www.guingamp-paimpol.com/aire",checked="2026-12-19",sha256="test")
        for field,value in (("seasonal","Toute l’année"),("seasonal","Du 1 mai 2026 au 30 juin 2026"),
                            ("charge","10 EUR / nuit"),("pricing","paid"),("hours","24/7")):
            fact = dict(field=field,value=value,year="2026",excerpt=value)
            proof, = apports.evidence([(page,fact)],date(2027,1,1))
            choice, = tarifs.candidates(field,[proof])
            self.assertEqual(bool(choice["preuves"][0]["reserve"]),field=="hours")
            if field!="hours":
                self.assertEqual(choice["preuves"][0]["source"]["reconduction"],"2027")

    def test_new_confirmation_conflict_and_partial(self):
        hit=next((p,f) for p in self.pages for f in p["facts"] if f["value"]=="free")
        obs=list(apports.evidence([hit],date(2026,12,30)))
        for current,expected in [(None,"new"),("free","confirmed"),("paid","conflict")]:
            decisions=tarifs.evaluate(dict(pricing=current),obs)
            found=list(apports.results(decisions,False))
            self.assertEqual(found[0]["status"],expected)
            self.assertEqual(list(apports.results(decisions,True))[0]["status"],"review")
            data=apports.counts([dict(kind="spot",id=3,contributions=found*2)])
            self.assertEqual((data["files"],data[expected]),(1,1))

    def test_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            digest=ex.Budget(root).store(b"<h1>Test</h1>","html")
            (root/(digest+".html.gz")).rename(root/("0"*64+".html.gz"))
            with self.assertRaises(ValueError):
                observations.enrich([dict(sha256="0"*64,kind="html")],root)
            with self.assertRaises(ValueError):
                observations.enrich([dict(sha256="../bad",kind="html")],root)


class CollecteTests(TestCase):
    def test_auto_on_manual_launch_only(self):
        self.enterContext(patch("crawler.import_urls.after_collect"))
        with tempfile.TemporaryDirectory() as tmp,patch.object(ex,"visit",return_value=(
                dict(pending=0,visited=0,ignored=0,errors=0,duplicates=0,dropped=0,depth=0,stop="Indisponible"),{})), \
                patch.object(q,"sample",return_value=result()) as sample,patch("builtins.print"):
            root=Path(tmp)
            out=root/"bilan.json"
            ex.write(root/"budget.json",ex.Budget(root).data)
            ex.write(out,dict(date="2026-01-01",pages=[],exploration=dict(day=ex.today(),archives={},
                          directory=dict(records=[directory()]))))
            report=ex.run(root,out,minutes=1,qualify=True)
            sample.assert_called_once()
            self.assertTrue((root/"samples.json").is_file())
            self.assertEqual(report["exploration"]["qualification"]["requests"],0)

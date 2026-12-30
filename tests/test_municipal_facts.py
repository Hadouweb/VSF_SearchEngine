from datetime import date
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from crawler import mairies as m, observations
from crawler.municipal_facts import observations as extract
from matching import apports, couverture, pilot_urls, tarifs, communal_status
from tests.test_couverture import point,review,catalog,osm_db

HOST="www.ville-paimpol.fr"
BASE="https://"+HOST+"/"
TODAY=date(2026,12,30)


class MunicipalFacts(TestCase):
    def test_existing_rules_html_pdf_and_no_ambiguous_stay(self):
        message="Parking Pierre Loti : durée maximale de stationnement de 36 heures."
        html,_=m.analyse(BASE+"info/",("<main>"+message+"</main>").encode(),None)
        with patch.object(m,"pdf_text",return_value="Sommaire\f"+message):
            pdf,_=m.analyse(BASE+"infos.pdf",b"",None)
        self.assertEqual(pdf["facts"],[dict(html["facts"][0],page=2)])
        self.assertEqual(pdf["facts"][0]["value"],"36 heures")
        for text in ("Parking Pierre Loti ou Chateaubriand : stationnement gratuit.",
                     "Le stationnement gratuit est un projet à Pierre Loti.",
                     "Parking sans nom. Stationnement gratuit. Rue Pierre Loti."):
            self.assertFalse(extract(BASE,[text],False,m.PLACES[HOST]))

    def test_scan_not_treated_as_certain_and_temporary_not_assigned(self):
        text="Parking Pierre Loti : stationnement gratuit."
        for path,ocr in (("avis.pdf",True),("temporaire.pdf",False)):
            facts=extract(BASE+path,[text],ocr,m.PLACES[HOST])
            self.assertTrue(facts[0]["issue"])
            if not ocr:
                self.assertTrue(facts[0]["contextOnly"])

    def test_multiple_parking_scopes_and_dedup(self):
        url=BASE+"pratique/"
        facts=extract(url,["4 parkings gratuits : – Gare : 101 places – Champ de foire : 42 places"],False)
        page=dict(municipal=True,url=url,facts=facts,slug="paimpol",checked="2026-12-30",sha256="b"*64)
        points=[point("paimpol",i,slug="paimpol",type="Parking",name=name) for i,name in enumerate(
            ("Parking de la Gare","Parking du Champ de foire","Camping de la gare"),1)]
        items={(p["kind"],p["id"]):p for p in points}
        pairs=apports.assign(items,[page])
        self.assertEqual(set(pairs),{("spot",1),("spot",2)})
        self.assertEqual([f["value"] for _,f in pairs["spot",2]],["42","free"])
        items["spot",4]=dict(points[0],id=4)
        self.assertNotIn(("spot",1),apports.assign(items,[page]))
        for old,state in ((None,"new"),("free","confirmed"),("paid","conflict")):
            proof=list(apports.evidence(pairs["spot",2],TODAY))
            decisions=tarifs.evaluate(dict(pricing=old),proof)
            record=dict(kind="spot",slug="paimpol",id=2,contributions=list(apports.results(decisions,False))*2)
            result=communal_status.breakdown([record],municipal=True)["paimpol"]["spot"]
            self.assertEqual((result["dossiers"][state],result[state]),(1,1))
            self.assertTrue(all(f["status"]=="review" for f in apports.results(decisions,True)))

    def test_only_municipal_new_additions(self):
        row=dict(kind="spot",slug="paimpol",id=55,contributions=[
            dict(status="new",field="pricing",municipal=True,previousMunicipal=True),
            dict(status="confirmed",field="category",municipal=False)])
        d=communal_status.breakdown([row],municipal=True)["paimpol"]["spot"]["dossiers"]
        self.assertEqual((d["previous"],d["new"],d["confirmed"]),(1,0,0))

    def test_distance_owner_and_absence_of_confirmation_for_project(self):
        rows=[point("plehedel",1,name="Aire de l’étang",type="Parking CC",lat=48.6917821,lon=-3.0071188),
              point("plehedel",2,kind="service",type="water",name=None,owner=1,lat=48.69178,lon=-3.00712),
              point("lanloup",3,name="Parking du Bourg",type="Parking")]
        sample=review(rows)
        with patch.object(couverture,"connect",side_effect=osm_db),patch.object(couverture.dt,"latest",side_effect=catalog),patch.object(couverture,"web_index",return_value={}):
            stats=couverture.build(sample)["stats"]["municipal"]
        self.assertEqual(stats["plehedel"]["service"]["dossiers"]["confirmed"],1)
        self.assertEqual(stats["lanloup"]["spot"]["files"],0)

    def test_no_network_and_tampered_archive(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(m.Client,"get",side_effect=AssertionError):
            root=Path(folder)
            out=root/"public.json"
            b=m.Budget(root,m.ex.LIMITS)
            m.ex.write(b.path,b.data)
            x=dict(session=dict(mode="mairies"),sites={},municipal=dict(sites={}))
            for h,slug in m.TOWNS.items():
                url="https://"+h+"/"
                digest=b.store(b"<main>Parking</main>","html")
                m.ex.write(root/("mairie-"+slug+".json"),dict(cycle=1,complete=True,entries={
                    url:dict(cycle=1,final=url,checked="2026-12-25",kind="html",sha256=digest)}))
                x["municipal"]["sites"][h]=dict(cycle=1,read=1)
            m.ex.write(out,dict(pages=[],exploration=x))
            data=m.reprocess(root,out)
            self.assertEqual(len(data["pages"]),3)
            self.assertTrue(all(s["extraction"]["processed"]==1 for s in data["exploration"]["sites"].values()))
            before=out.read_bytes()
            (root/(digest+".html.gz")).write_bytes(m.gzip.compress(b"other"))
            with self.assertRaisesRegex(m.ex.Stop,"Empreinte"):
                m.reprocess(root,out)
            self.assertEqual(out.read_bytes(),before)

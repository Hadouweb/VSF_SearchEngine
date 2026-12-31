from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from crawler import exploration as ex, mairies as m
from matching import pilot_urls

HOST="plehedel.fr"
BASE="https://"+HOST+"/"


class Municipal(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("crawler.import_urls.after_collect"))
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.budget=m.Budget(self.root,dict(ex.LIMITS))
        self.town=m.Town(HOST,self.budget,{})
        self.town.client.delay=0

    def test_liens(self):
        for href in ("//autre.fr/","https://plehedel.fr.autre.fr/","/agenda/2026/","/wp-login.php",
                     "/wp-content/themes/style.css","/?s=parking","/photo.jpg","/foo/../wp-admin/",
                     "/calendrier/2025/","/x/%2e%2e/wp-admin/","/agenda/?date=2026","mailto:test@example.org"):
            self.assertIsNone(m.canonical(BASE,href,HOST),href)
        self.assertEqual(m.canonical(BASE,"/autre/?utm_source=test#titre",HOST),BASE+"autre/")
        self.assertEqual(m.canonical(BASE,"/wp-content/uploads/test.pdf",HOST),BASE+"wp-content/uploads/test.pdf")

    def test_robots_redirection_et_etag(self):
        c=self.town.client
        c.rules.parse(["User-agent: *","Disallow: /prive/"])
        calls=[]
        def reply(req,timeout):
            calls.append(req)
            if req.full_url==BASE:
                raise HTTPError(BASE,302,"",{"Location":"/wp-admin/"},None)
            if req.has_header("If-none-match"):
                raise HTTPError(req.full_url,304,"",{},None)
            f=BytesIO(b"<h1>Autre</h1><p>Parking</p>")
            f.status,f.headers=200,{"ETag":'"doc"'}
            return f
        c.open=reply
        for url in (BASE,BASE+"prive/"):
            with self.assertRaises(ex.Skip):
                c.get(url)
        self.assertEqual(len(calls),1)
        url=BASE+"public/"
        entry=dict(plan=False,rank=3)
        self.town.read(url,entry)
        with patch.object(m,"analyse",side_effect=AssertionError):
            self.town.read(url,entry)
        self.assertEqual(calls[-1].get_header("If-none-match"),'"doc"')
        self.assertEqual(entry["topics"],["Stationnement"])
        self.assertEqual(self.town.stats["unchanged"],1)

    def test_reprise_apres_pause_et_nouveau_cycle(self):
        calls=[]
        def reply(client,url,**kwargs):
            calls.append(url)
            if kwargs.get("robots"):
                return url,b"User-agent: *\nAllow: /"
            if url.endswith(".xml"):
                return url,b"<urlset><url><loc>/rubrique/</loc></url></urlset>"
            if url==BASE:
                return url,b'<nav><a href="/rubrique/">Lire</a><a href="//autre.fr/">Sortie</a></nav>'
            return url,b'<main><h1>Actualites</h1>Parking<a href="/">Retour</a></main>'
        def load():
            return m.Town(HOST,m.Budget(self.root,ex.LIMITS),{}).run()
        with patch.object(m.Client,"get",reply),patch("builtins.print"):
            original=m.Budget.save
            def pause(b,path,state):
                original(b,path,state)
                if state["entries"].get(BASE,{}).get("cycle"):
                    (self.root/"PAUSE").touch()
            with patch.object(m.Budget,"save",pause):
                first=load()
            self.assertEqual(first.stop,"Pause demandée")
            self.assertEqual(first.budget.pending,2)
            (self.root/"PAUSE").unlink()
            second=load()
            self.assertEqual(second.stop,"Fin de file")
            self.assertEqual(second.budget.pending,0)
            self.assertEqual(calls.count(BASE),1)
            self.assertEqual(second.summary()["relevant"],1)
            self.assertTrue(all(u.startswith(BASE) for u in calls))
            with patch.object(m,"analyse",side_effect=AssertionError):
                third=load()
            self.assertEqual((third.cycle,third.stats["unchanged"]),(2,3))
            self.assertEqual(len(list(self.root.glob("*.gz"))),2)

    def test_scan_et_lieu_dans_le_corps(self):
        with patch.object(m,"pdf_text",return_value="\f"),patch.object(m,"scan_text",return_value="Préface\fAire de camping-cars de Roudou Hellou"):
            row,links=m.analyse(BASE+"journal.pdf",b"",self.budget)
        self.assertTrue(row["ocr"])
        self.assertEqual(row["refs"][0]["page"],2)
        self.assertFalse(links)
        row.update(slug="plehedel",url=BASE+"journal.pdf")
        point=dict(slug="plehedel",kind="spot",name="Aire de Roudou-Hellou")
        self.assertIn("Lieu cité",pilot_urls.matches(point,[row])[0]["reason"])
        self.assertFalse(pilot_urls.matches(dict(point,slug="lanloup"),[row]))
        self.assertFalse(pilot_urls.matches(dict(point,name="Aire de Roudou"),[row]))

    def test_stockage_et_file_sans_plafond_de_nombre(self):
        for i in range(10_002):
            self.town.add(BASE,str(i))
        self.assertEqual(self.budget.pending,10_002)
        self.budget.limits["storage"]=self.budget.used+1
        with self.assertRaisesRegex(ex.Stop,"Stockage"):
            self.budget.save(self.town.path,self.town.state)
        self.assertFalse(self.town.path.exists())

    def test_document_temporaire_reste_une_piste(self):
        url=BASE+"arrete-temporaire.pdf"
        self.assertGreater(m.priority(url),m.priority(BASE+"reglement-permanent.pdf"))
        digest=self.budget.store(b"%PDF-1","pdf")
        self.town.entries[url]=dict(plan=False,topics=["Stationnement"],title="Arrêté",
                                    final=url,sha256=digest,kind="pdf",checked="2026-01-03",cycle=1)
        row=next(self.town.pages("2026-01-04"))
        self.assertTrue(row["temporary"])
        self.assertFalse(row["facts"])

    def test_document_modifie_reanalyse(self):
        url=BASE+"infos/"
        entry=dict(plan=False,rank=3)
        html=b"<main>Parking</main>"
        with patch.object(self.town.client,"get",side_effect=[(url,html),(url,b"<main>Camping</main>")]):
            self.town.read(url,entry)
            self.assertEqual(entry["topics"],["Stationnement"])
            self.town.read(url,entry)
            self.assertEqual(entry["topics"],["Camping"])
        self.assertEqual(self.town.stats["html"],2)

    def test_scan_identique_deux_urls_une_seule_lecture(self):
        def reply(url,**kwargs):
            return url,b"%PDF-1"
        with patch.object(self.town.client,"get",reply),patch.object(m,"pdf_text",return_value=""), \
                patch.object(m,"scan_text",return_value="Parking du centre") as ocr:
            first,second=dict(plan=False,rank=3),dict(plan=False,rank=3)
            self.town.read(BASE+"camping.pdf",first)
            self.town.read(BASE+"archives.pdf",second)
        self.assertEqual(ocr.call_count,1)
        self.assertIn("Camping",first["topics"])
        self.assertEqual(second["topics"],["Stationnement"])
        self.assertEqual(second["title"],"archives")
        self.assertEqual(len(list(self.root.glob("*.gz"))),1)

    def test_trois_sites_en_parallele(self):
        output=self.root/"output.json"
        ex.write(output,dict(pages=[],exploration=dict(day="2026-01-01",archives={})))
        ex.write(self.budget.path,self.budget.data)
        def reply(client,url,**kwargs):
            with client.budget.reserve(client.host,100) as r:
                r["size"]=8
            if kwargs.get("robots"):
                return url,b"User-agent: *\nAllow: /"
            return url,b"<urlset/>" if url.endswith(".xml") else b"<main>Parking</main>"
        with patch.object(m.Client,"get",reply),patch("builtins.print"):
            report=m.run(10,self.root,output)
        self.assertEqual(report,json.loads(output.read_bytes()))
        x=report["exploration"]
        self.assertEqual((x["session"]["requests"],x["session"]["traffic"]),(9,72))
        self.assertEqual((x["new"],x["pending"]),(3,0))
        self.assertEqual(set(x["limits"]),{"storage","warning"})
        self.assertEqual(len(list(self.root.glob("*.gz"))),0)
        self.assertTrue(all(p["retention"]=="excerpt" for p in report["pages"]))
        journal=json.loads((self.root/"retention.json").read_bytes())
        self.assertEqual(len(journal["current"]),3)
        self.assertTrue(all(r["quotes"][0]["text"]=="Parking" for r in journal["current"].values()))

    def test_reprise_et_retrait(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            host=next(iter(m.TOWNS))
            url="https://"+host+"/"
            old=dict(pages=[dict(url=url,municipal=True,sha256="old")],exploration={})
            def fake(client,page,robots=False,**kw):
                client.validators={}
                if robots:
                    return page,b"User-agent: *\nAllow: /"
                if ".xml" in page:
                    return page,b"<urlset/>"
                return page,b"<main>Horaires de l'ecole</main>"
            with patch.object(m.Client,"get",fake),patch("builtins.print"):
                for cycle in [1,2]:
                    budget=m.Budget(root,ex.LIMITS)
                    town=m.Town(host,budget,{},selective=True).run()
                    self.assertTrue(town.entries[url]["metadataOnly"])
                    self.assertEqual(town.cycle,cycle)
                    self.assertEqual(m.report(old,budget,[town],{})["pages"],[])
                    self.assertEqual(list(root.glob("*.gz")),[])
                self.assertGreater(town.stats["unchanged"],0)
                data=m.report(old,budget,[town],dict(mode="mairies"))
                output=root/"result.json"
                ex.write(output,data)
                ex.write(budget.path,budget.data)
                with patch.dict(m.TOWNS,{host:town.slug},clear=True):
                    self.assertEqual(m.reprocess(root,output)["pages"],[])

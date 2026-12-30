from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from crawler import exploration as ex
from matching import pilot_urls

HOST = "plehedel.fr"
BASE = "https://" + HOST


class Exploration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.limits = dict(ex.LIMITS)
        self.budget = ex.Budget(self.root,self.limits)
        self.client = ex.Client(HOST,self.budget)
        self.client.delay = 0
        self.client.rules.parse(["User-agent: *","Disallow: /prive/"])

    def test_journal_reprise_et_plafonds(self):
        self.limits.update(host=1,requests=2,traffic=30)
        with self.budget.reserve(HOST,25) as receipt:
            receipt["size"] = 4
            # En cas d'arrêt la réservation entière reste inscrite.
            self.assertEqual(ex.Budget(self.root).data["traffic"],25)
        b = ex.Budget(self.root,self.limits)
        self.assertEqual(b.data["traffic"],4)
        with self.assertRaisesRegex(ex.Stop,"domaine"), b.reserve(HOST,20):
            pass
        with b.reserve(ex.DIRECTORY,40) as r:
            self.assertEqual(r["cap"],26)
            r["size"] = 26
        with self.assertRaisesRegex(ex.Stop,"Requêtes"), b.reserve(ex.DIRECTORY,10):
            pass
        self.limits.update(requests=3,host=2)
        with self.assertRaisesRegex(ex.Stop,"Téléchargements"), b.reserve(ex.DIRECTORY,10):
            pass

    def test_rollover(self):
        with patch.object(ex,"today",return_value="2026-02-01"):
            b = ex.Budget(self.root)
            with b.reserve(HOST,20) as r:
                r["size"] = 15
        with patch.object(ex,"today",return_value="2026-02-02"):
            b = ex.Budget(self.root)
            self.assertEqual((b.data["month"],b.data["traffic"],b.data["hosts"]),(15,0,{}))
        with patch.object(ex,"today",return_value="2026-03-01"):
            self.assertEqual(ex.Budget(self.root).data["month"],0)

    def test_stockage_pause_et_doublons(self):
        self.budget.store(b"doc","html")
        used = self.budget.used
        self.budget.store(b"doc","html")
        self.assertEqual(self.budget.used,used)
        (self.root/"PAUSE").touch()
        with self.assertRaisesRegex(ex.Stop,"Pause"), self.budget.reserve(HOST,5):
            pass
        (self.root/"PAUSE").unlink()
        self.limits["storage"] = used+1
        with self.assertRaisesRegex(ex.Stop,"Stockage"):
            self.budget.store(b"un autre document","html")
        self.assertEqual(len(list(self.root.glob("*.gz"))),1)

    def test_redirection_robots_et_domaine(self):
        called = []
        def redirect(req,timeout):
            called.append(req.full_url)
            raise HTTPError(req.full_url,302,"redirect",{"Location":"https://other.invalid/"},None)
        self.client.open = redirect
        for path in ["/prive/","/public/","/calendar/?page=99"]:
            with self.assertRaises(ex.Skip):
                self.client.get(BASE+path)
        self.assertEqual(called,[BASE+"/public/"])
        self.assertEqual(self.budget.data["requests"],1)
        with self.assertRaises(ValueError):
            ex.Client("other.invalid",self.budget)

    def test_pdf_et_volume_sans_longueur(self):
        self.limits.update(pdf=10)
        def reply(req,timeout):
            f = BytesIO(b"%PDF-123456789")
            f.status,f.headers = 200,{}
            return f
        self.client.open = reply
        with self.assertRaises(ex.Skip):
            self.client.get(BASE+"/parking.pdf")
        self.assertEqual(self.budget.data["traffic"],10)
        self.limits["traffic"] = 16
        with self.assertRaises(ex.Skip):
            self.client.get(BASE+"/parking.pdf")
        self.assertEqual(self.budget.data["traffic"],16)

    def test_boucle_profondeur_et_file(self):
        called = []
        def get(client,url):
            called.append(url)
            links = {BASE+"/":["/parking/","/parking/#haut","https://else.invalid/test","/ecole/"],
                     BASE+"/parking/":["/parking/","/camping/","/parking-b/"],
                     BASE+"/camping/":["/parking-c/"]}
            return url, ('<h1>Parking</h1>'+''.join(f'<a href="{u}">x</a>' for u in links[url])).encode()
        self.limits.update(queue=1)
        external=set()
        with patch.object(ex.Client,"get",get),patch.object(ex.Client,"robots"):
            stats,pages=ex.visit(HOST,self.budget,0,external)
        self.assertEqual(external,{"else.invalid"})
        self.assertEqual(called,[BASE+"/",BASE+"/parking/",BASE+"/camping/"])
        self.assertEqual((stats["depth"],stats["dropped"],stats["duplicates"]),(2,1,2))
        self.assertEqual(len(pages),2)

    def test_bilan_en_cas_de_panne_et_idempotence(self):
        out=self.root.parent/(self.root.name+".json")
        self.addCleanup(out.unlink,missing_ok=True)
        page=dict(slug="plehedel",url=BASE+"/parking/",title="Parking des Bruyères")
        ex.write(out,dict(date="2026-01-01",pages=[page]))
        with patch.object(ex.Client,"robots",side_effect=OSError()),patch("builtins.print"):
            result=ex.run(self.root,out)
            self.assertEqual(result["pages"][0]["checked"],"2026-01-01")
            self.assertEqual(result["exploration"]["retained"],0)
            self.assertTrue(all(s["stop"] for s in result["exploration"]["sites"].values()))
            with patch.object(ex,"visit",side_effect=AssertionError):
                self.assertEqual(ex.run(self.root,out),result)

    def test_resultats_prives(self):
        point=dict(kind="spot",name="Aire de l’étang",slug="plehedel",id=54321,
                   type="parking",lat=48.691784,lon=-3.007119)
        public=ex.OUTPUT.read_bytes()
        result=pilot_urls.exploration(dict(records=[point],internet=dict(known=[]),
                                           communes={},zone=True,date="2026-01-02"))
        self.assertTrue(any(p["spots"] for p in result["pages"]))
        self.assertEqual(ex.OUTPUT.read_bytes(),public)
        self.assertTrue(all("spots" not in p for p in json.loads(public)["pages"]))

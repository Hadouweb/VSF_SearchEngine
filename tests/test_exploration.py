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

    def test_compteurs_sans_plafonds_journaliers(self):
        self.budget.data.update(hosts={HOST:50},requests=500,traffic=250_000_000)
        with self.budget.reserve(HOST,25) as receipt:
            receipt["size"] = 4
        b = ex.Budget(self.root)
        self.assertEqual((b.data["hosts"][HOST],b.data["requests"],b.data["traffic"]),
                         (51,501,250_000_004))
        self.assertEqual(self.budget.session,{"requests":1,"traffic":4})

    def test_minuit_ne_coupe_pas_la_session(self):
        with patch.object(ex,"today",return_value="2026-03-31"):
            b=ex.Budget(self.root)
            with b.reserve(HOST,20) as r:
                r["size"]=10
        with patch.object(ex,"today",return_value="2026-04-01"):
            with b.reserve(HOST,20) as r:
                r["size"]=2
        self.assertEqual(b.session,{"requests":2,"traffic":12})
        self.assertEqual((b.data["requests"],b.data["traffic"],b.data["month"]),(1,2,2))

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

    def test_pdf_sans_quota_individuel_et_arret_stockage(self):
        body=b"%PDF-"+b"A"*10_000_000
        def reply(req,timeout):
            f = BytesIO(body)
            f.status,f.headers = 200,{}
            return f
        self.client.open=reply
        self.assertEqual(self.client.get(BASE+"/parking.pdf")[1],body)
        self.limits["storage"]=self.budget.used+10
        with self.assertRaisesRegex(ex.Stop,"Stockage"):
            self.client.get(BASE+"/parking.pdf")
        self.assertEqual(self.budget.data["traffic"],len(body)+10)

    def test_boucle_profondeur_et_file(self):
        called = []
        def get(client,url):
            called.append(url)
            links = {BASE+"/":["/parking/","/parking/#haut","https://else.invalid/test","/ecole/"],
                     BASE+"/parking/":["/parking/","/camping/","/parking-b/"],
                     BASE+"/camping/":["/parking-c/"],BASE+"/parking-c/":[],BASE+"/parking-b/":[]}
            return url, ('<h1>Parking</h1>'+''.join(f'<a href="{u}">x</a>' for u in links[url])).encode()
        external=set()
        with patch.object(ex.Client,"get",get),patch.object(ex.Client,"robots"):
            stats,pages=ex.visit(HOST,self.budget,0,external)
        self.assertEqual(external,{"else.invalid"})
        self.assertEqual(called,[BASE+"/",BASE+"/parking/",BASE+"/camping/",BASE+"/parking-b/",BASE+"/parking-c/"])
        self.assertEqual((stats["depth"],stats["dropped"],stats["duplicates"]),(3,0,2))
        self.assertEqual(len(pages),4)

    def test_bilan_en_cas_de_panne_et_relance_manuelle(self):
        out=self.root.parent/(self.root.name+".json")
        self.addCleanup(out.unlink,missing_ok=True)
        page=dict(slug="plehedel",url=BASE+"/parking/",title="Parking des Bruyères")
        ex.write(out,dict(date="2026-01-01",pages=[page]))
        with patch.object(ex.Client,"robots",side_effect=OSError()),patch("builtins.print"):
            result=ex.run(self.root,out)
            self.assertEqual(result["pages"][0]["checked"],"2026-01-01")
            self.assertEqual(result["exploration"]["retained"],0)
            self.assertTrue(all(s["stop"] for s in result["exploration"]["sites"].values()))
            with patch.object(ex,"visit",wraps=ex.visit) as visit:
                ex.run(self.root,out)
                self.assertTrue(visit.called)

    def test_resultats_prives(self):
        point=dict(kind="spot",name="Aire de l’étang",slug="plehedel",id=54321,
                   type="parking",lat=48.691784,lon=-3.007119)
        public=ex.OUTPUT.read_bytes()
        result=pilot_urls.exploration(dict(records=[point],internet=dict(known=[]),
                                           communes={},zone=True,date="2026-01-02"))
        self.assertTrue(any(p["spots"] for p in result["pages"]))
        self.assertEqual(ex.OUTPUT.read_bytes(),public)
        self.assertTrue(all("spots" not in p for p in json.loads(public)["pages"]))

    def test_duree_et_cumul_manuel(self):
        # Horloge simulée et quatre sites fictifs, sans accès Internet.
        clock = [100.0]
        def tick(delay):
            clock[0] += delay

        def get(client,url,robots=False):
            body = b"<h1>Parking</h1>"
            if url == BASE + "/":
                body += b'<a href="/parking/">parking</a>'
                if clock[0]>=1000:
                    body += b'<a href="/camping/">camping</a>'
            if client.host == ex.DIRECTORY:
                body = b'<urlset/>'
            with client.budget.reserve(client.host,1000) as receipt:
                receipt["size"] = len(body)
            return url,body

        out=self.root.parent/(self.root.name+".json")
        self.addCleanup(out.unlink,missing_ok=True)
        ex.write(out,dict(date="2026-01-01",pages=[]))
        with patch.object(ex,"HOSTS",[*ex.TOWNS,ex.DIRECTORY]), patch.object(ex.time,"monotonic",side_effect=lambda:clock[0]), \
                patch.object(ex.time,"sleep",side_effect=tick), \
                patch.object(ex.Client,"get",get), patch("builtins.print"):
            first=ex.run(self.root,out)["exploration"]
            second=ex.run(self.root,out,minutes=60)["exploration"]
        session=second["session"]
        self.assertEqual((session["seconds"],session["passes"],session["reason"]),(3600,4,"Durée atteinte"))
        self.assertEqual(session["requests"],4*2*4+2)
        self.assertEqual(second["requests"],first["requests"]+session["requests"])
        self.assertEqual(second["traffic"],first["traffic"]+session["traffic"])
        self.assertEqual((second["retained"],second["new"]),(2,1))

    def test_duree_invalide(self):
        for minutes in (-1,0,1.5,True):
            with self.assertRaises(ValueError):
                ex.run(self.root,minutes=minutes)

    def test_expiration_pendant_attente(self):
        self.budget.deadline = 42
        with patch.object(ex.time,"monotonic",return_value=43):
            with self.assertRaises(ex.Expired):
                self.client.get(BASE+"/parking/")
        self.assertEqual(self.budget.data["requests"],0)

    @unittest.skipUnless(hasattr(ex.signal,"setitimer"),"Horloge POSIX requise")
    def test_expiration_pendant_reponse(self):
        def slow(req,timeout):
            ex.time.sleep(5)
            self.fail("Délai réseau dépassé")
        self.client.open=slow
        self.budget.deadline=ex.time.monotonic()+0.2
        with self.assertRaises(ex.Expired):
            self.client.get(BASE+"/parking/")
        self.assertEqual(ex.Budget(self.root).data["requests"],1)
        self.assertEqual(ex.signal.getitimer(ex.signal.ITIMER_REAL),(0,0))

    def test_stockage_avant_echeance(self):
        self.limits["storage"]=self.budget.used
        with patch("builtins.print"),patch.object(ex.time,"sleep",side_effect=AssertionError):
            session,*_=ex.monitor(self.budget,60)
        self.assertEqual(session["reason"],"Stockage")
        self.assertEqual(session["requests"],0)

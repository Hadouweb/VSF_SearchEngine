from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from crawler import exploration as ex, mairies as m, mesure, qualification


class MesureTests(unittest.TestCase):
    def test_isolation_et_comptage(self):
        def fake(client,url,robots=False,**kw):
            with client.budget.reserve(client.host,1000) as receipt:
                if robots:
                    body=b"User-agent: *\nAllow: /"
                elif ".xml" in url:
                    body=b"<urlset/>"
                elif url==client.base+"/" and client.host in m.TOWNS:
                    body=b'<main><h1>Ecole</h1><a href="/acces/">Acces</a></main>'
                else:
                    body=b'<main><h1>Parking</h1><p>Parking gratuit</p></main>'
                receipt["size"]=len(body)
                client.validators={}
                return url,body
        with tempfile.TemporaryDirectory() as folder,patch.object(ex,"ROOT",Path(folder)/"pilot"), \
                patch.object(ex.Client,"get",fake),patch.object(qualification,"public_opener"),patch("builtins.print"):
            ex.ROOT.mkdir()
            journal=ex.ROOT/"budget.json"
            journal.write_bytes(b"{}")
            data=mesure.measure(15)
            self.assertEqual(len(data["hosts"]),10)
            for host in m.TOWNS:
                row=data["hosts"][host]
                self.assertEqual((row["documents"],row["retained"],row["metadataOnly"]),(2,1,1))
                self.assertEqual(row["pending"],0)
            total=data["total"]
            self.assertEqual(total["documents"],total["html"]+total["pdf"])
            self.assertGreaterEqual(total["requests"],total["documents"]+10)
            self.assertGreater(total["bytesOnDisk"],total["archiveBytes"])
            self.assertEqual(journal.read_bytes(),b"{}")
            self.assertEqual(list(Path(folder).glob("mesure-*")),[])
            with patch.dict(ex.LIMITS,storage=1_000_001),self.assertRaises(ex.Stop):
                mesure.measure(1)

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

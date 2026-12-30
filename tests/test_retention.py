from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from crawler import compact, exploration as ex, mairies as m, observations, retention


HOST="www.ville-paimpol.fr"
BASE="https://"+HOST+"/"
WHEN="2026-12-30T12:00:00+00:00"


class Retention(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"local"
        self.root.mkdir()
        self.b=m.Budget(self.root,ex.LIMITS)
        self.town=m.Town(HOST,self.b,{},selective=True)
        self.out=Path(tmp.name)/"catalogue.json"

    def read(self,suffix,body):
        url=BASE+suffix
        self.town.add(BASE,url)
        e=self.town.entries[url]
        with patch.object(self.town.client,"get",return_value=(url,body)):
            self.town.read(url,e)
        e.update(checked=WHEN,cycle=1)
        return e

    def test_metadata_keeps_links_not_content(self):
        self.read("",b'<main><h1>Ecole</h1><a href="/acces/">Acces</a></main>')
        journal=json.loads(self.b.journal.path.read_bytes())
        self.assertEqual(set(journal["current"][BASE]),{"sha256","checked","mode"})
        self.assertIn(BASE+"acces/",self.town.entries)
        self.assertNotIn("Ecole",self.town.path.read_text() if self.town.path.exists() else json.dumps(self.town.state))
        self.assertEqual(list(self.root.glob("*.gz")),[])

    def test_local_quote_not_exported_and_changed_version(self):
        e=self.read("info/",b"<main>Parking du centre. Extrait local uniquement.</main>")
        self.assertEqual(e["retention"],"excerpt")
        page=next(self.town.pages(WHEN))
        self.assertEqual(page["packed"],0)
        self.assertNotIn("Extrait local",json.dumps(page))
        self.assertIn("Extrait local",self.b.journal.path.read_text())
        self.read("info/","<main>Parking Pierre Loti : durée maximale de stationnement de 36 heures.</main>".encode())
        first=next(self.town.pages(WHEN))
        self.assertEqual(first["facts"][0]["value"],"36 heures")
        self.read("info/","<main>Parking Pierre Loti : durée maximale de stationnement de 48 heures.</main>".encode())
        second=next(self.town.pages(WHEN))
        fresh=m.Budget(self.root,ex.LIMITS)
        for row in (first,second):
            fresh.journal.validate(row)
        self.assertEqual(len(fresh.journal.data["proofs"]),2)
        self.assertEqual(list(self.root.glob("*.gz")),[])
        self.assertNotEqual(first["sha256"],second["sha256"])
        observations.enrich([second],self.root)
        with self.assertRaises(ValueError):
            fresh.journal.validate(dict(first,facts=second["facts"]))

    def test_pdf_page_and_ocr_proof(self):
        self.b.legacy_archive=True  # Fixture des anciennes archives à migrer
        text="Préface\fParking Pierre Loti : durée maximale de stationnement de 36 heures."
        with patch.object(m,"pdf_text",return_value=text):
            e=self.read("fiche.pdf",b"%PDF-1")
        self.assertEqual(e["retention"],"facts")
        item=self.b.journal.data["current"][e["final"]]
        self.assertEqual(item["quotes"][0]["page"],2)
        self.assertNotIn("Préface",item["quotes"][0]["text"])
        with patch.object(m,"pdf_text",return_value=""),patch.object(m,"scan_text",return_value=text):
            e=self.read("scan.pdf",b"%PDF-2")
        self.assertEqual(e["retention"],"proof")
        self.assertEqual(gzip.decompress(next(self.root.glob("*.gz")).read_bytes()),b"%PDF-2")
        self.assertEqual(retention.snapshot(self.b)["modes"],{"facts":1,"proof":1})

    def test_retry_expiry_does_not_remove_shared_proof(self):
        self.b.legacy_archive=True  # Fixture des anciennes archives à migrer
        data=b"%PDF-1"
        retry=dict(readable=False,facts=[])
        self.b.journal.record(BASE+"scan.pdf",data,"pdf",retry,checked=WHEN)
        self.assertEqual(len(list(self.root.glob("*.retry"))),1)
        conflict=dict(facts=[dict(field="pricing",value="free",status="conflict",excerpt="gratuit")],
                      quotes=[dict(page=3,text="stationnement gratuit")])
        self.b.journal.record(BASE+"autre.pdf",data,"pdf",conflict,checked=WHEN)
        b=m.Budget(self.root,ex.LIMITS)
        b.journal.expire(datetime(2027,1,1,tzinfo=timezone.utc))
        self.assertGreater(retention.snapshot(b)["temporaryBytes"],0)
        b.journal.expire(datetime(2027,1,7,tzinfo=timezone.utc))
        self.assertEqual(retention.snapshot(b)["temporaryBytes"],0)
        self.assertEqual(gzip.decompress(next(self.root.glob("*.gz")).read_bytes()),data)
        self.assertEqual(b.used-1_000_000,sum(p.stat().st_size for p in self.root.iterdir()))

    def test_temporaries_must_remain_inside_collector(self):
        self.b.journal.data["retry"]["../original.html.retry"]=WHEN
        with self.assertRaises(ValueError):
            self.b.journal.expire()

    def test_retry_can_be_reprocessed_without_network(self):
        self.b.legacy_archive=True  # Fixture des anciennes archives à migrer
        with patch.object(m,"pdf_text",return_value=""),patch.object(m,"scan_text",return_value=""):
            e=self.read("scan.pdf",b"%PDF-3")
        self.assertEqual(e["retention"],"retry")
        self.b.save(self.town.path,self.town.state)
        self.b.save(self.b.path,self.b.data)
        ex.write(self.out,m.report(dict(pages=[],exploration={}),self.b,[self.town],dict(mode="mairies")))
        with patch.dict(m.TOWNS,{HOST:"paimpol"},clear=True),patch.object(m,"pdf_text",return_value="Parking public"), \
                patch.object(m.Client,"get",side_effect=AssertionError),patch("builtins.print"):
            r=m.reprocess(self.root,self.out)
        self.assertEqual(r["pages"][0]["retention"],"excerpt")
        self.assertNotIn("quotes",r["pages"][0])

    def test_targeted_extraction_without_archives(self):
        row=dict(url=BASE,title="Parking du centre")
        retention.targeted(self.b,BASE,b"<main>Parking public</main>","html",row,ex.TOPIC)
        self.assertEqual(row["retention"],"excerpt")
        self.assertEqual(list(self.root.glob("*.gz")),[])
        saved=dict(pages=[row],exploration={"retention":retention.snapshot(self.b)})
        self.b.journal.path.rename(self.root/"unavailable")
        with self.assertRaises(ValueError):
            m.Budget(self.root,ex.LIMITS).journal.check_catalog(saved)

    def test_conversion_dry_run_apply_and_replay(self):
        self.town.selective=False
        self.read("info/",b"<main>Parking du centre.</main>")
        self.read("ecole/",b"<main>Ecole</main>")
        self.b.save(self.town.path,self.town.state)
        self.b.save(self.b.path,self.b.data)
        old=m.report(dict(pages=[],exploration={}),self.b,[self.town],dict(mode="mairies"))
        ex.write(self.out,old)
        with patch.dict(m.TOWNS,{HOST:"paimpol"},clear=True),patch("builtins.print"):
            self.assertEqual(compact.convert(self.root,self.out)["files"],2)
            self.assertEqual(len(list(self.root.glob("*.gz"))),2)
            self.assertEqual(compact.convert(self.root,self.out,apply=True)["files"],2)
            self.assertEqual(len(list(self.root.glob("*.gz"))),0)
            self.assertEqual(compact.convert(self.root,self.out,apply=True)["files"],0)
            data=m.reprocess(self.root,self.out)
            self.assertEqual(data["pages"][0]["title"],old["pages"][0]["title"])
            self.assertEqual(data["pages"][0]["packed"],0)

    def test_corruption_stops_conversion(self):
        self.town.selective=False
        self.read("ecole/",b"<main>Ecole</main>")
        self.b.save(self.town.path,self.town.state)
        self.b.save(self.b.path,self.b.data)
        ex.write(self.out,dict(pages=[],exploration={}))
        before=self.out.read_bytes()
        original=next(self.root.glob("*.gz"))
        original.write_bytes(gzip.compress(b"alteration"))
        with patch.dict(m.TOWNS,{HOST:"paimpol"},clear=True),self.assertRaises(ValueError):
            compact.convert(self.root,self.out,apply=True)
        self.assertEqual(self.out.read_bytes(),before)
        self.assertTrue(original.exists())

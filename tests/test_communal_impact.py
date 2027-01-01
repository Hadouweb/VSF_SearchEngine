"""Contrat des compteurs privés de Discovery."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from matching import communal_status as status, inventory
from tests.test_inventory import point, review, osm_db, catalog


def item(kind, slug, ident, *contributions):
    return dict(kind=kind,slug=slug,id=ident,name="identité privée",
                contributions=[dict(field=field,status=value,url="https://exemple.fr/prive") for field,value in contributions])


class CommunalImpactTests(unittest.TestCase):
    def test_disjoint_targets_and_multiple_fields(self):
        rows=[item("spot","lanloup",1,("pricing","new"),("pricing","new"),("charge","new"),
                   ("gps","confirmed"),("name","confirmed"),("height","review")),
              item("service","lanloup",1,("pricing","conflict"),("pricing","confirmed")),
              item("spot","paimpol",2,("hours","correction")),
              item("spot","paimpol",3,("hours","new"))]
        rows[-1]["contributions"][0]["previous"]=True
        data=status.breakdown(rows)
        spot=data["lanloup"]["spot"]
        self.assertEqual((spot["files"],spot["new"],spot["confirmed"]),(1,2,2))
        self.assertEqual(spot["dossiers"],dict(new=1,confirmed=1,conflict=0,review=1,correction=0,previous=0,maintained=0))
        service=data["lanloup"]["service"]["dossiers"]
        self.assertEqual((service["new"],service["conflict"],service["confirmed"]),(0,1,0))
        self.assertEqual(data["plehedel"]["spot"]["files"],0)
        self.assertEqual(data["paimpol"]["spot"]["dossiers"]["new"],0)
        self.assertEqual(data["paimpol"]["spot"]["dossiers"]["previous"],1)
        self.assertNotIn("priv",json.dumps(data))

    def test_real_catalog_with_fixture_and_same_output(self):
        rows=[point("lanloup",1,name="Parking du Bourg",type="Parking",lat=48.713779,lon=-2.96405),
              point("plehedel",2,name="Aire de l'étang",lat=48.691784,lon=-3.007119),
              point("paimpol",3,name="Parking Pierre Loti",lat=48.784328,lon=-3.046314)]
        sample=review(rows)
        sample["meta"].update(read_only="on",source="production")
        with tempfile.TemporaryDirectory() as folder,patch.object(inventory,"connect",side_effect=osm_db), \
                patch.object(inventory.dt,"latest",side_effect=catalog),patch.object(inventory,"web_index",return_value={}):
            path=Path(folder)/"review.json"
            path.write_text(json.dumps(sample))
            result=inventory.build(sample)["stats"]
            for town in result["exploration"].values():
                self.assertEqual(town["spot"]["files"],1)
                self.assertEqual(town["spot"]["dossiers"]["new"],0)
            output=io.StringIO()
            with patch.object(status,"Path",return_value=path),redirect_stdout(output):
                status.main()
            status.write_status(sample,Path(folder))
            self.assertEqual((Path(folder)/"status.txt").read_text(),output.getvalue())
            self.assertFalse((Path(folder)/"status.tmp").exists())
            self.assertEqual(output.getvalue().splitlines(),list(status.lines(result)))
            self.assertEqual(output.getvalue().count("enrichis="),6)
            self.assertNotIn("Pierre Loti",output.getvalue())
            self.assertNotIn("https:",output.getvalue())

    def test_private_export(self):
        from api import vsf_routes as api
        data=status.summary([],False,"2026-12-30T12:00:00Z")
        with patch.dict("os.environ",DISCOVERY_READONLY="1"),patch.object(api,"REVIEW",Path(__file__)), \
                patch.object(api.discovery,"gps_reviews",return_value=()), \
                patch.object(api,"_coverage",return_value=dict(stats=data,records=["secret"])):
            result=api.local_review("status.txt")
            self.assertEqual(result.body.decode(),status.render(data))
            self.assertEqual(result.headers["Cache-Control"],"no-store")
            self.assertIn("attachment",result.headers["Content-Disposition"])
        with patch.dict("os.environ",DISCOVERY_READONLY="0"),self.assertRaises(api.HTTPException) as e:
            api.local_review("status.txt")
        self.assertEqual(e.exception.status_code,503)
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/"status.txt"
            target.write_text("ancien relevé")
            with self.assertRaises(ValueError):
                status.write_status({"meta":{}},Path(folder))
            self.assertIn("indisponible",target.read_text())

    def test_failed_database_read_keeps_last_review(self):
        from deploy.refresh import publish_review
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for name in ("review.json", "production.json", "status.txt"):
                (folder/name).write_text("previous")
            with patch.object(status, "report", side_effect=RuntimeError("database unavailable")):
                with self.assertRaises(RuntimeError):
                    publish_review({}, {}, folder)
            self.assertEqual([p.read_text() for p in folder.iterdir()], ["previous"]*3)
            with patch.object(status, "report", return_value="updated"):
                publish_review({"ok": True}, {"groups": []}, folder)
            self.assertEqual(json.loads((folder/"review.json").read_text()), {"groups": []})
            self.assertEqual((folder/"status.txt").read_text(), "updated")

    def test_absence_is_not_zero(self):
        report=status.summary([],False,"2026-12-30T12:00:00Z")
        text=" ".join(status.lines(report))
        self.assertIn("indisponible",text)
        self.assertNotIn("enrichis=0",text)

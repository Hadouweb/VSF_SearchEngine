from io import StringIO
from pathlib import Path
import tempfile
import json
from unittest import TestCase
from unittest.mock import patch
from bs4 import BeautifulSoup
from crawler import annuaire as reg
from crawler import exploration as ex
from matching import pilot_urls

OFFICE = "https://"+reg.OFFICE
ETANG = OFFICE + "/offres/aire-de-service-de-letang-plehedel-fr-123/"


class DirectoryTests(TestCase):
    def test_origins_and_rejections(self):
        data = reg.directory({"exemple.fr","127.0.0.1","foo.com@other.org","localhost","site.fr:8000"})
        rows = {r["host"]:r for r in data["records"]}
        self.assertEqual(len([r for r in rows.values() if "35 domaines initiaux" in r["origins"]]),35)
        self.assertEqual({k for k,v in rows.items() if v["state"]=="active"},set(ex.HOSTS))
        self.assertEqual(rows["www.facebook.com"]["state"],"excluded")
        self.assertEqual(rows["exemple.fr"]["state"],"pending")
        self.assertFalse({"127.0.0.1","localhost","foo.com@other.org","site.fr:8000"} & rows.keys())
        self.assertEqual([r for r in reg.directory(set(),data["records"])["records"]
                          if r["host"]=="exemple.fr"],[rows["exemple.fr"]])
        with self.assertRaises(ValueError):
            ex.Client("exemple.fr",None)

    def test_export_contacts_publics_uniquement(self):
        csv=StringIO("Latitude,Longitude,Contacts_du_POI\n"
                     "48.691782,-3.007119,https://www.exemple.fr/page?x=prive|a@example.org|https://www.exemple.fr/\n"
                     "48.713779,-2.96405,https://login@other.fr\n"
                     "48.78,-1.23,http://other.fr/\n"
                     "inconnu,-3.0463136,www.autre.org\n")
        data=reg.datatourisme(csv,"2026-12-30")
        self.assertEqual(data["places"],{"plehedel":1,"lanloup":1})
        self.assertEqual(data["linked"],{"plehedel":1})
        self.assertEqual(data["hosts"],{"www.exemple.fr":["plehedel"]})
        self.assertNotIn("prive",json.dumps(data))

    def test_sitemap_portail(self):
        child=OFFICE+"/sitemap-1.xml/"
        urls=[child,ETANG,ETANG.replace("plehedel","plehedel-kerfot"),ETANG.replace("https:","http:"),
              ETANG.replace("aire-de-service","hotel"),ETANG.replace("fr-","en-"),
              ETANG.replace(reg.OFFICE,"example.org"),ETANG+"?tracking=1"]
        body=("<root>"+"".join("<loc>"+url+"</loc>" for url in urls)+"</root>").encode()
        self.assertEqual(list(reg.portal_links(body,reg.OFFICE,0)),[(child,None),(ETANG,"plehedel")])
        self.assertEqual(list(reg.portal_links(body,reg.OFFICE,1)),[(ETANG,"plehedel")])

    def test_office_ville_et_coordinates(self):
        def soup(lat,lon):
            obj={"@graph":[{"@type":"TouristInformationCenter","geo":{"latitude":1,"longitude":1}},
                           {"geo":{"latitude":lat,"longitude":lon}}]}
            return BeautifulSoup('<h1>Étang</h1><script type="application/ld+json">'+json.dumps(obj)+'</script>',"lxml")
        local=soup("48.691782","-3.007119")
        self.assertEqual(ex.describe(ETANG,"plehedel",local)["lat"],48.691782)
        self.assertIsNone(ex.describe(ETANG,"lanloup",local))
        self.assertIsNone(ex.describe(ETANG,"plehedel",soup(48.713779,-2.96405)))
        self.assertTrue(pilot_urls.identity(ETANG))
        self.assertFalse(pilot_urls.identity("https://www.guingamp-paimpol.com.example.org/"))

    def test_camping_commune_et_pages_precises(self):
        host="www.leneptune.com"
        start="https://"+host+"/fr/"
        soup=BeautifulSoup('<h1>Camping à côté de Paimpol</h1><a href="/fr/location-emplacements-paimpol/">'
                           'Tarifs</a><a href="/fr/reserver/">Réserver</a><a href="https://other.invalid">Liens</a>',"lxml")
        external=set()
        self.assertEqual(list(ex.candidates(soup,start,host,external,set())),
                         [(start+"location-emplacements-paimpol/","lanloup")])
        self.assertEqual(external,{"other.invalid"})
        self.assertIn("Neptune",ex.describe(start,"lanloup",soup)["title"])
        self.assertIsNone(ex.describe(start,"paimpol",soup))

    def test_robots_absent_ou_inaccessible(self):
        client=ex.Client(reg.OFFICE,None)
        with patch.object(client,"get",side_effect=ex.Skip("HTTP 404")):
            client.robots()
            self.assertTrue(client.rules.can_fetch(ex.AGENT,ETANG))
        with patch.object(client,"get",side_effect=ex.Skip("HTTP 503")):
            with self.assertRaises(ex.Skip):
                client.robots()

    def test_domaines_referents_sans_collecte_externe(self):
        external=reg.References()
        for h in (reg.OFFICE,reg.REGION):
            soup=BeautifulSoup('<a href="https://sortie.fr/chemin?champ=prive">lien</a>',"lxml")
            self.assertFalse(list(ex.candidates(soup,"https://"+h+"/",h,external,set())))
        self.assertEqual(external,{"sortie.fr"})
        entry=next(r for r in reg.directory(external)["records"] if r["host"]=="sortie.fr")
        self.assertEqual(entry["via"],sorted(reg.PORTALS))
        self.assertNotIn("prive",json.dumps(entry))
        self.assertEqual(entry["state"],"pending")

    def test_parcours_des_plans_et_fiches(self):
        requested=[]
        child=OFFICE+"/sitemap-1.xml/"
        def get(client,url):
            requested.append(url)
            if url==ETANG:
                return url,b'<h1>Parking</h1>'
            link=ETANG if url==child else child
            return url,f"<root><loc>{link}</loc><loc>https://autre.fr/</loc></root>".encode()
        with tempfile.TemporaryDirectory() as folder,patch.object(ex.Client,"get",get),patch.object(ex.Client,"robots"):
            stats,pages=ex.visit(reg.OFFICE,ex.Budget(Path(folder)),0,reg.References())
        self.assertEqual(requested,[OFFICE+"/sitemap.xml/",child,ETANG])
        self.assertEqual(stats["depth"],2)
        self.assertEqual(pages[ETANG]["slug"],"plehedel")

    def test_accueil_exploitant_compte_une_seule_fois(self):
        host="www.leneptune.com"
        clock=[100.0]
        def tick(delay):
            clock[0]+=delay
        def get(client,url):
            return url,b"<h1>Camping</h1>"
        with tempfile.TemporaryDirectory() as folder,patch.object(ex,"HOSTS",[host]), \
                patch.object(ex.time,"monotonic",side_effect=lambda:clock[0]), \
                patch.object(ex.time,"sleep",side_effect=tick),patch("builtins.print"), \
                patch.object(ex.Client,"get",get),patch.object(ex.Client,"robots"):
            info,sites,pages,_,_=ex.monitor(ex.Budget(Path(folder)),30)
        self.assertEqual(info["passes"],2)
        self.assertEqual(sites[host]["visited"],2)
        self.assertEqual(sites[host]["retained"],len(pages))
        self.assertEqual(len(pages),1)

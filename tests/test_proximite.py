import unittest
from datetime import date
from unittest.mock import patch

from matching import candidates, datatourisme, fiabilite, identite, inventory, proximite, revue, tarifs
from matching.revue_tarifs import document_scores
from matching.rapprochements import source_key


class TestProximite(unittest.TestCase):
    def setUp(self):
        self.source = dict(lat=48.7476946, lon=-2.9851428)
        self.spot = dict(id=667913, group=970, kind="spot", type="Parking CC",
                         lat=48.7496711, lon=-2.9838933, distance=0)
        self.other = dict(self.spot, id=142899, type="Parking", name="Keravel",
                          lat=48.74756485, lon=-2.9851454)
        self.info = dict(groupe=970, spot=667913, categorie="Correspondance forte",
                         nom="Aire du 19 mars", commune="Plouézec", source="https://www.guingamp-paimpol.com/",
                         latitude=self.source["lat"], longitude=self.source["lon"])
        self.doc = dict(self.source, id=970, date="2026-12-19", url=self.info["source"], extrait="")
        self.card = dict(info=self.info, docs=[self.doc], faits=[])

    def group(self, *points):
        return revue.build(dict(meta={}, cards=[self.card], events=[], points=points))["groups"][0]

    def tourism(self, group, sites=(), kind="CamperVanArea"):
        geo = dict(latitude=self.source["lat"], longitude=self.source["lon"])
        item = dict(uuid="12345678", type=[kind], identifier="1", uri="uri",
                    lastUpdate="2026-12-18", hasBeenCreatedBy=dict(legalName="OT"),
                    isLocatedAt=[dict(geo=geo)])
        item["hasContact"] = [dict(homepage=list(sites))]
        towns = {identite.name_key(self.info["commune"]): [(item, self.info["nom"], self.source, {})]}
        return datatourisme.match(group, ("2026-12-18", towns, {}), tarifs.source_for)

    def test_plouezec(self):
        service = dict(self.spot, kind="service", type="water", owner=667913, id=1)
        self.card["faits"] = [dict(document=970, champ="Durée de stationnement", statut="Confirmation",
                                  documentaire="24 h", vsf="24 h maximum")]
        g = self.group(self.spot, self.other, service)
        self.assertTrue(g["strong"])
        self.assertFalse(g["services"][0]["linked"])
        self.assertEqual(self.info["spot"], 667913)
        self.assertEqual(g["info"]["spot"], 142899)
        self.assertEqual(g["spot"]["name"], "Keravel")
        self.assertEqual(g["spot"]["distance"], 14.4)
        self.assertEqual(g["neighbors"], [self.spot])
        self.assertEqual(g["facts"][0]["tag"], "review")
        self.assertFalse(g["facts"][0]["vsf"])
        self.assertEqual(list(inventory.references([g])), [("spot", 142899)])
        dt = g["datatourisme"] = self.tourism(g)
        self.assertEqual((dt["distance"], dt["etat"]), (0, "rapproche"))

    def test_town_homepage_does_not_create_a_website_decision(self):
        root = "http://www.plouezec.fr/"
        page = root + "tourisme/parking-du-19-mars"
        self.card["faits"] = [dict(champ="Site web", documentaire=root, document=970,
                                  vsf="", statut="À contrôler")]
        g = self.group(self.spot, self.other)
        self.assertFalse(g["facts"])
        self.assertEqual(self.tourism(g, [root, page])["fields"]["website"], page)
        g["datatourisme"] = self.tourism(g, [root])
        self.assertNotIn("website", g["datatourisme"]["fields"])
        osm = dict(self.other, mode="objet", key="way:1", version=1, ts="2026-12-19",
                   category="parking", tags={"website":root})
        with patch("matching.identite.archived_fields", return_value=("Parking", "", [root.rstrip("/")])):
            target, = tarifs.analyse_group(g, {("spot",142899):[osm]}, date(2026,12,31), identity=True)["cibles"]
        self.assertEqual(target["decisions"]["website"]["action"], "sans_preuve")
        self.assertFalse(target["decisions"]["website"]["valeurs"])
        self.assertTrue(target["decisions"]["gps"]["valeurs"])
        self.assertEqual(osm["tags"]["website"], root)

    def test_outside_radius(self):
        g = self.group(self.spot)
        self.assertFalse(g["strong"])
        self.assertIn("238,1 m", g["info"]["gps_alert"])
        self.assertFalse(inventory.references([g]))
        dt = g["datatourisme"] = self.tourism(g)
        self.assertEqual((dt["distance"], dt["etat"]), (0, "piste"))
        self.assertFalse(list(datatourisme.observations(dt, "spot", "spot", self.spot)))
        self.assertEqual(next(fiabilite.web_proofs(g, self.spot))["web"], 0)
        targets = tarifs.analyse_group(g, {}, date(2026, 12, 31), identity=True)["cibles"]
        self.assertFalse(any(d["valeurs"] for t in targets for d in t["decisions"].values()))

    def test_manual_gps_decision_only_changes_pending_link(self):
        data = dict(meta={}, cards=[self.card], events=[], points=[self.spot])
        pending = revue.build(data)["groups"][0]
        self.assertTrue(source_key(pending))
        accepted = revue.build(data, resolutions={970:"accept"})["groups"][0]
        self.assertTrue(accepted["strong"])
        self.assertNotIn("gps_alert", accepted["info"])
        self.assertEqual(accepted["spot"]["id"],self.spot["id"])
        self.assertNotIn("gps_extended",accepted["info"])
        refused = revue.build(data, resolutions={970:"reject"})["groups"][0]
        self.assertFalse(refused["strong"])
        self.assertIsNone(refused["spot"])
        self.assertEqual(refused["info"]["categorie"],"Lieu candidat")
        self.assertEqual(refused["tags"]["spot"],1)
        self.assertEqual(refused["neighbors"],[self.spot])
        self.assertEqual(source_key(pending),source_key(revue.build(data)["groups"][0]))
        for change in (dict(spot=dict(self.spot,lat=49)),dict(docs=[dict(self.doc,url="https://other.fr/")])):
            self.assertNotEqual(source_key(pending),source_key(dict(pending,**change)))
        data["points"].append(self.other)
        matched = revue.build(data, resolutions={970:"reject"})["groups"][0]
        self.assertTrue(matched["strong"])
        self.assertIsNone(source_key(matched))

    def test_g234_scores_without_reinstating_rejected_evidence(self):
        g = self.group(self.spot)
        url = "https://www.bretagne-cotedegranitrose.com/pen-lan"
        g["docs"] = [dict(self.doc, url=url)]
        g["facts"] = [dict(champ=label, documentaire=text, tag="review", url=url, extrait=text,
                           metier=dict(cible=dict(type="spot", statut="incertain")))
                      for label,text in [("Stationnement gratuit","Stationnement gratuit"),
                                         ("Nuitée","20 h–9 h, renouvelable une fois"),("Adresse","Pen Lan")]]
        today = date(2027,1,1)
        scored = document_scores(g, today)
        self.assertEqual([f["indicative"]["score"] for f in scored["facts"]], [50,50,40])
        self.assertEqual(scored["docs"][0]["gps_rating"]["detail"]["lieu"], 0)
        self.assertNotIn("indicative",g["facts"][0])
        targets = tarifs.analyse_group(scored, {}, today, practical=True, identity=True)["cibles"]
        self.assertFalse(any(d["valeurs"] for t in targets for d in t["decisions"].values()))

    def test_extended_match_requires_nearest_distinctive_name_and_type(self):
        self.source = dict(lat=48.64093, lon=-2.45599)
        name = "Aire de camping-car Le Guen"
        self.info.update(nom=name, commune="Erquy", latitude=self.source["lat"], longitude=self.source["lon"])
        self.doc.update(self.source)
        point = dict(self.spot, name="Aire Camping-Car Erquy - Le Guen", lat=48.640413, lon=-2.45785485, origin="osm")
        with patch("matching.identite.archived_fields", return_value=(name, "Aire de stationnement", ())):
            g = self.group(point)
            self.assertTrue(g["strong"] and g["info"]["gps_extended"])
            self.assertEqual(g["spot"]["distance"], 148.6)
            self.assertIn("200 m", g["info"]["decision"])
            target, = tarifs.analyse_group(g, {}, date(2027,1,1), identity=True)["cibles"]
            gps = target["decisions"]["gps"]
            self.assertEqual((gps["action"], gps["score_vsf"]), ("arbitrer", 70))
            self.assertIn("égale", gps["motif"])
            obj = dict(point, mode="objet", key="way:1", version=1, ts="2026-12-19",
                       tags={"name":point["name"]}, category="parking_cc")
            objects = {("spot",point["id"]):[obj]}
            target, = tarifs.analyse_group(g, objects, date(2027,1,1), identity=True)["cibles"]
            gps = target["decisions"]["gps"]
            self.assertEqual([v["score"] for v in gps["valeurs"]], [70,70])
            self.assertEqual(gps["action"], "arbitrer")
            self.assertEqual(target["decisions"]["category"]["valeurs"][0]["preuves"][-1]["score"],55)
            # Deux sources indépendantes concordent sur la nouvelle position.
            g["docs"].append(dict(self.doc,id=42,url="https://www.capderquy-valandre.com/aire"))
            target, = tarifs.analyse_group(g, objects, date(2027,1,1), identity=True)["cibles"]
            gps = target["decisions"]["gps"]
            self.assertEqual((gps["action"],gps["valeurs"][0]["score"]),("modifier",78))
            self.assertEqual(gps["proposition"],"48.640930, -2.455990")
            self.assertFalse(any(o.get("gps_extended") for o in g["docs"]))
            for other in (dict(point, type="Camping"), dict(point, name="Aire du Guen Nord"),
                          dict(point, name="Aire de camping-car Erquy"), dict(point, lat=48.637)):
                self.assertFalse(self.group(other)["strong"])
            for rival in (dict(point, id=1), dict(point, id=2, lon=-2.45755, type="Parking")):
                self.assertFalse(self.group(point, rival)["strong"])
            near = dict(self.other, **self.source)
            self.assertEqual(self.group(point, near)["spot"]["id"], near["id"])
            self.card["docs"].append(dict(self.doc, id=55, lat=48.65))
            self.assertFalse(self.group(point)["strong"])
        self.assertIsNotNone(proximite.closest([(200, point)],limit=proximite.EXTENDED_LIMIT_M))
        self.assertIsNone(proximite.closest([(200.001, point)],limit=proximite.EXTENDED_LIMIT_M))

    def sibiril(self):
        self.source.update(lat=48.6883705, lon=-4.0776823)
        self.doc.update(self.source)
        self.info.update(nom="Camping Ar Roc'h", commune="Sibiril", spot=132190,
                         latitude=self.source["lat"], longitude=self.source["lon"])
        camp = dict(self.spot, id=150242, type="Camping", name="Ar Roc'h", lat=48.68698655,
                    lon=-4.07673315, website="https://www.camping-arroch.com/")
        parking = dict(self.other, id=132190, name="Quai de Moguériec", lat=48.688815, lon=-4.077301)
        self.sites = ("http://camping-arroch.com",)
        fields = (self.info["nom"], "Terrain de camping classé", self.sites)
        self.enterContext(patch("matching.identite.archived_fields", return_value=fields))
        return parking, camp

    def test_camping_identified_beyond_nearer_parking(self):
        parking, camp = self.sibiril()
        service = dict(parking, id=1, kind="service", type="water", owner=parking["id"])
        g = self.group(parking, camp, service)
        self.assertTrue(g["strong"] and g["info"]["gps_identity"] and g["info"]["gps_extended"])
        self.assertEqual((g["spot"]["id"], g["spot"]["distance"]), (150242, 168.9))
        self.assertEqual(g["neighbors"], [parking])
        self.assertFalse(g["services"][0]["linked"])
        self.assertEqual(list(inventory.references([g])), [("spot", 150242)])
        self.assertIn("56,8 m", g["info"]["decision"])
        self.assertEqual(self.tourism(g, self.sites, "Camping")["etat"], "rapproche")
        self.assertEqual(self.tourism(g, (), "Camping")["etat"], "piste")
        self.assertEqual(self.tourism(g, self.sites)["etat"], "piste")
        closer = self.group(dict(camp, lat=48.6876, lon=self.source["lon"]), parking)
        self.assertTrue(closer["strong"] and closer["info"]["gps_identity"])
        self.assertFalse(closer["info"]["gps_extended"])

    def test_camping_without_unique_site_requires_review(self):
        parking, camp = self.sibiril()
        for site in ("", "https://different.fr/"):
            candidate = dict(camp, website=site)
            g = self.group(parking, candidate)
            self.assertFalse(g["strong"])
            self.assertTrue(source_key(g))
            self.assertEqual(g["spot"]["id"], camp["id"])
            self.assertFalse(inventory.references([g]))
            self.assertNotEqual(source_key(g), source_key(dict(g, spot=camp)))
            self.assertEqual(self.tourism(g, self.sites, "Camping")["etat"], "piste")
            data = dict(meta={}, cards=[self.card], events=[], points=[parking, candidate])
            accepted = revue.build(data, resolutions={970:"accept"})["groups"][0]
            self.assertTrue(accepted["strong"])
            self.assertEqual(accepted["spot"]["id"], camp["id"])
            refused = revue.build(data, resolutions={970:"reject"})["groups"][0]
            self.assertIsNone(refused["spot"])
            self.assertNotIn("gps_identity", refused["info"])
        shared = self.group(dict(parking, website=camp["website"]), camp)
        self.assertTrue(shared["info"]["gps_alert"])

    def test_camping_exception_respects_distance_name_type_and_competition(self):
        parking, camp = self.sibiril()
        for changes in (dict(lat=48.686), dict(archive=True), dict(name="Camping de Sibiril"),
                        dict(name="Camping des Dunes"), dict(type="Parking CC")):
            self.assertEqual(self.group(parking, dict(camp, **changes))["spot"]["id"], parking["id"])
        for other in (dict(camp, id=1, lat=48.6869), dict(camp, id=2, lat=48.6876, name="Autre")):
            self.assertEqual(self.group(parking, other, camp)["spot"]["id"], parking["id"])

    def test_town_and_category_alone_do_not_extend_range(self):
        point = dict(self.spot, lat=48.749, lon=self.source["lon"], type="Camping", name="Camping de Plouézec")
        with patch("matching.identite.archived_fields", return_value=(point["name"], "Terrain de camping", ())):
            self.assertFalse(self.group(point)["strong"])

    def test_original_osm_is_independent_of_web_identity(self):
        point = dict(self.spot, origin="osm", originId="way:1", pricing="free")
        g = self.group(point)
        self.assertFalse(g["strong"])
        obj = dict(point, mode="objet", key="way:1", version=1, ts="2026-12-19",
                   category="parking", tags={"fee":"no"})

        def decisions(o):
            objects = {("spot", point["id"]): [o]}
            result = tarifs.analyse_group(g, objects, date(2026, 12, 31), identity=True)
            return result["cibles"][0]["decisions"]

        self.assertEqual(decisions(obj)["pricing"]["action"], "conserver")
        self.assertEqual(decisions(dict(obj, key="way:2"))["pricing"]["action"], "arbitrer")
        self.assertEqual(decisions(dict(obj, lat=48.75))["gps"]["action"], "arbitrer")

    def test_nearby_and_competing_parking(self):
        near = dict(self.spot, **self.source)
        g = self.group(near, self.other)
        self.assertTrue(g["strong"])
        self.assertEqual(self.tourism(g)["etat"], "rapproche")
        self.assertEqual(self.group(dict(near, lat=48.748), self.other)["spot"]["id"], self.other["id"])
        self.assertFalse(self.group(near, dict(self.other, **self.source))["strong"])
        self.info["categorie"] = "Identité incertaine"
        self.assertTrue(self.group(near)["strong"])
        self.info.update(spot=None, categorie="Lieu candidat")
        self.assertTrue(self.group(near)["strong"])
        self.assertFalse(self.group(near, dict(self.other, **self.source))["strong"])
        self.info["categorie"] = "Borne seule"
        self.assertFalse(self.group(near)["strong"])

    def test_independent_tourism_distance(self):
        g = self.group(self.spot)
        g["info"] = self.info
        g["strong"] = True
        self.assertEqual(self.tourism(g)["etat"], "piste")

    def test_candidate_with_closer_parking(self):
        src = dict(self.source, title="Parking de Keravel")
        web = dict(src, slug="plouezec", sources=[src])
        target = dict(self.spot, name=src["title"], slug="plouezec", lat=48.748, lon=src["lon"])
        rival = dict(self.other, name="Parking voisin", slug="plouezec")
        self.assertEqual(candidates.compare_spot(web, [target], True)["state"], "known")
        result = candidates.compare_spot(web, [target, rival], True)
        self.assertEqual(result["state"], "known")
        self.assertEqual(result["matches"][0]["id"], rival["id"])

    def test_limits_and_missing_positions(self):
        point = dict(self.spot, **self.source)
        self.assertFalse(self.group(dict(point, lat=None))["strong"])
        self.assertFalse(proximite.check(self.source, dict(point, lat=48.7485)))
        self.assertTrue(proximite.check(self.source, dict(point, lat=48.7485, type="Camping"), [self.other]))
        for kind in ("Parking", "Camping", "Parking CC", None):
            p = dict(point, type=kind, name=None)
            self.assertEqual(proximite.closest([(100, p)]), (100, p))
            self.assertIsNone(proximite.closest([(100.001, p)]))
            self.assertEqual(proximite.closest([(99.9, p), (99.8, self.other)])[1], self.other)
        self.card["docs"].append(dict(self.doc, id=42, lat=48.75))
        self.assertFalse(self.group(point)["strong"])
        self.info["latitude"] = None
        self.assertIsNone(datatourisme.find(self.info, {}))

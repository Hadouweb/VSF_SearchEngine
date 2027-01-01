from datetime import date
from copy import deepcopy
import unittest

from matching import pratique, revue
from matching.revue_tarifs import confirmed_facts
from matching.tarifs import analyse_group, candidates, decide, evidence


class TestPratique(unittest.TestCase):
    def decision(self, field, current, *values):
        source = dict(type="office", lieu=20, origine="office", extrait="")
        obs = [evidence(field, v, source.copy(), date(2026, 12, 29)) for v in values]
        return decide(field, current, candidates(field, obs), "")

    def test_equivalences(self):
        for field, a, b in [("hours", "24/7", "Ouverture 24/24"), ("maxstay", "1 day", "24 h"),
                            ("height", 2.1, "210 cm"), ("access", "customers", "Réservé aux clients")]:
            self.assertEqual(self.decision(field, a, b)["action"], "conserver")
        self.assertEqual(self.decision("maxstay", None, "1 day", "Une nuit")["action"], "arbitrer")
        self.assertEqual(self.decision("height", None, "2,10 m")["proposition"], "2,1 m")
        self.assertEqual(self.decision("access", None, "private")["action"], "arbitrer")

    def test_season(self):
        for year in (2025, 2027):
            self.assertEqual(self.decision("seasonal", None, f"Du 1 avril {year} au 10 août {year}")["action"], "arbitrer")
        self.assertEqual(self.decision("seasonal", None, "Toute l’année")["action"], "conserver")

    def test_implicit_opening_does_not_fill_field(self):
        for field, variants in (("hours", ["Ouverture 24/24", "24/7", "Ouvert 24h/24 7j/7",
                                            "24 heures sur 24", "Ouvert 24 h sur 24 7 jours sur 7"]),
                                ("seasonal", ["Toute l’année", "Ouverte à l'année", "no",
                                               "Ouverture toute l'année", "365 jours par an"])):
            for empty in (None, ""):
                decision = self.decision(field, empty, *variants)
                self.assertEqual(decision["action"], "conserver")
                self.assertTrue(decision["implicite"])
                self.assertEqual(decision["actuel"], empty)
                self.assertIsNone(decision["proposition"])
                self.assertEqual(len(decision["valeurs"][0]["preuves"]), len(variants))
        for field, current, values in (
                ("hours", None, ["24/7", "Fermé la nuit"]), ("seasonal", "Apr-Oct", ["Toute l’année"]),
                ("hours", "08:00-20:00", ["24/24"]), ("hours", "masked", ["24/24"]),
                ("hours", None, ["24 h/24 sauf dimanche"]), ("hours", None, ["7j/7"]),
                ("seasonal", None, ["Toute l’année 2027"]), ("hours", None, [])):
            self.assertNotEqual(self.decision(field, current, *values)["action"], "conserver")
        for field, value in (("pricing", "free"), ("maxstay", "24 h"), ("access", "public")):
            self.assertEqual(self.decision(field, None, value)["action"], "ajouter")

    def reading(self, *, status="À contrôler", current=None, detail=1, strong=True,
                excerpt="Ouverture 24/24", **extra):
        url = "https://www.guingamp-paimpol.com/parking/"
        info = dict(groupe=1, spot=2, nom="Parking test", commune="Paimpol", latitude=48.78, longitude=-3.04,
                    categorie="Correspondance forte" if strong else "À qualifier")
        fact = dict(document=10, champ="Ouverture 24 h/24", documentaire="Ouverture 24/24",
                    url=url, date="2026-12-01", extrait=excerpt, vsf="", statut=status)
        card = dict(info=info, docs=[dict(id=10, url=url)], faits=[fact])
        point = dict(group=1, id=2, kind="spot", hours=current, lat=48.78, lon=-3.04, **extra)
        data = dict(meta=dict(detail_version=detail), cards=[card], points=[point], events=[])
        group = revue.build(data)["groups"][0]
        before = deepcopy(group)
        targets = analyse_group(group, {}, date(2026, 12, 31), practical=True, detailed=detail==1)["cibles"]
        decision = targets[0]["decisions"]["hours"]
        result = confirmed_facts(group, targets)
        self.assertEqual(group, before)
        return decision, result

    def test_review_and_counts_follow_final_decision(self):
        for status in ("À contrôler", "Confirmation", "Apport"):
            decision, group = self.reading(status=status)
            self.assertEqual((decision["score_vsf"], decision["action"]), (0, "ajouter"))
            self.assertEqual(group["tags"], {"enrich":1})
            self.assertEqual(group["facts"][0]["tag"], "enrich")
            self.assertEqual(group["facts"][0]["statut"], status)
            self.assertIsNone(group["spot"]["hours"])
        for case in (dict(strong=False), dict(detail=0), dict(partial=True), dict(restrictedFlag=True),
                     dict(status="Conflit documentaire"), dict(status="Restriction à vérifier"),
                     dict(excerpt="Ouverture 24/24 sauf dimanche"), dict(current="08:00-22:00"),
                     dict(extra={"motorhome:overnight":"no"})):
            decision, group = self.reading(**case)
            self.assertEqual(decision["action"], "arbitrer", case)
            self.assertNotIn("confirm", group["tags"])

    def test_score_only_for_explicit_matches(self):
        for current, score, expected in ((None, 45, "enrich"), ("24/7", 64, "review"), ("24/7", 65, "confirm")):
            decision, _ = self.reading(current=current)
            decision["valeurs"][0]["score"] = score
            group = dict(facts=[dict(tag="review")], tags={"review":1})
            result = confirmed_facts(group, [dict(decisions={"hours":decision})])
            self.assertEqual(result["facts"][0]["tag"], expected)

    def test_explicit_duration_on_verified_empty_spot(self):
        url = "https://www.guingamp-paimpol.com/parking/"
        info = dict(groupe=970, spot=142899, nom="Aire du 19 mars", commune="Plouézec",
                    latitude=48.747695, longitude=-2.985143, categorie="Correspondance forte")
        point = dict(group=970, id=142899, kind="spot", lat=48.747565, lon=-2.985145, origin="osm")
        for text, expected in (("Durée de Stationnement 24 h", "ajouter"), ("24 h le week-end", "arbitrer")):
            fact = dict(document=970, champ="Durée de stationnement", documentaire=text, url=url,
                        date="2026-12-19", extrait=text, vsf="", statut="À contrôler")
            card = dict(info=info, docs=[dict(id=970, url=url)], faits=[fact])
            group = revue.build(dict(meta=dict(detail_version=1), cards=[card], points=[point], events=[]))["groups"][0]
            targets = analyse_group(group, {}, date(2026,12,31), practical=True)["cibles"]
            d = targets[0]["decisions"]["maxstay"]
            self.assertEqual((d["action"],d["score_vsf"]), (expected,0))
            if expected == "ajouter":
                self.assertEqual(d["proposition"], "24 h")
                self.assertEqual(confirmed_facts(group,targets)["tags"], {"enrich":1})

    def test_current_year_confirmation_is_not_permanent(self):
        def result(value, excerpt, current=None, **options):
            source = dict(type="office", lieu=20, origine="office", extrait=excerpt)
            obs = evidence("seasonal", value, source, date(2027, 1, 1))
            return decide("seasonal", current, candidates("seasonal", [obs]), "",
                          scores={"seasonal":0 if current is None else 55}, **options)

        for value, excerpt in (("Toute l'année", ""), ("Toute l’année 2027", ""),
                               ("Toute l'année", "Ouverture toute l'année 2027 Janvier 2027")):
            d = result(value, excerpt)
            self.assertEqual((d["action"], d["implicite"], d["proposition"]), ("conserver", True, None))
        for excerpt in ("Toute l'année 2025", "Toute l'année 2028", "Toute l'année 2027 sauf dimanche",
                        "Toute l'année 2027 et toute l'année 2028"):
            self.assertEqual(result("Toute l'année", excerpt)["action"], "arbitrer")
        for current in ("Apr-Oct", "Toute l’année 2026", "masked"):
            self.assertEqual(result("Toute l'année", "Toute l'année 2027", current)["action"], "arbitrer")
        self.assertEqual(result("Toute l'année", "", allow_implicit=False)["action"], "arbitrer")

    def test_expired_calendar_does_not_override_or_boost_seasonal_no(self):
        source = dict(type="office",lieu=20,origine="office",extrait="Toute l'année 2026",observation=0)
        now = date(2027,1,1)
        past = evidence("seasonal","Toute l'année",source,now)
        osm = evidence("seasonal","no",dict(type="osm",lieu=20,origine="osm"),now)
        def result(*obs):
            return decide("seasonal",None,candidates("seasonal",obs),"",scores={"seasonal":0})
        rollover = result(past)
        self.assertTrue(rollover["implicite"])
        self.assertEqual(rollover["valeurs"][0]["score"],77)
        self.assertIn("2026 reconduite en 2027",rollover["motif"])
        self.assertEqual(past["source"]["validite"],"2026")
        self.assertNotIn("reconduction",past["source"])
        group = confirmed_facts(dict(facts=[dict(tag="review")],tags={"review":1}),
                                [dict(decisions={"seasonal":rollover})])
        self.assertEqual(group["tags"],{"confirm":1})
        self.assertEqual(group["facts"][0]["documentaire"],"Toute l’année 2026")
        for observations in ((past,osm),(osm,past)):
            decision = result(*observations)
            self.assertTrue(decision["implicite"])
            option, = decision["valeurs"]
            self.assertEqual(option["score"],55)
            self.assertEqual(option["archives"],[past])
            group = confirmed_facts(dict(facts=[dict(tag="review")],tags={"review":1}),
                                    [dict(decisions={"seasonal":decision})])
            self.assertEqual(group["tags"],{"confirm":1})
        other = evidence("seasonal","Apr-Oct",dict(type="osm",lieu=20,origine="osm"),now)
        self.assertEqual(result(past,other)["action"],"arbitrer")
        self.assertEqual(result(past,osm,other)["action"],"arbitrer")
        conditional = evidence("seasonal","Toute l'année",dict(source,extrait="Toute l'année 2026 sauf le dimanche",
                                annee_passee=False),now)
        self.assertEqual(result(conditional,osm)["action"],"arbitrer")

    def test_2026_annual_opening_without_newer_information(self):
        src = dict(type="office",lieu=20,origine="office",observation=0)
        now = date(2027,6,1)
        def proof(value, when=now, **extra):
            return evidence("seasonal",value,dict(src,**extra),when)
        def result(*obs):
            return decide("seasonal",None,candidates("seasonal",obs),"",scores={"seasonal":0})
        past = proof("Toute l’année 2026")
        self.assertTrue(result(past)["implicite"])
        self.assertTrue(result(proof("Toute l’année",validite="2026"))["implicite"])
        for old in (proof("Toute l’année 2026",date(2028,1,1)), proof("Toute l’année 2025"),
                    proof("Toute l’année 2026",extrait="Fermé le dimanche"),
                    proof("Du 1 avril 2025 au 31 octobre 2025")):
            self.assertEqual(result(old)["action"],"arbitrer")
        for new in (proof("Du 1 avril 2027 au 31 octobre 2027",observation=1),
                    proof("Apr-Oct",revision="2027-01-12",observation=1),
                    proof("Toute l’année 2027",observation=1),
                    proof("Toute l’année 2027",extrait="Sauf le dimanche",observation=1)):
            for pair in ((past,new),(new,past)):
                decision = result(*pair)
                self.assertEqual(decision["action"],result(new)["action"])
                option, = decision["valeurs"]
                self.assertEqual(option["preuves"],[new])
                self.assertEqual(option["remplacees"],[past])
                self.assertEqual(option["score"],new["score"])
                group = confirmed_facts(dict(facts=[dict(tag="review"),dict(tag="review")],tags={"review":2}),
                                        [dict(decisions={"seasonal":decision})])
                self.assertEqual(group["facts"][0]["tag"],"archive")

    def test_transpose_calendar_as_one_block_unless_published_for_2027(self):
        now = date(2027,1,1)
        src = dict(type="office",lieu=20,origine="office",collecte="2027-01-01")
        def proof(text,when=now,**kw):
            return evidence("seasonal",text,dict(src,**kw),when)
        def result(*obs):
            return decide("seasonal",None,candidates("seasonal",obs),"",scores={"seasonal":0})
        calendar = "Du 1 avril 2026 au 30 juin 2026 · Du 4 juillet 2026 au 1 novembre 2026"
        past = proof(calendar)
        d = result(past)
        self.assertEqual(d["action"],"ajouter")
        self.assertEqual(d["proposition"],calendar.replace("2026","2027"))
        self.assertEqual(past["source"]["valeur_origine"],calendar)
        self.assertEqual(past["source"]["validite"],"2026-04-01")
        self.assertEqual(past["source"]["reconduction"],"2027")
        self.assertNotIn("reconduction",src)
        current = "Du 10 avril 2027 au 20 octobre 2027"
        newer = proof(current)
        for pair in ((past,newer),(newer,past)):
            decision = result(*pair)
            self.assertEqual(decision["proposition"],current)
            option, = decision["valeurs"]
            self.assertEqual(option["remplacees"],[past])
            self.assertEqual(option["score"],newer["score"])
        mixed = proof(calendar+" · "+current)
        self.assertEqual(result(mixed)["proposition"],current)
        self.assertNotIn("reconduction",mixed["source"])
        winter = "Du 19 décembre 2026 au 3 janvier 2027"
        self.assertEqual(result(proof(winter))["proposition"],winter)
        self.assertEqual(result(proof(winter+" · "+current))["proposition"],winter+" · "+current)
        for obs in (proof(calendar,date(2028,1,1)), proof("Du 30 juin 2026 au 1 avril 2026"),
                    proof("Du 31 avril 2026 au 15 mai 2026"),proof(calendar,date(2027,12,31))):
            self.assertEqual(result(obs)["action"],"arbitrer")
        self.assertEqual(result(past,proof("Apr-Oct",revision="2027-01-01"))["valeurs"][0]["valeur"],"Apr-Oct")
        self.assertEqual(result(past,proof("Apr-Oct"))["action"],"arbitrer")

    def test_annual_opening_and_overnight_parking_are_independent(self):
        url = "https://www.bretagne-cotedegranitrose.com/aire/"
        info = dict(groupe=179, spot=141599, nom="Aire", commune="Pleumeur-Gautier",
                    latitude=48.8, longitude=-3.2, categorie="Correspondance forte")
        point = dict(group=179, id=141599, kind="spot", lat=48.8, lon=-3.2, charge="19 EUR")
        common = dict(document=179, url=url, date="2026-12-19", vsf="")
        text = "Stationnement autorisé à la nuitée de 20h à 9h (renouvelable 1 fois) par arrêté municipal."
        night = dict(common, champ="Nuitée", documentaire="20 h–9 h, renouvelable une fois",
                     extrait=text, statut="Restriction à vérifier")
        year = dict(common, champ="Ouverture annuelle", documentaire="Toute l'année",
                    extrait="Périodes d'ouverture Toute l'année 2027", statut="À contrôler")

        def review(excerpt, **extra):
            card = dict(info=info, docs=[dict(id=179, url=url)], faits=[dict(night, extrait=excerpt), year])
            data = dict(meta=dict(detail_version=1), cards=[card], points=[dict(point, **extra)], events=[])
            group = revue.build(data)["groups"][0]
            targets = analyse_group(group, {}, date(2027, 1, 1), practical=True)["cibles"]
            return targets[0]["decisions"], confirmed_facts(group, targets)

        d, group = review(text)
        self.assertEqual(group["tags"], {"confirm":1, "enrich":1})
        self.assertEqual(group["facts"][0]["metier"]["lectures"][0]["champ_copie"], "hours")
        self.assertEqual(d["charge"]["action"], "sans_preuve")
        self.assertEqual(d["hours"]["action"], "ajouter")
        self.assertEqual(d["hours"]["proposition"], "Stationnement de nuit de 20 h à 9 h, renouvelable une fois")
        self.assertEqual(d["hours"]["valeurs"][0]["score"], 70)
        same, confirmed = review(text, hours=d["hours"]["proposition"])
        self.assertEqual(same["hours"]["action"], "conserver")
        self.assertEqual(confirmed["tags"], {"confirm":2})
        self.assertTrue(d["seasonal"]["implicite"])
        self.assertEqual(d["seasonal"]["valeurs"][0]["score"], 80)
        self.assertIn("2027", d["seasonal"]["motif"])
        for invalid in ("", text.replace("9h", "10h"), text.replace("9h", "9h pour 24 h"),
                        text.replace("1 fois", "2 fois"), text.replace("autorisé", "interdit"),
                        text.replace(" (renouvelable 1 fois)", ""), text + " Sauf en été."):
            self.assertEqual(review(invalid)[0]["hours"]["action"], "arbitrer", invalid)
        for flags in (dict(restrictedFlag=True), dict(extra={"motorhome:overnight":"no"}),
                      dict(hours="08:00-17:00"), dict(partial=True)):
            self.assertEqual(review(text, **flags)[0]["hours"]["action"], "arbitrer")
        self.assertFalse(pratique.night_schedule(dict(night, documentaire="9,50 € / 24 h")))

    def test_school_calendar_is_one_season_not_opening_hours(self):
        periods = ["Du 1 janvier 2026 au 4 janvier 2026", "Du 19 décembre 2026 au 3 janvier 2027"]
        rows = [dict(document=126, champ="Dates d’ouverture", documentaire=p, statut="Donnée datée")
                for p in periods]
        rule = dict(document=126, champ="Ouverture", statut="Restriction à vérifier",
                    documentaire="Vacances scolaires de la zone B uniquement",
                    extrait="Parking disponible uniquement pendant les périodes de vacances scolaires de la zone B.")
        combined, = pratique.opening_facts([rule, *rows])
        self.assertEqual(combined["champ"], "Dates d’ouverture")
        for p in periods:
            self.assertIn(p, combined["extrait"])
        combined.update(tag="restrict",metier=dict(cible=dict(type="spot",statut="fort"),
                        lectures=[dict(champ_copie="seasonal",etat_lecture="vide_verifie_copie")]))
        field, value, issue = pratique.web_values(combined)[0]
        self.assertEqual((field,value,issue), ("seasonal",rule["documentaire"],""))
        self.assertEqual(self.decision(field, None, value)["action"], "ajouter")
        self.assertEqual(len(pratique.opening_facts([dict(rule,extrait="Zone C"), *rows])),3)
        self.assertEqual(len(pratique.opening_facts([rule, dict(rows[0],document=2)])),2)
        self.assertEqual(len(pratique.opening_facts([rule,dict(rows[0],statut="Conflit documentaire")])),2)
        calendar, = pratique.opening_facts(rows)
        self.assertEqual(calendar["documentaire"], " · ".join(periods))
        self.assertEqual(self.decision("seasonal",None,calendar["documentaire"])["action"],"ajouter")
        expired = calendar["documentaire"].replace("2026", "2024").replace("2027","2025")
        self.assertEqual(self.decision("seasonal",None,expired)["action"],"arbitrer")

    def test_payment_period_is_not_a_closed_season(self):
        old = "Ouvert toute l'année ; payant du 15/06 au 30/09"
        d = self.decision("seasonal", old, "Toute l’année")
        self.assertEqual((d["action"], d["proposition"]), ("conserver", old))

    def test_shared_osm(self):
        obj = dict(mode="objet", key="way:1", version=1, ts="2025-01-01",
                   tags={"opening_hours":"Apr-Oct", "maxstay":"24 hours", "access":"yes", "power_supply:access":"customers"})
        values = list(pratique.osm_values(obj, {"kind":"service","type":"electricity"}, {"originId":"way:1"}))
        self.assertEqual([(k,v) for k,v,_,_ in values], [("access","customers")])
        self.assertEqual({k for k,*_ in pratique.osm_values(obj, {"kind":"spot"}, {})}, {"maxstay","seasonal"})

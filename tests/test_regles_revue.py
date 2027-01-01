"""Cas de régression synthétiques, sans dépendance au corpus privé."""
from datetime import date
import unittest
from unittest.mock import patch

from matching import confiance, identite, pratique, tarifs
from matching.revue_tarifs import confirmed_facts


DAY = date(2027, 1, 1)


def proof(key, value, kind="office", **src):
    return tarifs.evidence(key, value, dict(type=kind, origine=kind, lieu=20, **src), DAY)


def analyse(category=None, *, extra=None, neighbors=(), closure="Terrain fermé la nuit", title="Camping des Pins"):
    point = None if not category else dict(id=1, kind="spot", type=category, name="Les Pins",
                                           lat=48, lon=-3, origin="osm", **(extra or {}))
    info = dict(groupe=8, nom=title, commune="Ville", latitude=48, longitude=-3,
                categorie="Correspondance forte" if point else "Lieu candidat")
    doc = dict(id=7, lat=48, lon=-3, date="2026-07-01", url="https://tourismebretagne.com/test")
    target = dict(type="spot", statut="fort" if point else "candidat", id=1 if point else None, fonction=None)
    fact = dict(document=7, champ="Fermeture de nuit du terrain", documentaire="Fermé la nuit",
                tag="review", statut="Fait candidat", extrait=closure, metier=dict(cible=target),
                services=[], indirect=[], url=doc["url"], date=doc["date"])
    group = dict(info=info, strong=bool(point), spot=point, docs=[doc], services=[], neighbors=neighbors,
                 facts=[fact], tags={"review":1})
    with patch("matching.identite.archived_fields", return_value=(title, "Terrain de camping", ())):
        targets = tarifs.analyse_group(group, {}, DAY, practical=True, identity=True)["cibles"]
    return targets[0]["decisions"], confirmed_facts(group, targets)


class ReglesRevue(unittest.TestCase):
    def test_tied_gps_only_if_current_is_supported(self):
        point = dict(lat=48, lon=-3)
        def action(lat, other=48.0005, baseline=70):
            obs = [proof("gps", identite.coords(dict(lat=y,lon=-3)), position=(y,-3))
                   for y in (other,lat)]
            choices = tarifs.candidates("gps", obs)
            blocker = identite.gps_blocker(point, choices)
            return tarifs.decide("gps", identite.coords(point), choices, blocker, scores={"gps":baseline})["action"]
        self.assertEqual(action(48), "maintenir")
        self.assertEqual(action(48.000001), "maintenir")
        self.assertEqual(action(48.0001), "arbitrer")
        self.assertEqual(action(48, baseline=55), "arbitrer")
        self.assertEqual(action(48, other=48.003), "arbitrer")

    def test_unique_position_draft_only(self):
        self.assertEqual(analyse()[0]["gps"]["action"], "ajouter")
        near = [dict(id=2, lat=48.0015, lon=-3)]
        self.assertEqual(analyse(neighbors=near)[0]["gps"]["action"], "arbitrer")
        self.assertEqual(analyse(title="Camping")[0]["gps"]["action"], "arbitrer")

    def test_camping_night_preserves_meaning_and_existing_hours(self):
        d, group = analyse("Camping")
        self.assertEqual(d["hours"]["proposition"], "Terrain fermé la nuit")
        self.assertEqual(group["facts"][0]["tag"], "enrich")
        for kwargs in (dict(extra={"hours":"24/7"}),dict(extra={"restrictedFlag":True}),
                       dict(closure="Terrain fermé la nuit sauf le dimanche"),dict(closure="Terrain non fermé la nuit")):
            self.assertEqual(analyse("Camping", **kwargs)[0]["hours"]["action"], "arbitrer")

    def test_parking_waits_for_camping_identity(self):
        d, group = analyse("Parking")
        self.assertEqual(d["category"]["action"], "arbitrer")
        for field in ("name", "hours"):
            self.assertEqual((d[field]["action"],d[field]["proposition"]), ("attendre",None))
        self.assertEqual(group["facts"][0]["tag"], "pending")
        record = dict(vsf={}, retenus={}, origines={}, defaut="osm")
        confiance.retain(record,d)
        self.assertFalse({"name","hours","category"} & record["retenus"].keys())

    def test_dates_over_matching_months_only(self):
        calendar = proof("seasonal","Du 2 avril 2027 au 22 septembre 2027")
        def decide(months):
            osm = proof("seasonal",months,"osm",tag="opening_hours")
            return tarifs.decide("seasonal",None,tarifs.candidates("seasonal",[calendar,osm]),"",scores={"seasonal":0})
        self.assertEqual(decide("Apr-Sep")["proposition"],calendar["valeur"])
        for text in ("Apr-Oct","Apr-Sep off","Apr 2-Sep 20"):
            self.assertEqual(decide(text)["action"],"arbitrer")
        osm = proof("seasonal","Apr-Sep","osm",tag="opening_hours")
        self.assertFalse(tarifs.ranked({}, "seasonal", [osm])[0]["preuves"][0]["reserve"])
        self.assertTrue(tarifs.ranked({"seasonal":"yes"}, "seasonal", [osm])[0]["preuves"][0]["reserve"])

    def test_annual_subject_and_grouped_dates(self):
        annual = dict(champ="Ouverture annuelle",documentaire="Toute l’année")
        for excerpt in ("Marché hebdomadaire toute l'année", "Un chalet proposé toute l’année à la location"):
            self.assertEqual(pratique.opening_facts([dict(annual,extrait=excerpt)]),[])
        self.assertFalse(pratique.unrelated_annual(dict(annual,extrait="Aire ouverte toute l'année")))
        calendar = dict(champ="Dates d’ouverture", documentaire="trois périodes contiguës",
                        extrait="Périodes d'ouverture Du 2 avril 2027 au 20 juin 2027 Du 21 juin 2027 au 1 août 2027")
        self.assertIn(" · ",pratique.published_calendar(calendar)["documentaire"])

    def test_split_hours_and_no_unjustified_lifting_of_limits(self):
        self.assertFalse(pratique.normalize("hours","Mo-Su 08:00-13:00,17:00-20:00")[2])
        for opening in ("08:00-13:00,12:00-20:00","Mo-Fr 08:00-13:00,17:00-20:00","08:00-13:00,17:00-25:00"):
            self.assertTrue(pratique.normalize("hours",opening)[2])
        choices = tarifs.candidates("maxstay",[proof("maxstay","unlimited","osm")])
        self.assertEqual(tarifs.decide("maxstay","24 h",choices,"",scores={"maxstay":55})["action"],"arbitrer")

    def test_provider_and_generic_portal(self):
        self.assertTrue(identite.provider_domain("Camping du Petit Lac","camping-du-petit-lac.fr"))
        self.assertFalse(identite.provider_domain("Camping du Petit Lac","camping-du-grand-lac.fr"))
        self.assertTrue(tarifs.office_homepage("https://www.tourismebretagne.com/"))
        self.assertFalse(tarifs.office_homepage("https://www.tourismebretagne.com/camping"))

    def test_paid_window_keeps_more_precise_rate_without_erasing_conditions(self):
        point = dict(id=1,kind="spot",origin="user",pricing="paid",charge="6,50 € de 19 h à 9 h")
        proofs = [proof("pricing","paid"),
                  dict(proof("pricing","paid","organisme"),reserve="Tarification partielle ou saisonnière"),
                  dict(proof("pricing","paid","osm"),reserve="Conditions OSM à vérifier"),
                  dict(proof("charge","6.50 EUR","osm"),reserve="Conditions OSM à vérifier")]
        decisions = tarifs.evaluate(point,proofs)
        for field in ("pricing","charge"):
            self.assertEqual(decisions[field]["action"],"maintenir")
            self.assertEqual(decisions[field]["proposition"],point[field])
        conflict = tarifs.evaluate(point,proofs+[proof("pricing","free")])
        self.assertEqual(conflict["pricing"]["action"],"arbitrer")
        self.assertEqual(conflict["charge"]["action"],"arbitrer")
        other = tarifs.evaluate(dict(point,charge="7 € par nuit"),proofs)
        self.assertEqual(other["charge"]["action"],"arbitrer")

    def test_same_publisher_across_collections_never_votes_twice(self):
        from itertools import permutations
        web = proof("gps","48, -3",url="https://www.office.example/lieu")
        pilot = proof("gps","48, -3","organisme",url="https://office.example/lieu")
        copy = proof("gps","48, -3","organisme",url="https://diffusion.example/lieu")
        osm = proof("gps","48, -3","osm",url="https://openstreetmap.org/node/7")
        for order in permutations([web,pilot,copy]):
            self.assertEqual(tarifs.candidates("gps",order)[0]["score"],70)
            self.assertEqual(tarifs.candidates("gps",[*order,osm])[0]["score"],78)

    def test_unassigned_collective_fee_stays_in_context(self):
        source = dict(document=1, champ="Services gratuits", documentaire="Services gratuits",
                      tag="review", services=[], indirect=[], metier=dict(cible=dict(
                          type="service", statut="a_identifier", fonction=None, id=None)))
        group = dict(info=dict(groupe=8,nom="Lieu",commune="Ville",categorie="Lieu candidat"),
                     spot=None,docs=[],facts=[source],services=[],strong=False)
        result = tarifs.analyse_group(group,{},DAY,practical=True)
        self.assertEqual(len(result["cibles"]),1)
        self.assertEqual(result["cibles"][0]["decisions"]["pricing"]["action"],"sans_preuve")
        self.assertEqual(result["exclus"],[[1,"Services gratuits","mention collective"]])
        self.assertEqual(group["facts"],[source])

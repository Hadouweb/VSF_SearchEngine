import copy
import json
from pathlib import Path
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

from matching import confiance, dossiers, inventory, tarifs
from matching.territoire import inventory as territory
from deploy.refresh import publish_review
from tests.test_inventory import point
from tests.test_tarifs import proof


class ConfidenceTests(unittest.TestCase):
    def test_native_existence_and_inferred_origin(self):
        for kind in ("spot", "service"):
            for origin, creator, editor, score in (
                ("osm", False, False, 55), ("osm_picnic_table", False, False, 55),
                ("osm", False, True, 55), ("osm", True, False, 55),
                ("user", False, False, 70), ("legacy", False, False, None),
            ):
                p = point(kind=kind, origin=origin, creator=creator, editor=editor,
                          score=550, adminScore=5, pricing="unknown", website="[masqué]",
                          description=" ", charge=None, capacity=0, extra={"wheelchair":"no"})
                scores = confiance.reference(p)["vsf"]
                self.assertEqual(scores["existence"], 550)
                self.assertEqual(scores["gps"], 70 if score is not None else None)
                for field in ("name", "category", "capacity", "wheelchair"):
                    self.assertEqual(scores[field], score)
                self.assertTrue(set(scores).isdisjoint({"adminScore","creator","website"}))
                self.assertEqual((scores["description"], scores["charge"], scores["pricing"]), (0, 0, 0))

    def test_missing_data_and_separate_ids(self):
        self.assertEqual(tarifs.ranked({}, "category", []), [])
        spot = point(origin="osm", score=0)
        service = point(kind="service", origin="user", type="water", access="customers")
        group = dict(spot=spot, neighbors=[spot], services=[service])
        rows = confiance.index([group,group])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows["spot-1"]["vsf"]["existence"], 0)
        self.assertIsNone(rows["service-1"]["vsf"]["existence"])
        self.assertEqual(rows["service-1"]["vsf"]["access"], 70)
        self.assertEqual(rows["spot-1"]["vsf"]["name"], 55)

    def test_field_sources_overrule_creation_and_last_editor(self):
        p = point(origin="osm", score=550, editor=True, hours="24/7", website="example.org",
                  pricing="paid", description="Texte", capacity=8, fieldSources={
                      "existence":["osm"], "opening_hours":["user"], "website":["osm"],
                      "pricing_type":["user","osm","user"], "description":["other"],
                      "spot_type":["user"], "name":["user","other"], "geom":["osm"]})
        record = confiance.reference(p)
        self.assertEqual(record["vsf"],dict(name=70,gps=70,hours=70,website=55,pricing=70,
                                           category=70,description=None,existence=550,capacity=55,
                                           seasonal=0,maxstay=0,height=0,charge=0))
        self.assertEqual(record["origines"]["pricing"],["osm","user"])
        self.assertNotIn("capacity",record["origines"])
        self.assertEqual(record["defaut"],"osm")
        self.assertFalse(confiance.osm_field(p,"hours"))
        self.assertTrue(confiance.osm_field(p,"website"))
        service = dict(p,kind="service",type="water",access="public",owner=7,
                       fieldSources={"existence":["user"],"service_type":["osm"],
                                     "owner_spot_id":["osm"],"access_type":["user"]})
        record = confiance.reference(service)
        self.assertEqual(record["vsf"]["category"],55)
        self.assertEqual(record["vsf"]["access"],70)
        self.assertEqual(record["vsf"]["owner"],55)
        self.assertEqual(record["vsf"]["gps"],70)
        self.assertNotIn("gps",record["origines"])
        self.assertIsNone(confiance.reference(dict(p,fieldSources={"existence":["other"]}))["vsf"]["name"])

    def test_zone_has_no_user_id_and_unread_fields_are_not_scored(self):
        row, = territory([point(score=155, origin="osm", creator=False, editor=True,
                                fieldSources={"name":["user"],"spot_type":["osm"]},
                                created_by_user_id=1234, website="example.org", charge="7 EUR")])
        self.assertNotIn("created_by_user_id", row)
        self.assertEqual(confiance.reference(dict(row,partial=True))["vsf"],
                         dict(existence=155, name=70, gps=70, category=55))
        old = confiance.reference(point(partial=True, osm="way:1"))["vsf"]
        self.assertIsNone(old["existence"])
        self.assertIsNone(old["name"])

    def test_strictly_higher_with_comparable_amount_only(self):
        p = point(origin="osm", score=550, pricing="paid", charge="7 EUR / nuit")
        offer = proof("charge", "9 EUR / nuit", ref="D2")
        def action(point, value=offer):
            return tarifs.evaluate(point, [value])["charge"]["action"]
        self.assertEqual(action(p), "modifier")
        self.assertEqual(action(dict(p,editor=True)), "modifier")
        edited = dict(p,fieldSources={"charge":["user"]})
        self.assertEqual(action(edited), "arbitrer")
        self.assertEqual(action(edited, proof("charge","9 EUR / nuit","organisme")), "maintenir")
        self.assertEqual(action(dict(p,origin="other")), "arbitrer")
        self.assertEqual(action(dict(p,charge="7 EUR / jour")), "arbitrer")
        self.assertEqual(action(dict(p,pricing="free")), "arbitrer")
        self.assertEqual(action(p,dict(offer,reserve="Tarif conditionnel")), "arbitrer")
        self.assertEqual(action(dict(p,charge=None)), "ajouter")
        self.assertEqual(action(dict(p,charge="masked")), "arbitrer")
        self.assertEqual(action(dict(p,charge="9 €/nuit")), "conserver")

    def test_parking_cc_with_original_osm_and_strictly_higher_score(self):
        p = point(type="Parking", origin="osm", originId="way:1", fieldSources={"spot_type":["osm"]})
        record = confiance.reference(p)
        old = proof("category", "Parking", "osm", ref="way:1")
        new = proof("category", "Parking CC", "organisme", ref="DT-1")
        choices = tarifs.ranked(p, "category", [old, new])
        decision = tarifs.decide("category", "Parking", choices, "", scores=record["vsf"])
        self.assertEqual((decision["score_vsf"], decision["action"], decision["proposition"]),
                         (55, "modifier", "Parking CC"))
        confiance.retain(record, {"category":decision})
        self.assertEqual(record["retenus"]["category"],
                         dict(valeur="Parking CC", score=65, action="modifier", refs=["DT-1"]))
        self.assertEqual(record["vsf"]["category"], 55)
        for score, expected in ((64, "modifier"), (65, "arbitrer"), (70, "maintenir"), (None, "arbitrer")):
            d = tarifs.decide("category", "Parking", choices, "", scores={"category":score})
            self.assertEqual(d["action"], expected)

    def test_parking_category_exceptions_are_directional_and_require_clear_evidence(self):
        def action(current, proposed, blocker="", reserve="", conflict=False, score=55):
            obs = [dict(proof("category", proposed, "office"), reserve=reserve)]
            if conflict:
                obs.append(proof("category", "Camping", "organisme"))
            return tarifs.decide("category", current, tarifs.candidates("category", obs), blocker,
                                 scores={"category":score})["action"]
        self.assertEqual(action("Parking", "Camping"), "arbitrer")
        self.assertEqual(action("Parking", "Camping", score=75), "arbitrer")
        self.assertEqual(action("Parking CC", "Parking"), "arbitrer")
        self.assertEqual(action("Camping", "Parking CC"), "arbitrer")
        self.assertEqual(action("Parking", "Parking CC", blocker="Identité à confirmer"), "arbitrer")
        self.assertEqual(action("Parking", "Parking CC", reserve="À vérifier"), "arbitrer")
        self.assertEqual(action("Parking", "Parking CC", conflict=True), "arbitrer")

    def test_osm_copy_is_not_an_independent_vote(self):
        p = point(origin="osm", originId="way:1", charge="7 €/nuit", pricing="paid")
        old = proof("charge",p["charge"],"osm",ref="way:1")
        new = proof("charge","9 €/nuit",ref="D1")
        record = confiance.reference(p)
        confiance.retain(record, tarifs.evaluate(p,[old]))
        self.assertFalse(record["retenus"])
        for order in ([new,old], [old,new]):
            decisions = tarifs.evaluate(p,order)
            self.assertEqual(decisions["charge"]["action"],"modifier")
            confiance.retain(record, decisions)
        self.assertEqual(record["retenus"]["charge"],
                         dict(valeur="9 €/nuit",score=70,action="modifier",refs=["D1"]))
        self.assertEqual(record["vsf"]["charge"],55)
        other = proof("charge","8 €/nuit","organisme",ref="D2")
        self.assertEqual(tarifs.evaluate(p,[new,other])["charge"]["action"],"arbitrer")

    def test_pilot_record_and_review_are_replayable(self):
        p = point(origin="osm", score=155, partial=False, slug="plehedel", pricing="paid",
                  charge="7 €/nuit", capacity="10")
        before = copy.deepcopy(p)
        offer = proof("charge","9 €/nuit",ref="D1",empreinte="hash")
        with patch("matching.apports.evidence",return_value=[offer]):
            row = inventory.dossier(p,None,[],[],(None,{},{}),{},date(2026,12,31),{},detailed=True)
        compact = dossiers.existing(row)
        self.assertEqual(compact["confiance"]["vsf"]["existence"],155)
        self.assertEqual(compact["confiance"]["retenus"]["charge"]["score"],70)
        self.assertEqual(compact["decisions"]["charge"]["score_vsf"],55)
        self.assertEqual(compact["decisions"]["charge"]["proposition"],"9 €/nuit")
        group = dict(spot=p,neighbors=[],services=[],moteur=[
            dict(nature="spot",id=1,decisions=tarifs.evaluate(p,[offer]))])
        snapshot = confiance.index([group])
        self.assertEqual(snapshot["spot-1"],compact["confiance"])
        self.assertEqual(json.loads(json.dumps(snapshot)), confiance.index([group,group]))
        self.assertEqual(p,before)

    def test_conflicting_pricing_between_groups_withholds_price(self):
        p = point(origin="osm", pricing="unknown")
        paid = tarifs.evaluate(p, [proof("charge", "9 €/nuit")])
        free = tarifs.evaluate(p, [proof("pricing", "free")])
        for decisions in ((paid, free, paid), (free, paid, free)):
            record = confiance.reference(p)
            for decision in decisions:
                confiance.retain(record, decision)
            self.assertEqual(record["retenus"], {})
            self.assertCountEqual(record["conflits"], ["pricing", "charge"])

    def test_contradiction_between_groups_does_not_depend_on_order(self):
        p = point(origin="osm", charge="7 €/nuit")
        def group(amount):
            decisions = tarifs.evaluate(p,[proof("charge",amount,ref="D1")])
            return dict(spot=p,neighbors=[],services=[],moteur=[dict(nature="spot",id=1,decisions=decisions)])
        a,b = group("8 €/nuit"),group("9 €/nuit")
        for groups in ([a,b,a],[b,a,b]):
            row = confiance.index(groups)["spot-1"]
            self.assertNotIn("charge",row["retenus"])
            self.assertEqual(row["conflits"],["charge"])

    @patch("matching.communal_status.report", return_value="OK")
    def test_published_history_replays_and_records_the_changed_field_only(self, _):
        with tempfile.TemporaryDirectory() as work:
            cache = Path(work)
            def update(day, edited):
                p = point(origin="osm", score=155, editor=edited,
                          fieldSources={"name":["user" if edited else "osm"]})
                zone = [dict(p,editor=False), point(kind="service",type="water",score=100,origin="osm")]
                review = dict(meta=dict(date=day), confiance={"spot-1":confiance.reference(p)},
                              nouveautes_dt=dict(territoire=zone))
                confiance.add_zone(review)
                publish_review({}, review, cache)
                return json.loads((cache/"review.json").read_bytes())["confiance"]
            original = update("2026-12-29", False)
            self.assertEqual(original["service-1"]["vsf"]["existence"],100)
            self.assertNotIn("historique", original["spot-1"])
            changed = update("2026-12-30", True)
            self.assertEqual(changed,update("2026-12-31", True))
            self.assertEqual(changed["spot-1"]["vsf"]["name"],70)
            history = changed["spot-1"]["historique"]
            self.assertEqual([x["score"] for x in history["name"]],[55,70])
            self.assertNotIn("gps",history)
            self.assertNotIn("existence",history)

    def test_explicit_opening_only_fills_a_verified_blank(self):
        p = point(origin="osm",hours="08:00-20:00")
        for field, current, expected in (("hours",p["hours"],"arbitrer"),
                                        ("hours",None,"ajouter")):
            obs = proof(field,"24/7",ref="D1",extrait="24/7")
            d = tarifs.decide(field,current,tarifs.ranked(p,field,[obs]),"",
                              scores=confiance.reference(dict(p,hours=current))["vsf"])
            self.assertEqual(d["action"],expected)
            self.assertEqual(d["proposition"], "24 h/24" if current is None else None)
        p["pricing"]="paid"
        result = confiance.reference(p)
        confiance.retain(result,tarifs.evaluate(p,[proof("pricing","paid",ref="D1")]))
        self.assertEqual(result["retenus"]["pricing"]["score"],70)
        self.assertEqual(result["vsf"]["pricing"],55)

    def test_blank_is_zero_except_unread_masked_and_partial(self):
        p = point(origin="user", website="masked", maxstay="", pricing="unknown")
        scores = confiance.reference(p)["vsf"]
        self.assertEqual(scores["maxstay"], 0)
        self.assertEqual(scores["pricing"], 0)
        self.assertTrue(set(scores).isdisjoint({"capacity", "website"}))
        self.assertNotIn("maxstay", confiance.reference(p, detailed=False)["vsf"])
        self.assertNotIn("maxstay", confiance.reference(dict(p, partial=True))["vsf"])
        offer = proof("maxstay", "24 hours", "osm", ref="node:42")
        d = tarifs.decide("maxstay", "", tarifs.ranked(p, "maxstay", [offer]), "", scores=scores)
        self.assertEqual((d["score_vsf"], d["action"], d["proposition"]), (0, "ajouter", "24 h"))

    def test_unknown_is_zero_for_all_fields_with_no_assumed_value(self):
        for missing in ("unknown", " Inconnu ", "UNKNOWN"):
            p = point(origin="user", pricing=missing, charge=missing, maxstay=missing,
                      fieldSources={"pricing_type":["user"], "maxstay":["osm"]},
                      extra={"wheelchair":missing})
            scores = confiance.reference(p)["vsf"]
            for field in ("pricing", "charge", "maxstay", "wheelchair"):
                self.assertEqual(scores[field], 0)
            self.assertEqual(tarifs.evaluate(p, [])["pricing"]["action"], "sans_preuve")
            for value in ("paid", "free"):
                d = tarifs.evaluate(p, [proof("pricing", value, "osm")])["pricing"]
                self.assertEqual((d["score_vsf"],d["action"],d["proposition"]), (0,"ajouter",value))
            self.assertEqual(tarifs.evaluate(p, [proof("pricing", "unknown")])["pricing"]["action"], "arbitrer")

    def test_free_retains_real_source_score_even_against_higher_reference(self):
        for score in (None, 55, 70):
            point_data = point(origin="user", pricing="unknown")
            record = confiance.reference(point_data)
            if score is not None:
                record["vsf"]["pricing"] = score
            obs = proof("pricing", "free", "osm", ref="node:7")
            decisions = tarifs.evaluate(point_data, [obs], scores=record["vsf"])
            confiance.retain(record, decisions)
            self.assertEqual(record["retenus"]["pricing"],
                             dict(valeur="free", score=55, refs=["node:7"], action="ajouter"))

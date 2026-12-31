from datetime import date
import unittest

from matching.tarifs import candidates, evaluate, evidence, freshness, osm_values, web_values

TODAY = date(2026, 12, 29)


def proof(field, value, kind="office", **kwargs):
    source = dict(type=kind, lieu=20, origine=kind, **kwargs)
    return evidence(field, value, source, TODAY)


class TestTarifs(unittest.TestCase):
    def test_pors_mabo(self):
        observations = [proof("charge", "7 EUR", "osm"), proof("charge", "Dès 8,50 € / nuit"),
                        proof("pricing", "paid", "osm"), proof("pricing", "paid")]
        result = evaluate({"pricing": "paid", "charge": "7 EUR"}, observations)
        self.assertEqual(result["pricing"]["action"], "conserver")
        self.assertEqual(result["pricing"]["valeurs"][0]["score"], 78)
        self.assertEqual(result["charge"]["action"], "arbitrer")
        self.assertEqual([x["score"] for x in result["charge"]["valeurs"]], [70, 45])

    def test_origins_and_minimum(self):
        base = proof("charge", "7 € / nuit", empreinte="same")
        copy = proof("charge", "7.00 EUR par nuit", "organisme", empreinte="same")
        group = candidates("charge", [base, base, copy, proof("charge", "Dès 7 € / nuit")])
        self.assertEqual(len(group), 2)
        self.assertEqual(group[0]["detail"]["confirmation"], 0)
        self.assertEqual(len(group[0]["preuves"]), 3)

    def test_explicit_dates(self):
        self.assertEqual(freshness(None, TODAY), 5)
        self.assertEqual(freshness("2026", TODAY), 12)
        self.assertEqual(freshness("2026-10-10", TODAY), 15)
        self.assertEqual(freshness("2022-10-10", TODAY), 2)

    def test_comparable_official_correction(self):
        data = [proof("charge", "9 € / nuit", "gestionnaire", validite="2026-12-01")]
        for old, action in [("7 €/nuit", "modifier"), ("7 EUR", "arbitrer"),
                            ("Dès 7 € / nuit", "arbitrer"), ("9 EUR par nuit", "conserver")]:
            self.assertEqual(evaluate({"charge":old}, data)["charge"]["action"], action)

    def test_parking_is_not_electricity(self):
        obj = dict(mode="indice", key="way:1", version=1, ts="2025-01-01",
                   tags={"charge":"7 EUR","fee":"yes","power_supply:fee":"no"})
        values = list(osm_values(obj, {"kind":"service","type":"electricity"}, {"originId":"way:1"}))
        self.assertEqual([(k,v) for k,v,_,_ in values], [("pricing","free")])
        self.assertFalse(list(osm_values(obj, {"kind":"service","type":"water"}, {})))

    def test_unknown_is_not_free_and_hours_are_not_a_rate(self):
        self.assertEqual(evaluate({"pricing":"unknown"}, [])["pricing"]["action"], "sans_preuve")
        self.assertEqual(web_values(dict(champ="Nuitée", documentaire="20 h–9 h", tag="review")), [])
        self.assertEqual(evaluate({}, [proof("pricing", "free"), proof("pricing", "paid")])
                         ["pricing"]["action"], "arbitrer")

    def test_missing_unit(self):
        fact = dict(champ="Tarif électricité", documentaire="4 € · unité à préciser", tag="review")
        obs = [evidence(k,v,dict(type="office",lieu=20,origine="office"),TODAY,issue)
               for k,v,issue in web_values(fact)]
        result = evaluate({}, obs)
        self.assertEqual(result["pricing"]["action"], "ajouter")
        self.assertEqual(result["charge"]["action"], "arbitrer")

    def test_unknown_pricing_is_independent_of_conflicting_rate_units(self):
        fact = dict(champ="Nuitée", documentaire="9,50 € dont taxe de 1 €, services inclus",
                    extrait="Un tarif de 9,50 € par jour.", tag="review")
        obs = [evidence(k,v,dict(type="office",lieu=20,origine="office"),TODAY,issue)
               for k,v,issue in web_values(fact)]
        result = evaluate(dict(pricing="unknown", charge=None, kind="spot", id=128711), obs)
        self.assertEqual(result["pricing"]["score_vsf"], 0)
        self.assertEqual(result["pricing"]["proposition"], "paid")
        self.assertEqual(result["charge"]["action"], "arbitrer")
        self.assertIn("par jour", result["charge"]["motif"])
        self.assertNotIn("/ nuit", result["charge"]["valeurs"][0]["valeur"])

    def test_explicit_free_requires_unconditional_evidence_without_charge(self):
        unknown = {"pricing":"unknown"}
        free = proof("pricing", "free", "osm")
        for obs in ([free, proof("pricing", "paid")], [free, proof("charge", "7 EUR / nuit")],
                    [dict(free, reserve="Clients uniquement")]):
            self.assertEqual(evaluate(unknown, obs)["pricing"]["action"], "arbitrer")
        for p in (dict(unknown, charge="5 EUR"), dict(unknown, paidFlag=True), dict(pricing="masked"),
                  dict(kind="spot", id=1, pricing=None, paidFlag=True)):
            self.assertEqual(evaluate(p, [free])["pricing"]["action"], "arbitrer")
        self.assertEqual(evaluate(unknown, [free], "Lieu incertain")["pricing"]["action"], "arbitrer")
        for text in ("Stationnement gratuit sauf en été", "Non gratuit", "Gratuit pour les clients"):
            fact = dict(champ="Stationnement gratuit", documentaire=text, tag="review")
            self.assertTrue(web_values(fact)[0][2])

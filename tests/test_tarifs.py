from datetime import date
import unittest

from matching.revue_tarifs import confirmed_facts
from matching.tarifs import analyse_group, candidates, daily_total, evaluate, evidence, freshness, osm_values, web_values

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

    def test_2026_rate_and_class_yield_to_more_recent_evidence(self):
        def dated(field,value,year="2026",issue="",when=date(2027,1,1),**kw):
            src=dict(type="office",lieu=20,origine="office",validite=year,**kw)
            return evidence(field,value,src,when,issue)
        point=dict(id=1,kind="spot",pricing="unknown")
        fee=dated("pricing","paid")
        rate=dated("charge","De 14,00 € à 20,00 € / jour")
        d=evaluate(point,[fee,rate])
        self.assertEqual(d["charge"]["proposition"],rate["valeur"])
        self.assertEqual(d["pricing"]["proposition"],"paid")
        self.assertEqual(rate["source"]["validite"],"2026")
        self.assertEqual(rate["source"]["reconduction"],"2027")
        self.assertEqual(rate["detail"]["actualite"],12)
        current=dated("charge","25 € / jour","2027")
        d=evaluate(point,[dated("pricing","free"),current])
        self.assertEqual(d["pricing"]["proposition"],"paid")
        self.assertEqual(d["charge"]["proposition"],"25 € / jour")
        for pair in ((rate,current),(current,rate)):
            d=evaluate(point,[fee,*pair])
            self.assertEqual(d["charge"]["proposition"],"25 € / jour")
            self.assertEqual(d["charge"]["valeurs"][0]["remplacees"],[rate])
        for free in (dated("pricing","free","2027"),dated("pricing","free",None,revision="2027-01-01")):
            d=evaluate(point,[fee,rate,free])
            self.assertEqual(d["pricing"]["proposition"],"free")
            self.assertIsNone(d["charge"]["proposition"])
            self.assertEqual(d["charge"]["remplacees"],[rate])
        self.assertEqual(evaluate(point,[rate,dated("pricing","paid","2027")])["charge"]["proposition"],rate["valeur"])
        self.assertEqual(evaluate(point,[rate,dated("pricing","free",None,collecte="2027-01-01")])["charge"]["action"],"arbitrer")
        for bad in (dated("charge","14 € / jour",issue="Prestation à vérifier"),
                    dated("charge","19 € à 0 € / jour"),dated("charge","14 € / jour","2025"),
                    dated("charge","14 € / jour",when=date(2028,1,1))):
            self.assertIsNone(evaluate(point,[fee,bad])["charge"]["proposition"])
        self.assertEqual(dated("charge","Tarif 2026 · 2026 € / nuit")["valeur"],"Tarif 2027 · 2026 € / nuit")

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

    def test_paid_does_not_require_a_price(self):
        point = dict(kind="service", id=9, pricing="unknown")
        result = evaluate(point, [proof("pricing", "paid", "osm")])
        self.assertEqual(result["pricing"]["action"], "ajouter")
        self.assertEqual(result["charge"]["action"], "sans_preuve")
        self.assertTrue(result["charge"]["facultatif"])
        self.assertFalse(result["charge"]["valeurs"])

    def test_price_needs_compatible_pricing(self):
        rate = proof("charge", "7 € / nuit")
        for fee in ("free", "included"):
            free = proof("pricing", fee)
            for point, observations in (({"pricing":"unknown"}, [free, rate]),
                                        ({"pricing":fee}, [rate]),
                                        ({"pricing":"paid", "charge":"7 €"}, [free])):
                result = evaluate(point, observations)
                self.assertIsNone(result["charge"]["proposition"])
                self.assertIsNone(result["pricing"]["proposition"])
                self.assertIn("arbitrer", [d["action"] for d in result.values()])
        point = dict(kind="spot", id=3, pricing="unknown")
        result = evaluate(point, [rate])
        self.assertEqual(result["pricing"]["proposition"], "paid")
        self.assertEqual(result["charge"]["proposition"], "7 € / nuit")
        for bad in (dict(rate, reserve="Unité à préciser"), proof("charge", "0 €"), proof("charge", "-5 €")):
            result = evaluate(point, [bad])
            self.assertIsNone(result["pricing"]["proposition"])
            self.assertEqual(result["charge"]["action"], "arbitrer")

    def test_total_for_24_hours_includes_tax_only_once(self):
        text = ("Une nuitée de 24h est de 8,50€, services inclus. La taxe de séjour est de 1€ "
                "par camping-car et par nuit, soit au total, un tarif de 9,50 € par jour.")
        fact = dict(champ="Nuitée", documentaire="9,50 € dont taxe de 1 €, services inclus",
                    extrait="Un tarif de 9,50 € par jour.", tag="review", document=1,
                    url="https://www.capderquy-valandre.com/aire", date="2026-12-19",
                    services=[], indirect=[], metier=dict(cible=dict(type="spot")))
        group = dict(info=dict(groupe=393, nom="Aire", commune="Jugon-les-Lacs"),
                     spot=dict(kind="spot", id=128711, pricing="unknown"), strong=True,
                     docs=[dict(id=1, extrait=text)], facts=[fact], tags={"review":1}, services=[])
        targets = analyse_group(group, {}, TODAY)["cibles"]
        decisions = targets[0]["decisions"]
        self.assertEqual(decisions["pricing"]["proposition"], "paid")
        rate = decisions["charge"]
        self.assertEqual(rate["action"], "ajouter")
        self.assertEqual(rate["proposition"], "9,50 € / 24 h dont taxe de 1 €, services inclus")
        self.assertIn("8,50", rate["valeurs"][0]["preuves"][0]["source"]["extrait"])
        self.assertEqual(confirmed_facts(group, targets)["tags"], {"enrich":1})
        self.assertEqual(fact["tag"], "review")
        for invalid in (text.replace("24h", "12h"), text.replace("8,50", "9"),
                        text.replace("1€", "2€"), text.replace("8,50", "dès 8,50"), text + text, ""):
            self.assertIsNone(daily_total(fact, invalid))
        self.assertIsNone(daily_total(dict(fact, tag="conflict"), text))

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

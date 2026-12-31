import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from crawler import evidence, sources
from crawler.versions import translations
from matching import dossiers, inventory as coverage, revue, tarifs
from tests.test_dossiers import inventory
from tests.test_inventory import point


HOST = "https://www.guingamp-paimpol.com"
SEED = HOST+"/sitemap.xml/"
FR = HOST+"/offres/parking-du-port-paimpol-fr-123/"
EN = HOST+"/en/offers/parking-harbour-paimpol-en-123/"
DE = HOST+"/de/angebote/parking-hafen-paimpol-de-123/"
CARD = b"<main><h1>Parking du Port</h1><span data-gl='48.784329,-3.046314'></span>WC</main>"


def sitemap(*urls):
    return ("<urlset>"+"".join(f"<url><loc>{url}</loc></url>" for url in urls)+"</urlset>").encode()


class Versions(unittest.TestCase):
    def visit(self, responses):
        requests = []

        def get(reader, url, robots=False):
            if robots:
                return url, b"User-agent: *\nAllow: /"
            requests.append(url)
            return url, responses[url]

        with TemporaryDirectory() as work, patch.object(sources.Reader, "get", get), \
                patch.object(sources.ex, "ROOT", Path(work)), patch("builtins.print"), \
                patch.object(sources, "inspect_document", wraps=sources.inspect_document) as inspect:
            budget = sources.Meter(Path(work), sources.ex.LIMITS)
            summary, rows, paths = sources.visit(SEED, budget, Barrier(1))
            self.assertEqual(summary["errors"], {})
            journal = budget.journal.data
            self.assertEqual(summary["documents"], len(journal["current"]))
            self.assertEqual(summary["discovered"], len(paths)-1)
            self.assertEqual(summary["pending"], 0)
            self.assertEqual({r["url"] for r in rows}, set(journal["current"]))
            return requests, [c.args[1] for c in inspect.call_args_list], (paths, rows, journal)

    def test_sous_plans_et_liens_dans_les_deux_ordres(self):
        other = HOST+"/sitemap-2.xml/"
        index = HOST+"/parking-paimpol/"
        for start, end in ((EN, FR), (FR, EN)):
            with self.subTest(start=start):
                requests, analysed, result = self.visit({
                    SEED: sitemap(start, other, DE), other: sitemap(index),
                    index: CARD+f'<a href="{end}">Fiche</a>'.encode(), FR: CARD,
                })
                self.assertEqual(set(requests), {SEED, other, index, FR})
                self.assertCountEqual(analysed, [index, FR])
                self.assertNotIn(EN, json.dumps(result))
                self.assertNotIn(DE, json.dumps(result))

    def test_alternatives_xml_et_repli_si_hors_perimetre(self):
        french = HOST+"/parking-du-quai-paimpol/"
        for href, expected in ((french, french), ("https://autre.fr/parking-paimpol/", EN),
                               (french+"?search=1", EN)):
            with self.subTest(href=href):
                plan = f"""<urlset xmlns:x="http://www.w3.org/1999/xhtml">
                    <url><loc>{EN}</loc><x:link rel="alternate" hreflang="fr-FR" href="{href}"/>
                    </url></urlset>""".encode()
                requests, analysed, _ = self.visit({SEED: plan, expected: CARD})
                self.assertEqual(requests, [SEED, expected])
                self.assertEqual(analysed, [expected])

    def test_alternative_revelee_par_le_html_avant_extraction(self):
        for link in (f'<link rel="alternate" hreflang="fr" href="{FR}">', f'<a href="{FR}">FR</a>'):
            requests, analysed, result = self.visit({SEED: sitemap(EN), EN: link.encode()+CARD, FR: CARD})
            self.assertEqual(requests, [SEED, EN, FR])
            self.assertEqual(analysed, [FR])
            self.assertNotIn(EN, json.dumps(result))

    def test_decouverte_tardive_sur_une_autre_fiche(self):
        other = EN.replace("123", "124")
        requests, _, result = self.visit({
            SEED: sitemap(EN, other), EN: CARD, other: CARD+f'<a href="{FR}">Port</a>'.encode(), FR: CARD,
        })
        self.assertEqual(requests, [SEED, EN, other, FR])
        self.assertNotIn(EN, json.dumps(result))
        self.assertIn(FR, result[2]["current"])

    def test_variantes_et_sources_independantes(self):
        prefix = HOST+"/fr-FR/parking-paimpol/"
        foreign = HOST+"/nl/parking-paimpol/"
        tfo = HOST+"/fr/camping-paimpol_TFO123/"
        translated = HOST+"/en/camping-tent-paimpol_TFO123/"
        urls = [prefix, foreign, tfo, translated, EN, FR, DE, EN.replace("123", "124"),
                DE.replace(HOST, "https://www.tourismebretagne.com")]
        self.assertEqual(translations(urls), {foreign, translated, EN, DE})
        self.assertEqual(translations([EN, DE]), set())
        reader = sources.Reader(HOST.split("//")[1], None)
        reader.versions.register(FR)
        self.assertFalse(reader.accepts(EN))
        self.assertTrue(reader.accepts(FR))

    def test_revue_avant_calcul_tarifaire(self):
        def doc(i, url, lang):
            return dict(id=i, url=url, lang=lang, date="2026-12-01", extrait="",
                        lat=point()["lat"], lon=point()["lon"])

        def fact(i, url, label, value, status, old=""):
            return dict(document=i, url=url, champ=label, documentaire=value, statut=status,
                        vsf=old, extrait=value, date="2026-12-01", categorie="Correspondance forte")

        docs = [doc(1, EN, "en"), doc(2, FR, "fr"), doc(3, DE, "de")]
        facts = [
            fact(1, EN, "Prix anglais", "8 € par jour", "À contrôler"),
            fact(2, FR, "Stationnement gratuit", "Gratuit", "Confirmation"),
            fact(1, EN, "Capacité EN", "5", "Conflit documentaire"),
            fact(2, FR, "Capacité totale", "10", "Conflit documentaire", "5 dans le document 1"),
            fact(2, FR, "Séjour maximal", "24 h", "Conflit documentaire"),
            fact(2, FR, "Séjour maximal", "22 h", "Conflit documentaire"),
        ]
        info = dict(groupe=8, spot=11, categorie="Correspondance forte", source=EN,
                    commune="Paimpol", nom="Port", documents="1, 2, 3", conflits=4)
        card = dict(info=info, docs=docs, faits=facts)
        data = dict(meta={}, cards=[card], events=[], points=[point(ident=11, group=8, pricing="free")])
        group = revue.build(data)["groups"][0]
        self.assertEqual([d["id"] for d in group["docs"]], [2])
        self.assertEqual(group["info"]["source"], FR)
        self.assertEqual(group["info"]["documents"], "2")
        self.assertEqual(group["info"]["conflits"], 2)
        self.assertEqual(group["tags"]["conflict"], 2)
        self.assertEqual(group["facts"][1]["tag"], "review")
        self.assertEqual(group["facts"][1]["vsf"], "")
        result = tarifs.analyse_group(group, {}, date(2026, 12, 31))
        decisions = result["cibles"][0]["decisions"]
        self.assertEqual(decisions["pricing"]["action"], "conserver")
        self.assertEqual(decisions["charge"]["valeurs"], [])
        self.assertNotIn(EN, json.dumps(group))
        self.assertEqual((len(card["docs"]), card["info"]["conflits"]), (3, 4))

    def test_langue_archivee_et_pistes_du_corpus(self):
        fr = HOST+"/hebergement/parking-port-123456"
        en = HOST+"/en/places/parking-port-123456"
        docs = [dict(id=1, lang="en", url=en), dict(id=2, lang="fr", url=fr)]
        card = dict(info={}, docs=docs, faits=[])
        self.assertEqual(revue.preferred_card(card)["docs"], docs[1:])
        self.assertEqual(revue.preferred_card(dict(card, docs=docs[:1]))["docs"], docs[:1])
        corpus = [dict(d, language=d["lang"], title="Parking", addresses=[{"locality":"Paimpol"}])
                  for d in docs]
        with patch.object(coverage, "iter_documents", return_value=corpus):
            self.assertEqual([r[3]["url"] for r in coverage.web_index()["paimpol"]], [fr])

    def test_fusion_et_relecture_des_anciennes_preuves(self):
        base = dict(origin="fiche", slug="paimpol", lat=48.784329, lon=-3.046314,
                    checked="2026-12-30", sha256="a"*64)
        en = dict(base, title="Harbour", url=EN, services={"water":"Water"})
        fr = dict(base, title="Parking du Port", url=FR, services={"trash":"Poubelle"})
        self.assertEqual(evidence.clusters([en, fr]), [[fr]])
        old = evidence.dossier([en, fr])
        self.assertEqual(evidence.preferred_record(old, {EN}), evidence.dossier([fr]))

    @patch("matching.dossiers.discovery.enabled", return_value=False)
    def test_lot_de_reference_et_anciens_liens(self, _):
        original = json.loads(evidence.TARGET.read_bytes())["records"]
        rows = dossiers.build(inventory())["records"]
        ids = {i for row in rows for i in [row["id"], *row.get("aliases", [])]}
        for spot in original:
            self.assertIn(dossiers.web_id(spot)+"-spot", ids)
        for row in rows:
            for proof in row["proofs"]:
                self.assertFalse(proof["url"].startswith((HOST+"/de/", HOST+"/en/")))

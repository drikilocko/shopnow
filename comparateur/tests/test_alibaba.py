"""Tests hors ligne de la source Alibaba (SearchApi.io)."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import alibaba
from comparateur.sources.alibaba import Alibaba, convertir, note_fournisseur

ECHANTILLON = Path(__file__).parent / "echantillons" / "alibaba.json"


def charger():
    return json.loads(ECHANTILLON.read_text(encoding="utf-8"))


class TestConvertir(unittest.TestCase):
    def setUp(self):
        self.produits = convertir(charger())
        self.par_id = {p.id: p for p in self.produits}

    def test_produit_sans_prix_ignore(self):
        self.assertEqual(len(self.produits), 3)
        self.assertNotIn("1601444555666", self.par_id)

    def test_palier_moq(self):
        p = self.par_id["1601234567890"]
        self.assertEqual(p.source, "alibaba")
        self.assertEqual(p.quantite_min, 10)
        self.assertAlmostEqual(p.prix, 4.5)          # palier 10-499, pas le 3,20 à 2000 pcs
        self.assertEqual(p.devise, "USD")
        self.assertEqual(p.extra["prix_min"], 3.2)
        self.assertEqual(p.extra["prix_max"], 4.5)
        self.assertEqual(len(p.extra["paliers"]), 3)
        self.assertEqual(p.extra["cout_moq"], 45.0)
        self.assertIsNone(p.frais_livraison)

    def test_sans_palier_prix_min(self):
        p = self.par_id["1601111222333"]
        self.assertAlmostEqual(p.prix, 1.85)
        self.assertEqual(p.quantite_min, 1000)
        self.assertTrue(p.url.startswith("https://www.alibaba.com/"))
        self.assertTrue(p.image.startswith("https://"))

    def test_notes_fournisseur(self):
        p = self.par_id["1601234567890"]
        self.assertEqual(p.note, 4.8)
        self.assertEqual(p.nb_avis, 312)
        self.assertEqual(p.extra["note_de"], "fournisseur")
        self.assertEqual(p.vendeur, "Shenzhen Soundwave Technology Co., Ltd.")
        self.assertTrue(p.extra["gold_supplier"])

    def test_sans_avis(self):
        p = self.par_id["1600987654321"]
        self.assertIsNone(p.note)
        self.assertEqual(p.nb_avis, 0)
        self.assertNotIn("note_de", p.extra)

    def test_classement_fiabilite(self):
        pro = self.par_id["1601111222333"].note_vendeur
        bon = self.par_id["1601234567890"].note_vendeur
        faible = self.par_id["1600987654321"].note_vendeur
        for v in (pro, bon, faible):
            self.assertTrue(0 <= v <= 1)
        self.assertGreater(pro, bon)
        self.assertGreater(bon, faible)
        self.assertGreater(pro, 0.95)
        self.assertLess(faible, 0.4)

    def test_entrees_degradees(self):
        self.assertEqual(convertir({}), [])
        self.assertEqual(convertir(None), [])
        self.assertEqual(convertir({"organic_results": [None, 3, {"title": "x"}]}), [])
        self.assertIsNone(note_fournisseur({}))
        ps = convertir({"organic_results": [{"product_id": "1", "title": "T", "price": "€2,50"}]})
        self.assertEqual((ps[0].prix, ps[0].devise, ps[0].quantite_min), (2.5, "EUR", 1))

    def test_moq_texte_seul(self):
        ps = convertir({"organic_results": [
            {"product_id": "9", "title": "T", "extracted_price_min": 1, "minimum_order": "50 pieces"}]})
        self.assertEqual(ps[0].quantite_min, 50)


class TestSource(unittest.TestCase):
    def test_disponibilite(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(Alibaba().disponible())
            self.assertEqual(Alibaba().manquantes(), ["SEARCHAPI_API_KEY"])
        with mock.patch.dict(os.environ, {"SEARCHAPI_API_KEY": "k"}):
            self.assertTrue(Alibaba().disponible())

    def test_rechercher_appel_http(self):
        rep = mock.Mock()
        rep.json.return_value = charger()
        with mock.patch.dict(os.environ, {"SEARCHAPI_API_KEY": "secret"}), \
                mock.patch.object(Alibaba, "get", return_value=rep) as get:
            res = Alibaba().rechercher("wireless earbuds", limite=2)
        self.assertEqual(len(res), 2)
        url, = get.call_args.args
        self.assertEqual(url, alibaba.URL_SEARCHAPI)
        kw = get.call_args.kwargs
        self.assertEqual(kw["params"]["engine"], "alibaba_search")
        self.assertEqual(kw["params"]["q"], "wireless earbuds")
        self.assertEqual(kw["headers"]["Authorization"], "Bearer secret")
        self.assertNotIn("api_key", kw["params"])

    def test_erreur_api(self):
        rep = mock.Mock()
        rep.json.return_value = {"error": "Invalid API key."}
        with mock.patch.dict(os.environ, {"SEARCHAPI_API_KEY": "x"}), \
                mock.patch.object(Alibaba, "get", return_value=rep):
            with self.assertRaises(RuntimeError):
                Alibaba().rechercher("x")

    def test_enregistree(self):
        from comparateur.sources import toutes
        self.assertIn("alibaba", [s.nom for s in toutes()])


if __name__ == "__main__":
    unittest.main()

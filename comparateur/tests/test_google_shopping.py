"""Tests hors ligne de la source Google Shopping (SerpApi). Lancer :
python -m unittest comparateur.tests.test_google_shopping -v
"""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import google_shopping as gs

ECHANTILLON = Path(__file__).parent / "echantillons" / "google_shopping.json"


def charger() -> dict:
    return json.loads(ECHANTILLON.read_text(encoding="utf-8"))


class TestLivraison(unittest.TestCase):
    def test_cas(self):
        cas = [
            ("Free delivery", None, 0.0),
            ("Free delivery by Mon, Jan 5", None, 0.0),
            ("Livraison gratuite", None, 0.0),
            ("+€3.99 delivery", None, 3.99),
            ("+$5.00 shipping", None, 5.0),
            ("+3,99 € de frais de livraison", None, 3.99),
            ("Livraison : 4,99 €", None, 4.99),
            ("Livraison gratuite dès 25 €", 30.0, 0.0),
            ("Livraison gratuite dès 25 €", 10.0, None),
            ("Free delivery over $35", 50.0, 0.0),
            ("Free delivery over $35", 20.0, None),
            ("Delivery by Fri", None, None),
            ("Livraison en 3 jours", None, None),
            ("", None, None),
            (None, None, None),
        ]
        for texte, prix, attendu in cas:
            with self.subTest(texte=texte, prix=prix):
                self.assertEqual(gs.frais_livraison(texte, prix), attendu)


class TestDevise(unittest.TestCase):
    def test_symboles(self):
        self.assertEqual(gs.devise_du_texte("9,49 €", "USD"), "EUR")
        self.assertEqual(gs.devise_du_texte("$58.00", "EUR"), "USD")
        self.assertEqual(gs.devise_du_texte("£12", "EUR"), "GBP")
        self.assertEqual(gs.devise_du_texte("CA$20", "USD"), "CAD")
        self.assertEqual(gs.devise_du_texte("$20", "CAD"), "CAD")
        self.assertEqual(gs.devise_du_texte("12 500 FCFA", "EUR"), "XAF")
        self.assertEqual(gs.devise_du_texte("12.50", "EUR"), "EUR")
        self.assertEqual(gs.devise_du_texte(None, "EUR"), "EUR")


class TestConvertir(unittest.TestCase):
    def setUp(self):
        self.produits = gs.convertir(charger(), "EUR")
        self.par_id = {p.id: p for p in self.produits}

    def test_nombre_et_doublons(self):
        # 6 shopping + 2 inline ; 1 sans prix ignoré, 1 doublon SHEIN ignoré -> 6
        self.assertEqual(len(self.produits), 6)

    def test_shein(self):
        p = self.par_id["13154871562377098121"]
        self.assertEqual(p.source, "google_shopping")
        self.assertEqual(p.prix, 9.49)
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.prix_barre, 15.99)
        self.assertEqual(p.frais_livraison, 0.0)
        self.assertEqual(p.note, 4.4)
        self.assertEqual(p.nb_avis, 1873)
        self.assertEqual(p.vendeur, "SHEIN")
        self.assertEqual(p.extra["boutique"], "SHEIN")
        self.assertTrue(p.image.startswith("https://serpapi.com/"))
        self.assertIn("google.com", p.url)

    def test_prix_milliers_et_frais(self):
        p = self.par_id["4806548417934829233"]
        self.assertEqual(p.prix, 1149.0)
        self.assertEqual(p.frais_livraison, 4.99)
        self.assertIsNone(p.prix_barre)

    def test_seuil_non_atteint(self):
        p = self.par_id["9876543210123456789"]
        self.assertIsNone(p.frais_livraison)
        self.assertEqual(p.vendeur, "Temu")

    def test_champs_manquants(self):
        p = self.par_id["1111222233334444555"]
        self.assertIsNone(p.note)
        self.assertIsNone(p.nb_avis)
        self.assertIsNone(p.frais_livraison)
        self.assertEqual(p.extra["etat"], "reconditionné")

    def test_inline_lien_direct_et_dollar(self):
        p = next(p for p in self.produits if p.vendeur == "Fnac.com")
        self.assertEqual(p.devise, "USD")
        self.assertEqual(p.url, "https://www.fnac.com/a19000000/Sony-WF-C510")
        self.assertTrue(p.id.startswith("gs-"))

    def test_categorized(self):
        data = {"categorized_shopping_results": [
            {"title": "Populaires", "shopping_results": [
                {"title": "Robe été", "extracted_price": 12, "price": "12,00 €", "source": "SHEIN"}]}]}
        out = gs.convertir(data, "EUR")
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].vendeur, "SHEIN")

    def test_vide_et_bruit(self):
        self.assertEqual(gs.convertir({}, "EUR"), [])
        self.assertEqual(gs.convertir({"shopping_results": None}, "EUR"), [])
        self.assertEqual(gs.convertir({"shopping_results": ["x", {"title": "t", "price": "gratuit"}]}, "EUR"), [])

    def test_compatible_score(self):
        from comparateur.score import noter
        notes = noter("ecouteurs bluetooth", gs.convertir(charger(), "EUR"))
        self.assertTrue(notes)
        self.assertEqual(max(p.score for p in notes), 100.0)


class TestSource(unittest.TestCase):
    def test_metadonnees(self):
        s = gs.GoogleShopping()
        self.assertEqual(s.nom, "google_shopping")
        self.assertEqual(s.variables_env, ("SERPAPI_KEY",))
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(s.disponible())

    def test_rechercher_sans_reseau(self):
        s = gs.GoogleShopping()
        rep = mock.Mock()
        rep.json.return_value = charger()
        with mock.patch.dict(os.environ, {"SERPAPI_KEY": "test"}, clear=True), \
                mock.patch.object(s, "get", return_value=rep) as get:
            out = s.rechercher("ecouteurs bluetooth", limite=3)
        self.assertEqual(len(out), 3)
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["engine"], "google_shopping")
        self.assertEqual(params["gl"], "fr")
        self.assertEqual(params["hl"], "fr")

    def test_aucun_resultat_et_erreur(self):
        s = gs.GoogleShopping()
        rep = mock.Mock()
        with mock.patch.dict(os.environ, {"SERPAPI_KEY": "test"}, clear=True), \
                mock.patch.object(s, "get", return_value=rep):
            rep.json.return_value = {"error": "Google hasn't returned any results for this query."}
            self.assertEqual(s.rechercher("zzzz"), [])
            rep.json.return_value = {"error": "Invalid API key."}
            with self.assertRaises(RuntimeError):
                s.rechercher("zzzz")


if __name__ == "__main__":
    unittest.main()

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import shein
from comparateur.sources.shein import Shein, convertir

ECHANTILLON = Path(__file__).parent / "echantillons" / "shein.json"


def charger():
    return json.loads(ECHANTILLON.read_text(encoding="utf-8"))


class TestConvertirSearchApi(unittest.TestCase):
    def setUp(self):
        self.produits = convertir(charger())

    def test_nombre_et_dedoublonnage(self):
        # 5 items : 1 doublon, 1 sans prix -> 3 produits
        self.assertEqual([p.id for p in self.produits], ["566522684", "31204455", "40011223"])

    def test_champs_complets(self):
        p = self.produits[0]
        self.assertEqual(p.source, "shein")
        self.assertEqual(p.titre, "SHEIN EZwear High Waist Wide Leg Jeans")
        self.assertEqual(p.prix, 10.99)
        self.assertEqual(p.devise, "USD")
        self.assertEqual(p.prix_barre, 23.28)
        self.assertEqual(p.note, 4.19)
        self.assertEqual(p.nb_avis, 153)
        self.assertEqual(p.nb_ventes, 2200)
        self.assertTrue(p.url.endswith("-p-566522684.html"))
        self.assertTrue(p.image.startswith("https://img.ltwebstatic.com/"))
        self.assertIsNone(p.frais_livraison)
        self.assertEqual(p.extra["remise_pct"], 53)
        self.assertEqual(p.extra["boutique_id"], "4566000257")

    def test_champs_manquants(self):
        p = self.produits[2]
        self.assertIsNone(p.note)
        self.assertIsNone(p.nb_avis)
        self.assertIsNone(p.image)
        self.assertIsNone(p.prix_barre)  # prix barré = prix -> ignoré

    def test_entrees_invalides(self):
        self.assertEqual(convertir({}), [])
        self.assertEqual(convertir(None), [])
        self.assertEqual(convertir({"organic_results": None}), [])
        self.assertEqual(convertir({"organic_results": ["x", 3, {}]}), [])


class TestConvertirApify(unittest.TestCase):
    def test_champs_shein_bruts(self):
        items = [{
            "goods_id": 123, "goods_name": "Robe fleurie",
            "salePrice": {"amount": "9.50", "amountWithSymbol": "9,50€"},
            "retailPrice": {"amount": "19.00"}, "currency": "eur",
            "goods_img": "//img.ltwebstatic.com/a.jpg", "comment_num": "1,2k",
            "comment_rank_average": "4.7", "goods_url_name": "/Robe-fleurie-p-123.html",
        }]
        p = convertir(items, domaine="fr.shein.com")[0]
        self.assertEqual((p.id, p.prix, p.prix_barre, p.devise), ("123", 9.5, 19.0, "EUR"))
        self.assertEqual(p.nb_avis, 1200)
        self.assertEqual(p.note, 4.7)
        self.assertEqual(p.image, "https://img.ltwebstatic.com/a.jpg")
        self.assertEqual(p.url, "https://fr.shein.com/Robe-fleurie-p-123.html")


class FauxReponse:
    def __init__(self, donnees):
        self._d = donnees

    def json(self):
        return self._d


class TestSource(unittest.TestCase):
    def test_variables_selon_fournisseur(self):
        with mock.patch.dict(os.environ, {"SHEIN_FOURNISSEUR": ""}, clear=False):
            self.assertEqual(Shein().variables_env, ("SEARCHAPI_API_KEY",))
        with mock.patch.dict(os.environ, {"SHEIN_FOURNISSEUR": "apify"}, clear=False):
            self.assertEqual(Shein().variables_env, ("APIFY_TOKEN",))

    def test_rechercher_searchapi(self):
        env = {"SHEIN_FOURNISSEUR": "searchapi", "SEARCHAPI_API_KEY": "cle-test", "SHEIN_DOMAINE": ""}
        with mock.patch.dict(os.environ, env, clear=False):
            src = Shein()
            self.assertTrue(src.disponible())
            with mock.patch.object(Shein, "get", return_value=FauxReponse(charger())) as g:
                res = src.rechercher("jeans", limite=2)
        self.assertEqual(len(res), 2)
        url, = g.call_args.args
        self.assertEqual(url, shein.URL_SEARCHAPI)
        self.assertEqual(g.call_args.kwargs["params"]["engine"], "shein_search")
        self.assertEqual(g.call_args.kwargs["params"]["q"], "jeans")
        self.assertEqual(g.call_args.kwargs["headers"]["Authorization"], "Bearer cle-test")

    def test_erreur_fournisseur(self):
        with mock.patch.dict(os.environ, {"SHEIN_FOURNISSEUR": "searchapi", "SEARCHAPI_API_KEY": "x"}):
            with mock.patch.object(Shein, "get", return_value=FauxReponse({"error": "Invalid API key"})):
                with self.assertRaises(RuntimeError):
                    Shein().rechercher("jeans")

    def test_requete_trop_courte(self):
        self.assertEqual(Shein().rechercher("a"), [])


if __name__ == "__main__":
    unittest.main()

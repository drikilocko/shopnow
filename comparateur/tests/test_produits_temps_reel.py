"""Tests hors ligne de la source OpenWeb Ninja Real-Time Product Search."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import produits_temps_reel as prt

ECHANTILLON = Path(__file__).parent / "echantillons" / "produits_temps_reel.json"

# Ancienne forme (v1, RapidAPI /search) : data est une liste, l'offre est imbriquée.
V1 = {
    "status": "OK",
    "request_id": "abc",
    "data": [
        {
            "product_id": "4555136544950033301",
            "product_title": "Nike Men's Dunk Low Retro",
            "product_photos": ["https://exemple/1.jpg"],
            "product_rating": 4.6,
            "product_num_reviews": "1,948",
            "typical_price_range": ["$90", "$140"],
            "offer": {
                "offer_id": "8835386203856143595",
                "offer_page_url": "https://www.nike.com/t/dunk-low",
                "price": "$115.00",
                "original_price": "$130.00",
                "shipping": "+$5.99 delivery",
                "store_name": "Nike",
                "store_rating": "4.6/5",
                "product_condition": "NEW",
            },
        },
        {"product_title": "Sans offre ni prix"},
        "pas un dict",
    ],
}


class TestConvertirV2(unittest.TestCase):
    def setUp(self):
        self.produits = prt.convertir(json.loads(ECHANTILLON.read_text(encoding="utf-8")), pays="fr")

    def test_ignore_sans_prix(self):
        self.assertEqual(len(self.produits), 3)

    def test_premier_produit(self):
        p = self.produits[0]
        self.assertEqual(p.source, "produits_temps_reel")
        self.assertTrue(p.titre.startswith("Soundcore"))
        self.assertEqual(p.prix, 19.99)
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.prix_barre, 29.99)
        self.assertEqual(p.frais_livraison, 0.0)
        self.assertEqual(p.note, 4.5)
        self.assertEqual(p.nb_avis, 18234)
        self.assertEqual(p.vendeur, "Amazon.fr")
        self.assertEqual(p.extra["boutique"], "Amazon.fr")
        self.assertTrue(p.image.startswith("https://"))
        self.assertIn("google.com", p.url)

    def test_livraison_payante_et_champs_manquants(self):
        self.assertEqual(self.produits[1].prix, 229.0)
        self.assertEqual(self.produits[1].frais_livraison, 4.99)
        self.assertIsNone(self.produits[1].prix_barre)
        p = self.produits[2]
        self.assertIsNone(p.image)
        self.assertIsNone(p.note)
        self.assertIsNone(p.nb_avis)
        self.assertIsNone(p.frais_livraison)


class TestConvertirV1(unittest.TestCase):
    def test_offre_imbriquee(self):
        ps = prt.convertir(V1, pays="us")
        self.assertEqual(len(ps), 1)
        p = ps[0]
        self.assertEqual(p.prix, 115.0)
        self.assertEqual(p.devise, "USD")
        self.assertEqual(p.prix_barre, 130.0)
        self.assertEqual(p.frais_livraison, 5.99)
        self.assertEqual(p.url, "https://www.nike.com/t/dunk-low")
        self.assertEqual(p.nb_avis, 1948)
        self.assertAlmostEqual(p.note_vendeur, 0.92)
        self.assertEqual(p.extra["etat"], "NEW")


class TestRobustesse(unittest.TestCase):
    def test_entrees_vides(self):
        for vide in (None, {}, {"data": None}, {"data": {}}, {"status": "ERROR", "error": "x"}, []):
            self.assertEqual(prt.convertir(vide), [])

    def test_devises(self):
        self.assertEqual(prt.devise_du_prix("15 000 FCFA", "cm"), "XAF")
        self.assertEqual(prt.devise_du_prix("$12", "ca"), "CAD")
        self.assertEqual(prt.devise_du_prix("$12", "fr"), "USD")
        self.assertEqual(prt.devise_du_prix("£9.99", "fr"), "GBP")
        self.assertEqual(prt.devise_du_prix("₦25,000", "ng"), "NGN")
        self.assertEqual(prt.devise_du_prix(None, "cm"), "XAF")


class TestSource(unittest.TestCase):
    def test_disponible_avec_une_seule_cle(self):
        s = prt.ProduitsTempsReel()
        with mock.patch.dict(os.environ, {"OPENWEBNINJA_API_KEY": "", "RAPIDAPI_KEY": ""}):
            self.assertFalse(s.disponible())
            self.assertTrue(s.manquantes())
        with mock.patch.dict(os.environ, {"OPENWEBNINJA_API_KEY": "k", "RAPIDAPI_KEY": ""}):
            self.assertTrue(s.disponible())
            self.assertEqual(s.manquantes(), [])

    def _reponse(self):
        r = mock.Mock()
        r.json.return_value = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        return r

    def test_appel_direct(self):
        s = prt.ProduitsTempsReel()
        with mock.patch.dict(os.environ, {"OPENWEBNINJA_API_KEY": "k", "PRODUITS_TR_PAYS": "fr"}), \
                mock.patch.object(s, "get", return_value=self._reponse()) as get:
            ps = s.rechercher("ecouteurs bluetooth", limite=2)
        self.assertEqual(len(ps), 2)
        url = get.call_args.args[0]
        kw = get.call_args.kwargs
        self.assertEqual(url, prt.URL_DIRECTE)
        self.assertEqual(kw["headers"], {"x-api-key": "k"})
        self.assertEqual(kw["params"]["q"], "ecouteurs bluetooth")
        self.assertEqual(kw["params"]["country"], "fr")
        self.assertEqual(kw["params"]["limit"], 2)

    def test_appel_rapidapi(self):
        s = prt.ProduitsTempsReel()
        with mock.patch.dict(os.environ, {"OPENWEBNINJA_API_KEY": "", "RAPIDAPI_KEY": "r"}), \
                mock.patch.object(s, "get", return_value=self._reponse()) as get:
            s.rechercher("x", limite=500)
        self.assertEqual(get.call_args.args[0], "https://real-time-product-search.p.rapidapi.com/search-v2")
        h = get.call_args.kwargs["headers"]
        self.assertEqual(h["X-RapidAPI-Key"], "r")
        self.assertEqual(h["X-RapidAPI-Host"], prt.HOTE_RAPIDAPI)
        self.assertEqual(get.call_args.kwargs["params"]["limit"], 120)


if __name__ == "__main__":
    unittest.main()

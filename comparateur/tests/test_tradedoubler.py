"""Tests hors ligne de la source Tradedoubler (aucun appel réseau)."""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

import requests

from comparateur.sources import tradedoubler
from comparateur.sources.tradedoubler import ErreurTradedoubler, Tradedoubler, convertir

ECHANTILLON = Path(__file__).parent / "echantillons" / "tradedoubler.json"


class _Rep:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d


class TestConvertir(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prods = convertir(json.loads(ECHANTILLON.read_text(encoding="utf-8")))

    def test_nombre_et_rupture_ecartee(self):
        self.assertEqual([p.id for p in self.prods], ["519de2b6e4b00d36c4c7e7c0", "bal9"])

    def test_offre_complete(self):
        p = self.prods[0]
        self.assertEqual(p.source, "tradedoubler")
        self.assertEqual(p.titre, "Aspirateur robot Xiaomi S10")
        self.assertEqual(p.prix, 229.99)                    # prix le plus récent
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.frais_livraison, 0.0)            # « Gratuit »
        self.assertTrue(p.url.startswith("https://pdt.tradedoubler.com/click"))
        self.assertEqual(p.vendeur, "Cdiscount FR")
        self.assertEqual(p.extra["boutique"], "Cdiscount FR")
        self.assertEqual(p.extra["domaine"], "www.cdiscount.com")   # tiré de url(...)
        self.assertEqual(p.extra["marque"], "Xiaomi")
        self.assertEqual(p.extra["ean"], "6934177789123")
        self.assertTrue(p.image.startswith("https://www.cdiscount.com/"))

    def test_source_product_url_et_prix_virgule(self):
        p = self.prods[1]
        self.assertEqual(p.prix, 149.9)
        self.assertEqual(p.frais_livraison, 5.9)
        self.assertEqual(p.extra["domaine"], "www.boulanger.com")

    def test_vide(self):
        self.assertEqual(convertir({}), [])
        self.assertEqual(convertir(None), [])


class TestSource(unittest.TestCase):
    ENV = {"TRADEDOUBLER_JETON": "a" * 40, "TRADEDOUBLER_FLUX": "8976, 9100,abc"}

    def test_attributs(self):
        s = Tradedoubler()
        self.assertEqual((s.nom, s.cout, s.marches, s.delai), ("tradedoubler", "gratuit", ("fr",), 6))
        with mock.patch.dict(os.environ, {"TRADEDOUBLER_JETON": "x"}, clear=True):
            self.assertFalse(s.disponible())
        with mock.patch.dict(os.environ, self.ENV, clear=True):
            self.assertTrue(s.disponible())

    def test_requete(self):
        data = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        with mock.patch.dict(os.environ, self.ENV, clear=True), \
             mock.patch.object(tradedoubler.requests, "get", return_value=_Rep(data)) as get:
            prods = Tradedoubler().rechercher("robot; aspirateur", limite=1)
        self.assertEqual(len(prods), 1)
        args, kw = get.call_args
        self.assertEqual(args[0], "https://api.tradedoubler.com/1.0/products.json"
                                  ";q=robot%3B%20aspirateur;fid=8976,9100;limit=1")
        self.assertNotIn("a" * 40, args[0])                 # jeton seulement dans params
        self.assertEqual(kw["params"], {"token": "a" * 40})

    def test_flux_invalide(self):
        with mock.patch.dict(os.environ, {"TRADEDOUBLER_JETON": "x", "TRADEDOUBLER_FLUX": "abc"}, clear=True), \
             mock.patch.object(tradedoubler.requests, "get") as get:
            with self.assertRaises(ErreurTradedoubler):
                Tradedoubler().rechercher("robot")
        get.assert_not_called()

    def test_erreur_reseau_sans_jeton(self):
        err = requests.ConnectionError(f"https://api.tradedoubler.com/...?token={'a' * 40}")
        with mock.patch.dict(os.environ, self.ENV, clear=True), \
             mock.patch.object(tradedoubler.requests, "get", side_effect=err):
            with self.assertRaises(ErreurTradedoubler) as cm:
                Tradedoubler().rechercher("robot")
        self.assertNotIn("a" * 40, str(cm.exception))

    def test_429(self):
        with mock.patch.dict(os.environ, self.ENV, clear=True), \
             mock.patch.object(tradedoubler.requests, "get", return_value=_Rep({}, 429)):
            with self.assertRaises(ErreurTradedoubler) as cm:
                Tradedoubler().rechercher("robot")
        self.assertIn("429", str(cm.exception))


if __name__ == "__main__":
    unittest.main()

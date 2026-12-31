"""Tests hors ligne de la source Kelkoo (aucun appel réseau)."""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import kelkoo
from comparateur.sources.kelkoo import ErreurKelkoo, Kelkoo, convertir

ECHANTILLON = Path(__file__).parent / "echantillons" / "kelkoo.json"


class _Rep:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d


class TestConvertir(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prods = convertir(json.loads(ECHANTILLON.read_text(encoding="utf-8")))

    def test_nombre_et_indisponibles_ecartes(self):
        self.assertEqual([p.id for p in self.prods], ["7701b65469b409bcba9272e6be514c6d", "a1b2c3"])

    def test_offre_complete(self):
        p = self.prods[0]
        self.assertEqual(p.source, "kelkoo")
        self.assertEqual(p.prix, 79.99)
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.prix_barre, 129.99)
        self.assertEqual(p.frais_livraison, 0.0)
        self.assertTrue(p.url.startswith("https://fr-go.kelkoogroup.net/"))   # lien payé, visible
        self.assertEqual(p.vendeur, "Cdiscount")
        self.assertEqual(p.extra["boutique"], "Cdiscount")
        self.assertEqual(p.extra["domaine"], "www.cdiscount.com")
        self.assertIn("width=800", p.image)                                  # zoomUrl préféré
        self.assertEqual(p.extra["marque"], "Sony")
        self.assertEqual(p.extra["ean"], "4548736142268")
        self.assertTrue(p.extra["lien_affilie"])

    def test_symbole_devise_et_image_url(self):
        p = self.prods[1]
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.frais_livraison, 4.99)
        self.assertEqual(p.image, "https://images.fnac-static.com/sony.jpg")
        self.assertEqual(p.extra["domaine"], "www.fnac.com")
        self.assertIsNone(p.prix_barre)

    def test_vide(self):
        self.assertEqual(convertir({}), [])
        self.assertEqual(convertir(None), [])


class TestSource(unittest.TestCase):
    ENV = {"KELKOO_JETON": "JWT123"}

    def test_attributs(self):
        s = Kelkoo()
        self.assertEqual((s.nom, s.cout, s.marches, s.delai), ("kelkoo", "gratuit", ("fr",), 6))
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(s.disponible())
        with mock.patch.dict(os.environ, self.ENV, clear=True):
            self.assertTrue(s.disponible())

    def test_requete(self):
        data = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        with mock.patch.dict(os.environ, self.ENV, clear=True), \
             mock.patch.object(kelkoo.requests, "get", return_value=_Rep(data)) as get:
            prods = Kelkoo().rechercher("casque sony", limite=500)
        self.assertEqual(len(prods), 2)
        args, kw = get.call_args
        self.assertEqual(args[0], "https://api.kelkoogroup.net/publisher/shopping/v2/search/offers")
        self.assertEqual(kw["params"], {"country": "fr", "query": "casque sony", "pageSize": "99"})
        self.assertEqual(kw["headers"]["Authorization"], "Bearer JWT123")

    def test_requete_vide(self):
        with mock.patch.object(kelkoo.requests, "get") as get:
            self.assertEqual(Kelkoo().rechercher("  "), [])
        get.assert_not_called()

    def test_429(self):
        with mock.patch.dict(os.environ, self.ENV, clear=True), \
             mock.patch.object(kelkoo.requests, "get", return_value=_Rep({}, 429)):
            with self.assertRaises(ErreurKelkoo) as cm:
                Kelkoo().rechercher("casque")
        self.assertIn("429", str(cm.exception))
        self.assertIn("trop de requêtes", str(cm.exception))

    def test_401_sans_jeton_dans_message(self):
        with mock.patch.dict(os.environ, self.ENV, clear=True), \
             mock.patch.object(kelkoo.requests, "get", return_value=_Rep({}, 401)):
            with self.assertRaises(ErreurKelkoo) as cm:
                Kelkoo().rechercher("casque")
        self.assertNotIn("JWT123", str(cm.exception))


if __name__ == "__main__":
    unittest.main()

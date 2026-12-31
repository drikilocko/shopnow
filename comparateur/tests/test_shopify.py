"""Tests hors ligne de la source Boutiques Shopify (aucun appel réseau)."""
from __future__ import annotations

import copy
import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

import requests

from comparateur.sources import shopify
from comparateur.sources.shopify import Shopify, categories_de, charger_boutiques, choisir_boutiques, convertir

ECHANTILLON = Path(__file__).parent / "echantillons" / "shopify_suggest.json"
UGREEN = {"domaine": "fr.ugreen.com", "nom": "UGREEN", "categories": ["electronique", "chargeurs"]}


def _donnees():
    return json.loads(ECHANTILLON.read_text(encoding="utf-8"))


class _Rep:
    def __init__(self, data=None, status=200, ctype="application/json; charset=utf-8"):
        self._d, self.status_code = data, status
        self.headers = {"content-type": ctype}
        self.text = "" if data is None else json.dumps(data)

    def json(self):
        if self._d is None:
            raise ValueError("pas de JSON")
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)


class TestConvertir(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prods = convertir(_donnees(), UGREEN)

    def test_nombre(self):
        self.assertEqual(len(self.prods), 4)

    def test_premier(self):
        p = self.prods[0]
        self.assertEqual(p.source, "shopify")
        self.assertTrue(p.id.startswith("fr.ugreen.com:"))
        self.assertEqual(p.titre, "UGREEN Nexode Chargeur de Voyage 65 W 3 ports")
        self.assertEqual(p.prix, 25.99)                  # chaîne décimale, pas des centimes
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.prix_barre, 32.99)            # compare_at_price_min, pas _max
        self.assertEqual(p.vendeur, "UGREEN")
        self.assertEqual(p.extra["boutique"], "UGREEN")
        self.assertEqual(p.extra["marque"], "UGREEN")
        self.assertEqual(p.extra["prix_min"], 25.99)
        self.assertEqual(p.extra["prix_max"], 54.99)
        self.assertEqual(p.extra["remise_pct"], 21)
        self.assertIsNone(p.note)
        self.assertIsNone(p.frais_livraison)

    def test_url_absolue_sans_suivi(self):
        p = self.prods[0]
        self.assertEqual(p.url, "https://fr.ugreen.com/products/ugreen-nexode-chargeur-65w-usb-c-rapide-3-ports"
                         "?variant=48554683597120")
        self.assertNotIn("_psq", self.prods[3].url)
        self.assertIn("variant=", self.prods[3].url)    # le paramètre utile est gardé

    def test_image_boutique_redimensionnee(self):
        for p in self.prods:
            self.assertTrue(p.image.startswith("https://cdn.shopify.com/"), p.image)
            self.assertTrue(p.image.endswith("&width=400"), p.image)

    def test_cas_limites(self):
        d = _donnees()
        ps = d["resources"]["results"]["products"]
        ps[0]["available"] = False                            # indisponible : écarté
        ps[1]["price"] = "9999999.99"                         # prix bouche-trou : écarté
        ps[2]["image"] = None
        ps[2]["featured_image"] = {"url": "//www.x.fr/cdn/shop/files/a.jpg"}
        ps[3]["compare_at_price_min"] = "0.00"
        extra = copy.deepcopy(ps[3])
        extra.update(price=1299, url=None, handle="h", id=None, image=None, featured_image=None)
        ps.append(extra)                                      # prix entier = centimes (/products/x.js)
        out = convertir(d, {"domaine": "www.x.fr", "chemin": "/fr", "nom": "X"})
        self.assertEqual(len(out), 3)
        self.assertEqual(out[0].image, "https://www.x.fr/cdn/shop/files/a.jpg?width=400")
        self.assertIsNone(out[1].prix_barre)
        self.assertEqual(out[2].prix, 12.99)
        self.assertEqual(out[2].url, "https://www.x.fr/fr/products/h")
        self.assertIsNone(out[2].image)
        self.assertEqual(out[2].id, "www.x.fr:h")

    def test_filtre_pertinence(self):
        self.assertEqual(len(convertir(_donnees(), UGREEN, "chargeur")), 4)
        self.assertEqual(len(convertir(_donnees(), UGREEN, "robe")), 0)

    def test_vide(self):
        self.assertEqual(convertir({}, "a.fr"), [])
        self.assertEqual(convertir(None, "a.fr"), [])
        self.assertEqual(convertir({"resources": {"results": {}}}, "a.fr"), [])


class TestBoutiques(unittest.TestCase):
    def test_fichier(self):
        bs = charger_boutiques()
        self.assertGreaterEqual(len(bs), 15)
        for b in bs:
            self.assertTrue(b["domaine"] and "/" not in b["domaine"])
            self.assertTrue(b["categories"])

    def test_env(self):
        with mock.patch.dict(os.environ, {"SHOPIFY_BOUTIQUES": "https://shop.exemple.fr/fr-fr/, fr.ugreen.com"}):
            bs = charger_boutiques()
        ajout = [b for b in bs if b.get("ajoutee")]
        self.assertEqual(len(ajout), 1)                       # fr.ugreen.com déjà connu
        self.assertEqual(ajout[0]["domaine"], "shop.exemple.fr")
        self.assertEqual(ajout[0]["chemin"], "/fr-fr")

    def test_categories(self):
        self.assertEqual(categories_de("Écouteurs sans fil"), {"audio"})
        self.assertIn("coques", categories_de("coque iphone 15"))
        self.assertIn("luminaires", categories_de("lampe"))
        self.assertEqual(categories_de("xyzzy"), set())

    def test_choix(self):
        bs = charger_boutiques()
        audio = choisir_boutiques(bs, "écouteurs")
        self.assertTrue(audio and all("audio" in b["categories"] for b in audio))
        self.assertLessEqual(len(choisir_boutiques(bs, "xyzzy", 5)), 5)


class TestRechercher(unittest.TestCase):
    def setUp(self):
        self.src = Shopify()
        self.boutiques = [
            {"domaine": "a.fr", "chemin": "", "nom": "A", "categories": [], "devise": "EUR"},
            {"domaine": "b.fr", "chemin": "", "nom": "B", "categories": [], "devise": "EUR"},
            {"domaine": "c.fr", "chemin": "", "nom": "C", "categories": [], "devise": "EUR"},
        ]
        p = mock.patch.object(shopify, "charger_boutiques", return_value=self.boutiques)
        p.start()
        self.addCleanup(p.stop)

    def _get(self, url, **kw):
        self.appels.append(url)
        if "a.fr" in url:
            return _Rep(_donnees())
        if "b.fr" in url:
            return _Rep(status=429, ctype="text/html")
        return _Rep(ctype="text/html")                        # page HTML : défi anti-robot

    def test_fusion_et_pause(self):
        self.appels = []
        self.assertTrue(self.src.disponible())
        with mock.patch.object(self.src._session, "get", side_effect=self._get):
            out = self.src.rechercher("chargeur", limite=3)
            self.assertEqual(len(out), 3)
            self.assertEqual({p.vendeur for p in out}, {"A"})
            self.assertEqual(self.src.dernier_bilan["repondu"], 1)
            self.assertTrue(self.src._en_pause("b.fr"))
            self.assertTrue(self.src._en_pause("c.fr"))
            self.assertFalse(self.src._en_pause("a.fr"))
            self.appels.clear()
            self.src.rechercher("chargeur")
            self.assertEqual(len(self.appels), 1)             # b et c laissées tranquilles 1 h
            self.assertIn("a.fr/search/suggest.json", self.appels[0])

    def test_pause_globale(self):
        boutiques = [dict(self.boutiques[1], domaine=f"z{i}.fr") for i in range(4)]
        with mock.patch.object(shopify, "charger_boutiques", return_value=boutiques), \
             mock.patch.object(self.src._session, "get", return_value=_Rep(status=429, ctype="text/html")) as g:
            self.assertEqual(self.src.rechercher("chargeur"), [])
            self.assertGreater(self.src._pause_globale, time.time())
            g.reset_mock()
            self.src.rechercher("autre chose")
            g.assert_not_called()

    def test_tour_de_role(self):
        def get(url, **kw):
            return _Rep(_donnees())
        with mock.patch.object(self.src._session, "get", side_effect=get):
            out = self.src.rechercher("chargeur", limite=6)
        self.assertEqual([p.vendeur for p in out[:3]].count("A"), 1)   # une par boutique au 1er tour
        self.assertEqual(len(out), 6)

    def test_robots_pour_boutique_ajoutee(self):
        b = dict(self.boutiques[0], ajoutee=True)
        robots = _Rep(ctype="text/plain")
        robots._d, robots.text = None, "User-agent: *\nDisallow: /search\n"
        with mock.patch.object(shopify, "charger_boutiques", return_value=[b]), \
             mock.patch.object(self.src._session, "get", return_value=robots) as g:
            self.assertEqual(self.src.rechercher("chargeur"), [])
        self.assertEqual(g.call_count, 1)                     # seulement robots.txt

    def test_requete_vide(self):
        with mock.patch.object(self.src._session, "get") as g:
            self.assertEqual(self.src.rechercher("  "), [])
        g.assert_not_called()

    def test_attributs(self):
        self.assertEqual(Shopify.nom, "shopify")
        self.assertEqual(Shopify.variables_env, ())
        self.assertEqual(Shopify.cout, "gratuit")
        self.assertEqual(Shopify.marches, ("fr",))
        self.assertEqual(Shopify.delai, 5)


if __name__ == "__main__":
    unittest.main()

"""Tests hors ligne de la source WooCommerce (Store API) — aucun appel réseau."""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import woocommerce
from comparateur.sources.woocommerce import WooCommerce, charger_boutiques, convertir, pertinent

ECHANTILLON = Path(__file__).parent / "echantillons" / "woocommerce_store_api.json"
DATA = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
MDF = {"domaine": "www.marques-de-france.fr", "nom": "Marques de France"}
LFT = {"domaine": "lafrenchtouch.co", "nom": "La French Touch"}
SH = {"domaine": "surplushector.fr", "nom": "Surplus Hector"}


class _Rep:
    def __init__(self, data, status=200, ct="application/json; charset=UTF-8"):
        self._d, self.status_code, self.headers = data, status, {"content-type": ct}

    def json(self):
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise woocommerce.requests.HTTPError(str(self.status_code))


class TestConvertir(unittest.TestCase):
    def test_coque_externe(self):
        prods = convertir(DATA["www.marques-de-france.fr"], MDF)
        self.assertEqual(len(prods), 2)
        p = prods[0]
        self.assertEqual(p.source, "woocommerce")
        self.assertEqual(p.id, "marques-de-france.fr:276416")
        self.assertEqual(p.prix, 47.0)                         # "4700" en centimes
        self.assertEqual(p.devise, "EUR")
        self.assertIsNone(p.prix_barre)
        self.assertNotIn("&#8211;", p.titre)
        self.assertIn("–", p.titre)
        self.assertEqual(p.vendeur, "Marques de France")
        self.assertEqual(p.extra["boutique"], "Marques de France")
        self.assertEqual(p.extra["domaine"], "marques-de-france.fr")
        self.assertTrue(p.image.startswith("https://www.marques-de-france.fr/wp-content/uploads/"))
        self.assertTrue(p.url.startswith("https://www.marques-de-france.fr/produit/"))
        self.assertIn("laruedesartisans.com", p.extra["lien_marque"])
        self.assertNotIn("&#038;", p.extra["lien_marque"])
        self.assertIsNone(p.note)                               # 0 avis -> pas de note
        self.assertIsNone(p.nb_avis)
        self.assertIn("Coques smartphones", p.extra["categories"])

    def test_note_et_avis(self):
        p, sans = convertir(DATA["lafrenchtouch.co"], LFT)
        self.assertEqual(p.prix, 24.99)
        self.assertEqual(p.note, 5.0)
        self.assertEqual(p.nb_avis, 6)
        self.assertNotIn("\u200b", p.titre)
        self.assertIsNone(sans.note)
        self.assertNotIn("\u200b", sans.image)                  # URL ré-encodée (%E2%80%8B)

    def test_promo_variable_rupture(self):
        prods = convertir(DATA["surplushector.fr"], SH)
        self.assertEqual(len(prods), 2)                         # le produit en rupture est écarté
        promo, var = prods
        self.assertEqual(promo.prix, 199.0)
        self.assertEqual(promo.prix_barre, 212.0)
        self.assertEqual(promo.extra["remise_pct"], 6)
        self.assertEqual(var.prix, 109.0)
        self.assertTrue(var.extra["prix_a_partir_de"])
        self.assertEqual(var.extra["prix_max"], 149.0)

    def test_robuste(self):
        self.assertEqual(convertir(None, MDF), [])
        self.assertEqual(convertir({"code": "rest_no_route"}, MDF), [])
        brut = [{"id": 1, "name": "X", "permalink": "https://a.fr/p/x",
                 "prices": {"price": "0", "currency_code": "EUR", "currency_minor_unit": 2}},
                {"id": 2, "name": "Yen", "permalink": "https://a.fr/p/y", "images": [],
                 "prices": {"price": "1500", "currency_code": "JPY", "currency_minor_unit": 0}}]
        prods = convertir(brut, {"domaine": "a.fr"})
        self.assertEqual([p.prix for p in prods], [1500.0])
        self.assertIsNone(prods[0].image)
        self.assertEqual(prods[0].vendeur, "a.fr")


class TestPertinence(unittest.TestCase):
    def test_filtre(self):
        coque = convertir(DATA["www.marques-de-france.fr"], MDF)[0]
        self.assertTrue(pertinent(coque, "coque iphone"))
        self.assertTrue(pertinent(coque, "coques"))
        self.assertFalse(pertinent(coque, "robe"))
        sac = convertir(DATA["lafrenchtouch.co"], LFT)[0]
        self.assertTrue(pertinent(sac, "sacs"))
        self.assertTrue(pertinent(sac, "SAC"))


class TestBoutiques(unittest.TestCase):
    def test_liste_et_env(self):
        with mock.patch.dict(os.environ, {"WOOCOMMERCE_BOUTIQUES": "nouvelle.fr|Nouvelle, www.meo.fr"}):
            liste = charger_boutiques()
        doms = [b["domaine"] for b in liste]
        self.assertGreaterEqual(len(doms), 12)
        self.assertIn("nouvelle.fr", doms)
        self.assertEqual(doms.count("www.meo.fr"), 1)          # pas de doublon
        self.assertEqual([b for b in liste if b["domaine"] == "nouvelle.fr"][0]["nom"], "Nouvelle")


class TestRechercher(unittest.TestCase):
    def setUp(self):
        self.src = WooCommerce()
        self.boutiques = [MDF, LFT, SH, {"domaine": "bloquee.fr", "nom": "Bloquée"},
                          {"domaine": "ancienne.fr", "nom": "Ancienne"}]

    def _sget(self_test, session, url, **kw):
        return self_test._get(url, **kw)

    def _get(self, url, params=None, headers=None, timeout=None):
        self.assertLessEqual(timeout, 3.0)
        self.assertIn("Comparateur", headers["User-Agent"])
        if "bloquee.fr" in url:
            return _Rep("<html>challenge</html>", 403, "text/html")
        if "ancienne.fr" in url:
            if "/v1/" in url:
                return _Rep({"code": "rest_no_route"}, 404)
            return _Rep(DATA["lafrenchtouch.co"])
        for b in (MDF, LFT, SH):
            if b["domaine"] in url:
                return _Rep(DATA[b["domaine"]])
        raise AssertionError(url)

    def test_fusion_filtre_blocage(self):
        with mock.patch.object(woocommerce, "charger_boutiques", return_value=self.boutiques), \
             mock.patch.object(woocommerce.requests.Session, "get", autospec=True, side_effect=self._sget) as g:
            prods = self.src.rechercher("sac", limite=20)
            self.assertTrue(prods)
            self.assertTrue(all("sac" in p.titre.lower() for p in prods))
            self.assertIn("Ancienne", {p.vendeur for p in prods})     # repli sur l'ancienne route
            self.assertTrue(self.src._en_pause("bloquee.fr"))
            appels = g.call_count
            self.src.rechercher("sac", limite=20)
            urls = [c.args[1] for c in g.call_args_list[appels:]]
            self.assertFalse(any("bloquee.fr" in u for u in urls))   # ignorée pendant 1 h
            self.assertFalse(any("ancienne.fr/wp-json/wc/store/v1" in u for u in urls))  # route mémorisée

    def test_tourniquet_et_limite(self):
        with mock.patch.object(woocommerce, "charger_boutiques", return_value=[MDF, LFT, SH]), \
             mock.patch.object(woocommerce.requests.Session, "get", autospec=True, side_effect=self._sget):
            self.assertEqual(len(self.src.rechercher("coque", limite=1)), 1)
            self.assertEqual(self.src.rechercher("   "), [])

    def test_aucune_reponse_leve(self):
        with mock.patch.object(woocommerce, "charger_boutiques", return_value=[{"domaine": "bloquee.fr"}]), \
             mock.patch.object(woocommerce.requests.Session, "get", autospec=True, side_effect=self._sget):
            with self.assertRaises(TimeoutError):      # pas de « 0 résultat » mis en cache
                self.src.rechercher("sac")

    def test_attributs(self):
        self.assertEqual(self.src.nom, "woocommerce")
        self.assertEqual(self.src.variables_env, ())
        self.assertTrue(self.src.disponible())
        self.assertEqual(self.src.cout, "gratuit")
        self.assertEqual(self.src.marches, ("fr",))


if __name__ == "__main__":
    unittest.main()

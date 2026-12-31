"""Tests hors ligne de la source eBay (aucun appel réseau)."""
from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from comparateur.sources import ebay
from comparateur.sources.ebay import Ebay, convertir

ECHANTILLON = Path(__file__).parent / "echantillons" / "ebay.json"
MAINTENANT = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)


class _Rep:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d


class TestConvertir(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        cls.prods = convertir(cls.data, maintenant=MAINTENANT)

    def test_nombre(self):
        self.assertEqual(len(self.prods), 4)

    def test_neuf_complet(self):
        p = self.prods[0]
        self.assertEqual(p.source, "ebay")
        self.assertEqual(p.id, "v1|204512345678|0")
        self.assertEqual(p.prix, 24.99)
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.prix_barre, 39.99)
        self.assertEqual(p.frais_livraison, 0.0)
        self.assertEqual(p.delai_livraison_jours, 4)
        self.assertAlmostEqual(p.note_vendeur, 0.992)
        self.assertEqual(p.vendeur, "audio_store_fr")
        self.assertEqual(p.extra["score_feedback_vendeur"], 15873)
        self.assertFalse(p.extra["occasion"])
        self.assertTrue(p.extra["top_rated"])
        self.assertEqual(p.extra["remise_pct"], 38.0)
        self.assertFalse(p.titre.startswith("["))
        self.assertIsNone(p.note)
        self.assertTrue(p.image.startswith("https://i.ebayimg.com/"))
        self.assertEqual(p.url, "https://www.ebay.fr/itm/204512345678")

    def test_occasion_et_lien_affilie(self):
        p = self.prods[1]
        self.assertTrue(p.titre.startswith("[Occasion] "))
        self.assertTrue(p.extra["occasion"])
        self.assertEqual(p.extra["etat"], "Occasion")
        self.assertIn("campid=", p.url)
        self.assertTrue(p.extra["lien_affilie"])
        self.assertEqual(p.frais_livraison, 4.9)
        self.assertIsNone(p.prix_barre)

    def test_reconditionne_livraison_calculee(self):
        p = self.prods[2]
        self.assertTrue(p.titre.startswith("[Reconditionné] "))
        self.assertTrue(p.extra["occasion"])
        self.assertIsNone(p.frais_livraison)        # CALCULATED sans montant = inconnu
        self.assertEqual(p.note_vendeur, 1.0)
        self.assertEqual(p.extra["pays_expedition"], "DE")

    def test_champs_minimaux(self):
        p = self.prods[3]
        self.assertEqual(p.prix, 3.5)
        self.assertIsNone(p.image)
        self.assertIsNone(p.vendeur)
        self.assertIsNone(p.note_vendeur)
        self.assertIsNone(p.frais_livraison)
        self.assertIsNone(p.delai_livraison_jours)

    def test_reponses_vides_ou_cassees(self):
        self.assertEqual(convertir({}), [])
        self.assertEqual(convertir(None), [])
        self.assertEqual(convertir({"total": 0}), [])
        self.assertEqual(convertir({"itemSummaries": [None, {}, {"itemId": "x"},
                                                      {"itemId": "y", "price": {"value": "abc"},
                                                       "itemWebUrl": "u"}]}), [])

    def test_etat_par_texte(self):
        p = convertir({"itemSummaries": [{"itemId": "1", "title": "t", "itemWebUrl": "u",
                                          "price": {"value": "1", "currency": "USD"},
                                          "condition": "Pre-owned"}]})[0]
        self.assertTrue(p.titre.startswith("[Occasion]"))

    def test_to_dict_serialisable(self):
        json.dumps([p.to_dict() for p in self.prods])


class TestSource(unittest.TestCase):
    ENV = {"EBAY_CLIENT_ID": "id", "EBAY_CLIENT_SECRET": "secret"}

    def setUp(self):
        self.data = json.loads(ECHANTILLON.read_text(encoding="utf-8"))

    def test_disponible(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(Ebay().disponible())
        with mock.patch.dict(os.environ, self.ENV, clear=True):
            self.assertTrue(Ebay().disponible())

    def test_recherche_jeton_en_cache_et_entetes(self):
        env = {**self.ENV, "EBAY_PAYS_LIVRAISON": "cm", "EBAY_EPN_CAMPAIGN_ID": "5330000000"}
        src = Ebay()
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(src, "post", return_value=_Rep({"access_token": "T", "expires_in": 7200})) as post, \
             mock.patch.object(src, "get", return_value=_Rep(self.data)) as get:
            res = src.rechercher("écouteurs bluetooth", limite=2)
            src.rechercher("autre", limite=500)
        self.assertEqual(len(res), 2)
        self.assertEqual(post.call_count, 1)                       # jeton réutilisé
        url, kw = post.call_args[0][0], post.call_args[1]
        self.assertEqual(url, "https://api.ebay.com/identity/v1/oauth2/token")
        self.assertEqual(kw["data"]["scope"], ebay.SCOPE)
        self.assertTrue(kw["headers"]["Authorization"].startswith("Basic "))
        gurl, gkw = get.call_args_list[0][0][0], get.call_args_list[0][1]
        self.assertEqual(gurl, "https://api.ebay.com/buy/browse/v1/item_summary/search")
        self.assertEqual(gkw["params"]["limit"], "2")
        self.assertEqual(get.call_args_list[1][1]["params"]["limit"], "200")
        h = gkw["headers"]
        self.assertEqual(h["Authorization"], "Bearer T")
        self.assertEqual(h["X-EBAY-C-MARKETPLACE-ID"], "EBAY_FR")
        self.assertEqual(h["X-EBAY-C-ENDUSERCTX"],
                         "affiliateCampaignId=5330000000,contextualLocation=country%3DCM")

    def test_sandbox(self):
        src = Ebay()
        env = {**self.ENV, "EBAY_SANDBOX": "1", "EBAY_MARKETPLACE": "EBAY_US"}
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(src, "post", return_value=_Rep({"access_token": "S", "expires_in": 7200})) as post, \
             mock.patch.object(src, "get", return_value=_Rep({"itemSummaries": []})) as get:
            self.assertEqual(src.rechercher("x"), [])
        self.assertTrue(post.call_args[0][0].startswith("https://api.sandbox.ebay.com/"))
        self.assertTrue(get.call_args[0][0].startswith("https://api.sandbox.ebay.com/"))
        self.assertEqual(get.call_args[1]["headers"]["X-EBAY-C-MARKETPLACE-ID"], "EBAY_US")

    def test_jeton_expire_renouvele(self):
        src = Ebay()
        with mock.patch.dict(os.environ, self.ENV, clear=True), \
             mock.patch.object(src, "post", return_value=_Rep({"access_token": "T", "expires_in": 30})) as post, \
             mock.patch.object(src, "get", return_value=_Rep({})):
            src.rechercher("a")
            src.rechercher("b")       # expire dans < 60 s : renouvelé
        self.assertEqual(post.call_count, 2)

    def test_401_reessaye_une_fois(self):
        import requests
        src = Ebay()
        err = requests.HTTPError(response=_Rep({}, status=401))
        with mock.patch.dict(os.environ, self.ENV, clear=True), \
             mock.patch.object(src, "post", return_value=_Rep({"access_token": "T", "expires_in": 7200})) as post, \
             mock.patch.object(src, "get", side_effect=[err, _Rep(self.data)]):
            self.assertEqual(len(src.rechercher("x")), 4)
        self.assertEqual(post.call_count, 2)

    def test_requete_vide(self):
        with mock.patch.dict(os.environ, self.ENV, clear=True):
            self.assertEqual(Ebay().rechercher("   "), [])


if __name__ == "__main__":
    unittest.main()

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import amazon
from comparateur.sources.amazon import Amazon, convertir, marketplace, version_par_defaut

ECHANTILLON = Path(__file__).parent / "echantillons" / "amazon.json"

ENV_CREATORS = {
    "AMAZON_CREDENTIAL_ID": "id-test",
    "AMAZON_CREDENTIAL_SECRET": "secret-test",
    "AMAZON_PARTNER_TAG": "exemple-21",
    "AMAZON_MARKETPLACE": "amazon.fr",
}

RAINFOREST = {
    "request_info": {"success": True, "credits_used_this_request": 1},
    "search_results": [
        {
            "position": 1, "asin": "B0CHXK4Q1T",
            "title": "Soundcore P20i Écouteurs Bluetooth",
            "link": "https://www.amazon.fr/sspa/click?ie=UTF8&spc=xyz",
            "image": "https://m.media-amazon.com/images/I/51vUQv3DDBL._AC_UL320_.jpg",
            "recent_sales": "1K+ achetés au cours du mois dernier",
            "is_prime": True, "rating": 4.4, "ratings_total": 31842, "sponsored": True,
            "prices": [
                {"symbol": "€", "value": 19.99, "currency": "EUR", "raw": "19,99 €", "is_primary": True},
                {"symbol": "€", "value": 29.99, "currency": "EUR", "raw": "29,99 €", "is_rrp": True},
            ],
            "price": {"symbol": "€", "value": 19.99, "currency": "EUR", "raw": "19,99 €"},
            "delivery": {"tagline": "Livraison GRATUITE dim. 3 janv.", "price": {"value": 0, "is_free": True}},
        },
        {
            "position": 2, "asin": "B0SANSPRIX", "title": "Produit sans prix",
        },
        {
            "position": 3, "asin": "B0PETIT50", "title": "Écouteurs filaires",
            "recent_sales": "50+ achetés au cours du mois dernier",
            "prices": [{"value": 7.5, "currency": "EUR", "raw": "7,50 €"}],
            "rating": "4,1", "ratings_total": "1 204",
        },
    ],
}


def charger():
    return json.loads(ECHANTILLON.read_text(encoding="utf-8"))


class TestConvertirCreators(unittest.TestCase):
    def setUp(self):
        self.produits = convertir(charger(), "amazon.fr")
        self.par_id = {p.id: p for p in self.produits}

    def test_filtrage(self):
        # doublon d'ASIN, article sans offre et article sans titre ignorés
        self.assertEqual([p.id for p in self.produits], ["B0CHXK4Q1T", "B09XS7JWHH", "B0D1LOT10X"])

    def test_article_complet(self):
        p = self.par_id["B0CHXK4Q1T"]
        self.assertEqual(p.source, "amazon")
        self.assertEqual(p.prix, 19.99)
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.prix_barre, 29.99)
        self.assertEqual(p.vendeur, "Amazon")
        self.assertTrue(p.url.startswith("https://www.amazon.fr/dp/B0CHXK4Q1T?tag=exemple-21"))
        self.assertIn("_SL500_", p.image)
        self.assertEqual(p.extra["marque"], "Soundcore")
        self.assertEqual(p.extra["remise_pct"], 33)
        self.assertEqual(p.extra["classement_ventes"], 37)
        # non fournis par la Creators API : inconnus, pas zéro
        self.assertIsNone(p.note)
        self.assertIsNone(p.nb_avis)
        self.assertIsNone(p.frais_livraison)

    def test_offre_buybox_preferee(self):
        p = self.par_id["B09XS7JWHH"]
        self.assertEqual(p.prix, 279.0)           # pas l'occasion à 219 €
        self.assertEqual(p.prix_barre, 419.0)
        self.assertEqual(p.extra["offre_speciale"], "Offre à durée limitée")
        self.assertIn("_SL160_", p.image)        # repli sur l'image moyenne

    def test_champs_minimaux(self):
        p = self.par_id["B0D1LOT10X"]
        self.assertEqual(p.prix, 12.49)          # depuis displayAmount
        self.assertEqual(p.devise, "EUR")        # devise du marketplace
        self.assertIsNone(p.image)
        self.assertIsNone(p.prix_barre)
        self.assertEqual(p.quantite_min, 2)

    def test_format_pa_api_5_pascalcase(self):
        legacy = {"SearchResult": {"Items": [{
            "ASIN": "B01", "DetailPageURL": "https://www.amazon.fr/dp/B01",
            "ItemInfo": {"Title": {"DisplayValue": "Ancien format"}},
            "OffersV2": {"Listings": [{"Price": {"Money": {"Amount": 5.5, "Currency": "EUR"}}}]},
        }]}}
        (p,) = convertir(legacy)
        self.assertEqual((p.id, p.prix, p.titre), ("B01", 5.5, "Ancien format"))

    def test_entrees_invalides(self):
        self.assertEqual(convertir({}), [])
        self.assertEqual(convertir({"errors": [{"code": "NoResults"}]}), [])
        self.assertEqual(convertir({"searchResult": {"items": [None, "x", {}]}}), [])
        self.assertEqual(convertir(None), [])


class TestConvertirRainforest(unittest.TestCase):
    def test_conversion(self):
        ps = convertir(RAINFOREST, "amazon.fr", tag="exemple-21")
        self.assertEqual([p.id for p in ps], ["B0CHXK4Q1T", "B0PETIT50"])
        p = ps[0]
        self.assertEqual((p.prix, p.devise, p.prix_barre), (19.99, "EUR", 29.99))
        self.assertEqual((p.note, p.nb_avis, p.nb_ventes), (4.4, 31842, 1000))
        self.assertEqual(p.frais_livraison, 0.0)
        self.assertEqual(p.url, "https://www.amazon.fr/dp/B0CHXK4Q1T?tag=exemple-21")
        self.assertTrue(p.extra["sponsorise"])
        q = ps[1]
        self.assertEqual((q.prix, q.note, q.nb_avis, q.nb_ventes), (7.5, 4.1, 1204, 50))
        self.assertIsNone(q.frais_livraison)
        self.assertEqual(q.url, "https://www.amazon.fr/dp/B0PETIT50?tag=exemple-21")


class TestOutils(unittest.TestCase):
    def test_marketplace(self):
        self.assertEqual(marketplace("amazon.fr"), "www.amazon.fr")
        self.assertEqual(marketplace("https://www.amazon.de/"), "www.amazon.de")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(marketplace(), "www.amazon.fr")

    def test_version(self):
        self.assertEqual(version_par_defaut("www.amazon.fr"), "3.2")
        self.assertEqual(version_par_defaut("www.amazon.com"), "3.1")
        self.assertEqual(version_par_defaut("www.amazon.co.jp"), "3.3")


class TestAuthentification(unittest.TestCase):
    def setUp(self):
        amazon._CacheJeton.valeurs.clear()

    def test_requete_jeton_v3(self):
        with mock.patch.dict(os.environ, ENV_CREATORS, clear=True):
            url, kw = Amazon().requete_jeton()
        self.assertEqual(url, "https://api.amazon.co.uk/auth/o2/token")
        self.assertEqual(kw, {"json": {"grant_type": "client_credentials", "client_id": "id-test",
                                       "client_secret": "secret-test", "scope": "creatorsapi::default"}})

    def test_requete_jeton_v2_et_entetes(self):
        env = {**ENV_CREATORS, "AMAZON_CREDENTIAL_VERSION": "2.2"}
        with mock.patch.dict(os.environ, env, clear=True):
            s = Amazon()
            url, kw = s.requete_jeton()
            h = s.entetes("TOK", "www.amazon.fr")
        self.assertEqual(url, "https://creatorsapi.auth.eu-south-2.amazoncognito.com/oauth2/token")
        self.assertEqual(kw["data"]["scope"], "creatorsapi/default")
        self.assertEqual(h["Authorization"], "Bearer TOK, Version 2.2")

    def test_entetes_et_corps_v3(self):
        with mock.patch.dict(os.environ, ENV_CREATORS, clear=True):
            s = Amazon()
            h = s.entetes("TOK", "www.amazon.fr")
            c = s.corps("écouteurs", "www.amazon.fr", 2)
        self.assertEqual(h, {"Authorization": "Bearer TOK", "Content-Type": "application/json",
                             "x-marketplace": "www.amazon.fr"})
        self.assertEqual((c["keywords"], c["partnerTag"], c["marketplace"], c["itemPage"], c["itemCount"]),
                         ("écouteurs", "exemple-21", "www.amazon.fr", 2, 10))
        self.assertIn("offersV2.listings.price", c["resources"])

    def test_cache_jeton_horloge_fixe(self):
        rep = mock.Mock()
        rep.json.return_value = {"access_token": "A1", "token_type": "bearer", "expires_in": 3600}
        with mock.patch.dict(os.environ, ENV_CREATORS, clear=True):
            s = Amazon()
            with mock.patch.object(Amazon, "post", return_value=rep) as post:
                self.assertEqual(s.jeton(horloge=lambda: 1_000_000), "A1")
                self.assertEqual(s.jeton(horloge=lambda: 1_000_000 + 3000), "A1")   # en cache
                self.assertEqual(post.call_count, 1)
                rep.json.return_value = {"access_token": "A2", "expires_in": 3600}
                self.assertEqual(s.jeton(horloge=lambda: 1_000_000 + 3541), "A2")   # renouvelé 60 s avant
                self.assertEqual(post.call_count, 2)


class TestSource(unittest.TestCase):
    def setUp(self):
        amazon._CacheJeton.valeurs.clear()

    def test_disponibilite_selon_fournisseur(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            s = Amazon()
            self.assertEqual(s.cout, "gratuit")      # défaut : API officielle gratuite
            self.assertFalse(s.disponible())
            self.assertEqual(s.manquantes(), ["AMAZON_CREDENTIAL_ID", "AMAZON_CREDENTIAL_SECRET",
                                              "AMAZON_PARTNER_TAG"])
        with mock.patch.dict(os.environ, {"AMAZON_FOURNISSEUR": "rainforest", "RAINFOREST_API_KEY": "k"},
                             clear=True):
            self.assertTrue(Amazon().disponible())
            self.assertEqual(Amazon().cout, "payant")
        with mock.patch.dict(os.environ, ENV_CREATORS, clear=True):
            self.assertTrue(Amazon().disponible())

    def test_rechercher_creators_sans_reseau(self):
        jeton = mock.Mock()
        jeton.json.return_value = {"access_token": "TOK", "expires_in": 3600}
        recherche = mock.Mock()
        recherche.json.return_value = charger()
        with mock.patch.dict(os.environ, ENV_CREATORS, clear=True), \
                mock.patch.object(Amazon, "post", side_effect=[jeton, recherche]) as post:
            ps = Amazon().rechercher("écouteurs", limite=5)
        self.assertEqual(len(ps), 3)
        url, kw = post.call_args_list[1].args[0], post.call_args_list[1].kwargs
        self.assertEqual(url, "https://creatorsapi.amazon/catalog/v1/searchItems")
        self.assertEqual(kw["headers"]["x-marketplace"], "www.amazon.fr")
        self.assertEqual(kw["json"]["keywords"], "écouteurs")

    def test_rechercher_rainforest_sans_reseau(self):
        rep = mock.Mock()
        rep.json.return_value = RAINFOREST
        env = {"AMAZON_FOURNISSEUR": "rainforest", "RAINFOREST_API_KEY": "k", "AMAZON_MARKETPLACE": "amazon.de"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(Amazon, "get", return_value=rep) as get:
            ps = Amazon().rechercher("kopfhörer", limite=1)
        self.assertEqual(len(ps), 1)
        params = get.call_args.kwargs["params"]
        self.assertEqual((params["type"], params["amazon_domain"], params["search_term"]),
                         ("search", "amazon.de", "kopfhörer"))
        self.assertTrue(ps[0].url.startswith("https://www.amazon.de/dp/"))

    def test_score_integre(self):
        from comparateur.score import noter
        ps = noter("écouteurs bluetooth", convertir(charger()))
        self.assertTrue(ps and all(p.score is not None for p in ps))


if __name__ == "__main__":
    unittest.main()

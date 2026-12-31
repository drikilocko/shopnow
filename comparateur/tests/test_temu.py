import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import temu
from comparateur.sources.temu import Temu, convertir

ECHANTILLON = Path(__file__).parent / "echantillons" / "temu.json"


def charger():
    return json.loads(ECHANTILLON.read_text(encoding="utf-8"))


class TestConvertir(unittest.TestCase):
    def setUp(self):
        self.produits = convertir(charger())
        self.par_id = {p.id: p for p in self.produits}

    def test_filtrage(self):
        # doublon, ligne "summary" et produit sans prix ignorés
        self.assertEqual(len(self.produits), 3)

    def test_format_memo23(self):
        p = self.par_id["601099512345678"]
        self.assertEqual(p.source, "temu")
        self.assertEqual(p.prix, 9.48)
        self.assertEqual(p.devise, "USD")
        self.assertEqual(p.prix_barre, 24.99)
        self.assertEqual(p.note, 4.7)
        self.assertEqual(p.nb_avis, 2341)
        self.assertEqual(p.nb_ventes, 10000)
        self.assertTrue(p.url.startswith("https://www.temu.com/goods.html"))
        self.assertTrue(p.image.startswith("https://img.kwcdn.com/"))
        self.assertEqual(p.extra["ventes_texte"], "10K+ sold")

    def test_sans_avis_et_ventes_texte(self):
        p = self.par_id["601101644004370"]
        self.assertIsNone(p.note)          # rating 0 = pas d'avis
        self.assertEqual(p.nb_avis, 0)
        self.assertIsNone(p.prix_barre)
        self.assertEqual(p.nb_ventes, 1200)  # "1.2K+ sold"

    def test_format_crw_centimes(self):
        p = self.par_id["605663149315721"]
        self.assertEqual(p.prix, 11.85)
        self.assertEqual(p.prix_barre, 29.99)
        self.assertEqual(p.nb_ventes, 879)
        self.assertEqual(p.nb_avis, 57)
        self.assertEqual(p.image, "https://img.kwcdn.com/product/fancy/c3c274a9-full.jpg")
        self.assertIn("goods_id=605663149315721", p.url)

    def test_entrees_degradees(self):
        self.assertEqual(convertir(None), [])
        self.assertEqual(convertir({}), [])
        self.assertEqual(convertir([1, "x", {}]), [])
        self.assertEqual(len(convertir({"items": charger()})), 3)
        p = convertir([{"goodsId": "9", "title": "t", "priceStr": "12,50 €"}])[0]
        self.assertEqual((p.prix, p.devise), (12.5, "EUR"))
        self.assertEqual(p.url, "https://www.temu.com/goods.html?goods_id=9")


class TestRechercher(unittest.TestCase):
    def _reponse(self):
        r = mock.Mock()
        r.json.return_value = charger()
        return r

    @mock.patch.dict(os.environ, {"APIFY_TOKEN": "tok"}, clear=False)
    def test_appel_memo23(self):
        os.environ.pop("TEMU_APIFY_ACTOR", None)
        s = Temu()
        self.assertTrue(s.disponible())
        with mock.patch.object(Temu, "post", return_value=self._reponse()) as post:
            res = s.rechercher("wireless earbuds", limite=2)
        self.assertEqual(len(res), 2)
        url = post.call_args.args[0]
        kw = post.call_args.kwargs
        self.assertIn("memo23~temu-scraper/run-sync-get-dataset-items", url)
        self.assertEqual(kw["headers"]["Authorization"], "Bearer tok")
        self.assertEqual(kw["json"]["searchQueries"], ["wireless earbuds"])

    @mock.patch.dict(os.environ, {"APIFY_TOKEN": "tok", "TEMU_APIFY_ACTOR": "crw/temu-products-scraper"})
    def test_appel_crw(self):
        with mock.patch.object(Temu, "post", return_value=self._reponse()) as post:
            Temu().rechercher("earbuds", limite=5)
        self.assertIn("crw~temu-products-scraper", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["json"]["keyword"], "earbuds")
        self.assertEqual(post.call_args.kwargs["json"]["max_items"], 10)

    def test_inactive_sans_token(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(Temu().disponible())
            self.assertEqual(Temu().manquantes(), ["APIFY_TOKEN"])

    def test_enregistree(self):
        from comparateur.sources import toutes
        self.assertIn("temu", [s.nom for s in toutes()])
        self.assertTrue(hasattr(temu, "convertir"))


if __name__ == "__main__":
    unittest.main()

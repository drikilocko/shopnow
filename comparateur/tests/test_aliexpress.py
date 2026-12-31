"""Tests hors ligne de la source AliExpress : python -m unittest comparateur.tests.test_aliexpress -v"""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import aliexpress as ae

ECHANTILLON = Path(__file__).parent / "echantillons" / "aliexpress.json"


class TestConvertir(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reponse = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        cls.produits = ae.convertir(cls.reponse)

    def test_nombre(self):
        # le produit sans prix est ignoré
        self.assertEqual(len(self.produits), 3)

    def test_produit_complet(self):
        p = self.produits[0]
        self.assertEqual(p.source, "aliexpress")
        self.assertEqual(p.id, "1005006123456789")
        self.assertEqual(p.prix, 9.87)
        self.assertEqual(p.devise, "USD")
        self.assertEqual(p.prix_barre, 25.99)
        self.assertEqual(p.url, "https://s.click.aliexpress.com/e/_DmExemple1")  # lien affilié prioritaire
        self.assertEqual(p.image, "https://ae01.alicdn.com/kf/S1a2b3c4d5e6f.jpg")
        self.assertAlmostEqual(p.note, 4.83, places=2)  # 96.5 % -> 4.83/5
        self.assertEqual(p.nb_ventes, 2315)
        self.assertIsNone(p.nb_avis)
        self.assertIsNone(p.frais_livraison)
        self.assertEqual(p.vendeur, "SoundTech Official Store")
        self.assertEqual(p.extra["remise"], "62%")
        self.assertTrue(p.extra["lien_affilie"])

    def test_devise_cible_et_repli_url(self):
        p = self.produits[1]
        self.assertEqual(p.prix, 3.80)
        self.assertEqual(p.devise, "EUR")
        self.assertIsNone(p.prix_barre)  # pas de remise réelle
        self.assertEqual(p.url, "https://www.aliexpress.com/item/1005005987654321.html")
        self.assertEqual(p.vendeur, "Boutique 912345678")
        self.assertEqual(p.note, 4.4)

    def test_champs_manquants(self):
        p = self.produits[2]
        self.assertEqual(p.prix, 18.0)
        self.assertEqual(p.prix_barre, 30.0)
        self.assertIsNone(p.note)
        self.assertIsNone(p.image)
        self.assertEqual(p.nb_ventes, 0)

    def test_reponses_vides_ou_bizarres(self):
        self.assertEqual(ae.convertir({}), [])
        self.assertEqual(ae.convertir(None), [])
        vide = {ae.CLE_REPONSE: {"resp_result": {"resp_code": 405, "resp_msg": "No result"}}}
        self.assertEqual(ae.convertir(vide), [])
        # un seul produit renvoyé comme objet et non comme liste
        un = {ae.CLE_REPONSE: {"resp_result": {"resp_code": 200, "result": {"products": {
            "product": {"product_id": 1, "product_title": "x", "sale_price": "2.5"}}}}}}
        self.assertEqual(len(ae.convertir(un)), 1)

    def test_erreurs_api(self):
        with self.assertRaises(RuntimeError):
            ae.convertir({"error_response": {"code": 27, "msg": "Invalid session"}})
        with self.assertRaises(RuntimeError):
            ae.convertir({"code": "IncompleteSignature", "message": "The request signature does not conform"})

    def test_note(self):
        self.assertEqual(ae._note_sur_5("100.0%"), 5.0)
        self.assertEqual(ae._note_sur_5("4.6"), 4.6)
        self.assertIsNone(ae._note_sur_5(""))


class TestSignature(unittest.TestCase):
    PARAMS = {
        "app_key": "12345678",
        "method": "aliexpress.affiliate.product.query",
        "timestamp": "1700000000000",
        "format": "json",
        "keywords": "phone",
    }

    def test_sha256(self):
        # référence calculée indépendamment avec : openssl dgst -sha256 -hmac helloworld
        p = dict(self.PARAMS, sign_method="sha256")
        self.assertEqual(ae.signer("helloworld", p),
                         "B03D24D6DCD5F9E81B1CE865095A6E034E1818E07FA8BF3034ABAE5C2E95BDAB")

    def test_md5(self):
        # référence : md5("helloworld" + params triés + "helloworld"), via openssl
        p = dict(self.PARAMS, sign_method="md5")
        self.assertEqual(ae.signer("helloworld", p, "md5"), "B83C62455B7853983533FFE57AC63BF5")

    def test_sign_et_vides_exclus(self):
        p = dict(self.PARAMS, sign_method="sha256")
        self.assertEqual(ae.signer("helloworld", dict(p, sign="XXX", fields="")), ae.signer("helloworld", p))


class TestSource(unittest.TestCase):
    ENV = {"ALIEXPRESS_APP_KEY": "k", "ALIEXPRESS_APP_SECRET": "s", "ALIEXPRESS_TRACKING_ID": "t"}

    def test_parametres(self):
        with mock.patch.dict(os.environ, self.ENV, clear=False):
            os.environ.pop("ALIEXPRESS_PAYS", None)
            src = ae.AliExpress()
            self.assertTrue(src.disponible())
            p = src.parametres("ecouteurs", 100)
        self.assertEqual(p["method"], "aliexpress.affiliate.product.query")
        self.assertEqual(p["ship_to_country"], "FR")
        self.assertEqual(p["page_size"], "50")
        self.assertEqual(p["sign"], ae.signer("s", {k: v for k, v in p.items() if k != "sign"}))

    def test_rechercher_sans_reseau(self):
        reponse = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        faux = mock.Mock()
        faux.json.return_value = reponse
        with mock.patch.dict(os.environ, self.ENV, clear=False):
            src = ae.AliExpress()
            with mock.patch.object(src, "post", return_value=faux) as post:
                res = src.rechercher("ecouteurs", 2)
        self.assertEqual(len(res), 2)
        self.assertEqual(post.call_args.args[0], ae.PASSERELLE)


if __name__ == "__main__":
    unittest.main()

"""Tests hors ligne de la source JD.com : python -m unittest comparateur.tests.test_jd -v"""
import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from comparateur.sources import jd

ECHANTILLON = Path(__file__).parent / "echantillons" / "jd.json"


class TestConvertir(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reponse = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        cls.produits = jd.convertir(cls.reponse)

    def test_nombre(self):
        # le produit sans prix est ignoré
        self.assertEqual(len(self.produits), 3)

    def test_produit_autogere(self):
        p = self.produits[0]
        self.assertEqual(p.source, "jd")
        self.assertEqual(p.id, "100012043978")
        self.assertEqual(p.devise, "CNY")
        self.assertEqual(p.prix, 1399.0)          # lowestCouponPrice
        self.assertEqual(p.prix_barre, 1899.0)    # prix JD
        self.assertEqual(p.url, "https://item.jd.com/100012043978.html")
        self.assertEqual(p.image, "https://img14.360buyimg.com/pop/jfs/t1/airpods.jpg")
        self.assertEqual(p.nb_avis, 2350000)
        self.assertEqual(p.note, 4.9)              # 98 % -> 4,9/5
        self.assertEqual(p.nb_ventes, 52000)
        self.assertEqual(p.vendeur, "Apple产品京东自营旗舰店")
        self.assertEqual(p.note_vendeur, 0.95)     # 自营
        self.assertIsNone(p.frais_livraison)
        self.assertTrue(p.extra["autogere_jd"])
        self.assertEqual(p.extra["coupon_remise"], 100.0)   # coupon isBest
        self.assertEqual(p.extra["categorie"], "耳机/耳麦")

    def test_boutique_tierce(self):
        p = self.produits[1]
        self.assertEqual(p.prix, 89.0)
        self.assertIsNone(p.prix_barre)
        self.assertEqual(p.image, "https://img14.360buyimg.com/pop/jfs/t1/tws.jpg")
        self.assertAlmostEqual(p.note, 4.775, delta=0.006)  # 95,5 %
        self.assertEqual(p.note_vendeur, 0.92)     # shopLevel 9,2 / 10
        self.assertNotIn("autogere_jd", p.extra)

    def test_champs_manquants(self):
        p = self.produits[2]
        self.assertEqual(p.titre, "有线耳机 3.5mm")
        self.assertEqual(p.prix, 19.9)
        self.assertEqual(p.url, "https://item.jd.com/10033334444.html")
        self.assertEqual(p.nb_avis, 15)            # commentCount accepté
        self.assertEqual(p.vendeur, "Boutique 555")
        self.assertIsNone(p.note)
        self.assertIsNone(p.image)
        self.assertIsNone(p.note_vendeur)

    def test_reponses_vides_ou_bizarres(self):
        self.assertEqual(jd.convertir({}), [])
        self.assertEqual(jd.convertir(None), [])
        vide = {jd.CLES_REPONSE[0]: {"code": "0", "queryResult": '{"code":200,"message":"success","totalCount":0}'}}
        self.assertEqual(jd.convertir(vide), [])
        # queryResult déjà décodé (objet) et produit unique non listé
        un = {jd.CLES_REPONSE[1]: {"code": "0", "queryResult": {"code": 200, "data": {
            "skuId": 1, "skuName": "x", "priceInfo": {"price": 2.5}}}}}
        self.assertEqual(len(jd.convertir(un)), 1)

    def test_erreurs_api(self):
        with self.assertRaises(RuntimeError):
            jd.convertir({"error_response": {"code": "19", "zh_desc": "无效的app_key"}})
        with self.assertRaises(RuntimeError):
            jd.convertir({jd.CLES_REPONSE[0]: {"code": "0",
                                                "queryResult": '{"code":403,"message":"无访问权限"}'}})
        with self.assertRaises(RuntimeError):
            jd.convertir({jd.CLES_REPONSE[0]: {"code": "0", "queryResult": "pas du json"}})

    def test_conversions(self):
        self.assertEqual(jd.note_depuis_taux(100), 5.0)
        self.assertEqual(jd.note_depuis_taux(0.9), 4.5)
        self.assertIsNone(jd.note_depuis_taux(None))
        self.assertEqual(jd.fiabilite_vendeur("G", None), 0.95)
        self.assertEqual(jd.fiabilite_vendeur("p", 4.5), 0.9)
        self.assertIsNone(jd.fiabilite_vendeur("p", 0))


class TestSignature(unittest.TestCase):
    PARAMS = {
        "app_key": "12345678",
        "method": "jd.union.open.goods.query",
        "timestamp": "2026-12-30 18:00:00",
        "format": "json",
        "v": "1.0",
        "sign_method": "md5",
        "360buy_param_json": '{"goodsReqDTO":{"keyword":"耳机"}}',
    }

    def test_md5(self):
        # référence calculée indépendamment : printf 'helloworld<params triés>helloworld' | openssl md5
        self.assertEqual(jd.signer("helloworld", self.PARAMS), "2CD4372E0241A088E4424CACD107BFCB")

    def test_sign_et_vides_exclus(self):
        self.assertEqual(jd.signer("helloworld", dict(self.PARAMS, sign="X", access_token="")),
                         jd.signer("helloworld", self.PARAMS))

    def test_horodatage_pekin(self):
        self.assertEqual(jd.horodatage(datetime(2026, 12, 30, 10, 0, 0, tzinfo=timezone.utc)),
                         "2026-12-30 18:00:00")


class TestSource(unittest.TestCase):
    ENV = {"JD_APP_KEY": "k", "JD_APP_SECRET": "s"}

    def test_attributs(self):
        src = jd.JD()
        self.assertEqual(src.nom, "jd")
        self.assertEqual(src.cout, "gratuit")
        self.assertLessEqual(src.delai, 8)
        self.assertIn("cn", src.marches)

    def test_parametres(self):
        with mock.patch.dict(os.environ, self.ENV, clear=False):
            for v in ("JD_TRI", "JD_AUTOGERE_SEUL"):
                os.environ.pop(v, None)
            src = jd.JD()
            self.assertTrue(src.disponible())
            p = src.parametres("耳机", 100)
        self.assertEqual(p["method"], "jd.union.open.goods.query")
        self.assertEqual(p["v"], "1.0")
        req = json.loads(p["360buy_param_json"])["goodsReqDTO"]
        self.assertEqual(req["keyword"], "耳机")
        self.assertEqual(req["pageSize"], 30)
        self.assertNotIn("owner", req)
        self.assertEqual(p["sign"], jd.signer("s", {k: v for k, v in p.items() if k != "sign"}))

    def test_options(self):
        env = dict(self.ENV, JD_TRI="inOrderCount30Days", JD_AUTOGERE_SEUL="1")
        with mock.patch.dict(os.environ, env, clear=False):
            req = json.loads(jd.JD().parametres("tv", 5)["360buy_param_json"])["goodsReqDTO"]
        self.assertEqual(req["sortName"], "inOrderCount30Days")
        self.assertEqual(req["sort"], "desc")
        self.assertEqual(req["owner"], "g")
        self.assertEqual(req["pageSize"], 5)

    def test_rechercher_sans_reseau(self):
        faux = mock.Mock()
        faux.json.return_value = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        with mock.patch.dict(os.environ, self.ENV, clear=False):
            src = jd.JD()
            with mock.patch.object(src, "post", return_value=faux) as post:
                res = src.rechercher("耳机", 2)
        self.assertEqual(len(res), 2)
        self.assertEqual(post.call_args.args[0], jd.PASSERELLE)


if __name__ == "__main__":
    unittest.main()

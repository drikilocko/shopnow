"""Tests hors ligne de la source Taobao / Tmall : python -m unittest comparateur.tests.test_taobao -v"""
import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from comparateur.sources import taobao as tb

ECHANTILLON = Path(__file__).parent / "echantillons" / "taobao.json"

BASE = {"adzone_id": "123", "app_key": "key1", "format": "json",
        "method": "taobao.tbk.dg.material.optional.upgrade", "q": "蓝牙耳机",
        "timestamp": "2025-01-01 08:00:00", "v": "2.0"}


class TestSignature(unittest.TestCase):
    # valeurs de référence calculées avec openssl (md5, md5 -hmac, sha256 -hmac)
    def test_md5(self):
        p = {**BASE, "sign_method": "md5"}
        self.assertEqual(tb.signer("secretXYZ", p, "md5"), "CD73E1A54C87044C8D05B07E706A90F8")

    def test_hmac_md5(self):
        p = {**BASE, "sign_method": "hmac"}
        self.assertEqual(tb.signer("secretXYZ", p, "hmac"), "217572E9B5F01D4413DF3B5D98206166")

    def test_hmac_sha256(self):
        p = {**BASE, "sign_method": "hmac-sha256"}
        self.assertEqual(tb.signer("secretXYZ", p, "hmac-sha256"),
                         "7CB642B88317A6B66ACD863371DF1DC28B8B6B3752A9A68E2A7497E629B152FD")

    def test_sign_et_vides_exclus(self):
        p = {**BASE, "sign_method": "md5"}
        self.assertEqual(tb.signer("secretXYZ", {**p, "sign": "X", "sort": ""}, "md5"),
                         tb.signer("secretXYZ", p, "md5"))

    def test_horodatage_pekin(self):
        t = datetime(2025, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(tb.horodatage(t), "2025-01-01 08:00:00")


class TestConvertirUpgrade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.produits = tb.convertir(json.loads(ECHANTILLON.read_text(encoding="utf-8")))

    def test_nombre(self):
        self.assertEqual(len(self.produits), 3)  # l'article sans prix est ignoré

    def test_tmall_avec_coupon(self):
        p = self.produits[0]
        self.assertEqual(p.source, "taobao")
        self.assertEqual(p.id, "6Ve2Xb9kaVtJ7Lw0nPq8-701234567890")
        self.assertEqual(p.devise, "CNY")
        self.assertEqual(p.prix, 179.0)                 # prix final après coupon
        self.assertEqual(p.prix_barre, 249.0)
        self.assertEqual(p.extra["prix_avant_coupon"], 199.0)
        self.assertEqual(p.extra["coupon"], 20.0)
        self.assertEqual(p.extra["prix_apres_coupon"], 179.0)
        self.assertTrue(p.extra["tmall"])
        self.assertEqual(p.extra["type_boutique"], "Tmall")
        self.assertEqual(p.url, "https://s.click.taobao.com/t?e=m%3D2%26s%3Dexemple1coupon")
        self.assertTrue(p.extra["lien_affilie"])
        self.assertTrue(p.image.startswith("https://img.alicdn.com/"))
        self.assertEqual(p.nb_ventes, 12000)
        self.assertEqual(p.vendeur, "小米官方旗舰店")
        self.assertEqual(p.extra["ville"], "北京")
        self.assertEqual(p.extra["commission"], "5.00")
        self.assertEqual(p.extra["promotions"], ["官方补贴", "包邮"])
        self.assertIn("热销榜", p.extra["classement_tmall"])
        self.assertIsNone(p.note)
        self.assertIsNone(p.frais_livraison)

    def test_taobao_sans_coupon(self):
        p = self.produits[1]
        self.assertEqual(p.prix, 29.9)
        self.assertEqual(p.prix_barre, 39.9)
        self.assertFalse(p.extra["tmall"])
        self.assertEqual(p.extra["type_boutique"], "Taobao")
        self.assertNotIn("coupon", p.extra)
        self.assertNotIn("prix_avant_coupon", p.extra)
        self.assertEqual(p.nb_ventes, 860)

    def test_champs_manquants_et_coupon_deduit(self):
        p = self.produits[2]
        self.assertEqual(p.titre, "蓝牙耳机 挂耳式")
        self.assertEqual(p.prix, 79.0)                   # 89 - 10 (店铺券), « 官方立减 » n'est pas un coupon
        self.assertEqual(p.extra["coupon"], 10.0)
        self.assertEqual(p.extra["prix_avant_coupon"], 89.0)
        self.assertTrue(p.extra["tmall"])               # user_type "1" en texte
        self.assertEqual(p.nb_ventes, 12000)             # « 1.2万 »
        self.assertEqual(p.url, "https://uland.taobao.com/item/edetail?id=Qw5Er6Ty7-612345678901")
        self.assertIsNone(p.image)
        self.assertIsNone(p.vendeur)


class TestConvertirAncienFormat(unittest.TestCase):
    REPONSE = {"tbk_dg_material_optional_response": {"result_list": {"map_data": [
        {"item_id": 612345, "title": "Coque iPhone", "zk_final_price": "25.00", "reserve_price": "40.00",
         "coupon_amount": "5", "coupon_start_fee": "20", "user_type": 0, "shop_title": "Boutique A",
         "volume": 300, "shop_dsr": 48756, "real_post_fee": "0.00", "commission_rate": "1550",
         "pict_url": "//img.alicdn.com/a.jpg", "coupon_share_url": "//uland.taobao.com/coupon/edetail?e=x"},
        {"item_id": 7, "title": "Coupon inutilisable", "zk_final_price": "15", "coupon_amount": "5",
         "coupon_start_fee": "50", "user_type": 1},
    ]}, "total_results": 2}}

    def test_ancien(self):
        a, b = tb.convertir(self.REPONSE)
        self.assertEqual(a.prix, 20.0)
        self.assertEqual(a.extra["prix_avant_coupon"], 25.0)
        self.assertEqual(a.prix_barre, 40.0)
        self.assertEqual(a.frais_livraison, 0.0)
        self.assertAlmostEqual(a.note_vendeur, 0.975, places=3)
        self.assertEqual(a.extra["commission"], "15.5%")
        self.assertEqual(a.url, "https://uland.taobao.com/coupon/edetail?e=x")
        # seuil « 满50减5 » non atteint : pas de coupon, prix affiché
        self.assertEqual(b.prix, 15.0)
        self.assertNotIn("coupon", b.extra)
        self.assertEqual(b.url, "https://detail.tmall.com/item.htm?id=7")


class TestErreurs(unittest.TestCase):
    def test_erreur_api(self):
        with self.assertRaises(RuntimeError) as ctx:
            tb.convertir({"error_response": {"code": 25, "msg": "Invalid signature", "request_id": "x"}})
        self.assertIn("25", str(ctx.exception))

    def test_aucun_resultat(self):
        r = {"error_response": {"code": 15, "msg": "Remote service error",
                                "sub_code": "50001", "sub_msg": "无结果"}}
        self.assertEqual(tb.convertir(r), [])

    def test_vide_ou_illisible(self):
        self.assertEqual(tb.convertir({}), [])
        self.assertEqual(tb.convertir({"tbk_dg_material_optional_upgrade_response": {}}), [])
        self.assertEqual(tb.convertir([]), [])


class TestSource(unittest.TestCase):
    ENV = {"TAOBAO_APP_KEY": "key1", "TAOBAO_APP_SECRET": "secretXYZ", "TAOBAO_ADZONE_ID": "123"}

    def test_attributs(self):
        s = tb.Taobao()
        self.assertEqual(s.nom, "taobao")
        self.assertEqual(s.cout, "gratuit")
        self.assertLessEqual(s.delai, 8)
        self.assertIn("cn", s.marches)
        self.assertIn("fr", s.marches)

    def test_disponible(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(tb.Taobao().disponible())
        with mock.patch.dict(os.environ, self.ENV, clear=True):
            self.assertTrue(tb.Taobao().disponible())

    def test_parametres_signes(self):
        with mock.patch.dict(os.environ, self.ENV, clear=True):
            t = datetime(2025, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
            p = tb.Taobao().parametres("蓝牙耳机", 500, maintenant=t)
        self.assertEqual(p["page_size"], "100")
        self.assertEqual(p["method"], tb.METHODE)
        self.assertNotIn("sort", p)
        sans_taille = {k: v for k, v in p.items() if k not in ("sign", "page_size", "page_no")}
        self.assertEqual(sans_taille, {**BASE, "sign_method": "md5"})
        self.assertEqual(p["sign"], tb.signer("secretXYZ", p, "md5"))

    def test_rechercher_hors_ligne(self):
        reponse = mock.Mock()
        reponse.json.return_value = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        with mock.patch.dict(os.environ, self.ENV, clear=True), \
                mock.patch.object(tb.Taobao, "post", return_value=reponse) as post:
            res = tb.Taobao().rechercher("蓝牙耳机", limite=2)
        self.assertEqual(len(res), 2)
        self.assertEqual(post.call_args.args[0], tb.PASSERELLE)
        self.assertEqual(post.call_args.kwargs["data"]["q"], "蓝牙耳机")


if __name__ == "__main__":
    unittest.main()

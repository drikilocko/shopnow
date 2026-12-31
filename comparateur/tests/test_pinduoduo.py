"""Tests hors ligne de la source Pinduoduo : python -m unittest comparateur.tests.test_pinduoduo -v"""
import hashlib
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur.sources import pinduoduo as pdd

ECHANTILLON = Path(__file__).parent / "echantillons" / "pinduoduo.json"
ENV = {"PINDUODUO_CLIENT_ID": "cid_test", "PINDUODUO_CLIENT_SECRET": "secret_test",
       "PINDUODUO_PID": "1234567_890123"}


class TestQuantiteChinoise(unittest.TestCase):
    def test_unites(self):
        cas = {"10万+": 100_000, "1.2万+": 12_000, "3亿+": 300_000_000, "500": 500,
               "已拼2,345件": 2345, "5千+": 5000, "2.5w": 25_000, 42: 42, "": None,
               None: None, "暂无": None}
        for brut, attendu in cas.items():
            with self.subTest(brut=brut):
                self.assertEqual(pdd.quantite_chinoise(brut), attendu)


class TestSignature(unittest.TestCase):
    def test_md5_trie(self):
        params = {"type": "pdd.ddk.goods.search", "client_id": "abc", "timestamp": "1700000000",
                  "keyword": "耳机", "vide": "", "sign": "IGNORE"}
        attendu = hashlib.md5(
            "S" "client_idabc" "keyword耳机" "timestamp1700000000" "typepdd.ddk.goods.search" "S"
            .encode("utf-8")).hexdigest().upper()
        self.assertEqual(pdd.signer("S", params), attendu)
        self.assertTrue(attendu.isupper() and len(attendu) == 32)

    def test_parametres(self):
        with mock.patch.dict(os.environ, ENV):
            p = pdd.Pinduoduo().parametres("耳机", 5)
        self.assertEqual(p["type"], pdd.METHODE)
        self.assertEqual(p["data_type"], "JSON")
        self.assertEqual(p["page_size"], "10")          # minimum de l'API
        self.assertEqual(len(p["timestamp"]), 10)       # secondes, pas millisecondes
        self.assertEqual(json.loads(p["custom_parameters"]), {"uid": "comparateur"})
        self.assertEqual(p["sign"], pdd.signer("secret_test", p))


class TestConvertir(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reponse = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        cls.produits = pdd.convertir(cls.reponse)

    def test_nombre(self):
        self.assertEqual(len(self.produits), 3)  # le produit sans prix est ignoré

    def test_produit_complet(self):
        p = self.produits[0]
        self.assertEqual(p.source, "pinduoduo")
        self.assertEqual(p.id, "E9_2nK8Lp4jDXEXAMPLE1qz_JQ6WnRm8Vh")
        self.assertEqual(p.devise, "CNY")
        self.assertEqual(p.prix, 34.90)           # 39.90 (groupe) - 5.00 (coupon)
        self.assertEqual(p.prix_barre, 59.90)
        self.assertEqual(p.nb_ventes, 100_000)
        self.assertEqual(p.vendeur, "声科数码旗舰店")
        self.assertAlmostEqual(p.note_vendeur, 0.9)
        self.assertEqual(p.image, "https://img.pddpic.com/mms-material-img/2026-12-01/thumb1.jpeg")
        self.assertTrue(p.url.startswith("https://mobile.yangkeduo.com/search_result.html?search_key="))
        self.assertEqual(p.extra["coupon"], 5.0)
        self.assertEqual(p.extra["dsr"], "高/高/中")
        self.assertIn("officielle", p.extra["type_marchand"])
        self.assertFalse(p.extra["lien_affilie"])

    def test_sans_coupon(self):
        p = self.produits[1]
        self.assertEqual(p.prix, 12.80)
        self.assertIsNone(p.prix_barre)
        self.assertEqual(p.nb_ventes, 12_000)
        self.assertAlmostEqual(p.note_vendeur, 0.6)

    def test_coupon_seuil_non_atteint(self):
        p = self.produits[2]
        self.assertEqual(p.prix, 9.90)             # seuil 20 > 9.90 : coupon non appliqué
        self.assertEqual(p.prix_barre, 15.0)
        self.assertEqual(p.nb_ventes, 300_000_000)
        self.assertIsNone(p.note_vendeur)
        self.assertIsNone(p.vendeur)

    def test_liens_affilies(self):
        liens = pdd.extraire_liens({pdd.CLE_REPONSE_LIEN: {"goods_promotion_url_list": [
            {"mobile_short_url": "https://p.pinduoduo.com/abc", "url": "https://long"},
            {"url": "https://mobile.yangkeduo.com/duo_x.html"}]}},
            ["E9_2nK8Lp4jDXEXAMPLE1qz_JQ6WnRm8Vh", "Y7_aaBbCcEXAMPLE2_ZxYwVu"])
        prods = pdd.convertir(self.reponse, liens)
        self.assertEqual(prods[0].url, "https://p.pinduoduo.com/abc")
        self.assertTrue(prods[0].extra["lien_affilie"])
        self.assertEqual(prods[1].url, "https://mobile.yangkeduo.com/duo_x.html")

    def test_reponses_vides_ou_erreur(self):
        self.assertEqual(pdd.convertir({}), [])
        self.assertEqual(pdd.convertir(None), [])
        self.assertEqual(pdd.convertir({pdd.CLE_REPONSE: {"goods_list": [], "total_count": 0}}), [])
        with self.assertRaises(RuntimeError):
            pdd.convertir({"error_response": {"error_code": 10001, "error_msg": "签名错误"}})


class TestRechercher(unittest.TestCase):
    def test_flux_complet_un_appel_de_lien(self):
        recherche = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        lien = {pdd.CLE_REPONSE_LIEN: {"goods_promotion_url_list": [
            {"mobile_short_url": f"https://p.pinduoduo.com/{i}"} for i in range(3)]}}
        reps = [mock.Mock(json=mock.Mock(return_value=recherche)),
                mock.Mock(json=mock.Mock(return_value=lien))]
        src = pdd.Pinduoduo()
        with mock.patch.dict(os.environ, ENV), mock.patch.object(src, "post", side_effect=reps) as post:
            prods = src.rechercher("耳机", 20)
        self.assertEqual(post.call_count, 2)
        envoye = post.call_args_list[1].kwargs["data"]
        self.assertEqual(envoye["type"], pdd.METHODE_LIEN)
        self.assertEqual(envoye["search_id"], "20261230_search_abc123")
        self.assertEqual(len(json.loads(envoye["goods_sign_list"])), 4)
        self.assertEqual(prods[0].url, "https://p.pinduoduo.com/0")

    def test_lien_en_panne_ne_casse_pas(self):
        recherche = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        src = pdd.Pinduoduo()
        with mock.patch.dict(os.environ, ENV), mock.patch.object(
                src, "post", side_effect=[mock.Mock(json=mock.Mock(return_value=recherche)),
                                          TimeoutError("lent")]):
            prods = src.rechercher("耳机", 2)
        self.assertEqual(len(prods), 2)
        self.assertIn("yangkeduo.com/search_result", prods[0].url)

    def test_sans_second_appel(self):
        recherche = json.loads(ECHANTILLON.read_text(encoding="utf-8"))
        src = pdd.Pinduoduo()
        with mock.patch.dict(os.environ, {**ENV, "PINDUODUO_LIENS": "0"}), mock.patch.object(
                src, "post", return_value=mock.Mock(json=mock.Mock(return_value=recherche))) as post:
            src.rechercher("耳机")
        self.assertEqual(post.call_count, 1)

    def test_attributs(self):
        s = pdd.Pinduoduo()
        self.assertEqual((s.nom, s.cout, s.marches), ("pinduoduo", "gratuit", ("cn", "fr")))
        self.assertLessEqual(s.delai, 8)


if __name__ == "__main__":
    unittest.main()

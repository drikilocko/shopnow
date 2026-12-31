import os
import unittest
from unittest import mock

from comparateur import traduction
from comparateur.score import pertinence


class TestTraduction(unittest.TestCase):
    def test_glossaire(self):
        v = traduction.vers_chinois
        self.assertEqual(v("écouteurs bluetooth"), "蓝牙耳机")
        self.assertEqual(v("Robe d'été femme"), "夏季连衣裙 女")
        self.assertEqual(v("perceuse sans fil 18V"), "无线电钻 18v")

    def test_marques_et_references_gardees(self):
        self.assertEqual(traduction.vers_chinois("coque iPhone 15"), "手机壳 iphone 15")

    def test_deja_en_chinois(self):
        self.assertEqual(traduction.vers_chinois("蓝牙耳机"), "蓝牙耳机")

    def test_en_ligne_desactive_par_defaut(self):
        with mock.patch.dict(os.environ, {"COMPARATEUR_TRADUCTION_EN_LIGNE": ""}), \
             mock.patch.object(traduction, "_en_ligne", side_effect=AssertionError("appel réseau")):
            self.assertTrue(traduction.vers_chinois("machin inconnu"))

    def test_en_ligne_si_active(self):
        with mock.patch.dict(os.environ, {"COMPARATEUR_TRADUCTION_EN_LIGNE": "1"}), \
             mock.patch.object(traduction, "_en_ligne", return_value="未知东西"):
            self.assertEqual(traduction.vers_chinois("machin inconnu"), "未知东西")

    def test_pertinence_titre_chinois(self):
        self.assertEqual(pertinence("écouteurs bluetooth", "小米蓝牙耳机 真无线降噪"), 1.0)
        self.assertEqual(pertinence("écouteurs bluetooth", "手机壳 硅胶 防摔"), 0.0)


if __name__ == "__main__":
    unittest.main()

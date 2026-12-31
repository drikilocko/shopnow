"""Catalogue des plateformes françaises : cohérence du JSON, correspondance des marchands, état, routes."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from flask import Flask

from comparateur import flux, plateformes

CSV = ("merchant_name,product_name,search_price,aw_deep_link,merchant_image_url,currency\n"
       "Cdiscount FR,Aspirateur balai sans fil,129.99,https://www.awin1.com/pclick.php?p=1&a=2&m=6948,"
       "https://i2.cdscdn.com/pdt2/1/a.jpg,EUR\n"
       "Fnac FR,Casque bluetooth,79.00,https://www.awin1.com/pclick.php?p=3&a=2&m=12665,"
       "https://static.fnac-static.com/m.jpg,EUR\n")


class Catalogue(unittest.TestCase):
    def test_champs_et_valeurs(self):
        res = plateformes.reseaux()
        liste = plateformes.plateformes()
        self.assertGreaterEqual(len(liste), 30)
        noms = [p["nom"] for p in liste]
        self.assertEqual(len(noms), len(set(noms)), "noms en double")
        for p in liste:
            with self.subTest(p["nom"]):
                for champ in ("nom", "domaine", "categories", "reseaux", "flux_produits", "api_officielle",
                              "acces_legal", "cdn_images", "inscription", "notes"):
                    self.assertIn(champ, p)
                self.assertIn(p["acces_legal"], plateformes.ACCES)
                self.assertIn(p["flux_produits"], (True, False, "à vérifier"))
                for r in p["reseaux"]:
                    self.assertIn(r, res)
                if p["acces_legal"] == "api":
                    self.assertTrue(p["api_officielle"])
                if p["acces_legal"] == "flux":
                    self.assertTrue(p["reseaux"], "un accès par flux suppose un réseau")
                if p["inscription"]:
                    self.assertTrue(p["inscription"].startswith("https://"))

    def test_sans_acces_legal(self):
        aucun = {p["nom"] for p in plateformes.plateformes() if p["acces_legal"] == "aucun"}
        self.assertTrue({"Leboncoin", "Vinted"} <= aucun)

    def test_cdn_marchands(self):
        cdn = plateformes.cdn_marchands()
        self.assertIn("cdscdn.com", cdn["cdiscount.com"])
        self.assertIn("ltwebstatic.com", cdn["shein.com"])        # fr.shein.com -> shein.com
        self.assertIn("ztat.net", cdn["zalando.fr"])
        self.assertIn("e.leclerc", cdn["e.leclerc"])
        for dom, v in cdn.items():
            self.assertIsInstance(v, tuple)
            self.assertIn(dom, v)                                  # le domaine propre est toujours admis

    def test_json_absent(self):
        self.assertEqual(plateformes.cdn_marchands(Path("introuvable.json")), {})


class Correspondance(unittest.TestCase):
    def test_noms(self):
        cas = {"Cdiscount FR": "cdiscount.com", "E.Leclerc": "e.leclerc", "SHEIN FR": "fr.shein.com",
               "Back Market FR": "backmarket.fr", "BackMarket": "backmarket.fr", "BUT FR": "but.fr",
               "H&M": "hm.com", "Nocibe": "nocibe.fr", "Leroy Merlin": "leroymerlin.fr"}
        for nom, dom in cas.items():
            with self.subTest(nom):
                self.assertEqual(plateformes.domaine_pour(nom), dom)

    def test_pas_de_faux_positif(self):
        for nom in ("Butagaz", "Boutique Inconnue", "", "Actionnaire Shop"):
            with self.subTest(nom):
                self.assertIsNone(plateformes.domaine_pour(nom))

    def test_url_affiliee(self):
        url = "https://www.awin1.com/cread.php?awinmid=1&ued=https%3A%2F%2Fwww.darty.com%2Fp%2F1"
        self.assertEqual(plateformes.domaine_pour("Marchand 42", url), "darty.com")
        self.assertEqual(plateformes.domaine_pour(None, "https://www.manomano.fr/p/1"), "manomano.fr")


class Etat(unittest.TestCase):
    def ligne(self, lignes, nom):
        return next(l for l in lignes if l["nom"] == nom)

    def test_statuts(self):
        lignes = plateformes.etat(marchands=[("Cdiscount FR", 10, "https://www.awin1.com/pclick.php?p=1")],
                                  actives={"amazon", "kelkoo"})
        self.assertEqual(len(lignes), len(plateformes.plateformes()))
        cd = self.ligne(lignes, "Cdiscount")
        self.assertEqual((cd["statut"], cd["produits"]), ("connectee", 10))
        self.assertEqual(self.ligne(lignes, "Amazon")["statut"], "connectee")
        self.assertEqual(self.ligne(lignes, "Fnac")["statut"], "partielle")      # Kelkoo actif
        self.assertEqual(self.ligne(lignes, "Vinted")["statut"], "aucun_acces")
        sh = self.ligne(lignes, "SHEIN")
        self.assertEqual(sh["statut"], "a_brancher")
        self.assertIn("Awin", sh["detail"])
        self.assertIn("awin.com", sh["a_faire"])
        r = plateformes.resume(lignes)
        self.assertEqual(sum(r.values()), len(lignes))

    def test_flux_db_reelle(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            csv = Path(tmp) / "awin.csv"
            csv.write_text(CSV, encoding="utf-8")
            with mock.patch.dict(os.environ, {"FLUX_DB": str(Path(tmp) / "flux.db")}):
                plateformes._cache_flux.update(cle=None)
                self.assertEqual(plateformes._marchands_flux(), [])        # pas de base
                flux.importer(str(csv), "awin", journal=lambda *a: None)
                flux.fermer_lecture()
                plateformes._cache_flux.update(cle=None)
                lignes = plateformes.etat(actives=set())
                self.assertEqual(self.ligne(lignes, "Cdiscount")["statut"], "connectee")
                self.assertEqual(self.ligne(lignes, "Fnac")["produits"], 1)
                self.assertEqual(self.ligne(lignes, "Darty")["statut"], "a_brancher")
            plateformes._cache_flux.update(cle=None)


class Routes(unittest.TestCase):
    def setUp(self):
        ici = Path(plateformes.__file__).parent
        app = Flask(__name__, template_folder=str(ici / "templates"), static_folder=str(ici / "static"))
        app.register_blueprint(plateformes.bp)
        self.client = app.test_client()

    def test_api(self):
        with mock.patch.object(plateformes, "_marchands_flux", return_value=[]), \
                mock.patch.object(plateformes, "_sources_actives", return_value=set()):
            r = self.client.get("/api/plateformes")
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual(len(j["plateformes"]), len(plateformes.plateformes()))
        self.assertIn("awin", j["reseaux"])
        self.assertEqual(j["resume"]["connectee"], 0)

    def test_page(self):
        r = self.client.get("/plateformes")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"plateformes.js", r.data)


if __name__ == "__main__":
    unittest.main()

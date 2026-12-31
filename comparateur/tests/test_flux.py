"""Tests hors ligne de l'index des flux d'affiliation (aucun appel réseau)."""
from __future__ import annotations

import gzip
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from comparateur import flux
from comparateur.sources.flux_affiliation import FluxAffiliation

ECH = Path(__file__).parent / "echantillons"
AWIN = ECH / "flux_awin.csv"
EFFI = ECH / "flux_effiliation.xml"

GOOGLE_RSS = """<?xml version="1.0"?>
<rss xmlns:g="http://base.google.com/ns/1.0" version="2.0"><channel><title>Flux</title>
<item><g:id>LR-1</g:id><title>Canapé d'angle convertible gris</title>
<link>https://www.exemple-laredoute.fr/canape</link><g:image_link>https://img/c.jpg</g:image_link>
<g:price>799.00 EUR</g:price><g:sale_price>599.00 EUR</g:sale_price><g:brand>La Redoute Intérieurs</g:brand>
<g:availability>in stock</g:availability></item>
</channel></rss>"""

SANS_BOUTIQUE = "designation;prix;lien\nTondeuse électrique 1600W;149,00;https://www.exemple.fr/tondeuse\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = Path(self.tmp) / "flux.db"
        self.env = mock.patch.dict(os.environ, {"FLUX_DB": str(self.db)})
        self.env.start()

    def tearDown(self):
        flux.fermer_lecture()
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def importer(self, chemin, **kw):
        return flux.importer(str(chemin), journal=lambda *_: None, **kw)


class TestCorrespondance(unittest.TestCase):
    def test_detection(self):
        self.assertEqual(flux.detecter_reseau(["aw_deep_link", "product_name"]), "awin")
        self.assertEqual(flux.detecter_reseau(["TDProductId", "name", "price"]), "tradedoubler")
        self.assertEqual(flux.detecter_reseau(["id_produit", "nom_produit", "prix"]), "effiliation")
        self.assertEqual(flux.detecter_reseau(["g:id", "title", "link", "g:price"]), "google")
        self.assertEqual(flux.detecter_reseau(["foo", "bar"]), "csv")

    def test_carte_awin(self):
        cols = AWIN.read_text(encoding="utf-8").splitlines()[0].split(",")
        c = flux.correspondance(cols, "awin")
        self.assertEqual(c["titre"], "product_name")
        self.assertEqual(c["prix"], "search_price")
        self.assertEqual(c["url"], "aw_deep_link")
        self.assertEqual(c["boutique"], "merchant_name")
        self.assertEqual(c["note"], "average_rating")
        self.assertEqual(c["image"], "merchant_image_url")

    def test_carte_tradedoubler(self):
        c = flux.correspondance(["name", "productUrl", "imageUrl", "price", "currency", "programName",
                                 "shippingCost", "TDProductId"], "tradedoubler")
        self.assertEqual((c["titre"], c["url"], c["boutique"], c["id"]),
                         ("name", "productUrl", "programName", "TDProductId"))

    def test_normalisations(self):
        self.assertEqual(flux._stock("in stock"), 1)
        self.assertEqual(flux._stock("out of stock"), 0)
        self.assertEqual(flux._stock("0"), 0)
        self.assertIsNone(flux._stock(""))
        self.assertEqual(flux._note("9.0"), 4.5)
        self.assertEqual(flux._note("88"), 4.4)
        self.assertEqual(flux._jours("3 à 5 jours ouvrés"), 5)
        self.assertEqual(flux._jours("24h"), 1)
        self.assertEqual(flux._jours("2 semaines"), 14)
        self.assertEqual(flux.masquer("https://productdata.awin.com/datafeed/download/apikey/abc123/fid/1/"),
                         "https://productdata.awin.com/datafeed/download/apikey/***/fid/1/")
        self.assertEqual(flux.masquer("https://x/?token=SECRET&fid=2"), "https://x/?token=***&fid=2")


class TestImport(Base):
    def test_awin_csv(self):
        s = self.importer(AWIN)
        self.assertEqual(s["reseau"], "awin")
        self.assertEqual(s["produits"], 5)
        self.assertEqual(s["ignores"], 1)  # la ligne sans prix
        res = flux.chercher("dyson")
        self.assertEqual(len(res), 1)
        r = res[0]
        self.assertEqual(r["boutique"], "Boulanger")
        self.assertEqual(r["prix"], 299.0)
        self.assertEqual(r["prix_barre"], 399.0)
        self.assertEqual(r["frais_livraison"], 0.0)
        self.assertEqual(r["note"], 4.6)
        self.assertEqual(r["nb_avis"], 1287)
        self.assertEqual(r["delai"], 3)
        self.assertTrue(r["url"].startswith("https://www.awin1.com/"))
        cafe = flux.chercher("cafetiere")[0]
        self.assertEqual((cafe["prix"], cafe["frais_livraison"]), (34.99, 4.99))  # virgules décimales

    def test_effiliation_xml(self):
        s = self.importer(EFFI)
        self.assertEqual(s["reseau"], "effiliation")
        self.assertEqual(s["produits"], 2)
        r = flux.chercher("tente quechua")[0]
        self.assertEqual((r["boutique"], r["prix"], r["prix_barre"], r["marque"]),
                         ("Decathlon", 89.99, 119.99, "Quechua"))
        self.assertIn("decathlon.fr", r["url"].replace("%2F", "/"))
        self.assertEqual(flux.chercher("velo electrique"), [])  # en rupture : exclu

    def test_google_rss_promo(self):
        f = Path(self.tmp) / "g.xml"
        f.write_text(GOOGLE_RSS, encoding="utf-8")
        self.importer(f, boutique="La Redoute")
        r = flux.chercher("canape")[0]
        self.assertEqual((r["prix"], r["prix_barre"], r["devise"], r["boutique"]),
                         (599.0, 799.0, "EUR", "La Redoute"))

    def test_generique_point_virgule_sans_boutique(self):
        f = Path(self.tmp) / "x.csv"
        f.write_text(SANS_BOUTIQUE, encoding="cp1252")
        s = self.importer(f, reseau="csv")
        self.assertEqual(s["produits"], 1)
        r = flux.chercher("tondeuse electrique")[0]
        self.assertEqual((r["prix"], r["boutique"]), (149.0, "www.exemple.fr"))
        self.assertEqual(r["titre"], "Tondeuse électrique 1600W")  # cp1252 bien décodé

    def test_gzip_et_zip(self):
        gz = Path(self.tmp) / "awin.csv.gz"
        gz.write_bytes(gzip.compress(AWIN.read_bytes()))
        self.assertEqual(self.importer(gz)["produits"], 5)
        zp = Path(self.tmp) / "effi.zip"
        with zipfile.ZipFile(zp, "w") as z:
            z.write(EFFI, "catalogue.xml")
        self.assertEqual(self.importer(zp)["produits"], 2)
        self.assertEqual(len(flux.chercher("ecouteurs")), 1)

    def test_reimport_remplace(self):
        f = Path(self.tmp) / "catalogue.csv"
        shutil.copy(AWIN, f)
        self.importer(f)
        self.importer(f)  # upsert : pas de doublons
        self.assertEqual(flux.statistiques()["produits"], 5)
        # le même flux réduit à 2 lignes : les produits disparus sont retirés
        f.write_text("\n".join(AWIN.read_text(encoding="utf-8").splitlines()[:3]) + "\n", encoding="utf-8")
        s = self.importer(f)
        self.assertEqual((s["produits"], s["supprimes"]), (2, 3))
        self.assertEqual(flux.statistiques()["produits"], 2)
        self.assertEqual(flux.chercher("bosch"), [])
        # un autre flux s'ajoute sans toucher au premier ; l'URL est stockée sans son jeton
        with mock.patch.object(flux, "_telecharger", return_value=EFFI):
            self.importer("https://exemple/flux?token=SECRET")
        st = flux.statistiques()
        self.assertEqual(st["produits"], 4)
        self.assertNotIn("SECRET", str(st["flux"]))

    def test_flux_invalide(self):
        f = Path(self.tmp) / "vide.csv"
        f.write_text("a,b\n1,2\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.importer(f)


class TestRecherche(Base):
    def setUp(self):
        super().setUp()
        self.importer(AWIN)
        self.importer(EFFI)

    def test_accents_et_prefixes(self):
        self.assertEqual(len(flux.chercher("écouteurs")), 1)
        self.assertEqual(len(flux.chercher("ECOUTEUR")), 1)      # préfixe, casse
        self.assertEqual(len(flux.chercher("electromenager")), 2)  # catégorie avec accent
        self.assertEqual(flux.chercher("perc bosch")[0]["boutique"], "ManoMano")

    def test_rupture_exclue(self):
        self.assertFalse(any("JBL" in r["titre"] for r in flux.chercher("ecouteurs")))

    def test_repli_ou(self):
        # aucun produit n'a tous les mots : on rend quand même ce qui correspond à l'un d'eux
        res = flux.chercher("dyson licorne")
        self.assertEqual([r["marque"] for r in res], ["Dyson"])

    def test_vide(self):
        self.assertEqual(flux.chercher("  !! "), [])
        self.assertEqual(flux.chercher("zzzzzz"), [])

    def test_caracteres_speciaux(self):
        self.assertIsInstance(flux.chercher('"tente" AND OR NOT ( * :'), list)

    def test_source(self):
        s = FluxAffiliation()
        self.assertTrue(s.disponible())
        self.assertEqual(s.manquantes(), [])
        p = s.rechercher("aspirateur sans fil")[0]
        self.assertEqual((p.source, p.vendeur, p.extra["boutique"], p.devise), ("flux", "Boulanger", "Boulanger", "EUR"))
        self.assertEqual(p.prix, 299.0)
        self.assertEqual(p.note, 4.6)

    def test_repli_like_sans_fts(self):
        con = flux.connecter()
        con.execute("DROP TABLE produits_fts")
        con.commit()
        con.close()
        self.assertEqual(len(flux.chercher("écouteurs sony")), 1)


class TestSourceAbsente(Base):
    def test_indisponible(self):
        s = FluxAffiliation()
        self.assertFalse(s.disponible())
        self.assertEqual(flux.chercher("tente"), [])
        self.assertIn("python -m comparateur.flux importer", s.manquantes()[0])

    def test_urls_configurees(self):
        with mock.patch.dict(os.environ, {"FLUX_URLS": "https://a/1 awin, https://b/2"}):
            self.assertEqual(flux.urls_configurees(), [("https://a/1", "awin"), ("https://b/2", None)])


if __name__ == "__main__":
    unittest.main()

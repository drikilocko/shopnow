"""Lecture de la page de recherche complète d'Alibaba (secours quand /g/ n'existe pas)."""
import unittest
from pathlib import Path

from comparateur.sources import alibaba_nav as a

PAGE = (Path(__file__).parent / "echantillons" / "nav_alibaba_recherche.html").read_text(encoding="utf-8")


class RechercheLibre(unittest.TestCase):
    def test_produits_lus_avec_photo_prix_et_lien(self):
        ps = a.convertir_recherche_html(PAGE)
        self.assertGreaterEqual(len(ps), 2)
        for p in ps:
            self.assertEqual(p.source, "alibaba_nav")
            self.assertTrue(p.titre)
            self.assertGreater(p.prix, 0)
            self.assertTrue(p.url.startswith("https://www.alibaba.com/product-detail/"))
            self.assertTrue(p.image and p.image.startswith("https://") and "alicdn.com" in p.image)
            self.assertGreaterEqual(p.quantite_min, 1)

    def test_annonces_payantes_ecartees(self):
        carte = PAGE.split("fy26-product-card-wrapper")[1]
        pub = "<html>fy26-product-card-wrapper" + carte.replace("is_ad=false", "is_ad=true", 1)
        self.assertEqual(a.convertir_recherche_html(pub), [])

    def test_page_vide(self):
        self.assertEqual(a.convertir_recherche_html(""), [])
        self.assertEqual(a.convertir_recherche_html("<html>rien</html>"), [])


if __name__ == "__main__":
    unittest.main()

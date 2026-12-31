"""pipeline_images.preparer : ordre des étapes, modules facultatifs absents, budget, option photo obligatoire."""
import os
import time
import unittest
from unittest import mock

from comparateur import pipeline_images as pi
from comparateur.modele import Produit


def P(titre, image=None, source="aliexpress", url="https://www.aliexpress.com/item/1.html", **extra):
    return Produit(source=source, id=titre, titre=titre, prix=10.0, devise="EUR", url=url, image=image,
                   extra=dict(extra))


class FauxPhotos:
    """Remplace photos_boutique : pose une photo de page sur les produits sans photo."""
    def __init__(self, titre_page="Lampe de bureau LED articulée", dormir=0.0, lever=False):
        self.titre_page, self.dormir, self.lever, self.appels = titre_page, dormir, lever, []

    def completer(self, produits, budget_s=2.0):
        self.appels.append(budget_s)
        if self.lever:
            raise RuntimeError("réseau")
        time.sleep(min(self.dormir, budget_s))
        for p in produits:
            if not p.image:
                p.image = "https://www.maboutique.fr/media/lampe.jpg"
                p.extra.update(image_source="page boutique", image_methode="og",
                               titre_page=self.titre_page, url_page_finale=p.url)


class FauxUrl:
    def __init__(self):
        self.ordre = []

    def ameliorer(self, url, source=None):
        self.ordre.append(("ameliorer", url))
        return url.replace("_50x50.jpg", "_480x480.jpg")

    def via_proxy(self, url):
        self.ordre.append(("via_proxy", url))
        return "/img?u=" + url if "pddpic" in url else url


class Preparer(unittest.TestCase):
    def test_sans_modules_facultatifs(self):
        with mock.patch.object(pi, "photos_boutique", None), mock.patch.object(pi, "images_url", None):
            a = P("Casque Bluetooth X200", "https://ae01.alicdn.com/kf/H1.jpg")
            b = P("Lampe LED", "https://upload.wikimedia.org/lampe.jpg")
            res = pi.preparer([a, b])
        self.assertEqual(res, [a, b])
        self.assertEqual(a.image, "https://ae01.alicdn.com/kf/H1.jpg")
        self.assertIsNone(b.image)
        self.assertIn("image_rejetee", b.extra)

    def test_avec_tous_les_modules_ordre(self):
        url = FauxUrl()
        photos = FauxPhotos()
        a = P("Casque Bluetooth X200", "https://ae01.alicdn.com/kf/H1.jpg_50x50.jpg")
        b = P("Lampe de bureau LED articulée", None, source="google_shopping",
              url="https://www.maboutique.fr/lampe-led")
        c = P("Gourde inox 1L", "https://img.pddpic.com/a.jpeg", source="pinduoduo",
              url="https://mobile.yangkeduo.com/goods.html?goods_id=1")
        with mock.patch.object(pi, "photos_boutique", photos), mock.patch.object(pi, "images_url", url):
            pi.preparer([a, b, c], budget_s=1.0)
        self.assertEqual(len(photos.appels), 1)
        self.assertEqual(a.image, "https://ae01.alicdn.com/kf/H1.jpg_480x480.jpg")   # agrandie puis vérifiée
        self.assertEqual(b.image, "https://www.maboutique.fr/media/lampe.jpg")       # photo de page acceptée
        self.assertEqual(c.image, "/img?u=https://img.pddpic.com/a.jpeg")           # proxifiée en dernier
        self.assertTrue(c.extra["image_verifiee"])
        etapes = [e for e, _ in url.ordre]
        self.assertLess(max(i for i, e in enumerate(etapes) if e == "ameliorer"),
                        min(i for i, e in enumerate(etapes) if e == "via_proxy"))
        # via_proxy n'est appelé que sur des URL réelles déjà contrôlées
        self.assertTrue(all(u.startswith("https://") for e, u in url.ordre if e == "via_proxy"))

    def test_photo_de_page_qui_ne_correspond_pas(self):
        photos = FauxPhotos(titre_page="Aspirateur robot laveur")
        b = P("Lampe de bureau LED articulée", None, source="google_shopping",
              url="https://www.maboutique.fr/lampe-led")
        with mock.patch.object(pi, "photos_boutique", photos), mock.patch.object(pi, "images_url", None):
            pi.preparer([b])
        self.assertIsNone(b.image)

    def test_modules_qui_levent_ne_cassent_rien(self):
        class Casse:
            def ameliorer(self, *a):
                raise ValueError

            def via_proxy(self, *a):
                raise ValueError
        a = P("Casque Bluetooth X200", "https://ae01.alicdn.com/kf/H1.jpg")
        with mock.patch.object(pi, "photos_boutique", FauxPhotos(lever=True)), \
                mock.patch.object(pi, "images_url", Casse()):
            res = pi.preparer([a])
        self.assertEqual(res, [a])
        self.assertEqual(a.image, "https://ae01.alicdn.com/kf/H1.jpg")

    def test_controle_en_erreur_aucune_photo(self):
        a = P("Casque Bluetooth X200", "https://ae01.alicdn.com/kf/H1.jpg")
        with mock.patch.object(pi, "photos_boutique", None), mock.patch.object(pi, "images_url", None), \
                mock.patch.object(pi.controle_images, "verifier", side_effect=RuntimeError):
            pi.preparer([a])
        self.assertIsNone(a.image)

    def test_budget_respecte(self):
        photos = FauxPhotos(dormir=5.0)
        t0 = time.time()
        with mock.patch.object(pi, "photos_boutique", photos), mock.patch.object(pi, "images_url", None):
            pi.preparer([P("Lampe de bureau LED articulée", None, url="https://www.maboutique.fr/l")],
                        budget_s=0.3)
        self.assertLess(time.time() - t0, 1.0)
        self.assertLessEqual(photos.appels[0], 0.3)

    def test_budget_nul(self):
        photos = FauxPhotos()
        with mock.patch.object(pi, "photos_boutique", photos), mock.patch.object(pi, "images_url", None):
            pi.preparer([P("x", None)], budget_s=0)
        self.assertEqual(photos.appels, [0.0])


class PhotoObligatoire(unittest.TestCase):
    def _lot(self):
        return [P("Casque Bluetooth X200", "https://ae01.alicdn.com/kf/H1.jpg"),
                P("Lampe LED", "https://upload.wikimedia.org/lampe.jpg"),
                P("Gourde inox", None)]

    def test_par_defaut_tout_reste_liste(self):
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(pi, "photos_boutique", None):
            os.environ.pop("COMPARATEUR_PHOTO_OBLIGATOIRE", None)
            res = pi.preparer(self._lot())
        self.assertEqual(len(res), 3)
        self.assertEqual(sum(1 for p in res if p.image), 1)

    def test_option_masque_les_produits_sans_photo(self):
        with mock.patch.dict(os.environ, {"COMPARATEUR_PHOTO_OBLIGATOIRE": "1"}), \
                mock.patch.object(pi, "photos_boutique", None):
            res = pi.preparer(self._lot())
        self.assertEqual([p.titre for p in res], ["Casque Bluetooth X200"])

    def test_option_a_zero(self):
        with mock.patch.dict(os.environ, {"COMPARATEUR_PHOTO_OBLIGATOIRE": "0"}), \
                mock.patch.object(pi, "photos_boutique", None):
            self.assertEqual(len(pi.preparer(self._lot())), 3)


class Recherche(unittest.TestCase):
    def test_recherche_appelle_le_pipeline(self):
        from comparateur import recherche
        vus = []

        def faux(produits, budget_s=2.0):
            vus.append(budget_s)
            return produits
        with mock.patch.object(pi, "preparer", side_effect=faux), \
                mock.patch.object(recherche, "sources_du_marche", return_value=[]):
            res = recherche.rechercher("lampe", attente=0.5)
        self.assertEqual(len(vus), 1)
        self.assertLessEqual(vus[0], 0.5)
        self.assertEqual(res["produits"], [])


if __name__ == "__main__":
    unittest.main()

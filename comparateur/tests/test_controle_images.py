"""Règles de controle_images : jamais une photo qui ne vient pas de la boutique ou ne correspond pas."""
import os
import unittest
from unittest import mock

from comparateur import controle_images as ci
from comparateur.modele import Produit


def P(source="aliexpress", titre="Casque Bluetooth sans fil X200 réduction de bruit", image=None,
      url="https://www.aliexpress.com/item/1005001.html", **extra):
    return Produit(source=source, id=titre[:20], titre=titre, prix=20.0, devise="EUR", url=url,
                   image=image, extra=dict(extra))


def ok(p):
    ci.verifier([p])
    return p.image is not None


class RegleDemo(unittest.TestCase):
    def test_demo_jamais_de_photo(self):
        p = P(source="demo", image="https://ae01.alicdn.com/kf/Habc.jpg", url="#")
        self.assertFalse(ok(p))
        self.assertIn("démonstration", p.extra["image_rejetee"])

    def test_drapeau_demo(self):
        p = P(image="https://ae01.alicdn.com/kf/Habc.jpg", demo=True)
        self.assertFalse(ok(p))

    def test_sans_image_reste_sans_image(self):
        p = P(image=None)
        self.assertFalse(ok(p))
        self.assertNotIn("image_rejetee", p.extra)


class RegleProvenance(unittest.TestCase):
    CAS_BONS = [
        ("aliexpress", "https://ae01.alicdn.com/kf/Habc123.jpg_480x480.jpg", "https://www.aliexpress.com/item/1.html"),
        ("aliexpress", "https://ae-pic-a1.aliexpress-media.com/kf/S1.jpg", "https://fr.aliexpress.com/item/1.html"),
        ("ebay", "https://i.ebayimg.com/images/g/AbC/s-l500.jpg", "https://www.ebay.fr/itm/123"),
        ("amazon", "https://m.media-amazon.com/images/I/71abc._AC_SL500_.jpg", "https://www.amazon.fr/dp/B0"),
        ("shein", "https://img.ltwebstatic.com/images3_pi/2024/a_thumbnail_405x552.jpg", "https://fr.shein.com/x-p-1.html"),
        ("temu", "https://img.kwcdn.com/product/fancy/abc.jpg", "https://www.temu.com/g-1.html"),
        ("taobao", "https://img.alicdn.com/bao/uploaded/i1/abc.jpg", "https://item.taobao.com/item.htm?id=1"),
        ("jd", "https://img14.360buyimg.com/n1/jfs/t1/abc.jpg", "https://item.jd.com/1.html"),
        ("pinduoduo", "https://img.pddpic.com/mms-material-img/abc.jpeg", "https://mobile.yangkeduo.com/goods.html?goods_id=1"),
        ("alibaba", "https://sc04.alicdn.com/kf/Habc.jpg", "https://www.alibaba.com/product-detail/_1.html"),
        ("shopify", "https://cdn.shopify.com/s/files/1/0001/products/casque.jpg?v=1", "https://maboutique.fr/products/casque"),
        ("shopify", "https://maboutique.fr/cdn/shop/files/casque.jpg", "https://maboutique.fr/products/casque"),
        ("woocommerce", "https://maboutique.fr/wp-content/uploads/2024/01/casque-600x600.jpg", "https://maboutique.fr/produit/casque/"),
        ("woocommerce", "https://i0.wp.com/maboutique.fr/wp-content/uploads/casque.jpg", "https://maboutique.fr/produit/casque/"),
        ("woocommerce", "https://cdn.maboutique.fr/uploads/casque.jpg", "https://www.maboutique.fr/produit/casque/"),
        ("google_shopping", "https://encrypted-tbn0.gstatic.com/shopping?q=tbn:ANd9GcR", "https://www.google.com/shopping/product/1"),
        ("google_shopping", "https://serpapi.com/searches/abc/images/def.webp", "https://www.google.com/shopping/product/1"),
        ("produits_temps_reel", "https://encrypted-tbn2.gstatic.com/shopping?q=tbn:X", "https://www.darty.com/nav/1"),
        # agrégateur dont la photo est sur le CDN du marchand vers lequel pointe l'offre
        ("google_shopping", "https://m.media-amazon.com/images/I/71a.jpg", "https://www.amazon.fr/dp/B01"),
        ("produits_temps_reel", "https://i2.cdscdn.com/pdt2/1/2/3/casque.jpg", "https://www.cdiscount.com/f-1.html"),
        # flux d'affiliation : CDN du réseau, domaine du marchand (lien profond)
        ("flux", "https://images2.productserve.com/?w=200&url=x", "https://www.awin1.com/pclick.php?p=1"),
        ("flux", "https://static.fnac-static.com/multimedia/casque.jpg",
         "https://www.awin1.com/cread.php?ued=https%3A%2F%2Fwww.fnac.com%2Fa123"),
        ("flux", "https://media.boulanger.com/casque.jpg", "https://www.boulanger.com/ref/1"),
    ]

    def test_hotes_de_la_boutique_acceptes(self):
        for src, img, url in self.CAS_BONS:
            with self.subTest(src=src, img=img):
                p = P(source=src, image=img, url=url)
                self.assertTrue(ok(p), p.extra.get("image_rejetee"))
                self.assertTrue(p.extra["image_verifiee"])

    CAS_MAUVAIS = [
        ("aliexpress", "https://i.ebayimg.com/images/g/x/s-l500.jpg"),          # CDN d'une autre boutique
        ("ebay", "https://ae01.alicdn.com/kf/H1.jpg"),
        ("amazon", "https://upload.wikimedia.org/wikipedia/commons/a/casque.jpg"),  # banque d'images
        ("shein", "https://api.openverse.org/v1/images/x/thumb/"),
        ("temu", "https://img.ltwebstatic.com/images3_pi/a.jpg"),
        ("aliexpress", "https://encrypted-tbn0.gstatic.com/shopping?q=tbn:X"),  # vignette Google hors agrégateur
        ("google_shopping", "https://serpapi.com/assets/logo.png"),
        ("google_shopping", "https://images.unsplash.com/photo-1"),
        ("shopify", "https://cdn.autreboutique.com/casque.jpg"),
        ("woocommerce", "https://i0.wp.com/autresite.fr/wp-content/uploads/casque.jpg"),
        ("inconnue", "https://cdn.example.org/casque.jpg"),
    ]

    def test_hotes_sans_rapport_refuses(self):
        urls = {"google_shopping": "https://www.google.com/shopping/product/1",
                "shopify": "https://maboutique.fr/products/casque",
                "woocommerce": "https://maboutique.fr/produit/casque/",
                "inconnue": "https://www.boutique-inconnue.fr/p/1",
                "ebay": "https://www.ebay.fr/itm/1", "amazon": "https://www.amazon.fr/dp/B0",
                "shein": "https://fr.shein.com/x-p-1.html", "temu": "https://www.temu.com/g-1.html"}
        for src, img in self.CAS_MAUVAIS:
            with self.subTest(src=src, img=img):
                p = P(source=src, image=img, url=urls.get(src, "https://www.aliexpress.com/item/1.html"))
                self.assertFalse(ok(p))
                self.assertTrue(p.extra["image_rejetee"])

    def test_lien_google_ne_prouve_rien(self):
        p = P(source="produits_temps_reel", image="https://lh3.google.com/x.jpg",
              url="https://www.google.com/shopping/product/1")
        self.assertFalse(ok(p))

    def test_nom_de_boutique_dans_l_hote(self):
        p = P(source="flux", image="https://contents.mediadecathlon.com/p1/casque.jpg",
              url="https://track.reseau.example/clic?id=1", boutique="Decathlon")
        self.assertTrue(ok(p), p.extra.get("image_rejetee"))
        p = P(source="flux", image="https://cdn.shopify.com/x.jpg",
              url="https://track.reseau.example/clic?id=1", boutique="Shop")       # nom trop vague
        self.assertFalse(ok(p))

    def test_domaines_ajoutes_par_variable(self):
        img = "https://cdn.monreseau.example/casque.jpg"
        self.assertFalse(ok(P(source="flux", image=img, url="https://x.example/1")))
        with mock.patch.dict(os.environ, {"IMAGES_DOMAINES_FLUX": "monreseau.example"}):
            self.assertTrue(ok(P(source="flux", image=img, url="https://x.example/1")))

    def test_url_protocole_relatif_et_proxy(self):
        self.assertTrue(ok(P(image="//ae01.alicdn.com/kf/H1.jpg")))
        p = P(image="/img?u=https%3A%2F%2Fae01.alicdn.com%2Fkf%2FH1.jpg")
        self.assertTrue(ok(p))
        self.assertEqual(p.image, "https://ae01.alicdn.com/kf/H1.jpg")


class RegleGenerique(unittest.TestCase):
    MAUVAISES = [
        "https://ae01.alicdn.com/kf/placeholder.jpg",
        "https://cdn.shopify.com/s/files/1/0001/files/no-image-2048-5e88c1b20e087fb7bbe9a3771824e743.gif",
        "https://maboutique.fr/wp-content/uploads/woocommerce-placeholder-600x600.png",
        "https://maboutique.fr/images/logo.png",
        "https://maboutique.fr/assets/banner-soldes.jpg",
        "https://maboutique.fr/img/sprite.png",
        "https://maboutique.fr/icons/cart.png",
        "https://maboutique.fr/img/no_image.jpg",
        "https://maboutique.fr/img/image-not-available.jpg",
        "https://maboutique.fr/img/default.jpg",
        "https://maboutique.fr/img/blank.gif",
        "https://maboutique.fr/img/1x1.gif",
        "https://maboutique.fr/img/produit.svg",
        "https://maboutique.fr/favicon.ico",
        "https://m.media-amazon.com/images/G/08/x-locale/common/transparent-pixel.gif",
        "https://m.media-amazon.com/images/G/08/gno/sprites/nav.png",
        "https://img.alicdn.com/tps/i1/T1spaceball.gif",
        "https://misc.360buyimg.com/lib/img/e/x.png",
        "data:image/gif;base64,R0lGODlhAQABAAAAACw=",
        "javascript:alert(1)",
        "photo.jpg",
    ]

    def test_images_generiques_refusees(self):
        for img in self.MAUVAISES:
            with self.subTest(img=img):
                src = "amazon" if "amazon" in img else "jd" if "360buy" in img else "taobao" if "alicdn" in img \
                    else "shopify" if "shopify" in img else "woocommerce"
                p = P(source=src, image=img, url="https://maboutique.fr/produit/casque/")
                self.assertFalse(ok(p))
                self.assertTrue(p.extra["image_rejetee"])

    def test_mot_du_titre_pas_un_faux_positif(self):
        p = P(source="shopify", titre="T-shirt logo brodé coton bio",
              image="https://cdn.shopify.com/s/files/1/products/t-shirt-logo-brode.jpg",
              url="https://maboutique.fr/products/t-shirt")
        self.assertTrue(ok(p), p.extra.get("image_rejetee"))
        p = P(source="aliexpress", titre="Coque iPhone 15 transparente antichoc",
              image="https://ae01.alicdn.com/kf/coque-transparent.jpg")
        self.assertTrue(ok(p), p.extra.get("image_rejetee"))

    def test_mots_proches_non_generiques(self):
        # « silicone » contient « icon », « reloading »... : seuls les jetons entiers comptent
        p = P(titre="Coque silicone souple", image="https://ae01.alicdn.com/kf/coque-silicone-souple.jpg")
        self.assertTrue(ok(p), p.extra.get("image_rejetee"))

    def test_fonction_directe(self):
        self.assertIsNone(ci.image_generique("https://ae01.alicdn.com/kf/H8a.jpg_480x480.jpg", "Casque"))
        self.assertTrue(ci.image_generique("https://x.fr/coming-soon.png", "Casque"))


class RegleCoherence(unittest.TestCase):
    def test_meme_image_produits_differents_refusee_pour_tous(self):
        img = "https://ae01.alicdn.com/kf/Hpasse.jpg_480x480.jpg"
        a = P(titre="Casque Bluetooth sans fil X200 réduction de bruit", image=img)
        b = P(titre="Perceuse visseuse sans fil 18V deux batteries", image=img.replace("480x480", "220x220"))
        c = P(titre="Lampe de bureau LED articulée", image="https://ae01.alicdn.com/kf/Hlampe.jpg")
        ci.verifier([a, b, c])
        self.assertIsNone(a.image)
        self.assertIsNone(b.image)
        self.assertIn("passe-partout", a.extra["image_rejetee"])
        self.assertIsNotNone(c.image)

    def test_meme_image_variantes_acceptee(self):
        img = "https://ae01.alicdn.com/kf/Hcasque.jpg"
        a = P(titre="Casque Bluetooth sans fil X200 réduction de bruit noir", image=img)
        b = P(titre="Casque Bluetooth sans fil X200 réduction de bruit blanc", image=img + "_480x480.jpg")
        ci.verifier([a, b])
        self.assertIsNotNone(a.image)
        self.assertIsNotNone(b.image)

    def test_variantes_de_taille_courtes(self):
        self.assertTrue(ci.variantes("Robe longue fleurie taille M", "Robe longue fleurie taille XL"))
        self.assertFalse(ci.variantes("Lampe LED articulée noire", "Lampe LED pince flexible"))

    def test_cle_image_retire_les_tailles(self):
        paires = [
            ("https://ae01.alicdn.com/kf/H1.jpg_220x220.jpg", "https://ae02.alicdn.com/kf/H1.jpg_480x480q90.jpg_.webp"),
            ("https://i.ebayimg.com/images/g/A/s-l140.jpg", "https://i.ebayimg.com/images/g/A/s-l500.jpg"),
            ("https://m.media-amazon.com/images/I/71a._AC_US40_.jpg", "https://m.media-amazon.com/images/I/71a._AC_SL500_.jpg"),
            ("https://img10.360buyimg.com/n7/jfs/t1/a.jpg", "https://img14.360buyimg.com/n1/jfs/t1/a.jpg"),
            ("https://cdn.shopify.com/s/files/a_100x100.jpg?v=1", "https://cdn.shopify.com/s/files/a.jpg?v=2"),
            ("https://x.fr/wp-content/uploads/a-300x300.jpg", "http://www.x.fr/wp-content/uploads/a.jpg"),
        ]
        for u1, u2 in paires:
            with self.subTest(u1=u1):
                self.assertEqual(ci.cle_image(u1), ci.cle_image(u2))
        # Vignettes Google : l'identité est dans la requête
        self.assertNotEqual(ci.cle_image("https://encrypted-tbn0.gstatic.com/shopping?q=tbn:A"),
                            ci.cle_image("https://encrypted-tbn0.gstatic.com/shopping?q=tbn:B"))


class ReglePageBoutique(unittest.TestCase):
    def _page(self, titre_page="", methode="og", url_page=None, vignette=None, image=None,
              titre="Casque Bluetooth sans fil X200 réduction de bruit", url="https://www.darty.com/nav/casque-x200"):
        extra = {"image_source": "page boutique", "image_methode": methode,
                 "url_page_finale": url_page or url, "titre_page": titre_page}
        if vignette:
            extra["image_vignette"] = vignette
        return P(source="produits_temps_reel", titre=titre, url=url,
                 image=image or "https://image.darty.com/hifi/casque_x200.jpg", **extra)

    def test_titre_de_page_concordant(self):
        p = self._page("Casque sans fil X200 à réduction de bruit Bluetooth | Darty")
        self.assertTrue(ok(p), p.extra.get("image_rejetee"))
        self.assertIn("page boutique", p.extra["image_verifiee"])

    def test_titre_de_page_different(self):
        p = self._page("Perceuse visseuse sans fil 18V | Darty")
        self.assertFalse(ok(p))
        self.assertIn("autre produit", p.extra["image_rejetee"])

    def test_repli_sur_la_vignette(self):
        p = self._page("Aspirateur balai", vignette="https://encrypted-tbn0.gstatic.com/shopping?q=tbn:A")
        self.assertTrue(ok(p), p.extra.get("image_rejetee"))
        self.assertTrue(p.image.startswith("https://encrypted-tbn0"))
        self.assertIn("image_page_rejetee", p.extra)

    def test_repli_vignette_elle_aussi_controlee(self):
        p = self._page("Aspirateur balai", vignette="https://images.unsplash.com/x.jpg")
        self.assertFalse(ok(p))

    def test_sans_titre_jsonld_meme_url(self):
        self.assertTrue(ok(self._page("", methode="jsonld")))
        self.assertFalse(ok(self._page("", methode="og")))
        self.assertFalse(ok(self._page("", methode="jsonld", url_page="https://www.darty.com/autre-page")))

    def test_page_google_refusee(self):
        p = self._page("Casque Bluetooth sans fil X200 réduction de bruit",
                       url_page="https://www.google.com/shopping/product/1")
        self.assertFalse(ok(p))

    def test_photo_de_page_generique_refusee(self):
        p = self._page("Casque Bluetooth sans fil X200 réduction de bruit",
                       image="https://www.darty.com/static/logo-darty.png")
        self.assertFalse(ok(p))

    def test_cdn_tiers_refuse_meme_si_titre_concorde(self):
        p = self._page("Casque Bluetooth sans fil X200 réduction de bruit",
                       image="https://res.cloudinary.com/xyz/casque_x200.jpg")
        self.assertFalse(ok(p))
        self.assertIn("hors de la boutique", p.extra["image_rejetee"])

    def test_famille_de_domaines_de_la_page(self):
        for page, img in (("https://www.ldlc.com/fiche/PB001.html", "https://media.ldlc.com/r1600/ld/casque.jpg"),
                          ("https://www.electrodepot.fr/casque-x200.html",
                           "https://static.electrodepot-cdn.com/casque.jpg"),
                          ("https://www.cdiscount.com/f-1-casque.html", "https://i2.cdscdn.com/pdt2/casque.jpg")):
            with self.subTest(page=page):
                p = self._page("Casque Bluetooth sans fil X200 réduction de bruit", url=page, image=img)
                self.assertTrue(ok(p), p.extra.get("image_rejetee"))

    def test_page_apres_redirection_d_affiliation(self):
        p = self._page("Casque Bluetooth sans fil X200 réduction de bruit",
                       url="https://www.awin1.com/pclick.php?p=1",
                       url_page="https://www.ldlc.com/fiche/PB001.html",
                       image="https://media.ldlc.com/casque.jpg")
        self.assertTrue(ok(p), p.extra.get("image_rejetee"))

    def test_titres_chinois(self):
        self.assertTrue(ci.titres_concordent("无线蓝牙耳机降噪运动 - 京东", "无线蓝牙耳机降噪运动"))
        self.assertFalse(ci.titres_concordent("电钻充电式家用", "无线蓝牙耳机降噪运动"))


class Robustesse(unittest.TestCase):
    def test_erreur_interne_retire_la_photo(self):
        p = P(image="https://ae01.alicdn.com/kf/H1.jpg")
        with mock.patch.object(ci, "provenance", side_effect=RuntimeError("x")):
            ci.verifier([p])
        self.assertIsNone(p.image)
        self.assertIn("contrôle impossible", p.extra["image_rejetee"])

    def test_idempotent(self):
        p = P(image="https://ae01.alicdn.com/kf/H1.jpg")
        ci.verifier([p])
        ci.verifier([p])
        self.assertIsNotNone(p.image)


if __name__ == "__main__":
    unittest.main()

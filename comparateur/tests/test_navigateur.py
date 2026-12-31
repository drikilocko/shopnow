"""Tests hors ligne des sources navigateur (amazon_nav, shein_nav, alibaba_nav) : aucun Chromium lancé.

Les échantillons nav_*.html sont des pages réelles allégées (scripts inutiles retirés).
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

from comparateur import controle_images, navigateur
from comparateur.modele import Produit
from comparateur.navigateur import Limiteur, VerificationDemandee, verification
from comparateur.sources import alibaba_nav, amazon_nav, shein_nav

ECH = Path(__file__).parent / "echantillons"


def _page(nom: str) -> str:
    return (ECH / nom).read_text(encoding="utf-8")


class TestAmazon(unittest.TestCase):
    def setUp(self):
        self.html = _page("nav_amazon.html")

    def test_parsing(self):
        with mock.patch.dict(os.environ, {"AMAZON_NAV_SPONSORISES": ""}):
            ps = amazon_nav.convertir_html(self.html)
        self.assertGreaterEqual(len(ps), 8)
        for p in ps:
            self.assertEqual(p.source, "amazon_nav")
            self.assertRegex(p.id, r"^[A-Z0-9]{10}$")
            self.assertEqual(p.url, f"https://www.amazon.fr/dp/{p.id}")
            self.assertGreater(p.prix, 0)
            self.assertEqual(p.devise, "EUR")
            self.assertTrue(p.image.startswith("https://m.media-amazon.com/images/I/"))
            self.assertEqual(p.extra["domaine"], "amazon.fr")
            self.assertFalse(p.extra["sponsorise"])
            self.assertFalse(p.titre.startswith("Publicité"))
        robe = next(p for p in ps if p.id == "B0HCP4VFGT")
        self.assertEqual(robe.prix, 14.99)
        self.assertEqual(robe.note, 4.1)
        self.assertEqual(robe.nb_avis, 44)
        self.assertEqual(robe.nb_ventes, 50)
        self.assertIn("_UL960_", robe.image)                 # plus grande image du srcset
        self.assertTrue(any(p.nb_avis and p.nb_avis > 1000 for p in ps))   # « 1 610 évaluations »

    def test_sponsorises(self):
        sans = amazon_nav.convertir_html(self.html, garder_sponsorises=False)
        avec = amazon_nav.convertir_html(self.html, garder_sponsorises=True)
        self.assertGreater(len(avec), len(sans))
        pub = [p for p in avec if p.extra["sponsorise"]]
        self.assertTrue(pub)
        self.assertTrue(all(not p.titre.startswith("Publicité") for p in pub))
        barre = [p for p in pub if p.prix_barre]
        self.assertTrue(barre and all(p.prix_barre > p.prix for p in barre))
        with mock.patch.dict(os.environ, {"AMAZON_NAV_SPONSORISES": "1"}):
            self.assertEqual(len(amazon_nav.convertir_html(self.html)), len(avec))

    def test_page_vide(self):
        self.assertEqual(amazon_nav.convertir_html(""), [])
        self.assertEqual(amazon_nav.convertir_html("<html><body>rien</body></html>"), [])


class TestShein(unittest.TestCase):
    def test_parsing(self):
        ps = shein_nav.convertir_html(_page("nav_shein.html"))
        self.assertEqual(len(ps), 20)
        p = ps[0]
        self.assertEqual(p.id, "584142413")
        self.assertEqual(p.prix, 51.06)
        self.assertEqual(p.prix_barre, 69.0)
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.note, 4.5)
        self.assertEqual(p.nb_avis, 2)
        self.assertTrue(p.url.startswith("https://fr.shein.com/") and p.url.endswith("-p-584142413.html"))
        for q in ps:
            self.assertTrue(q.image.startswith("https://img.ltwebstatic.com/"))
            self.assertEqual(q.extra["domaine"], "fr.shein.com")
            self.assertGreater(q.prix, 0)

    def test_sans_json(self):
        self.assertEqual(shein_nav.convertir_html("<html><script>var x = 1</script></html>"), [])
        self.assertEqual(shein_nav.convertir_html("var gbRawData = {cassé"), [])


class TestAlibaba(unittest.TestCase):
    def test_parsing(self):
        ps = alibaba_nav.convertir_html(_page("nav_alibaba.html"))
        self.assertEqual(len(ps), 24)
        p = ps[0]
        self.assertEqual(p.id, "1601999942193")
        self.assertEqual(p.prix, 3.15)
        self.assertEqual(p.devise, "EUR")
        self.assertEqual(p.quantite_min, 1)
        self.assertEqual(p.vendeur, "Qingdao Shuameifan Clothing Co., Ltd.")
        self.assertEqual(p.note, 4.8)
        self.assertEqual(p.extra["note_de"], "fournisseur")
        self.assertTrue(0 < p.note_vendeur <= 1)
        self.assertEqual(p.url, "https://www.alibaba.com/product-detail/"
                                "Womens-Thermal-Flannel-Pajama-Set-Jacquard_1601999942193.html")
        fourchette = next(x for x in ps if x.id == "1600994438589")
        self.assertEqual((fourchette.prix, fourchette.extra["prix_max"], fourchette.quantite_min), (3.78, 4.46, 2))
        promo = [x for x in ps if x.prix_barre]
        self.assertTrue(promo and all(x.prix_barre > x.prix for x in promo))
        for x in ps:
            self.assertIn("alicdn.com", x.image)
            self.assertEqual(x.extra["domaine"], "alibaba.com")

    def test_annonces_ecartees(self):
        data = {"products": {"items": [
            {"id": "1", "title": "Pub", "price": "1,00 €", "ad": True, "action": "//www.alibaba.com/product-detail/a_1.html"},
            {"id": "2", "title": "Vrai", "price": "2,00-3,00 US$", "moq": "100 pièces",
             "action": "//www.alibaba.com/product-detail/b_2.html?x=1"}]}}
        ps = alibaba_nav.convertir_json(data)
        self.assertEqual([p.id for p in ps], ["2"])
        self.assertEqual((ps[0].prix, ps[0].devise, ps[0].quantite_min), (2.0, "USD", 100))
        self.assertEqual(ps[0].url, "https://www.alibaba.com/product-detail/b_2.html")

    def test_slug(self):
        self.assertEqual(alibaba_nav.slug("Écouteurs  Bluetooth"), "ecouteurs-bluetooth")
        self.assertEqual(alibaba_nav.slug("lampe de bureau"), "lampe-de-bureau")
        self.assertEqual(alibaba_nav.slug("  "), "")


class TestPhotos(unittest.TestCase):
    def test_photos_acceptees_par_le_controle(self):
        lots = [amazon_nav.convertir_html(_page("nav_amazon.html")),
                shein_nav.convertir_html(_page("nav_shein.html")),
                alibaba_nav.convertir_html(_page("nav_alibaba.html"))]
        for lot in lots:
            for p in lot:
                controle_images.verifier_un(p)
                self.assertIn("image_verifiee", p.extra, (p.source, p.image, p.extra.get("image_rejetee")))


class TestVerification(unittest.TestCase):
    def test_amazon(self):
        self.assertTrue(verification("amazon", "https://www.amazon.fr/s?k=robe",
                                     "<title>Toutes nos excuses</title><a href='/ref=cs_503_link'>", "Toutes nos excuses"))
        self.assertTrue(verification("amazon", "https://www.amazon.fr/errors/validateCaptcha", "<form></form>"))
        self.assertTrue(verification("amazon", "u", "<input id='captchacharacters'>"))
        self.assertTrue(verification("amazon", "u", "<script>AwsWafIntegration.getToken()</script>")
                        .startswith("contrôle AWS WAF"))
        self.assertIsNone(verification("amazon", "https://www.amazon.fr/s?k=robe", _page("nav_amazon.html")))

    def test_shein(self):
        self.assertTrue(verification("shein", "https://fr.shein.com/risk/challenge?captcha_type=909&redirection=x", ""))
        self.assertIsNone(verification("shein", "https://fr.shein.com/pdsearch/robe/", _page("nav_shein.html")))

    def test_alibaba(self):
        self.assertTrue(verification("alibaba", "u", "<html></html>", "Captcha Interception"))
        self.assertTrue(verification("alibaba", "u", "<script>window._____tmd_____ = 1; x5secdata</script>"))
        self.assertTrue(verification("alibaba", "https://www.alibaba.com//punish?x5secdata=1", ""))
        self.assertIsNone(verification("alibaba", "https://french.alibaba.com/g/robe.html", _page("nav_alibaba.html")))

    def test_message(self):
        e = VerificationDemandee("shein", "page de risque SHEIN")
        self.assertIn("vérification demandée par SHEIN : relancez avec NAVIGATEUR_VISIBLE=1 et validez-la vous-même",
                      str(e))


class _Horloge:
    def __init__(self):
        self.t, self.dodos = 1000.0, []

    def __call__(self):
        return self.t

    def dormir(self, s):
        self.dodos.append(s)
        self.t += s


class TestLimiteur(unittest.TestCase):
    def test_intervalle_par_boutique(self):
        h = _Horloge()
        lim = Limiteur(intervalle=10, pause=1800, horloge=h, dormir=h.dormir)
        self.assertEqual(lim.reserver("amazon"), 0)
        self.assertEqual(lim.reserver("shein"), 0)           # autre boutique : pas d'attente
        h.t += 3
        self.assertAlmostEqual(lim.reserver("amazon"), 7)    # 10 s depuis la précédente
        self.assertEqual(h.dodos, [7])

    def test_pause_apres_verification(self):
        h = _Horloge()
        lim = Limiteur(intervalle=10, pause=1800, horloge=h, dormir=h.dormir)
        lim.pauser("alibaba", "Captcha Interception")
        with self.assertRaises(VerificationDemandee) as ctx:
            lim.reserver("alibaba")
        self.assertIn("30 min", str(ctx.exception))
        h.t += 1801
        self.assertEqual(lim.reserver("alibaba"), 0)

    def test_charger_met_en_pause(self):
        h = _Horloge()
        lim = Limiteur(intervalle=10, pause=1800, horloge=h, dormir=h.dormir)
        with mock.patch.object(navigateur, "limiteur", lim), \
                mock.patch.object(navigateur.moteur, "executer",
                                  side_effect=VerificationDemandee("amazon", "x")) as ex:
            with self.assertRaises(VerificationDemandee):
                navigateur.charger("amazon", "https://www.amazon.fr/s?k=a")
            with self.assertRaises(VerificationDemandee):
                navigateur.charger("amazon", "https://www.amazon.fr/s?k=b")
            self.assertEqual(ex.call_count, 1)                # 2e appel : aucune page ouverte
        self.assertGreater(lim.en_pause("amazon"), 0)


class TestActivation(unittest.TestCase):
    SOURCES = (amazon_nav.AmazonNav, shein_nav.SheinNav, alibaba_nav.AlibabaNav)

    def _env(self, valeur):
        env = {k: v for k, v in os.environ.items() if k != "NAVIGATEUR_SOURCES"}
        if valeur is not None:
            env["NAVIGATEUR_SOURCES"] = valeur
        return mock.patch.dict(os.environ, env, clear=True)

    def test_actives_par_defaut(self):
        with self._env(None):
            for cls in self.SOURCES:
                self.assertTrue(cls().disponible())
                self.assertEqual(cls().manquantes(), [])
                self.assertEqual((cls.cout, cls.marches), ("gratuit", ("fr",)))

    def test_restriction_et_coupure(self):
        with self._env("amazon_nav, alibaba_nav"), \
                mock.patch("comparateur.collecte.active_recemment", return_value=False):
            self.assertTrue(amazon_nav.AmazonNav().disponible())
            self.assertFalse(shein_nav.SheinNav().disponible())
            self.assertTrue(alibaba_nav.AlibabaNav().disponible())
        with self._env("aucune"), mock.patch("comparateur.collecte.active_recemment", return_value=False):
            self.assertFalse(any(cls().disponible() for cls in self.SOURCES))
            self.assertIsNone(navigateur.prechauffer())

    def test_extension_garde_la_source_visible(self):
        with self._env("aucune"), mock.patch("comparateur.collecte.active_recemment", return_value=True):
            self.assertTrue(shein_nav.SheinNav().disponible())

    def test_coupee_ne_lance_pas_le_navigateur(self):
        cache = [Produit(source="shein_nav", id="9", titre="Robe", prix=5.0, devise="EUR",
                         url="https://fr.shein.com/x-p-9.html").to_dict()]
        with self._env("aucune"), mock.patch.object(navigateur, "charger") as ch, \
                mock.patch("comparateur.cache.lire", return_value=cache):
            ps = shein_nav.SheinNav().rechercher("robe")
        ch.assert_not_called()
        self.assertEqual([p.id for p in ps], ["9"])

    def test_fusion_avec_le_cache(self):
        frais = [Produit(source="amazon_nav", id="A", titre="neuf", prix=2.0, devise="EUR", url="u")]
        ancien = [Produit(source="amazon_nav", id="A", titre="vieux", prix=1.0, devise="EUR", url="u").to_dict(),
                  Produit(source="amazon_nav", id="B", titre="ext", prix=3.0, devise="EUR", url="u").to_dict()]
        with mock.patch("comparateur.cache.lire", return_value=ancien):
            ps = navigateur.fusionner_cache("amazon_nav", "robe", frais)
        self.assertEqual([(p.id, p.titre) for p in ps], [("A", "neuf"), ("B", "ext")])

    def test_rechercher_lit_la_page(self):
        html = _page("nav_alibaba.html")
        with self._env(None), mock.patch.object(navigateur, "charger", return_value={"html": html}) as ch, \
                mock.patch("comparateur.cache.lire", return_value=None):
            ps = alibaba_nav.AlibabaNav().rechercher("Lampe de bureau", limite=5)
        self.assertEqual(len(ps), 5)
        self.assertEqual(ch.call_args[0][:2], ("alibaba", "https://french.alibaba.com/g/lampe-de-bureau.html"))


if __name__ == "__main__":
    unittest.main()

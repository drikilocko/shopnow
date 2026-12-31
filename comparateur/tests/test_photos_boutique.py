"""photos_boutique : photo lue sur la fiche produit de la boutique (hors ligne, HTTP simulé)."""
import tempfile
import threading
import time
import unittest
from concurrent.futures import wait
from pathlib import Path
from unittest import mock

from comparateur import photos_boutique as pb
from comparateur.modele import Produit

ECH = Path(__file__).parent / "echantillons"


def page(nom: str) -> bytes:
    return (ECH / f"page_produit_{nom}.html").read_text(encoding="utf-8-sig").encode("utf-8")


def produit(url, image=None, i=0):
    return Produit(source="test", id=str(i), titre="x", prix=1.0, devise="EUR", url=url, image=image)


class FauxWeb:
    """Remplace pb._telecharger : {url: (statut, corps)} ; robots.txt absent (404) par défaut."""

    def __init__(self, pages=None, robots=None, lent=0.0):
        self.pages, self.robots, self.lent = pages or {}, robots or {}, lent
        self.appels = []
        self.verrou = threading.Lock()

    def __call__(self, url, max_octets=pb.MAX_OCTETS, accepter=""):
        with self.verrou:
            self.appels.append(url)
        if url.endswith("/robots.txt"):
            hote = url.split("/")[2]
            if hote in self.robots:
                return 200, url, "text/plain", self.robots[hote].encode()
            return 404, url, "text/html", b""
        if self.lent:
            time.sleep(self.lent)
        statut, corps = self.pages.get(url, (404, b""))
        return statut, url, "text/html; charset=utf-8", corps


def _attendre_taches_de_fond(delai=10.0):
    """Laisse finir les lectures de pages lancées en arrière-plan par un test précédent."""
    with pb._verrou_vol:
        futurs = list(pb._en_vol.values())
    if futurs:
        wait(futurs, timeout=delai)
    with pb._verrou_vol:
        pb._en_vol.clear()


class Base(unittest.TestCase):
    def setUp(self):
        _attendre_taches_de_fond()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(_attendre_taches_de_fond)   # exécuté avant la suppression du dossier
        for cible, valeur in ((pb, "CHEMIN"),):
            p = mock.patch.object(cible, valeur, Path(self.tmp.name) / "photos.db")
            p.start()
            self.addCleanup(p.stop)
        pb._disjoncteur.clear()
        pb._robots.clear()
        p = mock.patch.object(pb, "_resoudre", lambda hote: ["93.184.216.34"])  # IP publique
        p.start()
        self.addCleanup(p.stop)

    def web(self, **kw):
        w = FauxWeb(**kw)
        p = mock.patch.object(pb, "_telecharger", w)
        p.start()
        self.addCleanup(p.stop)
        return w


class Analyse(unittest.TestCase):
    def test_jsonld_chaine_prioritaire_sur_og(self):
        r = pb.analyser_page(page("jsonld_chaine").decode(), "https://boutique.fr/p/1")
        self.assertEqual(r["image"], "https://cdn.boutique.fr/img/lampe-1200.jpg")
        self.assertEqual(r["methode"], "jsonld")
        self.assertEqual(r["titre_page"], "Lampe LED articulée noire")
        self.assertEqual(r["url_page_finale"], "https://boutique.fr/p/1")

    def test_jsonld_liste_dans_graph(self):
        r = pb.analyser_page(page("jsonld_liste").decode(), "https://shop.fr/casque")
        self.assertEqual(r["image"], "https://img.shop.fr/casque-a.jpg")
        self.assertEqual(r["titre_page"], "Casque Bluetooth X200")

    def test_jsonld_imageobject_relatif_avec_base(self):
        r = pb.analyser_page(page("jsonld_imageobject").decode(), "https://www.montres.fr/p?id=3")
        self.assertEqual(r["image"], "https://www.montres.fr/medias/montre.jpg")

    def test_og_image_relative(self):
        r = pb.analyser_page(page("og").decode(), "https://www.ex.fr/p/sac-20l/123")
        self.assertEqual(r["image"], "https://www.ex.fr/media/sac-20l.jpg")
        self.assertEqual(r["methode"], "og")
        self.assertEqual(r["titre_page"], "Sac à dos randonnée 20 L")

    def test_twitter_image(self):
        r = pb.analyser_page(page("twitter").decode(), "https://ex.fr/tasse")
        self.assertEqual((r["image"], r["methode"]), ("https://cdn.ex.fr/tasse.jpg", "twitter"))
        self.assertEqual(r["titre_page"], "Tasse en céramique")

    def test_image_src_protocole_relatif(self):
        r = pb.analyser_page(page("image_src").decode(), "https://ex.cn/item/9")
        self.assertEqual((r["image"], r["methode"]), ("https://img.ex.cn/coque.jpg", "image_src"))

    def test_page_categorie_refusee(self):
        self.assertIsNone(pb.analyser_page(page("categorie").decode(), "https://boutique.fr/lampes/c1"))

    def test_page_defi_detectee(self):
        self.assertTrue(pb.est_page_defi(page("defi").decode()))
        self.assertFalse(pb.est_page_defi(page("og").decode()))

    def test_tri_des_url(self):
        self.assertIsNone(pb.url_produit("#"))
        self.assertIsNone(pb.url_produit(""))
        self.assertIsNone(pb.url_produit("https://www.google.com/shopping/product/123"))
        self.assertIsNone(pb.url_produit("https://www.googleadservices.com/pagead/aclk?sa=L&adurl=https://x.fr/p"))
        self.assertEqual(pb.url_produit("https://www.google.fr/url?q=https://www.fnac.com/a123/p&sa=U"),
                         "https://www.fnac.com/a123/p")
        self.assertIsNone(pb.url_produit("https://mobile.yangkeduo.com/search_result.html?search_key=lampe"))
        self.assertIsNone(pb.url_produit("https://fr.shein.com/pdsearch/lampe/"))
        self.assertIsNone(pb.url_produit("https://www.temu.com"))
        self.assertEqual(pb.url_produit("https://item.jd.com/100.html"), "https://item.jd.com/100.html")

    def test_vignette_minuscule(self):
        self.assertTrue(pb.image_trop_petite(None))
        self.assertTrue(pb.image_trop_petite("https://i.ebayimg.com/images/g/abc/s-l140.jpg"))
        self.assertTrue(pb.image_trop_petite("https://img.alicdn.com/x.jpg_50x50.jpg"))
        self.assertFalse(pb.image_trop_petite("https://i.ebayimg.com/images/g/abc/s-l1600.jpg"))
        self.assertFalse(pb.image_trop_petite("https://cdn.ex.fr/produit.jpg"))


class Securite(Base):
    def test_ip_privee_refusee_sans_appel(self):
        w = self.web(pages={"https://intranet.fr/p/1": (200, page("og"))})
        with mock.patch.object(pb, "_resoudre", lambda h: ["192.168.1.10"]):
            d = {}
            self.assertIsNone(pb.photo_de_page("https://intranet.fr/p/1", d))
        self.assertEqual(d["etat"], "refus")
        self.assertEqual(w.appels, [])

    def test_ips_interdites(self):
        for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "fe80::1", "0.0.0.0", "::ffff:127.0.0.1"):
            self.assertTrue(pb._ip_interdite(ip), ip)
        self.assertFalse(pb._ip_interdite("93.184.216.34"))

    def test_schema_et_port(self):
        for u in ("file:///etc/passwd", "ftp://ex.fr/p", "http://ex.fr:22/p", "http://u:p@ex.fr/p"):
            with self.assertRaises(pb.Refus, msg=u):
                pb.verifier_url(u)

    def test_redirection_vers_ip_privee_refusee(self):
        h = pb._Redirections()
        with mock.patch.object(pb, "_resoudre", lambda hote: ["127.0.0.1"] if hote == "localhost" else ["1.1.1.1"]):
            with self.assertRaises(pb.Refus):
                h.redirect_request(mock.Mock(), None, 302, "Found", {}, "http://localhost/admin")

    def test_robots_interdit_respecte(self):
        w = self.web(pages={"https://ex.fr/p/1": (200, page("og"))},
                     robots={"ex.fr": "User-agent: *\nDisallow: /p/\n"})
        d = {}
        self.assertIsNone(pb.photo_de_page("https://ex.fr/p/1", d))
        self.assertEqual(d["etat"], "robots")
        self.assertNotIn("https://ex.fr/p/1", w.appels)

    def test_robots_autorise_et_mis_en_cache(self):
        w = self.web(pages={"https://ex.fr/p/1": (200, page("og")), "https://ex.fr/p/2": (200, page("twitter"))},
                     robots={"ex.fr": "User-agent: *\nDisallow: /panier\n"})
        self.assertEqual(pb.photo_de_page("https://ex.fr/p/1"), "https://ex.fr/media/sac-20l.jpg")
        self.assertEqual(pb.photo_de_page("https://ex.fr/p/2"), "https://cdn.ex.fr/tasse.jpg")
        self.assertEqual(w.appels.count("https://ex.fr/robots.txt"), 1)

    def test_disjoncteur_403(self):
        w = self.web(pages={"https://bloque.fr/p/1": (403, b"denied"), "https://bloque.fr/p/2": (200, page("og"))})
        d = {}
        self.assertIsNone(pb.photo_de_page("https://bloque.fr/p/1", d))
        self.assertEqual(d["etat"], "blocage")
        self.assertIsNone(pb.photo_de_page("https://bloque.fr/p/2", d))
        self.assertIn("disjoncteur", d["raison"])
        self.assertNotIn("https://bloque.fr/p/2", w.appels)
        self.assertIs(pb._cache_lire("https://bloque.fr/p/1"), pb._ABSENT)   # blocage : pas mis en cache

    def test_disjoncteur_page_defi(self):
        self.web(pages={"https://cf.fr/p/1": (200, page("defi")), "https://cf.fr/p/2": (200, page("og"))})
        d = {}
        self.assertIsNone(pb.photo_de_page("https://cf.fr/p/1", d))
        self.assertEqual(d["etat"], "blocage")
        self.assertTrue(pb._hote_coupe("cf.fr"))

    def test_robots_txt_refuse_par_anti_robot(self):
        w = self.web(pages={"https://dd.fr/p/1": (200, page("og"))})
        vrai = w.__call__

        def faux(url, *a, **k):
            if url.endswith("/robots.txt"):
                return 403, url, "text/html", b"<html>blocked</html>"
            return vrai(url)

        with mock.patch.object(pb, "_telecharger", faux):
            d = {}
            self.assertIsNone(pb.photo_de_page("https://dd.fr/p/1", d))
        self.assertEqual(d["etat"], "blocage")
        self.assertTrue(pb._hote_coupe("dd.fr"))
        self.assertNotIn("https://dd.fr/p/1", w.appels)

    def test_script_cloudflare_ordinaire_pas_un_defi(self):
        html = page("og").decode().replace(
            "</head>", '<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>'
                       '<script src="https://js.datadome.co/tags.js"></script></head>')
        self.assertFalse(pb.est_page_defi(html))

    def test_429_coupe_aussi(self):
        self.web(pages={"https://lim.fr/p/1": (429, b"")})
        pb.photo_de_page("https://lim.fr/p/1")
        self.assertTrue(pb._hote_coupe("lim.fr"))


class Cache(Base):
    def test_cache_positif(self):
        w = self.web(pages={"https://ex.fr/p/1": (200, page("og"))})
        pb.photo_de_page("https://ex.fr/p/1")
        n = len(w.appels)
        d = {}
        self.assertEqual(pb.photo_de_page("https://ex.fr/p/1", d), "https://ex.fr/media/sac-20l.jpg")
        self.assertEqual(d["etat"], "cache")
        self.assertEqual(len(w.appels), n)

    def test_cache_negatif_un_jour(self):
        w = self.web(pages={"https://ex.fr/lampes/c1": (200, page("categorie"))})
        self.assertIsNone(pb.photo_de_page("https://ex.fr/lampes/c1"))
        n = len(w.appels)
        self.assertIsNone(pb.photo_de_page("https://ex.fr/lampes/c1"))
        self.assertEqual(len(w.appels), n)
        vrai = time.time
        with mock.patch.object(pb.time, "time", lambda: vrai() + pb.DUREE_ECHEC + 10):
            self.assertIs(pb._cache_lire("https://ex.fr/lampes/c1"), pb._ABSENT)

    def test_cache_positif_sept_jours(self):
        pb._cache_ecrire("https://ex.fr/p/9", {"image": "https://ex.fr/i.jpg", "methode": "og"})
        vrai = time.time
        with mock.patch.object(pb.time, "time", lambda: vrai() + 6 * 86400):
            self.assertEqual(pb._cache_lire("https://ex.fr/p/9")["image"], "https://ex.fr/i.jpg")
        with mock.patch.object(pb.time, "time", lambda: vrai() + 8 * 86400):
            self.assertIs(pb._cache_lire("https://ex.fr/p/9"), pb._ABSENT)


class Completer(Base):
    def test_seuls_les_produits_sans_photo_sont_touches(self):
        w = self.web(pages={"https://ex.fr/p/1": (200, page("jsonld_chaine")),
                            "https://ex.fr/p/2": (200, page("og")),
                            "https://ex.fr/p/3": (200, page("twitter"))})
        a = produit("https://ex.fr/p/1", None, 1)
        b = produit("https://ex.fr/p/2", "https://cdn.ex.fr/grande-photo.jpg", 2)
        c = produit("https://ex.fr/p/3", "https://i.ebayimg.com/images/g/x/s-l64.jpg", 3)
        demo = produit("#", None, 4)
        pb.completer([a, b, c, demo], budget_s=2)
        self.assertEqual(a.image, "https://cdn.boutique.fr/img/lampe-1200.jpg")
        self.assertEqual(a.extra, {"image_source": "page boutique", "image_methode": "jsonld",
                                   "titre_page": "Lampe LED articulée noire", "url_page_finale": "https://ex.fr/p/1"})
        self.assertEqual(b.image, "https://cdn.ex.fr/grande-photo.jpg")
        self.assertEqual(b.extra, {})
        self.assertNotIn("https://ex.fr/p/2", w.appels)
        self.assertEqual(c.image, "https://cdn.ex.fr/tasse.jpg")
        self.assertEqual(c.extra["image_vignette"], "https://i.ebayimg.com/images/g/x/s-l64.jpg")
        self.assertIsNone(demo.image)
        self.assertEqual(demo.extra, {})

    def test_page_non_produit_pas_d_image(self):
        self.web(pages={"https://ex.fr/lampes/c1": (200, page("categorie"))})
        p = produit("https://ex.fr/lampes/c1")
        pb.completer([p], budget_s=2)
        self.assertIsNone(p.image)
        self.assertEqual(p.extra, {})

    def test_budget_respecte_et_cache_rempli_en_arriere_plan(self):
        pages = {f"https://h{i}.fr/p/{i}": (200, page("og")) for i in range(6)}
        self.web(pages=pages, lent=0.8)
        ps = [produit(u, None, i) for i, u in enumerate(pages)]
        t0 = time.time()
        pb.completer(ps, budget_s=0.3)
        self.assertLess(time.time() - t0, 0.6)
        self.assertTrue(all(p.image is None for p in ps))       # trop lent : rien posé, rien cassé
        time.sleep(1.5)                                          # les fils finissent seuls...
        ps2 = [produit(u, None, i) for i, u in enumerate(pages)]
        t0 = time.time()
        pb.completer(ps2, budget_s=0.3)                          # ... et la recherche suivante sert le cache
        self.assertLess(time.time() - t0, 0.3)
        self.assertTrue(all(p.image and p.image.endswith("/media/sac-20l.jpg") for p in ps2))

    def test_au_plus_deux_requetes_par_hote(self):
        actifs, pic, verrou = [0], [0], threading.Lock()
        pages = {f"https://meme.fr/p/{i}": (200, page("og")) for i in range(6)}
        w = FauxWeb(pages=pages)

        def lent(url, *a, **k):
            if url.endswith("robots.txt"):
                return w(url)
            with verrou:
                actifs[0] += 1
                pic[0] = max(pic[0], actifs[0])
            time.sleep(0.15)
            with verrou:
                actifs[0] -= 1
            return w(url)

        with mock.patch.object(pb, "_telecharger", lent):
            ps = [produit(u, None, i) for i, u in enumerate(pages)]
            pb.completer(ps, budget_s=3)
        self.assertLessEqual(pic[0], pb.MAX_PAR_HOTE)
        self.assertTrue(all(p.image for p in ps))

    def test_meme_url_une_seule_requete(self):
        w = self.web(pages={"https://ex.fr/p/1": (200, page("og"))})
        ps = [produit("https://ex.fr/p/1", None, i) for i in range(3)]
        pb.completer(ps, budget_s=2)
        self.assertEqual(w.appels.count("https://ex.fr/p/1"), 1)
        self.assertTrue(all(p.image == "https://ex.fr/media/sac-20l.jpg" for p in ps))


if __name__ == "__main__":
    unittest.main()

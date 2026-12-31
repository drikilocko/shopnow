import io
import os
import shutil
import socket
import tempfile
import unittest
from unittest import mock
from urllib.parse import unquote

from flask import Flask

from comparateur import images_proxy as ip
from comparateur import images_url as iu

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60


def dns(*adresses):
    """Remplace socket.getaddrinfo : renvoie les adresses données, quel que soit l'hôte."""
    def f(hote, port, *a, **kw):
        return [(socket.AF_INET6 if ":" in x else socket.AF_INET, socket.SOCK_STREAM, 6, "", (x, port))
                for x in adresses]
    return mock.patch.object(ip.socket, "getaddrinfo", side_effect=f)


class FausseReponse:
    def __init__(self, status=200, corps=JPEG, entetes=None):
        self.status = status
        self._corps = io.BytesIO(corps)
        self._entetes = {"Content-Type": "image/jpeg"} if entetes is None else entetes

    def getheader(self, nom, defaut=None):
        return self._entetes.get(nom, defaut)

    def read(self, n=-1):
        return self._corps.read(n)


class FausseConnexion:
    def close(self):
        pass


def serveur(*reponses):
    """Remplace _ouvrir : renvoie les réponses dans l'ordre et note les appels."""
    appels = []
    file = list(reponses)

    def f(schema, hote, adresse, port, chemin, entetes, delai):
        appels.append({"schema": schema, "hote": hote, "ip": adresse, "chemin": chemin, "entetes": entetes})
        return FausseConnexion(), file.pop(0)
    return mock.patch.object(ip, "_ouvrir", side_effect=f), appels


class Base(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.mkdtemp()
        self._env = mock.patch.dict(os.environ, {"IMAGES_CACHE_DIR": self.dossier})
        self._env.start()
        ip._echecs.clear()
        ip._taille_connue.clear()
        app = Flask(__name__)
        app.register_blueprint(ip.bp)
        self.client = app.test_client()

    def tearDown(self):
        self._env.stop()
        shutil.rmtree(self.dossier, ignore_errors=True)

    def get(self, url, w=None):
        return self.client.get("/img", query_string={"u": url, **({"w": w} if w else {})})


class TestListeAutorisee(Base):
    def test_hotes(self):
        for h in ("ae01.alicdn.com", "img.alicdn.com", "i.ebayimg.com", "m.media-amazon.com",
                  "img14.360buyimg.com", "img.ltwebstatic.com", "img.kwcdn.com",
                  "encrypted-tbn0.gstatic.com", "ae-pic-a1.aliexpress-media.com"):
            self.assertTrue(ip.hote_autorise(h), h)
        for h in ("evil.com", "alicdn.com.evil.com", "notalicdn.com", "localhost", "127.0.0.1",
                  "fonts.gstatic.com", "169.254.169.254", ""):
            self.assertFalse(ip.hote_autorise(h), h)

    def test_hotes_supplementaires(self):
        self.assertFalse(ip.hote_autorise("cdn.exemple.fr"))
        with mock.patch.dict(os.environ, {"IMAGES_HOTES_SUPPLEMENTAIRES": "exemple.fr, autre.cn"}):
            self.assertTrue(ip.hote_autorise("cdn.exemple.fr"))
            self.assertTrue(ip.hote_autorise("autre.cn"))

    def test_url_refusees(self):
        for u in ("ftp://img.alicdn.com/a.jpg", "file:///etc/passwd", "https://evil.com/a.jpg",
                  "https://user:pw@img.alicdn.com/a.jpg", "https://img.alicdn.com:8080/a.jpg",
                  "javascript:alert(1)", ""):
            with self.assertRaises(ip.Refus, msg=u):
                ip.verifier_url(u)

    def test_route_refuse_hote_inconnu_sans_reseau(self):
        p, appels = serveur()
        with p, dns("93.184.216.34"):
            r = self.get("https://evil.com/a.jpg")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(appels, [])


class TestIPPrivees(Base):
    def test_ip_publique(self):
        for a in ("127.0.0.1", "10.0.0.1", "192.168.1.1", "172.16.0.1", "169.254.169.254", "0.0.0.0",
                  "100.64.0.1", "224.0.0.1", "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1", "240.0.0.1"):
            self.assertFalse(ip.ip_publique(a), a)
        for a in ("8.8.8.8", "47.246.1.1", "2606:4700::1111"):
            self.assertTrue(ip.ip_publique(a), a)

    def test_resolution_vers_ip_privee_refusee(self):
        p, appels = serveur(FausseReponse())
        with p, dns("10.1.2.3"):
            r = self.get("https://img.alicdn.com/a.jpg")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(appels, [])

    def test_une_seule_adresse_privee_suffit_a_refuser(self):
        p, appels = serveur(FausseReponse())
        with p, dns("47.246.1.1", "127.0.0.1"):
            r = self.get("https://img.alicdn.com/a.jpg")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(appels, [])

    def test_connexion_sur_l_ip_verifiee(self):
        p, appels = serveur(FausseReponse())
        with p, dns("47.246.1.1"):
            r = self.get("https://img.alicdn.com/a.jpg")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(appels[0]["ip"], "47.246.1.1")
        self.assertEqual(appels[0]["hote"], "img.alicdn.com")


class TestRedirections(Base):
    def test_redirection_vers_ip_privee_refusee(self):
        etapes = {"img.alicdn.com": "47.246.1.1", "ae01.alicdn.com": "127.0.0.1"}

        def f(hote, port, *a, **kw):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (etapes[hote], port))]
        p, appels = serveur(FausseReponse(302, b"", {"Location": "https://ae01.alicdn.com/x.jpg"}))
        with p, mock.patch.object(ip.socket, "getaddrinfo", side_effect=f):
            r = self.get("https://img.alicdn.com/a.jpg")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(len(appels), 1)

    def test_redirection_hors_liste_refusee(self):
        p, appels = serveur(FausseReponse(301, b"", {"Location": "http://169.254.169.254/latest/meta-data"}))
        with p, dns("47.246.1.1"):
            r = self.get("https://img.alicdn.com/a.jpg")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(len(appels), 1)

    def test_redirection_relative_suivie(self):
        p, appels = serveur(FausseReponse(302, b"", {"Location": "/b.jpg"}), FausseReponse())
        with p, dns("47.246.1.1"):
            r = self.get("https://img.alicdn.com/a.jpg")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(appels[1]["chemin"], "/b.jpg")

    def test_au_plus_trois_redirections(self):
        boucle = [FausseReponse(302, b"", {"Location": f"/r{i}.jpg"}) for i in range(5)]
        p, appels = serveur(*boucle)
        with p, dns("47.246.1.1"):
            r = self.get("https://img.alicdn.com/a.jpg")
        self.assertEqual(r.status_code, 502)
        self.assertEqual(len(appels), 4)


class TestContenu(Base):
    def test_taille_annoncee_trop_grande(self):
        p, _ = serveur(FausseReponse(entetes={"Content-Type": "image/jpeg",
                                              "Content-Length": str(ip.TAILLE_MAX + 1)}))
        with p, dns("47.246.1.1"):
            self.assertEqual(self.get("https://img.alicdn.com/a.jpg").status_code, 413)

    def test_taille_reelle_trop_grande_sans_longueur(self):
        p, _ = serveur(FausseReponse(corps=JPEG + b"\x00" * ip.TAILLE_MAX))
        with p, dns("47.246.1.1"):
            self.assertEqual(self.get("https://img.alicdn.com/a.jpg").status_code, 413)

    def test_pas_une_image(self):
        p, _ = serveur(FausseReponse(corps=b"<html>", entetes={"Content-Type": "text/html"}))
        with p, dns("47.246.1.1"):
            self.assertEqual(self.get("https://img.alicdn.com/a.jpg").status_code, 415)

    def test_svg_refuse(self):
        p, _ = serveur(FausseReponse(corps=b"<svg onload=alert(1)>", entetes={"Content-Type": "image/svg+xml"}))
        with p, dns("47.246.1.1"):
            self.assertEqual(self.get("https://img.alicdn.com/a.svg").status_code, 415)

    def test_type_annonce_mais_octets_html(self):
        p, _ = serveur(FausseReponse(corps=b"<script>alert(1)</script>"))
        with p, dns("47.246.1.1"):
            self.assertEqual(self.get("https://img.alicdn.com/a.jpg").status_code, 415)

    def test_reponse_ok_et_entetes(self):
        p, appels = serveur(FausseReponse(corps=PNG, entetes={"Content-Type": "image/png"}))
        with p, dns("47.246.1.1"):
            r = self.get("https://img14.360buyimg.com/n1/jfs/t1/a.png")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, PNG)
        self.assertEqual(r.mimetype, "image/png")
        self.assertEqual(r.headers["Cache-Control"], "public, max-age=604800")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        e = appels[0]["entetes"]
        self.assertEqual(e["Referer"], "https://item.jd.com/")
        self.assertNotIn("Cookie", e)
        self.assertNotIn("Authorization", e)

    def test_referers(self):
        self.assertEqual(ip.referer_pour("ae01.alicdn.com"), "https://www.aliexpress.com/")
        self.assertEqual(ip.referer_pour("s.alicdn.com"), "https://www.alibaba.com/")
        self.assertEqual(ip.referer_pour("img.alicdn.com"), "https://www.taobao.com/")
        self.assertEqual(ip.referer_pour("i.ebayimg.com"), "https://www.ebay.fr/")
        self.assertIsNone(ip.referer_pour("encrypted-tbn0.gstatic.com"))

    def test_erreur_boutique(self):
        p, _ = serveur(FausseReponse(403, b"interdit", {"Content-Type": "text/html"}))
        with p, dns("47.246.1.1"):
            self.assertEqual(self.get("https://img.alicdn.com/a.jpg").status_code, 404)


class TestCache(Base):
    def test_cache_evite_le_reseau(self):
        p, appels = serveur(FausseReponse())
        with p, dns("47.246.1.1"):
            self.assertEqual(self.get("https://img.alicdn.com/a.jpg").status_code, 200)
        p2, appels2 = serveur()
        with p2, dns("47.246.1.1") as g:
            r = self.get("https://img.alicdn.com/a.jpg")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, JPEG)
        self.assertEqual(appels2, [])
        g.assert_not_called()

    def test_largeur_fait_partie_de_la_cle(self):
        self.assertNotEqual(ip.cle("u", 0), ip.cle("u", 400))
        self.assertEqual(ip._largeur("350"), 400)
        self.assertEqual(ip._largeur("99999"), 800)
        self.assertEqual(ip._largeur("abc"), 0)

    def test_cache_expire(self):
        k = ip.cle("https://img.alicdn.com/a.jpg", 0)
        ip.ecrire_cache(k, JPEG, "image/jpeg")
        self.assertIsNotNone(ip.lire_cache(k))
        f = ip.dossier_cache() / k[:2] / k
        vieux = f.stat().st_mtime - ip.DUREE_CACHE - 10
        os.utime(f, (vieux, vieux))
        self.assertIsNone(ip.lire_cache(k))

    def test_eviction_des_plus_anciens(self):
        with mock.patch.object(ip, "CACHE_MAX_OCTETS", 1000):
            for i in range(5):
                k = ip.cle(f"u{i}", 0)
                ip.ecrire_cache(k, b"x" * 300, "image/jpeg")
                f = ip.dossier_cache() / k[:2] / k
                os.utime(f, (1000 + i, 1000 + i))
            ip._taille_connue.clear()
            ip.ecrire_cache(ip.cle("u5", 0), b"x" * 300, "image/jpeg")
            restants = list(ip._fichiers(ip.dossier_cache()))
        total = sum(f.stat().st_size for f in restants)
        self.assertLessEqual(total, 1000)
        noms = {f.name for f in restants}
        self.assertNotIn(ip.cle("u0", 0), noms)
        self.assertIn(ip.cle("u5", 0), noms)

    def test_echec_memorise(self):
        p, appels = serveur(FausseReponse(404, b"", {}))
        with p, dns("47.246.1.1"):
            self.get("https://img.alicdn.com/a.jpg")
            self.get("https://img.alicdn.com/a.jpg")
        self.assertEqual(len(appels), 1)


@unittest.skipUnless(ip.PILLOW, "Pillow absent")
class TestRedimension(Base):
    def test_reduit(self):
        from PIL import Image
        b = io.BytesIO()
        Image.new("RGB", (1200, 900), (200, 30, 30)).save(b, "JPEG", quality=95)
        p, _ = serveur(FausseReponse(corps=b.getvalue()))
        with p, dns("47.246.1.1"):
            r = self.get("https://img.alicdn.com/a.jpg", w=400)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Image.open(io.BytesIO(r.data)).width, 400)


class TestAmeliorerURL(unittest.TestCase):
    def test_normalisation(self):
        self.assertEqual(iu.ameliorer("//img.alicdn.com/bao/a.jpg"), "https://img.alicdn.com/bao/a.jpg")
        self.assertEqual(iu.ameliorer("http://i.ebayimg.com/images/g/X/s-l500.jpg"),
                         "https://i.ebayimg.com/images/g/X/s-l500.jpg")
        self.assertEqual(iu.ameliorer("http://exemple.fr/a.jpg"), "http://exemple.fr/a.jpg")
        self.assertEqual(iu.ameliorer("img14.360buyimg.com/n1/a.jpg"), "https://img14.360buyimg.com/n1/a.jpg")
        self.assertIsNone(iu.ameliorer(""))
        self.assertIsNone(iu.ameliorer(None))
        self.assertIsNone(iu.ameliorer("data:image/png;base64,AAA"))
        self.assertIsNone(iu.ameliorer("javascript:alert(1)"))

    def test_alicdn(self):
        self.assertEqual(iu.ameliorer("https://ae01.alicdn.com/kf/Sabc.jpg_220x220.jpg"),
                         "https://ae01.alicdn.com/kf/Sabc.jpg_480x480.jpg")
        self.assertEqual(iu.ameliorer("https://ae01.alicdn.com/kf/Sabc.jpg_50x50q90.jpg_.webp"),
                         "https://ae01.alicdn.com/kf/Sabc.jpg_480x480q90.jpg_.webp")
        self.assertEqual(iu.ameliorer("//s.alicdn.com/@sc04/kf/H9.jpg_300x300.jpg"),
                         "https://s.alicdn.com/@sc04/kf/H9.jpg_300x300.jpg")
        self.assertEqual(iu.ameliorer("https://ae01.alicdn.com/kf/Sabc.jpg"), "https://ae01.alicdn.com/kf/Sabc.jpg")
        self.assertEqual(iu.ameliorer("https://ae-pic-a1.aliexpress-media.com/kf/A1.jpg_220x220.jpg"),
                         "https://ae-pic-a1.aliexpress-media.com/kf/A1.jpg_480x480.jpg")

    def test_ebay(self):
        self.assertEqual(iu.ameliorer("https://i.ebayimg.com/images/g/X/s-l140.jpg"),
                         "https://i.ebayimg.com/images/g/X/s-l500.jpg")
        self.assertEqual(iu.ameliorer("https://i.ebayimg.com/images/g/X/s-l225.jpg"),
                         "https://i.ebayimg.com/images/g/X/s-l500.jpg")
        self.assertEqual(iu.ameliorer("https://i.ebayimg.com/images/g/X/s-l1600.jpg"),
                         "https://i.ebayimg.com/images/g/X/s-l1600.jpg")

    def test_amazon(self):
        self.assertEqual(iu.ameliorer("https://m.media-amazon.com/images/I/41hRPq1NPGL._SL160_.jpg"),
                         "https://m.media-amazon.com/images/I/41hRPq1NPGL._AC_SL500_.jpg")
        self.assertEqual(iu.ameliorer("https://m.media-amazon.com/images/I/41h._AC_US40_.jpg"),
                         "https://m.media-amazon.com/images/I/41h._AC_SL500_.jpg")
        self.assertEqual(iu.ameliorer("https://m.media-amazon.com/images/I/41h._AC_SL1500_.jpg"),
                         "https://m.media-amazon.com/images/I/41h._AC_SL1500_.jpg")

    def test_jd(self):
        self.assertEqual(iu.ameliorer("//img14.360buyimg.com/n7/jfs/t1/a.jpg"),
                         "https://img14.360buyimg.com/n1/jfs/t1/a.jpg")
        self.assertEqual(iu.ameliorer("https://img14.360buyimg.com/n0/jfs/t1/a.jpg"),
                         "https://img14.360buyimg.com/n0/jfs/t1/a.jpg")
        self.assertEqual(iu.ameliorer("https://img10.360buyimg.com/n1/s200x200_jfs/t1/a.jpg"),
                         "https://img10.360buyimg.com/n1/s400x400_jfs/t1/a.jpg")
        self.assertEqual(iu.ameliorer("https://img14.360buyimg.com/pop/jfs/t1/a.jpg\\/".rstrip("\\/")),
                         "https://img14.360buyimg.com/pop/jfs/t1/a.jpg")

    def test_shein_et_google(self):
        self.assertEqual(iu.ameliorer("https://img.ltwebstatic.com/images3_pi/a_thumbnail_220x293.jpg"),
                         "https://img.ltwebstatic.com/images3_pi/a_thumbnail_405x552.jpg")
        g = "https://encrypted-tbn0.gstatic.com/shopping?q=tbn:AAA1"
        self.assertEqual(iu.ameliorer(g), g)

    def test_via_proxy(self):
        jd = "https://img14.360buyimg.com/n1/jfs/t1/a.jpg"
        v = iu.via_proxy(jd)
        self.assertTrue(v.startswith("/img?u="))
        self.assertEqual(unquote(v[len("/img?u="):]), jd)
        self.assertEqual(iu.via_proxy("https://i.ebayimg.com/images/g/X/s-l500.jpg"),
                         "https://i.ebayimg.com/images/g/X/s-l500.jpg")
        # http:// restant sur un hôte autorisé -> proxy (évite le contenu mixte)
        self.assertTrue(iu.via_proxy("http://img.alicdn.com.evil/a.jpg") == "http://img.alicdn.com.evil/a.jpg")
        with mock.patch.dict(os.environ, {"IMAGES_HOTES_SUPPLEMENTAIRES": "monsite.fr"}):
            self.assertTrue(iu.via_proxy("http://cdn.monsite.fr/a.jpg").startswith("/img?u="))
        self.assertIsNone(iu.via_proxy(None))

    def test_pour_affichage(self):
        self.assertTrue(iu.pour_affichage("//img14.360buyimg.com/n7/jfs/a.jpg").startswith("/img?u=https%3A"))
        self.assertEqual(iu.pour_affichage("https://i.ebayimg.com/images/g/X/s-l140.jpg"),
                         "https://i.ebayimg.com/images/g/X/s-l500.jpg")


if __name__ == "__main__":
    unittest.main()

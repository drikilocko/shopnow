"""Réception des produits de l'extension compagnon : origine + jeton, limites, domaines, fusion en cache."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from flask import Flask

from comparateur import cache, collecte
from comparateur.sources import collecte_extension

EXT = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"


def produit(i=1, **kw):
    d = {"id": f"B0TEST{i:04d}", "titre": f"Lampe LED modèle {i}", "prix": 19.99 + i, "devise": "EUR",
         "url": f"https://www.amazon.fr/dp/B0TEST{i:04d}",
         "image": f"https://m.media-amazon.com/images/I/{i}abc._AC_UL320_.jpg",
         "note": 4.5, "nb_avis": 120, "nb_ventes": 2000}
    d.update(kw)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        d = Path(self.dossier.name)
        self.patches = [mock.patch.object(cache, "CHEMIN", d / "c.db"),
                        mock.patch.object(collecte, "FICHIER_JETON", d / "jeton.txt")]
        for p in self.patches:
            p.start()
        collecte_extension._memo.clear()
        app = Flask(__name__)
        app.register_blueprint(collecte.bp)
        self.client = app.test_client()
        self.jeton = collecte.jeton()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        collecte_extension._memo.clear()
        self.dossier.cleanup()

    def envoyer(self, corps, origine=EXT, jeton=None, brut=None):
        h = {"Content-Type": "application/json", "X-Comparateur-Jeton": self.jeton if jeton is None else jeton}
        if origine:
            h["Origin"] = origine
        return self.client.post("/api/collecte", data=brut if brut is not None else json.dumps(corps), headers=h)


class TestJetonOrigine(Base):
    def test_jeton_cree_une_fois_et_stable(self):
        self.assertGreaterEqual(len(self.jeton), 20)
        self.assertEqual(collecte.jeton(), self.jeton)
        self.assertEqual(Path(collecte.FICHIER_JETON).read_text(encoding="utf-8").strip(), self.jeton)

    def test_origine_et_jeton_obligatoires(self):
        corps = {"boutique": "amazon", "requete": "lampe led", "produits": [produit()]}
        self.assertEqual(self.envoyer(corps, origine=None).status_code, 403)
        self.assertEqual(self.envoyer(corps, origine="https://evil.example").status_code, 403)
        self.assertEqual(self.envoyer(corps, origine="http://127.0.0.1:5050").status_code, 403)
        self.assertEqual(self.envoyer(corps, jeton="").status_code, 401)
        self.assertEqual(self.envoyer(corps, jeton="x" * 32).status_code, 401)
        r = self.envoyer(corps)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.envoyer(corps, origine="moz-extension://1234-abcd").status_code, 200)

    def test_cors_seulement_pour_les_extensions(self):
        r = self.client.options("/api/collecte", headers={"Origin": EXT, "Access-Control-Request-Method": "POST"})
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), EXT)
        self.assertIn("X-Comparateur-Jeton", r.headers.get("Access-Control-Allow-Headers", ""))
        r = self.client.options("/api/collecte", headers={"Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)
        self.assertIsNone(r.headers.get("Access-Control-Allow-Origin"))
        r = self.envoyer({"boutique": "amazon", "requete": "x y", "produits": []}, origine="https://evil.example")
        self.assertIsNone(r.headers.get("Access-Control-Allow-Origin"))

    def test_route_jeton_page_locale_seulement(self):
        r = self.client.get("/api/collecte/jeton", base_url="http://127.0.0.1:5050")
        self.assertEqual(r.get_json()["jeton"], self.jeton)
        self.assertEqual(self.client.get("/api/collecte/jeton", base_url="http://127.0.0.1:5050",
                                         headers={"Origin": EXT}).status_code, 403)
        self.assertEqual(self.client.get("/api/collecte/jeton", base_url="http://127.0.0.1:5050",
                                         headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
        self.assertEqual(self.client.get("/api/collecte/jeton", base_url="http://127.0.0.1:5050",
                                         headers={"Origin": "https://evil.example"}).status_code, 403)
        # DNS rebinding : hôte étranger
        self.assertEqual(self.client.get("/api/collecte/jeton", base_url="http://evil.example:5050").status_code, 403)


class TestValidation(Base):
    def test_corps_invalides(self):
        self.assertEqual(self.envoyer(None, brut="pas du json").status_code, 400)
        self.assertEqual(self.envoyer([1, 2]).status_code, 400)
        self.assertEqual(self.envoyer({"boutique": "ebay", "requete": "lampe", "produits": []}).status_code, 400)
        self.assertEqual(self.envoyer({"boutique": "amazon", "requete": "l", "produits": []}).status_code, 400)
        self.assertEqual(self.envoyer({"boutique": "amazon", "requete": "lampe", "produits": "x"}).status_code, 400)

    def test_taille_limitee(self):
        gros = json.dumps({"boutique": "amazon", "requete": "lampe", "produits": [], "x": "a" * (collecte.TAILLE_MAX + 10)})
        self.assertEqual(self.envoyer(None, brut=gros).status_code, 413)
        r = self.envoyer({"boutique": "amazon", "requete": "lampe", "produits": [produit(i) for i in range(260)]})
        d = r.get_json()
        self.assertTrue(d["tronque"])
        self.assertEqual(d["acceptes"], 200)
        self.assertEqual(len(cache.lire("amazon_nav", "lampe")), 200)

    def test_champs_nettoyes_et_bornes(self):
        p = collecte.valider_produit("amazon", produit(
            titre="  Lampe\x00\u200b   LED " + "x" * 500, vendeur="V" * 300, note=7, nb_avis=-3, nb_ventes="beaucoup",
            prix_barre=5, devise="ZZZ", quantite_min=0, sponsorise=True))
        self.assertTrue(p["titre"].startswith("Lampe LED x"))
        self.assertEqual(len(p["titre"]), 300)
        self.assertEqual(len(p["vendeur"]), 120)
        self.assertIsNone(p["note"])
        self.assertIsNone(p["nb_avis"])
        self.assertIsNone(p["nb_ventes"])
        self.assertIsNone(p["prix_barre"])          # barré inférieur au prix : ignoré
        self.assertEqual(p["devise"], "EUR")
        self.assertEqual(p["quantite_min"], 1)
        self.assertEqual(p["source"], "amazon_nav")
        self.assertEqual(p["extra"], {"collecte": "extension", "page": "recherche", "sponsorise": True})
        for mauvais in (0, -1, "abc", float("nan"), float("inf"), 5_000_000, True, None):
            self.assertIsNone(collecte.valider_produit("amazon", produit(prix=mauvais)), mauvais)
        self.assertIsNone(collecte.valider_produit("amazon", produit(titre="")))
        self.assertIsNone(collecte.valider_produit("amazon", produit(id=None)))
        self.assertIsNone(collecte.valider_produit("amazon", "pas un dict"))

    def test_domaines_des_liens_et_images(self):
        v = collecte.valider_produit
        self.assertIsNone(v("amazon", produit(url="http://www.amazon.fr/dp/B0TEST0001")))           # pas https
        self.assertIsNone(v("amazon", produit(url="https://www.amazon.fr.evil.com/dp/B0TEST0001")))
        self.assertIsNone(v("amazon", produit(url="https://evil.com/?u=https://www.amazon.fr/")))
        self.assertIsNone(v("amazon", produit(url="https://user:pw@www.amazon.fr/dp/B0TEST0001")))
        self.assertIsNone(v("amazon", produit(url="javascript:alert(1)")))
        self.assertIsNone(v("shein", produit(url="https://www.amazon.fr/dp/B0TEST0001")))            # autre boutique
        # image hors CDN de la boutique : produit gardé, photo retirée
        self.assertIsNone(v("amazon", produit(image="https://evil.example/x.jpg"))["image"])
        self.assertIsNone(v("amazon", produit(image="http://m.media-amazon.com/images/I/x.jpg"))["image"])
        self.assertIsNone(v("amazon", produit(image="https://img.ltwebstatic.com/x.jpg"))["image"])
        ok = v("shein", produit(url="https://fr.shein.com/Robe-p-30123456.html", image="//img.ltwebstatic.com/a.jpg"))
        self.assertEqual(ok["image"], "https://img.ltwebstatic.com/a.jpg")
        self.assertEqual(ok["source"], "shein_nav")
        t = v("temu", produit(url="https://www.temu.com/fr/x-g-601.html", image="https://img.kwcdn.com/p/a.jpg"))
        self.assertEqual(t["image"], "https://img.kwcdn.com/p/a.jpg")
        a = v("alibaba", produit(url="https://www.alibaba.com/product-detail/x_16.html", devise="USD",
                                 image="https://s.alicdn.com/@sc04/kf/H.jpg", quantite_min=500))
        self.assertEqual((a["devise"], a["quantite_min"], a["image"]), ("USD", 500, "https://s.alicdn.com/@sc04/kf/H.jpg"))
        ae = v("aliexpress", produit(url="https://fr.aliexpress.com/item/1005.html",
                                     image="https://ae-pic-a1.aliexpress-media.com/kf/S.jpg"))
        self.assertIsNotNone(ae["image"])

    def test_sponsorises_exclus_sur_demande(self):
        r = self.envoyer({"boutique": "amazon", "requete": "lampe", "exclure_sponsorises": True,
                          "produits": [produit(1, sponsorise=True), produit(2)]})
        self.assertEqual(r.get_json()["acceptes"], 1)
        self.assertEqual([p["id"] for p in cache.lire("amazon_nav", "lampe")], ["B0TEST0002"])


class TestFusionEtat(Base):
    def test_fusion_meme_requete(self):
        self.envoyer({"boutique": "amazon", "requete": "  Lampe   LED ", "produits": [produit(1), produit(2, note=None)]})
        self.envoyer({"boutique": "amazon", "requete": "lampe led", "page": "produit",
                      "produits": [produit(2, prix=15.0, note=4.8, vendeur="LumiPro")]})
        r = self.envoyer({"boutique": "amazon", "requete": "LAMPE LED",
                          "produits": [produit(2, prix=14.0, note=None, vendeur=None), produit(3)]})
        self.assertEqual(r.get_json()["total_en_cache"], 3)
        en_cache = {p["id"]: p for p in cache.lire("amazon_nav", "lampe led")}
        self.assertEqual(set(en_cache), {"B0TEST0001", "B0TEST0002", "B0TEST0003"})
        p2 = en_cache["B0TEST0002"]
        self.assertEqual(p2["prix"], 14.0)                  # le plus récent prime
        self.assertEqual(p2["note"], 4.8)                   # ... sans effacer ce que la fiche avait apporté
        self.assertEqual(p2["vendeur"], "LumiPro")
        self.assertIsNone(cache.lire("amazon_nav", "autre"))
        self.assertIsNone(cache.lire("shein_nav", "lampe led"))

    def test_doublons_dans_un_envoi(self):
        r = self.envoyer({"boutique": "temu", "requete": "lampe", "produits": [
            produit(1, url="https://www.temu.com/fr/a-g-1.html"), produit(1, url="https://www.temu.com/fr/a-g-1.html")]})
        self.assertEqual(r.get_json()["acceptes"], 1)

    def test_etat_et_sources_actives(self):
        src = {s.nom: s for s in (collecte_extension.AliexpressNav(), collecte_extension.TemuNav())}
        self.assertFalse(src["temu_nav"].disponible())
        self.assertTrue(src["temu_nav"].manquantes())
        self.envoyer({"boutique": "temu", "requete": "lampe", "produits": [
            produit(1, url="https://www.temu.com/fr/a-g-1.html", image="https://img.kwcdn.com/a.jpg")]})
        collecte_extension._memo.clear()
        self.assertTrue(src["temu_nav"].disponible())
        self.assertFalse(src["aliexpress_nav"].disponible())
        self.assertEqual(src["temu_nav"].rechercher("lampe"), [])
        r = self.client.get("/api/collecte/etat", headers={"Origin": EXT, "X-Comparateur-Jeton": self.jeton})
        d = r.get_json()
        self.assertTrue(d["jeton_valide"])
        self.assertEqual(d["boutiques"]["temu"]["produits"], 1)
        self.assertIsNone(d["boutiques"]["amazon"])
        self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), EXT)
        r = self.client.get("/api/collecte/etat", headers={"Origin": EXT})
        self.assertEqual(r.get_json(), {"connecte": True, "jeton_valide": False})
        self.assertEqual(self.client.get("/api/collecte/etat", headers={"Origin": "https://evil.example"}).status_code, 403)
        # activité ancienne (> 30 jours) : source de nouveau inactive
        with mock.patch.object(time, "time", return_value=time.time() + 31 * 86400):
            collecte_extension._memo.clear()
            self.assertFalse(collecte_extension.TemuNav().disponible())

    def test_recherche_sert_les_produits_collectes(self):
        from comparateur import recherche
        self.envoyer({"boutique": "temu", "requete": "lampe chevet", "produits": [
            produit(1, titre="Lampe de chevet LED tactile", url="https://www.temu.com/fr/a-g-1.html",
                    image="https://img.kwcdn.com/product/a.jpg")]})
        collecte_extension._memo.clear()
        with mock.patch("comparateur.sources.toutes", return_value=[collecte_extension.TemuNav()]):
            res = recherche.rechercher("Lampe chevet", attente=0)
        self.assertTrue(any(e["source"] == "temu_nav" and e.get("cache") for e in res["sources"]))
        p = [p for p in res["produits"] if p["source"] == "temu_nav"]
        self.assertEqual(len(p), 1)
        self.assertIn("img.kwcdn.com", p[0]["image"] or "")             # photo acceptée (éventuellement via /img)
        self.assertIn("image_verifiee", p[0]["extra"])


if __name__ == "__main__":
    unittest.main()

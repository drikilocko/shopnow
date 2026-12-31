"""Tests hors ligne des sources mutualisées (pool_shopping) : ordre, bascule, quotas, filtrage SHEIN.
Lancer : python -m unittest comparateur.tests.test_pool_shopping -v
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import requests

from comparateur import cache
from comparateur.sources import pool_shopping as ps

ECH = Path(__file__).parent / "echantillons"
CLES = ("SERPAPI_KEY", "SEARCHAPI_API_KEY", "SERPER_API_KEY", "SCRAPINGDOG_API_KEY", "APIFY_TOKEN",
        "SHEIN_DOMAINE", "SHEIN_DEVISE", "SHEIN_APIFY_ACTEUR", "SHEIN_APIFY_ENTREE", "ALIBABA_APIFY_ACTEUR",
        "ALIBABA_APIFY_ENTREE", "POOL_GL", "POOL_HL", "SERPAPI_GL", "SERPAPI_HL") + tuple(
    f"POOL_QUOTA_{c.upper()}" for c in ps.FOURNISSEURS)


def ech(nom):
    return json.loads((ECH / nom).read_text(encoding="utf-8"))


class Reponse:
    def __init__(self, donnees, code=200):
        self.donnees, self.status_code = donnees, code
        self.text = json.dumps(donnees)[:500]

    def json(self):
        return self.donnees

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


def fournisseur_de(url, params):
    """Identifie l'appel simulé : 'serpapi', 'serper', 'scrapingdog', 'apify_shein', 'apify_alibaba',
    'searchapi_<moteur>'."""
    if "serpapi.com" in url:
        return "serpapi"
    if "serper.dev" in url:
        return "serper"
    if "scrapingdog" in url:
        return "scrapingdog"
    if "apify.com" in url:
        return "apify_alibaba" if "alibaba" in url else "apify_shein"
    return "searchapi_" + (params or {}).get("engine", "?")


REPONSES_OK = {
    "serpapi": lambda: Reponse(ech("google_shopping.json")),
    "serper": lambda: Reponse(ech("pool_serper_shopping.json")),
    "scrapingdog": lambda: Reponse(ech("pool_scrapingdog_shopping.json")),
    "searchapi_google_shopping": lambda: Reponse(ech("pool_searchapi_google_shopping.json")),
    "searchapi_shein_search": lambda: Reponse(ech("shein.json")),
    "searchapi_alibaba_search": lambda: Reponse(ech("alibaba.json")),
    "apify_alibaba": lambda: Reponse(ech("pool_apify_alibaba.json")),
    "apify_shein": lambda: Reponse([{"goods_id": 9, "goods_name": "Robe SHEIN Apify",
                                     "salePrice": {"amount": "9.50"}, "currency": "EUR",
                                     "goods_img": "//img.ltwebstatic.com/images3/x.jpg"}]),
}


class Base(unittest.TestCase):
    cles: dict = {}

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.patches = [mock.patch.object(cache, "CHEMIN", Path(self.dossier.name) / "c.db")]
        env = {k: v for k, v in os.environ.items() if k not in CLES}
        env.update(self.cles)
        self.patches.append(mock.patch.dict(os.environ, env, clear=True))
        self.appels: list[str] = []
        self.pannes: dict = {}              # fournisseur -> Reponse d'erreur
        self.patches.append(mock.patch("comparateur.sources.base.requests.get", self._get))
        self.patches.append(mock.patch("comparateur.sources.base.requests.post", self._post))
        for p in self.patches:
            p.start()
        ps._pauses.clear()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        ps._pauses.clear()
        self.dossier.cleanup()

    def _repondre(self, url, params):
        f = fournisseur_de(url, params)
        self.appels.append(f)
        if f in self.pannes:
            r = self.pannes[f]
            if isinstance(r, Exception):
                raise r
            return r
        return REPONSES_OK[f]()

    def _get(self, url, headers=None, params=None, **kw):
        return self._repondre(url, params)

    def _post(self, url, headers=None, params=None, json=None, **kw):
        return self._repondre(url, params)


# --------------------------------------------------------------------------- adaptateurs purs

class TestAdaptateurs(unittest.TestCase):
    def test_serper(self):
        p = ps.convertir_serper(ech("pool_serper_shopping.json"))
        self.assertEqual(len(p), 4)                       # l'offre sans prix est ignorée
        self.assertEqual(p[0].titre, "SHEIN Robe longue fleurie à col en V")
        self.assertEqual((p[0].prix, p[0].devise, p[0].note, p[0].nb_avis), (14.99, "EUR", 4.6, 1280))
        self.assertEqual(p[0].vendeur, "SHEIN")
        self.assertTrue(p[0].image.startswith("https://encrypted-tbn1.gstatic.com/"))
        self.assertEqual(p[0].id, "1234567890123456789")
        self.assertEqual(p[2].frais_livraison, 4.99)

    def test_searchapi_google(self):
        p = ps.convertir_searchapi_google(ech("pool_searchapi_google_shopping.json"))
        self.assertEqual([x.vendeur for x in p], ["Fnac.com", "SHEIN"])
        self.assertEqual((p[0].prix, p[0].prix_barre, p[0].frais_livraison), (29.99, 39.99, 0.0))
        self.assertTrue(p[0].url.startswith("https://www.google.com/shopping/product/"))

    def test_scrapingdog(self):
        p = ps.convertir_scrapingdog(ech("pool_scrapingdog_shopping.json"))
        self.assertEqual((p[0].vendeur, p[0].prix, p[0].prix_barre, p[0].nb_avis), ("SHEIN", 12.99, 19.99, 412))

    def test_apify_alibaba(self):
        p = ps.convertir_apify_alibaba(ech("pool_apify_alibaba.json"))
        self.assertEqual([x.id for x in p], ["1601234567890", "1600987654321"])
        self.assertEqual((p[0].prix, p[0].quantite_min, p[0].devise), (4.5, 10, "USD"))  # palier de la MOQ
        self.assertEqual(p[0].vendeur, "Shenzhen Soundwave Technology Co., Ltd.")
        self.assertEqual(p[0].source, "alibaba_pool")
        self.assertEqual(p[1].prix, 1.85)
        self.assertTrue(p[1].url.startswith("https://www.alibaba.com/"))

    def test_entrees_invalides(self):
        for f in (ps.convertir_serper, ps.convertir_searchapi_google, ps.convertir_scrapingdog,
                  ps.convertir_apify_alibaba, ps.convertir_serpapi):
            self.assertEqual(f({}), [])
            self.assertEqual(f(None), [])

    def test_domaine_marchand(self):
        self.assertEqual(ps.domaine_marchand("https://www.temu.com/fr/x.html", "Temu"), "temu.com")
        self.assertEqual(ps.domaine_marchand("https://www.google.com/shopping/product/1", "SHEIN"), "fr.shein.com")
        self.assertEqual(ps.domaine_marchand("https://www.google.fr/x", "Cdiscount"), "cdiscount.com")
        self.assertIsNone(ps.domaine_marchand(None, "Boutique inconnue"))


# --------------------------------------------------------------------------- activation

class TestActivation(Base):
    def test_aucune_cle(self):
        for cls in (ps.SheinPool, ps.AlibabaPool, ps.GooglePool):
            s = cls()
            self.assertFalse(s.disponible())
            self.assertTrue(s.manquantes())
            with self.assertRaises(RuntimeError):
                s.rechercher("robe")
        self.assertEqual(self.appels, [])

    def test_une_cle_suffit(self):
        os.environ["SERPER_API_KEY"] = "k"
        self.assertTrue(ps.GooglePool().disponible())
        self.assertTrue(ps.SheinPool().disponible())     # via Google Shopping filtré
        self.assertTrue(ps.AlibabaPool().disponible())
        self.assertEqual(ps.GooglePool().manquantes(), [])

    def test_attributs(self):
        s = ps.SheinPool()
        self.assertEqual((s.nom, s.libelle, s.cout, s.remplace), ("shein_pool", "SHEIN", "quota_gratuit", ("shein",)))
        self.assertEqual(ps.AlibabaPool().remplace, ("alibaba",))
        self.assertEqual(ps.GooglePool().remplace, ("google_shopping",))
        self.assertIn("SEARCHAPI_API_KEY", s.variables_env)
        self.assertIsNone(s.quota_mensuel)
        self.assertIsNone(s.quota_total)
        for cls in (ps.SheinPool, ps.AlibabaPool, ps.GooglePool):
            self.assertTrue(cls().autorisee_en_production)


# --------------------------------------------------------------------------- ordre et bascule

class TestOrdreEtBascule(Base):
    cles = {"SERPAPI_KEY": "a", "SEARCHAPI_API_KEY": "b", "SERPER_API_KEY": "c", "SCRAPINGDOG_API_KEY": "d",
            "APIFY_TOKEN": "e"}

    def test_ordre_mensuels_puis_restant(self):
        ordre = [f.cle for f, _ in ps.ordonner(ps.GOOGLE)]
        self.assertEqual(ordre, ["serpapi", "serper", "searchapi", "scrapingdog"])

    def test_ordre_suit_le_quota_restant(self):
        os.environ["POOL_QUOTA_SERPER"] = "50"            # Serper : 50 restants < SearchApi 95
        ordre = [f.cle for f, _ in ps.ordonner(ps.GOOGLE)]
        self.assertEqual(ordre, ["serpapi", "searchapi", "serper", "scrapingdog"])

    def test_google_pool_premier_fournisseur(self):
        p = ps.GooglePool().rechercher("ecouteurs bluetooth")
        self.assertEqual(self.appels, ["serpapi"])
        self.assertTrue(p)
        self.assertTrue(all(x.source == "google_pool" for x in p))
        self.assertTrue(all(x.extra["fournisseur_donnees"] == "SerpApi" for x in p))
        fnac = next(x for x in p if x.vendeur == "Fnac.com" and "fnac.com" in x.url)
        self.assertEqual(fnac.extra["domaine"], "fnac.com")
        self.assertEqual(cache.compteur("google_shopping"), 1)   # compteur partagé avec l'ancienne source

    def test_bascule_sur_429(self):
        self.pannes["serpapi"] = Reponse({"error": "Too Many Requests"}, 429)
        p = ps.GooglePool().rechercher("robe longue")
        self.assertEqual(self.appels, ["serpapi", "serper"])
        self.assertEqual(p[0].extra["fournisseur_donnees"], "Serper.dev")
        # SerpApi mis en pause : la recherche suivante ne l'appelle plus
        self.appels.clear()
        ps.GooglePool().rechercher("autre")
        self.assertEqual(self.appels, ["serper"])

    def test_bascule_sur_erreur_quota_json(self):
        self.pannes["serpapi"] = Reponse({"error": "Your account has run out of searches."})
        ps.GooglePool().rechercher("robe")
        self.assertEqual(self.appels, ["serpapi", "serper"])
        self.assertTrue(ps.en_pause(ps.SERPAPI))

    def test_bascule_sur_panne_sans_pause(self):
        self.pannes["serpapi"] = requests.ConnectionError("réseau")
        ps.GooglePool().rechercher("robe")
        self.assertEqual(self.appels, ["serpapi", "serper"])
        self.assertFalse(ps.en_pause(ps.SERPAPI))

    def test_cle_refusee_pause_courte(self):
        self.pannes["serpapi"] = Reponse({"error": "Invalid API key"}, 401)
        ps.GooglePool().rechercher("robe")
        self.assertTrue(ps.en_pause(ps.SERPAPI))

    def test_aucun_resultat_nest_pas_une_panne(self):
        self.pannes["serpapi"] = Reponse({"error": "Google hasn't returned any results for this query."})
        self.assertEqual(ps.GooglePool().rechercher("zzzz"), [])
        self.assertEqual(self.appels, ["serpapi"])

    def test_alibaba_direct(self):
        p = ps.AlibabaPool().rechercher("wireless earbuds")
        self.assertEqual(self.appels, ["apify_alibaba"])   # Apify mensuel passe avant SearchApi (crédit unique)
        self.assertTrue(all(x.source == "alibaba_pool" and x.extra["domaine"] == "alibaba.com" for x in p))
        self.assertEqual(p[0].extra["fournisseur_donnees"], "Apify")

    def test_alibaba_bascule_searchapi(self):
        self.pannes["apify_alibaba"] = Reponse({"error": {"type": "platform-feature-disabled",
                                                          "message": "Monthly usage limit exceeded"}}, 402)
        p = ps.AlibabaPool().rechercher("wireless earbuds")
        self.assertEqual(self.appels, ["apify_alibaba", "searchapi_alibaba_search"])
        self.assertEqual(p[0].extra["fournisseur_donnees"], "SearchApi.io")
        self.assertEqual(p[0].quantite_min, 10)


class TestShein(Base):
    cles = {"SEARCHAPI_API_KEY": "b", "SERPER_API_KEY": "c"}

    def test_direct_searchapi(self):
        p = ps.SheinPool().rechercher("jeans")
        self.assertEqual(self.appels, ["searchapi_shein_search"])
        self.assertEqual([x.id for x in p], ["566522684", "31204455", "40011223"])
        self.assertTrue(all(x.source == "shein_pool" for x in p))
        self.assertEqual(p[0].extra["domaine"], "us.shein.com")          # hôte du lien produit
        self.assertEqual(p[0].extra["fournisseur_donnees"], "SearchApi.io")

    def test_repli_google_filtre_shein(self):
        self.pannes["searchapi_shein_search"] = Reponse({"error": "You have reached your plan limit"}, 429)
        p = ps.SheinPool().rechercher("robe longue")
        self.assertEqual(self.appels, ["searchapi_shein_search", "serper"])
        self.assertEqual([x.titre for x in p], ["SHEIN Robe longue fleurie à col en V",
                                                 "SHEIN Robe longue plissée unie"])
        self.assertTrue(all(x.vendeur == "SHEIN" for x in p))            # Temu, Cdiscount écartés
        self.assertEqual(p[0].extra["domaine"], "fr.shein.com")          # lien Google -> domaine SHEIN
        self.assertEqual(p[1].extra["domaine"], "fr.shein.com")
        self.assertEqual(p[0].extra["fournisseur_donnees"], "Serper.dev")

    def test_requete_google_complete_par_shein(self):
        vus = []
        orig = self._post

        def post(url, headers=None, params=None, json=None, **kw):
            vus.append(json["q"])
            return orig(url, headers=headers, params=params, json=json, **kw)

        self.pannes["searchapi_shein_search"] = Reponse({}, 429)
        with mock.patch("comparateur.sources.base.requests.post", post):
            ps.SheinPool().rechercher("robe longue")
            ps._pauses.clear()
            ps.SheinPool().rechercher("robe SHEIN")
        self.assertEqual(vus, ["robe longue SHEIN", "robe SHEIN"])

    def test_apify_shein(self):
        os.environ.pop("SEARCHAPI_API_KEY")
        os.environ["APIFY_TOKEN"] = "e"
        p = ps.SheinPool().rechercher("robe")
        self.assertEqual(self.appels, ["apify_shein"])
        self.assertEqual((p[0].titre, p[0].prix, p[0].devise), ("Robe SHEIN Apify", 9.5, "EUR"))
        self.assertTrue(p[0].image.startswith("https://img.ltwebstatic.com/"))


# --------------------------------------------------------------------------- quotas

class TestQuotas(Base):
    cles = {"SERPAPI_KEY": "a", "SERPER_API_KEY": "c"}

    def test_mensuel_jamais_depasse(self):
        os.environ["POOL_QUOTA_SERPAPI"] = "2"
        os.environ["POOL_QUOTA_SERPER"] = "0"
        s = ps.GooglePool()
        s.rechercher("robe a")
        s.rechercher("robe b")
        with self.assertRaises(RuntimeError) as ctx:
            s.rechercher("robe c")
        self.assertIn(ps.MESSAGE_EPUISE, str(ctx.exception))
        self.assertEqual(self.appels, ["serpapi", "serpapi"])
        self.assertEqual(cache.compteur("google_shopping"), 2)

    def test_total_jamais_depasse(self):
        os.environ.pop("SERPAPI_KEY")
        os.environ["POOL_QUOTA_SERPER"] = "3"
        for _ in range(3):
            cache.incrementer("serper")            # crédit unique déjà consommé un mois précédent...
        with mock.patch.object(cache, "_periodes", return_value=("2099-01", "total")):
            with self.assertRaises(RuntimeError) as ctx:   # ...le nouveau mois ne le recharge pas
                ps.GooglePool().rechercher("robe")
        self.assertIn(ps.MESSAGE_EPUISE, str(ctx.exception))
        self.assertEqual(self.appels, [])

    def test_bascule_quand_quota_atteint(self):
        os.environ["POOL_QUOTA_SERPAPI"] = "1"
        s = ps.GooglePool()
        s.rechercher("robe a")
        s.rechercher("robe b")
        self.assertEqual(self.appels, ["serpapi", "serper"])

    def test_tous_epuises_par_le_fournisseur(self):
        self.pannes["serpapi"] = Reponse({"error": "Your account has run out of searches."})
        self.pannes["serper"] = Reponse({"message": "Not enough credits"}, 400)
        with self.assertRaises(RuntimeError):     # 400 : erreur ordinaire, pas forcément le quota
            ps.GooglePool().rechercher("robe")
        self.appels.clear()
        self.pannes["serper"] = Reponse({"message": "Not enough credits"}, 429)
        ps._pauses.clear()
        with self.assertRaises(RuntimeError) as ctx:
            ps.GooglePool().rechercher("robe")
        self.assertIn(ps.MESSAGE_EPUISE, str(ctx.exception))
        self.assertEqual(self.appels, ["serpapi", "serper"])

    def test_concurrence_ne_depasse_pas(self):
        os.environ["POOL_QUOTA_SERPAPI"] = "5"
        os.environ["POOL_QUOTA_SERPER"] = "0"
        s = ps.GooglePool()

        def chercher(i):
            try:
                s.rechercher(f"requete {i}")
            except RuntimeError:
                pass

        fils = [threading.Thread(target=chercher, args=(i,)) for i in range(20)]
        for t in fils:
            t.start()
        for t in fils:
            t.join()
        self.assertEqual(self.appels.count("serpapi"), 5)
        self.assertEqual(cache.compteur("google_shopping"), 5)

    def test_etat_quotas(self):
        os.environ["POOL_QUOTA_SERPAPI"] = "10"
        ps.GooglePool().rechercher("robe a")
        etat = ps.GooglePool().etat_quotas()
        self.assertEqual(etat["SerpApi"], "1/10 (mois)")
        self.assertEqual(etat["Serper.dev"], "0/2400 (total)")
        self.assertNotIn("ScrapingDog", etat)


if __name__ == "__main__":
    unittest.main()

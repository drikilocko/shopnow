"""Garanties du moteur : rapidité (une source lente ne bloque pas) et gratuité (quotas, payant)."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from comparateur import cache, recherche
from comparateur.modele import Produit
from comparateur.sources.base import Source


MODELES = ["articulee noire", "pince flexible", "sans fil tactile", "architecte metal", "rechargeable USB",
           "pliable blanche"]


def _produit(src, i, prix):
    # titres bien distincts : sinon le dédoublonnage fusionne (à raison) les offres
    modele = MODELES[(i + (3 if src == "lente" else 0)) % len(MODELES)]
    return Produit(source=src, id=f"{src}-{i}", titre=f"Lampe LED {modele}", prix=prix,
                   devise="EUR", url="https://exemple.fr", note=4.5, nb_avis=100, frais_livraison=0)


class Rapide(Source):
    nom, libelle = "rapide", "Rapide"
    def rechercher(self, requete, limite=20):
        return [_produit(self.nom, i, 10 + i) for i in range(3)]


class Lente(Source):
    nom, libelle, delai = "lente", "Lente", 60
    def rechercher(self, requete, limite=20):
        time.sleep(1.5)
        return [_produit(self.nom, i, 12 + i) for i in range(2)]


class AQuota(Source):
    nom, libelle, cout, quota_mensuel = "aquota", "A quota", "quota_gratuit", 2
    appels = 0
    def rechercher(self, requete, limite=20):
        AQuota.appels += 1
        return [_produit(self.nom, 0, 11)]


class Payante(Source):
    nom, libelle, cout = "payante", "Payante", "payant"
    def rechercher(self, requete, limite=20):
        raise AssertionError("une source payante ne doit jamais être appelée")


class TestRecherche(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.p_cache = mock.patch.object(cache, "CHEMIN", Path(self.dossier.name) / "c.db")
        self.p_cache.start()
        AQuota.appels = 0

    def tearDown(self):
        self.p_cache.stop()
        self.dossier.cleanup()

    def _avec(self, *srcs):
        return mock.patch.object(recherche, "sources_du_marche", lambda marche, filtre=None: list(srcs))

    def test_source_lente_ne_bloque_pas(self):
        with self._avec(Rapide(), Lente()):
            t = time.time()
            d = recherche.rechercher("lampe led", attente=0.3)
            self.assertLess(time.time() - t, 1.0)
            self.assertEqual(d["en_cours"], ["lente"])
            self.assertEqual(len(d["produits"]), 3)
            time.sleep(1.6)
            d = recherche.rechercher("lampe led", attente=0.3)   # le navigateur redemande
            self.assertEqual(d["en_cours"], [])
            self.assertEqual(len(d["produits"]), 5)

    def test_quota_gratuit_jamais_depasse(self):
        with self._avec(AQuota()):
            for q in ("lampe a", "lampe b", "lampe c", "lampe d"):
                d = recherche.rechercher(q, attente=2)
        self.assertEqual(AQuota.appels, 2)
        self.assertTrue(d["sources"][0]["bloquee"])
        self.assertIn("quota gratuit atteint", d["sources"][0]["erreur"])

    def test_cache_ne_consomme_pas_de_quota(self):
        with self._avec(AQuota()):
            for _ in range(5):
                recherche.rechercher("lampe", attente=2)
        self.assertEqual(AQuota.appels, 1)

    def test_source_payante_jamais_appelee(self):
        with self._avec(Payante(), Rapide()), mock.patch.dict(os.environ, {"COMPARATEUR_AUTORISER_PAYANT": ""}):
            d = recherche.rechercher("lampe", attente=2)
        self.assertEqual(len(d["produits"]), 3)


if __name__ == "__main__":
    unittest.main()

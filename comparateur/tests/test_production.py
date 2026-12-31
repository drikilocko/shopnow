"""Mode production (COMPARATEUR_MODE=production) : sources interdites coupées, durcissement HTTP, /sante,
refus de démarrer sans secret, dossier de données, verrou du rafraîchissement des flux."""
import importlib
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from comparateur import cache, production, recherche, sources

RACINE = Path(__file__).resolve().parents[2]
INTERDITES = {"amazon_nav", "shein_nav", "alibaba_nav", "aliexpress_nav", "temu_nav", "demo"}


def _env_prod(dossier, **extra):
    env = {"COMPARATEUR_MODE": "production", "COMPARATEUR_SECRET": "secret-de-test",
           "COMPARATEUR_DONNEES": dossier, "COMPARATEUR_MANDATAIRES": "0"}
    env.update(extra)
    return mock.patch.dict(os.environ, env)


def _sous_processus(code, env_extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COMPARATEUR_", "FLUX_", "PHOTOS_", "IMAGES_"))}
    env.update(env_extra)
    return subprocess.run([sys.executable, "-c", code], cwd=RACINE, env=env, capture_output=True,
                          text=True, timeout=60)


class AppProduction(unittest.TestCase):
    """Recharge comparateur.app sous un environnement de production, avec un cache temporaire."""
    extra_env: dict = {}

    @classmethod
    def setUpClass(cls):
        cls.dossier = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.env = _env_prod(cls.dossier.name, **cls.extra_env)
        cls.env.start()
        cls.chemin = mock.patch.object(cache, "CHEMIN", Path(cls.dossier.name) / "cache.db")
        cls.chemin.start()
        import comparateur.app as module_app
        cls.module = importlib.reload(module_app)
        cls.app = cls.module.app
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.chemin.stop()
        cls.env.stop()
        importlib.reload(cls.module)              # remet l'app en mode local pour les autres tests
        cls.dossier.cleanup()


class Sources(unittest.TestCase):
    def test_production_coupe_navigateur_extension_et_demo(self):
        with tempfile.TemporaryDirectory() as d, _env_prod(d):
            noms = {s.nom for s in sources.toutes()}
            self.assertFalse(noms & INTERDITES, noms & INTERDITES)
            self.assertIn("ebay", noms)
            self.assertFalse(any(s.demo for s in recherche.sources_du_marche("fr")))
            self.assertFalse(any(s.demo for s in sources.actives(inclure_demo=True)))

    def test_local_garde_toutes_les_sources(self):
        with mock.patch.dict(os.environ, {"COMPARATEUR_MODE": "local"}):
            noms = {s.nom for s in sources.toutes()}
        self.assertTrue(INTERDITES <= noms, INTERDITES - noms)

    def test_attribut_politique(self):
        par_nom = {s.nom: s for s in sources._toutes()}
        for nom in INTERDITES:
            self.assertFalse(par_nom[nom].autorisee_en_production, nom)
        self.assertTrue(par_nom["ebay"].autorisee_en_production)

    def test_navigateur_jamais_demarre(self):
        from comparateur import navigateur
        with tempfile.TemporaryDirectory() as d, _env_prod(d):
            self.assertIsNone(navigateur.prechauffer())
            with self.assertRaises(navigateur.NavigateurIndisponible):
                navigateur.moteur._demarrer(attendre=1)


class Demarrage(AppProduction):
    def test_prechauffer_non_appele(self):
        from comparateur import navigateur
        with mock.patch.object(navigateur, "prechauffer") as pre, \
                mock.patch.object(self.module, "_flux_automatiques") as fl, \
                mock.patch.object(production, "configurer_journal"):
            self.module.demarrer()
        pre.assert_not_called()
        fl.assert_called_once()

    def test_route_collecte_absente(self):
        regles = {r.rule for r in self.app.url_map.iter_rules()}
        self.assertFalse(any(r.startswith("/api/collecte") for r in regles), regles)
        self.assertEqual(self.client.post("/api/collecte", json={}).status_code, 404)
        self.assertEqual(self.client.get("/api/collecte/jeton").status_code, 404)

    def test_api_sources_sans_sources_interdites(self):
        noms = {s["nom"] for s in self.client.get("/api/sources").get_json()["sources"]}
        self.assertFalse(noms & INTERDITES)


class Durcissement(AppProduction):
    extra_env = {"COMPARATEUR_LIMITE_RECHERCHE": "3", "COMPARATEUR_LIMITE_IMG": "2"}

    def test_en_tetes_de_securite(self):
        for chemin in ("/", "/sante", "/page-inconnue"):
            h = self.client.get(chemin).headers
            csp = h["Content-Security-Policy"]
            self.assertIn("default-src 'self'", csp)
            self.assertIn("img-src 'self' https:", csp)
            self.assertNotIn("unsafe-inline", csp)
            self.assertEqual(h["X-Content-Type-Options"], "nosniff")
            self.assertEqual(h["X-Frame-Options"], "DENY")
            self.assertIn("Referrer-Policy", h)
            self.assertNotIn("Access-Control-Allow-Origin", h)     # CORS fermé

    def test_mention_affiliation_sur_la_page(self):
        self.assertIn("Liens affiliés : nous pouvons percevoir une commission",
                      self.client.get("/").get_data(as_text=True))

    def test_limitation_de_debit_recherche(self):
        with mock.patch.object(recherche, "rechercher", return_value={"produits": []}):
            env = {"REMOTE_ADDR": "203.0.113.7"}
            codes = [self.client.get("/api/recherche?q=lampe", environ_base=env).status_code for _ in range(4)]
            self.assertEqual(codes, [200, 200, 200, 429])
            r = self.client.get("/api/recherche?q=lampe", environ_base=env)
            self.assertEqual(r.status_code, 429)
            self.assertIn("trop de requêtes", r.get_json()["erreur"])
            self.assertEqual(r.headers["Retry-After"], "60")
            # une autre IP n'est pas pénalisée
            autre = self.client.get("/api/recherche?q=lampe", environ_base={"REMOTE_ADDR": "203.0.113.8"})
            self.assertEqual(autre.status_code, 200)

    def test_limitation_de_debit_images(self):
        env = {"REMOTE_ADDR": "198.51.100.9"}
        codes = [self.client.get("/img?u=", environ_base=env).status_code for _ in range(3)]
        self.assertNotEqual(codes[0], 429)
        self.assertEqual(codes[2], 429)

    def test_requete_trop_longue(self):
        r = self.client.get("/api/recherche?q=" + "a" * 121, environ_base={"REMOTE_ADDR": "192.0.2.50"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("trop longue", r.get_json()["erreur"])

    def test_corps_trop_gros(self):
        r = self.client.post("/api/recherche", data=b"x" * (production.TAILLE_CORPS_MAX + 10),
                             environ_base={"REMOTE_ADDR": "192.0.2.51"})
        self.assertIn(r.status_code, (405, 413))
        self.assertIn("erreur", r.get_json())

    def test_erreur_interne_en_json_sans_trace(self):
        with mock.patch.object(recherche, "rechercher", side_effect=RuntimeError("détail interne")), \
                self.assertLogs("comparateur", "ERROR"):
            r = self.client.get("/api/recherche?q=lampe", environ_base={"REMOTE_ADDR": "192.0.2.52"})
        self.assertEqual(r.status_code, 500)
        texte = r.get_data(as_text=True)
        self.assertNotIn("détail interne", texte)
        self.assertNotIn("Traceback", texte)
        self.assertIn("erreur", r.get_json())

    def test_404_json(self):
        r = self.client.get("/nulle-part")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()["erreur"], "page introuvable")


class Sante(AppProduction):
    def test_sante_ok(self):
        r = self.client.get("/sante")
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["mode"], "production")
        self.assertEqual(d["cache"], "ok")
        self.assertIsInstance(d["sources_actives"], int)

    def test_sante_cache_non_inscriptible(self):
        with mock.patch.object(cache, "_cx", side_effect=OSError("lecture seule")):
            r = self.client.get("/sante")
        self.assertEqual(r.status_code, 503)
        self.assertFalse(r.get_json()["ok"])


class Configuration(unittest.TestCase):
    def test_refus_sans_secret_en_production(self):
        with tempfile.TemporaryDirectory() as d, _env_prod(d, COMPARATEUR_SECRET=""), \
                self.assertLogs("comparateur", "CRITICAL"):
            with self.assertRaises(SystemExit):
                production.valider_config()

    def test_wsgi_refuse_de_demarrer_sans_secret(self):
        with tempfile.TemporaryDirectory() as d:
            r = _sous_processus("import comparateur.wsgi",
                                {"COMPARATEUR_MODE": "production", "COMPARATEUR_SECRET": "",
                                 "COMPARATEUR_DONNEES": d})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("COMPARATEUR_SECRET", r.stdout + r.stderr)

    def test_validation_locale_et_rapport(self):
        with mock.patch.dict(os.environ, {"COMPARATEUR_MODE": "local"}), self.assertLogs("comparateur", "INFO"):
            rapport = production.valider_config()
        self.assertEqual(rapport["mode"], "local")
        self.assertIn("ebay", rapport["manquantes"] | {n: [] for n in rapport["actives"]})

    def test_dossier_de_donnees(self):
        with tempfile.TemporaryDirectory() as d:
            r = _sous_processus(
                "from comparateur import cache, flux, photos_boutique, images_proxy\n"
                "print(cache.CHEMIN); print(flux.chemin_db()); print(photos_boutique.CHEMIN);"
                " print(images_proxy.dossier_cache())", {"COMPARATEUR_DONNEES": d})
            self.assertEqual(r.returncode, 0, r.stderr)
            lignes = r.stdout.split()
            self.assertEqual([Path(l).name for l in lignes], ["cache.db", "flux.db", "photos.db", "images_cache"])
            for l in lignes:
                self.assertEqual(Path(l).parent, Path(d))
            # les variables spécifiques gardent la priorité
            r = _sous_processus("from comparateur import cache; print(cache.CHEMIN)",
                                {"COMPARATEUR_DONNEES": d, "COMPARATEUR_CACHE_DB": str(Path(d) / "x.db")})
            self.assertEqual(Path(r.stdout.strip()).name, "x.db")


class Verrou(unittest.TestCase):
    def test_un_seul_processus_rafraichit_les_flux(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
                mock.patch.dict(os.environ, {"COMPARATEUR_DONNEES": d}):
            nom = f"test-{os.getpid()}-{time.time_ns()}"
            self.assertTrue(production.verrou_exclusif(nom))
            r = _sous_processus(f"from comparateur import production; print(production.verrou_exclusif({nom!r}))",
                                {"COMPARATEUR_DONNEES": d})
            self.assertEqual(r.stdout.strip(), "False", r.stderr)
            production._verrous.pop(nom).close()


class Limiteur(unittest.TestCase):
    def test_seau_a_jetons(self):
        lim = production.Limiteur(par_minute=2)
        self.assertTrue(lim.autoriser("a"))
        self.assertTrue(lim.autoriser("a"))
        self.assertFalse(lim.autoriser("a"))
        self.assertTrue(lim.autoriser("b"))
        cle, (jetons, t) = "a", lim._seaux["a"]
        lim._seaux[cle] = (jetons, t - 31)          # 31 s plus tard : un jeton est revenu
        self.assertTrue(lim.autoriser("a"))

    def test_limitation_desactivee_en_local_par_defaut(self):
        with mock.patch.dict(os.environ, {"COMPARATEUR_MODE": "local"}):
            os.environ.pop("COMPARATEUR_LIMITE_ACTIVE", None)
            self.assertFalse(production.limitation_active())
        with mock.patch.dict(os.environ, {"COMPARATEUR_MODE": "production"}):
            os.environ.pop("COMPARATEUR_LIMITE_ACTIVE", None)
            self.assertTrue(production.limitation_active())


if __name__ == "__main__":
    unittest.main()

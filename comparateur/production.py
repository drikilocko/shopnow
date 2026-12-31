"""Mode production : point unique de politique, durcissement HTTP, journalisation, validation au démarrage.

COMPARATEUR_MODE=production (défaut « local ») :
- sources navigateur local (amazon_nav, shein_nav, alibaba_nav), collecte par extension (aliexpress_nav,
  temu_nav, blueprint /api/collecte) et source démo désactivées (Source.autorisee_en_production) ;
  le navigateur Playwright n'est jamais démarré ;
- COMPARATEUR_SECRET obligatoire ; limitation de débit par IP active par défaut.
Voir docs/production.md. Ce module n'importe que la bibliothèque standard au chargement.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
journal = logging.getLogger("comparateur")

REQUETE_MAX = int(os.environ.get("COMPARATEUR_REQUETE_MAX", "120"))      # caractères
TAILLE_CORPS_MAX = int(os.environ.get("COMPARATEUR_CORPS_MAX", str(1_000_000)))  # octets


def production() -> bool:
    return os.environ.get("COMPARATEUR_MODE", "local").strip().lower() in ("production", "prod")


def dossier_donnees() -> Path:
    """Dossier des données (cache, flux, photos, images) : COMPARATEUR_DONNEES, sinon comparateur/donnees."""
    return Path(os.environ.get("COMPARATEUR_DONNEES") or ICI / "donnees")


# --------------------------------------------------------------------------- journalisation

class _FormatJSON(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        d = {"t": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(r.created)) + "Z",
             "niveau": r.levelname, "module": r.name, "message": r.getMessage()}
        d.update(getattr(r, "champs", None) or {})
        if r.exc_info:
            d["exception"] = self.formatException(r.exc_info)
        return json.dumps(d)   # ASCII échappé : lisible quel que soit l'encodage de la console


def configurer_journal() -> None:
    """Journal sur stdout ; JSON (une ligne par évènement) en production. Niveau : COMPARATEUR_LOG_NIVEAU."""
    racine = logging.getLogger()
    if getattr(racine, "_comparateur", False):
        return
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(_FormatJSON() if production() else
                   logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    racine.handlers[:] = [h]
    racine.setLevel(os.environ.get("COMPARATEUR_LOG_NIVEAU", "INFO").upper())
    racine._comparateur = True


# --------------------------------------------------------------------------- validation au démarrage

class ConfigInvalide(SystemExit):
    pass


def valider_config() -> dict:
    """Journalise sources actives, clés manquantes et compteurs de quotas gratuits.
    Lève ConfigInvalide en production si COMPARATEUR_SECRET manque."""
    from comparateur import cache, sources

    mode = "production" if production() else "local"
    if production() and not os.environ.get("COMPARATEUR_SECRET"):
        journal.critical("COMPARATEUR_SECRET manquant : démarrage refusé en production")
        raise ConfigInvalide("COMPARATEUR_SECRET est obligatoire en mode production")
    toutes = [s for s in sources.toutes() if s.nom]
    actives = [s.nom for s in toutes if not s.demo and s.disponible()]
    manquantes = {s.nom: s.manquantes() for s in toutes if not s.demo and not s.disponible()}
    quotas = {}
    for s in toutes:
        if s.cout == "quota_gratuit":
            total = getattr(s, "quota_total", None)
            compte = getattr(s, "compte_quota", s.nom)
            try:
                limite = total or s.quota_mensuel
                n = cache.compteur(compte, total=bool(total))
                quotas[s.nom] = f"{n}/{limite}" if limite else str(n)
            except Exception as e:                                   # pragma: no cover
                quotas[s.nom] = f"illisible ({e})"
    journal.info("mode %s ; données : %s", mode, dossier_donnees())
    journal.info("sources actives (%d) : %s", len(actives), ", ".join(actives) or "aucune")
    for nom, m in manquantes.items():
        journal.info("source inactive %s : manque %s", nom, ", ".join(m) or "?")
    if quotas:
        journal.info("quotas gratuits utilisés : %s", ", ".join(f"{k} {v}" for k, v in quotas.items()))
    if sources.erreurs_chargement:
        journal.warning("sources non chargées : %s", sources.erreurs_chargement)
    if production() and not actives:
        journal.warning("aucune source réelle active : les recherches renverront des listes vides")
    return {"mode": mode, "actives": actives, "manquantes": manquantes, "quotas": quotas}


# --------------------------------------------------------------------------- verrou inter-processus

_verrous: dict = {}


def verrou_exclusif(nom: str):
    """Prend un verrou de fichier non bloquant dans le dossier de données, gardé jusqu'à la fin du
    processus. Renvoie True si ce processus le détient (une seule tâche de fond pour N processus)."""
    if nom in _verrous:
        return True
    chemin = dossier_donnees() / f"{nom}.lock"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    f = open(chemin, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _verrous[nom] = f
    return True


# --------------------------------------------------------------------------- limitation de débit

class Limiteur:
    """Seau à jetons par clé (IP) : `capacite` requêtes d'affilée, puis `capacite` par minute."""

    def __init__(self, par_minute: float):
        self.capacite = max(1.0, float(par_minute))
        self.debit = self.capacite / 60.0
        self._seaux: dict = {}
        self._verrou = threading.Lock()

    def autoriser(self, cle: str) -> bool:
        maintenant = time.monotonic()
        with self._verrou:
            jetons, t = self._seaux.get(cle, (self.capacite, maintenant))
            jetons = min(self.capacite, jetons + (maintenant - t) * self.debit)
            ok = jetons >= 1
            self._seaux[cle] = (jetons - 1 if ok else jetons, maintenant)
            if len(self._seaux) > 50_000:                # mémoire bornée : on oublie les seaux pleins
                self._seaux = {k: v for k, v in self._seaux.items()
                               if v[0] + (maintenant - v[1]) * self.debit < self.capacite}
            return ok


def limitation_active() -> bool:
    v = os.environ.get("COMPARATEUR_LIMITE_ACTIVE")
    return production() if v is None else v.strip().lower() in ("1", "true", "oui", "yes")


def _limites() -> dict:
    return {"/api/recherche": Limiteur(float(os.environ.get("COMPARATEUR_LIMITE_RECHERCHE", "30"))),
            "/img": Limiteur(float(os.environ.get("COMPARATEUR_LIMITE_IMG", "300")))}


# --------------------------------------------------------------------------- en-têtes

def politique_csp() -> str:
    style = "'self'" if production() else "'self' 'unsafe-inline'"   # compagnon.js (local) injecte un <style>
    return ("default-src 'self'; img-src 'self' https: data:; script-src 'self'; style-src " + style +
            "; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


# --------------------------------------------------------------------------- installation sur l'app

def installer(app) -> None:
    """Durcit l'app Flask : limites de taille, débit par IP, en-têtes de sécurité, erreurs JSON, /sante."""
    from flask import g, jsonify, request
    from werkzeug.exceptions import HTTPException

    app.config["MAX_CONTENT_LENGTH"] = TAILLE_CORPS_MAX
    app.config["JSON_AS_ASCII"] = False
    app.debug = False
    if os.environ.get("COMPARATEUR_SECRET"):
        app.secret_key = os.environ["COMPARATEUR_SECRET"]
    mandataires = int(os.environ.get("COMPARATEUR_MANDATAIRES", "1" if production() else "0"))
    if mandataires > 0:   # derrière le proxy de l'hébergeur : vraie IP cliente via X-Forwarded-For
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=mandataires, x_proto=mandataires, x_host=0)
    limites = _limites()
    app.extensions["comparateur_limites"] = limites

    @app.before_request
    def _avant():
        g.t0 = time.monotonic()
        if request.path == "/api/recherche" and len(request.args.get("q", "")) > REQUETE_MAX:
            return jsonify({"erreur": f"requête trop longue ({REQUETE_MAX} caractères maximum)"}), 400
        lim = limites.get(request.path)
        if lim is not None and limitation_active() and not lim.autoriser(request.remote_addr or "?"):
            r = jsonify({"erreur": "trop de requêtes : merci de patienter une minute avant de réessayer"})
            r.status_code = 429
            r.headers["Retry-After"] = "60"
            return r
        return None

    @app.after_request
    def _apres(r):
        h = r.headers
        h.setdefault("Content-Security-Policy", politique_csp())
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if production() and request.is_secure:
            h.setdefault("Strict-Transport-Security", "max-age=31536000")
        if production() and request.path != "/sante":   # pas d'IP ni d'en-tête dans le journal (aucune donnée personnelle)
            journal.info("requête", extra={"champs": {
                "methode": request.method, "chemin": request.path, "statut": r.status_code,
                "ms": int((time.monotonic() - g.get("t0", time.monotonic())) * 1000)}})
        return r

    @app.errorhandler(HTTPException)
    def _http(e):
        messages = {404: "page introuvable", 405: "méthode non autorisée",
                    413: "requête trop volumineuse", 429: "trop de requêtes"}
        return jsonify({"erreur": messages.get(e.code, e.name.lower())}), e.code

    @app.errorhandler(Exception)
    def _erreur(e):
        journal.exception("erreur interne sur %s", request.path)
        return jsonify({"erreur": "erreur interne, réessayez plus tard"}), 500

    @app.get("/sante")
    def sante():
        from comparateur import cache, sources
        etat = {"ok": True, "mode": "production" if production() else "local"}
        try:
            with cache._cx() as cx:
                cx.execute("CREATE TABLE IF NOT EXISTS sante (cle TEXT PRIMARY KEY, quand REAL)")
                cx.execute("INSERT OR REPLACE INTO sante VALUES ('battement', ?)", (time.time(),))
            etat["cache"] = "ok"
        except Exception as e:
            etat.update(ok=False, cache=f"non inscriptible ({type(e).__name__})")
        try:
            etat["sources_actives"] = sum(1 for s in sources.toutes() if not s.demo and s.disponible())
        except Exception as e:                                       # pragma: no cover
            etat.update(ok=False, sources=f"erreur ({type(e).__name__})")
        return jsonify(etat), (200 if etat["ok"] else 503)

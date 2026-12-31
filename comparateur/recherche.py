"""Recherche rapide multi-boutiques.

- Chaque source tourne dans son propre fil ; la réponse part dès que toutes ont répondu ou après
  `attente` secondes (4 par défaut). Les sources lentes continuent en arrière-plan : le navigateur
  redemande (`en_cours` non vide) et reçoit les résultats complétés, sans relancer d'appel.
- Les résultats bruts de chaque source sont gardés sur disque (cache.py) : une recherche déjà faite
  revient instantanément et ne consomme aucun quota.
- Gratuité : une source "payant" n'est jamais appelée (sauf COMPARATEUR_AUTORISER_PAYANT=1) ; une
  source "quota_gratuit" s'arrête d'elle-même avant d'atteindre son quota gratuit.
"""
from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import fields

from comparateur import cache, dedoublonnage, devises, score, sources, traduction
from comparateur.modele import Produit

ATTENTE_DEFAUT = float(os.environ.get("COMPARATEUR_ATTENTE", "4"))
DUREE_CACHE_QUOTA = float(os.environ.get("COMPARATEUR_CACHE_HEURES_QUOTA", "72")) * 3600
# Temps max laissé à la lecture des fiches boutique pour les photos manquantes (le reste continue en
# arrière-plan et sert à la requête suivante). Voir docs/images.md.
BUDGET_PHOTOS = float(os.environ.get("COMPARATEUR_BUDGET_PHOTOS", "1.5"))
DEVISE_MARCHE = {"fr": "EUR", "cn": "CNY"}

_pool = ThreadPoolExecutor(max_workers=32, thread_name_prefix="source")
_en_vol: dict = {}            # (source, requête) -> Future en cours
_verrou = threading.Lock()
_CHAMPS = {f.name for f in fields(Produit)}


def _normaliser(q: str) -> str:
    return " ".join(q.lower().split())


def autorisee(src) -> tuple[bool, str]:
    """La source peut-elle être appelée sans rien payer ?"""
    if src.cout == "payant" and os.environ.get("COMPARATEUR_AUTORISER_PAYANT") != "1":
        return False, "source payante désactivée (l'app reste 100 % gratuite)"
    if src.cout == "quota_gratuit":
        quota = getattr(src, "quota_total", None)
        compte = getattr(src, "compte_quota", src.nom)
        utilise = cache.compteur(compte, total=bool(quota))
        limite = quota or src.quota_mensuel
        if limite is not None and utilise >= limite:
            return False, f"quota gratuit atteint ({utilise}/{limite}{'' if quota else ' ce mois-ci'})"
    return True, ""


def sources_du_marche(marche: str, filtre: list[str] | None = None) -> list:
    demo = os.environ.get("COMPARATEUR_DEMO") == "1"
    liste = [s for s in sources.actives(inclure_demo=demo) if s.demo or marche in s.marches]
    if not any(not s.demo for s in liste):          # aucune vraie source : la démo garantit un résultat
        liste = [s for s in sources.toutes() if s.demo] + [s for s in liste if not s.demo]
    if filtre:
        liste = [s for s in liste if s.nom in filtre]
    return liste


def _appeler(src, requete: str, limite: int):
    t0 = time.time()
    try:
        res = src.rechercher(requete, limite)
        if src.cout == "quota_gratuit":
            cache.incrementer(getattr(src, "compte_quota", src.nom))
        brut = [p.to_dict() for p in res]
        if brut:  # un résultat vide (source lente, panne passagère) n'est jamais gardé 6 h
            cache.ecrire(src.nom, requete, brut)
        return {"source": src.nom, "ok": True, "nb": len(brut), "ms": int((time.time() - t0) * 1000)}, brut
    except Exception as e:
        return {"source": src.nom, "ok": False, "erreur": f"{type(e).__name__}: {e}"[:300],
                "ms": int((time.time() - t0) * 1000)}, []
    finally:
        with _verrou:
            _en_vol.pop((src.nom, requete), None)


def _verifications() -> list[str]:
    """Boutiques qui attendent que l'utilisateur valide une vérification dans la fenêtre du navigateur."""
    try:
        from comparateur import navigateur
        return navigateur.verifications_en_cours()
    except Exception:
        return []


def _lancer(src, requete, limite):
    with _verrou:
        f = _en_vol.get((src.nom, requete))
        if f is None:
            f = _pool.submit(_appeler, src, requete, limite)
            _en_vol[(src.nom, requete)] = f
        return f


def rechercher(requete: str, tri: str = "score", limite_par_source: int = 20,
               filtre_sources: list[str] | None = None, marche: str = "fr",
               devise: str | None = None, attente: float | None = None) -> dict:
    t_debut = time.time()
    requete_n = _normaliser(requete)
    marche = marche if marche in DEVISE_MARCHE else "fr"
    devise = (devise or os.environ.get("COMPARATEUR_DEVISE") or DEVISE_MARCHE[marche]).upper()
    attente = ATTENTE_DEFAUT if attente is None else max(0.0, min(attente, 30.0))

    etats, bruts, futurs = [], [], {}
    for src in sources_du_marche(marche, filtre_sources):
        q_src = traduction.vers_chinois(requete_n) if src.langue == "zh" else requete_n
        # sources à quota : une recherche déjà faite reste servie 72 h (économise les crédits gratuits)
        en_cache = cache.lire(src.nom, q_src, duree_s=DUREE_CACHE_QUOTA if src.cout == "quota_gratuit" else None)
        if en_cache is not None:
            etats.append({"source": src.nom, "ok": True, "nb": len(en_cache), "cache": True})
            bruts.extend(en_cache)
            continue
        ok, pourquoi = autorisee(src)
        if not ok:
            etats.append({"source": src.nom, "ok": False, "erreur": pourquoi, "bloquee": True})
            continue
        futurs[_lancer(src, q_src, limite_par_source)] = src

    en_cours = []
    if futurs:
        faits, restants = wait(futurs, timeout=attente)
        for f in faits:
            etat, brut = f.result()
            etats.append(etat)
            bruts.extend(brut)
        en_cours = [futurs[f].nom for f in restants]

    jeton = devises.devise_courante.set(devise)
    try:
        produits = [Produit(**{k: v for k, v in d.items() if k in _CHAMPS}) for d in bruts]
        for p in produits:
            p.extra = dict(p.extra)
        produits = dedoublonnage.regrouper(score.noter(requete, produits))
        try:   # photos : uniquement celles de la boutique, contrôlées (pipeline_images.py)
            from comparateur import pipeline_images
            # Temps restant sur l'attente demandée, au moins 0,3 s (0 si l'appelant veut l'instantané)
            budget = 0.0 if attente <= 0 else max(0.3, min(BUDGET_PHOTOS, attente - (time.time() - t_debut)))
            produits = pipeline_images.preparer(produits, budget_s=budget)
        except ImportError:
            pass
    finally:
        devises.devise_courante.reset(jeton)

    if tri == "prix":
        produits.sort(key=lambda p: p.prix_total)
    elif tri == "note":
        produits.sort(key=lambda p: p.extra.get("note_lissee") or 0, reverse=True)

    toutes = sources.toutes()
    return {
        "requete": requete,
        "marche": marche,
        "devise": devise,
        "en_cours": en_cours,
        "verifications": _verifications(),
        "sources": sorted(etats, key=lambda e: e["source"]),
        "libelles": {s.nom: s.libelle for s in toutes},
        "inactives": [{"source": s.nom, "libelle": s.libelle, "manque": s.manquantes(),
                       "inscription": s.inscription, "cout": s.cout}
                      for s in toutes if not s.demo and not s.disponible() and marche in s.marches],
        "produits": [p.to_dict() for p in produits],
    }

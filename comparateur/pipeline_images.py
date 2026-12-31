"""Chaîne des photos produit, appelée par la recherche sur la liste finale (après score et dédoublonnage).

Ordre :
  1. photos_boutique.completer  — photo lue sur la fiche de la boutique pour les produits sans photo
                                  (si le module est présent ; borné par `budget_s`) ;
  2. images_url.ameliorer       — URL https absolue, vignette agrandie (si présent) ;
  3. controle_images.verifier   — ne garde que les photos prouvées venir de la boutique et
                                  correspondre au produit (sinon : pas de photo, jamais une fausse) ;
  4. images_url.via_proxy       — passage par /img pour les CDN qui bloquent l'affichage direct.
Option COMPARATEUR_PHOTO_OBLIGATOIRE=1 : les produits sans photo vérifiée sont retirés de la liste.

`preparer` ne lève jamais d'exception et rend la main dans le budget donné (les fiches boutique non
lues à temps continuent en arrière-plan et servent à la recherche suivante, via leur cache).
"""
from __future__ import annotations

import os
import time

from comparateur import controle_images

try:
    from comparateur import photos_boutique
except ImportError:                       # module facultatif
    photos_boutique = None

try:
    from comparateur import images_url
except ImportError:                       # module facultatif
    images_url = None


def photo_obligatoire() -> bool:
    return os.environ.get("COMPARATEUR_PHOTO_OBLIGATOIRE", "0").strip().lower() in ("1", "true", "oui", "yes")


def _ameliorer(url, source):
    if not url or images_url is None:
        return url
    try:
        return images_url.ameliorer(url, source) or url   # None = inutilisable : le contrôle tranchera
    except Exception:
        return url


def preparer(produits: list, budget_s: float = 2.0) -> list:
    """Complète, normalise, contrôle et prépare l'affichage des photos. Renvoie la liste à afficher
    (la même liste, filtrée si COMPARATEUR_PHOTO_OBLIGATOIRE=1)."""
    fin = time.time() + max(0.0, budget_s or 0.0)

    if photos_boutique is not None:
        try:
            # On garde une petite marge pour les étapes suivantes (quelques millisecondes).
            photos_boutique.completer(produits, budget_s=max(0.0, fin - time.time() - 0.05))
        except Exception:
            pass

    for p in produits:
        try:
            p.image = _ameliorer(p.image, p.source)
            if isinstance(p.extra, dict) and p.extra.get("image_vignette"):
                p.extra["image_vignette"] = _ameliorer(p.extra["image_vignette"], p.source)
        except Exception:
            pass

    try:
        controle_images.verifier(produits)
    except Exception:                      # dernier filet : aucune photo plutôt qu'une photo douteuse
        for p in produits:
            p.image = None

    if images_url is not None:
        for p in produits:
            if p.image:
                try:
                    p.image = images_url.via_proxy(p.image) or p.image
                except Exception:
                    pass

    if photo_obligatoire():
        return [p for p in produits if p.image]
    return produits

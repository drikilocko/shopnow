"""Registre : chaque fichier de ce dossier qui définit une sous-classe de Source est chargé.

Ajouter une boutique = ajouter un fichier, rien d'autre à modifier.
"""
from __future__ import annotations

import importlib
import inspect
import pkgutil

from comparateur.sources.base import Source

_cache: list[Source] | None = None
erreurs_chargement: dict[str, str] = {}


def toutes() -> list[Source]:
    """Toutes les sources chargées ; en mode production, sans celles qui y sont interdites."""
    from comparateur.production import production
    if production():
        return [s for s in _toutes() if s.autorisee_en_production]
    return _toutes()


def _toutes() -> list[Source]:
    global _cache
    if _cache is None:
        _cache = []
        for info in pkgutil.iter_modules(__path__):
            if info.name == "base" or info.name.startswith("_"):
                continue
            try:
                mod = importlib.import_module(f"{__name__}.{info.name}")
            except Exception as e:  # une source cassée ne bloque pas les autres
                erreurs_chargement[info.name] = repr(e)
                continue
            for _, cls in inspect.getmembers(mod, inspect.isclass):
                if issubclass(cls, Source) and cls is not Source and cls.__module__ == mod.__name__:
                    _cache.append(cls())
    return _cache


def actives(inclure_demo: bool) -> list[Source]:
    reelles = [s for s in toutes() if not s.demo and s.disponible()]
    # une source « pool » (plusieurs fournisseurs gratuits) remplace l'ancienne source à fournisseur unique
    remplacees = {n for s in reelles for n in getattr(s, "remplace", ())}
    reelles = [s for s in reelles if s.nom not in remplacees]
    if inclure_demo or not reelles:
        return reelles + [s for s in toutes() if s.demo]
    return reelles
